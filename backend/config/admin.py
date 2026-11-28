from typing import Any

from django.conf import settings
from django.contrib import admin
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect

from apps.accounts.two_step import PASSED_KEY


class BaithakAdminSite(admin.AdminSite):
    """Django's own admin login has no lockout, reCAPTCHA or two-step code, so it is replaced by
    the app's sign-in, and only staff whose session passed a two-step code get in
    (docs/security-review.md, finding 1)."""

    site_header = "Baithak admin"

    def has_permission(self, request: HttpRequest) -> bool:
        return super().has_permission(request) and request.session.get(PASSED_KEY) is True

    def login(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        return HttpResponseRedirect(f"{settings.FRONTEND_URL}/signin?next=/admin/")
