"""The backend the Playwright tests in frontend/e2e talk to (npm run e2e)."""

import os
from typing import cast

os.environ.setdefault("MYSQL_DATABASE", "test_baithak_e2e")

from config.settings.dev import *  # noqa: F403
from config.settings.dev import REST_FRAMEWORK as BASE_REST_FRAMEWORK

E2E_PORT = os.environ.get("E2E_WEB_PORT", "5174")
CSRF_TRUSTED_ORIGINS = [f"http://localhost:{E2E_PORT}", f"http://127.0.0.1:{E2E_PORT}"]
FRONTEND_URL = f"http://localhost:{E2E_PORT}"

# Mail lands in files the tests read links and codes from (frontend/e2e/mail.ts).
EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
EMAIL_FILE_PATH = BASE_DIR / "var" / "e2e-mail"  # noqa: F405
FILES_ROOT = BASE_DIR / "var" / "e2e-files"  # noqa: F405
# No worker: tasks run inside the request, after its commit, as they would once a worker
# picked them up.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
# Clean unless the file holds the EICAR test string, so no ClamAV container is needed.
FILE_SCANNER = "fake"
PRESENCE_KEY_PREFIX = "e2e-presence"
RECAPTCHA_V3_SECRET_KEY = ""
RECAPTCHA_V2_SECRET_KEY = ""
RECAPTCHA_V3_SITE_KEY = ""
RECAPTCHA_V2_SITE_KEY = ""
# Every browser in a run signs in from one address; the limits have their own unit tests.
_RATES = cast(dict[str, str], BASE_REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])
REST_FRAMEWORK = {
    **BASE_REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {scope: "10000/minute" for scope in _RATES},
}
