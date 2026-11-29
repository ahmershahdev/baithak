from typing import Any

import pytest
from django.db import IntegrityError
from rest_framework.test import APIClient

from apps.chat.models import Channel
from apps.issues import services
from apps.issues.models import Project
from apps.workspaces.models import AuditEvent, Workspace
from tests.accounts.factories import make_user
from tests.issues.team import karachi_team

pytestmark = pytest.mark.django_db

PROJECTS = "/api/v1/workspaces/karachi-team/projects/"


@pytest.fixture
def workspace(api: APIClient) -> Workspace:
    return karachi_team(api, make_user(username="owner"))


@pytest.mark.usefixtures("workspace")
class TestProjects:
    def test_one_project(self, api: APIClient) -> None:
        response = api.get(f"{PROJECTS}BAI/")
        assert response.status_code == 200
        assert response.json()["key"] == "BAI"

    def test_an_unknown_project(self, api: APIClient) -> None:
        assert api.get(f"{PROJECTS}NOPE/").status_code == 404

    def test_renaming_describing_and_archiving(self, api: APIClient) -> None:
        response = api.patch(
            f"{PROJECTS}BAI/",
            {"name": "Baithak web", "description": "The app", "archived": True},
            format="json",
        )
        assert response.status_code == 200
        project = Project.objects.get(key="BAI")
        assert (project.name, project.description) == ("Baithak web", "The app")
        assert project.archived_at is not None

    def test_a_change_to_nothing_writes_no_audit_row(self, api: APIClient) -> None:
        before = AuditEvent.objects.count()
        api.patch(f"{PROJECTS}BAI/", {"archived": False}, format="json")
        assert AuditEvent.objects.count() == before


@pytest.mark.usefixtures("workspace")
class TestLabels:
    def add(self, api: APIClient, name: str) -> Any:
        return api.post(f"{PROJECTS}BAI/labels/", {"name": name, "color": "accent"}, format="json")

    def test_listing_and_a_taken_name(self, api: APIClient) -> None:
        assert self.add(api, "bug").status_code == 201
        assert self.add(api, "bug").status_code == 400
        assert [label["name"] for label in api.get(f"{PROJECTS}BAI/labels/").json()] == ["bug"]

    def test_renaming_recolouring_and_a_taken_name(self, api: APIClient) -> None:
        bug = self.add(api, "bug").json()
        self.add(api, "chore")
        url = f"{PROJECTS}BAI/labels/{bug['id']}/"
        assert api.patch(url, {"color": "ember"}, format="json").json()["color"] == "ember"
        assert api.patch(url, {"color": "ember"}, format="json").status_code == 200
        assert api.patch(url, {"name": "chore"}, format="json").status_code == 400

    def test_an_unknown_label(self, api: APIClient) -> None:
        assert api.patch(f"{PROJECTS}BAI/labels/999999/", {}, format="json").status_code == 404


@pytest.mark.usefixtures("workspace")
class TestIssues:
    def test_unknown_numbers(self, api: APIClient) -> None:
        assert api.get(f"{PROJECTS}BAI/issues/999/").status_code == 404
        assert api.patch(f"{PROJECTS}BAI/issues/999/", {}, format="json").status_code == 404
        assert api.get(f"{PROJECTS}BAI/issues/999/history/").status_code == 404

    def test_two_issues_racing_for_one_message(
        self, api: APIClient, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        general = Channel.objects.for_workspace(workspace).get(name="general")
        sent = api.post(
            f"/api/v1/workspaces/karachi-team/channels/{general.pk}/messages/",
            {"body": "the rota is broken"},
            format="json",
        ).json()

        def lose(*args: Any) -> None:
            raise IntegrityError

        monkeypatch.setattr(services, "create_issue", lose)
        response = api.post(
            f"{PROJECTS}BAI/issues/",
            {"title": "Rota", "from_message": {"channel_id": general.pk, "seq": sent["seq"]}},
            format="json",
        )
        assert response.status_code == 400
        assert response.json() == {"from_message": ["This message already has an issue."]}
