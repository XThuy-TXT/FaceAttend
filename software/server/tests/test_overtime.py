"""Tăng ca, mức phạt muộn theo tháng, phép trước ngày vào làm, người làm hai ca, ca đêm chồng ca sáng hôm sau."""
from datetime import date

import pytest

from app.hr import HRError
from test_pay_rules import D, END, env, pay  # noqa: F401


def two_shifts(db, hr):
    ids = [hr.create_shift("Sớm", "07:00", "11:00")["id"], hr.create_shift("Muộn", "15:00", "19:00")["id"]]
    db.update_employee(1, {"shift_ids": ids})
    db._q("DELETE FROM shift_history")


def test_overtime_pay_by_day_type(env):  # noqa: F811
    _, hr, att = env
    hr.add_holidays("Lễ", "2026-12-24")
    for d in (1, 5, 24):                                      # thứ 3, thứ 7, ngày lễ
        att.record(1, D(d, 8)); att.record(1, D(d, 17))
    before = pay(hr)
    assert before["unscheduled_days"] == 2
    assert [hr.set_overtime(1, f"2026-12-{d:02d}", 2)["rate"] for d in (1, 5, 24)] == [1.5, 2, 3]
    p = pay(hr)
    # lương ngày 1.000.000, lương giờ 125.000: 2 giờ × (150% + 200% + 300%)
    assert (p["overtime_hours"], p["overtime_pay"], p["unscheduled_days"]) == (6, 1_625_000, 0)
    assert p["net_salary"] == before["net_salary"] + 1_625_000
    assert p["days_present"] == before["days_present"] and p["allowance"] == before["allowance"]


def test_overtime_needs_attendance_and_valid_input(env):  # noqa: F811
    db, hr, att = env
    hr.set_overtime(1, "2026-12-01", 2)
    p = pay(hr)
    assert (p["overtime_pay"], p["overtime_unpaid_hours"], p["net_salary"]) == (0, 2, 0)
    att.record(1, D(1, 8))
    hr.set_overtime(1, "2026-12-01", 0.5, "gấp")              # đăng ký lại thì thay số cũ
    assert pay(hr)["overtime_hours"] == 0.5 and len(hr.list_overtime("2026-12")) == 1
    for hours in (0, -1, 12.5, 1.2, float("nan"), float("inf")):
        with pytest.raises(HRError):
            hr.set_overtime(1, "2026-12-01", hours)
    db.update_employee(1, {"hire_date": "2026-12-01"})
    for emp, day in ((1, "2026-11-30"), (9, "2026-12-01"), (1, "abc")):
        with pytest.raises(HRError):
            hr.set_overtime(emp, day, 1)
    assert hr.delete_overtime(1, "2026-12-01") and not hr.delete_overtime(1, "2026-12-01")


def test_overtime_extends_checkout_window(env):  # noqa: F811
    _, hr, att = env
    att.record(1, D(1, 8)); att.record(1, D(2, 8))
    assert att.record(1, D(1, 21))["recorded"] is False       # quá 3 tiếng sau giờ tan ca
    hr.set_overtime(1, "2026-12-02", 4)
    assert att.record(1, D(2, 21))["kind"] == "OUT"


def test_late_penalty_by_month(env):  # noqa: F811
    _, hr, att = env
    att.record(1, D(1, 8, 30)); att.record(1, D(1, 17))
    assert pay(hr)["late_penalty"] == 30_000
    hr.set_late_penalty(2000, "2027-01")
    assert pay(hr)["late_penalty"] == 30_000                  # tháng cũ giữ nguyên
    hr.set_late_penalty(0, "2026-12")
    assert pay(hr)["late_penalty"] == 0 and hr.late_penalty_on("2026-11") == 1000 and hr.late_penalty_on("2027-02") == 0
    for amount, month in ((-1, "2026-12"), (1, "2026-13"), (1, "x")):
        with pytest.raises(HRError):
            hr.set_late_penalty(amount, month)


