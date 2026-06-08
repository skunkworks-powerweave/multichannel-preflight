# Forking this into your product

No domain code to strip — you supply the cadence state, the windows/caps you
want, and the transport that actually sends.

## 1. Call the gate for the channel, before you send

```python
from multichannel_preflight import preflight_sms

result = preflight_sms(recipient_id="rcpt-1", recipient_timezone="America/New_York")
if not result.passed:
    log_deferral(result.reason_code, result.reason)   # do NOT send
    return
send_sms(...)   # cleared — proceed
```

Branch on `result.reason_code` (a `PreflightReasonCode` value), not on the
prose `result.reason`.

## 2. Supply the cadence state from your own store

The cadence-sensitive gates read one field — when the last dispatch went out.
Build a `ChannelCadenceState` from wherever you track that (a dict, a database
row, a cache entry); this package never persists.

```python
from datetime import datetime, timezone
from multichannel_preflight import preflight_linkedin, ChannelCadenceState

row = my_store.get(("rcpt-1", "linkedin"))   # your storage
state = ChannelCadenceState(
    state_id=row.id,
    recipient_id="rcpt-1",
    channel="linkedin",
    last_dispatched_at=row.last_sent_at,      # tz-aware datetime
) if row else None

preflight_linkedin("rcpt-1", state)           # None state ⇒ first touch ⇒ passes cadence
```

## 3. Tune the windows and caps (they're caller-overridable)

The defaults are statutory/platform-sensible, but every number is an argument:

```python
preflight_linkedin("r", state, cadence_days=7)                 # tighter LinkedIn gap
preflight_whatsapp("r", last_inbound_at=t, window_hours=23)    # conservative WhatsApp window
preflight_sms("r", "Asia/Kolkata", quiet_hours_start=22, quiet_hours_end=7)
preflight_social_dm("r", None, platform="mastodon",
                    daily_dispatch_count=n,
                    daily_limits={"mastodon": 40}, default_daily_limit=20)
```

## 4. Gate *and* send through the dispatcher

`OutboundDispatcher` runs the right gate, then hands a cleared action to the
transport. The transport is the **only** place network I/O lives and it
**defaults to `None` (dry-run/record)**:

```python
from multichannel_preflight import OutboundDispatcher, OutboundAction

# Dry-run: a passing gate records what *would* be sent; a failing gate sends nothing.
disp = OutboundDispatcher()
out = disp.dispatch(
    OutboundAction(channel="whatsapp", recipient_id="rcpt-1", message="Hi"),
    is_template_message=True, template_id="welcome_v3",
)
print(out.deferred, out.sent, out.transport_result)
```

To actually send, inject a transport — any object with `send(action) -> result`
or a bare callable:

```python
def my_transport(action):
    return my_provider_sdk.send(to=action.recipient_id, body=action.message)

disp = OutboundDispatcher(transport=my_transport)
```

Or use the bundled example over the optional `requests` extra
(`pip install multichannel-preflight[http]`):

```python
from multichannel_preflight import RequestsTransport
disp = OutboundDispatcher(transport=RequestsTransport("https://hooks.example.com/send"))
```

## What NOT to change

- **The fail-closed branch** — a deferred preflight must call no transport.
  That is the whole guarantee: nothing leaves the building until the gate
  passes.
- **Local-time evaluation for SMS quiet hours** — converting in UTC or the
  sender's timezone reintroduces the off-by-hours bug the gate exists to
  prevent.
- **The template-id requirement on the WhatsApp bypass** and **the raise on an
  empty social-DM platform** — both turn a silent "allowed" into a loud failure
  at the right place.
- **The transport-defaults-to-`None` seam** — keeping I/O injectable is what
  makes the gates exercisable offline and keeps the package import dependency-
  free.
