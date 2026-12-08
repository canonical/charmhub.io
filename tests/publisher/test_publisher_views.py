import unittest
from urllib.parse import parse_qs, urlparse
from webapp.app import app
from tests.mock_data.mock_store_logic import sample_charm
from unittest.mock import call, patch

from canonicalwebteam.exceptions import (
    PublisherMacaroonRefreshRequired,
    StoreApiResourceNotFound,
    StoreApiResponseErrorList,
)


class TestPublisherViews(unittest.TestCase):
    @patch(
        "webapp.decorators.login_required",
    )
    def setUp(self, mock_login_required):
        mock_login_required.return_value = lambda: True
        self.app = app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = []
        self.client = self.app.test_client()
        self.set_session()

    def set_session(self):
        with self.client.session_transaction() as session:
            session["account"] = {
                "display-name": "test-display-name",
                "email": "test-email",
                "username": "test-username",
                "id": "test-id",
            }
            session["account-auth"] = "test-auth"

    def test_get_account_details_no_login(self):
        with self.client.session_transaction() as session:
            del session["account-auth"]
            del session["account"]
        res = self.client.get("/account/details")
        self.assertEqual(res.status_code, 302)

    @patch(
        "webapp.authentication.is_authenticated",
        return_value=True,
    )
    def test_get_account_details(self, mock_is_authenticated):
        res = self.client.get("/account/details")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"test-display-name", res.data)
        self.assertIn(b"test-email", res.data)
        self.assertIn(b"test-username", res.data)

    def test_solutions_csrf_token(self):
        res = self.client.get("/api/solutions/csrf-token")

        self.assertEqual(res.status_code, 200)
        self.assertIn("csrf_token", res.get_json())
        self.assertEqual(res.headers["Cache-Control"], "no-store")
        self.assertIn("Cookie", res.headers["Vary"])

    @patch("webapp.store_api.publisher_gateway.get_package_metadata")
    def test_get_publisher(self, mock_get_package_metadata):
        mock_get_package_metadata.return_value = {
            **sample_charm,
            "unlisted": False,
        }
        for endpoint in [
            "listing",
            "releases",
            "publicise",
            "collaboration",
            "settings",
        ]:
            res = self.client.get(f"/test-entity/{endpoint}")
            self.assertEqual(res.status_code, 200)

    @patch("webapp.store_api.publisher_gateway.get_package_metadata")
    def test_get_package(self, mock_get_package_metadata):
        mock_get_package_metadata.return_value = {
            "name": "test-package",
            "unlisted": False,
        }
        res = self.client.get("/api/packages/test-entity")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json,
            {"success": True, "data": mock_get_package_metadata.return_value},
        )

    @patch("webapp.store_api.device_gateway.get_item_details")
    @patch("webapp.store_api.publisher_gateway.get_package_metadata")
    def test_get_package_unreleased_charm(
        self, mock_get_package_metadata, mock_get_item_details
    ):
        mock_get_package_metadata.return_value = {"name": "unreleased-entity"}
        mock_get_item_details.side_effect = StoreApiResourceNotFound

        res = self.client.get("/api/packages/unreleased-entity")

        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json["data"]["unlisted"])

    @patch("webapp.store_api.publisher_gateway.get_package_metadata")
    def test_get_publisher_nonexistent_charm(self, mock_get_package_metadata):
        mock_get_package_metadata.side_effect = StoreApiResourceNotFound

        res = self.client.get("/nonexistent-entity/settings")

        self.assertEqual(res.status_code, 404)

    @patch("webapp.publisher.views.redis_cache.delete")
    @patch("webapp.store_api.publisher_gateway.update_package_metadata")
    def test_update_package(
        self, mock_update_package_metadata, mock_cache_delete
    ):
        mock_update_package_metadata.return_value = {"name": "test-package"}
        res = self.client.patch(
            "/api/packages/test-entity", json={"key": "value"}
        )
        self.assertEqual(res.status_code, 200)
        public_fields = [
            "result.media",
            "default-release",
            "result.categories",
            "result.publisher.display-name",
            "result.title",
            "result.unlisted",
            "channel-map",
            "result.deployable-on",
            "result.bugs-url",
            "result.website",
            "result.summary",
            "default-release.revision.metadata-yaml",
            "default-release.revision.readme-md",
            "result.links",
        ]
        public_cache_parts = {
            "channel": None,
            "fields": ",".join(sorted(public_fields)),
        }

        mock_cache_delete.assert_has_calls(
            [
                call("package_metadata:test-id:test-entity"),
                call(("package_details:test-entity", public_cache_parts)),
                call(("package:test-entity", public_cache_parts)),
                call(("test-entity:details-overview", public_cache_parts)),
            ]
        )
        self.assertEqual(mock_cache_delete.call_count, 4)

    @patch("webapp.store_api.publisher_gateway.update_package_metadata")
    def test_update_package_failure(self, mock_update_package_metadata):
        mock_update_package_metadata.side_effect = StoreApiResponseErrorList(
            "test-error", 500, []
        )
        res = self.client.patch(
            "/api/packages/test-entity", json={"key": "value"}
        )
        self.assertEqual(res.status_code, 500)
        self.assertEqual(res.json["success"], False)

    @patch("webapp.store_api.publisher_gateway.update_package_metadata")
    def test_update_package_unauthorized(self, mock_update_package_metadata):
        mock_update_package_metadata.side_effect = StoreApiResponseErrorList(
            "test-error", 500, [{"message": "unauthorized"}]
        )
        res = self.client.patch(
            "/api/packages/test-entity", json={"key": "value"}
        )
        self.assertEqual(res.status_code, 500)
        self.assertEqual(res.json["success"], False)
        self.assertEqual(res.json["message"], "Package not found")

    @patch("webapp.store_api.publisher_gateway.get_account_packages")
    def test_list_page(
        self,
        mock_get_account_packages,
    ):
        mock_get_account_packages.return_value = [
            {
                "contact": "email",
                "id": "ChgcZB3RhaDOnhkAv9cgRg52LhjBbDt8",
                "media": [
                    {
                        "type": "icon",
                        "url": "https://example.com/icon.svg",
                    }
                ],
                "name": "postgresql",
                "private": False,
                "unlisted": False,
                "publisher": {
                    "id": "test-id",
                    "display-name": "Canonical Data Platform",
                },
                "status": "published",
                "type": "charm",
            },
        ]

        with self.client.session_transaction() as session:
            session["account"] = {
                "id": "test-id",
                "username": "test-username",
                "email": "test@example.com",
            }

        res = self.client.get("/charms")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"postgresql", res.data)
        self.assertIn(b"Published Charms", res.data)
        self.assertIn(b"Listed", res.data)
        self.assertIn(b"Solutions", res.data)
        res = self.client.get("/bundles")
        self.assertEqual(res.status_code, 200)
        self.assertNotIn(b"postgresql", res.data)

    @patch("webapp.publisher.views.get_publisher_solutions", return_value=[])
    def test_solutions_page_empty_state(self, mock_get_publisher_solutions):
        res = self.client.get("/solutions")

        self.assertEqual(res.status_code, 200)
        mock_get_publisher_solutions.assert_called_once_with("test-username")
        self.assertIn(b"Solutions", res.data)
        self.assertIn(b"No published Solutions available", res.data)

    @patch("webapp.publisher.views.get_solution_categories", return_value=[])
    @patch("webapp.publisher.views.get_user_teams_for_solutions", return_value=[])
    @patch("webapp.publisher.views.get_solution_from_backend")
    def test_edit_solution_handles_empty_deployable_on(
        self,
        mock_get_solution_from_backend,
        mock_get_user_teams_for_solutions,
        mock_get_solution_categories,
    ):
        mock_get_solution_from_backend.return_value = {
            "hash": "test-hash",
            "name": "test-solution",
            "title": "Test Solution",
            "summary": "Test summary",
            "status": "published",
            "revision": 1,
            "deployable-on": [],
            "compatibility": {},
            "documentation": {},
            "media": {},
            "charms": [],
            "maintainers": [],
            "use_cases": [],
            "useful_links": [],
            "categories": [],
        }

        res = self.client.get("/solutions/edit/test-hash")

        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Edit solution: Test Solution", res.data)
        self.assertIn(b'name="platform" value="kubernetes"', res.data)
        mock_get_solution_from_backend.assert_called_once_with(
            "test-hash", prefer_authenticated=True
        )
        mock_get_user_teams_for_solutions.assert_called_once_with(
            "test-username"
        )
        mock_get_solution_categories.assert_called_once()

    @patch("webapp.publisher.views.redis_cache.get", return_value=None)
    @patch("webapp.store_api.publisher_gateway.get_account_packages")
    def test_list_page_expired_session_redirects_login(
        self, mock_get_account_packages, _
    ):
        mock_get_account_packages.side_effect = (
            PublisherMacaroonRefreshRequired()
        )

        response = self.client.get("/charms?page=1")

        self.assertEqual(response.status_code, 302)
        redirect = urlparse(response.location)
        self.assertEqual(redirect.path, "/login")
        self.assertEqual(
            parse_qs(redirect.query).get("next"), ["/charms?page=1"]
        )
        with self.client.session_transaction() as session:
            self.assertNotIn("account-auth", session)
            self.assertNotIn("account", session)

    def test_accept_invite(self):
        res = self.client.get("/accept-invite")
        self.assertIn(b"Success", res.data)
        self.assertEqual(res.status_code, 200)

    @patch("webapp.store_api.publisher_gateway.accept_invite")
    def test_accept_post_invite(self, mock_accept_invite):
        mock_accept_invite.return_value.status_code = 204
        res = self.client.post(
            "/accept-invite",
            data={"token": "test-token", "package": "test-package"},
        )
        self.assertEqual(res.status_code, 200)

    @patch("webapp.store_api.publisher_gateway.accept_invite")
    def test_accept_post_invite_failed(self, mock_accept_invite):
        mock_accept_invite.return_value.status_code = 401
        mock_accept_invite.return_value.json.return_value = {
            "error-list": [{"message": "Invite token has expired"}]
        }
        res = self.client.post(
            "/accept-invite",
            data={"token": "test-token", "package": "test-package"},
        )
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json["message"], "Invite token has expired")

    @patch("webapp.store_api.publisher_gateway.accept_invite")
    def test_accept_post_invite_error_list(self, mock_accept_invite):
        mock_accept_invite.side_effect = StoreApiResponseErrorList(
            "test-error", 400, [{"message": "Invite token has expired"}]
        )
        res = self.client.post(
            "/accept-invite",
            data={"token": "test-token", "package": "test-package"},
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json["message"], "Invite token has expired")

    @patch("webapp.store_api.publisher_gateway.accept_invite")
    def test_accept_post_invite_macaroon_refresh_required(
        self, mock_accept_invite
    ):
        mock_accept_invite.side_effect = PublisherMacaroonRefreshRequired()
        res = self.client.post(
            "/accept-invite",
            data={"token": "test-token", "package": "test-package"},
        )
        self.assertEqual(res.status_code, 401)
        self.assertTrue(res.json["reauth_required"])
        self.assertFalse(res.json["success"])
        with self.client.session_transaction() as sess:
            self.assertNotIn("account-auth", sess)

    @patch("webapp.store_api.publisher_gateway.reject_invite")
    def test_reject_post_invite(self, mock_reject_invite):
        mock_reject_invite.return_value.status_code = 204
        res = self.client.post(
            "/reject-invite",
            data={"token": "test-token", "package": "test-package"},
        )
        self.assertEqual(res.status_code, 200)

    @patch("webapp.store_api.publisher_gateway.get_collaborators")
    def test_get_collaborators(self, mock_get_collaborators):
        mock_get_collaborators.return_value = [{"name": "collaborator"}]
        res = self.client.get("/api/packages/test-entity/collaborators")
        self.assertEqual(res.status_code, 200)

    @patch("webapp.store_api.publisher_gateway.get_collaborators")
    def test_get_collaborators_failed(self, mock_get_collaborators):
        mock_get_collaborators.side_effect = StoreApiResponseErrorList(
            "test-error", 500, []
        )
        res = self.client.get("/api/packages/test-entity/collaborators")
        self.assertEqual(res.status_code, 500)

    @patch("webapp.store_api.publisher_gateway.get_pending_invites")
    def test_get_pending_invites(self, mock_get_pending_invites):
        mock_get_pending_invites.return_value = {
            "invites": [{"name": "invite"}]
        }
        res = self.client.get("/api/packages/test-entity/invites")
        self.assertEqual(res.status_code, 200)

    @patch("webapp.utils.emailer.Emailer.send_email_template")
    @patch("webapp.store_api.publisher_gateway.invite_collaborators")
    def test_invite_collaborators(
        self, mock_invite_collaborators, mock_send_email_template
    ):
        mock_send_email_template.return_value = None
        mock_invite_collaborators.return_value = {
            "tokens": [{"token": "test-token"}]
        }
        res = self.client.post(
            "/api/packages/test-entity/invites",
            data={"collaborators": "collaborator"},
        )
        self.assertEqual(res.status_code, 200)

    @patch("webapp.store_api.publisher_gateway.revoke_invites")
    def test_revoke_invite(self, mock_revoke_invites):
        mock_revoke_invites.return_value.status_code = 204
        res = self.client.delete(
            "/api/packages/test-entity/invites",
            data={"collaborator": "collaborator"},
        )
        self.assertEqual(res.status_code, 200)

    def test_register_name(self):
        res = self.client.get("/register-name")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Register a new", res.data)

    @patch("webapp.store_api.publisher_gateway.register_package_name")
    def test_post_register_name(self, mock_register_package_name):
        mock_register_package_name.return_value = True
        res = self.client.post(
            "/register-name",
            data={
                "name": "test-name",
                "type": "charm",
                "private": "private",
            },
        )
        self.assertEqual(res.status_code, 302)

    @patch("webapp.store_api.publisher_gateway.register_package_name")
    def test_post_register_name_already_owned(
        self, mock_register_package_name
    ):
        mock_register_package_name.side_effect = StoreApiResponseErrorList(
            "test-error", 500, [{"code": "already-owned"}]
        )
        res = self.client.post(
            "/register-name",
            data={
                "name": "test-name",
                "type": "charm",
                "private": "private",
            },
        )
        self.assertEqual(res.status_code, 302)
        self.assertIn("already_owned=True", res.headers["Location"])

    @patch("webapp.store_api.publisher_gateway.register_package_name")
    def test_post_register_name_api_error_relays_message(
        self, mock_register_package_name
    ):
        # Publisher Gateway sometimes wraps more specific failures (e.g.
        # name already taken by another publisher) under a generic
        # "api-error" code. Rather than guessing what happened, relay the
        # API's own message verbatim instead of misreporting it as an
        # invalid name format error.
        mock_register_package_name.side_effect = StoreApiResponseErrorList(
            "test-error",
            500,
            [
                {
                    "code": "api-error",
                    "message": "Name 'openbau' is already taken.",
                }
            ],
        )
        res = self.client.post(
            "/register-name",
            data={
                "name": "openbau",
                "type": "charm",
                "private": "private",
            },
        )
        self.assertEqual(res.status_code, 302)
        self.assertIn(
            "api_error_message=Name+'openbau'+is+already+taken.",
            res.headers["Location"],
        )

        # And the message is rendered on the page as-is.
        follow_res = self.client.get(res.headers["Location"])
        self.assertIn(
            b"Name &#39;openbau&#39; is already taken.", follow_res.data
        )

    def test_register_name_dispute(self):
        res = self.client.get("/register-name-dispute?entity-name=test-name")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Claim the name", res.data)

    def test_register_name_dispute_redirect(self):
        res = self.client.get("/register-name-dispute")
        self.assertEqual(res.status_code, 302)

    def test_register_name_dispute_thank_you_redirect(self):
        res = self.client.get("/register-name-dispute/thank-you")
        self.assertEqual(res.status_code, 302)

    def test_register_name_dispute_thank_you(self):
        res = self.client.get(
            "/register-name-dispute/thank-you?entity-name=test-name"
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(
            b"We will process the details provided with the name dispute.",
            res.data,
        )

    @patch("webapp.store_api.publisher_gateway.unregister_package_name")
    def test_delete_package(self, mock_unregister_package_name):
        mock_unregister_package_name.return_value.status_code = 200
        res = self.client.delete("/packages/test-package")
        self.assertEqual(res.status_code, 200)

    @patch("webapp.store_api.publisher_gateway.unregister_package_name")
    def test_delete_package_failed(self, mock_unregister_package_name):
        mock_unregister_package_name.return_value.status_code = 500
        mock_unregister_package_name.return_value.json = lambda: {
            "error-list": [{"message": "test-error"}]
        }
        res = self.client.delete("/packages/test-package")
        self.assertEqual(res.status_code, 500)

    @patch("webapp.store_api.publisher_gateway.create_track")
    def test_post_create_track(self, mock_create_track):
        mock_create_track.return_value.status_code = 201
        mock_create_track.return_value.json = lambda: {"track": "test-track"}
        res = self.client.post(
            "/test-charm/create-track",
            data={
                "track-name": "test-track",
                "version-pattern": "v1",
                "auto-phasing-percentage": "50",
            },
        )
        self.assertEqual(res.status_code, 201)

    @patch("webapp.store_api.publisher_gateway.create_track")
    def test_post_create_track_already_exists(self, mock_create_track):
        mock_create_track.return_value.status_code = 409
        mock_create_track.return_value.json = lambda: {"track": "test-track"}
        res = self.client.post(
            "/test-charm/create-track",
            data={
                "track-name": "test-track",
                "version-pattern": "v1",
                "auto-phasing-percentage": "50",
            },
        )
        self.assertEqual(res.status_code, 409)

    @patch("webapp.store_api.publisher_gateway.get_releases")
    @patch("webapp.publisher.logic.process_releases")
    @patch("webapp.publisher.logic.get_all_architectures")
    def test_get_releases(
        self,
        mock_get_all_architectures,
        mock_process_releases,
        mock_get_releases,
    ):
        mock_get_releases.return_value = {
            "channel-map": [],
            "package": {"channels": []},
            "revisions": [],
        }
        mock_process_releases.return_value = []
        mock_get_all_architectures.return_value = []
        self.set_session()
        res = self.client.get("/api/packages/test-entity/releases")
        self.assertEqual(res.status_code, 200)
