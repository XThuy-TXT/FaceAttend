"""Logic thuần của app Desktop (không phụ thuộc Tkinter/camera) -> unit test được."""
from __future__ import annotations

import time

STATUS_VI = {"ON_TIME": "Đúng giờ", "LATE": "Đi muộn", "EARLY_LEAVE": "Về sớm", "NORMAL_OUT": "Ra ca"}
KIND_VI = {"IN": "Vào ca", "OUT": "Kết thúc ca"}
KIND_CHOICES = (("Tự động", "AUTO"), ("Vào ca", "IN"), ("Kết thúc ca", "OUT"))
COLORS = {"ok": "#0f6e56", "warn": "#b86e00", "err": "#b3261e", "info": "#2d5b9a"}


class Throttle:
    """Chỉ cho gửi ảnh nhận diện mỗi `interval` giây và khi không có request đang chạy."""

    def __init__(self, interval: float = 1.5, clock=time.monotonic):
        self.interval, self.clock = interval, clock
        self._last = -1e9
        self.busy = False

    def ready(self) -> bool:
        return not self.busy and (self.clock() - self._last) >= self.interval

    def start(self):
        self.busy = True
        self._last = self.clock()

    def done(self, wait: float | None = None):
        """Kết thúc lượt. `wait` = số giây tới lượt sau, tính từ lúc này (bỏ trống: theo interval từ lúc bắt đầu)."""
        self.busy = False
        if wait is not None:
            self._last = self.clock() - self.interval + wait


def server_outdated(health: dict) -> bool:
    """Server bản cũ không có API quét mặt khi chấm công và khi đăng ký."""
    return int(health.get("liveness_api") or 0) < 3


TURN_SECONDS = 3.5      # thời gian tối đa chờ người dùng quay đầu
TURN_INTERVAL = 0.2     # khoảng cách giữa hai ảnh gửi đi trong lúc quay đầu


def live_scan(api, cam, alive, guide, device_id: str = "desktop-kiosk", sleep=time.sleep, clock=time.monotonic):
    """Một lượt quét mặt người thật: căn mặt rồi quay đầu, dùng chung cho chấm công và đăng ký.

    Trả (ảnh nhìn thẳng, challenge_id), hoặc None nếu mặt chưa vào khung hay lượt quét bị huỷ.
    `alive()` = False thì dừng. `guide(chữ, màu, trạng thái khung hoặc None)` cập nhật hướng dẫn.
    """
    probe = cam.jpeg()
    if not probe:
        return None
    fc = api.liveness_frame_check(probe, device_id)
    framing = fc.get("framing") or {}
    if not fc.get("has_face") or not framing.get("ok"):
        hints = framing.get("hints") or ["Đưa khuôn mặt vào chính giữa khung oval"]
        guide("Bước 1/2: " + hints[0], "#fcd34d", "align")
        return None
    jpg_front = cam.jpeg() or probe
    ch = api.liveness_challenge()
    guide(f"Bước 2/2: {ch['instruction']}", "#93c5fd", "challenge")
    # Chụp liên tục trong lúc người dùng quay đầu, xong ngay khi server báo đạt
    front, deadline = jpg_front, clock() + TURN_SECONDS
    while clock() < deadline:
        sleep(TURN_INTERVAL)
        jpg = cam.jpeg()
        if not alive() or not jpg:
            return None
        r = api.liveness_action_check(ch["challenge_id"], jpg, front)
        front = None
        if r["state"] != "continue":
            break
        if r.get("hint"):
            guide(f"Bước 2/2: {r['hint']}", "#93c5fd", None)
    return (jpg_front, ch["challenge_id"]) if alive() else None


OUTDATED_MSG = ("Server đang chạy là bản cũ nên không quét mặt được. "
                "Hãy đóng cửa sổ server cũ rồi chạy run_server.bat trong thư mục mới.")


def attendance_refused(res: dict | None) -> bool:
    """Nhận ra mặt nhưng lượt chấm công không được ghi."""
    a = (res or {}).get("attendance")
    return bool(a) and not a.get("recorded")


def keep_last_result(last: dict | None, res: dict | None, kind: str, now: float) -> bool:
    """Vừa ghi công xong, camera quét tiếp cùng người: giữ thông báo đã ghi. last = {"id", "until"}."""
    if not last or now >= last["until"] or kind != "AUTO":
        return False
    if not res or not res.get("recognized"):
        return True
    return res["employee"].get("id") == last["id"] and bool((res.get("attendance") or {}).get("duplicate"))


