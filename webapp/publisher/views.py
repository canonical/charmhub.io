from redis_cache.cache_utility import redis_cache
from canonicalwebteam.exceptions import (
    PublisherMacaroonRefreshRequired,
    StoreApiError,
    StoreApiResourceNotFound,
    StoreApiResponseError,
    StoreApiResponseErrorList,
)
from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
    make_response,
)
from flask.json import jsonify
from flask_wtf.csrf import generate_csrf
from webapp import authentication
from webapp.config import DETAILS_VIEW_REGEX
from webapp.decorators import login_required, cached_redirect
from webapp.publisher.logic import get_all_architectures, process_releases
from webapp.observability.utils import trace_function
from webapp.store_api import device_gateway, publisher_gateway
from webapp.utils.emailer import get_emailer
from webapp.solutions.logic import (
    get_publisher_solutions,
    register_solution,
    get_user_teams_for_solutions,
    get_solution_from_backend,
    update_solution,
    solution_name_exists,
    group_solution_drafts,
    get_solution_categories,
)
from webapp.publisher.form_processors import (
    process_solution_form_data,
    create_error_context,
)
from datetime import datetime
import uuid
from urllib.parse import quote

preview_cache = {}


def paginate_pages(current_page, total_pages):
    truncate_threshold = 10
    page_numbers = list(range(1, total_pages + 1))
    truncated = total_pages > truncate_threshold

    if not truncated:
        return page_numbers

    start = current_page - 2
    end = current_page + 1

    if current_page in (1, 2):
        start = 1
        end = min(total_pages - 1, current_page + 3)

    if current_page in (total_pages, total_pages - 1):
        start = max(1, total_pages - 4)
        end = total_pages - 1

    visible_pages = page_numbers[start:end]
    pages: list[int | None] = [1]

    if 2 not in visible_pages:
        pages.append(None)

    pages.extend(visible_pages)

    if total_pages - 1 not in visible_pages:
        pages.append(None)

    pages.append(total_pages)

    return pages


def render_solution_form_with_errors(
    template_name, errors, form_data=None, solution=None, status=400
):
    username = session["account"]["username"]
    user_teams = get_user_teams_for_solutions(username)

    context = create_error_context(errors, solution, user_teams, form_data)
    context["categories"] = get_solution_categories()

    return render_template(template_name, **context), status


publisher = Blueprint(
    "publisher",
    __name__,
    template_folder="/templates",
    static_folder="/static",
)


@publisher.route("/api/solutions/csrf-token")
@login_required
def solutions_csrf_token():
    response = jsonify({"csrf_token": generate_csrf()})
    response.headers["Cache-Control"] = "no-store"
    response.headers.add("Vary", "Cookie")
    return response


@trace_function
@publisher.route("/account/details")
@login_required
def get_account_details():
    return render_template("publisher/account-details.html")


def get_package_unlisted(entity_name):
    key = f"package_unlisted:{entity_name}"
    unlisted = redis_cache.get(key, expected_type=bool)
    if unlisted is not None:
        return unlisted
    try:
        details = device_gateway.get_item_details(
            entity_name, fields=["result.unlisted"]
        )
        unlisted = details.get("result", {}).get("unlisted", False)
    except StoreApiResourceNotFound:
        # Callers have confirmed the package already exists through Publisher APIs
        # (get_package_metadata, get_account_packages); hence a 404 here means it 
        # is not publicly available (i.e. never released, hence 'unlisted')
        unlisted = True
    except StoreApiResponseErrorList:
        unlisted = False
    redis_cache.set(key, unlisted, ttl=300)
    return unlisted


@trace_function
def get_package_metadata(entity_name):
    key = f"package_metadata:{session['account']['id']}:{entity_name}"
    package = redis_cache.get(key, expected_type=dict)
    if not package:
        package = publisher_gateway.get_package_metadata(session, entity_name)
    if "unlisted" not in package:
        package["unlisted"] = get_package_unlisted(entity_name)
    redis_cache.set(key, package, ttl=300)
    return package


def clear_listing_caches(entity_name):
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

    redis_cache.delete(
        f"package_metadata:{session['account']['id']}:{entity_name}"
    )
    redis_cache.delete((f"package_details:{entity_name}", public_cache_parts))
    redis_cache.delete((f"package:{entity_name}", public_cache_parts))
    redis_cache.delete((f"{entity_name}:details-overview", public_cache_parts))


