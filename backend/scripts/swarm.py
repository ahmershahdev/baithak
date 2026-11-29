"""Fifteen simulated people using, and abusing, a running Baithak at once.

Run with `npm run swarm` (Compose profile "swarm"): it talks to `backend-swarm` over HTTP and
WebSockets only, like real clients, each person with their own cookies and their own address.
Every scenario states what should happen and checks what did; the run ends with a table, a
stress summary and exit code 1 if anything broke.

    python scripts/swarm.py --base http://backend-swarm:8002 --mail var/swarm-mail
"""

import argparse
import asyncio
import http.cookiejar
import io
import json
import math
import re
import secrets
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Awaitable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import websockets

EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$" + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
PACE = secrets.SystemRandom()
PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10\x00\x00\x00\x10\x08\x02"


async def drain(ws: Any) -> None:
    async for _frame in ws:
        pass


async def pong(ws: Any) -> bool:
    async for frame in ws:
        if json.loads(frame).get("type") == "pong":
            return True
    return False


def password() -> str:
    return f"TQ-ab-{secrets.token_hex(8)}-77"


@dataclass
class Answer:
    status: int
    body: Any


class Person:
    """One simulated person: a cookie jar, an address of their own, and a name."""

    def __init__(self, base: str, label: str, number: int) -> None:
        self.base = base
        self.label = label
        tag = secrets.token_hex(3)
        self.handle = f"{label}{tag}"
        self.email = f"{self.handle}@swarm.example"
        self.password = password()
        self.ip = f"10.20.{number // 250}.{number % 250 + 1}"
        self.id = 0
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def cookie(self, name: str) -> str:
        return next((c.value or "" for c in self.jar if c.name == name), "")

    def _call(
        self, method: str, path: str, data: Any = None, files: tuple[str, bytes] | None = None
    ) -> Answer:
        headers = {
            "X-Forwarded-For": self.ip,
            "Origin": self.base,
            "Referer": self.base + "/",
            "X-CSRFToken": self.cookie("csrftoken"),
        }
        payload: bytes | None = None
        if files is not None:
            boundary = secrets.token_hex(12)
            name, content = files
            payload = (
                (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                    f'filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
                ).encode()
                + content
                + f"\r\n--{boundary}--\r\n".encode()
            )
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif data is not None:
            payload = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        # Only ever the http(s) base given on the command line, checked in main.
        url = self.base + path
        request = urllib.request.Request(url, payload, headers, method=method)  # noqa: S310
        try:
            with self.opener.open(request, timeout=60) as response:
                raw = response.read()
                status = response.status
        except urllib.error.HTTPError as error:
            raw, status = error.read(), error.code
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            body = raw
        return Answer(status, body)

    async def call(self, method: str, path: str, data: Any = None, **kw: Any) -> Answer:
        return await asyncio.to_thread(self._call, method, path, data, kw.get("files"))

    async def socket(self, slug: str) -> Any:
        cookies = "; ".join(f"{c.name}={c.value}" for c in self.jar)
        url = self.base.replace("http", "ws", 1) + f"/ws/workspaces/{slug}/"
        return await websockets.connect(
            url,
            origin=self.base,  # type: ignore[arg-type]
            additional_headers={"Cookie": cookies, "X-Forwarded-For": self.ip},
            open_timeout=30,
        )


@dataclass
class Check:
    who: str
    what: str
    expected: str
    observed: str
    ok: bool


