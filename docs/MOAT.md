# The moat: the rules are right, and they fail closed before dispatch

## The problem

As soon as an automated system sends on more than one channel, "did we comply"
stops being one rule and becomes four, each statutory or platform-enforced,
each with edge cases that bite only in production:

- A LinkedIn DM that ignores cadence hygiene gets the *sending account*
  rate-limited or suspended.
- A free-form WhatsApp message sent outside the 24-hour customer-care window is
  rejected by the Business API — but only after you've spent the attempt, and
  the right alternative (a pre-approved template) needs a template id you
  didn't supply.
- An SMS sent at what is 3 a.m. *for the recipient* is a TCPA quiet-hours
  violation — a real legal exposure — and getting it right means knowing the
  recipient's timezone and converting into it, not into UTC or the sender's.
- A social DM past the platform's daily cap trips anti-spam enforcement
  account-wide.

The dangerous, common shortcut is to let the provider tell you afterward. By
then the message is gone (or the account is flagged), the failure is hard to
attribute, and the "compliance check" you thought you had was really a
post-hoc error handler.

## The structural advantage

`multichannel-preflight` puts the decision *before* the send and encodes the
parts a reimplementation gets wrong on the first try:

- **Quiet hours in the recipient's real local time.** The SMS gate derives the
  recipient's local hour from their IANA timezone via `zoneinfo` and blocks the
  literal half-open interval `[21:00, 08:00)` local. UTC math and sender-zone
  math both produce silently-wrong verdicts near midnight and across DST
  boundaries; this gate does neither.
- **Invalid input fails, it does not pass.** A missing or unrecognised timezone
  returns a typed `sms_invalid_timezone` failure. An empty social-DM `platform`
  *raises* rather than defaulting to the lowest cap. The whole point of a
  preflight gate is defeated the moment a malformed input slips through as
  "allowed"; here it can't.
- **The legal bypass requires its credential.** The WhatsApp template path —
  the only legal way to message outside the 24h window — requires a non-empty
  `template_id`. Missing it fails at preflight, correctly attributed, instead
  of passing the gate and failing at the provider.
- **Verdicts are immutable.** `PreflightResult` and `DispatchOutcome` are
  frozen dataclasses: a "passed" result cannot be edited after the fact, so an
  audit trail of what was allowed and why stays trustworthy.
- **Pure standard library.** The compliance logic has no third-party
  dependency and no network call, so it runs identically in a unit test, in CI,
  and in production. The numbers (windows, bounds, caps) are statutory/platform
  defaults *and* caller-overridable — you tune values, not re-derive logic.

## Why it is hard to retrofit

Each of these rules looks like a one-liner until you hit the case that matters:
the recipient in a different timezone, the DST changeover, the template id you
forgot, the empty platform field a caller never populated. Teams discover the
gaps one incident at a time and patch them in scattered `if` statements across
every send site. Adopting the gate as a primitive means the correct,
fail-closed verdict is computed once, in one place, before anything leaves —
and the only thing that touches the network is a transport you inject, which
defaults to a dry run.

## Where it pays off most

Anywhere an automated system sends to people across channels under
statutory or platform constraints: outbound messaging, notifications,
multi-channel sequences, re-engagement flows. It is the natural front door to a
dispatcher — gate first, then hand the cleared action to whatever transport
actually sends.
