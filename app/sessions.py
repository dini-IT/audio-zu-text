# SPDX-License-Identifier: AGPL-3.0-only
"""Opaque browser cookies; encrypted session state stays in PostgreSQL."""
import base64
import hashlib
import json
import secrets
import uuid
from datetime import timedelta

from cryptography.fernet import Fernet, InvalidToken
from flask.sessions import SessionInterface, SessionMixin
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert
from werkzeug.datastructures import CallbackDict

from .models import BrowserSession, utcnow


class ServerSession(CallbackDict, SessionMixin):
    def __init__(self, data=None, sid=None):
        super().__init__(data, lambda obj: setattr(obj, "modified", True))
        self.sid = sid or secrets.token_hex(32)
        self.modified = False
        self.source_sid = sid
        self.new = sid is None

    def rotate(self):
        self.sid = secrets.token_hex(32)
        self.modified = True
        self.new = True


class DatabaseSessionInterface(SessionInterface):
    session_class = ServerSession
    lifetime = 12 * 60 * 60

    def __init__(self, sessions, secret):
        self.sessions = sessions
        self.signer = URLSafeTimedSerializer(secret, salt="browser-session-v2")
        key = base64.urlsafe_b64encode(hashlib.sha256(("server-session:" + secret).encode()).digest())
        self.cipher = Fernet(key)

    def open_session(self, app, request):
        cookie = request.cookies.get(self.get_cookie_name(app))
        if cookie:
            try:
                sid = self.signer.loads(cookie, max_age=self.lifetime)
                if not isinstance(sid, str) or len(sid) != 64:
                    raise BadSignature("invalid session")
                with self.sessions() as db:
                    record = db.get(BrowserSession, sid)
                    if record and record.expires_at > utcnow():
                        return ServerSession(json.loads(self.cipher.decrypt(record.payload.encode())), sid)
            except (BadSignature, InvalidToken, ValueError, TypeError):
                pass
        return ServerSession()

    def save_session(self, app, session, response):
        if not session.modified:
            return
        with self.sessions.begin() as db:
            db.execute(delete(BrowserSession).where(BrowserSession.expires_at < utcnow()))
            if session.new and session.source_sid:
                deleted = db.execute(delete(BrowserSession).where(BrowserSession.id == session.source_sid)).rowcount
                if not deleted:
                    return
            if not session:
                db.execute(delete(BrowserSession).where(BrowserSession.id == session.sid))
                response.delete_cookie(self.get_cookie_name(app), path="/")
                return
            values = dict(id=session.sid, payload=self.cipher.encrypt(json.dumps(dict(session)).encode()).decode(),
                          expires_at=utcnow() + timedelta(seconds=self.lifetime),
                          user_id=uuid.UUID(session['user_id']) if session.get('user_id') else None)
            if session.new:
                db.execute(insert(BrowserSession).values(**values))
            else:
                # A parallel response must never resurrect a logged-out or revoked session.
                changed = db.execute(update(BrowserSession).where(BrowserSession.id == session.sid).values(
                    **{key: value for key, value in values.items() if key != 'id'})).rowcount
                if not changed:
                    return
        response.set_cookie(self.get_cookie_name(app), self.signer.dumps(session.sid), max_age=self.lifetime,
                            httponly=True, secure=self.get_cookie_secure(app), samesite="Lax", path="/")
        response.vary.add("Cookie")