@dataclass
class Swarm:
    base: str
    mail: Path
    checks: list[Check] = field(default_factory=list)
    latencies: list[float] = field(default_factory=list)
    slug: str = ""
    general: int = 0

    def check(self, who: Person, what: str, expected: str, observed: str, ok: bool) -> None:
        self.checks.append(Check(who.label, what, expected, observed, ok))

    async def mail_to(self, address: str, subject: str) -> str:
        for _ in range(120):
            for file in sorted(self.mail.glob("*")):
                for message in file.read_text(errors="replace").split("-" * 79):
                    if f"To: {address}" in message.splitlines() and subject in message:
                        return message
            await asyncio.sleep(0.5)
        raise RuntimeError(f"no mail to {address} about {subject}")

    async def join_up(self, person: Person) -> None:
        await person.call("GET", "/api/v1/auth/csrf/")
        answer = await person.call(
            "POST",
            "/api/v1/auth/signup/",
            {"email": person.email, "username": person.handle, "password": person.password},
        )
        if answer.status != 202:
            raise RuntimeError(f"{person.label} sign-up: {answer.status} {answer.body}")
        mail = await self.mail_to(person.email, "Confirm your email")
        found = re.search(r"uid=([\w-]+)&token=([\w-]+)", mail)
        if found is None:
            raise RuntimeError(f"no confirmation link for {person.label}")
        answer = await person.call(
            "POST", "/api/v1/auth/verify-email/", {"uid": found[1], "token": found[2]}
        )
        person.id = answer.body["id"]

    async def invite(self, owner: Person, person: Person) -> None:
        await owner.call(
            "POST",
            f"/api/v1/workspaces/{self.slug}/invitations/",
            {"email": person.email, "role": "member"},
        )
        mail = await self.mail_to(person.email, "invited you")
        found = re.search(r"token=([\w-]+)", mail)
        if found is None:
            raise RuntimeError(f"no invitation link for {person.label}")
        answer = await person.call("POST", "/api/v1/invitations/accept/", {"token": found[1]})
        if answer.status != 200:
            raise RuntimeError(f"{person.label} accept: {answer.status} {answer.body}")

    def messages_url(self, channel: int | None = None) -> str:
        return f"/api/v1/workspaces/{self.slug}/channels/{channel or self.general}/messages/"

    # Scenarios. Each takes its people and records what it saw.

    async def chatters(self, people: list[Person], rounds: int) -> None:
        """Ordinary use under load: everyone posts, replies and reacts; every message must
        reach every open socket, and is timed from send to the last arrival."""
        sockets = [await p.socket(self.slug) for p in people]
        sent: dict[str, float] = {}
        arrivals: dict[str, set[int]] = {}
        stop = asyncio.Event()

        async def listen(index: int, ws: Any) -> None:
            while not stop.is_set():
                try:
                    frame = json.loads(await asyncio.wait_for(ws.recv(), 1))
                except TimeoutError:
                    continue
                if frame.get("type") == "message":
                    body = frame["message"].get("body", "")
                    # Reactions and replies resend a message; count each socket once.
                    if body in sent and index not in arrivals.setdefault(body, set()):
                        arrivals[body].add(index)
                        if len(arrivals[body]) == len(people):
                            self.latencies.append((time.perf_counter() - sent[body]) * 1000)

        listeners = [asyncio.create_task(listen(n, ws)) for n, ws in enumerate(sockets)]
        await asyncio.sleep(1)
        failures = 0

        async def talk(person: Person) -> None:
            nonlocal failures
            for n in range(rounds):
                text = f"{person.label} says {n} {secrets.token_hex(3)}"
                sent[text] = time.perf_counter()
                answer = await person.call("POST", self.messages_url(), {"body": text})
                if answer.status != 201:
                    failures += 1
                    continue
                seq = answer.body["seq"]
                if n % 5 == 0:
                    await person.call(
                        "POST", f"{self.messages_url()}{seq}/replies/", {"body": "agreed"}
                    )
                    await person.call(
                        "POST", f"{self.messages_url()}{seq}/reactions/", {"emoji": "✅"}
                    )
                await asyncio.sleep(PACE.uniform(0.2, 0.8))

        await asyncio.gather(*(talk(p) for p in people))
        await asyncio.sleep(3)
        stop.set()
        await asyncio.gather(*listeners)
        for ws in sockets:
            await ws.close()
        total = len(people) * rounds
        complete = sum(1 for body in sent if len(arrivals.get(body, ())) == len(people))
        self.check(
            people[0],
            f"{len(people)} people post {total} messages with replies and reactions",
            "every message saved and on every open socket",
            f"{total - failures} saved, {complete} reached all {len(people)} sockets",
            failures == 0 and complete == total,
        )

    async def flooder(self, person: Person) -> None:
        """Posting as fast as possible: the post throttle (120 a minute) must stop it."""
        statuses = await asyncio.gather(
            *(person.call("POST", self.messages_url(), {"body": f"flood {n}"}) for n in range(160))
        )
        accepted = sum(1 for a in statuses if a.status == 201)
        limited = sum(1 for a in statuses if a.status == 429)
        self.check(
            person,
            "160 messages fired at once",
            "about 120 saved (DRF's counter is not atomic), the rest 429",
            f"{accepted} saved, {limited} refused with 429",
            accepted <= 130 and limited > 0 and accepted + limited == 160,
        )

    async def duplicate_send(self, person: Person) -> None:
        """A retried send with the same client_id must not post twice, even in parallel."""
        client_id = secrets.token_hex(8)
        answers = await asyncio.gather(
            *(
                person.call(
                    "POST", self.messages_url(), {"body": "only once", "client_id": client_id}
                )
                for _ in range(6)
            )
        )
        seqs = {a.body["seq"] for a in answers if a.status in (200, 201)}
        self.check(
            person,
            "6 parallel sends with one client_id",
            "one message",
            f"{len(seqs)} distinct message(s), statuses {sorted({a.status for a in answers})}",
            len(seqs) == 1,
        )

    async def socket_flood(self, person: Person) -> None:
        """More sockets than allowed, then more frames than allowed on one."""
        opened, refused = [], 0
        for _ in range(25):
            try:
                ws = await person.socket(self.slug)
                await asyncio.wait_for(ws.recv(), 5)
                opened.append(ws)
            except Exception:
                refused += 1
        alive = 0
        for ws in opened:
            try:
                await ws.send(json.dumps({"type": "ping"}))
                await asyncio.wait_for(ws.recv(), 3)
                alive += 1
            except Exception:  # noqa: S112 - a socket the server closed counts as not alive
                continue
        self.check(
            person,
            "25 sockets opened",
            "at most 20 stay open",
            f"{alive} open, {25 - alive} refused or closed",
            alive <= 20,
        )
        for ws in opened:
            await ws.close()
        ws = await person.socket(self.slug)
        try:
            for _ in range(60):
                await ws.send(json.dumps({"type": "ping"}))
            await asyncio.wait_for(drain(ws), 15)
        except (websockets.ConnectionClosed, TimeoutError):
            # The close code below says whether the server cut it off, which is the point.
            await ws.close()
        self.check(
            person,
            "60 frames in a burst on one socket",
            "closed with 4429",
            f"closed with {ws.close_code}",
            ws.close_code == 4429,
        )
        await asyncio.sleep(11)
        big = await person.socket(self.slug)
        await asyncio.wait_for(big.recv(), 5)
        await big.send("x" * 5000)
        await big.send(json.dumps({"type": "ping"}))
        try:
            answer = await asyncio.wait_for(pong(big), 5)
        except (websockets.ConnectionClosed, TimeoutError):
            answer = False
        await big.close()
        self.check(
            person,
            "a 5000-character frame, then a ping",
            "frame dropped unread, socket still answers",
            "pong" if answer else f"no pong, closed with {big.close_code}",
            answer,
        )

    async def bad_files(self, person: Person) -> None:
        """Broken, infected, disguised and oversized files: none may become downloadable."""
        bomb = io.BytesIO()
        with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("zeros.bin", b"\0" * (40 * 1024 * 1024))
        cases = [
            ("cut.png", PNG_HEADER + b"\0" * 30),
            ("eicar.txt", EICAR),
            ("invoice.pdf", b"%PDF-1.7\n<< /S /JavaScript /JS (app.alert(1)) >>\n%%EOF\n"),
            ("bomb.zip", bomb.getvalue()),
            ("photo.png", b"MZ\x90\x00 this is really a program"),
        ]
        url = f"/api/v1/workspaces/{self.slug}/channels/{self.general}/files/"
        for name, content in cases:
            answer = await person.call("POST", url, files=(name, content))
            if answer.status != 201:
                self.check(
                    person,
                    f"upload {name}",
                    "refused or never downloadable",
                    f"upload refused with {answer.status}",
                    answer.status in (400, 413),
                )
                continue
            sent = await person.call(
                "POST",
                self.messages_url(),
                {"body": f"file {name}", "attachments": [answer.body["id"]]},
            )
            seq = sent.body["seq"]
            attachment: dict[str, Any] = {}
            for _ in range(40):
                page = await person.call("GET", self.messages_url(), None)
                found = [m for m in page.body["messages"] if m["seq"] == seq]
                attachment = found[0]["attachments"][0] if found else {}
                if attachment.get("scan") != "pending":
                    break
                await asyncio.sleep(0.5)
            self.check(
                person,
                f"upload {name}",
                "refused, no download link",
                f"scan {attachment.get('scan')}, link {'yes' if attachment.get('url') else 'no'}"
                f", note: {attachment.get('scan_note') or '-'}",
                attachment.get("scan") not in ("clean", "pending") and not attachment.get("url"),
            )
        huge = b"\0" * (25 * 1024 * 1024 + 1)
        answer = await person.call("POST", url, files=("huge.bin", huge))
        self.check(
            person,
            "upload a 25 MB + 1 byte file",
            "refused",
            f"status {answer.status}",
            answer.status in (400, 413),
        )

    async def same_identity(self, people: list[Person]) -> None:
        """Several people racing for one handle, and for one email: one account each."""
        handle = f"chai{secrets.token_hex(3)}"
        for p in people:
            await p.call("GET", "/api/v1/auth/csrf/")
        answers = await asyncio.gather(
            *(
                p.call(
                    "POST",
                    "/api/v1/auth/signup/",
                    {
                        "email": f"{p.handle}x@swarm.example",
                        "username": handle,
                        "password": password(),
                    },
                )
                for p in people
            )
        )
        won = sum(1 for a in answers if a.status == 202)
        taken = sum(1 for a in answers if a.status == 400)
        self.check(
            people[0],
            f"{len(people)} sign-ups race for @{handle}",
            "exactly one gets it",
            f"{won} accepted, {taken} told it is taken",
            won == 1 and taken == len(people) - 1,
        )
        email = f"twin{secrets.token_hex(3)}@swarm.example"
        answers = await asyncio.gather(
            *(
                p.call(
                    "POST",
                    "/api/v1/auth/signup/",
                    {
                        "email": email,
                        "username": f"twin{secrets.token_hex(4)}",
                        "password": password(),
                    },
                )
                for p in people
            )
        )
        same = len({(a.status, json.dumps(a.body, sort_keys=True)) for a in answers}) == 1
        mails = 0
        for _ in range(20):
            mails = sum(
                1
                for f in self.mail.glob("*")
                for m in f.read_text(errors="replace").split("-" * 79)
                if f"To: {email}" in m.splitlines()
            )
            if mails >= len(people):
                break
            await asyncio.sleep(0.5)
        confirm = sum(
            1
            for f in self.mail.glob("*")
            for m in f.read_text(errors="replace").split("-" * 79)
            if f"To: {email}" in m.splitlines() and "Confirm your email" in m
        )
        self.check(
            people[0],
            f"{len(people)} sign-ups race for one email",
            "same answer to all, one account (one confirmation mail)",
            f"answers identical: {same}, confirmation mails: {confirm}",
            same and confirm == 1,
        )

    async def brute_force(self, attacker: Person, victim: Person) -> None:
        """Wrong passwords from many addresses: the account locks, even for the right one."""
        await attacker.call("GET", "/api/v1/auth/csrf/")
        statuses = []
        for n in range(5):
            attacker.ip = f"10.99.0.{n + 1}"
            answer = await attacker.call(
                "POST", "/api/v1/auth/signin/", {"email": victim.email, "password": password()}
            )
            statuses.append(answer.status)
        attacker.ip = "10.99.0.50"
        right = await attacker.call(
            "POST", "/api/v1/auth/signin/", {"email": victim.email, "password": victim.password}
        )
        locked_mail = await self.mail_to(victim.email, "locked")
        self.check(
            attacker,
            "5 wrong passwords from 5 addresses, then the right one",
            "locked after 3; right password refused; owner emailed",
            f"statuses {statuses}, right password {right.status}, "
            f"mail {'sent' if locked_mail else 'missing'}",
            right.status in (400, 429) and bool(locked_mail),
        )

    async def ip_throttle(self, person: Person) -> None:
        """One address hammering sign-in: 10 a minute, then 429."""
        await person.call("GET", "/api/v1/auth/csrf/")
        statuses = []
        for _ in range(14):
            answer = await person.call(
                "POST",
                "/api/v1/auth/signin/",
                {"email": f"nobody{secrets.token_hex(2)}@swarm.example", "password": password()},
            )
            statuses.append(answer.status)
        self.check(
            person,
            "14 sign-in attempts from one address in seconds",
            "429 after 10",
            f"first 429 at attempt {statuses.index(429) + 1 if 429 in statuses else 'never'}",
            429 in statuses and statuses.index(429) <= 10,
        )

    async def reset_guess(self, person: Person, victim: Person) -> None:
        """Guessing a reset code: three tries spend it, so the real code stops working."""
        await person.call("GET", "/api/v1/auth/csrf/")
        await person.call("POST", "/api/v1/auth/password-reset/", {"email": victim.email})
        mail = await self.mail_to(victim.email, "is your Baithak reset code")
        code = re.search(r"^ {4}(\d{6})$", mail, re.M)
        if code is None:
            raise RuntimeError("no reset code in the mail")
        guesses = []
        for _ in range(3):
            wrong = f"{(int(code[1]) + PACE.randint(1, 999)) % 1_000_000:06d}"
            answer = await person.call(
                "POST",
                "/api/v1/auth/password-reset/confirm/",
                {"email": victim.email, "code": wrong, "password": password()},
            )
            guesses.append(answer.status)
        real = await person.call(
            "POST",
            "/api/v1/auth/password-reset/confirm/",
            {"email": victim.email, "code": code[1], "password": password()},
        )
        self.check(
            person,
            "3 wrong reset codes, then the real one",
            "code spent; real one refused",
            f"guesses {guesses}, real code {real.status}",
            real.status != 200,
        )

    async def intruder(self, owner: Person, member: Person, outsider: Person) -> None:
        """A member without access to a private channel, and someone outside the workspace."""
        made = await owner.call(
            "POST",
            f"/api/v1/workspaces/{self.slug}/channels/",
            {"name": f"leads-{secrets.token_hex(2)}", "kind": "private"},
        )
        private = made.body["id"]
        await owner.call("POST", self.messages_url(private), {"body": "salary review"})
        probes = {
            "member reads private history": await member.call("GET", self.messages_url(private)),
            "member posts in private channel": await member.call(
                "POST", self.messages_url(private), {"body": "let me in"}
            ),
            "member joins private channel": await member.call(
                "POST", f"/api/v1/workspaces/{self.slug}/channels/{private}/join/"
            ),
            "outsider lists channels": await outsider.call(
                "GET", f"/api/v1/workspaces/{self.slug}/channels/"
            ),
            "outsider reads #general": await outsider.call("GET", self.messages_url()),
            "outsider searches": await outsider.call(
                "GET", f"/api/v1/workspaces/{self.slug}/search/messages/?q=salary"
            ),
        }
        for what, answer in probes.items():
            self.check(
                member if "member" in what else outsider,
                what,
                "404",
                str(answer.status),
                answer.status == 404,
            )
        search = await member.call(
            "GET", f"/api/v1/workspaces/{self.slug}/search/messages/?q=salary"
        )
        leaked = "salary" in json.dumps(search.body.get("results", []))
        self.check(
            member,
            "member searches for a private message",
            "no result",
            "found it" if leaked else "nothing",
            not leaked,
        )
        try:
            ws = await outsider.socket(self.slug)
            await asyncio.wait_for(ws.recv(), 5)
            observed, ok = "socket stayed open", False
        except Exception as error:
            observed, ok = f"refused ({type(error).__name__})", True
        self.check(outsider, "outsider opens the workspace socket", "refused", observed, ok)

    async def hostile_text(self, person: Person) -> None:
        """Oversized and hostile text: limits hold, markup is stored as plain text."""
        long = await person.call("POST", self.messages_url(), {"body": "a" * 4001})
        self.check(person, "a 4001-character message", "400", str(long.status), long.status == 400)
        payload = '<img src=x onerror="alert(1)"><script>alert(2)</script>\'; DROP TABLE users;--'
        sent = await person.call("POST", self.messages_url(), {"body": payload})
        self.check(
            person,
            "HTML, script and SQL in a message",
            "saved as the same plain text",
            "unchanged"
            if sent.status == 201 and sent.body["body"] == payload
            else f"{sent.status}",
            sent.status == 201 and sent.body["body"] == payload,
        )
        bad = await person.call(
            "POST", self.messages_url(), {"body": "x", "client_id": "../../etc"}
        )
        self.check(
            person, "a client_id with path characters", "400", str(bad.status), bad.status == 400
        )

    async def edit_delete_race(self, person: Person) -> None:
        """Edits and a delete on one message at the same moment: deleted stays deleted."""
        sent = await person.call("POST", self.messages_url(), {"body": "race me"})
        seq = sent.body["seq"]
        url = f"{self.messages_url()}{seq}/"
        await asyncio.gather(
            *(person.call("PATCH", url, {"body": f"edit {n}"}) for n in range(8)),
            person.call("DELETE", url),
        )
        page = await person.call("GET", f"{self.messages_url()}?before={seq + 1}")
        final = next(m for m in page.body["messages"] if m["seq"] == seq)
        self.check(
            person,
            "8 edits racing one delete",
            "deleted, with no text",
            f"deleted={final['deleted']}, body={final['body']!r}",
            final["deleted"] and final["body"] == "",
        )

    async def spammer(self, owner: Person, person: Person) -> None:
        """Search and an incoming webhook hammered past their limits."""
        statuses = []
        for _ in range(65):
            answer = await person.call(
                "GET", f"/api/v1/workspaces/{self.slug}/search/messages/?q=says"
            )
            statuses.append(answer.status)
        self.check(
            person,
            "65 searches in a burst",
            "429 after 60",
            f"first 429 at {statuses.index(429) + 1 if 429 in statuses else 'never'}",
            429 in statuses and statuses.index(429) <= 60,
        )
        made = await owner.call(
            "POST",
            f"/api/v1/workspaces/{self.slug}/integrations/webhooks/",
            {"kind": "incoming", "channel_id": self.general, "name": "Spam bot"},
        )
        hook = made.body["url"].split("/api/v1", 1)[1]
        statuses = []
        for n in range(35):
            answer = await person.call("POST", "/api/v1" + hook, {"text": f"spam {n}"})
            statuses.append(answer.status)
        self.check(
            person,
            "35 incoming webhook calls in a burst",
            "429 after 30",
            f"{statuses.count(202)} accepted, {statuses.count(429)} refused",
            statuses.count(202) <= 30 and 429 in statuses,
        )
        contact = []
        for n in range(6):
            answer = await person.call(
                "POST",
                "/api/v1/contact/",
                {"name": "Spam", "email": person.email, "message": f"Cheap followers, buy now {n}"},
            )
            contact.append(answer.status)
        self.check(
            person,
            "6 contact messages in a burst",
            "5 answered, then 429 (5 an hour per address)",
            f"statuses {contact}",
            contact[:5] == [202] * 5 and contact[5] == 429,
        )


