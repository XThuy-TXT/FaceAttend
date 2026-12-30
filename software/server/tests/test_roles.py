"""Quyền theo vai trò: trưởng phòng chỉ làm việc với phòng mình, nhân viên chỉ với dữ liệu của mình."""
from datetime import date, timedelta

import pytest

TODAY = date.today()
MONDAY = TODAY + timedelta(days=7 - TODAY.weekday())
MONTH = TODAY.strftime("%Y-%m")


def _headers(client, code):
    r = client.post("/api/auth/login", json={"username": code, "password": "123456", "client": "app"})
    return {"Authorization": "Bearer " + r.json()["token"]}


@pytest.fixture
def org(client):
    """Kỹ thuật: KT1 (trưởng phòng), KT2 · Kế toán: TC1."""
    ids = {}
    for code, dept in (("KT1", "Kỹ thuật"), ("KT2", "Kỹ thuật"), ("TC1", "Kế toán")):
        r = client.post("/api/employees", json={"code": code, "name": "Tên " + code, "department": dept,
                                                "base_salary": 10_000_000, "rfid_uid": f"0{len(ids) + 1}:02:03:04"})
        ids[code] = r.json()["id"]
        client.app_ref.state.db.add_attendance({"employee_id": ids[code], "ts": f"{TODAY}T08:00:00", "day": str(TODAY),
                                                "kind": "IN", "status": "ON_TIME"})
    assert client.put(f"/api/employees/{ids['KT1']}/role", json={"role": "MANAGER"}).status_code == 200
    return {"ids": ids, "h": {c: _headers(client, c) for c in ids}}


