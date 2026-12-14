# SPDX-License-Identifier: AGPL-3.0-only
from io import BytesIO
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from werkzeug.exceptions import HTTPException, SecurityError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.utils import secure_filename

from .config import Settings
from .models import SCHEMA_REVISION, User, Job, Transcript, Worker, utcnow
from .m365_routes import bp as m365_blueprint
from .local_auth import bp as local_blueprint
from .local_credentials import hash_password
from .auth import bp as auth_blueprint, current_user, install_guard, visibility
from .admin import bp as admin_blueprint
from .sessions import DatabaseSessionInterface
from .storage import job_dir
from .uploads import LANGUAGES, SPEAKERS, save_upload
from .api import bp as api_blueprint
from .api_tokens import bp as api_keys_blueprint
from .api_docs import bp as api_docs_blueprint
from .services import JobService, ServiceError, require_active_owner
from .transcript_reader import read_transcript
from .youtube import create_youtube_job
from .mcp_settings import bp as mcp_settings_blueprint
from .local_uploads import bp as local_uploads_blueprint
from .source import bp as source_blueprint
from .branding import bp as branding_blueprint
from .progress import job_progress
from .queue_status import queue_status as job_queue_status
from .retention_settings import bp as retention_blueprint

STATUSES = {"queued": "Wartet", "importing": "Wird heruntergeladen", "running": "In Bearbeitung", "cancelling": "Wird abgebrochen", "cancelled": "Abgebrochen", "completed": "Fertig", "failed": "Fehlgeschlagen"}
RECORDINGS_PAGE_SIZES = (10, 25, 50, 100)