async def main(base: str, mail: Path, rounds: int) -> int:
    swarm = Swarm(base, mail)
    roles = [
        "owner",
        "amna",
        "bilal",
        "chand",
        "dua",
        "ehsan",
        "flood",
        "sockets",
        "files",
        "twins",
        "brute",
        "victim",
        "intruder",
        "outsider",
        "spam",
    ]
    people = {label: Person(base, label, n) for n, label in enumerate(roles, start=1)}
    started = time.perf_counter()
    print(f"Signing up {len(people)} people at {base}")
    await asyncio.gather(*(swarm.join_up(p) for p in people.values()))
    owner = people["owner"]
    made = await owner.call("POST", "/api/v1/workspaces/", {"name": "Swarm Bazaar"})
    swarm.slug = made.body["slug"]
    channels = await owner.call("GET", f"/api/v1/workspaces/{swarm.slug}/channels/")
    swarm.general = next(c["id"] for c in channels.body if c["name"] == "general")
    members = [p for label, p in people.items() if label not in ("owner", "outsider")]
    for person in members:
        await swarm.invite(owner, person)
    print(f"Workspace {swarm.slug}: {len(members) + 1} members. Running every scenario at once.")

    chatters = [people[n] for n in ("amna", "bilal", "chand", "dua", "ehsan")]
    scenarios: list[Awaitable[None]] = [
        swarm.chatters(chatters, rounds),
        swarm.flooder(people["flood"]),
        swarm.duplicate_send(people["chand"]),
        swarm.socket_flood(people["sockets"]),
        swarm.bad_files(people["files"]),
        swarm.same_identity([people["twins"], people["brute"], people["spam"], people["files"]]),
        swarm.brute_force(people["brute"], people["victim"]),
        swarm.ip_throttle(people["outsider"]),
        swarm.intruder(owner, people["intruder"], people["outsider"]),
        swarm.hostile_text(people["intruder"]),
        swarm.edit_delete_race(people["twins"]),
        swarm.spammer(owner, people["spam"]),
    ]
    results = await asyncio.gather(
        *(asyncio.wait_for(scenario, 300) for scenario in scenarios), return_exceptions=True
    )
    for result in results:
        if isinstance(result, BaseException):
            swarm.checks.append(Check("swarm", "scenario crashed", "no crash", repr(result), False))
    try:
        guesser = Person(base, "guesser", 200)
        await swarm.reset_guess(guesser, people["twins"])
    except Exception as error:
        swarm.checks.append(Check("brute", "reset code guessing", "no crash", repr(error), False))

    width = max(len(c.what) for c in swarm.checks)
    print(f"\n{'':4}{'who':9} {'what':{width}}  expected / observed")
    for c in swarm.checks:
        print(
            f"{'PASS' if c.ok else 'FAIL':4} {c.who:9} {c.what:{width}}  "
            f"{c.expected} / {c.observed}"
        )
    ordered = sorted(swarm.latencies)

    def pct(p: float) -> str:
        return f"{ordered[max(0, math.ceil(p * len(ordered)) - 1)]:.0f} ms" if ordered else "-"

    print(
        f"\nDelivery to every chatter's socket: {len(ordered)} messages, p50 {pct(0.5)}, "
        f"p95 {pct(0.95)}, max {pct(1.0)}. Whole run {time.perf_counter() - started:.0f} s."
    )
    failed = [c for c in swarm.checks if not c.ok]
    print(f"{len(swarm.checks) - len(failed)} passed, {len(failed)} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://backend-swarm:8002")
    parser.add_argument("--mail", default="var/swarm-mail", type=Path)
    parser.add_argument("--rounds", default=20, type=int, help="Messages each chatter sends.")
    arguments = parser.parse_args()
    if not arguments.base.startswith(("http://", "https://")):
        parser.error("--base must be an http:// or https:// address")
    raise SystemExit(asyncio.run(main(arguments.base, arguments.mail, arguments.rounds)))
