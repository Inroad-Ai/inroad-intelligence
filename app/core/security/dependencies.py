from __future__ import annotations

from app.core.security.service_auth import ServiceScope, require_service_caller
from app.core.settings import settings


def caller_for(scope: ServiceScope):  # type: ignore[no-untyped-def]
    """inroad-api authenticated for `scope`; the allow-list is read per request."""
    return require_service_caller(scope, lambda: settings.intelligence_callers)


def admin_caller_for(scope: ServiceScope):  # type: ignore[no-untyped-def]
    """The separately-keyed private admin deployment only."""
    return require_service_caller(scope, lambda: settings.admin_callers)
