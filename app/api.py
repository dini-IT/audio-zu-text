# SPDX-License-Identifier: AGPL-3.0-only
"""Versioned bearer API; browser sessions never authenticate these routes."""
from flask import Blueprint, abort, current_app, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from .auth import current_user, dependencies
from .services import JobService
from .m365_auth import decrypt
from .uploads import save_upload
from .webhooks import prepare_webhook
from .api_docs import specification_data
from .youtube import create_youtube_job

bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")


def service():
    return JobService(*dependencies(), current_user().id)


def owned_job(job_id):
    return service().get(job_id)


def serialize(job):
    return service().serialize(job)


def accepted_job(job, **extra):
    view = serialize(job)
    return jsonify(job=view, **extra), 202, {"Location": view["status_url"]}


@bp.get("/me")
def me():
    user = current_user()
    return jsonify(id=str(user.id), display_name=user.display_name, role=user.role)


@bp.post("/jobs")
def create_job():
    if request.mimetype != "multipart/form-data":
        abort(415, description="Audio-Uploads benötigen multipart/form-data.")
    settings, sessions = dependencies()
    url = request.form.get("webhook_url", "").strip()
    supplied_secret = request.form.get("webhook_secret", "")
    if supplied_secret and not url:
        abort(400, description="webhook_secret benötigt webhook_url.")
    extra, secret = {}, None
    if url:
        try:
            extra, secret = prepare_webhook(url, supplied_secret, settings)
        except ValueError as exc:
            abort(400, description=str(exc))
    job = save_upload(settings, sessions, current_user().id, request.files.get("audio"),
                      request.form.get("language", "auto"), request.form.get("speakers", "none"),
                      idempotency_key=request.headers.get("Idempotency-Key"),
                      fingerprint_extra=[url, supplied_secret], **extra)
    if secret:
        return accepted_job(job, webhook_signing_secret=decrypt(settings, job.webhook_secret_ciphertext))
    return accepted_job(job)


@bp.post("/jobs/youtube")
def submit_youtube():
    # This route accepts a link and options, so it needs much less space than an audio upload.
    request.max_content_length = min(request.max_content_length, 16 * 1024)
    try:
        payload = request.get_json()
    except RequestEntityTooLarge:
        return jsonify(error="Die JSON-Anfrage für den YouTube-Auftrag ist zu gross."), 413
    except RecursionError:
        abort(400, description="Ein flaches JSON-Objekt mit dem Feld url ist erforderlich.")
    if not isinstance(payload, dict) or "url" not in payload:
        abort(400, description="Ein JSON-Objekt mit dem Feld url ist erforderlich.")
    if payload.keys() - {"url", "mode", "language", "speakers", "model"}:
        abort(400, description="Erlaubte Felder sind url, mode, language, speakers und model.")
    if not all(isinstance(value, str) for value in payload.values()):
        abort(400, description="Die Werte für den YouTube-Auftrag müssen Zeichenketten sein.")
    job = create_youtube_job(service(), idempotency_key=request.headers.get("Idempotency-Key"), **payload)
    return accepted_job(job)


@bp.get("/jobs")
def list_jobs():
    return jsonify(service().list(request.args.get("page", 1, type=int)))


@bp.get("/jobs/<uuid:job_id>")
def get_job(job_id):
    return jsonify(job=serialize(owned_job(job_id)))


@bp.get("/jobs/<uuid:job_id>/transcript")
def transcript(job_id):
    job = owned_job(job_id)
    kind = request.args.get("format", "txt")
    if kind not in {"txt", "html"}:
        abort(400, description="format muss txt oder html sein.")
    if job.status != "completed":
        abort(409, description="Das Transkript ist noch nicht verfügbar.")
    return current_app.view_functions["download"](job_id, kind)


@bp.post("/jobs/<uuid:job_id>/cancel")
def cancel_job(job_id):
    job = service().cancel(job_id)
    return jsonify(job=serialize(job)), 202 if job.status == "cancelling" else 200


@bp.get("/jobs/<uuid:job_id>/audio")
def audio(job_id):
    owned_job(job_id)
    return current_app.view_functions["download"](job_id, "audio")


@bp.get("/openapi.json")
def specification():
    return jsonify(specification_data())
