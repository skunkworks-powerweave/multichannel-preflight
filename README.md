# multichannel-preflight

**Per-channel outbound compliance gates that fail closed *before* anything is sent.**

The moment an automated system can send on more than one channel, the unsafe failure mode is sending into a window you weren't allowed to: a LinkedIn DM that trips the platform's cadence hygiene, a free-form WhatsApp message outside the 24-hour customer-care window, an SMS at 3 a.m. local time (a TCPA quiet-hours violation), a social DM past the platform's daily anti-spam cap. Each channel has its *own* rule, the rules are statutory or platform-enforced (not advisory), and the right place to enforce them is one gate that runs **before dispatch** — not a downstream provider error after the message is already gone.

`multichannel-preflight` is that gate, one function per channel:

```python
from datetime import datetime, timezone, timedelta
from multichannel_preflight import preflight_sms, preflight_linkedin, ChannelCadenceState

# SMS — TCPA quiet hours, evaluated in the recipient's real local time.
r = preflight_sms("rcpt-1", "America/New_York")   # at 03:00 ET
print(r.passed, r.reason_code)        # False  sms_quiet_hours_violation

# LinkedIn — 14-day cadence gap since the last dispatch to this recipient.
state = ChannelCadenceState("s1", "rcpt-1", "linkedin",
                            last_dispatched_at=datetime.now(timezone.utc) - timedelta(days=3))
print(preflight_linkedin("rcpt-1", state).passed)  # False — too soon
```

Each gate returns a frozen `PreflightResult(passed, reason, channel, reason_code)`. `passed` is the only thing you must read to decide whether to proceed; `reason_code` is a typed enum so you can branch or aggregate without parsing prose.

## The moat

The valuable, hard-to-fake part is that **the rules are right and they fail closed** — and that lives in details a reimplementation gets wrong on the first pass:

- **TCPA quiet hours are evaluated in the recipient's local time**, derived from their IANA timezone via `zoneinfo` — not in UTC, not in the sender's zone. An invalid or missing timezone returns a typed `sms_invalid_timezone` failure; it never silently passes. The blocked window is the literal half-open interval `[21:00, 08:00)` in local time.
- **The WhatsApp 24-hour customer-care window** allows a free-form message only within 24h of the recipient's last inbound; outside it, a template message is the only legal path — and the gate *requires a non-empty `template_id`* for that bypass, so a missing template fails at preflight (correctly attributed) instead of passing and failing at the provider.
- **Empty inputs that hide caller bugs are rejected, not defaulted.** An empty social-DM `platform` raises rather than silently falling back to the lowest cap — because that silent fallback is exactly how an unsafe send slips through.
- **Results are frozen** so a "passed" verdict can't be edited after the fact, and the gate is **pure standard library**, so the compliance logic runs identically in tests, in CI, and in production with no network and no third-party install.

The cadence windows, quiet-hour bounds, and per-platform caps are sensible statutory/platform defaults *and* caller-overridable — so the package encodes the hard-won correctness once and lets you tune the numbers, instead of you re-deriving "is 3 a.m. in Karachi inside quiet hours" under incident pressure. See [docs/MOAT.md](docs/MOAT.md).

## Install

```bash
pip install -e .            # gates + dispatcher — zero third-party deps, Python 3.9+
pip install -e ".[http]"    # optional: the example requests-backed transport adapter
```

## Dispatch with an injectable transport

To gate *and then send*, wrap a transport. The transport is the only place network I/O lives, and it **defaults to `None` (dry-run / record)** — a passing gate records what would be sent; a failing gate sends nothing:

```python
from multichannel_preflight import OutboundDispatcher, OutboundAction

disp = OutboundDispatcher()  # transport=None -> dry-run
action = OutboundAction(channel="sms", recipient_id="rcpt-1", message="Hi")
out = disp.dispatch(action, recipient_timezone="Europe/London")
print(out.deferred, out.sent, out.transport_result)  # gate decides; nothing leaves in dry-run
```

Pass any object with a `send(action)` method (or a bare callable) to actually send; an unbranded `RequestsTransport` example adapter is included.