@trace_function
@publisher.route(
    '/<regex("'
    + DETAILS_VIEW_REGEX
    + '"):entity_name>/'
    + '<regex("listing|releases|publicise|collaboration|settings"):path>'
)
@login_required
def get_publisher(entity_name, path):
    session["developer_token"] = session["account-auth"]
    package = get_package_metadata(entity_name)
    context = {
        "package": package,
    }
    return render_template("publisher/publisher.html", **context)


@trace_function
@publisher.route(
    '/api/packages/<regex("' + DETAILS_VIEW_REGEX + '"):entity_name>',
)
@login_required
def get_package(entity_name):
    session["developer_token"] = session["account-auth"]
    package = get_package_metadata(entity_name)
    return jsonify({"data": package, "success": True})


@trace_function
@publisher.route(
    '/api/packages/<regex("' + DETAILS_VIEW_REGEX + '"):entity_name>',
    methods=["PATCH"],
)
@login_required
def update_package(entity_name):
    payload = request.get_json()

    res = {}

    try:
        package = publisher_gateway.update_package_metadata(
            session["account-auth"], "charm", entity_name, payload
        )
        clear_listing_caches(entity_name)
        res["data"] = package
        res["success"] = True
        res["message"] = ""
        response = make_response(res, 200)
    except StoreApiResponseErrorList as error_list:
        error_messages = [
            f"{error.get('message', 'Unable to update this charm or bundle')}"
            for error in error_list.errors
        ]
        if "unauthorized" in error_messages:
            res["message"] = "Package not found"
        else:
            res["message"] = " ".join(error_messages) or str(error_list)
        res["success"] = False
        response = make_response(res, error_list.status_code)
    except StoreApiError as error:
        res["message"] = str(error) or "Unable to update this charm or bundle"
        res["success"] = False
        response = make_response(res, 500)

    return response