def _ask_leave(client, h, days=1, **extra):
    r = client.post("/api/me/leaves", headers=h, json={"type": "ANNUAL", "day_from": str(MONDAY),
                                                       "day_to": str(MONDAY + timedelta(days=days - 1)), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def test_manager_sees_only_own_department(client, org):
    h = org["h"]["KT1"]
    for path in ("/api/employees", f"/api/attendance/overview?day_from={TODAY}&day_to={TODAY}", f"/api/payroll?month={MONTH}"):
        rows = client.get(path, headers=h).json()
        assert {r["code"] for r in rows} == {"KT1", "KT2"}, path
    # Tự gửi tên phòng khác cũng không xem được phòng đó
    rows = client.get(f"/api/attendance/overview?day_from={TODAY}&day_to={TODAY}&department=Kế toán", headers=h).json()
    assert {r["code"] for r in rows} == {"KT1", "KT2"}
    s = client.get(f"/api/reports/daily?day={TODAY}", headers=h).json()
    assert (s["total_employees"], s["present"]) == (2, 2)
    assert client.get(f"/api/reports/daily?day={TODAY}").json()["total_employees"] == 3
    assert all("rfid_uid" not in e for e in client.get("/api/employees", headers=h).json())


def test_manager_decides_leaves_of_own_department_only(client, org):
    h = org["h"]
    mine, team, other = (_ask_leave(client, h[c]) for c in ("KT1", "KT2", "TC1"))
    assert {x["code"] for x in client.get("/api/leaves?status=PENDING", headers=h["KT1"]).json()} == {"KT1", "KT2"}

    def decide(leave, who):
        return client.post(f"/api/leaves/{leave['id']}/decide", json={"approve": True, "note": "ok"}, headers=h[who]).status_code
    assert decide(team, "KT2") == 403      # nhân viên không tự duyệt
    assert decide(mine, "KT1") == 403      # trưởng phòng không tự duyệt đơn của mình
    assert decide(other, "KT1") == 404     # không duyệt phòng khác
    assert decide(team, "KT1") == 200
    got = client.get("/api/me/leaves", headers=h["KT2"]).json()
    assert got["items"][0]["status"] == "APPROVED"
    assert client.app_ref.state.hr.balance(org["ids"]["KT2"], MONDAY.year)["used"] == 1
    assert client.get(f"/api/me/schedule?day_from={MONDAY}&days=1", headers=h["KT2"]).json()[0]["leave"] == "ANNUAL"
    assert client.post(f"/api/leaves/{mine['id']}/decide", json={"approve": True}).status_code == 200  # quản trị viên duyệt


def test_employee_can_cancel_only_own_pending_leave(client, org):
    h, lv = org["h"], _ask_leave(client, org["h"]["KT2"])
    assert client.post(f"/api/me/leaves/{lv['id']}/cancel", headers=h["TC1"]).status_code == 404
    assert client.post(f"/api/me/leaves/{lv['id']}/cancel", headers=h["KT2"]).json()["status"] == "CANCELLED"
    assert client.get(f"/api/me/payslip?month={MONTH}", headers=h["KT2"]).json()["code"] == "KT2"


def test_manager_cannot_use_admin_functions(client, org):
    h, e = org["h"]["KT1"], org["ids"]["KT2"]
    calls = [("GET", "/api/devices"), ("GET", "/api/zones"), ("GET", "/api/access/logs"), ("GET", "/api/users"),
             ("GET", "/api/attendance"), ("GET", "/api/payroll/export.csv"), ("GET", f"/api/employees/{e}/faces"),
             ("POST", "/api/employees"), ("PUT", f"/api/employees/{e}"), ("DELETE", f"/api/employees/{e}"),
             ("PUT", f"/api/employees/{e}/role"), ("PUT", f"/api/employees/{e}/pin"), ("DELETE", f"/api/employees/{e}/faces"),
             ("PUT", "/api/attendance/adjust"), ("POST", "/api/leaves/manual"), ("DELETE", "/api/leaves/1"),
             ("POST", "/api/shifts"), ("PUT", "/api/schedule/override"), ("POST", "/api/access/open"),
             ("GET", "/api/overtime"), ("POST", "/api/overtime"), ("DELETE", "/api/overtime/1/2026-12-01"),
             ("GET", "/api/late-penalty"), ("PUT", "/api/late-penalty")]
    for method, path in calls:
        assert client.request(method, path, headers=h, json={}).status_code == 403, (method, path)
    r = client.post("/api/recognize?device_id=esp32cam-01", headers=h, files={"image": ("a.jpg", b"x", "image/jpeg")})
    assert r.status_code == 403


def test_role_rules(client, org):
    no_dept = client.post("/api/employees", json={"code": "X1", "name": "Chưa Có Phòng"}).json()
    url = f"/api/employees/{no_dept['id']}/role"
    assert client.put(url, json={"role": "MANAGER"}).status_code == 422
    assert client.put(url, json={"role": "ADMIN"}).status_code == 422
    assert client.put("/api/employees/9999/role", json={"role": "EMPLOYEE"}).status_code == 404
    roles = {e["code"]: e["role"] for e in client.get("/api/employees").json()}
    assert roles == {"KT1": "MANAGER", "KT2": "EMPLOYEE", "TC1": "EMPLOYEE", "X1": "EMPLOYEE"}

    # Trưởng phòng bị bỏ khỏi phòng ban thì không xem được ai, không phải xem được tất cả
    client.put(f"/api/employees/{org['ids']['KT1']}", json={"department": ""})
    for path in ("/api/employees", "/api/payroll", "/api/leaves", "/api/reports/daily", "/api/attendance/overview"):
        assert client.get(path, headers=org["h"]["KT1"]).status_code == 403, path

    # Hạ quyền có hiệu lực ngay với phiên đang mở
    client.put(f"/api/employees/{org['ids']['KT1']}", json={"department": "Kỹ thuật"})
    assert client.get("/api/employees", headers=org["h"]["KT1"]).status_code == 200
    client.put(f"/api/employees/{org['ids']['KT1']}/role", json={"role": "EMPLOYEE"})
    assert client.get("/api/employees", headers=org["h"]["KT1"]).status_code == 403


def test_seed_does_not_override_role_changed_by_admin(cfg, monkeypatch):
    import seed_demo
    from app.db import Database
    monkeypatch.setattr(seed_demo.settings, "db_path", cfg.db_path)
    seed_demo.main(1)
    db = Database(cfg.db_path)
    assert db.row("SELECT role FROM users WHERE username='NV001'")["role"] == "MANAGER"
    db.q("UPDATE users SET role='EMPLOYEE' WHERE username='NV001'")
    seed_demo.main(1)
    assert db.row("SELECT role FROM users WHERE username='NV001'")["role"] == "EMPLOYEE"
