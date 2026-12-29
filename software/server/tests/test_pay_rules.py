"""Nửa công, mức lương theo tháng, phụ cấp theo ngày hưởng lương, ngày lễ, cuối tuần, mở cửa sau ca."""
from datetime import date, datetime

import pytest

from app.attendance import AttendanceService
from app.db import Database
from app.hr import HRError, HRService

END = date(2026, 12, 31)


def D(d, h, m=0):
    return datetime(2026, 12, d, h, m)


@pytest.fixture
def env():
    db = Database(":memory:")
    db.create_employee({"code": "NV1", "name": "An", "base_salary": 23_000_000, "allowance": 2_300_000})
    db._q("UPDATE employees SET created_at='2026-11-02T00:00:00'")
    hr = HRService(db, (480, 1020, 10))
    hr.ensure_default_shifts()
    att = AttendanceService(db, 480, 1020, 10, 60, shift_resolver=hr.shift_for, shifts_resolver=hr.shifts_for,
                            leave_resolver=hr.leave_on, expected_resolver=hr.expected_shifts)
    return db, hr, att


def pay(hr, month="2026-12", today=END):
    return hr.payroll(month, today=today)[0]


def test_half_day_credit(env):
    _, hr, att = env
    att.record(1, D(1, 8)); att.record(1, D(1, 8, 5), kind="OUT")        # 5 phút
    att.record(1, D(2, 8)); att.record(1, D(2, 12, 30), kind="OUT")      # đúng nửa ca
    att.record(1, D(3, 13, 0), kind="IN"); att.record(1, D(3, 17, 5))    # vào chiều, muộn 300 phút
    att.record(1, D(4, 8))                                               # quên ra: vẫn một công, có nhãn
    p = pay(hr)
    assert (p["days_present"], p["half_days"], p["missing_out"]) == (3, 2, 1)
    assert p["late_minutes"] == 0            # ngày nửa công không phạt muộn thêm
    assert p["allowance"] == 300_000 and p["net_salary"] == 3_300_000


def test_two_half_shifts_make_one_day(env):
    db, hr, _ = env
    ids = {s["name"]: s["id"] for s in hr.list_shifts()}
    for name, a, b in (("Ca sáng", "06:00", "08:00"), ("Ca đêm", "22:00", "23:00")):
        for kind, t in (("IN", a), ("OUT", b)):
            db.add_attendance({"employee_id": 1, "ts": f"2026-12-01T{t}:00", "day": "2026-12-01", "kind": kind,
                               "status": "ON_TIME", "shift_id": ids[name]})
    assert hr.work_credits(1, date(2026, 12, 1), END) == ({"2026-12-01": 1}, 0)


def test_night_shift_credit(env):
    _, hr, _ = env
    night = next(s["id"] for s in hr.list_shifts() if s["name"] == "Ca đêm")
    assert hr.shift_credit("2026-12-01", night, "2026-12-01T21:50:00", "2026-12-02T06:03:00") == 1
    assert hr.shift_credit("2026-12-01", night, "2026-12-01T22:00:00", "2026-12-02T01:00:00") == 0.5


def test_salary_change_keeps_old_months(env):
    db, hr, _ = env
    db.update_employee(1, {"base_salary": 46_000_000, "salary_from": "2026-12"})
    assert pay(hr, "2026-11", date(2026, 11, 30))["base_salary"] == 23_000_000
    assert pay(hr)["base_salary"] == 46_000_000 and pay(hr)["allowance_full"] == 2_300_000
    db.update_employee(1, {"base_salary": 50_000_000, "salary_from": "2099-01"})  # hẹn tăng sau này
    assert db.get_employee(1)["base_salary"] in (23_000_000, 46_000_000)          # hồ sơ: mức tháng hiện tại
    assert db.salary_on(1, "2099-01")["base_salary"] == 50_000_000
    db.update_employee(1, {"phone": "1", "base_salary": 46_000_000, "salary_from": "2026-12"})  # không đổi
    assert len(db.rows("SELECT * FROM salary_history")) == 3


def test_first_salary_applies_to_all_months(env):
    db, hr, _ = env
    e = db.create_employee({"code": "NV2", "name": "Bình"})["id"]
    db.update_employee(e, {"base_salary": 10_000_000})
    assert db.salary_on(e, "2026-01")["base_salary"] == 10_000_000 and not db.rows("SELECT * FROM salary_history")


def test_allowance_follows_paid_days(env):
    _, hr, att = env
    assert pay(hr)["allowance"] == 0 and pay(hr)["net_salary"] == 0
    for d in range(1, 32):
        if date(2026, 12, d).weekday() < 5:
            att.record(1, D(d, 8)); att.record(1, D(d, 17, 1))
    assert pay(hr)["net_salary"] == 25_300_000


def test_weekend_needs_schedule(env):
    _, hr, att = env
    att.record(1, D(5, 8)); att.record(1, D(5, 17, 1))  # thứ 7
    p = pay(hr)
    assert (p["days_present"], p["unscheduled_days"], p["net_salary"]) == (0, 1, 0)
    hr.set_override(1, "2026-12-05", hr.list_shifts()[0]["id"])
    p = pay(hr)
    assert (p["days_present"], p["unscheduled_days"]) == (1, 0) and p["net_salary"] == 1_100_000


