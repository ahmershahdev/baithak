"""Company sign-in rules: when a workspace's own identity provider must be used, and which
issuer addresses can be connected."""

from urllib.parse import urlsplit

from apps.core.roles import Role


def must_use_provider(*, required: bool, role: Role, proven: bool) -> bool:
    """Owners are never held back, so a broken provider setup can't lock everyone out."""
    return required and role is not Role.OWNER and not proven


def issuer_problem(issuer: str) -> str | None:
    """Why an issuer address can't be used, or None. OpenID Connect Discovery 1.0, section 2:
    https, no query or fragment."""
    parts = urlsplit(issuer)
    if parts.scheme != "https" or not parts.hostname:
        return "Use the provider's https address."
    if parts.query or parts.fragment or parts.username or parts.password:
        return "Leave out anything after ? or #, and any user name."
    return None
