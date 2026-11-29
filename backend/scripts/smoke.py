"""A quick check that a running Baithak answers and sends its safety headers.

For any copy of the site: the end-to-end stack in CI, a local run, or a deploy if one ever
happens. Nothing is written; it only reads public pages and anonymous API answers.

    python scripts/smoke.py http://localhost:5174
"""

import argparse
import html
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class Page:
    status: int
    headers: dict[str, str]
    body: str


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: object, **_kwargs: object) -> None:
        return None


def fetch(base: str, path: str) -> Page:
    opener = urllib.request.build_opener(NoRedirect)
    # Only ever the http(s) base given on the command line, checked in main.
    request = urllib.request.Request(base + path)  # noqa: S310
    try:
        with opener.open(request, timeout=20) as response:
            body = response.read().decode(errors="replace")
            status, headers = response.status, dict(response.headers)
    except urllib.error.HTTPError as error:
        body = error.read().decode(errors="replace")
        status, headers = error.code, dict(error.headers)
    return Page(status, {k.lower(): v for k, v in headers.items()}, body)


CHECKS: list[tuple[str, str, Callable[[Page], bool]]] = [
    ("/health/", "health answers ok", lambda p: p.status == 200),
    ("/", "the web app loads", lambda p: p.status == 200 and '<div id="root">' in p.body),
    (
        "/",
        "the web app carries its CSP, with no inline scripts allowed",
        lambda p: (
            'http-equiv="Content-Security-Policy"' in p.body
            and "script-src 'self'" in html.unescape(p.body)
            and "'unsafe-inline' https" not in html.unescape(p.body)
        ),
    ),
    ("/robots.txt", "robots.txt keeps workspaces out", lambda p: "Disallow: /w/" in p.body),
    ("/sitemap.xml", "the sitemap lists public pages", lambda p: "/privacy</loc>" in p.body),
    ("/llms.txt", "llms.txt is served", lambda p: p.body.startswith("# Baithak")),
    (
        "/api/v1/auth/config/",
        "the API answers JSON, never cached",
        lambda p: (
            p.status == 200
            and isinstance(json.loads(p.body), dict)
            and p.headers.get("cache-control") == "no-store"
        ),
    ),
    (
        "/api/v1/auth/config/",
        "API answers can't load or run anything",
        lambda p: "default-src 'none'" in p.headers.get("content-security-policy", ""),
    ),
    (
        "/api/v1/auth/config/",
        "content types are never sniffed",
        lambda p: p.headers.get("x-content-type-options") == "nosniff",
    ),
    ("/api/v1/auth/me/", "nobody is signed in", lambda p: p.status == 204),
    (
        "/api/v1/workspaces/",
        "workspaces need a session",
        lambda p: p.status == 403,
    ),
    (
        "/admin/login/",
        "the admin has no password form; it sends people to the app's sign-in",
        lambda p: p.status in (301, 302) and "signin" in p.headers.get("location", ""),
    ),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("base", help="The site, like http://localhost:5174")
    base = parser.parse_args().base.rstrip("/")
    if not base.startswith(("http://", "https://")):
        parser.error("the address must start with http:// or https://")
    failed = 0
    for path, what, holds in CHECKS:
        try:
            ok = holds(fetch(base, path))
        except (OSError, ValueError) as error:
            ok, what = False, f"{what} ({error})"
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {path:24} {what}")
    print(f"{len(CHECKS) - failed} passed, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
