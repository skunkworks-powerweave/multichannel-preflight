"""Unit tests for the preflight-gated dispatcher and its transport seam.

The dispatcher's gate routing, fail-closed behaviour, and dry-run/record mode
are pure standard library and run on bare Python 3.9. The HTTP-backed
``RequestsTransport`` path is exercised separately behind
``pytest.importorskip("requests")`` so the suite passes without third-party
dependencies installed.
"""
from datetime import datetime, timedelta, timezone

import pytest

from multichannel_preflight import (
    ChannelCadenceState,
    DispatchOutcome,
    OutboundAction,
    OutboundDispatcher,
    PreflightReasonCode,
)

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)


# ── Gate routing ──────────────────────────────────────────────────


def test_dispatcher_routes_to_correct_channel_gate():
    disp = OutboundDispatcher()
    # SMS routes to the quiet-hours gate (03:00 UTC = 22:00 ET → blocked).
    action = OutboundAction(channel="sms", recipient_id="rcpt-1", message="hi")
    out = disp.dispatch(
        action, recipient_timezone="America/New_York",
        utc_now=datetime(2026, 1, 15, 3, 0, tzinfo=timezone.utc),
    )
    assert out.preflight.channel == "sms"
    assert out.preflight.reason_code == PreflightReasonCode.SMS_QUIET_HOURS


def test_dispatcher_rejects_unknown_channel():
    disp = OutboundDispatcher()
    with pytest.raises(ValueError):
        disp.dispatch(OutboundAction(channel="fax", recipient_id="r", message="m"))


def test_dispatcher_forwards_linkedin_cadence_state():
    disp = OutboundDispatcher()
    state = ChannelCadenceState(
        "s1", "rcpt-1", "linkedin", last_dispatched_at=NOW - timedelta(days=3)
    )
    out = disp.dispatch(
        OutboundAction(channel="linkedin", recipient_id="rcpt-1", message="hi"),
        cadence_state=state, now=NOW,
    )
    assert out.deferred is True
    assert out.preflight.reason_code == PreflightReasonCode.LINKEDIN_CADENCE


# ── Fail-closed: a deferred gate calls no transport ───────────────


def test_failing_gate_does_not_call_transport():
    """The whole guarantee: a blocked preflight sends nothing."""
    calls = []

    def transport(action):
        calls.append(action)
        return {"ok": True}

    disp = OutboundDispatcher(transport=transport)
    out = disp.dispatch(
        OutboundAction(channel="whatsapp", recipient_id="rcpt-1", message="hi"),
        last_inbound_at=None, now=NOW,  # no inbound → blocked
    )
    assert out.deferred is True
    assert out.sent is False
    assert out.transport_result is None
    assert calls == []  # transport never invoked


# ── Dry-run / record mode (transport=None) ────────────────────────


def test_dry_run_records_passing_action_without_sending():
    disp = OutboundDispatcher()  # transport=None
    out = disp.dispatch(
        OutboundAction(channel="whatsapp", recipient_id="rcpt-1", message="hi",
                       metadata={"k": "v"}),
        is_template_message=True, template_id="welcome_v3", now=NOW,
    )
    assert out.preflight.passed is True
    assert out.sent is False  # nothing actually sent in dry-run
    assert out.transport_result["dry_run"] is True
    assert out.transport_result["channel"] == "whatsapp"
    assert out.transport_result["recipient_id"] == "rcpt-1"
    assert out.transport_result["metadata"] == {"k": "v"}


def test_dispatch_outcome_is_frozen():
    disp = OutboundDispatcher()
    out = disp.dispatch(
        OutboundAction(channel="linkedin", recipient_id="rcpt-1", message="hi"), now=NOW
    )
    assert isinstance(out, DispatchOutcome)
    with pytest.raises(Exception):  # FrozenInstanceError
        out.sent = True  # type: ignore[misc]


# ── Injected transport (object .send and bare callable) ───────────


def test_passing_gate_calls_object_transport_send():
    class Recorder:
        def __init__(self):
            self.seen = []

        def send(self, action):
            self.seen.append(action)
            return {"status": "accepted"}

    rec = Recorder()
    disp = OutboundDispatcher(transport=rec)
    out = disp.dispatch(
        OutboundAction(channel="linkedin", recipient_id="rcpt-1", message="hi"), now=NOW
    )
    assert out.sent is True
    assert out.transport_result == {"status": "accepted"}
    assert len(rec.seen) == 1


def test_passing_gate_calls_callable_transport():
    def transport(action):
        return f"sent:{action.recipient_id}"

    disp = OutboundDispatcher(transport=transport)
    out = disp.dispatch(
        OutboundAction(channel="linkedin", recipient_id="rcpt-9", message="hi"), now=NOW
    )
    assert out.sent is True
    assert out.transport_result == "sent:rcpt-9"


def test_preflight_method_does_not_dispatch():
    """`preflight()` evaluates the gate without ever touching the transport."""
    calls = []
    disp = OutboundDispatcher(transport=lambda a: calls.append(a))
    result = disp.preflight(
        OutboundAction(channel="linkedin", recipient_id="rcpt-1", message="hi"), now=NOW
    )
    assert result.passed is True
    assert calls == []


# ── Optional requests-backed transport (skipped if requests absent) ──


def test_requests_transport_posts_action():
    pytest.importorskip("requests")
    import requests  # noqa: F401

    from multichannel_preflight import RequestsTransport

    sent = {}

    class FakeResp:
        status_code = 202

    class FakeSession:
        def post(self, url, json, timeout):
            sent["url"] = url
            sent["json"] = json
            sent["timeout"] = timeout
            return FakeResp()

    transport = RequestsTransport("https://hooks.example.com/send")
    transport._requests = FakeSession()  # swap the HTTP client for a fake

    disp = OutboundDispatcher(transport=transport)
    out = disp.dispatch(
        OutboundAction(channel="linkedin", recipient_id="rcpt-1", message="hi"), now=NOW
    )
    assert out.sent is True
    assert out.transport_result == {
        "status_code": 202,
        "url": "https://hooks.example.com/send",
    }
    assert sent["json"]["recipient_id"] == "rcpt-1"
    assert sent["timeout"] == 10.0
