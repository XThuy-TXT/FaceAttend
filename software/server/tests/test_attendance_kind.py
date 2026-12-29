"""Người dùng chọn rõ "Vào ca" (IN) hay "Kết thúc ca" (OUT) khi chấm công."""
from datetime import datetime, timedelta

import pytest

from app.access import AccessService
from app.attendance import AttendanceService, parse_kind
from app.db import Database
from app.hr import HRService
from app.iot import IoTPublisher

KEY = {"X-Api-Key": "esp32-demo-key"}


def D(day, h, m=0):
    return datetime(2026, 12, day, h, m)


@pytest.fixture
def svc():
    db = Database(":memory:")
    hr = HRService(db, (480, 1020, 10))
    hr.ensure_default_shifts()
    att = AttendanceService(db, 480, 1020, 10, 60, shift_resolver=hr.shift_for,
                            leave_resolver=hr.leave_on, shifts_resolver=hr.shifts_for)
    ids = {s["name"]: s["id"] for s in hr.list_shifts()}
    day = db.create_employee({"code": "NV1", "name": "An", "rfid_uid": "01:02:03:04", "shift_ids": [ids["Hành chính"]]})
    night = db.create_employee({"code": "NV2", "name": "Đêm", "shift_ids": [ids["Ca đêm"]]})
    return db, hr, att, day["id"], night["id"]


def test_parse_kind():
    assert parse_kind(None) is None and parse_kind("") is None and parse_kind("auto") is None
    assert parse_kind("in") == "IN" and parse_kind("OUT") == "OUT"
    with pytest.raises(ValueError):
        parse_kind("VAO")


def test_day_shift_chosen_kinds(svc):
    db, _, att, e, _ = svc
    r = att.record(e, D(14, 8), kind="OUT")
    assert not r["recorded"] and r["reason"] == "not_checked_in"
    assert att.record(e, D(14, 8, 1), kind="IN")["kind"] == "IN"
    r = att.record(e, D(14, 17, 5), kind="IN")   # quên đổi sang "Kết thúc ca" -> không được ghi thành OUT
    assert not r["recorded"] and r["reason"] == "already_checked_in" and r["ts"] == "2026-12-14T08:01:00"
    r = att.record(e, D(14, 15))   # Tự động: không bao giờ tự ghi về sớm
    assert not r["recorded"] and r["reason"] == "too_early_out"
    assert att.record(e, D(14, 17, 6), kind="OUT")["kind"] == "OUT"
    for k in ("IN", "OUT"):
        assert att.record(e, D(14, 17, 40), kind=k)["reason"] == "already_checked_out"
    assert [r["kind"] for r in db.list_attendance_for_shift(e, "2026-12-14", db.last_attendance(e)["shift_id"])] == ["IN", "OUT"]


def test_out_after_shift_without_in(svc):
    _, _, att, e, _ = svc
    assert att.record(e, D(14, 17, 30), kind="OUT")["reason"] == "not_checked_in"
    r = att.record(e, D(14, 17, 30))  # vừa hết ca mà chưa vào ca: nhắc ghi bù
    assert r["reason"] == "not_checked_in" and r["missed_in"]
    assert att.record(e, D(14, 20, 1))["reason"] == "outside_shift_window"


def test_night_shift_out_next_morning_belongs_to_start_day(svc):
    _, _, att, _, e = svc
    assert att.record(e, D(14, 21, 50), kind="IN")["day"] == "2026-12-14"
    assert att.record(e, D(15, 6, 5), kind="IN")["reason"] == "already_checked_in"
    r = att.record(e, D(15, 6, 5), kind="OUT")
    assert r["recorded"] and r["kind"] == "OUT" and r["day"] == "2026-12-14"


