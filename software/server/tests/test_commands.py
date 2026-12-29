"""Kiểm thử mở cửa từ xa và trạng thái thiết bị (app/commands.py và các đường dẫn API liên quan)."""
import pytest

KEY = {"X-Api-Key": "esp32-demo-key"}


@pytest.fixture
def clock(client):
    class C:
        t = 1_800_000_000.0

        def __call__(self):
            return self.t
    c = C()
    client.app_ref.state.commands.clock = c
    client.app_ref.state.access.clock = c
    return c


def claim(client):
    return client.post("/api/commands/claim", headers=KEY).json()


def ack(client, cmd_id, ok=True, device="station-01"):
    return client.post(f"/api/commands/{cmd_id}/ack", headers=KEY, json={"device_id": device, "ok": ok})


def last_log(client):
    return client.get("/api/access/logs?limit=1").json()[0]


def device(client, dev_id="station-01"):
    return next(d for d in client.get("/api/devices").json() if d["id"] == dev_id)


def test_open_full_cycle_logged_and_not_forced(client, clock):
    r = client.post("/api/access/open", json={"zone_id": 1, "reason": "Khách tới"})
    assert r.status_code == 202 and r.json()["status"] == "PENDING"
    cid = r.json()["id"]
    log = last_log(client)
    assert (log["method"], log["result"], log["zone"]) == ("REMOTE", "PENDING", "Cửa chính")
    cmds = claim(client)
    assert cmds == [{"id": cid, "device_id": "station-01", "cmd": "unlock", "unlock_ms": 5000,
                     "lines": ["MO CUA TU XA", "Cua chinh", "Moi vao"]}]
    assert claim(client) == []  # mỗi lệnh chỉ giao một lần
    assert client.get(f"/api/access/open/{cid}").json()["status"] == "SENT"
    assert ack(client, cid).json()["status"] == "DONE"
    log = last_log(client)
    assert log["result"] == "GRANTED" and "admin" in log["reason"] and "Khách tới" in log["reason"]
    clock.t += 3
    r = client.post("/api/access/door", headers=KEY, json={"device_id": "station-01", "open": True})
    assert r.json()["alert"] is False


def test_command_sent_to_broker_has_no_personal_info(client, clock):
    client.post("/api/access/open", json={"zone_id": 1, "reason": "bí mật"})
    text = str(claim(client))
    assert "admin" not in text and "bí mật" not in text


def test_unclaimed_command_expires_and_is_never_sent(client, clock):
    cid = client.post("/api/access/open", json={"zone_id": 1}).json()["id"]
    clock.t += 11
    assert claim(client) == []  # bridge kết nối lại muộn: cửa không được tự mở
    r = client.get(f"/api/access/open/{cid}").json()
    assert r["status"] == "FAILED" and "Cầu nối" in r["message"]
    assert last_log(client)["result"] == "FAILED"


def test_no_ack_fails_but_late_ack_corrects_log(client, clock):
    cid = client.post("/api/access/open", json={"zone_id": 1}).json()["id"]
    claim(client)
    clock.t += 9
    assert last_log(client)["result"] == "FAILED"
    assert ack(client, cid).json()["status"] == "DONE"
    assert last_log(client)["result"] == "GRANTED"


def test_station_refuses(client, clock):
    cid = client.post("/api/access/open", json={"zone_id": 1}).json()["id"]
    claim(client)
    assert ack(client, cid, ok=False).json()["status"] == "FAILED"


def test_ack_must_match_station_and_follow_claim(client, clock):
    cid = client.post("/api/access/open", json={"zone_id": 1}).json()["id"]
    assert ack(client, cid).json()["status"] == "PENDING"  # chưa gửi đi thì không thể đã mở
    assert ack(client, cid, device="station-02").status_code == 404
    assert ack(client, "khong-co").status_code == 404


def test_one_command_per_station_at_a_time(client, clock):
    assert client.post("/api/access/open", json={"zone_id": 1}).status_code == 202
    assert client.post("/api/access/open", json={"zone_id": 1}).status_code == 409
    other = client.post("/api/zones", json={"name": "Kho", "device_id": "station-02"}).json()["id"]
    assert client.post("/api/access/open", json={"zone_id": other}).status_code == 202


def test_bad_zone(client):
    assert client.post("/api/access/open", json={"zone_id": 99}).status_code == 404
    z = client.post("/api/zones", json={"name": "Kho"}).json()
    assert client.post("/api/access/open", json={"zone_id": z["id"]}).status_code == 409


def test_permissions(client):
    app = client.app_ref
    auth = app.state.auth
    assert client.post("/api/access/open", json={"zone_id": 1}, headers={"Authorization": ""}).status_code == 401
    for i, role in enumerate(("MANAGER", "EMPLOYEE")):
        u = auth.create_user(f"user{i}", "matkhau1", role)
        h = {"Authorization": "Bearer " + auth.issue_token(u["id"])}
        assert client.post("/api/access/open", json={"zone_id": 1}, headers=h).status_code == 403
        assert client.get("/api/access/open/x", headers=h).status_code == 403
    assert client.get("/api/access/logs").json() == []
    for path in ("/api/commands/claim", "/api/commands/x/ack", "/api/devices/station-01/status"):
        assert client.post(path, json={"device_id": "station-01", "ok": True}).status_code == 401


def test_restart_marks_pending_as_failed(client):
    from app.commands import DeviceCommandService
    client.post("/api/access/open", json={"zone_id": 1})
    st = client.app_ref.state
    DeviceCommandService(st.db, st.access, st.iot)
    assert last_log(client)["result"] == "FAILED"


def test_device_status(client, clock):
    d = device(client)
    assert d["online"] is False and d["door"] is None and d["last_seen"] is None and d["zone"] == "Cửa chính"
    r = client.post("/api/devices/station-01/status", headers=KEY, json={"door": False, "relay": True})
    assert r.status_code == 200
    d = device(client)
    assert (d["online"], d["door"], d["relay"], d["kind"], d["frames"]) == (True, "CLOSED", "OPEN", "station", 0)
    client.post("/api/access/door", headers=KEY, json={"device_id": "station-01", "open": True})
    assert device(client)["door"] == "OPEN"
    clock.t += 46  # mất nhịp: không được giữ trạng thái cửa cũ như thể còn đúng
    d = device(client)
    assert d["online"] is False and d["door"] is None and d["last_seen"]
    assert client.post("/api/devices/la-hoac/status", headers=KEY, json={}).status_code == 404


def test_unregistered_station_is_denied_and_not_listed(client):
    key = {"X-Api-Key": "esp32-demo-key"}
    scan = lambda st: client.post("/api/access/scan", json={"device_id": st, "uid": "01:02:03:04"}, headers=key).json()  # noqa: E731
    assert scan("tram-la")["decision"] == "DENIED"
    assert scan("station-01")["decision"] == "DENIED"  # trạm đúng, thẻ lạ: vẫn là thiết bị của hệ thống
    ids = {d["id"]: d for d in client.get("/api/devices").json()}
    assert "tram-la" not in ids and ids["station-01"]["online"]
