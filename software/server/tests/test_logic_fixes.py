"""Các chỗ lệch logic tìm thấy khi kiểm thử 29/12/2026: mỗi test giữ một lỗi không quay lại."""
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from app.access import AccessService
from app.attendance import AttendanceService
from app.auth import AuthService
from app.db import Database
from app.hr import HRError, HRService
from app.iot import IoTPublisher

KEY = {"X-Api-Key": "esp32-demo-key"}


def D(day, h=0, m=0, month=12):
    return datetime(2026, month, day, h, m)


@pytest.fixture
def freeze(monkeypatch):
    """freeze(t): datetime.now() của các module nghiệp vụ trả về t."""
    def go(t):
        class Fake(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(*t.timetuple()[:6])
        for mod in ("app.hr", "app.attendance", "app.db", "app.main"):
            monkeypatch.setattr(f"{mod}.datetime", Fake)
    return go


@pytest.fixture
def env(freeze):
    freeze(D(1, 7, month=12))
    db = Database(":memory:")
    hr = HRService(db, (480, 1020, 10))
    hr.ensure_default_shifts()
    att = AttendanceService(db, 480, 1020, 10, 60, shift_resolver=hr.shift_for, leave_resolver=hr.leave_on,
                            shifts_resolver=hr.shifts_for, expected_resolver=hr.expected_shifts)
    return db, hr, att, {s["name"]: s["id"] for s in hr.list_shifts()}


def mk(db, code="NV1", **kw):
    return db.create_employee({"code": code, "name": "An", "base_salary": 22_000_000, "hire_date": "2026-12-01", **kw})


def states(hr, emp, month, now):
    return {d["day"][8:]: [(s["name"], s["state"]) for s in d["shifts"]] for d in hr.calendar(emp, month, now)}


# ---------- nghỉ việc ----------
def test_resigned_face_and_attendance_are_rejected(env):
    db, _, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]])
    db.add_embedding(e["id"], np.ones(128, dtype=np.float32))
    assert len(db.all_embeddings()) == 1
    e = db.update_employee(e["id"], {"contract_type": "RESIGNED"})
    assert e["left_on"] == "2026-12-01" and db.all_embeddings() == []
    assert att.record(e["id"], D(14, 8))["reason"] == "not_working"
    assert att.daily_summary("2026-12-14")["total_employees"] == 0
    assert db.update_employee(e["id"], {"contract_type": "OFFICIAL"})["left_on"] == ""


def test_leaver_keeps_pay_for_worked_month_only(env, freeze):
    db, hr, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]], allowance=500_000)["id"]
    for d in (1, 2, 3):
        att.record(e, D(d, 8), kind="IN")
        att.record(e, D(d, 17, 5), kind="OUT")
    freeze(D(4, 9))
    db.update_employee(e, {"active": 0})
    p = hr.payroll("2026-12", today=date(2026, 12, 31))
    assert len(p) == 1 and p[0]["days_present"] == 3 and p[0]["absent"] == 0  # sau ngày nghỉ việc không tính vắng
    assert hr.payroll("2027-01", today=date(2027, 1, 31)) == []


# ---------- đổi ca ----------
def test_new_shift_only_counts_from_the_day_it_is_assigned(env, freeze):
    db, hr, att, ids = env
    e = mk(db, shift_ids=[ids["Ca sáng"]])["id"]
    for d in (1, 2, 3):
        att.record(e, D(d, 5, 55), kind="IN")
        att.record(e, D(d, 14, 5), kind="OUT")
    freeze(D(3, 23))
    db.update_employee(e, {"shift_ids": [ids["Ca chiều"]]})
    assert [hr.shifts_for(e, f"2026-12-0{d}")[0]["name"] for d in (1, 2, 3, 4)] == ["Ca sáng"] * 2 + ["Ca chiều"] * 2
    st = states(hr, e, "2026-12", D(3, 23))
    assert st["01"] == st["02"] == st["03"] == [("Ca sáng", "ON_TIME")] and st["04"] == [("Ca chiều", "UPCOMING")]
    assert hr.payroll("2026-12", today=date(2026, 12, 3))[0]["absent"] == 0


