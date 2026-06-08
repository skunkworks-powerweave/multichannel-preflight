"""Smoke test: the package and every public symbol import cleanly."""


def test_package_imports():
    import multichannel_preflight  # noqa: F401

    assert multichannel_preflight.__version__


def test_public_symbols_present():
    import multichannel_preflight as mp

    for name in (
        "preflight_linkedin",
        "preflight_whatsapp",
        "preflight_sms",
        "preflight_social_dm",
        "PreflightResult",
        "PreflightReasonCode",
        "ChannelCadenceState",
        "VALID_CHANNELS",
        "InvalidChannelConfig",
        "OutboundAction",
        "OutboundDispatcher",
        "DispatchOutcome",
        "Transport",
        "RequestsTransport",
        "LINKEDIN_CADENCE_DAYS",
        "WHATSAPP_CUSTOMER_CARE_WINDOW_HOURS",
        "SMS_QUIET_HOURS_START",
        "SMS_QUIET_HOURS_END",
        "SOCIAL_DM_DAILY_LIMITS",
        "SOCIAL_DM_DEFAULT_DAILY_LIMIT",
    ):
        assert hasattr(mp, name), f"missing public symbol: {name}"
        assert name in mp.__all__, f"{name} not exported in __all__"
