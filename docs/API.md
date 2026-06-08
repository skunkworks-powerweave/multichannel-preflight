# API reference

```python
from multichannel_preflight import (
    preflight_linkedin, preflight_whatsapp, preflight_sms, preflight_social_dm,
    PreflightResult, PreflightReasonCode,
    ChannelCadenceState, VALID_CHANNELS, InvalidChannelConfig,
    OutboundAction, OutboundDispatcher, DispatchOutcome, RequestsTransport,
    LINKEDIN_CADENCE_DAYS, WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS,
    SMS_QUIET_HOURS_START, SMS_QUIET_HOURS_END,
    SOCIAL_DM_DAILY_LIMITS, SOCIAL_DM_DEFAULT_DAILY_LIMIT,
)
```

## The gates

Each gate returns a frozen `PreflightResult`. All `recipient_id` arguments are
opaque caller-supplied identifiers; this package never interprets them.

### `preflight_linkedin(recipient_id, cadence_state, provider_capability_flags=None, now=None, *, cadence_days=14)`

Defers if `cadence_state.last_dispatched_at` is fewer than `cadence_days` ago
(`linkedin_cadence_violation`), or if
`provider_capability_flags["daily_dm_quota_remaining"] <= 0`
(`linkedin_quota_exhausted`). A `cadence_state` of `None` is a first touch and
passes the cadence check. `now` defaults to `datetime.now(timezone.utc)`.

### `preflight_whatsapp(recipient_id, cadence_state=None, last_inbound_at=None, is_template_message=False, template_id=None, now=None, *, window_hours=24)`

- Template path (`is_template_message=True`): passes only with a non-empty
  `template_id`, else `whatsapp_template_id_missing`.
- Free-form path: requires `last_inbound_at` (`whatsapp_no_inbound` otherwise)
  within `window_hours` (`whatsapp_window_expired` otherwise).

`cadence_state` is accepted for call-site uniformity but is **not consulted** —
WhatsApp windowing keys off `last_inbound_at`.

### `preflight_sms(recipient_id, recipient_timezone, recipient_local_now=None, *, utc_now=None, quiet_hours_start=21, quiet_hours_end=8)`

Requires a non-empty IANA `recipient_timezone` (`sms_invalid_timezone`
otherwise, including an unrecognised zone or an interpreter without
`zoneinfo`). If `recipient_local_now` is not supplied, it is computed from
`utc_now` (default: UTC now) via `zoneinfo`. Defers when the recipient-local
hour is in `[quiet_hours_start, quiet_hours_end)` — i.e. `hour >= start or
hour < end` (`sms_quiet_hours_violation`).

### `preflight_social_dm(recipient_id, cadence_state, platform, daily_dispatch_count, *, daily_limits=None, default_daily_limit=30)`

Raises `ValueError` on an empty/blank `platform`. Resolves the cap from
`daily_limits` (defaults: twitter/x 50, instagram 100) falling back to
`default_daily_limit`. Defers when `daily_dispatch_count >= limit`
(`social_dm_daily_limit`).

## `PreflightResult`

Frozen dataclass.

| Field | Type | Meaning |
|-------|------|---------|
| `passed` | `bool` | gate cleared — the only field you must read to proceed |
| `reason` | `Optional[str]` | human-readable explanation on failure |
| `channel` | `str` | the channel evaluated |
| `reason_code` | `str` | a `PreflightReasonCode` value (typed) |

## `PreflightReasonCode`

String constants: `PASSED`, `LINKEDIN_CADENCE`, `LINKEDIN_QUOTA`,
`WHATSAPP_NO_INBOUND`, `WHATSAPP_WINDOW_EXPIRED`, `WHATSAPP_TEMPLATE_ID_MISSING`,
`SMS_QUIET_HOURS`, `SMS_INVALID_TIMEZONE`, `SOCIAL_DM_DAILY_LIMIT`.

## `ChannelCadenceState`

Dataclass; the cadence record the gates read.

| Field | Type | Notes |
|-------|------|-------|
| `state_id` | `str` | opaque caller id |
| `recipient_id` | `str` | opaque caller id |
| `channel` | `str` | must be in `VALID_CHANNELS` |
| `last_dispatched_at` | `datetime` | the field cadence gates read |
| `last_provider_id` | `Optional[str]` | opaque, optional |
| `consecutive_send_count` | `int` | must be `>= 1` |

A bad channel or a `consecutive_send_count < 1` raises `InvalidChannelConfig`.
`VALID_CHANNELS == ("linkedin", "whatsapp", "sms", "social_dm")`.

## The transport seam

### `OutboundAction(channel, recipient_id, message, metadata={})`

Frozen. A single action to dispatch.

### `OutboundDispatcher(transport=None)`

- `preflight(action, *, cadence_state=None, **rule_kwargs) -> PreflightResult`
  — routes `action.channel` to the matching gate; `rule_kwargs` are forwarded
  verbatim. Raises `ValueError` on an unknown channel.
- `dispatch(action, *, cadence_state=None, **rule_kwargs) -> DispatchOutcome`
  — gates, then dispatches. **Fail-closed**: a non-passing gate calls no
  transport. With `transport=None` a passing gate records a dry-run payload
  (`sent=False`); with a transport it sends (`sent=True`).

`transport` is any object with `send(action) -> result` or a bare
`callable(action) -> result`.

### `DispatchOutcome`

Frozen. `action`, `preflight` (the `PreflightResult`), `sent` (`bool`),
`transport_result` (`Optional[Any]`), and the `deferred` property
(`not preflight.passed`).

### `RequestsTransport(url, *, timeout=10.0)`

Example adapter that POSTs the action as JSON to `url`. Imports `requests`
lazily (install with the `http` extra); raises `ImportError` if it is missing.
`send(action)` returns `{"status_code": ..., "url": ...}`.

## Constants (caller-overridable defaults)

- `LINKEDIN_CADENCE_DAYS == 14`
- `WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS == 24`
- `SMS_QUIET_HOURS_START == 21`, `SMS_QUIET_HOURS_END == 8`
- `SOCIAL_DM_DAILY_LIMITS == {"twitter": 50, "x": 50, "instagram": 100}`
- `SOCIAL_DM_DEFAULT_DAILY_LIMIT == 30`