def test_added_shift_after_it_started_is_not_missing(env, freeze):
    db, hr, _, ids = env
    e = mk(db, shift_ids=[ids["Ca sáng"]])
    toi = hr.create_shift("Tối", "18:00", "21:00")["id"]
    freeze(D(3, 23))
    e = db.update_employee(e["id"], {"shift_ids": [ids["Ca sáng"], toi]})
    assert [s["name"] for s in hr.expected_shifts(e, "2026-12-03")] == ["Ca sáng"]
    assert [s["name"] for s in hr.expected_shifts(e, "2026-12-04")] == ["Ca sáng", "Tối"]
    assert states(hr, e["id"], "2026-12", D(3, 23))["02"] == [("Ca sáng", "MISSING")]


def test_deleted_shift_keeps_old_days_and_frees_its_name(env, freeze):
    db, hr, att, ids = env
    e = mk(db, shift_ids=[ids["Ca sáng"]])["id"]
    att.record(e, D(2, 5, 55), kind="IN")
    freeze(D(3, 9))
    hr.delete_shift(ids["Ca sáng"])
    assert "Ca sáng" not in {s["name"] for s in hr.list_shifts()}
    assert states(hr, e, "2026-12", D(3, 9))["02"] == [("Ca sáng (đã xoá)", "ON_TIME")]
    assert db.get_employee(e)["shift_ids"] == [] and hr.shift_for(e, "2026-12-04")["name"] == "Mặc định"
    hr.create_shift("Ca sáng", "06:00", "14:00")
    with pytest.raises(HRError):
        hr.validate_employee_shifts([ids["Ca sáng"]])
    hr.delete_shift(ids["Ca đêm"])
    hr.ensure_default_shifts()  # bật lại server không tự tạo lại ca đã xoá
    assert "Ca đêm" not in {s["name"] for s in hr.list_shifts()}


def test_shift_changed_mid_shift_can_still_be_finished(env, freeze):
    db, _, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    att.record(e, D(3, 8), kind="IN")
    freeze(D(3, 10))
    db.update_employee(e, {"shift_ids": [ids["Ca chiều"]]})
    r = att.record(e, D(3, 17, 5), kind="OUT")
    assert r["recorded"] and r["shift_name"] == "Hành chính" and r["status"] == "NORMAL_OUT"


# ---------- vắng ----------
def test_absent_starts_from_hire_date_and_after_shift(env, freeze):
    db, hr, att, ids = env
    mk(db, shift_ids=[ids["Hành chính"]], hire_date="2026-12-14")
    freeze(D(16, 7))
    assert hr.payroll("2026-12")[0]["absent"] == 2      # 14, 15; hôm nay ca chưa hết
    assert att.daily_summary("2026-12-16")["absent"] == 0  # chưa tới giờ vào ca
    freeze(D(16, 18))
    assert hr.payroll("2026-12")[0]["absent"] == 3 and att.daily_summary("2026-12-16")["absent"] == 1
    assert att.daily_summary("2026-12-13")["absent"] == 0  # chủ nhật
    assert att.daily_summary("2026-12-11")["absent"] == 0  # chưa vào làm


# ---------- nghỉ phép ----------
def test_manual_leave_cannot_overlap_pending_request(env):
    db, hr, _, _ = env
    e = mk(db)["id"]
    lv = hr.create_leave(e, "ANNUAL", "2026-12-14", "2026-12-15")
    with pytest.raises(HRError) as err:
        hr.create_manual_leave(e, "ANNUAL", "2026-12-15", "2026-12-15")
    assert err.value.status == 409
    db.q("INSERT INTO leave_requests(employee_id,type,day_from,day_to,days,status,created_at) "
         "VALUES (?,'ANNUAL','2026-12-15','2026-12-15',1,'APPROVED','x')", (e,))  # dữ liệu trùng có từ trước
    with pytest.raises(HRError):
        hr.decide_leave(lv["id"], True, 1)
    assert hr.balance(e, 2026)["used"] == 1
    assert hr.decide_leave(lv["id"], False, 1)["status"] == "REJECTED"


