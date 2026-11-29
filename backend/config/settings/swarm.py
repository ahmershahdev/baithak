"""The backend scripts/swarm.py attacks (npm run swarm): the end-to-end setup with every real
limit back on, so the run shows whether throttles, lockouts and socket limits hold."""

import os

os.environ.setdefault("MYSQL_DATABASE", "test_baithak_e2e_swarm")

from config.settings.dev import REST_FRAMEWORK as BASE_REST_FRAMEWORK
from config.settings.e2e import *  # noqa: F403

ALLOWED_HOSTS = ["backend-swarm", "localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = ["http://backend-swarm:8002"]
EMAIL_FILE_PATH = BASE_DIR / "var" / "swarm-mail"  # noqa: F405
FILES_ROOT = BASE_DIR / "var" / "swarm-files"  # noqa: F405
PRESENCE_KEY_PREFIX = "swarm-presence"
# Each simulated person sends its own X-Forwarded-For, as a proxy in front would, so the per-IP
# throttles count people separately instead of lumping all fifteen into one address.
REST_FRAMEWORK = {**BASE_REST_FRAMEWORK, "NUM_PROXIES": 1}
