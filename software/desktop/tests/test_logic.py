"""Unit test logic Desktop (không cần GUI/camera)."""
from faceattend_desktop.logic import Throttle, employee_row, format_result, scale_to_fit, validate_employee


class Clock:
    t = 0.0
    def __call__(self): return self.t


def test_throttle_interval_and_busy():
    c = Clock(); th = Throttle(1.5, clock=c)
    assert th.ready()
    th.start(); assert not th.ready()          # đang bận
    th.done(); c.t = 1.0; assert not th.ready()  # chưa đủ 1.5s
    c.t = 1.6; assert th.ready()


def test_throttle_wait_counts_from_done():
    c = Clock(); th = Throttle(3.0, clock=c)
    th.start(); c.t = 5.0; th.done(3.0)
    c.t = 7.9; assert not th.ready()   # kết quả còn giữ trên màn hình
    c.t = 8.1; assert th.ready()
    th.start(); th.done(0.4)
    c.t = 8.6; assert th.ready()       # chưa căn đúng mặt thì kiểm tra lại ngay


def test_liveness_failed_shows_hint():
    res = {"reason": "liveness_failed", "liveness": {"active": {"hint": "Quay sang TRÁI thêm chút nữa"}}}
    assert "thêm chút nữa" in format_result(res)[0]
    assert format_result({"reason": "liveness_failed", "liveness": {"active": None}})[1] == "err"


def test_format_result_cases():
    assert format_result(None)[1] == "err"
    assert format_result({"reason": "no_face"}) == ("Không thấy khuôn mặt", "warn")
    assert "0.21" in format_result({"recognized": False, "score": 0.21})[0]
    msg, tone = format_result({"recognized": False, "reason": "duplicate_face", "score": 0.8})
    assert "trùng" in msg and tone == "err"
    res = {"recognized": True, "score": 0.7, "employee": {"name": "An"},
           "attendance": {"kind": "IN", "ts": "2026-12-14T08:25:00", "status": "LATE", "minutes_off": 25}}
    msg, tone = format_result(res)
    assert msg == "An – Vào ca 08:25 · Đi muộn 25 phút" and tone == "warn"
    res["attendance"]["duplicate"] = True
    assert format_result(res)[1] == "info"


def test_format_result_start_and_end_of_shift():
    base = {"recognized": True, "score": 0.7, "employee": {"name": "An"}}
    out = {"kind": "OUT", "ts": "2026-12-14T17:05:00", "status": "NORMAL_OUT", "minutes_off": 0}
    assert format_result({**base, "attendance": out}) == ("An – Kết thúc ca 17:05", "ok")
    dup = {"reason": "already_checked_in", "ts": "2026-12-14T08:00:00", "duplicate": True}
    assert "đã vào ca lúc 08:00" in format_result({**base, "attendance": dup})[0]
    assert "chưa chấm vào ca" in format_result({**base, "attendance": {"reason": "not_checked_in"}})[0]


def test_employee_row():
    assert employee_row({"code": "A", "name": "B", "faces": 2, "active": 0}) == ("A", "B", "", "", "–", "–", 2, "Nghỉ")
    row = employee_row({"code": "A", "name": "B", "role": "MANAGER", "rfid_uid": "01:02:03:04", "active": 1})
    assert row[4:6] == ("Trưởng phòng", "01:02:03:04") and row[-1] == "Đang làm"
    # Hợp đồng RESIGNED thì server đã chặn đăng nhập và quẹt thẻ, dù cột active vẫn là 1
    assert employee_row({"code": "A", "name": "B", "active": 1, "contract_type": "RESIGNED"})[-1] == "Đã nghỉ việc"


def test_account_label():
    from faceattend_desktop.logic import account_label
    assert "chưa có" in account_label({"name": "An", "username": None})
    assert account_label({"name": "An", "username": "NV1", "active": 1}) == "An: tài khoản App NV1"
    assert "đã khoá" in account_label({"name": "An", "username": "NV1", "active": 1, "contract_type": "RESIGNED"})


def test_normalize_uid():
    from faceattend_desktop.logic import normalize_uid
    for raw in ("01:02:03:04", "1:2:3:4", "01-02-03-04", "01020304", " 01 02 03 04 "):
        assert normalize_uid(raw) == "01:02:03:04"
    assert normalize_uid("c0ffee99") == "C0:FF:EE:99"
    for bad in ("", "xyz", "01:02", "01:02:03:GG", "0102030"):
        assert normalize_uid(bad) == ""


