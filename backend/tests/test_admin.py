import pytest
from django.conf import settings
from django.test import Client

from apps.accounts import two_step
from tests.accounts.factories import make_user

pytestmark = pytest.mark.django_db


def staff_client(*, passed: bool) -> Client:
    client = Client()
    client.force_login(make_user(username="staff", is_staff=True, is_superuser=True))
    if passed:
        session = client.session
        session[two_step.PASSED_KEY] = True
        session.save()
    return client


def test_the_admin_has_no_password_form_of_its_own() -> None:
    response = Client().get("/admin/login/")

    assert response.status_code == 302
    assert response["Location"] == f"{settings.FRONTEND_URL}/signin?next=/admin/"
    assert Client().post("/admin/login/", {"username": "x", "password": "y"}).status_code == 302


def test_staff_who_skipped_two_step_are_kept_out() -> None:
    assert staff_client(passed=False).get("/admin/").status_code == 302


def test_staff_who_passed_two_step_get_in() -> None:
    assert staff_client(passed=True).get("/admin/").status_code == 200


def test_signing_in_with_a_code_opens_the_admin_and_a_password_alone_does_not() -> None:
    from rest_framework.test import APIClient

    from tests.accounts.test_two_step import code_for, second_step, sign_in, turn_on

    api = APIClient()
    staff = make_user(username="boss", is_staff=True, is_superuser=True)
    secret, _ = turn_on(api, staff)

    sign_in(api, staff)
    assert second_step(api, code_for(secret, 1)).status_code == 200
    assert api.get("/admin/").status_code == 200

    plain = make_user(username="plainstaff", is_staff=True, is_superuser=True)
    other = APIClient()
    assert sign_in(other, plain).status_code == 200
    assert other.get("/admin/").status_code == 302
