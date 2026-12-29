"""Kiểm thử API v2: xác thực ADMIN duy nhất, ca làm việc, RFID, trạm ra vào."""
from datetime import datetime, timedelta

KEY = {"X-Api-Key": "esp32-demo-key"}


def _assign_active_shift_now(client, emp_id: int, name: str = "CaNow"):
    now = datetime.now()
    st = (now - timedelta(minutes=10)).strftime("%H:%M")
    en = (now + timedelta(minutes=180)).strftime("%H:%M")
    sh = client.post("/api/shifts", json={"name": name, "start": st, "end": en, "grace": 15}).json()
    client.put(f"/api/employees/{emp_id}", json={"shift_ids": [sh["id"]]})


def login(client, username, password="admin123"):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def mk(client, code, name, dept="IT", **kw):
    r = client.post("/api/employees", json={"code": code, "name": name, "department": dept, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_requires_login_and_no_employee_accounts(client):
    no_auth = {"Authorization": ""}
    assert client.get("/api/employees", headers=no_auth).status_code == 401
    assert client.get("/api/employees", headers={"Authorization": "Bearer rac"}).status_code == 401
    assert client.get("/api/health", headers=no_auth).status_code == 200

    mk(client, "NV1", "An")
    # Nhân viên có tài khoản cho App điện thoại, nhưng không đăng nhập được Website / Desktop
    assert client.post("/api/auth/login", json={"username": "NV1", "password": "123456"}).status_code == 403


def test_shifts_and_schedule(client):
    mk(client, "NV1", "An")
    shifts = client.get("/api/shifts").json()
    assert {s["name"] for s in shifts} >= {"Hành chính", "Ca sáng", "Ca chiều", "Ca đêm"}
    r = client.post("/api/shifts", json={"name": "Ca gãy", "start": "07:00", "end": "11:00", "grace": 0})
    assert r.status_code == 201
    assert client.post("/api/shifts", json={"name": "Ca đêm phụ", "start": "23:00", "end": "05:00"}).status_code == 201
    assert client.post("/api/shifts", json={"name": "Lỗi", "start": "08:00", "end": "08:00"}).status_code == 422
    sid = r.json()["id"]
    assert client.put("/api/schedule/override", json={"employee_id": 1, "day": "2026-12-14",
                                                      "shift_id": sid}).json()["shift"].startswith("Ca gãy")
    sch = client.get("/api/schedule?day_from=2026-12-14&days=2").json()
    assert sch[0]["days"][0]["shift"].startswith("Ca gãy")


def test_rfid_unique_and_pin(client):
    mk(client, "NV1", "An", rfid_uid="01020304")
    r = client.post("/api/employees", json={"code": "NV2", "name": "B", "rfid_uid": "01:02:03:04"})
    assert r.status_code == 409
    assert client.get("/api/employees/1").json()["rfid_uid"] == "01:02:03:04"
    assert client.put("/api/employees/1/pin", json={"pin": "12"}).status_code == 422
    assert client.put("/api/employees/1/pin", json={"pin": "2468"}).status_code == 200
    assert client.get("/api/employees/1").json()["has_pin"] is True


def test_station_scan_door_and_logs(client):
    emp = mk(client, "NV1", "An", rfid_uid="01:02:03:04")
    _assign_active_shift_now(client, emp["id"], "CaStationNow")
    assert client.post("/api/access/scan", json={"device_id": "station-01", "uid": "01:02:03:04"}).status_code == 401
    r = client.post("/api/access/scan", json={"device_id": "station-01", "uid": "01:02:03:04"}, headers=KEY).json()
    assert r["decision"] == "GRANTED" and r["attendance"]["kind"] == "IN"
    r = client.post("/api/access/door", json={"device_id": "station-02", "open": True}, headers=KEY).json()
    assert r["alert"] is True
    logs = client.get("/api/access/logs").json()
    assert [x["result"] for x in logs][:2] == ["FORCED", "GRANTED"]
    zones = client.get("/api/zones").json()
    assert [z["name"] for z in zones] == ["Cửa chính"]


def test_face_check_feeds_access(client, jpeg_factory):
    mk(client, "NV1", "An", rfid_uid="01:02:03:04")
    client.post("/api/employees/1/faces", files={"image": ("f.jpg", jpeg_factory((0, 0, 255)), "image/jpeg")})
    client.put("/api/employees/1/pin", json={"pin": "1234"})
    client.post("/api/zones", json={"name": "Kho", "device_id": "station-02", "camera_id": "esp32cam-01",
                                    "require_face": 1, "require_pin": 1, "employee_ids": [1]})
    scan = {"device_id": "station-02", "uid": "01:02:03:04", "pin": "1234"}
    assert client.post("/api/access/scan", json=scan, headers=KEY).json()["decision"] == "NEED_FACE"
    r = client.post("/api/devices/esp32cam-01/face-check", content=jpeg_factory((0, 0, 255)), headers=KEY).json()
    assert r == {"recognized": True, "code": "NV1", "reason": ""}
    assert client.post("/api/access/scan", json=scan, headers=KEY).json()["decision"] == "GRANTED"
    assert client.get("/api/attendance").json() == []  # face-check không ghi chấm công


def test_change_password(client):
    h = login(client, "admin", "admin123")
    assert client.post("/api/auth/change-password", json={"old_password": "admin123", "new_password": "moi123456"},
                       headers=h).json()["ok"]
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 401


def test_face_checkin_unlock_is_not_reported_as_forced(client, jpeg_factory):
    """Chấm công bằng khuôn mặt mở cửa chính: mở cửa ngay sau đó không phải là cạy cửa."""
    access = client.app_ref.state.access
    t = {"now": datetime.now().timestamp()}
    access.clock = lambda: t["now"]
    emp = mk(client, "NV1", "An")
    _assign_active_shift_now(client, emp["id"], "CaFaceNow")
    client.post(f"/api/employees/{emp['id']}/faces", files={"image": ("f.jpg", jpeg_factory((0, 0, 255)), "image/jpeg")})

    def open_door(station="station-01"):
        client.post("/api/access/door", json={"device_id": station, "open": False}, headers=KEY)  # cửa đóng rồi mới mở lại
        return client.post("/api/access/door", json={"device_id": station, "open": True}, headers=KEY).json()["alert"]

    def face_frame(color=(0, 0, 255)):
        return client.post("/api/devices/esp32cam-01/frame", content=jpeg_factory(color), headers=KEY).json()

    assert open_door() is True  # chưa ai xác thực
    assert face_frame((0, 255, 0))["ok"] is False  # người lạ: không mở cửa
    assert open_door() is True
    client.post("/api/devices/esp32cam-01/face-check", content=jpeg_factory((0, 0, 255)), headers=KEY)
    assert open_door() is True  # face-check chỉ xác thực, không mở cửa

    assert face_frame()["status"] == "ON_TIME"
    evt = client.get("/api/iot/display-events", headers=KEY).json()[-1]
    assert evt["decision"] == "GRANTED" and evt["unlock_ms"] == 5000  # server có ra lệnh mở cửa
    t["now"] += 3
    assert open_door() is False
    assert open_door("station-02") is True  # chấm công chỉ mở cửa chính
    granted = [x for x in client.get("/api/access/logs").json() if x["result"] == "GRANTED"]
    assert [(x["zone"], x["code"], x["method"]) for x in granted] == [("Cửa chính", "NV1", "FACE")]

    t["now"] += 30  # hết thời gian cho phép
    assert open_door() is True
    face_frame()  # chấm trùng: server không ra lệnh mở cửa
    evt = client.get("/api/iot/display-events", headers=KEY).json()[-1]
    assert evt["status"] == "in_cooldown_20m" and evt["unlock_ms"] == 0
    assert open_door() is True


def test_device_frame_only_unlocks_when_checkin_is_recorded(client, jpeg_factory):
    """Nhận ra khuôn mặt chưa đủ để mở cửa: chấm trùng hoặc ngoài giờ ca thì unlock_ms phải bằng 0."""
    def enroll(code, color):
        emp = mk(client, code, code)
        client.post(f"/api/employees/{emp['id']}/faces", files={"image": ("f.jpg", jpeg_factory(color), "image/jpeg")})
        return emp

    def frame(color):
        return client.post("/api/devices/esp32cam-01/frame", content=jpeg_factory(color), headers=KEY).json()

    on_shift, off_shift = enroll("NV1", (0, 0, 255)), enroll("NV2", (0, 255, 0))
    _assign_active_shift_now(client, on_shift["id"], "CaDangLam")
    now = datetime.now()
    far = {"start": (now + timedelta(hours=5)).strftime("%H:%M"), "end": (now + timedelta(hours=7)).strftime("%H:%M")}
    sh = client.post("/api/shifts", json={"name": "CaChuaToi", "grace": 0, **far}).json()
    client.put(f"/api/employees/{off_shift['id']}", json={"shift_ids": [sh["id"]]})

    first, repeat, outside = frame((0, 0, 255)), frame((0, 0, 255)), frame((0, 255, 0))
    assert first["led"] == repeat["led"] == outside["led"] == "green"  # cả ba đều nhận ra khuôn mặt
    assert [first["unlock_ms"], repeat["unlock_ms"], outside["unlock_ms"]] == [5000, 0, 0]
    assert frame((255, 0, 0))["unlock_ms"] == 0  # người lạ
