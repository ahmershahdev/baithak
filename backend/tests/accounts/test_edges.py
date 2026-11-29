"""Rare paths in accounts: races between two requests, a missing channel layer, providers that
answer badly, and rows that are gone by the time a task runs."""

import json
import socket
import ssl
import time
from types import SimpleNamespace
from typing import Any

import pytest
from django.contrib.auth.signals import user_logged_in
from django.core.cache import cache
from django.db import IntegrityError
from django.utils import timezone
from joserfc import jwt
from joserfc.jwk import RSAKey

from apps.accounts import devices, external, guards, lockout, oidc, tasks, two_step
from apps.accounts.models import ContactMessage, Device, ExternalIdentity, User
from apps.accounts.serializers import PasswordResetConfirmSerializer
from apps.accounts.validators import StrongPasswordValidator
from tests.accounts.factories import make_user

pytestmark = pytest.mark.django_db

KEY = RSAKey.generate_key(2048, parameters={"kid": "k1", "alg": "RS256"})
PROVIDER = oidc.Provider(
    key="acme",
    issuers=("https://id.acme.example",),
    client_id="baithak",
    client_secret="secret",
    authorize_url="https://id.acme.example/authorize",
    exchange_url="https://id.acme.example/token",
    jwks_url="https://id.acme.example/keys",
)


class TestDevices:
    def test_a_sign_in_without_a_request_makes_no_device(self) -> None:
        user = make_user()
        user_logged_in.send(sender=User, request=None, user=user)
        assert not Device.objects.filter(user=user).exists()

    def test_ending_every_device_with_none_to_keep(self, monkeypatch: pytest.MonkeyPatch) -> None:
        user = make_user()
        Device.objects.create(user=user, last_seen_at=user.date_joined)
        told: list[Any] = []
        monkeypatch.setattr(devices, "_tell_sockets", lambda *args: told.append(args))
        assert devices.end_others(user, None) == 1
        assert told

    def test_nothing_to_end_tells_no_socket(self, monkeypatch: pytest.MonkeyPatch) -> None:
        told: list[Any] = []
        monkeypatch.setattr(devices, "_tell_sockets", lambda *args: told.append(args))
        assert devices.end_others(make_user(), None) == 0
        assert told == []

    def test_without_a_channel_layer_sockets_are_not_told(
        self, monkeypatch: pytest.MonkeyPatch, django_capture_on_commit_callbacks: Any
    ) -> None:
        monkeypatch.setattr(devices, "get_channel_layer", lambda: None)
        with django_capture_on_commit_callbacks(execute=True):
            devices._tell_sockets(1, None)


