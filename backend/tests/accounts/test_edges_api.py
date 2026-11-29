"""Account endpoints on their rarer paths: races, refused robot checks and unknown names."""

from typing import Any

import pytest
from django.db import IntegrityError
from rest_framework.test import APIClient

from apps.accounts import captcha
from apps.accounts.captcha import Verdict
from apps.accounts.models import User
from apps.accounts.serializers import SignUpSerializer
from tests.accounts.factories import make_user
from tests.accounts.test_two_step import turn_on

pytestmark = pytest.mark.django_db

AUTH = "/api/v1/auth/"


@pytest.fixture
def robots_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(captcha, "verify", lambda *args: Verdict.DENY)


def test_a_sign_up_racing_another_for_the_same_handle(
    api: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_user(username="amna")

    def lose(**fields: Any) -> User:
        raise IntegrityError

    monkeypatch.setattr(User.objects, "create_user", lose)
    body = {"email": "new@example.com", "username": "amna", "password": "Chai-At-Four-42"}
    # The serializer finds the handle taken first, so pretend it was free when it looked.
    monkeypatch.setattr(SignUpSerializer, "validate_username", lambda self, value: value)
    response = api.post(f"{AUTH}signup/", body, format="json")
    assert response.status_code == 400
    assert response.json() == {"username": ["This handle is taken."]}


def test_a_sign_up_racing_another_for_the_same_email(
    api: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def lose(**fields: Any) -> User:
        raise IntegrityError

    monkeypatch.setattr(User.objects, "create_user", lose)
    body = {"email": "new@example.com", "username": "fresh", "password": "Chai-At-Four-42"}
    response = api.post(f"{AUTH}signup/", body, format="json")
    assert response.status_code == 202


def test_two_step_setup_when_it_is_already_on(api: APIClient) -> None:
    user = make_user()
    turn_on(api, user)
    api.force_authenticate(user)
    response = api.post(f"{AUTH}two-step/setup/")
    assert response.status_code == 400


def test_new_recovery_codes_need_the_password(api: APIClient) -> None:
    user = make_user()
    turn_on(api, user)
    api.force_authenticate(user)
    response = api.post(
        f"{AUTH}two-step/recovery-codes/",
        {"password": "Not-The-Password-1", "code": "123456"},
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.usefixtures("robots_refused")
@pytest.mark.parametrize(
    ("path", "body"),
    [
        (f"{AUTH}password-reset/", {"email": "a@example.com"}),
        ("/api/v1/contact/", {"name": "Amna", "email": "a@example.com", "message": "Hello there!"}),
    ],
)
def test_a_refused_robot_check(api: APIClient, path: str, body: dict[str, str]) -> None:
    response = api.post(path, body, format="json")
    assert response.status_code == 400


def test_a_reset_code_for_an_address_with_no_account(api: APIClient) -> None:
    response = api.post(
        f"{AUTH}password-reset/confirm/",
        {"email": "nobody@example.com", "code": "123456", "password": "Lamp-Lit-Room-77"},
        format="json",
    )
    assert response.status_code == 400


def test_availability_of_an_email_alone(api: APIClient) -> None:
    response = api.post(f"{AUTH}availability/", {"email": "free@example.com"}, format="json")
    assert response.json() == {"email": {"available": True, "message": ""}}


def test_an_unknown_provider(api: APIClient) -> None:
    assert api.get(f"{AUTH}oidc/nowhere/start/").status_code == 404


def test_coming_back_from_an_unknown_provider(api: APIClient) -> None:
    assert api.get(f"{AUTH}oidc/nowhere/callback/").status_code == 404
