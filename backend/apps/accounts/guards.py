import hashlib
from typing import Any

from django.conf import settings
from django.core.cache import cache

from apps.core.limits import CONTACTS_PER_ADDRESS_PER_DAY

# Bots fill every field they find; people never see this one (it is hidden on the page).
HONEYPOT_FIELD = "website"


def caught_by_honeypot(data: Any) -> bool:
    return bool(data.get(HONEYPOT_FIELD))


def _failures_key(email: str) -> str:
    # Hashed so the cache never holds a list of email addresses.
    return "signin-failures:" + hashlib.sha256(email.encode()).hexdigest()


def account_locked(email: str) -> bool:
    return int(cache.get(_failures_key(email), 0)) >= settings.SIGNIN_MAX_FAILURES


def note_failure(email: str) -> None:
    key = _failures_key(email)
    # add() only sets the expiry on the first failure, so the window starts there and a steady
    # trickle of guesses can't keep extending it forever.
    cache.add(key, 0, timeout=settings.SIGNIN_LOCKOUT_SECONDS)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=settings.SIGNIN_LOCKOUT_SECONDS)


def clear_failures(email: str) -> None:
    cache.delete(_failures_key(email))


def _within(prefix: str, email: str, limit: int, seconds: int) -> bool:
    key = f"{prefix}:" + hashlib.sha256(email.lower().encode()).hexdigest()
    cache.add(key, 0, timeout=seconds)
    try:
        return cache.incr(key) <= limit
    except ValueError:
        cache.set(key, 1, timeout=seconds)
        return True


def allow_reset_request(email: str, per_hour: int = 3) -> bool:
    return _within("reset-requests", email, per_hour, 3600)


def contact_allowed(email: str) -> bool:
    """Spread over many addresses the IP throttle stops a sender; this stops one address
    being used to fill the inbox from many IPs."""
    return _within("contact", email, CONTACTS_PER_ADDRESS_PER_DAY, 24 * 3600)
