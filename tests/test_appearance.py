# SPDX-License-Identifier: AGPL-3.0-only
import uuid

from app.models import EntraIdentity, User
from conftest import TENANT, sign_in


def test_appearance_requires_session_csrf_and_valid_mode(app, client, token):
    guest = app.test_client()
    assert guest.get("/settings/appearance").status_code == 303
    assert 'data-theme="system"' in guest.get("/auth/login").text
    assert client.post("/settings/appearance", data={"theme": "dark"}).status_code == 400
    for mode in ("", "auto", "Dunkel"):
        assert client.post("/settings/appearance", data={"csrf_token": token, "theme": mode}).status_code == 400
    assert 'data-theme="system"' in client.get("/").text


def test_theme_is_per_account_and_survives_new_sessions(app, client, token):
    with app.extensions["sessions"].begin() as db:
        other = User(username="other", display_name="Other", role="user",
                     entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())))
        db.add(other)
        db.flush()
    different_user = sign_in(app.test_client(), other)
    for mode in ("dark", "light", "system"):
        response = client.post("/settings/appearance", headers={"Accept": "application/json"},
                               data={"csrf_token": token, "theme": mode, "user_id": str(other.id)})
        assert response.json == {"theme": mode}
        device = sign_in(app.test_client(), app.config["TEST_USER"])
        for path in ("/", "/settings/appearance", "/api", "/youtube"):
            assert f'data-theme="{mode}"' in device.get(path).text
        assert 'data-theme="system"' in different_user.get("/").text
    response = client.post("/settings/appearance", data={"csrf_token": token, "theme": "dark"})
    assert response.status_code == 303 and response.location == "/settings/appearance"
    assert 'value="dark" checked' in client.get(response.location).text