class TestExternalAccounts:
    def test_a_taken_handle_tries_digits_then_gives_up(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(external, "check_handle", lambda handle: "taken")
        assert external._free_handle("amna@example.com").startswith("member")

    def test_the_second_try_at_a_handle_can_win(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = iter(["taken", "taken", None])
        monkeypatch.setattr(external, "check_handle", lambda handle: next(answers))
        assert external._free_handle("amna@example.com").startswith("amna")

    def test_a_race_to_link_uses_the_winners_link(self, monkeypatch: pytest.MonkeyPatch) -> None:
        winner = make_user()

        def lose(provider: str, subject: str, claims: dict[str, Any]) -> User:
            ExternalIdentity.objects.create(user=winner, provider=provider, subject=subject)
            raise IntegrityError

        monkeypatch.setattr(external, "_link", lose)
        assert external.account_for("google", {"sub": "s1"}) == winner

    def test_a_locked_account_is_not_signed_in(self, monkeypatch: pytest.MonkeyPatch) -> None:
        user = make_user()
        ExternalIdentity.objects.create(user=user, provider="google", subject="s2")
        monkeypatch.setattr(lockout, "blocked", lambda user: True)
        with pytest.raises(external.NotAllowed, match="locked"):
            external.account_for("google", {"sub": "s2"})

    def test_a_race_to_link_a_company_identity(self, monkeypatch: pytest.MonkeyPatch) -> None:
        winner = make_user()
        ExternalIdentity.objects.create(user=winner, provider="acme", subject="c1")
        real = ExternalIdentity.objects

        class LostRace:
            """Saw no link when it looked; the other request's link was there by the insert."""

            def select_related(self, *fields: str) -> Any:
                return SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: None))

            def create(self, **fields: Any) -> ExternalIdentity:
                raise IntegrityError

            def get(self, **fields: Any) -> ExternalIdentity:
                return real.get(**fields)

        monkeypatch.setattr(external, "ExternalIdentity", SimpleNamespace(objects=LostRace()))
        assert external.company_account("acme", {"sub": "c1"}, make_user()) == winner

    def test_a_company_sign_in_without_an_email(self) -> None:
        with pytest.raises(external.NotAllowed, match="no_email"):
            external.company_account("acme", {"sub": "c2"}, None)

    def test_confirming_an_address_that_now_has_an_account(self) -> None:
        user = make_user()
        with pytest.raises(external.NotAllowed, match="link"):
            external.create_confirmed("acme", "c3", user.email, "Amna")

    def test_confirming_an_identity_linked_meanwhile(self) -> None:
        ExternalIdentity.objects.create(user=make_user(), provider="acme", subject="c4")
        with pytest.raises(external.NotAllowed, match="link"):
            external.create_confirmed("acme", "c4", "new@example.com", "Amna")

    def test_handles_lost_three_times_in_a_row(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def taken(**fields: Any) -> User:
            raise IntegrityError

        monkeypatch.setattr(User.objects, "create_user", taken)
        with pytest.raises(external.NotAllowed, match="failed"):
            external._create("new@example.com", "Amna")


class FakeConnection:
    def __init__(self, body: bytes = b"{}", error: Exception | None = None) -> None:
        self.body, self.error, self.closed = body, error, False
        self.sent: tuple[Any, ...] | None = None

    def __call__(self, host: str, port: int, timeout: int) -> "FakeConnection":
        self.host, self.port = host, port
        return self

    def request(self, method: str, target: str, body: str | None, headers: dict[str, str]) -> None:
        if self.error:
            raise self.error
        self.sent = (method, target, body, headers)

    def getresponse(self) -> "FakeConnection":
        return self

    def read(self, limit: int) -> bytes:
        return self.body[:limit]

    def close(self) -> None:
        self.closed = True


class TestFetchingFromProviders:
    def test_only_https_is_fetched(self) -> None:
        with pytest.raises(oidc.Refused, match="https"):
            oidc._fetch_json("http://id.acme.example/keys")

    def test_a_form_is_posted_and_json_comes_back(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = FakeConnection(json.dumps({"ok": True}).encode())
        monkeypatch.setattr(oidc, "_PublicOnly", fake)
        assert oidc._fetch_json("https://id.acme.example/token?x=1", {"code": "c"}) == {"ok": True}
        assert fake.sent is not None
        assert fake.sent[:3] == ("POST", "/token?x=1", "code=c")
        assert fake.closed

    def test_a_get_goes_to_the_root_when_there_is_no_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = FakeConnection()
        monkeypatch.setattr(oidc, "_PublicOnly", fake)
        oidc._fetch_json("https://id.acme.example")
        assert fake.sent is not None
        assert fake.sent[:2] == ("GET", "/")

    def test_an_oversized_answer_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            oidc, "_PublicOnly", FakeConnection(b"1" * (oidc.MAX_RESPONSE_BYTES + 1))
        )
        with pytest.raises(oidc.Refused, match="too large"):
            oidc._fetch_json("https://id.acme.example/keys")

    def test_a_network_failure_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(oidc, "_PublicOnly", FakeConnection(error=OSError("down")))
        with pytest.raises(oidc.Refused, match="down"):
            oidc._fetch_json("https://id.acme.example/keys")

    def test_a_private_address_is_never_connected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("10.0.0.5", 443))]
        )
        with pytest.raises(OSError, match="not a public one"):
            oidc._PublicOnly("id.acme.example", 443, timeout=1).connect()

    def test_a_public_address_is_connected_with_tls_1_2_or_newer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 443))]
        )
        reached: list[Any] = []

        def connect(*args: Any) -> str:
            reached.append(args)
            return "raw"

        monkeypatch.setattr(socket, "create_connection", connect)

        class Context:
            minimum_version = None

            def wrap_socket(self, raw: str, server_hostname: str) -> str:
                reached.append((raw, server_hostname, self.minimum_version))
                return "tls"

        monkeypatch.setattr(ssl, "create_default_context", Context)
        connection = oidc._PublicOnly("id.acme.example", 443, timeout=1)
        connection.connect()
        assert reached[0][0] == ("93.184.216.34", 443)
        assert reached[1] == ("raw", "id.acme.example", ssl.TLSVersion.TLSv1_2)
        assert connection.sock == "tls"