def test_no_leave_pay_before_hire_date(env):  # noqa: F811
    db, hr, _ = env
    hr.create_manual_leave(1, "ANNUAL", "2026-12-01", "2026-12-04")
    assert pay(hr)["paid_leave"] == 4
    db.update_employee(1, {"hire_date": "2026-12-03"})        # nhập ngày vào làm sau khi đã duyệt phép
    assert pay(hr)["paid_leave"] == 2 and hr.balance(1, 2026)["used"] == 2
    for fn in (hr.create_leave, hr.create_manual_leave):
        with pytest.raises(HRError):
            fn(1, "SICK", "2026-11-30", "2026-12-04")
    assert hr.create_leave(1, "SICK", "2026-12-07", "2026-12-07")["days"] == 1


def test_late_in_second_shift(env):  # noqa: F811
    db, hr, att = env
    two_shifts(db, hr)
    for t in ((7, 0), (11, 1), (15, 30), (19, 1)):
        assert att.record(1, D(1, *t))["recorded"]
    s = att.daily_summary("2026-12-01")
    assert (s["present"], s["late"], s["on_time"]) == (1, 1, 0)
    r = att.monthly_report("2026-12")[0]
    assert (r["shifts_attended"], r["late_count"]) == (2, 1)         # đúng giờ 50%


def test_night_shift_must_not_touch_next_morning(env):  # noqa: F811
    _, hr, _ = env
    ids = {s["name"]: s["id"] for s in hr.list_shifts()}
    som = hr.create_shift("Sớm", "05:00", "12:00")["id"]
    hr.set_override(1, "2026-12-01", ids["Ca đêm"])           # hôm sau 8 giờ vào, cách 2 tiếng: được
    for sid in (som, ids["Ca sáng"]):
        with pytest.raises(HRError):
            hr.set_override(1, "2026-12-02", sid)
    hr.set_override(1, "2026-12-02", ids["Ca chiều"])
    hr.set_override(1, "2026-12-08", ids["Ca sáng"])
    with pytest.raises(HRError):                              # xếp ca đêm sau cũng bị chặn
        hr.set_override(1, "2026-12-07", ids["Ca đêm"])
    hr.set_override(1, "2026-12-04", ids["Ca đêm"])           # sáng thứ 7 không có ca
    with pytest.raises(HRError):
        hr.set_override(1, "2026-12-05", ids["Ca sáng"])
    with pytest.raises(HRError):
        hr.set_override(1, "khong-phai-ngay", som)


def test_removing_override_keeps_days_apart(env):  # noqa: F811
    db, hr, _ = env
    ids = {s["name"]: s["id"] for s in hr.list_shifts()}
    db.update_employee(1, {"shift_ids": [ids["Ca sáng"]]})
    db._q("DELETE FROM shift_history")
    hr.set_override(1, "2026-12-02", ids["Ca chiều"])
    hr.set_override(1, "2026-12-01", ids["Ca đêm"])
    with pytest.raises(HRError):
        hr.set_override(1, "2026-12-02", None)
    assert hr.shift_for(1, "2026-12-02")["name"] == "Ca chiều"
    hr.set_override(1, "2026-12-01", None)
    hr.set_override(1, "2026-12-02", None)
    assert hr.shift_for(1, "2026-12-02")["name"] == "Ca sáng"


def test_api_admin_only(client):
    e = client.post("/api/employees", json={"code": "TC1", "name": "Tăng Ca", "base_salary": 22_000_000}).json()["id"]
    r = client.post("/api/overtime", json={"employee_id": e, "day": "2026-12-01", "hours": 1.5})
    assert r.status_code == 201 and r.json()["hours"] == 1.5
    assert client.post("/api/overtime", json={"employee_id": e, "day": "2026-12-01", "hours": 99}).status_code == 422
    assert client.get("/api/overtime?month=2026-12").json()[0]["code"] == "TC1"
    assert client.put("/api/late-penalty", json={"amount": 500, "month_from": "2026-12"}).json() == {"amount": 500}
    assert client.get("/api/late-penalty?month=2026-12").json() == {"amount": 500}
    assert "Tien tang ca" in client.get("/api/payroll/export.csv?month=2026-12").text
    assert client.delete(f"/api/overtime/{e}/2026-12-01").status_code == 200
    assert client.delete(f"/api/overtime/{e}/2026-12-01").status_code == 404
