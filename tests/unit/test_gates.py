"""Unit tests for the four per-channel preflight gates.

All assertions exercise the statutory/platform logic with pure standard
library (``datetime`` + real ``zoneinfo`` conversion), so they run on a bare
Python 3.9 install with no third-party dependencies.
"""
from datetime import datetime, timedelta, timezone

import pytest

from multichannel_preflight import (
    LINKEDIN_CADENCE_DAYS,
    SMS_QUIET_HOURS_END,
    SMS_QUIET_HOURS_START,
    SOCIAL_DM_DEFAULT_DAILY_LIMIT,
    ChannelCadenceState,
    InvalidChannelConfig,
    PreflightReasonCode,
    PreflightResult,
    preflight_linkedin,
    preflight_sms,
    preflight_social_dm,
    preflight_whatsapp,
)

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)


def _state(channel: str, *, days_ago: float) -> ChannelCadenceState:
    return ChannelCadenceState(
        state_id="s1",
        recipient_id="rcpt-1",
        channel=channel,
        last_dispatched_at=NOW - timedelta(days=days_ago),
    )


# ── Defaults / exports ────────────────────────────────────────────


def test_constant_defaults():
    assert LINKEDIN_CADENCE_DAYS == 14
    assert SMS_QUIET_HOURS_START == 21
    assert SMS_QUIET_HOURS_END == 8
    assert SOCIAL_DM_DEFAULT_DAILY_LIMIT == 30


def test_result_is_frozen():
    r = PreflightResult(passed=True, channel="sms")
    with pytest.raises(Exception):  # FrozenInstanceError (a dataclasses.* subtype)
        r.passed = False  # type: ignore[misc]


# ── ChannelCadenceState validation ────────────────────────────────


def test_cadence_state_rejects_unknown_channel():
    with pytest.raises(InvalidChannelConfig):
        ChannelCadenceState("s1", "rcpt-1", "carrier-pigeon", last_dispatched_at=NOW)


def test_cadence_state_rejects_zero_send_count():
    with pytest.raises(InvalidChannelConfig):
        ChannelCadenceState(
            "s1", "rcpt-1", "sms", last_dispatched_at=NOW, consecutive_send_count=0
        )


# ── LinkedIn: 14-day cadence ──────────────────────────────────────


def test_linkedin_defers_within_14_days():
    """A dispatch inside the 14-day window defers (the core cadence rule)."""
    r = preflight_linkedin("rcpt-1", _state("linkedin", days_ago=3), now=NOW)
    assert r.passed is False
    assert r.reason_code == PreflightReasonCode.LINKEDIN_CADENCE
    assert r.channel == "linkedin"


def test_linkedin_just_inside_window_defers():
    r = preflight_linkedin("rcpt-1", _state("linkedin", days_ago=13.99), now=NOW)
    assert r.passed is False


def test_linkedin_passes_after_14_days():
    r = preflight_linkedin("rcpt-1", _state("linkedin", days_ago=15), now=NOW)
    assert r.passed is True
    assert r.reason_code == PreflightReasonCode.PASSED


def test_linkedin_first_touch_passes_with_no_state():
    r = preflight_linkedin("rcpt-1", None, now=NOW)
    assert r.passed is True


def test_linkedin_custom_cadence_days_override():
    state = _state("linkedin", days_ago=10)
    assert preflight_linkedin("rcpt-1", state, now=NOW).passed is False  # default 14d
    assert preflight_linkedin("rcpt-1", state, now=NOW, cadence_days=7).passed is True


def test_linkedin_quota_exhausted_defers():
    r = preflight_linkedin(
        "rcpt-1", None, provider_capability_flags={"daily_dm_quota_remaining": 0}, now=NOW
    )
    assert r.passed is False
    assert r.reason_code == PreflightReasonCode.LINKEDIN_QUOTA


# ── WhatsApp: 24h customer-care window ─────────────────────────────


def test_whatsapp_freeform_blocked_outside_24h_window():
    """A free-form message with the last inbound >24h ago is blocked."""
    r = preflight_whatsapp(
        "rcpt-1", last_inbound_at=NOW - timedelta(hours=25), now=NOW
    )
    assert r.passed is False
    assert r.reason_code == PreflightReasonCode.WHATSAPP_WINDOW_EXPIRED


def test_whatsapp_freeform_allowed_inside_24h_window():
    r = preflight_whatsapp(
        "rcpt-1", last_inbound_at=NOW - timedelta(hours=2), now=NOW
    )
    assert r.passed is True


def test_whatsapp_freeform_blocked_with_no_inbound():
    r = preflight_whatsapp("rcpt-1", last_inbound_at=None, now=NOW)
    assert r.passed is False
    assert r.reason_code == PreflightReasonCode.WHATSAPP_NO_INBOUND


def test_whatsapp_template_allowed_outside_window():
    """A templated message is allowed even with no inbound, given a template id."""
    r = preflight_whatsapp(
        "rcpt-1", last_inbound_at=None, is_template_message=True, template_id="welcome_v3", now=NOW
    )
    assert r.passed is True
    assert r.reason_code == PreflightReasonCode.PASSED


def test_whatsapp_template_requires_nonempty_template_id():
    for bad in (None, "", "   "):
        r = preflight_whatsapp(
            "rcpt-1", is_template_message=True, template_id=bad, now=NOW
        )
        assert r.passed is False
        assert r.reason_code == PreflightReasonCode.WHATSAPP_TEMPLATE_ID_MISSING