def test_leave_is_counted_per_year_per_working_day(env):
    db, hr, att, _ = env
    e = mk(db)["id"]
    lv = hr.create_leave(e, "ANNUAL", "2026-12-30", "2027-01-05")
    hr.decide_leave(lv["id"], True, 1)
    assert hr.balance(e, 2026)["used"] == 2 and hr.balance(e, 2027)["used"] == 3
    att.record(e, D(30, 8), kind="IN")  # vẫn đi làm một ngày trong đợt nghỉ
    assert hr.balance(e, 2026)["used"] == 1
    with pytest.raises(HRError):
        hr.create_manual_leave(e, "ANNUAL", "2026-12-19", "2026-12-20")  # cuối tuần


# ---------- chấm công ----------
def test_auto_does_not_check_in_after_half_of_shift(env):
    db, _, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    r = att.record(e, D(14, 16, 58))
    assert not r["recorded"] and r["reason"] == "not_checked_in" and r["missed_in"]
    assert att.record(e, D(14, 12, 0))["status"] == "LATE"               # chưa quá nửa ca: vẫn tự ghi
    assert att.record(e, D(15, 16, 58), kind="IN")["status"] == "LATE"   # chọn rõ thì vẫn ghi


def test_manual_time_must_be_ordered_and_not_in_future(env, freeze):
    db, _, att, ids = env
    freeze(D(20, 12))
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    att.record(e, D(14, 9), manual=True, kind="IN")
    with pytest.raises(ValueError):
        att.record(e, D(14, 8, 30), manual=True, kind="OUT")
    with pytest.raises(ValueError):
        att.record(e, D(21, 8), manual=True, kind="IN")
    assert att.record(e, D(14, 17), manual=True, kind="OUT")["recorded"]


def test_missing_check_out_is_flagged_but_paid(env):
    db, hr, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    att.record(e, D(1, 8), kind="IN")
    att.record(e, D(2, 8), kind="IN")
    att.record(e, D(2, 17, 1), kind="OUT")
    p = hr.payroll("2026-12", today=date(2026, 12, 2))[0]
    assert p["days_present"] == 2 and p["missing_out"] == 1


# ---------- cửa ----------
def test_reconnect_is_not_forced_and_midnight_shift_can_enter_early(env):
    db, hr, att, _ = env
    now = {"t": D(14, 23, 40).timestamp()}
    acc = AccessService(db, hr, att, IoTPublisher(), clock=lambda: now["t"])
    sh = hr.create_shift("Khuya", "00:00", "23:45")["id"]
    e = mk(db, rfid_uid="01:02:03:04", shift_ids=[sh])["id"]
    acc.save_zone({"name": "Kho", "device_id": "s2", "only_in_shift": 1, "employee_ids": [e]})
    now["t"] = D(13, 23, 45).timestamp()
    assert acc.scan("s2", "01:02:03:04")["decision"] == "GRANTED"
    assert acc.door("s2", True)["alert"] is False
    now["t"] += 40
    assert acc.door("s2", True)["alert"] is False   # trạm nối lại mạng, gửi lại trạng thái
    acc.door("s2", False)
    acc.door("s2", False)
    assert acc.door("s2", True)["alert"] is True    # đóng rồi lại mở mà không ai xác thực
    assert acc.door("s2", True)["alert"] is True
    assert [r["result"] for r in db.rows("SELECT result FROM access_logs ORDER BY id")] == ["GRANTED", "CLOSED", "FORCED", "FORCED"]


def test_face_opens_main_door_during_shift(client, jpeg_factory):
    now = datetime.now()
    sh = client.post("/api/shifts", json={"name": "CaMat", "start": (now - timedelta(minutes=5)).strftime("%H:%M"),
                                         "end": (now + timedelta(minutes=120)).strftime("%H:%M")}).json()
    emp = client.post("/api/employees", json={"code": "NV1", "name": "An", "shift_ids": [sh["id"]]}).json()
    img = jpeg_factory((0, 0, 255))
    client.post(f"/api/employees/{emp['id']}/faces", files={"image": ("f.jpg", img, "image/jpeg")})
    client.post("/api/zones", json={"name": "Kho", "device_id": "station-02"})

    def frame():
        return client.post("/api/devices/esp32cam-01/frame", content=img, headers=KEY).json()
    assert frame()["stations"] == ["station-01"]    # chỉ cửa chính, không phải mọi trạm
    assert client.get("/api/iot/display-events", headers=KEY).json()[-1]["stations"] == ["station-01"]
    assert frame()["unlock_ms"] == 0                # camera quét lặp
    client.app_ref.state.access.face_unlocks.clear()  # như thể đã qua 60 giây
    r = frame()
    assert r["unlock_ms"] == 5000 and r["status"] == "ON_TIME"
    evt = client.get("/api/iot/display-events", headers=KEY).json()[-1]
    assert evt["decision"] == "GRANTED" and evt["stations"] == ["station-01"]
    assert client.post("/api/access/door", json={"device_id": "station-01", "open": True}, headers=KEY).json()["alert"] is False
    assert len(client.get("/api/attendance").json()) == 1