def test_validate_employee():
    assert validate_employee({"code": "NV1", "name": "B", "rfid_uid": "", "phone": "0901 234 567"}) == {}
    assert set(validate_employee({"code": "", "name": "", "email": "x@y"})) == {"code", "name", "email"}
    assert set(validate_employee({"code": "Mã 1", "name": "B", "phone": "12", "rfid_uid": "zz"})) == {"code", "phone", "rfid_uid"}


def test_scale_to_fit():
    assert scale_to_fit(640, 480, 320, 320) == (320, 240)
    assert scale_to_fit(0, 0, 100, 50) == (100, 50)


def test_money_and_rows():
    from faceattend_desktop.logic import access_row, leave_row, money, payroll_row
    assert money(12500000) == "12.500.000" and money(-20000) == "-20.000" and money(None) == "0"
    lv = {"code": "NV1", "name": "An", "type": "SICK", "day_from": "2026-12-14", "day_to": "2026-12-14",
          "days": 1, "reason": "Sốt", "status": "PENDING"}
    assert leave_row(lv)[2] == "Ốm" and leave_row(lv)[-1] == "Chờ duyệt"
    p = {"code": "NV1", "name": "An", "days_present": 20, "paid_leave": 1, "absent": 0, "late_minutes": 5,
         "base_salary": 23000000, "allowance": 0, "late_penalty": 5000, "net_salary": 21995000}
    assert payroll_row(p)[-2:] == ("-5.000", "21.995.000")
    a = {"ts": "2026-12-14T08:00:01", "zone": "Cửa chính", "name": None, "uid": "AA:BB", "method": "RFID",
         "result": "FORCED", "reason": ""}
    assert access_row(a)[0] == "2026-12-14 08:00:01" and access_row(a)[5] == "Cửa bị cạy"
    assert access_row(a)[2] == "Thẻ lạ" and access_row({**a, "uid": ""})[2] == "Cảm biến cửa"
    assert access_row({**a, "name": "An", "code": "NV1"})[2] == "An (NV1)"
    assert access_row({**a, "method": "REMOTE"})[2] == "Mở từ xa"


def test_login_error_by_role():
    from faceattend_desktop.logic import login_error
    assert login_error(None)
    assert "Quản trị" in login_error({"role": "EMPLOYEE"})
    assert "Quản trị" in login_error({"role": "MANAGER"})
    assert login_error({"role": "ADMIN"}) == ""


def test_format_result_liveness_and_draw_guide():
    from PIL import Image
    from faceattend_desktop.logic import draw_face_guide_pil

    assert format_result({"recognized": False, "reason": "spoof_suspected"})[1] == "err"
    assert "giả mạo" in format_result({"recognized": False, "reason": "spoof_suspected"})[0]
    assert format_result({"recognized": False, "reason": "liveness_failed"})[1] == "err"
    assert format_result({"recognized": False, "reason": "challenge_expired"})[1] == "warn"

    im = Image.new("RGB", (320, 240), (120, 120, 120))
    out = draw_face_guide_pil(im, "ok")
    assert out.size == (320, 240) and out.mode == "RGB"
    # Vùng ngoài oval phải tối hơn vùng bên trong oval
    assert out.getpixel((5, 5))[0] < out.getpixel((160, 120))[0]


def test_server_outdated():
    from faceattend_desktop.logic import server_outdated
    assert server_outdated({"version": "2.0.0"})
    assert server_outdated({"liveness_api": 2})
    assert not server_outdated({"liveness_api": 3})


class _ScanApi:
    def __init__(self, framed=True, states=("continue", "passed")):
        self.framed, self.states, self.sent = framed, list(states), []

    def liveness_frame_check(self, jpeg, device_id):
        return {"has_face": True, "framing": {"ok": self.framed, "hints": [] if self.framed else ["Lại gần"]}}

    def liveness_challenge(self):
        return {"challenge_id": "c1", "instruction": "Quay TRÁI"}

    def liveness_action_check(self, cid, jpeg, front=None):
        self.sent.append(front)
        return {"state": self.states.pop(0), "hint": "thêm chút nữa"}


