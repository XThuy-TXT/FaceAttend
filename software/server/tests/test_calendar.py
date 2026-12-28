"""Kiểm thử lịch ca tháng của nhân viên (GET /api/me/calendar)."""
from datetime import datetime

import pytest

from app.db import Database
from app.hr import HRError, HRService

NOW = datetime(2026, 12, 16, 9, 0)  # thứ Tư


@pytest.fixture
def ctx(tmp_path):
    db = Database(str(tmp_path / "t.db"))
    hr = HRService(db, (480, 1020, 10))
    hr.ensure_default_shifts()
    ids = {s["name"]: s["id"] for s in hr.list_shifts()}
    emp = db.create_employee({"code": "NV1", "name": "An", "hire_date": "2026-12-08", "shift_ids": [ids["Hành chính"]]})["id"]

    def add(day, t, kind, status, off=0, shift="Hành chính"):
        db.add_attendance({"employee_id": emp, "ts": f"{day}T{t}:00", "day": day, "kind": kind, "status": status,
                           "minutes_off": off, "shift_id": ids[shift]})
    return db, hr, emp, ids, add


def _days(hr, emp):
    return {d["day"][8:]: d for d in hr.calendar(emp, "2026-12", NOW)}


def test_states_of_each_day(ctx):
    db, hr, emp, ids, add = ctx
    add("2026-12-14", "07:55", "IN", "ON_TIME")
    add("2026-12-14", "16:30", "OUT", "EARLY_LEAVE", 30)
    add("2026-12-15", "08:20", "IN", "LATE", 20)
    d = _days(hr, emp)
    assert len(d) == 31
    s = d["14"]["shifts"][0]
    assert (s["state"], s["in"][11:16], s["out"][11:16], s["minutes_early"]) == ("ON_TIME", "07:55", "16:30", 30)
    assert (d["15"]["shifts"][0]["state"], d["15"]["shifts"][0]["minutes_late"]) == ("LATE", 20)
    assert d["11"]["shifts"][0]["state"] == "MISSING"
    assert d["16"]["shifts"][0]["state"] == "MISSING"  # hôm nay, đã quá giờ vào ca
    assert (d["17"]["shifts"][0]["state"], d["17"]["shifts"][0]["name"]) == ("UPCOMING", "Hành chính")
    assert d["19"]["weekend"] and d["19"]["shifts"] == []
    assert d["07"]["shifts"] == []  # trước ngày vào làm


def test_leave_override_and_work_on_weekend(ctx):
    db, hr, emp, ids, add = ctx
    hr.create_manual_leave(emp, "ANNUAL", "2026-12-18", "2026-12-21")
    hr.set_override(emp, "2026-12-26", ids["Ca sáng"])
    add("2026-12-12", "08:00", "IN", "ON_TIME")
    d = _days(hr, emp)
    assert d["18"]["leave"] == "ANNUAL" and d["18"]["shifts"] == []
    assert d["19"]["leave"] is None and d["19"]["weekend"]  # cuối tuần không tính là ngày phép
    assert not d["26"]["weekend"] and d["26"]["shifts"][0]["name"] == "Ca sáng"
    assert d["12"]["weekend"] and d["12"]["shifts"][0]["state"] == "ON_TIME"


def test_two_shifts_and_old_shift(ctx):
    db, hr, emp, ids, add = ctx
    add("2026-12-10", "08:00", "IN", "ON_TIME")
    add("2026-12-14", "06:00", "IN", "ON_TIME", shift="Ca sáng")
    db.update_employee(emp, {"shift_ids": [ids["Ca sáng"], ids["Ca đêm"]]})
    d = _days(hr, emp)
    assert [s["name"] for s in d["10"]["shifts"]] == ["Hành chính"]  # ca cũ, không báo thiếu ca mới gán
    assert [(s["name"], s["state"]) for s in d["14"]["shifts"]] == [("Ca sáng", "ON_TIME"), ("Ca đêm", "MISSING")]
    assert [s["state"] for s in d["16"]["shifts"]] == ["MISSING", "UPCOMING"]


def test_bad_month(ctx):
    with pytest.raises(HRError):
        ctx[1].calendar(ctx[2], "abc", NOW)


def test_employee_reads_own_calendar(client):
    client.post("/api/employees", json={"code": "NV901", "name": "Mai"})
    tok = client.post("/api/auth/login", json={"username": "NV901", "password": "123456", "client": "app"}).json()["token"]
    r = client.get("/api/me/calendar?month=2026-02", headers={"Authorization": "Bearer " + tok})
    assert r.status_code == 200 and len(r.json()) == 28