class TestTokens:
    def token(self, **claims: Any) -> str:
        now = int(time.time())
        payload = {
            "iss": "https://id.acme.example",
            "aud": "baithak",
            "sub": "s",
            "iat": now,
            "exp": now + 600,
            "nonce": "n",
        } | claims
        return jwt.encode({"alg": "RS256", "kid": "k1"}, payload, KEY)

    @pytest.fixture(autouse=True)
    def keys(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(oidc, "_fetch_json", lambda url, form=None: {"keys": [KEY.as_dict()]})

    def test_a_token_for_several_apps_needs_this_one_as_its_party(self) -> None:
        with pytest.raises(oidc.Refused, match="another app"):
            oidc.verify(PROVIDER, self.token(aud=["baithak", "other"], azp="other"), "n")

    def test_a_token_for_several_apps_naming_this_one_passes(self) -> None:
        claims = oidc.verify(PROVIDER, self.token(aud=["baithak", "other"], azp="baithak"), "n")
        assert claims["sub"] == "s"

    def test_an_exchange_without_an_id_token(
        self, monkeypatch: pytest.MonkeyPatch, rf: Any
    ) -> None:
        request = rf.get("/")
        request.session = {
            "oidc:st": {
                "provider": "acme",
                "until": time.time() + 60,
                "verifier": "v",
                "nonce": "n",
                "next": "/",
            }
        }
        monkeypatch.setattr(oidc, "_fetch_json", lambda url, form=None: {"access_token": "a"})
        with pytest.raises(oidc.Refused, match="did not send"):
            oidc.finish(request, PROVIDER, "code", "st")


class TestGuards:
    def test_clearing_failures(self) -> None:
        guards.note_failure("a@example.com")
        guards.clear_failures("a@example.com")
        assert not guards.account_locked("a@example.com")

    def test_a_counter_that_expired_between_add_and_incr(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def gone(key: str) -> int:
            raise ValueError

        monkeypatch.setattr(cache, "incr", gone)
        assert guards.allow_reset_request("a@example.com")


class TestSmallPieces:
    def test_two_step_confirm_and_check_without_a_row(self) -> None:
        user = make_user()
        assert two_step.confirm(user, "123456") is None
        assert two_step.check(user, "123456") is None

    def test_the_password_rules_read_as_help_text(self) -> None:
        assert StrongPasswordValidator().get_help_text().startswith("Use ")

    def test_a_reset_needs_an_email_or_a_link(self) -> None:
        serializer = PasswordResetConfirmSerializer(data={"code": "123456", "password": "x"})
        assert not serializer.is_valid()
        assert serializer.errors["email"] == ["Enter your email."]

    def test_tasks_for_rows_that_are_gone_do_nothing(self) -> None:
        tasks.send_lockout_email(999_999, "locked")
        tasks.send_password_changed_email(999_999)
        tasks.send_contact_message(999_999)
        tasks.send_two_step_email(999_999, "enabled")

    def test_a_contact_message_already_sent_is_not_sent_again(self) -> None:
        sent = ContactMessage.objects.create(
            name="Amna", email="a@example.com", message="hello there", sent_at=timezone.now()
        )
        tasks.send_contact_message(sent.pk)

    def test_pruning_devices_runs(self) -> None:
        tasks.prune_devices()