def test_live_scan():
    from faceattend_desktop.logic import live_scan

    class Cam:
        def jpeg(self): return b"J"
    said = []

    def scan(api, alive=lambda: True):
        return live_scan(api, Cam(), alive, lambda *a: said.append(a[0]), sleep=lambda _: None)
    api = _ScanApi()
    assert scan(api) == (b"J", "c1")
    assert api.sent == [b"J", None]  # ảnh nhìn thẳng chỉ gửi kèm ảnh đầu tiên
    assert said == ["Bước 2/2: Quay TRÁI", "Bước 2/2: thêm chút nữa"]
    assert scan(_ScanApi(framed=False)) is None and "Lại gần" in said[-1]
    assert scan(_ScanApi(), alive=lambda: False) is None


def test_camera_stop_releases_in_reader_thread(monkeypatch):
    import threading
    import time

    from faceattend_desktop import camera

    class Cap:
        released_by = None
        def isOpened(self): return True
        def set(self, *_): pass
        def read(self): time.sleep(0.05); return True, __import__("numpy").zeros((4, 4, 3), "uint8")
        def release(self): self.released_by = threading.current_thread()

    caps = []
    monkeypatch.setattr(camera.cv2, "VideoCapture", lambda *_: caps.append(Cap()) or caps[-1])
    c = camera.Camera()
    assert c.start(); time.sleep(0.15); assert c.frame() is not None
    c.stop(); assert c.frame() is None      # tắt là hết hình ngay
    assert c.start()                          # bật lại phải chờ lần trước nhả xong
    assert caps[0].released_by not in (None, threading.main_thread())
    c.stop()


def test_refused_and_keep_last_result():
    from faceattend_desktop.logic import attendance_refused, keep_last_result
    rep = {"recognized": True, "employee": {"id": 1}, "attendance": {"recorded": False, "duplicate": True}}
    assert attendance_refused(rep) and not attendance_refused({"recognized": True})
    assert not attendance_refused({"attendance": {"recorded": True}})
    last = {"id": 1, "until": 10.0}
    assert keep_last_result(last, rep, "AUTO", 5) and keep_last_result(last, {"recognized": False}, "AUTO", 5)
    assert not keep_last_result(last, rep, "OUT", 5) and not keep_last_result(last, rep, "AUTO", 10)
    assert not keep_last_result(last, {**rep, "employee": {"id": 2}}, "AUTO", 5)
    assert not keep_last_result(None, rep, "AUTO", 5)


def test_overview_rows_match_web():
    from faceattend_desktop.logic import overview_row, overview_status, overview_summary, overview_tag, report_row
    g = {"day": "2026-12-28", "code": "NV1", "name": "An", "department": "Kỹ thuật", "shift_name": "Ca sáng",
         "in": "2026-12-28T08:12:00", "out": "2026-12-28T11:30:00", "hours": 3.3, "status": "LATE",
         "minutes_late": 12, "minutes_early": 30, "edits": [{"kind": "OUT", "by": "admin"}]}
    assert overview_row(g) == ("28/12/2026", "NV1", "An", "Kỹ thuật", "Ca sáng", "08:12", "11:30 (đã sửa)", 3.3,
                               "Đi muộn 12 phút · Về sớm 30 phút")
    absent = {**g, "status": "ABSENT", "in": None, "out": None, "hours": 0.0, "minutes_late": 0, "minutes_early": 0, "edits": []}
    assert overview_row(absent)[5:] == ("–", "–", "–", "Vắng không phép")
    leave = {**absent, "status": "LEAVE", "leave_id": 3, "leave_type": "ANNUAL"}
    assert overview_status(leave) == "Nghỉ có phép (Phép năm)"
    # Có lượt ra về sớm nhưng thiếu lượt vào: không lặp chữ "Về sớm"
    assert overview_status({**g, "status": "EARLY_LEAVE", "minutes_late": 0}) == "Về sớm 30 phút"
    assert [overview_tag(x) for x in (g, absent, leave, {**absent, "status": "ON_TIME"})] == ["warn", "err", "info", ""]
    assert overview_summary([g, absent, leave]) == "3 dòng · Đi muộn: 1 · Về sớm: 1 · Vắng không phép: 1 · Nghỉ có phép: 1"
    r = {"code": "NV1", "name": "An", "department": "", "days_present": 20, "leave_days": 1, "late_count": 5,
         "late_minutes": 40, "early_leave_count": 0}
    assert report_row(r)[4] == 1 and report_row(r)[-1] == "75%"
    assert report_row({**r, "days_present": 0})[-1] == "–"