def test_admin_manual_kind(svc):
    _, _, att, e, night = svc
    r = att.record(e, D(14, 17, 10), manual=True, kind="OUT")   # quên chấm vào: vẫn ghi bù được giờ kết thúc
    assert r["recorded"] and r["kind"] == "OUT"
    assert att.record(e, D(14, 17, 20), manual=True, kind="OUT")["reason"] == "already_checked_out"
    r = att.record(e, D(14, 8, 0), manual=True, kind="IN")
    assert r["recorded"] and r["kind"] == "IN" and r["day"] == "2026-12-14"
    r = att.record(night, D(15, 6, 10), manual=True, kind="OUT")
    assert r["recorded"] and r["day"] == "2026-12-14"


def test_rfid_station_kind_and_lcd_width(svc):
    db, hr, att, _, _ = svc
    now = {"t": D(14, 8, 25)}
    acc = AccessService(db, hr, att, IoTPublisher(), clock=lambda: now["t"].timestamp())
    acc.ensure_default_zones()
    r = acc.scan("station-01", "01:02:03:04", kind="OUT")
    assert "CHUA CHAM VAO CA" in r["lines"] and not r["attendance"]["recorded"]
    r = acc.scan("station-01", "01:02:03:04", kind="IN")
    assert "VAO CA 08:25 Tre 25p" in r["lines"]
    now["t"] = D(14, 17, 5)
    r = acc.scan("station-01", "01:02:03:04", kind="IN")
    assert "DA VAO CA LUC 08:25" in r["lines"]
    r = acc.scan("station-01", "01:02:03:04", kind="OUT")
    assert "KET THUC CA 17:05" in r["lines"]
    assert all(len(x) <= 20 for x in r["lines"])


def test_api_kind(client, jpeg_factory):
    now = datetime.now()
    sh = client.post("/api/shifts", json={"name": "CaKind", "start": (now - timedelta(minutes=5)).strftime("%H:%M"),
                                         "end": (now + timedelta(minutes=120)).strftime("%H:%M"), "grace": 15}).json()
    emp = client.post("/api/employees", json={"code": "NVK", "name": "Kiểm Thử", "shift_ids": [sh["id"]]}).json()
    files = {"image": ("f.jpg", jpeg_factory((0, 0, 255)), "image/jpeg")}
    client.post(f"/api/employees/{emp['id']}/faces", files=files)

    assert client.post("/api/recognize?kind=XYZ", files=files).status_code == 422
    assert client.post("/api/recognize?kind=OUT", files=files).json()["attendance"]["reason"] == "not_checked_in"
    evt = client.get("/api/iot/display-events?after=0", headers=KEY).json()[-1]
    assert evt["decision"] == "GRANTED" and evt["unlock_ms"] > 0 and "CHUA CHAM VAO CA" in evt["lines"]

    att = client.post("/api/recognize?kind=IN", files=files).json()["attendance"]
    assert att["recorded"] and att["kind"] == "IN"
    evt = client.get("/api/iot/display-events?after=0", headers=KEY).json()[-1]
    assert evt["decision"] == "GRANTED" and evt["lines"][2].startswith("VAO CA ")

    r = client.post(f"/api/attendance/manual?employee_id={emp['id']}&kind=OUT").json()
    assert r["recorded"] and r["kind"] == "OUT"
    csv = client.get("/api/attendance/export.csv").text
    assert "Vao ca" in csv and "Ket thuc ca" in csv


def test_admin_adjusts_times_and_status_recomputed(svc):
    db, _, att, e, night = svc
    r = att.record(e, D(14, 8, 25), kind="IN")
    assert r["status"] == "LATE"
    rows = att.adjust(e, "2026-12-14", r["shift_id"], D(14, 7, 58), D(14, 17, 2), by="admin")
    assert [(x["kind"], x["ts"], x["status"]) for x in rows] == [
        ("IN", "2026-12-14T07:58:00", "ON_TIME"), ("OUT", "2026-12-14T17:02:00", "NORMAL_OUT")]
    assert rows[0]["original_ts"] == "2026-12-14T08:25:00" and rows[0]["edited_by"] == "admin"
    rows = att.adjust(e, "2026-12-14", r["shift_id"], D(14, 8, 40), None, by="admin")
    assert rows[0]["status"] == "LATE" and rows[0]["original_ts"] == "2026-12-14T08:25:00"  # giữ giờ gốc đầu tiên
    assert rows[1]["ts"] == "2026-12-14T17:02:00"
    for bad in ((D(14, 18), None), (None, None), (None, datetime.now() + timedelta(days=1)), (D(10, 8), None)):
        with pytest.raises(ValueError):
            att.adjust(e, "2026-12-14", r["shift_id"], *bad)
    n = att.record(night, D(14, 21, 50), kind="IN")
    rows = att.adjust(night, "2026-12-14", n["shift_id"], None, D(15, 6, 3), by="admin")
    assert rows[-1]["kind"] == "OUT" and rows[-1]["day"] == "2026-12-14"


