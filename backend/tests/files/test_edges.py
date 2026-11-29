"""Rare paths for files: limits that only huge or odd input reaches, rows changed meanwhile, and
links that are signed but not a file link."""

import io
from typing import Any

import pytest
from django.core import signing
from django.core.management import call_command
from django.test import override_settings
from PIL import Image
from rest_framework.test import APIClient

from apps.chat.models import Channel
from apps.files import crypto, inspect, links, scanning, storage, tasks
from apps.files.models import Attachment, Scan
from apps.files.serializers import AttachmentSerializer
from tests.files.conftest import FakeClamd
from tests.files.test_scanning import png, uploaded

pytestmark = pytest.mark.django_db


def test_a_file_too_big_for_one_key_and_nonce_prefix() -> None:
    with pytest.raises(ValueError, match="too large"):
        crypto._nonce(b"\0" * 8, 2**32)


def test_an_image_with_more_pixels_than_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    assert inspect._image_problem(png()) == "The image is too large to check."


def test_a_signed_value_that_is_not_a_file_link() -> None:
    token = signing.dumps(["seven", "original"], salt=links._SALT, compress=False)
    assert links.read(token) is None


def test_a_reply_cut_off_before_its_end_means_try_later(clamd: tuple[str, int]) -> None:
    FakeClamd.reply = b"stream: "
    with (
        override_settings(FILE_SCANNER="clamd", CLAMAV_HOST=clamd[0], CLAMAV_PORT=clamd[1]),
        pytest.raises(scanning.ScanUnavailable),
    ):
        scanning.scan(b"anything")
    FakeClamd.reply = b"stream: OK\0"


def test_a_damaged_file_says_why() -> None:
    attachment = Attachment(scan=Scan.DAMAGED, scan_detail="The image is damaged.")
    assert AttachmentSerializer().get_scan_note(attachment) == "Removed: The image is damaged."


def test_deleting_no_key_does_nothing() -> None:
    storage.delete("")


class TestTasksOnRowsThatMoved:
    def test_scanning_a_file_already_scanned(self, api: APIClient, general: Channel) -> None:
        attachment = uploaded(api, general, "note.txt", b"just chai")
        tasks.scan_file(attachment.pk)
        assert Attachment.objects.get(pk=attachment.pk).scan == Scan.CLEAN

    def test_no_preview_for_a_missing_or_old_unencrypted_file(
        self, api: APIClient, general: Channel
    ) -> None:
        tasks.make_preview(999_999)
        attachment = uploaded(api, general, "old.png", png())
        Attachment.objects.filter(pk=attachment.pk).update(encrypted=False, preview_key="")
        tasks.make_preview(attachment.pk)
        assert Attachment.objects.get(pk=attachment.pk).preview_key == ""

    def test_a_palette_image_gets_a_preview_too(self, api: APIClient, general: Channel) -> None:
        out = io.BytesIO()
        Image.new("P", (40, 30)).save(out, "PNG")
        attachment = uploaded(api, general, "palette.png", out.getvalue())
        assert Attachment.objects.get(pk=attachment.pk).preview_key

    def test_an_image_pillow_cannot_open_stays_a_plain_download(
        self, api: APIClient, general: Channel, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        attachment = uploaded(api, general, "note.txt", b"just chai")
        Attachment.objects.filter(pk=attachment.pk).update(content_type="image/png")
        tasks.make_preview(attachment.pk)
        assert Attachment.objects.get(pk=attachment.pk).preview_key == ""

    def test_encrypting_a_file_someone_else_just_encrypted(
        self, api: APIClient, general: Channel, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        attachment = uploaded(api, general, "note.txt", b"just chai")
        Attachment.objects.filter(pk=attachment.pk).update(encrypted=False)
        monkeypatch.setattr(Attachment.objects, "select_for_update", Attachment.objects.none)
        call_command("encrypt_files", stdout=io.StringIO())
        assert not Attachment.objects.get(pk=attachment.pk).encrypted


class TestDownloadsAndUploads:
    def test_uploading_to_an_archived_channel(self, api: APIClient, general: Channel) -> None:
        Channel.objects.filter(pk=general.pk).update(archived_at=general.created_at)
        response = api.post(
            f"/api/v1/workspaces/karachi-team/channels/{general.pk}/files/",
            {"file": io.BytesIO(b"x")},
            format="multipart",
        )
        assert response.status_code == 403

    def test_a_preview_link_for_a_file_with_no_preview(
        self, api: APIClient, general: Channel
    ) -> None:
        attachment = uploaded(api, general, "note.txt", b"just chai")
        api.post(
            f"/api/v1/workspaces/karachi-team/channels/{general.pk}/messages/",
            {"body": "", "attachments": [attachment.pk]},
            format="json",
        )
        response: Any = api.get(links.url("karachi-team", attachment.pk, links.PREVIEW))
        assert response.status_code == 404
