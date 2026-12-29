"""Mở cửa từ xa: cầu nối, topic của firmware và cả đường đi Desktop -> server -> cầu nối -> trạm.

Trạm ở đây là trạm giả lập bằng Python theo đúng topic và dữ liệu của sketch.ino; phần cứng thật cần thử riêng.
"""
import json
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import wokwi_bridge as wb  # noqa: E402

QUIET = {"log": lambda *_: None}


class Calls:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, path, body, jpeg):
        self.calls.append((path, body))
        return self.replies.pop(0)


def test_forward_commands():
    cmd = {"id": "a1", "device_id": "station-01", "cmd": "unlock", "unlock_ms": 5000, "lines": ["MO CUA TU XA"]}
    sent = []
    srv = Calls((200, [cmd]), (404, {}), (0, {"detail": "mất mạng"}))
    br = wb.StationBridge(srv, **QUIET)
    pub = lambda st, msg: sent.append((st, msg))  # noqa: E731
    assert br.forward_commands(pub) == 1
    assert sent == [("station-01", {k: v for k, v in cmd.items() if k != "device_id"})]
    assert br.forward_commands(pub) == 0 and br.forward_commands(pub) == 0 and len(sent) == 1


def test_ack_and_status_reject_bad_input():
    srv = Calls((200, {"status": "DONE"}), (200, {"ok": True}))
    br = wb.StationBridge(srv, **QUIET)
    assert br.handle_ack("station-01", b'{"id":"a1","ok":true}')
    assert srv.calls[-1] == ("/api/commands/a1/ack", {"device_id": "station-01", "ok": True})
    assert br.handle_status(b'{"online":true,"station":"station-01","door":1,"relay":0}')
    assert srv.calls[-1] == ("/api/devices/station-01/status", {"door": True, "relay": False})
    n = len(srv.calls)
    for bad in (b"rac", b"[]", b'{"id":"../../x","ok":true}'):
        assert not br.handle_ack("station-01", bad)
    for bad in (b"rac", b'{"online":true}', b'{"station":"a/../b"}'):
        assert not br.handle_status(bad)
    assert len(srv.calls) == n  # id lạ từ broker công cộng không được ghép vào URL


def test_firmware_handles_command_topics():
    a = (ROOT / "firmware/station/sketch.ino").read_text(encoding="utf-8")
    assert a == (ROOT / "hardware/wokwi/sketch.ino").read_text(encoding="utf-8")
    assert a.count('"/cmd"') >= 3 and '"/ack"' in a and "lastCmdId" in a


class AdminApi:
    """Gọi API như trang quản trị (Web và Desktop dùng chung mã openDoor trong web/js/app.js)."""

    def __init__(self, url):
        self.http = httpx.Client(base_url=url + "/api", timeout=10)
        r = self.http.post("/auth/login", json={"username": "admin", "password": "admin123"})
        self.http.headers["Authorization"] = "Bearer " + r.raise_for_status().json()["token"]

    def get(self, path):
        return self.http.get(path).raise_for_status().json()

    def open_door_wait(self, zone_id, reason="", interval=0.05, timeout=25):
        cmd = self.http.post("/access/open", json={"zone_id": zone_id, "reason": reason}).raise_for_status().json()
        end = time.monotonic() + timeout
        while cmd["status"] in ("PENDING", "SENT") and time.monotonic() < end:
            time.sleep(interval)
            cmd = self.get("/access/open/" + cmd["id"])
        return cmd


@pytest.fixture
def system(tmp_path):
    """Server HTTP thật + cầu nối thật; chỉ MQTT được thay bằng lời gọi hàm."""
    import uvicorn
    from app.config import Settings
    from app.iot import IoTPublisher
    from app.main import create_app

    cfg = Settings()
    cfg.db_path = str(tmp_path / "e2e.db")
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(create_app(cfg, engine=object(), iot=IoTPublisher()), log_level="error"))
    threading.Thread(target=server.run, kwargs={"sockets": [s]}, daemon=True).start()
    url = f"http://127.0.0.1:{s.getsockname()[1]}"
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    api = AdminApi(url)
    bridge = wb.StationBridge(lambda p, b, j: wb.http_json(url, p, cfg.device_api_key, body=b), **QUIET)
    yield api, bridge
    server.should_exit = True


def run_bridge(bridge, on_cmd):
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            bridge.forward_commands(on_cmd)
            time.sleep(0.05)
    threading.Thread(target=loop, daemon=True).start()
    return stop


def test_desktop_opens_door_end_to_end(system):
    api, bridge = system
    relay = []

    def station(st, msg):  # làm như sketch.ino: bật relay, xác nhận, báo trạng thái
        relay.append((st, msg["unlock_ms"]))
        bridge.handle_ack(st, json.dumps({"id": msg["id"], "ok": True}).encode())
        bridge.handle_status(json.dumps({"online": True, "station": st, "door": 0, "relay": 1}).encode())
    stop = run_bridge(bridge, station)
    try:
        res = api.open_door_wait(1, "Khách tới", interval=0.05)
    finally:
        stop.set()
    assert res["status"] == "DONE" and relay == [("station-01", 5000)]
    log = api.get("/access/logs?limit=1")[0]
    assert log["method"] == "REMOTE" and log["result"] == "GRANTED" and "admin" in log["reason"]
    time.sleep(0.2)
    d = next(x for x in api.get("/devices") if x["id"] == "station-01")
    assert d["online"] and d["relay"] == "OPEN"
    assert bridge.handle_door("station-01", b'{"open":1}') is None  # không báo cạy cửa


def test_desktop_does_not_claim_success_when_station_silent(system, monkeypatch):
    import app.commands as cm
    monkeypatch.setattr(cm, "ACK_TTL_S", 0.3)
    api, bridge = system
    stop = run_bridge(bridge, lambda st, msg: None)
    try:
        res = api.open_door_wait(1, interval=0.05)
    finally:
        stop.set()
    assert res["status"] == "FAILED" and "không xác nhận" in res["message"]
