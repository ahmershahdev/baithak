import importlib

from django.test import override_settings
from django.urls import clear_url_caches

import config.urls


def test_the_api_schema_is_served_only_in_debug() -> None:
    def names() -> set[str]:
        return {getattr(p, "name", None) or "" for p in config.urls.urlpatterns}

    assert "schema" not in names()
    try:
        with override_settings(DEBUG=True):
            importlib.reload(config.urls)
            assert "schema" in names()
    finally:
        importlib.reload(config.urls)
        clear_url_caches()
    assert "schema" not in names()
