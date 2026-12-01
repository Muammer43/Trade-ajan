"""Domain exceptions mapped to HTTP responses without leaking internals."""
from __future__ import annotations


class QuantForgeError(Exception):
    status_code = 400
    code = "error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(QuantForgeError):
    status_code = 404
    code = "not_found"


class ValidationFailed(QuantForgeError):
    status_code = 422
    code = "validation_failed"


class DataUnavailableError(QuantForgeError):
    """No real data is available. Never answered with fabricated data."""

    status_code = 503
    code = "data_unavailable"


class ProviderNotConfigured(DataUnavailableError):
    code = "provider_not_configured"


class RiskRejected(QuantForgeError):
    status_code = 409
    code = "risk_rejected"


class UnknownInstrument(QuantForgeError):
    status_code = 422
    code = "unknown_instrument"


class AuthError(QuantForgeError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(QuantForgeError):
    status_code = 403
    code = "forbidden"


class RateLimited(QuantForgeError):
    status_code = 429
    code = "rate_limited"


class LiveTradingDisabled(QuantForgeError):
    status_code = 403
    code = "live_trading_disabled"
