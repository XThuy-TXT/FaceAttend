"""Hồi quy cho các lỗi lô gíc Web tìm thấy ngày 30/12/2026: mỗi test giữ một lỗi không quay lại.

Đánh số theo faceattend-code/LOI-LOGIC-WEB.md. Các lỗi thuần giao diện (7, 18, 19) kiểm ở test JavaScript.
"""
import threading
from datetime import date, datetime, timedelta

import pytest

from app.attendance import AttendanceService
from app.db import Database
from app.hr import HRError, HRService


def D(day, h=0, m=0, month=12, year=2026):
    return datetime(year, month, day, h, m)


@pytest.fixture
def freeze(monkeypatch):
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
    freeze(D(1, 7))
    db = Database(":memory:")
    hr = HRService(db, (480, 1020, 10))
    hr.ensure_default_shifts()
    att = AttendanceService(db, 480, 1020, 10, 60, shift_resolver=hr.shift_for, leave_resolver=hr.leave_on,
                            shifts_resolver=hr.shifts_for, expected_resolver=hr.expected_shifts,
                            workday_resolver=hr.is_workday)
    return db, hr, att, {s["name"]: s["id"] for s in hr.list_shifts()}


def mk(db, code="NV1", **kw):
    return db.create_employee({"code": code, "name": "An", "base_salary": 22_000_000, "hire_date": "2026-12-01", **kw})


# ---------- Lỗi 1: đổi ca giữa chừng, Kết thúc ca phải đóng ca vừa vào ----------
def test_finish_closes_the_shift_just_entered_not_the_old_one(env, freeze):
    db, hr, att, ids = env
    demo = hr.create_shift("Ca Demo", "10:30", "10:43", 5)["id"]
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    att.record(e, D(30, 8), kind="IN")                       # vào ca Hành chính
    freeze(D(30, 10, 28)); db.update_employee(e, {"shift_ids": [demo]})
    att.record(e, D(30, 10, 32), kind="IN")                  # vào Ca Demo
    r = att.record(e, D(30, 10, 55), kind="OUT")             # Kết thúc ca
    assert r["recorded"] and r["shift_id"] == demo           # đóng Ca Demo, không phải Hành chính
    hanh_chinh = db.list_attendance_for_shift(e, "2026-12-30", ids["Hành chính"])
    assert [x["kind"] for x in hanh_chinh] == ["IN"]         # Hành chính không bị ghi "về sớm 365p"


# ---------- Lỗi 2: sửa giờ ca chỉ áp dụng từ hôm nay ----------
def test_editing_shift_hours_keeps_past_days(env, freeze):
    db, hr, att, ids = env
    demo = hr.create_shift("Ca Demo", "08:00", "17:00", 10)["id"]
    e = mk(db, shift_ids=[demo])["id"]
    for d in (21, 22, 23, 24, 25):
        att.record(e, D(d, 8), kind="IN"); att.record(e, D(d, 17), kind="OUT")
    before = hr.payroll("2026-12", today=date(2026, 12, 29))[0]
    freeze(D(29, 18)); hr.update_shift(demo, "Ca Demo", "14:00", "22:00", 10)
    after = hr.payroll("2026-12", today=date(2026, 12, 29))[0]
    assert after["days_present"] == before["days_present"] == 5   # 5 công cũ không đổi thành 2,5
    assert after["half_days"] == 0 and after["net_salary"] == before["net_salary"]


# ---------- Lỗi 3: chấm thủ công "Tự động" quá nửa ca không ghi muộn hàng trăm phút ----------
def test_manual_auto_after_half_shift_asks_to_pick_kind(env, freeze):
    db, hr, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    freeze(D(30, 17, 10))
    with pytest.raises(ValueError):
        att.record(e, D(30, 17, 10), manual=True)             # không được tự ghi "vào ca muộn 550p"
    r = att.record(e, D(30, 17, 10), manual=True, kind="OUT")  # chọn rõ thì vẫn ghi được
    assert r["recorded"] and r["kind"] == "OUT"


# ---------- Lỗi 5: mã (và phòng ban) có dấu cách thừa bị coi là trùng ----------
def test_trailing_space_is_a_duplicate_code():
    from app.main import create_app
    from app.config import Settings
    from fastapi.testclient import TestClient
    with TestClient(create_app(Settings(db_path=":memory:"))) as c:
        tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
        h = {"Authorization": "Bearer " + tok}
        assert c.post("/api/employees", headers=h, json={"code": "NV001", "name": "A"}).status_code == 201
        r = c.post("/api/employees", headers=h, json={"code": "NV001 ", "name": "B", "department": "Kỹ thuật "})
        assert r.status_code == 409                                   # "NV001 " = trùng "NV001"


# ---------- Lỗi 11: nghỉ việc rồi thì ngày phép sau đó không còn tính ----------
def test_leave_after_resignation_is_dropped(env, freeze):
    db, hr, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    hr.create_manual_leave(e, "ANNUAL", "2026-12-14", "2026-12-18")
    freeze(D(11, 18)); db.update_employee(e, {"contract_type": "RESIGNED", "active": 0})
    assert hr.leave_days_in(e, date(2026, 12, 1), date(2026, 12, 31)) == {}
    assert hr.payroll("2026-12", today=date(2026, 12, 30)) == []