def create_app(settings=None):
    app = Flask(__name__)
    settings = settings or Settings.from_env()
    app.extensions['brand_logo'] = settings.branding.load_logo()
    if settings.trust_proxy:
        # Only the private Docker network can reach Gunicorn. Caddy overwrites
        # the protocol header; no client-supplied host or port header is trusted.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1, x_host=0, x_port=0, x_prefix=0)
    app.config.update(
        SECRET_KEY=settings.secret_key,
        MAX_CONTENT_LENGTH=settings.max_upload_mb * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=settings.base_url.startswith("https://"),
        WTF_CSRF_TIME_LIMIT=12 * 60 * 60,
        TRUSTED_HOSTS=[settings.domain],
    )
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)
    app.extensions.update(db_engine=engine, sessions=sessions, settings=settings)
    app.session_interface = DatabaseSessionInterface(sessions, settings.secret_key)
    if settings.auth_mode == "local":
        import secrets
        origin = urlsplit(settings.base_url)
        port = origin.port or (443 if origin.scheme == "https" else 80)
        app.config["SESSION_COOKIE_NAME"] = f"audio_local_{port}"
        app.extensions["local_dummy_hash"] = hash_password(settings, secrets.token_urlsafe(24))
    app.register_blueprint(local_blueprint)
    app.register_blueprint(auth_blueprint)
    app.register_blueprint(admin_blueprint)
    app.register_blueprint(m365_blueprint)
    app.register_blueprint(api_blueprint)
    app.register_blueprint(api_keys_blueprint)
    app.register_blueprint(api_docs_blueprint)
    app.register_blueprint(mcp_settings_blueprint)
    app.register_blueprint(local_uploads_blueprint)
    app.register_blueprint(source_blueprint)
    app.register_blueprint(branding_blueprint)
    app.register_blueprint(retention_blueprint)
    install_guard(app)
    csrf = CSRFProtect(app)
    csrf.exempt(api_blueprint)
    csrf.exempt(local_uploads_blueprint)
    (settings.data_dir / "recordings").mkdir(parents=True, exist_ok=True)

    def serialize(job, *, include_preview=False, queue=None):
        return {
            "id": str(job.id), "filename": job.filename, "status": job.status,
            "status_label": STATUSES[job.status], "language": LANGUAGES.get(job.language, job.language),
            "speakers": SPEAKERS.get(job.speakers, job.speakers), "model": job.model,
            "size_bytes": job.size_bytes, "duration_seconds": job.duration_seconds,
            "created_at": job.created_at.isoformat(), "error": job.error,
            "attempts": job.attempts, "url": url_for("detail", job_id=job.id),
            "progress": job_progress(settings, job, include_text=include_preview),
            "queue": queue,
            "source": job.source, "source_label": {"local": "Upload", "onedrive": "OneDrive", "sharepoint": "SharePoint", "mcp": "KI-Upload", "youtube": "YouTube", "youtube_live": "YouTube"}.get(job.source, job.source),
        }

    def load_job(job_id):
        return JobService(settings, sessions, current_user().id).get(job_id)

    def worker_state(session):
        workers = session.scalars(select(Worker).where(Worker.heartbeat_at > utcnow() - timedelta(seconds=60),
                                                      Worker.state.in_(["ready", "starting"]))).all()
        if any(w.state == "ready" for w in workers):
            return {"state": "ready", "label": "Bereit für deine Aufnahme"}
        if workers:
            return {"state": "starting", "label": "Sprachmodell wird vorbereitet · Aufträge bleiben gespeichert"}
        return {"state": "offline", "label": "Worker nicht erreichbar · Aufträge bleiben gespeichert"}

    @app.context_processor
    def shared_context():
        return dict(local_mode=settings.auth_mode == "local", branding=settings.branding, languages=LANGUAGES, speakers=SPEAKERS, statuses=STATUSES,
                    max_upload_mb=settings.max_upload_mb, model=settings.model, current_user=current_user(),
                    is_admin=bool(current_user() and current_user().role == 'admin'))

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        origin = settings.base_url
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; "
            f"script-src {origin}; style-src {origin}; img-src {origin}; "
            f"media-src {origin}; connect-src {origin}; font-src {origin}; "
            "object-src 'none'; frame-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
            f"form-action {origin} https://login.microsoftonline.com"
        )
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(ServiceError)
    def service_error(exc):
        if request.path.startswith('/api/') or request.accept_mimetypes.best == 'application/json':
            return jsonify(error=str(exc)), exc.status
        return render_template("error.html", message=str(exc), code=exc.status), exc.status

    @app.errorhandler(HTTPException)
    def http_error(exc):
        # Host validation runs before Flask can bind the URL map. Rendering the
        # normal template would call url_for without an adapter in that case.
        if isinstance(exc, SecurityError):
            return "Unzulässiger Host.", 400, {"Content-Type": "text/plain; charset=utf-8"}
        message = exc.description
        if exc.code == 413:
            message = f"Die Datei ist zu gross. Maximal {settings.max_upload_mb} MB pro Upload."
        if isinstance(exc, CSRFError):
            message = "Deine Sitzung ist abgelaufen. Bitte lade die Seite neu und versuche es nochmals."
        if request.path.startswith(("/api/", "/m365/api/")) or request.accept_mimetypes.best == "application/json":
            return jsonify(error=message), exc.code
        return render_template("error.html", message=message, code=exc.code), exc.code

    @app.get("/healthz")
    def health():
        try:
            with engine.connect() as connection:
                if connection.scalar(text("SELECT version_num FROM alembic_version")) != SCHEMA_REVISION:
                    return jsonify(status="unavailable"), 503
        except Exception:
            return jsonify(status="unavailable"), 503
        return jsonify(status="ok")

    @app.get("/")
    def index():
        return render_template("index.html", page_sizes=RECORDINGS_PAGE_SIZES,
                               introduction=current_user().first_visit or request.args.get("intro") == "1")

    @app.post("/erste-schritte/abschliessen")
    def dismiss_intro():
        with sessions.begin() as db:
            require_active_owner(db, current_user().id).first_visit = False
        return redirect(url_for("index"), code=303)

    @app.route("/settings/appearance", methods=["GET", "POST"])
    def appearance():
        if request.method == "GET":
            return render_template("appearance.html")
        theme = request.form.get("theme")
        if theme not in ("light", "dark", "system"):
            abort(400, description="Bitte wähle Hell, Dunkel oder System.")
        with sessions.begin() as db:
            require_active_owner(db, current_user().id).theme = theme
        if request.accept_mimetypes.best == "application/json":
            return jsonify(theme=theme)
        return redirect(url_for("appearance"), code=303)

    @app.get("/youtube")
    def youtube():
        with sessions() as db:
            worker = worker_state(db)
        return render_template("youtube.html", worker=worker)

    @app.get("/api/jobs")
    def jobs():
        page = max(1, request.args.get("page", 1, type=int))
        page_size = request.args.get("page_size", type=int)
        if page_size not in RECORDINGS_PAGE_SIZES:
            page_size = RECORDINGS_PAGE_SIZES[0]
        query = request.args.get("q", "").strip()[:200]
        with sessions() as session:
            statement = select(Job).where(visibility())
            if query:
                statement = statement.where(Job.filename.icontains(query, autoescape=True))
            total = session.scalar(select(func.count()).select_from(statement.subquery()))
            pages = max(1, (total + page_size - 1) // page_size)
            page = min(page, pages)
            rows = session.scalars(statement.order_by(Job.created_at.desc(), Job.id.desc())
                                   .offset((page - 1) * page_size).limit(page_size)).all()
            counts = dict(session.execute(select(Job.status, func.count()).where(visibility()).group_by(Job.status)).all())
            queues = job_queue_status(sessions, rows)
            return jsonify(jobs=[serialize(job, queue=queues.get(job.id)) for job in rows], total=total, page=page,
                           pages=pages, counts=counts, worker=worker_state(session))

    @app.post("/jobs")
    def upload():
        job = save_upload(settings, sessions, current_user().id, request.files.get("audio"),
                          request.form.get("language", "auto"), request.form.get("speakers", "none"))
        if request.accept_mimetypes.best == "application/json":
            return jsonify(url=url_for("detail", job_id=job.id)), 201
        return redirect(url_for("detail", job_id=job.id), code=303)

    @app.post("/jobs/youtube")
    def submit_youtube():
        service = JobService(settings, sessions, current_user().id)
        job = create_youtube_job(service, request.form.get("url"), request.form.get("mode", "after_stream"),
                                 request.form.get("language", "auto"), request.form.get("speakers", "none"))
        return redirect(url_for("detail", job_id=job.id), code=303)

    @app.get("/jobs/<uuid:job_id>")
    def detail(job_id):
        job = load_job(job_id)
        passages, details = [], ""
        if job.status == "completed":
            with sessions() as session:
                record = session.get(Transcript, job.id)
                if record:
                    passages, details = read_transcript(record.text_content, record.html_content)
        return render_template("detail.html", job=job, passages=passages, transcript_details=details,
                               queue=job_queue_status(sessions, [job]).get(job.id),
                               progress=job_progress(settings, job, include_text=True))

    @app.get("/api/jobs/<uuid:job_id>")
    def job_status(job_id):
        job = load_job(job_id)
        queue = job_queue_status(sessions, [job]).get(job.id)
        with sessions() as session:
            return jsonify(job=serialize(job, include_preview=True, queue=queue), worker=worker_state(session))

    @app.post("/jobs/<uuid:job_id>/cancel")
    def cancel(job_id):
        JobService(settings, sessions, current_user().id).cancel(job_id)
        return redirect(url_for("detail", job_id=job_id), code=303)

    @app.post("/jobs/<uuid:job_id>/retry")
    def retry(job_id):
        with sessions.begin() as session:
            require_active_owner(session, current_user().id)
            job = session.scalar(select(Job).where(Job.id == job_id, visibility()).with_for_update())
            if job is None:
                abort(404)
            if job.status not in {"failed", "cancelled"}:
                abort(409, description="Nur fehlgeschlagene oder abgebrochene Aufträge können erneut gestartet werden.")
            if job.source == "mcp" and not job.imported_at:
                abort(409, description="Der Dateiimport ist fehlgeschlagen. Bitte die Datei mit einem frischen Download-Link erneut übergeben.")
            job.status, job.error, job.lease_token = "queued", None, None
            job.started_at = job.finished_at = job.heartbeat_at = None
        return redirect(url_for("detail", job_id=job_id), code=303)

    @app.get("/jobs/<uuid:job_id>/files/<kind>")
    def download(job_id, kind):
        job = load_job(job_id)
        directory = job_dir(settings, job.id)
        stem = Path(secure_filename(job.filename)).stem or "aufnahme"
        if kind == "audio":
            path = directory / ("original" + job.extension)
            name = stem + job.extension
        elif kind in {"txt", "html"} and job.status == "completed":
            content = JobService(settings, sessions, current_user().id).transcript(job.id, kind)
            return send_file(BytesIO(content.encode("utf-8")), as_attachment=True,
                             download_name=stem + "." + kind,
                             mimetype="text/plain" if kind == "txt" else "text/html")
        elif kind == "log" and job.status in {"failed", "completed", "cancelled"}:
            path = directory / "attempts" / str(job.attempts) / "processing.log"
            name = stem + ".log"
        else:
            abort(404)
        if not path.is_file():
            abort(404, description="Die Datei ist nicht mehr vorhanden.")
        # HTML and logs are always attachments; transcripts are escaped in the UI.
        inline = kind == "audio" and request.args.get("play") == "1"
        return send_file(path, as_attachment=not inline, download_name=name, conditional=True)

    return app
