# Architecture

`multichannel-preflight` is a three-module, zero-dependency library. The
compliance logic is pure value objects and pure functions; the only place any
network I/O can live is behind one injectable transport seam in `dispatch.py`,
and that seam defaults to `None` (dry-run / record).

## Module map

| Module | Responsibility |
|--------|----------------|
| `multichannel_preflight/gates.py` | The four per-channel gates (`preflight_linkedin` / `preflight_whatsapp` / `preflight_sms` / `preflight_social_dm`), `PreflightResult` (frozen), `PreflightReasonCode` (typed codes), and the statutory/platform default constants. Pure standard library — no I/O, no domain. |
| `multichannel_preflight/models.py` | `ChannelCadenceState` — the minimal per-recipient/per-channel cadence record the gates read — plus `VALID_CHANNELS` and `InvalidChannelConfig`. |
| `multichannel_preflight/dispatch.py` | `OutboundDispatcher` (gate → dispatch), `OutboundAction`, `DispatchOutcome` (frozen), and the `RequestsTransport` example adapter. The transport seam lives here. |
| `multichannel_preflight/__init__.py` | Re-exports the public API and `__version__`. |

## Data flow

```
OutboundAction(channel, recipient_id, message)
        │
        ▼
OutboundDispatcher.dispatch(action, cadence_state=?, **rule_kwargs)
        │
        ├─ route by channel ──► preflight_<channel>(...)  ──► PreflightResult
        │                                                          │
        │            result.passed is False ──────────────────────┼─► DispatchOutcome(sent=False, deferred=True)
        │                                                          │     (transport NOT called — nothing leaves)
        │            result.passed is True                         │
        │                    │                                     │
        │         transport is None ──► record dry-run payload ────┼─► DispatchOutcome(sent=False, transport_result={"dry_run": True, ...})
        │                    │                                     │
        │         transport supplied ──► transport.send(action) ───┴─► DispatchOutcome(sent=True, transport_result=...)
```

Two invariants make this a *gate* rather than a sender: **a failing preflight
calls no transport** (fail-closed — nothing is dispatched), and **the only
network I/O is the injected transport** (the gate logic, the fail-closed path,
and the dry-run recording are all exercisable offline with no third-party
install).

## How each gate decides

- **LinkedIn** — if `cadence_state.last_dispatched_at` is fewer than
  `cadence_days` (default 14) ago, defer (`linkedin_cadence_violation`). A
  provider `daily_dm_quota_remaining <= 0` defers (`linkedin_quota_exhausted`).
- **WhatsApp** — a template message passes only with a non-empty `template_id`
  (else `whatsapp_template_id_missing`). A free-form message passes only if
  `last_inbound_at` exists (`whatsapp_no_inbound` otherwise) and is within
  `window_hours` (default 24; else `whatsapp_window_expired`).
- **SMS** — requires a non-empty IANA `recipient_timezone`
  (`sms_invalid_timezone` otherwise, including an unrecognised zone). The local
  hour is computed via `zoneinfo` from `utc_now`; if it falls in
  `[quiet_hours_start, quiet_hours_end)` (default `[21, 8)`), defer
  (`sms_quiet_hours_violation`).
- **Social DM** — an empty `platform` raises `ValueError` (it is a caller bug,
  not a default). If `daily_dispatch_count >= limit` for the platform
  (default twitter/x 50, instagram 100, else 30), defer
  (`social_dm_daily_limit`).

## Seams (injection points)

| Seam | How to use it |
|------|----------------|
| **Transport (the only I/O)** | `OutboundDispatcher(transport=...)` — any object with `send(action) -> result`, or a bare `callable(action)`. **Defaults to `None` → dry-run/record.** `RequestsTransport(url)` is an unbranded example over the optional `requests` extra. |
| **Cadence store** | You own it. Build a `ChannelCadenceState` from wherever you track "last dispatch" (dict, DB row, cache) and pass it as `cadence_state`. This package never persists. |
| **Cadence window** | `preflight_linkedin(..., cadence_days=N)` — override the 14-day default. |
| **WhatsApp window** | `preflight_whatsapp(..., window_hours=N)` — override the 24-hour default. |
| **Quiet-hours bounds** | `preflight_sms(..., quiet_hours_start=, quiet_hours_end=)` — override `[21, 8)`. |
| **Per-platform caps** | `preflight_social_dm(..., daily_limits={...}, default_daily_limit=N)` — your caps. |
| **Recipient counts** | The social-DM daily count is caller-supplied (`daily_dispatch_count`), so you choose how it's measured. |
| Runtime dependencies | **None** for the gates and dispatcher. `requests` only for the optional `RequestsTransport`. |

## Design invariants

- **Fail closed** — a gate that does not pass dispatches nothing; the
  dispatcher never calls a transport on a deferred action.
- **Local-time correctness** — SMS quiet hours are evaluated in the
  recipient's IANA timezone, never in UTC or the sender's zone; an invalid
  zone fails rather than passes.
- **No silent defaulting of caller bugs** — an empty social-DM platform raises
  instead of falling back to the lowest cap.
- **Immutable results** — `PreflightResult` and `DispatchOutcome` are frozen so
  a verdict cannot be edited after emission.
- **Domain-neutral** — no email/CRM/campaign vocabulary; generic channel names
  and statutory concepts only, with every window and cap caller-overridable.