# ---------- Lỗi 13: xoá ca đang xếp riêng không mất công ngày đã làm ----------
def test_deleting_shift_keeps_a_worked_override_day(env, freeze):
    db, hr, att, ids = env
    weekend = hr.create_shift("Ca cuối tuần", "08:00", "17:00", 10)["id"]
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    hr.set_override(e, "2026-12-26", weekend)                 # thứ Bảy
    att.record(e, D(26, 8), kind="IN"); att.record(e, D(26, 17), kind="OUT")
    freeze(D(26, 18)); hr.delete_shift(weekend)
    p = hr.payroll("2026-12", today=date(2026, 12, 26))[0]
    assert p["days_present"] == 1 and p["unscheduled_days"] == 0  # vẫn 1 công, không thành "chưa xếp ca"


# ---------- Lỗi 14: hai lượt vào cùng lúc chỉ ghi một bản ghi ----------
def test_concurrent_check_in_records_once(env):
    db, hr, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    barrier = threading.Barrier(6)

    def go():
        barrier.wait()
        att.record(e, D(14, 8), kind="IN")
    ts = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    ins = [x for x in db.list_attendance_for_shift(e, "2026-12-14", ids["Hành chính"]) if x["kind"] == "IN"]
    assert len(ins) == 1


# ---------- Lỗi 20: số ngày trên đơn tính lại khi thêm ngày lễ ----------
def test_leave_day_count_recomputed_when_holiday_added(env):
    db, hr, att, ids = env
    e = mk(db, shift_ids=[ids["Hành chính"]])["id"]
    lv = hr.create_manual_leave(e, "ANNUAL", "2027-02-08", "2027-02-12")   # 5 ngày làm việc (T2–T6)
    assert lv["days"] == 5
    hr.add_holidays("Tết", "2027-02-10", "2027-02-10")                      # thêm 1 ngày lễ giữa đợt
    shown = next(x for x in hr.list_leaves(employee_id=e) if x["id"] == lv["id"])
    assert shown["days"] == 4                                              # còn 4 ngày nghỉ thật
    assert hr.get_leave(lv["id"])["days"] == 4


# ---------- Lỗi 21: số ngày phép năm không được âm ----------
def test_negative_annual_leave_days_rejected():
    from app.main import create_app
    from app.config import Settings
    from fastapi.testclient import TestClient
    with TestClient(create_app(Settings(db_path=":memory:"))) as c:
        tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
        h = {"Authorization": "Bearer " + tok}
        r = c.post("/api/employees", headers=h, json={"code": "NVx", "name": "A", "annual_leave_days": -5})
        assert r.status_code == 422


# ---------- Sửa giờ ca: lịch các ngày trước phải trỏ tới đúng bản giờ cũ ----------
def _two_shifts(db, hr, att):
    a = hr.create_shift("Ca A", "06:00", "10:00", 5)["id"]
    b = hr.create_shift("Ca B", "13:00", "17:00", 5)["id"]
    e = mk(db, shift_ids=[a, b])
    db.q("UPDATE employees SET created_at='2026-12-01T00:00:00'")
    db.q("UPDATE shift_history SET set_at='2026-12-01T00:00:00'")
    return a, b, e


def test_editing_one_of_two_shifts_keeps_the_other_absence(env):
    db, hr, att, ids = env
    a, b, e = _two_shifts(db, hr, att)
    att.record(e["id"], D(22, 6), kind="IN"); att.record(e["id"], D(22, 10), kind="OUT")   # đi ca A, vắng ca B
    hr.update_shift(a, "Ca A", "05:30", "09:30", 5)
    exp = hr.expected_shifts(e, "2026-12-22")
    done = {r["shift_id"] for r in db.rows("SELECT shift_id FROM attendance WHERE day='2026-12-22'")}
    assert [s["id"] for s in exp if s["id"] not in done] == [b]      # vẫn vắng ca B, không vắng oan ca A
    assert [s["start_str"] for s in exp] == ["06:00", "13:00"]       # ngày cũ vẫn theo giờ cũ
    today = date.today().isoformat()
    assert [s["start_str"] for s in hr.shifts_for(e["id"], today)] == ["05:30", "13:00"]


def test_each_past_day_keeps_the_hours_of_its_time(env):
    db, hr, att, ids = env
    a, b, e = _two_shifts(db, hr, att)
    att.record(e["id"], D(21, 6), kind="IN")
    hr.update_shift(a, "Ca A", "05:30", "09:30", 5)
    db.q("UPDATE shifts SET used_until='2026-12-22' WHERE copy_of=?", (a,))   # như thể đã sửa từ ngày 22
    att.record(e["id"], D(23, 5, 30), kind="IN")
    hr.update_shift(a, "Ca A", "05:00", "09:00", 5)
    starts = [hr.shifts_for(e["id"], d)[0]["start_str"] for d in ("2026-12-21", "2026-12-23", date.today().isoformat())]
    assert starts == ["06:00", "05:30", "05:00"]


def test_overnight_shift_can_finish_after_hours_are_edited(env):
    db, hr, att, ids = env
    n = hr.create_shift("Ca khuya", "22:00", "06:00", 5)["id"]
    e = mk(db, shift_ids=[n])["id"]
    att.record(e, D(22, 22), kind="IN")
    hr.update_shift(n, "Ca khuya", "21:00", "05:00", 5)
    r = att.record(e, D(23, 6), kind="OUT")
    assert r["recorded"] and r["status"] == "NORMAL_OUT"
    assert [x["kind"] for x in db.list_attendance_for_shift(e, "2026-12-22", r["shift_id"])] == ["IN", "OUT"]
