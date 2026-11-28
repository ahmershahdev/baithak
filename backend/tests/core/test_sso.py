import pytest

from apps.core.addresses import is_public
from apps.core.roles import Role
from apps.core.sso import issuer_problem, must_use_provider


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.215.14", True),
        ("2606:4700:4700::1111", True),
        ("127.0.0.1", False),
        ("10.0.0.5", False),
        ("172.18.0.3", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),  # noqa: S104
        ("::1", False),
        ("fe80::1%eth0", False),
        ("fd00::1", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:93.184.215.14", True),
        ("224.0.0.1", False),
        ("ff0e::1", False),
        ("not an address", False),
    ],
)
def test_only_public_addresses_may_be_fetched(address: str, public: bool) -> None:
    assert is_public(address) is public


@pytest.mark.parametrize(
    ("required", "role", "proven", "held"),
    [
        (False, Role.MEMBER, False, False),
        (True, Role.MEMBER, False, True),
        (True, Role.MEMBER, True, False),
        (True, Role.ADMIN, False, True),
        (True, Role.GUEST, False, True),
        (True, Role.OWNER, False, False),
    ],
)
def test_who_must_sign_in_through_the_provider(
    required: bool, role: Role, proven: bool, held: bool
) -> None:
    assert must_use_provider(required=required, role=role, proven=proven) is held


@pytest.mark.parametrize(
    ("issuer", "fine"),
    [
        ("https://acme.okta.com", True),
        ("https://login.microsoftonline.com/tenant-id/v2.0", True),
        ("https://sso.acme.test/realms/staff", True),
        ("http://acme.okta.com", False),
        ("https://", False),
        ("acme.okta.com", False),
        ("https://acme.okta.com/?a=1", False),
        ("https://acme.okta.com/#top", False),
        ("https://user:pw@acme.okta.com", False),
    ],
)
def test_issuer_addresses(issuer: str, fine: bool) -> None:
    assert (issuer_problem(issuer) is None) is fine
