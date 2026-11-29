# Security review

Reviewed 2026-11-29, before launch, against the OWASP Top 10:2025 and the parts of ASVS 5.0
that fit a chat app. It covers the code in this repository; the server, proxy and backups are
reviewed again with the deploy, which is optional and not confirmed. Each finding says what was wrong and what changed. Details of
how things work are in [architecture.md](architecture.md); this page only says whether they
hold up.

## Findings fixed in this review

| # | Finding | Severity | Fixed by |
|---|---|---|---|
| 1 | The Django admin at `/admin/` had its own password form: no lockout ladder, no reCAPTCHA, no two-step code. A staff password alone opened every account, message row and contact message | High | The admin now sends people to the app's own sign-in, and only lets in staff whose session passed a two-step code (`config/admin.py`). Staff without two-step on can't open it at all |
| 2 | An edit or reaction waiting on the channel lock could write text back into a message deleted meanwhile | Medium | Checked again under the lock (`messages._still_there`), in the abuse limits pull request |
| 3 | A captured, signed GitHub delivery could be sent again under a new delivery id and posted twice | Low | Each signed body posts once, and deliveries older than 7 days are refused |
| 4 | No limit on how many sockets one person opens or how many frames one socket sends | Medium | 20 open sockets and 30 connections a minute per person; 30 frames per 10 s and 4 KB per frame |
| 5 | One email address could be used from many IPs to fill the support inbox | Low | 3 contact messages a day per address |
| 6 | Owner-chosen provider addresses (company sign-in) could reach internal services | High, caught before release | Only https to public IPs, pinned against DNS rebinding, TLS 1.2 or newer, no redirects, 1 MB at most |
| 7 | Email confirmation links worked for a day, while reset codes expire after 10 minutes | Low | Both expire after 10 minutes and work once; a signed-in person can ask for a new link |

## A01:2025 Broken access control

Holds. Every workspace row is read through `for_workspace()`; one function decides who reads a
channel (`apps/core/channels.can_read` and its SQL twin `readable_channels`, compared by a test
for every role, kind and membership); REST, sockets, search and notifications all use it.
`tests/test_access.py` lists every workspace endpoint and fails on a new one that isn't listed;
each is checked for 404 to outsiders and to unknown slugs, and 403 when signed out. Private
channels are 404 to admins outside them. Company sign-in, when required, holds members back on
every workspace endpoint and the socket (tested over the same list). Files are served only
through signed links that expire after 12 hours, and only once scanned clean. Server-side
request forgery (folded into A01 in 2025) is covered by finding 6.

## A02:2025 Security misconfiguration