def test_adjust_api_and_overview(client):
    emp = client.post("/api/employees", json={"code": "NVS", "name": "Sửa Giờ"}).json()
    body = {"employee_id": emp["id"], "day": "2026-12-14", "in_ts": "2026-12-14T08:00:00", "out_ts": "2026-12-14T17:00:00"}
    assert client.put("/api/attendance/adjust", json=body).status_code == 200
    g = client.get("/api/attendance/overview?day_from=2026-12-14&day_to=2026-12-14").json()[0]
    assert g["in"] == body["in_ts"] and g["out"] == body["out_ts"] and g["edits"][0]["by"] == "admin"
    assert client.put("/api/attendance/adjust", json={**body, "out_ts": "2026-12-14T07:00:00"}).status_code == 422
    assert client.put("/api/attendance/adjust", json=body, headers={"Authorization": ""}).status_code == 401


def test_early_leave_is_recorded_when_chosen(svc):
    db, hr, att, e, night = svc
    att.record(e, D(14, 8), kind="IN")
    assert att.record(e, D(14, 8, 5))["reason"] == "in_cooldown_20m"
    assert att.record(e, D(14, 8, 5), kind="IN")["reason"] == "in_cooldown_20m"
    acc = AccessService(db, hr, att, IoTPublisher(), clock=lambda: D(14, 15).timestamp())
    acc.ensure_default_zones()
    r = acc.scan("station-01", "01:02:03:04", kind="OUT")
    assert r["attendance"]["status"] == "EARLY_LEAVE" and r["attendance"]["minutes_off"] == 120
    assert "VE SOM 15:00 (120p)" in r["lines"]
    assert att.record(e, D(14, 17, 5))["reason"] == "already_checked_out"
    assert next(x for x in att.monthly_report("2026-12") if x["employee_id"] == e)["early_leave_count"] == 1
    att.record(night, D(14, 21, 50), kind="IN")
    r = att.record(night, D(15, 5), kind="OUT")
    assert r["status"] == "EARLY_LEAVE" and r["minutes_off"] == 60 and r["day"] == "2026-12-14"


def test_chosen_out_is_not_blocked_by_20_minute_lock(svc):
    _, _, att, e, _ = svc
    att.record(e, D(14, 8), kind="IN")
    assert att.record(e, D(14, 8, 5))["reason"] == "in_cooldown_20m"   # Tự động vẫn bị khoá
    r = att.record(e, D(14, 8, 7), kind="OUT")
    assert r["recorded"] and r["kind"] == "OUT" and r["status"] == "EARLY_LEAVE" and r["minutes_off"] == 533


def test_overview_shows_and_filters_early_leave(client):
    emp = client.post("/api/employees", json={"code": "NVE", "name": "Về Sớm"}).json()
    client.put("/api/attendance/adjust", json={"employee_id": emp["id"], "day": "2026-12-14",
                                               "in_ts": "2026-12-14T08:00:00", "out_ts": "2026-12-14T16:00:00"})
    rows = client.get("/api/attendance/overview?day_from=2026-12-14&day_to=2026-12-14&status=EARLY_LEAVE").json()
    assert len(rows) == 1 and rows[0]["status"] == "ON_TIME" and rows[0]["minutes_early"] == 60