def format_result(res: dict | None) -> tuple[str, str]:
    """Trả (thông điệp, tông màu) để hiển thị trên kiosk."""
    if not res:
        return "Lỗi kết nối server", "err"
    reason = res.get("reason")
    if reason == "no_face":
        return "Không thấy khuôn mặt", "warn"
    if reason == "spoof_suspected":
        return "Từ chối: phát hiện nghi vấn giả mạo (ảnh/màn hình)", "err"
    if reason == "cooldown_spoof":
        return f"Tạm khoá {res.get('retry_after', 5)}s do nghi vấn giả mạo liên tiếp", "err"
    if reason == "liveness_failed":
        hint = ((res.get("liveness") or {}).get("active") or {}).get("hint")
        if hint:
            return f"Xác thực người thật chưa đạt – {hint}", "err"
        return "Xác thực người thật chưa đạt – hãy quay nhẹ đầu theo hướng dẫn", "err"
    if reason == "challenge_expired":
        return "Hết giờ thử thách xác thực – đang lấy thử thách mới", "warn"
    if reason == "duplicate_face":
        return "Gương mặt này đang trùng ở nhiều nhân viên – hãy báo quản trị viên", "err"
    if res.get("not_you"):
        return "Khuôn mặt không khớp tài khoản", "err"
    if not res.get("recognized"):
        return f"Không nhận ra – điểm {res.get('score', 0):.2f}", "err"
    name = res["employee"]["name"]
    a = res.get("attendance") or {}
    if not a:
        return f"{name} (điểm {res['score']:.2f})", "ok"
    ar = a.get("reason")
    if ar == "in_cooldown_20m":
        return f"{name} – đã chấm vào ca, khóa chống trùng còn {a.get('remaining_min', 20)} phút", "info"
    if ar == "already_checked_in":
        return f"{name} – đã vào ca lúc {(a.get('ts') or 'T')[11:16]}, muốn về hãy chọn \"Kết thúc ca\"", "warn"
    if ar == "not_checked_in":
        return f"{name} – chưa chấm vào ca nên chưa thể kết thúc ca", "warn"
    if ar == "too_early_out":
        return f"{name} – đang trong ca, hết ca lúc {a.get('shift_end', '–')}. Muốn về sớm hãy chọn \"Kết thúc ca\"", "warn"
    if ar == "already_checked_out":
        return f"{name} – đã kết thúc ca này rồi", "info"
    if ar == "outside_shift_window":
        return f"{name} – từ chối: ngoài giờ ca làm", "err"
    t = (a.get("ts") or "T")[11:16]
    if a.get("duplicate"):
        return f"{name} – đã chấm lúc {t}", "info"
    st = a.get("status", "")
    tone = "warn" if st in ("LATE", "EARLY_LEAVE") else "ok"
    extra = f" {a['minutes_off']} phút" if a.get("minutes_off") else ""
    detail = "" if st == "NORMAL_OUT" else f" · {STATUS_VI.get(st, st)}{extra}"
    return f"{name} – {KIND_VI.get(a.get('kind'), '')} {t}{detail}", tone


GUIDE_COLORS = {
    "idle": (226, 232, 240),
    "align": (245, 158, 11),
    "challenge": (59, 130, 246),
    "ok": (16, 185, 129),
    "spoof": (239, 68, 68),
}


