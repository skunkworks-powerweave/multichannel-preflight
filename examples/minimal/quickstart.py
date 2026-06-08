"""Minimal, runnable example — no domain dependencies, no network.

    python examples/minimal/quickstart.py

Shows each per-channel preflight gate making a fail-closed decision, and the
dispatcher running in dry-run mode (transport=None): a passing gate records
what *would* be sent, a failing gate sends nothing.
"""
from datetime import datetime, timedelta, timezone

from multichannel_preflight import (
    ChannelCadenceState,
    OutboundAction,
    OutboundDispatcher,
    preflight_linkedin,
    preflight_sms,
    preflight_social_dm,
    preflight_whatsapp,
)

NOW = datetime(2026, 1, 15, 3, 0, tzinfo=timezone.utc)  # fixed clock for a stable demo


# 1) LinkedIn — a dispatch 3 days ago is inside the 14-day cadence gap → defer.
recent = ChannelCadenceState(
    "s1", "rcpt-1", "linkedin", last_dispatched_at=NOW - timedelta(days=3)
)
r = preflight_linkedin("rcpt-1", recent, now=NOW)
print(f"1. linkedin (3d ago) -> passed={r.passed} | {r.reason_code}")

# 2) WhatsApp — free-form with no inbound on file → defer; a template passes.
r = preflight_whatsapp("rcpt-1", last_inbound_at=None, now=NOW)
print(f"2. whatsapp free-form -> passed={r.passed} | {r.reason_code}")
r = preflight_whatsapp("rcpt-1", is_template_message=True, template_id="welcome_v3", now=NOW)
print(f"   whatsapp template  -> passed={r.passed} | {r.reason_code}")

# 3) SMS — TCPA quiet hours in the recipient's REAL local time.
#    03:00 UTC is 22:00 in New York (inside quiet hours) but 08:00 in Karachi (allowed).
r_ny = preflight_sms("rcpt-1", "America/New_York", utc_now=NOW)
r_pk = preflight_sms("rcpt-1", "Asia/Karachi", utc_now=NOW)
print(f"3. sms New_York 22:00 -> passed={r_ny.passed} | {r_ny.reason_code}")
print(f"   sms Karachi 08:00  -> passed={r_pk.passed} | {r_pk.reason_code}")
r_bad = preflight_sms("rcpt-1", "Not/AZone", utc_now=NOW)
print(f"   sms invalid tz     -> passed={r_bad.passed} | {r_bad.reason_code}")

# 4) Social DM — at/over the per-platform daily cap → defer.
r = preflight_social_dm("rcpt-1", None, platform="twitter", daily_dispatch_count=50)
print(f"4. social_dm at cap   -> passed={r.passed} | {r.reason_code}")

# 5) Dispatcher in dry-run mode (transport=None): fail-closed + record.
disp = OutboundDispatcher()  # no transport → dry-run/record
blocked = disp.dispatch(
    OutboundAction(channel="sms", recipient_id="rcpt-1", message="Hi"),
    recipient_timezone="America/New_York",
    utc_now=NOW,
)
print(f"5. dispatch (blocked) -> deferred={blocked.deferred} sent={blocked.sent} "
      f"transport_called={blocked.transport_result is not None}")
cleared = disp.dispatch(
    OutboundAction(channel="sms", recipient_id="rcpt-1", message="Hi"),
    recipient_timezone="Asia/Karachi",
    utc_now=NOW,
)
print(f"   dispatch (cleared) -> deferred={cleared.deferred} sent={cleared.sent} "
      f"dry_run={cleared.transport_result.get('dry_run')}")