def test_whatsapp_custom_window_hours():
    r = preflight_whatsapp(
        "rcpt-1", last_inbound_at=NOW - timedelta(hours=23, minutes=30), now=NOW, window_hours=23
    )
    assert r.passed is False  # 23.5h ago, window tightened to 23h


# ── SMS: TCPA quiet hours (real zoneinfo local conversion) ─────────


def test_sms_blocked_during_quiet_hours_local_time():
    """03:00 UTC is 22:00 in New York → inside [21:00, 08:00) quiet hours."""
    utc_now = datetime(2026, 1, 15, 3, 0, tzinfo=timezone.utc)
    r = preflight_sms("rcpt-1", "America/New_York", utc_now=utc_now)
    assert r.passed is False
    assert r.reason_code == PreflightReasonCode.SMS_QUIET_HOURS
    assert "22:00" in (r.reason or "")


def test_sms_allowed_outside_quiet_hours_local_time():
    """03:00 UTC is 08:00 in Karachi (UTC+5) → just past the 08:00 end bound."""
    utc_now = datetime(2026, 1, 15, 3, 0, tzinfo=timezone.utc)
    r = preflight_sms("rcpt-1", "Asia/Karachi", utc_now=utc_now)
    assert r.passed is True
    assert r.reason_code == PreflightReasonCode.PASSED


def test_sms_allowed_midday_local_time():
    utc_now = datetime(2026, 1, 15, 17, 0, tzinfo=timezone.utc)  # 12:00 in New York
    r = preflight_sms("rcpt-1", "America/New_York", utc_now=utc_now)
    assert r.passed is True


def test_sms_quiet_hours_boundary_start_inclusive():
    """21:00 local is the first blocked hour (inclusive start)."""
    utc_now = datetime(2026, 1, 16, 2, 0, tzinfo=timezone.utc)  # 21:00 in New York
    r = preflight_sms("rcpt-1", "America/New_York", utc_now=utc_now)
    assert r.passed is False


def test_sms_quiet_hours_boundary_end_exclusive():
    """08:00 local is allowed (exclusive end)."""
    utc_now = datetime(2026, 1, 15, 13, 0, tzinfo=timezone.utc)  # 08:00 in New York
    r = preflight_sms("rcpt-1", "America/New_York", utc_now=utc_now)
    assert r.passed is True


def test_sms_invalid_timezone_handled_gracefully():
    """An unrecognised IANA name fails closed with a typed code, never raising."""
    r = preflight_sms("rcpt-1", "Not/AZone", utc_now=NOW)
    assert r.passed is False
    assert r.reason_code == PreflightReasonCode.SMS_INVALID_TIMEZONE


def test_sms_empty_timezone_handled_gracefully():
    for bad in ("", "   "):
        r = preflight_sms("rcpt-1", bad, utc_now=NOW)
        assert r.passed is False
        assert r.reason_code == PreflightReasonCode.SMS_INVALID_TIMEZONE


def test_sms_naive_utc_now_is_treated_as_utc():
    naive = datetime(2026, 1, 15, 3, 0)  # no tzinfo
    r = preflight_sms("rcpt-1", "America/New_York", utc_now=naive)
    assert r.passed is False  # 22:00 ET — same as the tz-aware case


def test_sms_explicit_local_now_short_circuits_conversion():
    local = datetime(2026, 1, 15, 23, 30)  # already local, inside quiet hours
    r = preflight_sms("rcpt-1", "America/New_York", recipient_local_now=local)
    assert r.passed is False


def test_sms_custom_quiet_hours_bounds():
    utc_now = datetime(2026, 1, 15, 13, 0, tzinfo=timezone.utc)  # 08:00 in New York
    # Default end is 08:00 (allowed); push the end to 09:00 and 08:00 is blocked.
    r = preflight_sms(
        "rcpt-1", "America/New_York", utc_now=utc_now, quiet_hours_start=22, quiet_hours_end=9
    )
    assert r.passed is False


# ── Social DM: per-platform daily caps ────────────────────────────


def test_social_dm_blocked_past_platform_cap():
    """Twitter's 50/day cap blocks the 50th dispatch."""
    r = preflight_social_dm("rcpt-1", None, platform="twitter", daily_dispatch_count=50)
    assert r.passed is False
    assert r.reason_code == PreflightReasonCode.SOCIAL_DM_DAILY_LIMIT


def test_social_dm_allowed_below_platform_cap():
    r = preflight_social_dm("rcpt-1", None, platform="twitter", daily_dispatch_count=49)
    assert r.passed is True


def test_social_dm_instagram_higher_cap():
    assert preflight_social_dm("rcpt-1", None, platform="instagram", daily_dispatch_count=99).passed
    assert not preflight_social_dm("rcpt-1", None, platform="instagram", daily_dispatch_count=100).passed


def test_social_dm_unknown_platform_uses_default_cap():
    assert preflight_social_dm("rcpt-1", None, platform="mastodon", daily_dispatch_count=29).passed
    assert not preflight_social_dm("rcpt-1", None, platform="mastodon", daily_dispatch_count=30).passed


def test_social_dm_platform_case_insensitive():
    assert not preflight_social_dm("rcpt-1", None, platform="Twitter", daily_dispatch_count=50).passed


def test_social_dm_empty_platform_raises():
    for bad in ("", "   "):
        with pytest.raises(ValueError):
            preflight_social_dm("rcpt-1", None, platform=bad, daily_dispatch_count=0)


def test_social_dm_custom_limits_override():
    r = preflight_social_dm(
        "rcpt-1", None, platform="mastodon", daily_dispatch_count=40,
        daily_limits={"mastodon": 40},
    )
    assert r.passed is False