Holds, with deploy items. `DEBUG` is off unless the dev settings turn it on; the secret key and
encryption keys have no defaults in production. HSTS for a year, secure and HttpOnly session
cookie, `SameSite=Lax`, CSRF on every unsafe request including anonymous ones, `no-store` and
`default-src 'none'` on API answers, `X-Content-Type-Options`, `Referrer-Policy: same-origin`.
The web app's CSP allows only its own files and Google's reCAPTCHA.
For the deploy: the proxy must send `frame-ancestors 'none'` (a meta tag can't), set
`NUM_PROXIES` to the real number of proxies, keep `/admin/` off the public internet if
possible, and keep MySQL, Redis and ClamAV on a private network. It also offers TLS 1.2 and
1.3 only, and sets caching: `/assets/*` (hashed names) `public, max-age=31536000, immutable`;
`index.html` `no-cache` with an `ETag`, so every visit revalidates and gets the new build at
once; `robots.txt`, `sitemap.xml` and the `llms` files an hour. The API stays `no-store`.

## A03:2025 Software supply chain failures

Holds. Exact pins everywhere (`uv.lock`, `package-lock.json`), Dependabot for Python, npm,
Docker images and Actions, GitHub Actions pinned by commit hash, CodeQL on every pull request,
SonarCloud's gate. Every new dependency is named with a reason in its pull request; the
backend's direct ones include Django, DRF, Channels, Celery, mysqlclient, Pillow,
`cryptography`, `joserfc` and `uqr`. Images are pinned by version tag; pinning them by digest
is worth doing with the deploy.

## A04:2025 Cryptographic failures

Holds. Argon2id for passwords. Files and previews are AES-256-GCM at rest in 64 KiB chunks with
key ids, so keys rotate; two-step keys and company sign-in client secrets are sealed the same
way. Reset codes, recovery codes and sign-up codes are HMAC-SHA256 with the secret key, since a
plain hash of a 6-digit code is brute-forced in a moment. Invitation tokens and incoming
webhook URLs are stored as SHA-256. Message text is not yet encrypted at rest: InnoDB tablespace
encryption is planned with the database setup, since encrypting in the app would break
FULLTEXT search.

## A05:2025 Injection

Holds. All SQL goes through the ORM; the one hand-written expression, FULLTEXT `MATCH ...
AGAINST`, takes the query as a bound parameter, and only word characters reach it
(`apps/core/search.py`). Messages are Markdown parsed on the client into React elements; no user
text becomes HTML (`dangerouslySetInnerHTML` appears nowhere). Links in messages are only
`http` and `https`. Email bodies are plain text.

## A06:2025 Insecure design

Holds. Messages are saved before they are broadcast, with a sequence per channel, so a client
that missed something asks for it instead of trusting the socket. Can't-see answers 404,
never 403, so slugs and channel ids can't be probed. Sign-up and password reset answer the same
for known and unknown addresses. Abuse limits are in `apps/core/limits.py` and the DRF
throttles. A workspace's own identity provider is trusted less than Google: its email never
links or takes over an account.

## A07:2025 Authentication failures

Holds. Password rules (12 to 128 characters, mixed), a handle blocklist, reCAPTCHA on anonymous
forms with a honeypot, per-IP throttles and a per-account lockout ladder shared by passwords,
reset codes and two-step codes. Two-step sign-in (TOTP, codes usable once, recovery codes).
Sessions rotate on sign-in; signed-in devices are listed and can be signed out, sockets
included; a password reset or deactivation ends every session. OpenID Connect sign-in checks
state, nonce, PKCE, signature, issuer, audience and expiry. Finding 1 closed the one way around
all of this.

## A08:2025 Software or data integrity failures

Holds. GitHub webhooks are checked by HMAC-SHA256 on the raw body before anything is parsed,
with replays refused (finding 3). Uploaded files are checked by content, not name, and scanned
(full-file checks, then ClamAV) before anyone can download them; scanning fails closed. Only
clean images get previews, made by Pillow with its decompression-bomb limits.

## A09:2025 Security logging and alerting failures

Partly. Every create, update and delete on workspace data, members, roles, webhooks and company
sign-in writes an audit row in the same transaction; webhook deliveries are logged with their
result; lockouts and two-step changes email the account owner. Missing: alerts to the
maintainer. Before launch, send Django's error log and repeated lockouts to an inbox or a
monitoring service, and keep the proxy's access logs.

## A10:2025 Mishandling of exceptional conditions

Holds. `DEBUG` off means no stack traces in answers; errors from identity providers are logged
and replaced by a fixed message (a CodeQL finding during the company sign-in work). Scanning,
email and webhook posting retry from Celery and fail closed. reCAPTCHA fails open on purpose
when Google is unreachable, with the throttles still in place (architecture.md, Decisions).

## Races

Every place two requests could interleave was checked:

| Where | How it is kept safe |
|---|---|
| Sequence and event numbers | Channel row lock |
| Message edit, delete, reactions | Channel row lock, then the message is checked again (finding 2) |
| Role changes, removals, last owner | Workspace row lock |
| Invitations | Invitation row lock; one use |
| Lockout counts, reset codes, two-step steps | Row locks on the user, code and two-step rows |
| Issue numbers | Project row lock |
| File scanning | Attachment row lock |
| Workspace slugs, handles, emails, channel names, project keys | Unique indexes, with retries or a clear error |
| Provider links | Unique (provider, subject) index |
| Read markers | Conditional update that only moves forward |
| Open sockets per person | Added, then counted |
| GitHub replays | Atomic `cache.add` |

## Checklist asked for before the tests

Checked 2026-11-29, item by item.

| Item | State |
|---|---|
| Argon2id | Every password (Django's Argon2 hasher is the id variant). PBKDF2 only verifies old hashes and rehashes them |
| bcrypt | Not added on purpose: a second hash adds no strength over Argon2id and bcrypt cuts passwords at 72 bytes |
| Rate limiting | DRF throttles per scope (sign-in, posting, uploads, search, contact, webhooks), socket limits, lockout ladder |
| Hashing of secrets | Reset, recovery and sign-up codes HMAC-SHA256; invitation tokens and webhook URLs SHA-256 |
| TLS 1.2+ in transit | HTTPS ends at the proxy (deploy: TLS 1.2 and 1.3 only); outgoing SMTP and OpenID Connect calls refuse anything below TLS 1.2 (Python's default, checked in the image) |
| AES-256 at rest | Files, previews and secrets AES-256-GCM. The algorithm is FIPS-approved; FIPS 140 validation is a property of the OpenSSL build, not claimed here |
| No hard-coded keys | Secrets come from the environment only; production has no defaults; `.env` is ignored by git |
| CSP and nonces | No inline scripts, so `script-src` lists sources and needs no nonce; a nonce needs a server rendering each page, and a list of sources with no `unsafe-inline` is as strict. JSON-LD is data, not script, so CSP does not apply to it |
| CSRF | On every unsafe request, signed in or not |
| Honeypot, reCAPTCHA v3 with v2 fallback | Sign-up, sign-in, password reset and contact |
| Email codes | 6 digits from `secrets`, one live code per person, three tries, single use, 10 minutes; confirmation links single use, 10 minutes (finding 7) |
| Digital signatures | ID tokens checked against the provider's keys; GitHub deliveries, download links and email links are HMAC-signed |
| Virus protection | Full-file checks and ClamAV before any download, failing closed |
| Prepared statements (PDO in PHP) | The Django ORM binds every value; no string-built SQL |
| Races | See the table above |

## Not in scope here

End-to-end encryption (decided against: search, mentions, digests and integrations need the
server to read messages), SAML (architecture.md, Decisions), and the server itself, which is
reviewed with the deploy.