def test_holiday_is_paid_and_not_absent(env):
    db, hr, att = env
    hr.add_holidays("Lễ thử", "2026-12-24", "2026-12-26")  # thứ 5 đến thứ 7
    assert hr.expected_shifts(db.get_employee(1), "2026-12-24") == []
    p = pay(hr)
    assert (p["standard_days"], p["holidays"], p["paid_leave"], p["absent"]) == (23, 2, 2, 21)
    assert p["net_salary"] == 2_200_000
    assert pay(hr, today=date(2026, 12, 24))["holidays"] == 1  # tháng đang chạy: mới tính tới hôm nay
    assert hr.create_leave(1, "ANNUAL", "2026-12-23", "2026-12-28")["days"] == 2
    with pytest.raises(HRError):
        hr.create_leave(1, "ANNUAL", "2026-12-24", "2026-12-25")
    cal = hr.calendar(1, "2026-12", now=D(31, 23))[23]
    assert cal["holiday"] == "Lễ thử" and cal["shifts"] == [] and not cal["weekend"]
    # Được xếp ca và đi làm ngày lễ: thêm công ngoài lương ngày lễ
    hr.set_override(1, "2026-12-24", hr.list_shifts()[0]["id"])
    att.record(1, D(24, 6)); att.record(1, D(24, 14, 1))
    p = pay(hr)
    assert p["days_present"] == 1 and p["holidays"] == 2
    assert hr.delete_holiday("2026-12-25") and pay(hr)["holidays"] == 1


def test_no_holiday_pay_during_unpaid_leave(env):
    _, hr, _ = env
    hr.create_manual_leave(1, "UNPAID", "2026-12-21", "2026-12-31")
    hr.add_holidays("Lễ thử", "2026-12-24")
    assert pay(hr)["holidays"] == 0


def test_fixed_holidays_seeded_once(env):
    _, hr, _ = env
    hr.ensure_fixed_holidays(date(2026, 12, 29))
    assert hr.list_holidays(2026) == [] and len(hr.list_holidays(2027)) == 5  # không đụng ngày đã qua
    hr.delete_holiday("2027-11-24")
    hr.ensure_fixed_holidays(date(2026, 12, 30))
    assert len(hr.list_holidays(2027)) == 4
    for bad in (("", "2027-02-05", ""), ("Tết", "x", ""), ("Tết", "2027-02-05", "2027-02-01")):
        with pytest.raises(HRError):
            hr.add_holidays(*bad)


def test_missed_in_after_shift_end(env):
    _, hr, att = env
    for kind in (None, "IN", "OUT"):
        r = att.record(1, D(14, 17, 5), kind=kind)
        assert r["reason"] == "not_checked_in" and r["missed_in"] and r["shift_over"] and not r["recorded"]
    assert att.record(1, D(14, 20, 1))["reason"] == "outside_shift_window"
    assert att.record(1, D(12, 17, 5))["reason"] == "outside_shift_window"  # thứ 7, không phải đi làm
    hr.create_manual_leave(1, "SICK", "2026-12-15", "2026-12-15")
    assert att.record(1, D(15, 17, 5))["reason"] == "outside_shift_window"


def test_face_opens_door_like_card(client, jpeg_factory, monkeypatch):
    """Đã kết thúc ca hoặc quên vào ca: khuôn mặt mở cửa, không ghi công; người ngoài giờ thì không."""
    emp = client.post("/api/employees", json={"code": "NV1", "name": "An"}).json()
    files = {"image": ("f.jpg", jpeg_factory((0, 0, 255)), "image/jpeg")}
    client.post(f"/api/employees/{emp['id']}/faces", files=files)
    for reason, opened in (("already_checked_out", True), ("not_checked_in", True), ("outside_shift_window", False),
                           ("not_working", False)):
        monkeypatch.setattr(AttendanceService, "record", lambda self, *a, **k: self._rejected(reason, missed_in=True))
        monkeypatch.setattr("app.access.AccessService.face_unlock_due", lambda self, emp_id: True)
        r = client.post("/api/recognize", files=files).json()
        assert r["recognized"] and bool(r.get("door_opened")) is opened, reason


def test_holiday_and_salary_api(client):
    assert client.post("/api/holidays", json={"name": "Tết", "day_from": "2027-02-05", "day_to": "2027-02-09"}).status_code == 201
    assert "2027-02-05" in [h["day"] for h in client.get("/api/holidays?year=2027").json()]
    assert client.delete("/api/holidays/2027-02-05").status_code == 200
    assert client.delete("/api/holidays/2027-02-05").status_code == 404
    e = client.post("/api/employees", json={"code": "NV7", "name": "B", "base_salary": 10}).json()["id"]
    assert client.put(f"/api/employees/{e}", json={"base_salary": 20, "salary_from": "2026-13"}).status_code == 422
    assert client.put(f"/api/employees/{e}", json={"base_salary": 20, "salary_from": "2027-03"}).status_code == 200
    got = {m: {r["code"]: r for r in client.get("/api/payroll?month=" + m).json()}["NV7"]["base_salary"]
           for m in ("2027-02", "2027-03")}
    assert got == {"2027-02": 10, "2027-03": 20}
