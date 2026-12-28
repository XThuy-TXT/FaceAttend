"""Kiểm thử phần server dành cho App điện thoại: ai đăng nhập được và xem được gì."""

def _emp(client, code="NV901", **extra):
    r = client.post("/api/employees", json={"code": code, "name": "Lê Thị Mai", "department": "Kỹ thuật", **extra})
    assert r.status_code == 201
    return r.json()


def _login(client, username, password, app=True):
    body = {"username": username, "password": password}
    if app:
        body["client"] = "app"
    return client.post("/api/auth/login", json=body)


def _headers(client, username="NV901", password="123456"):
    return {"Authorization": "Bearer " + _login(client, username, password).json()["token"]}


def test_employee_logs_in_from_app_only(client):
    _emp(client)
    r = _login(client, "NV901", "123456")
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "EMPLOYEE" and r.json()["user"]["must_change"] == 1
    assert _login(client, "nv901", "123456").status_code == 200  # gõ chữ thường vẫn được
    assert _login(client, "NV901", "sai-mk").status_code == 401
    assert _login(client, "NV901", "123456", app=False).status_code == 403  # Website / Desktop vẫn chỉ ADMIN


def test_employee_sees_only_own_attendance(client):
    a, b = _emp(client), _emp(client, "NV902")
    for e in (a, b):
        client.app_ref.state.db.add_attendance({"employee_id": e["id"], "ts": "2026-12-28T08:00:00",
                                                "day": "2026-12-28", "kind": "IN", "status": "ON_TIME"})
    rows = client.get("/api/me/attendance", headers=_headers(client)).json()
    assert [r["employee_id"] for r in rows] == [a["id"]]


def test_employee_token_is_limited_to_own_data(client):
    _emp(client)
    h = _headers(client)
    assert client.get("/api/me", headers=h).status_code == 200
    assert client.get("/api/me/monthly", headers=h).status_code == 200
    for path in ("/api/devices", "/api/zones", "/api/access/logs", "/api/attendance", "/api/employees", "/api/payroll"):
        assert client.get(path, headers=h).status_code == 403, path
    # Không gửi ảnh từ xa để giả làm camera ở cửa
    assert client.post("/api/recognize?device_id=esp32cam-01", headers=h,
                       files={"image": ("a.jpg", b"x", "image/jpeg")}).status_code == 403


def test_resigned_employee_is_locked_out(client):
    e = _emp(client)
    h = _headers(client)
    client.put(f"/api/employees/{e['id']}", json={"contract_type": "RESIGNED"})
    assert client.get("/api/me", headers=h).status_code == 401
    assert _login(client, "NV901", "123456").status_code == 403


def test_app_pages_are_served(client):
    r = client.get("/m/")
    assert r.status_code == 200 and "FaceAttend" in r.text
    assert client.get("/m/js/app.js").status_code == 200


def test_database_reads_are_safe_across_threads(tmp_path):
    """App gọi nhiều API cùng lúc: mọi luồng phải đọc được bản ghi (từng gây lỗi 401 ngẫu nhiên)."""
    from concurrent.futures import ThreadPoolExecutor

    from app.db import Database
    db = Database(str(tmp_path / "t.db"))
    e = db.create_employee({"code": "NV1", "name": "An"})
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(lambda _: db.row("SELECT * FROM employees WHERE id=?", (e["id"],)), range(4000)))
    assert sum(r is None for r in got) == 0