def draw_face_guide_pil(pil_img, state: str = "align"):
    """Vẽ lớp phủ khung oval định vị khuôn mặt và 4 góc lên ảnh PIL RGB."""
    from PIL import Image, ImageDraw

    w, h = pil_img.size
    if w < 40 or h < 40:
        return pil_img
    base = pil_img.convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (2, 6, 23, 115))
    mask_draw = ImageDraw.Draw(overlay)
    rx, ry = int(w * 0.23), int(h * 0.36)
    cx, cy = w // 2, int(h * 0.48)
    box = (cx - rx, cy - ry, cx + rx, cy + ry)
    mask_draw.ellipse(box, fill=(0, 0, 0, 0))
    composed = Image.alpha_composite(base, overlay)

    draw = ImageDraw.Draw(composed)
    rgb = GUIDE_COLORS.get(state, GUIDE_COLORS["align"])
    draw.ellipse(box, outline=(*rgb, 235), width=3)
    # 4 góc định vị
    cl = max(14, min(w, h) // 16)
    x0, y0, x1, y1 = box[0] - 10, box[1] - 10, box[2] + 10, box[3] + 10
    for pts in (
        [(x0, y0 + cl), (x0, y0), (x0 + cl, y0)],
        [(x1 - cl, y0), (x1, y0), (x1, y0 + cl)],
        [(x0, y1 - cl), (x0, y1), (x0 + cl, y1)],
        [(x1 - cl, y1), (x1, y1), (x1 - cl, y1)],
    ):
        draw.line(pts, fill=(*rgb, 255), width=3)
    return composed.convert("RGB")


def employee_row(e: dict) -> tuple:
    return (e["code"], e["name"], e.get("department", ""), e.get("position", ""),
            e.get("faces", 0), "Đang làm" if e.get("active", 1) else "Nghỉ")


def validate_employee(data: dict) -> dict:
    errs = {}
    if not data.get("code", "").strip():
        errs["code"] = "Bắt buộc"
    if not data.get("name", "").strip():
        errs["name"] = "Bắt buộc"
    email = data.get("email", "")
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        errs["email"] = "Email sai"
    return errs


def scale_to_fit(w: int, h: int, max_w: int, max_h: int) -> tuple[int, int]:
    if w <= 0 or h <= 0:
        return max_w, max_h
    r = min(max_w / w, max_h / h)
    return max(1, int(w * r)), max(1, int(h * r))


# ===================== v2: quản lý nhân viên =====================
LEAVE_VI = {"ANNUAL": "Phép năm", "SICK": "Ốm", "PERSONAL": "Việc riêng", "UNPAID": "Không lương"}
LEAVE_STATUS_VI = {"PENDING": "Chờ duyệt", "APPROVED": "Đã duyệt", "REJECTED": "Từ chối", "CANCELLED": "Đã huỷ"}
ACCESS_VI = {"GRANTED": "Mở cửa", "DENIED": "Từ chối", "NEED_PIN": "Chờ PIN", "NEED_FACE": "Chờ mặt", "FORCED": "CẠY CỬA",
             "PENDING": "Đang gửi lệnh", "FAILED": "Lệnh thất bại"}
DESKTOP_ROLES = ("ADMIN",)


def money(n) -> str:
    """12500000 -> '12.500.000'"""
    v = int(round(float(n or 0)))
    return ("-" if v < 0 else "") + f"{abs(v):,}".replace(",", ".")


def leave_row(l: dict) -> tuple:
    return (l["code"], l["name"], LEAVE_VI.get(l["type"], l["type"]), l["day_from"], l["day_to"],
            l["days"], l.get("reason", ""), LEAVE_STATUS_VI.get(l["status"], l["status"]))


def payroll_row(p: dict) -> tuple:
    return (p["code"], p["name"], p["days_present"], p["paid_leave"], p["absent"], p["late_minutes"],
            money(p["base_salary"]), money(p["allowance"]), money(-p["late_penalty"]), money(p["net_salary"]))


def access_row(a: dict) -> tuple:
    return (a["ts"].replace("T", " "), a.get("zone") or a.get("device_id", ""), a.get("name") or "?",
            a.get("uid", ""), a.get("method", ""), ACCESS_VI.get(a["result"], a["result"]), a.get("reason", ""))


DEVICE_KIND_VI = {"station": "Trạm cửa", "camera": "Camera", "other": "Khác"}
DOOR_VI = {"OPEN": "Đang mở", "CLOSED": "Đóng"}
RELAY_VI = {"OPEN": "Đang nhả khoá", "CLOSED": "Đang khoá"}


def device_row(d: dict) -> tuple:
    seen = (d.get("last_seen") or "").replace("T", " ") or "Chưa từng kết nối"
    station = d.get("kind") == "station"
    return (d["id"], DEVICE_KIND_VI.get(d.get("kind"), "Khác"), d.get("zone") or "–",
            "Đang kết nối" if d.get("online") else "Mất kết nối",
            DOOR_VI.get(d.get("door"), "Chưa rõ") if station else "–",
            RELAY_VI.get(d.get("relay"), "Chưa rõ") if station else "–", seen)


def open_result(cmd: dict) -> tuple[str, str]:
    """(thông điệp, tông màu) cho lệnh mở cửa. Chỉ báo đã mở khi trạm xác nhận."""
    if cmd.get("status") == "DONE":
        return f"{cmd['zone']}: đã mở cửa, tự khoá lại sau {cmd['unlock_ms'] // 1000} giây", "ok"
    return f"{cmd['zone']}: chưa xác nhận mở được. {cmd.get('message', '')}", "err"


def login_error(user: dict | None) -> str:
    """Hệ thống chỉ dành cho tài khoản Quản trị viên."""
    if not user:
        return "Chưa đăng nhập"
    if user.get("role") not in DESKTOP_ROLES:
        return "Hệ thống chỉ dành cho tài khoản Quản trị viên."
    return ""