# ---------- API ----------
def test_code_change_moves_app_login(client):
    a = client.post("/api/employees", json={"code": "NV1", "name": "An"}).json()
    b = client.post("/api/employees", json={"code": "NV2", "name": "B"}).json()
    assert client.put(f"/api/employees/{b['id']}", json={"code": "NV1"}).status_code == 409
    assert client.put(f"/api/employees/{a['id']}", json={"code": "admin"}).status_code == 409
    assert client.put(f"/api/employees/{a['id']}", json={"code": "NV9"}).status_code == 200

    def who(u):
        r = client.post("/api/auth/login", json={"username": u, "password": "123456", "client": "app"})
        return r.json()["user"]["employee_id"] if r.status_code == 200 else None
    assert who("NV9") == a["id"] and who("NV1") is None
    c = client.post("/api/employees", json={"code": "NV1", "name": "C"}).json()
    assert who("NV1") == c["id"]


def test_old_mismatched_login_is_repaired():
    db = Database(":memory:")
    auth = AuthService(db, b"k")
    e = db.create_employee({"code": "NV1", "name": "An"})
    auth.ensure_employee_account(e)
    db.q("UPDATE employees SET code='NV9' WHERE id=?", (e["id"],))
    assert auth.ensure_employee_account(db.get_employee(e["id"]))["username"] == "NV9"


def test_duplicates_are_409(client):
    s = {x["name"]: x["id"] for x in client.get("/api/shifts").json()}
    assert client.put(f"/api/shifts/{s['Ca sáng']}", json={"name": "Ca chiều", "start": "06:00", "end": "14:00"}).status_code == 409
    assert client.post("/api/zones", json={"name": "Cửa chính"}).status_code == 409
    assert client.post("/api/zones", json={"name": "Kho", "device_id": "station-01"}).status_code == 409
    z = client.get("/api/zones").json()[0]
    assert client.put(f"/api/zones/{z['id']}", json=z).status_code == 200


def test_csv_follows_filter_and_old_format_stays(client):
    for code, dep in (("NV1", "IT"), ("NV2", "HR")):
        e = client.post("/api/employees", json={"code": code, "name": code, "department": dep}).json()
        client.post(f"/api/attendance/manual?employee_id={e['id']}&ts=2026-12-14T08:00:00&kind=IN")
    q = "/api/attendance/export.csv?day_from=2026-12-14&day_to=2026-12-15"
    table = client.get(q + "&view=table&department=IT").text
    assert "NV1" in table and "NV2" not in table and "Vang" in table and "Thieu luot ket thuc ca" in table
    old = client.get(q).text
    assert "NV1" in old and "NV2" in old and "Thoi gian" in old


def test_seed_runs_only_once(tmp_path):
    root = Path(__file__).resolve().parents[1]
    path = tmp_path / "s.db"

    def seed():
        import os
        subprocess.run([sys.executable, "seed_demo.py"], cwd=root, check=True, capture_output=True,
                       env={**os.environ, "FA_DB": str(path), "PYTHONIOENCODING": "utf-8"})
    seed()
    db = Database(str(path))
    assert len(db.list_employees()) == 5 and db.list_attendance(limit=1)
    db.q("DELETE FROM attendance")
    db.q("DELETE FROM leave_requests")
    db.update_employee(1, {"base_salary": 0, "rfid_uid": "AA:AA:AA:AA"})
    seed()
    assert not db.list_attendance(limit=1) and not db.rows("SELECT id FROM leave_requests")
    assert db.get_employee(1)["base_salary"] == 0 and db.get_employee(1)["rfid_uid"] == "AA:AA:AA:AA"
    db.q("DELETE FROM employees")
    seed()
    assert db.list_employees() == []
