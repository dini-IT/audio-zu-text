# SPDX-License-Identifier: AGPL-3.0-only
from sqlalchemy import select

from app.models import Job, User


def test_intro_skip_and_help_are_per_account(app, client, token):
    assert 'id="first-visit"' in client.get("/").text
    assert client.post("/erste-schritte/abschliessen").status_code == 400
    assert client.post("/erste-schritte/abschliessen", data={"csrf_token": token}).status_code == 303
    assert 'id="first-visit"' not in client.get("/").text
    assert 'id="first-visit"' in client.get("/?intro=1").text
    with app.extensions["sessions"].begin() as db:
        other = User(username="zweites", display_name="Zweites Konto", role="user")
        db.add(other)
        db.flush()
        assert other.first_visit


def test_intro_ends_only_after_accepted_job_and_survives_deletion(app, client, upload):
    assert upload("invalid.html").status_code == 400
    assert 'id="first-visit"' in client.get("/").text
    assert upload().status_code == 201
    with app.extensions["sessions"].begin() as db:
        db.delete(db.scalar(select(Job)))
    assert 'id="first-visit"' not in client.get("/").text
    assert client.get("/static/sample/sonntag.m4a").status_code == 200