@trace_function
@publisher.route("/charms")
@publisher.route("/bundles")
@login_required
def list_page():
    items_per_page = 10
    page_type = request.path[1:-1]
    page = request.args.get("page", default=1, type=int)
    if not page or page < 1:
        page = 1
    key = f"account_packages:{session['account']['id']}:{page_type}"
    context = redis_cache.get(key, expected_type=dict)
    if not context:
        publisher_charms = publisher_gateway.get_account_packages(
            session["account-auth"], "charm", include_collaborations=True
        )

        acc_id = session["account"]["id"]
        context = {
            "published": [
                {**c, "is_owner": c["publisher"]["id"] == acc_id}
                for c in publisher_charms
                if c["status"] == "published" and c["type"] == page_type
            ],
            "registered": [
                {**c, "is_owner": c["publisher"]["id"] == acc_id}
                for c in publisher_charms
                if c["status"] == "registered" and c["type"] == page_type
            ],
            "page_type": page_type,
        }
        redis_cache.set(key, context, ttl=600)

    total_items = len(context["published"])
    total_pages = max(1, (total_items + items_per_page - 1) // items_per_page)
    if page > total_pages:
        page = total_pages

    start = (page - 1) * items_per_page
    end = start + items_per_page
    context["published"] = [
        {
            **package,
            "unlisted": (
                package["unlisted"]
                if "unlisted" in package
                else get_package_unlisted(package["name"])
            ),
        }
        for package in context["published"][start:end]
    ]
    context["pagination"] = {
        "current_page": page,
        "total_pages": total_pages,
        "has_prev": page > 1,
        "has_next": page < total_pages,
        "pages": paginate_pages(page, total_pages),
    }

    return render_template("publisher/list.html", **context)


@trace_function
@publisher.route("/solutions")
@login_required
def solutions_page():
    username = session["account"]["username"]

    # Get solutions data according to launchpad group
    solutions = group_solution_drafts(get_publisher_solutions(username))

    context = {
        "solutions": solutions,
        "page_type": "solution",
    }

    return render_template("publisher/solutions.html", **context)


@trace_function
@publisher.route("/accept-invite")
@login_required
@cached_redirect
def accept_invite():
    return render_template("publisher/accept-invite.html")


@trace_function
@publisher.route("/accept-invite", methods=["POST"])
@login_required
def accept_post_invite():
    res = {}

    try:
        token = request.form.get("token")
        package = request.form.get("package")
        response = publisher_gateway.accept_invite(
            session["account-auth"], package, token
        )

        if response.status_code == 204:
            res["success"] = True
            return make_response(res, 200)
        else:
            res["success"] = False
            errors = response.json().get("error-list", [])
            res["message"] = (
                errors[0].get("message") if errors else "Unknown error"
            )
            return make_response(res, response.status_code)

    except PublisherMacaroonRefreshRequired:
        authentication.empty_session(session)
        res["success"] = False
        res["reauth_required"] = True
        return make_response(res, 401)
    except StoreApiResponseErrorList as error_list:
        res["success"] = False
        error_messages = [
            f"{error.get('message', 'An error occured')}"
            for error in error_list.errors
        ]
        res["message"] = " ".join(error_messages)
        return make_response(res, error_list.status_code)
    except StoreApiResponseError as error:
        res["success"] = False
        res["message"] = str(error)
        return make_response(res, error.status_code)
    except Exception:
        res["success"] = False
        res["message"] = "An error occured"

    return make_response(res, 500)


@trace_function
@publisher.route("/reject-invite", methods=["POST"])
@login_required
def reject_post_invite():
    res = {}

    try:
        token = request.form.get("token")
        package = request.form.get("package")
        response = publisher_gateway.reject_invite(
            session["account-auth"], package, token
        )

        if response.status_code == 204:
            res["success"] = True
            return make_response(res, 200)
        else:
            res["success"] = False
            res["message"] = "An error occured"
            return make_response(res, 200)

    except PublisherMacaroonRefreshRequired:
        authentication.empty_session(session)
        res["success"] = False
        res["reauth_required"] = True
        return make_response(res, 401)
    except StoreApiResponseErrorList as error_list:
        res["success"] = False
        error_messages = [
            f"{error.get('message', 'An error occured')}"
            for error in error_list.errors
        ]
        res["message"] = " ".join(error_messages)
        response = make_response(res, 500)
    except Exception:
        res["success"] = False
        res["message"] = "An error occured"

    return response


@trace_function
@publisher.route(
    '/api/packages/<regex("'
    + DETAILS_VIEW_REGEX
    + '"):entity_name>/collaborators',
)
@login_required
def get_collaborators(entity_name):
    res = {}

    try:
        collaborators = publisher_gateway.get_collaborators(
            session["account-auth"], entity_name
        )
        res["success"] = True
        res["data"] = collaborators
        response = make_response(res, 200)
    except StoreApiResponseErrorList as error_list:
        error_messages = [
            f"{error.get('message', 'An error occured')}"
            for error in error_list.errors
        ]
        res["message"] = " ".join(error_messages)
        res["success"] = False
        response = make_response(res, 500)

    return response


@trace_function
@publisher.route(
    '/api/packages/<regex("' + DETAILS_VIEW_REGEX + '"):entity_name>/invites',
)
@login_required
def get_pending_invites(entity_name):
    res = {}

    try:
        invites = publisher_gateway.get_pending_invites(
            session["account-auth"], entity_name
        )
        res["success"] = True
        res["data"] = invites["invites"]
        response = make_response(res, 200)
    except StoreApiResponseErrorList as error_list:
        error_messages = [
            f"{error.get('message', 'An error occured')}"
            for error in error_list.errors
        ]
        res["message"] = " ".join(error_messages)
        res["success"] = False
        response = make_response(res, 500)

    return response


@trace_function
@publisher.route(
    '/api/packages/<regex("' + DETAILS_VIEW_REGEX + '"):entity_name>/invites',
    methods=["POST"],
)
@login_required
def invite_collaborators(entity_name):
    res = {}

    try:
        collaborators = request.form.get("collaborators")
        if not collaborators:
            res["success"] = False
            res["message"] = "No collaborators provided"
            return make_response(res, 400)

        result = publisher_gateway.invite_collaborators(
            session["account-auth"], entity_name, [collaborators]
        )

        token = result["tokens"][0]["token"]

        invite_link = (
            f"https://charmhub.io/accept-invite?package={entity_name}"
            f"&token={quote(token, safe='')}"
        )
        emailer = get_emailer()
        emailer.send_email_template(
            template_path="emails/collaborator-invite.html",
            to_email=collaborators,
            context={
                "charm_name": entity_name,
                "invite_link": invite_link,
            },
            subject=(
                f"You have been invited to as a collaborator on "
                f"{entity_name} in Charmhub"
            ),
        )

        res["success"] = True
        res["data"] = result["tokens"]
        return make_response(res, 200)
    except StoreApiResponseErrorList as error_list:
        res["success"] = False
        messages = [
            f"{error.get('message', 'An error occurred')}"
            for error in error_list.errors
        ]
        res["message"] = (" ").join(messages)
    except Exception:
        res["success"] = False
        res["message"] = "An error occurred"
        raise

    return make_response(res, 500)


@trace_function
@publisher.route(
    '/api/packages/<regex("' + DETAILS_VIEW_REGEX + '"):entity_name>/invites',
    methods=["DELETE"],
)
@login_required
def revoke_invite(entity_name):
    res = {}

    try:
        collaborator = request.form.get("collaborator")
        response = publisher_gateway.revoke_invites(
            session["account-auth"], entity_name, [collaborator]
        )

        if response.status_code == 204:
            res["success"] = True
            return make_response(res, 200)
        else:
            res["success"] = False
            res["message"] = "An error occurred"
            return make_response(res, 500)

    except StoreApiResponseErrorList as error_list:
        res["success"] = False
        messages = [
            f"{error.get('message', 'An error occurred')}"
            for error in error_list.errors
        ]
        res["message"] = (" ").join(messages)

    return make_response(res, 500)


@trace_function
@publisher.route("/register-name")
@login_required
def register_name():
    entity_name = request.args.get("entity_name", default="", type=str)

    invalid_name_str = request.args.get(
        "invalid_name", default="False", type=str
    )
    invalid_name = invalid_name_str == "True"

    reserved_name_str = request.args.get(
        "reserved_name", default="False", type=str
    )
    reserved_name = reserved_name_str == "True"

    already_registered_str = request.args.get(
        "already_registered", default="False", type=str
    )
    already_registered = already_registered_str == "True"

    already_owned_str = request.args.get(
        "already_owned", default="False", type=str
    )
    already_owned = already_owned_str == "True"

    api_error_message = request.args.get(
        "api_error_message", default="", type=str
    )

    context = {
        "entity_name": entity_name,
        "reserved_name": reserved_name,
        "invalid_name": invalid_name,
        "already_owned": already_owned,
        "already_registered": already_registered,
        "api_error_message": api_error_message,
    }
    return render_template("publisher/register-name.html", **context)


@trace_function
@publisher.route("/register-name", methods=["POST"])
@login_required
def post_register_name():
    data = {
        "name": request.form["name"],
        "type": "charm",
        "private": True if request.form.get("private") == "private" else False,
    }

    try:
        result = publisher_gateway.register_package_name(
            session["account-auth"], data
        )
        if result:
            flash(
                f"Your {data['type']} name has been successfully registered.",
                "positive",
            )
            # Invalidate the cached /charms or /bundles list so the
            # newly registered name shows up immediately on redirect,
            # instead of waiting for the 10 minute cache TTL to expire.
            redis_cache.delete(
                f"account_packages:{session['account']['id']}:{data['type']}"
            )
    except StoreApiResponseErrorList as api_response_error_list:
        for error in api_response_error_list.errors:
            if error["code"] == "reserved-name":
                return redirect(
                    url_for(
                        ".register_name",
                        entity_name=data["name"],
                        reserved_name=True,
                    )
                )
            elif error["code"] == "already-registered":
                return redirect(
                    url_for(
                        ".register_name",
                        entity_name=data["name"],
                        already_registered=True,
                    )
                )
            elif error["code"] == "already-owned":
                return redirect(
                    url_for(
                        ".register_name",
                        entity_name=data["name"],
                        already_owned=True,
                    )
                )
            else:
                # For any other error code (e.g. the generic "api-error"
                # the API sometimes uses to wrap more specific failures,
                # such as the name already being taken by another
                # publisher), relay the API's own message instead of
                # guessing what went wrong.
                return redirect(
                    url_for(
                        ".register_name",
                        entity_name=data["name"],
                        api_error_message=error.get(
                            "message", "Something went wrong."
                        ),
                    )
                )

    if data["type"] == "charm":
        return redirect("/charms")
    elif data["type"] == "bundle":
        return redirect("/bundles")


@trace_function
@publisher.route("/register-name-dispute")
@login_required
def register_name_dispute():
    entity_name = request.args.get("entity-name", type=str)

    if not entity_name:
        return redirect(url_for(".register_name", entity_name=entity_name))

    return render_template(
        "publisher/register-name-dispute/index.html", entity_name=entity_name
    )


@trace_function
@publisher.route("/register-name-dispute/thank-you")
@login_required
def register_name_dispute_thank_you():
    entity_name = request.args.get("entity-name", type=str)

    if not entity_name:
        return redirect(url_for(".register_name", entity_name=entity_name))

    return render_template(
        "publisher/register-name-dispute/thank-you.html",
        entity_name=entity_name,
    )


@trace_function
@publisher.route("/packages/<package_name>", methods=["DELETE"])
@login_required
def delete_package(package_name):
    resp = publisher_gateway.unregister_package_name(
        session["account-auth"], package_name
    )
    if resp.status_code == 200:
        # Invalidate the cached /charms and /bundles lists so the
        # unregistered name disappears immediately on reload, instead
        # of waiting for the 10 minute cache TTL to expire. We don't
        # know here whether the package was a charm or bundle, so
        # clear both.
        account_id = session["account"]["id"]
        redis_cache.delete(f"account_packages:{account_id}:charm")
        redis_cache.delete(f"account_packages:{account_id}:bundle")
        return ("", 200)
    return (
        jsonify({"error": resp.json()["error-list"][0]["message"]}),
        resp.status_code,
    )


@trace_function
@publisher.route("/<charm_name>/create-track", methods=["POST"])
@login_required
def post_create_track(charm_name):
    track_name = request.form.get("track-name")
    version_pattern = request.form.get("version-pattern")
    auto_phasing_percentage = request.form.get("auto-phasing-percentage")

    if auto_phasing_percentage is not None:
        auto_phasing_percentage = float(auto_phasing_percentage)

    response = publisher_gateway.create_track(
        session,
        charm_name,
        track_name,
        version_pattern,
        auto_phasing_percentage,
    )
    if response.status_code == 201:
        return response.json(), response.status_code
    if response.status_code == 409:
        return (
            jsonify({"error": "Track already exists."}),
            response.status_code,
        )
    if "error-list" in response.json():
        return (
            jsonify({"error": response.json()["error-list"][0]["message"]}),
            response.status_code,
        )
    return response.json(), response.status_code


@trace_function
@publisher.route(
    '/api/packages/<regex("' + DETAILS_VIEW_REGEX + '"):entity_name>/releases',
)
@login_required
def get_releases(entity_name: str):
    key = f"package_releases:{session['account']['id']}:{entity_name}"
    res = redis_cache.get(key, expected_type=dict) or {}

    try:
        if not res:
            release_data = publisher_gateway.get_releases(
                session["account-auth"], entity_name
            )
            res["success"] = True

            res["data"] = {}

            res["data"]["releases"] = process_releases(
                release_data["channel-map"],
                release_data["package"]["channels"],
                release_data["revisions"],
            )
            res["data"]["all_architectures"] = get_all_architectures(
                res["data"]["releases"]
            )
            redis_cache.set(key, res, ttl=300)
        response = make_response(res, 200)

    except StoreApiResponseErrorList as error_list:
        error_messages = [
            f"{error.get('message', 'An error occured')}"
            for error in error_list.errors
        ]
        res["message"] = " ".join(error_messages)
        res["success"] = False
        response = make_response(res, 500)

    return response


@publisher.route("/validate-solution-name")
@login_required
def validate_solution_name():
    name = request.args.get("name", "").strip()

    if not name:
        return jsonify({"exists": False})

    exists = solution_name_exists(name)
    return jsonify({"exists": exists})


@publisher.route("/register-solution")
@login_required
def show_register_solution_form():
    username = session["account"]["username"]

    user_teams = get_user_teams_for_solutions(username)

    context = {
        "user_teams": user_teams,
    }
    return render_template("publisher/register-solution.html", **context)


@publisher.route("/register-solution", methods=["POST"])
@login_required
def submit_register_solution():
    username = session["account"]["username"]

    form_data = {
        field: request.form.get(field, "").strip()
        for field in [
            "name",
            "title",
            "summary",
            "publisher",
            "platform",
            "creator_email",
            "mattermost_handle",
        ]
    }

    if not all(
        [
            form_data["name"],
            form_data["title"],
            form_data["summary"],
            form_data["publisher"],
            form_data["creator_email"],
        ]
    ):
        return render_solution_form_with_errors(
            "publisher/register-solution.html",
            [
                {
                    "code": "missing-fields",
                    "message": "All required fields must be filled.",
                }
            ],
            form_data,
        )

    if solution_name_exists(form_data["name"]):
        return render_solution_form_with_errors(
            "publisher/register-solution.html",
            [
                {
                    "code": "name-already-exists",
                    "message": (
                        "A solution with the name "
                        f"'{form_data['name']}' already exists. "
                        "Please choose a different name."
                    ),
                }
            ],
            form_data,
        )

    solution_data = {
        "name": form_data["name"],
        "title": form_data["title"],
        "summary": form_data["summary"],
        "publisher": form_data["publisher"],
        "platform": form_data["platform"],
        "creator_email": form_data["creator_email"],
    }
    if form_data["mattermost_handle"]:
        solution_data["mattermost_handle"] = form_data["mattermost_handle"]

    result = register_solution(username, solution_data)

    if "error" in result:
        return render_solution_form_with_errors(
            "publisher/register-solution.html",
            [{"code": "api-error", "message": result["error"]}],
            form_data,
        )
    if "error-list" in result and result["error-list"]:
        return render_solution_form_with_errors(
            "publisher/register-solution.html",
            result["error-list"],
            form_data,
            status=422,
        )

    flash(
        (
            f"Your solution '{form_data['title']}' has been successfully "
            "registered and is pending name review."
        ),
        "positive",
    )

    return redirect("/solutions")


@publisher.route("/solutions/edit/<hash>")
@login_required
def edit_solution_form(hash):
    solution = get_solution_from_backend(hash, prefer_authenticated=True)
    if not solution:
        flash("Solution not found.", "negative")
        return redirect("/solutions")

    if solution.get("status") not in [
        "draft",
        "published",
        "pending_metadata_review",
    ]:
        flash(
            "This solution cannot be edited in its current status.", "negative"
        )
        return redirect("/solutions")

    username = session["account"]["username"]

    if solution.get("status") == "published" and solution.get("draft_update"):
        draft = solution["draft_update"]
        flash(
            "A draft update already exists for this solution. "
            "We've opened that draft so you can continue where you left off.",
            "information",
        )
        return redirect(f"/solutions/edit/{draft['hash']}")

    user_teams = get_user_teams_for_solutions(username)

    context = {
        "user_teams": user_teams,
        "solution": solution,
        "categories": get_solution_categories(),
    }
    return render_template("solutions/edit-solution.html", **context)


def cleanup_old_previews():
    now = datetime.now()
    expired_keys = [
        key
        for key, (_, timestamp) in preview_cache.items()
        if (now - timestamp).total_seconds() > 300
    ]
    for key in expired_keys:
        del preview_cache[key]


@publisher.route("/solutions/edit/<hash>", methods=["POST"])
@login_required
def submit_edit_solution(hash):
    # Get solution data from backend first
    solution = get_solution_from_backend(hash, prefer_authenticated=True)
    if not solution:
        flash("Solution not found.", "negative")
        return redirect("/solutions")

    # Check if solution can be edited
    # (only draft, published, or pending_metadata_review solutions)
    if solution.get("status") not in [
        "draft",
        "published",
        "pending_metadata_review",
    ]:
        flash(
            "This solution cannot be edited in its current status.", "negative"
        )
        return redirect("/solutions")

    username = session["account"]["username"]

    form_data = process_solution_form_data()

    action = request.form.get("action", "save_draft")

    if action == "preview":
        preview_key = str(uuid.uuid4().hex[:16])

        cleanup_old_previews()

        preview_cache[preview_key] = (
            {"solution": solution, "form_data": form_data},
            datetime.now(),
        )

        return jsonify({"success": True, "preview_key": preview_key})

    result = update_solution(
        username,
        solution["name"],
        solution["revision"],
        form_data,
        submit=action != "save_draft",
    )

    if "error" in result:
        flash(f"Failed to update solution: {result['error']}", "negative")
        return render_solution_form_with_errors(
            "solutions/edit-solution.html",
            [{"code": "api-error", "message": result["error"]}],
            form_data,
            solution,
        )

    if "error-list" in result and result["error-list"]:
        flash(
            "Failed to update solution due to validation errors.", "negative"
        )
        return render_solution_form_with_errors(
            "solutions/edit-solution.html",
            result["error-list"],
            form_data,
            solution,
        )

    if action == "save_draft":
        flash(
            f"Your draft for '{form_data['title']}' has been saved.",
            "positive",
        )
    elif action == "submit_for_review":
        flash(
            f"Your solution '{form_data['title']}' "
            "has been submitted for metadata review.",
            "positive",
        )
    elif action == "update":
        flash(
            f"Your solution '{form_data['title']}' "
            "has been successfully updated.",
            "positive",
        )

    return redirect("/solutions")
