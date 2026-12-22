from fastapi.testclient import TestClient

import cloud_server


def make_client(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud_server, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setattr(cloud_server, "RATE_BUCKETS", {})
    cloud_server.initialize_db()
    return TestClient(cloud_server.app)


def test_account_pair_queue_and_result_are_account_scoped(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    account = client.post("/api/auth/register", json={"email": "one@example.com", "password": "Long-Unique-Password-123"})
    assert account.status_code == 200
    assert client.get("/api/account").json()["email"] == "one@example.com"

    pair = client.post("/api/devices/pair-code", json={"device_name": "Jayesh Laptop"})
    assert pair.status_code == 200
    code = pair.json()["code"]
    paired = client.post("/api/agent/pair", json={"code": code, "device_name": "Jayesh Laptop"})
    assert paired.status_code == 200
    device_token = paired.json()["device_token"]
    assert client.post("/api/agent/pair", json={"code": code, "device_name": "Second use"}).status_code == 400

    queue = client.post("/api/commands", json={"command": "open Notepad"})
    assert queue.status_code == 202
    command_id = queue.json()["command_id"]

    task = client.get("/api/agent/poll?wait_seconds=0", headers={"Authorization": f"Bearer {device_token}"})
    assert task.json()["task"]["id"] == command_id
    assert task.json()["task"]["command"] == "open Notepad"

    result = client.post("/api/agent/result", headers={"Authorization": f"Bearer {device_token}"},
                         json={"command_id": command_id, "reply": "Opened Notepad", "ok": True})
    assert result.status_code == 200
    assert client.get(f"/api/commands/{command_id}").json()["reply"] == "Opened Notepad"


def test_commands_require_login_and_online_agent(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    assert client.post("/api/commands", json={"command": "open Chrome"}).status_code == 401
    client.post("/api/auth/register", json={"email": "two@example.com", "password": "Another-Unique-Password-123"})
    response = client.post("/api/commands", json={"command": "open Chrome"})
    assert response.status_code == 409
    assert "offline" in response.json()["detail"].lower()


def test_login_and_device_revoke(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    client.post("/api/auth/register", json={"email": "three@example.com", "password": "Third-Unique-Password-123"})
    client.post("/api/auth/logout")
    assert client.get("/api/account").status_code == 401
    assert client.post("/api/auth/login", json={"email": "three@example.com", "password": "Third-Unique-Password-123"}).status_code == 200
    pair_code = client.post("/api/devices/pair-code", json={}).json()["code"]
    paired = client.post("/api/agent/pair", json={"code": pair_code, "device_name": "PC"}).json()
    token = paired["device_token"]
    assert client.get("/api/agent/poll?wait_seconds=0", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    revoke = client.delete(f"/api/devices/{paired['device_id']}")
    assert revoke.status_code == 200
    assert client.get("/api/agent/poll?wait_seconds=0", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_users_cannot_read_each_others_commands(tmp_path, monkeypatch):
    owner = make_client(tmp_path, monkeypatch)
    owner.post("/api/auth/register", json={"email": "owner@example.com", "password": "Owner-Unique-Password-123"})
    code = owner.post("/api/devices/pair-code", json={}).json()["code"]
    device = owner.post("/api/agent/pair", json={"code": code, "device_name": "Owner PC"}).json()
    owner.get("/api/agent/poll?wait_seconds=0", headers={"Authorization": f"Bearer {device['device_token']}"})
    command = owner.post("/api/commands", json={"command": "open Notepad"}).json()["command_id"]

    other = TestClient(cloud_server.app)
    other.post("/api/auth/register", json={"email": "other@example.com", "password": "Other-Unique-Password-123"})
    assert other.get(f"/api/commands/{command}").status_code == 404


def test_cookie_mutations_reject_cross_site_origin(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    response = client.post("/api/auth/register", headers={"Origin": "https://attacker.example"},
                           json={"email": "csrf@example.com", "password": "CSRF-Unique-Password-123"})
    assert response.status_code == 403


def test_agent_task_lease_prevents_duplicates_and_recovers_stale_work(tmp_path, monkeypatch):
    import time

    client = make_client(tmp_path, monkeypatch)
    client.post("/api/auth/register", json={"email": "lease@example.com", "password": "Lease-Unique-Password-123"})
    code = client.post("/api/devices/pair-code", json={}).json()["code"]
    device = client.post("/api/agent/pair", json={"code": code, "device_name": "Lease PC"}).json()
    headers = {"Authorization": f"Bearer {device['device_token']}"}
    command_id = client.post("/api/commands", json={"command": "open Chrome"}).json()["command_id"]

    first = client.get("/api/agent/poll?wait_seconds=0", headers=headers).json()["task"]
    assert first["id"] == command_id
    # The same active task is heartbeated and cannot be claimed a second time.
    poll_url = f"/api/agent/poll?wait_seconds=0&active_ids={command_id}"
    assert client.get(poll_url, headers=headers).json()["task"] is None

    with cloud_server.DB_LOCK, cloud_server._connect() as db:
        db.execute("UPDATE commands SET updated_at=? WHERE id=?", (time.time() - 200, command_id))
    recovered = client.get("/api/agent/poll?wait_seconds=0", headers=headers).json()["task"]
    assert recovered["id"] == command_id