## What's here

- `preflight_linkedin` / `preflight_whatsapp` / `preflight_sms` / `preflight_social_dm` — the four gates.
- `PreflightResult` (frozen) + `PreflightReasonCode` (typed codes).
- `ChannelCadenceState` — the minimal per-recipient/per-channel cadence record the gates read.
- `OutboundDispatcher` + `OutboundAction` + `DispatchOutcome` — the preflight-gated dispatch with the injectable transport seam; `RequestsTransport` is the example adapter.

Full reference: [docs/API.md](docs/API.md). Module map + seams: [ARCHITECTURE.md](ARCHITECTURE.md). How to wire it into your system: [docs/FORKING.md](docs/FORKING.md).

## License

MIT — see [LICENSE](LICENSE).

<!-- POWERWEAVE-SEO:START -->

---

## About Powerweave Skunkworks

**Powerweave Skunkworks** is the **AI R&D division** of [Powerweave Software Services](https://powerweave.com) — a rapid-innovation lab that turns real-world product feedback into working, reusable, open-source building blocks. Working in parallel to the main engineering backlog, a lean, cross-functional team of product and technology specialists (UX, data, software engineering, and AI) fast-tracks high-priority ideas into validated modules ready for full-scale build-out.

**`multichannel-preflight`** is one such building block — a **de-domained, MIT-licensed, dependency-light** component extracted from Powerweave's internal R&D and engineered to be forked into any SaaS or enterprise product.

- 🧪 **Powerweave Skunkworks on GitHub** — the organization hosting this repository
- 🌐 **Powerweave** — https://powerweave.com
- 💼 **Powerweave on LinkedIn** — https://www.linkedin.com/company/powerweave

## About Powerweave

[Powerweave Software Services Pvt. Ltd.](https://powerweave.com) is a digital-transformation company founded in 2001 and headquartered in Mumbai, India. With **25+ years of experience**, **1,700+ professionals**, and **350+ global customers**, Powerweave builds platforms, processes, and teams across **enterprise eCommerce, AI-powered procurement, Microsoft Dynamics ERP, business services, and sustainability** — with a strong focus on **cutting-edge AI automation** that streamlines workflows, reduces manual errors, and accelerates decision-making. Powerweave is **ISO 27001:2013** certified.

**Explore Powerweave**
- 🌐 Website — https://powerweave.com
- 💼 LinkedIn — https://www.linkedin.com/company/powerweave
- 𝕏 Twitter / X — https://twitter.com/powerweave
- ▶️ YouTube — https://www.youtube.com/channel/UCE1t_rg38z4n5BAg29PDZFA
- 📘 Facebook — https://www.facebook.com/PowerweaveSoftwareSolutions/
- 🛒 Enterprise eCommerce — https://www.powerweave.com/solutions/enterprise-ecommerce/
- 📦 AI-Powered Procurement — https://www.powerweave.com/solutions/procurement/
- 🧮 Microsoft Dynamics ERP — https://www.powerweave.com/solutions/microsoft-dynamics-erp/
- 🌱 Snowkap — Sustainability — https://www.snowkap.com/
- 🎨 Powerweave Studio — https://www.powerweavestudio.com/
- 🧑‍💼 About Us & Leadership — https://www.powerweave.com/about-us/
- 🚀 Careers — https://www.powerweave.com/careers/

## Maintainers — Powerweave Skunkworks

- [Rajesh Patel](https://www.linkedin.com/in/rajesh-patel-7ba1164/)
- [Tarun Bhasin](https://www.linkedin.com/in/tarun-bhasin/)
- [Ayadi Mishra](https://www.linkedin.com/in/ayadimishra-climate-adaptation-and-ecosystem-restoration/)
- [Rahil Naik](https://www.linkedin.com/in/rahil-naik-b32244349/)

---
<sub><b>Keywords:</b> compliance · preflight · outbound · rate-limit · tcpa · quiet-hours · cadence · guardrails · Powerweave · Powerweave Skunkworks · AI R&D · open source · MIT · Python · forkable.</sub>

<!-- POWERWEAVE-SEO:END -->
