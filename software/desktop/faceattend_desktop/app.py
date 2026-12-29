"""Ứng dụng Desktop FaceAttend-IoT (Tkinter + OpenCV).

Chức năng: Kiosk chấm công bằng webcam · Quản lý nhân viên · Quét mặt đăng ký, xem và xoá ảnh mặt ·
Gán thẻ RFID, đặt lại mật khẩu App · Bảng chấm công theo ca & xuất CSV · Báo cáo tháng · Nhật ký ra vào · Mở cửa từ xa.
Chạy: python -m faceattend_desktop.app [--server http://127.0.0.1:8000] [--camera 0]
Bản đóng gói cho Windows: scripts/win/build_desktop_exe.bat
"""
from __future__ import annotations

import argparse
import threading
import time
import tkinter as tk
from datetime import date, timedelta
from tkinter import filedialog, messagebox, simpledialog, ttk

import cv2
from PIL import Image, ImageTk

from .camera import Camera
from .client import ApiClient, ApiError
from .faces import FaceDialog
from .logic import OUTDATED_MSG, device_row, open_result, server_outdated
from .logic import (COLORS, EMP_LABELS, KIND_CHOICES, STATUS_FILTERS, Throttle, access_row, account_label,
                    attendance_refused, draw_face_guide_pil, employee_row, format_result, keep_last_result, live_scan,
                    login_error, normalize_uid, overview_row, overview_summary, overview_tag, report_row, scale_to_fit,
                    validate_employee)
from .settings import load_config, normalize_server, save_config

BRAND = "#0f172a"
ACCENT = "#0f766e"
VERSION = "29/12/2026"
ALIGN_WAIT = 0.4        # chờ trước khi kiểm tra lại vị trí khuôn mặt
RESULT_WAIT = 3.0       # giữ kết quả trên màn hình trước khi quét lượt sau
KEEP_RESULT = 20.0      # giữ thông báo đã ghi công khi camera quét lặp cùng người


def run_bg(root, fn, on_ok, on_err=None):
    """Chạy fn trong luồng nền, trả kết quả về luồng giao diện."""
    def work():
        try:
            res = fn()
            root.after(0, lambda: on_ok(res))
        except Exception as e:  # noqa: BLE001
            err = e  # Python xoá biến e khi ra khỏi except, trong khi lambda chạy sau đó
            root.after(0, lambda: (on_err or (lambda x: messagebox.showerror("Lỗi", str(x))))(err))
    threading.Thread(target=work, daemon=True).start()


class App(tk.Tk):
    def __init__(self, server: str, cam_index: int):
        super().__init__()
        self.title("FaceAttend-IoT · Desktop · bản " + VERSION)
        self.geometry("1180x720")
        self.minsize(900, 600)
        self.api = ApiClient(server)
        self.cam = Camera(cam_index)
        self.cam_on = False
        self.cam_epoch = 0  # tăng mỗi lần bật/tắt, để bỏ kết quả của lượt quét đã cũ
        self.throttle = Throttle(3.0)
        self.face_dialog = None  # đang mở cửa sổ khuôn mặt thì kiosk tạm dừng, tránh chấm công nhầm
        self.guide_state = "idle"
        self._style()
        self.withdraw()  # ẩn cửa sổ chính cho tới khi đăng nhập xong
        self.ticking = False
        self.kiosk_mode = False  # toàn màn hình, khoá các tab quản trị

        top = tk.Frame(self, bg=BRAND, height=48)
        top.pack(fill="x")
        tk.Label(top, text="FaceAttend-IoT", bg=BRAND, fg="white", font=("Segoe UI", 15, "bold")).pack(side="left", padx=16, pady=8)
        self.status_lbl = tk.Label(top, text="Đang kết nối…", bg=BRAND, fg="#cfe9df", font=("Segoe UI", 10))
        self.status_lbl.pack(side="right", padx=16)
        self.top_btns = tk.Frame(top, bg=BRAND)
        self.top_btns.pack(side="left", padx=8)
        ttk.Button(self.top_btns, text="Kiosk toàn màn hình (F11)", command=self.enter_kiosk).pack(side="left", padx=4)
        ttk.Button(self.top_btns, text="Cài đặt…", command=self.open_settings).pack(side="left", padx=4)
        self.bind("<F11>", lambda _: self.leave_kiosk() if self.kiosk_mode else self.enter_kiosk())
        self.bind("<Escape>", lambda _: self.leave_kiosk())

        self.nb = nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=10)
        self.tab_kiosk, self.tab_emp = ttk.Frame(nb), ttk.Frame(nb)
        self.tab_att, self.tab_rep = ttk.Frame(nb), ttk.Frame(nb)
        nb.add(self.tab_kiosk, text="  Kiosk chấm công  ")
        nb.add(self.tab_emp, text="  Nhân viên & khuôn mặt  ")
        nb.add(self.tab_att, text="  Bảng chấm công  ")
        nb.add(self.tab_rep, text="  Báo cáo tháng  ")
        self.tab_acc = ttk.Frame(nb)
        nb.add(self.tab_acc, text="  Ra vào (RFID)  ")
        self._build_kiosk()
        self._build_emp()
        self._build_att()
        self._build_rep()
        self._build_acc()
        self.tab_dev = ttk.Frame(nb)
        nb.add(self.tab_dev, text="  Thiết bị  ")
        self._build_dev()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._login_dialog()

    # ------------------------------------------------------------- đăng nhập
    def _login_dialog(self):
        d = tk.Toplevel(self)
        d.title("Đăng nhập FaceAttend-IoT")
        d.resizable(False, False)
        d.protocol("WM_DELETE_WINDOW", self._close)
        frm = ttk.Frame(d, padding=18)
        frm.pack()
        ttk.Label(frm, text="Đăng nhập Quản trị viên", font=("Segoe UI", 12, "bold")).grid(columnspan=2, pady=(0, 10))
        user, pw = tk.StringVar(value="admin"), tk.StringVar()
        ttk.Label(frm, text="Tên đăng nhập").grid(row=1, column=0, sticky="w")
        ttk.Entry(frm, textvariable=user, width=26).grid(row=1, column=1, pady=4)
        ttk.Label(frm, text="Mật khẩu").grid(row=2, column=0, sticky="w")
        e_pw = ttk.Entry(frm, textvariable=pw, width=26, show="•")
        e_pw.grid(row=2, column=1, pady=4)
        msg = ttk.Label(frm, text="Demo: admin / admin123", foreground="#6b736e")
        msg.grid(row=3, columnspan=2, pady=6)

        def ok(u):
            err = login_error(u)
            if err:
                self.api.token = ""
                msg.config(text=err, foreground=COLORS["err"])
                return
            d.destroy()
            self.deiconify()
            run_bg(self, self.api.health, self._on_health,
                   lambda e: self.status_lbl.config(text="Mất kết nối server – hãy chạy run_server"))
            if not self.ticking:  # đăng nhập lại sau khi đổi máy chủ thì vòng vẽ camera đã chạy sẵn
                self.ticking = True
                self._tick()

        def go(*_):
            msg.config(text="Đang đăng nhập…", foreground="#6b736e")
            run_bg(self, lambda: self.api.login(user.get().strip(), pw.get()), ok,
                   lambda e: msg.config(text=e.detail if isinstance(e, ApiError) else str(e), foreground=COLORS["err"]))
        ttk.Button(frm, text="Đăng nhập", style="Accent.TButton", command=go).grid(row=4, columnspan=2, sticky="ew")
        ttk.Button(frm, text="Cài đặt máy chủ…", command=lambda: self.open_settings(d)).grid(
            row=5, columnspan=2, sticky="ew", pady=(6, 0))
        e_pw.bind("<Return>", go)
        e_pw.focus_set()

    # --------------------------------------------------- cài đặt & chế độ kiosk
    def open_settings(self, parent=None):
        """Đổi địa chỉ máy chủ và camera. Lưu vào config.json để file .exe chạy không cần tham số dòng lệnh."""
        parent = parent or self
        d = tk.Toplevel(parent)
        d.title("Cài đặt")
        d.resizable(False, False)
        d.transient(parent)
        frm = ttk.Frame(d, padding=16)
        frm.pack()
        server, cam = tk.StringVar(value=self.api.base), tk.StringVar(value=str(self.cam.index))
        ttk.Label(frm, text="Địa chỉ máy chủ").grid(row=0, column=0, sticky="w", padx=(0, 10))
        ttk.Entry(frm, textvariable=server, width=34).grid(row=0, column=1, pady=4)
        ttk.Label(frm, text="Camera").grid(row=1, column=0, sticky="w")
        ttk.Spinbox(frm, textvariable=cam, from_=0, to=9, width=6).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(frm, foreground="#6b736e", justify="left", text=(
            "Máy chủ ở máy khác trong mạng: ví dụ http://192.168.1.10:8000\n"
            "Camera: 0 là webcam có sẵn, 1 là webcam USB")).grid(row=2, columnspan=2, sticky="w", pady=(2, 10))

        def save():
            if not cam.get().strip().isdigit():
                messagebox.showwarning("Cài đặt", "Camera phải là số 0, 1, 2…", parent=d)
                return
            base, idx = normalize_server(server.get()), int(cam.get())
            try:
                save_config({"server": base, "camera": idx})
            except OSError as e:
                messagebox.showwarning("Cài đặt", f"Không lưu được cấu hình, chỉ dùng cho lần chạy này.\n{e}", parent=d)
            d.destroy()
            if idx != self.cam.index:
                if self.cam_on:
                    self.toggle_cam()
                self.cam = Camera(idx)
            if base != self.api.base:
                self.api.base = base
                if self.api.token:  # phiên đăng nhập thuộc về máy chủ cũ
                    self.api.token = ""
                    if self.cam_on:
                        self.toggle_cam()
                    self.withdraw()
                    self._login_dialog()
        ttk.Button(frm, text="Lưu", style="Accent.TButton", command=save).grid(row=3, columnspan=2, sticky="ew")
        d.grab_set()

    def enter_kiosk(self):
        """Đặt tại quầy: chỉ còn tab Kiosk, toàn màn hình, tự bật camera."""
        if not self.api.token or self.kiosk_mode or self.face_dialog is not None:
            return
        self.kiosk_mode = True
        self.nb.select(self.tab_kiosk)
        for tab in self.nb.tabs():
            if tab != str(self.tab_kiosk):
                self.nb.tab(tab, state="hidden")
        self.top_btns.pack_forget()
        self.liveness_on.set(True)  # ở quầy không ai được tắt bước chống giả mạo
        self.chk_live.state(["disabled"])
        self.attributes("-fullscreen", True)
        if not self.cam_on:
            self.toggle_cam()

    def leave_kiosk(self, then=None):
        """Thoát kiosk phải nhập mật khẩu quản trị, để người chấm công không vào được phần quản lý."""
        if not self.kiosk_mode:
            return
        pw = simpledialog.askstring("Thoát chế độ kiosk", "Mật khẩu quản trị viên:", show="•", parent=self)
        if not pw:
            return

        def ok(_):
            self.kiosk_mode = False
            self.attributes("-fullscreen", False)
            for tab in self.nb.tabs():
                self.nb.tab(tab, state="normal")
            self.top_btns.pack(side="left", padx=8)
            self.chk_live.state(["!disabled"])
            if then:
                then()
        user = (self.api.user or {}).get("username", "")
        run_bg(self, lambda: ApiClient(self.api.base).login(user, pw), ok,
               lambda e: messagebox.showerror("Thoát chế độ kiosk", e.detail if isinstance(e, ApiError) else str(e)))

    def _style(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure("TNotebook.Tab", font=("Segoe UI", 10), padding=(6, 6))
        s.configure("Treeview", rowheight=26, font=("Segoe UI", 10))
        s.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        s.configure("Accent.TButton", foreground="white", background=ACCENT)
        s.map("Accent.TButton", background=[("active", "#0d5e57")])

    def _on_health(self, h):
        if server_outdated(h):
            self.result_lbl.config(text=OUTDATED_MSG, fg=COLORS["err"], bg="#fef2f2")
            messagebox.showwarning("Server bản cũ", OUTDATED_MSG)
        u = self.api.user or {}
        self.status_lbl.config(text=f"{u.get('employee_name') or u.get('username')} ({u.get('role')}) · Server v{h['version']} · "
                                    f"att_codec: {h['attcodec']} · mẫu mặt: {h['faces_loaded']} · IoT: {h['iot']}")
        self.load_employees()
        self.load_attendance()

    # ------------------------------------------------------------------ kiosk
    def _build_kiosk(self):
        f = self.tab_kiosk
        left = ttk.Frame(f)
        left.pack(side="left", fill="both", expand=True, padx=10, pady=10)
        # Thanh nút và dòng hướng dẫn xếp từ dưới lên trước, video nằm trong khung cố định:
        # nếu để ảnh tự quyết định kích thước, video lớn dần và đẩy nút "Tắt camera" ra khỏi cửa sổ.
        bar = ttk.Frame(left)
        bar.pack(side="bottom", fill="x", pady=8)
        kbar = ttk.Frame(left)
        kbar.pack(side="bottom", fill="x", pady=(8, 0))
        self.guide_lbl = tk.Label(left, text="Bật camera và đưa khuôn mặt vào chính giữa khung oval",
                                  bg="#0f172a", fg="#f8fafc", font=("Segoe UI", 11, "bold"), pady=8, wraplength=500)
        self.guide_lbl.pack(side="bottom", fill="x", pady=(4, 0))
        self.video_box = tk.Frame(left, bg="#020617")
        self.video_box.pack(fill="both", expand=True)
        self.video_box.pack_propagate(False)
        self.video_lbl = tk.Label(self.video_box, bg="#020617", bd=0, text="Camera đang tắt", fg="#94a3b8",
                                  font=("Segoe UI", 13))
        self.video_lbl.pack(fill="both", expand=True)
        ttk.Label(kbar, text="Loại chấm công:").pack(side="left", padx=(0, 8))
        self.kiosk_kind = tk.StringVar(value="AUTO")
        # Bản sao để luồng nền đọc được ngay trước khi gửi (biến Tk chỉ nên đọc ở luồng giao diện)
        self.kind_now = self.kind_sent = "AUTO"
        self.kiosk_kind.trace_add("write", lambda *_: setattr(self, "kind_now", self.kiosk_kind.get()))
        self.last_done = None  # lượt vừa ghi công: {"id", "until", "guide"}
        for text, value in KIND_CHOICES:
            ttk.Radiobutton(kbar, text=text, value=value, variable=self.kiosk_kind).pack(side="left", padx=(0, 14))
        self.btn_cam = ttk.Button(bar, text="Bật camera", style="Accent.TButton", command=self.toggle_cam)
        self.btn_cam.pack(side="left")
        self.kiosk_on = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Tự động chấm công", variable=self.kiosk_on).pack(side="left", padx=12)
        self.liveness_on = tk.BooleanVar(value=True)
        self.chk_live = ttk.Checkbutton(bar, text="Xác thực người thật (Liveness)", variable=self.liveness_on)
        self.chk_live.pack(side="left", padx=6)

        right = ttk.Frame(f, width=380)
        right.pack(side="right", fill="y", padx=10, pady=10)
        self.result_lbl = tk.Label(right, text="Bật camera và nhìn thẳng vào ống kính", wraplength=340, justify="left",
                                   font=("Segoe UI", 15, "bold"), fg=COLORS["info"], bg="#e9f0fb", padx=14, pady=14)
        self.result_lbl.pack(fill="x")
        ttk.Label(right, text="Lịch sử lượt quét", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(14, 4))
        self.log = tk.Listbox(right, height=18, font=("Segoe UI", 10), width=48)
        self.log.pack(fill="both", expand=True)

    def toggle_cam(self):
        self.cam_epoch += 1
        self.last_done = None
        if self.cam_on:
            self.cam.stop()
            self.cam_on = False
            self.guide_state = "idle"
            self.btn_cam.config(text="Bật camera")
            self.video_lbl.config(image="", text="Camera đang tắt")
            self.guide_lbl.config(text="Bật camera và đưa khuôn mặt vào chính giữa khung oval", fg="#f8fafc")
            return
        if not self.cam.start():
            messagebox.showerror("Camera", "Không mở được webcam. Kiểm tra quyền camera.")
            return
        self.cam_on = True
        self.guide_state = "align"
        self.btn_cam.config(text="Tắt camera")
        self.guide_lbl.config(text="Bước 1/2: Đưa khuôn mặt vào chính giữa khung oval", fg="#fcd34d")

    def _guide(self, epoch: int, text: str, color: str, state: str | None = None):
        """Cập nhật dòng hướng dẫn từ luồng nền; bỏ qua nếu camera đã tắt hoặc bật lại."""
        def show():
            if epoch != self.cam_epoch:
                return
            if state:
                self.guide_state = state
            self.guide_lbl.config(text=text, fg=color)
        self.after(0, show)

    def _run_recognize_cycle(self, use_liveness: bool):
        epoch = self.cam_epoch
        if not use_liveness:
            jpg = self.cam.jpeg()
            if not jpg:
                return None
            self.kind_sent = self.kind_now
            return self.api.recognize(jpg, require_liveness=False, kind=self.kind_sent)
        scan = live_scan(self.api, self.cam, lambda: epoch == self.cam_epoch,
                         lambda text, color, state: self._guide(epoch, text, color, state))
        if scan is None:
            return None
        self.kind_sent = self.kind_now  # đọc sau khi quay đầu xong, để bấm nút giữa lượt quét vẫn có tác dụng
        return self.api.recognize(scan[0], challenge_id=scan[1], require_liveness=True, kind=self.kind_sent)

    def _tick(self):
        try:
            self._draw_and_scan()
        finally:
            self.after(40, self._tick)  # lỗi ở một khung hình không được làm dừng hẳn camera

    def _draw_and_scan(self):
        if self.cam_on and self.face_dialog is None:
            fr = self.cam.frame()
            if fr is not None:
                w = max(self.video_box.winfo_width(), 320)
                h = max(self.video_box.winfo_height(), 240)
                nw, nh = scale_to_fit(fr.shape[1], fr.shape[0], w, h)
                img = Image.fromarray(cv2.cvtColor(cv2.flip(fr, 1), cv2.COLOR_BGR2RGB)).resize((nw, nh))
                img = draw_face_guide_pil(img, self.guide_state)
                self._photo = ImageTk.PhotoImage(img)
                self.video_lbl.config(image=self._photo, text="")
                if self.kiosk_on.get() and self.throttle.ready():
                    self.throttle.start()
                    use_live = self.liveness_on.get()
                    epoch = self.cam_epoch
                    run_bg(self, lambda: self._run_recognize_cycle(use_live),
                           lambda res: self._on_recognized(res, epoch), lambda e: self._on_scan_error(e, epoch))

    def _on_recognized(self, res, epoch):
        self.throttle.done(ALIGN_WAIT if res is None else RESULT_WAIT)
        if res is not None:
            self._show_result(res)
            if epoch != self.cam_epoch and not self.cam_on:  # đã tắt camera trong lúc chờ kết quả
                self.guide_state = "idle"
                self.guide_lbl.config(text="Camera đang tắt", fg="#f8fafc")

    def _on_scan_error(self, e, epoch):
        self.throttle.done(RESULT_WAIT)
        if epoch != self.cam_epoch:
            return
        old_server = isinstance(e, ApiError) and e.status in (404, 405)
        self._show_result(None, OUTDATED_MSG if old_server else str(e))

    def _show_result(self, res, err=None):
        text, tone = (err, "err") if err else format_result(res)
        if not err and keep_last_result(self.last_done, res, self.kind_sent, time.monotonic()):
            recognized = bool(res and res.get("recognized"))
            self.guide_state = "ok" if recognized else "align"
            self.guide_lbl.config(text=self.last_done["guide"] if recognized else text,
                                  fg="#6ee7b7" if recognized else "#fcd34d")
            return
        if res and res.get("recognized") and not attendance_refused(res):
            self.guide_state = "ok"
            self.guide_lbl.config(text=f"Hợp lệ: {res['employee']['name']}", fg="#6ee7b7")
        elif res and res.get("reason") in ("spoof_suspected", "liveness_failed"):
            self.guide_state = "spoof"
            self.guide_lbl.config(text=text, fg="#fca5a5")
        else:
            self.guide_state = "align"
            self.guide_lbl.config(text=text, fg="#fcd34d")
        bg = {"ok": "#ecfdf5", "warn": "#fffbeb", "err": "#fef2f2", "info": "#eff6ff"}[tone]
        self.result_lbl.config(text=text, fg=COLORS[tone], bg=bg)
        if res and (res.get("attendance") or {}).get("recorded"):
            self.last_done = {"id": res["employee"]["id"], "until": time.monotonic() + KEEP_RESULT,
                              "guide": f"Hợp lệ: {res['employee']['name']}"}
            if self.kind_now == self.kind_sent:  # vừa bấm nút khác trong lúc chờ server thì giữ lựa chọn mới
                self.kiosk_kind.set("AUTO")  # để người chấm sau không bị ghi nhầm về sớm
        if res and res.get("recognized") and not (res.get("attendance") or {}).get("duplicate"):
            self.log.insert(0, text)
            self.load_attendance()

    # ------------------------------------------------------------- nhân viên
    def _build_emp(self):
        f = self.tab_emp
        bar = ttk.Frame(f)
        bar.pack(fill="x", padx=10, pady=8)
        self.emp_q = tk.StringVar()
        ttk.Entry(bar, textvariable=self.emp_q, width=30).pack(side="left")
        ttk.Button(bar, text="Tìm", command=self.load_employees).pack(side="left", padx=6)
        ttk.Button(bar, text="Xoá", command=self.delete_employee).pack(side="right")
        ttk.Button(bar, text="Khuôn mặt: quét, xem, xoá ảnh", style="Accent.TButton",
                   command=self.open_faces).pack(side="right", padx=6)

        body = ttk.Frame(f)
        body.pack(fill="both", expand=True, padx=10)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        app_bar = ttk.Frame(left)
        app_bar.pack(side="bottom", fill="x", pady=8)
        self.acc_lbl = ttk.Label(app_bar, text="Chọn một nhân viên để xem tài khoản App")
        self.acc_lbl.pack(side="left")
        self.btn_reset_pw = ttk.Button(app_bar, text="Đặt lại mật khẩu App", command=self.reset_app_password)
        self.btn_reset_pw.pack(side="right")
        self.btn_reset_pw.state(["disabled"])
        cols = ("code", "name", "dep", "pos", "role", "card", "faces", "active")
        self.emp_tree = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        for c, t, w in zip(cols, ("Mã", "Họ tên", "Phòng ban", "Chức vụ", "Vai trò", "Thẻ RFID", "Ảnh mặt", "Trạng thái"),
                           (60, 140, 95, 110, 110, 105, 70, 95)):
            self.emp_tree.heading(c, text=t)
            self.emp_tree.column(c, width=w, minwidth=50, anchor="center" if c in ("faces", "active") else "w")
        self.emp_tree.tag_configure("off", foreground="#94a3b8")
        self.emp_tree.pack(fill="both", expand=True)
        self.emp_tree.bind("<<TreeviewSelect>>", self._emp_selected)

        form = ttk.LabelFrame(body, text="Thông tin nhân viên", padding=10)
        form.pack(side="right", fill="y", padx=(10, 0))
        self.emp_vars = {}
        for k, t in EMP_LABELS.items():
            ttk.Label(form, text=t + (" *" if k in ("code", "name") else "")).pack(anchor="w")
            v = tk.StringVar()
            ttk.Entry(form, textvariable=v, width=30).pack(fill="x", pady=(0, 6))
            self.emp_vars[k] = v
        ttk.Button(form, text="Thêm mới và quét mặt", command=lambda: self.save_employee(False)).pack(fill="x", pady=2)
        ttk.Button(form, text="Cập nhật", command=lambda: self.save_employee(True)).pack(fill="x", pady=2)
        ttk.Button(form, text="Làm trống", command=self._clear_form).pack(fill="x", pady=2)
        self.employees = {}

    def load_employees(self):
        def ok(rows):
            sel = self.emp_tree.selection()
            self.emp_tree.delete(*self.emp_tree.get_children())
            self.employees = {str(e["id"]): e for e in rows}
            for e in rows:
                row = employee_row(e)
                self.emp_tree.insert("", "end", iid=str(e["id"]), values=row, tags=() if row[-1] == "Đang làm" else ("off",))
            keep = [s for s in sel if s in self.employees]
            if keep:  # lưu xong vẫn giữ người đang chọn
                self.emp_tree.selection_set(keep)
            self._fill_emp_combo(rows)
        run_bg(self, lambda: self.api.list_employees(self.emp_q.get()), ok)

    def _selected_emp(self):
        sel = self.emp_tree.selection()
        if not sel:
            messagebox.showinfo("Chọn nhân viên", "Hãy chọn một nhân viên trong danh sách.")
            return None
        return self.employees[sel[0]]

    def _emp_selected(self, _):
        sel = self.emp_tree.selection()
        if sel:
            e = self.employees[sel[0]]
            for k, v in self.emp_vars.items():
                v.set(e.get(k) or "")
        self.acc_lbl.config(text=account_label(e) if sel else "Chọn một nhân viên để xem tài khoản App")
        self.btn_reset_pw.state(["!disabled"] if sel and e.get("username") else ["disabled"])

    def reset_app_password(self):
        e = self._selected_emp()
        if e and messagebox.askyesno("Đặt lại mật khẩu App",
                                     f"Đặt lại mật khẩu App của {e['name']} ({e['username']})? Mật khẩu đang dùng sẽ mất."):
            run_bg(self, lambda: self.api.reset_app_password(e["id"]),
                   lambda pw: messagebox.showinfo("Đặt lại mật khẩu App", f"{e['username']}: mật khẩu App mới là {pw}"))

    def _clear_form(self):
        for v in self.emp_vars.values():
            v.set("")
        self.emp_tree.selection_remove(self.emp_tree.selection())

    def save_employee(self, update: bool):
        data = {k: v.get().strip() for k, v in self.emp_vars.items()}
        errs = validate_employee(data)
        if errs:
            messagebox.showwarning("Kiểm tra lại thông tin", "\n".join(f"{EMP_LABELS[k]}: {m}" for k, m in errs.items()))
            return
        data["rfid_uid"] = normalize_uid(data["rfid_uid"])
        if update:
            e = self._selected_emp()
            if not e:
                return
            fn = lambda: self.api.update_employee(e["id"], data)  # noqa: E731
        else:
            fn = lambda: self.api.create_employee(data)  # noqa: E731

        def ok(emp):
            if not update:  # đừng chọn lại người cũ rồi đè lên biểu mẫu vừa nhập
                self.emp_tree.selection_remove(self.emp_tree.selection())
            self.load_employees()
            if update:
                messagebox.showinfo("OK", "Đã lưu nhân viên")
            else:
                FaceDialog(self, emp, auto_scan=True)  # nhân viên mới phải quét mặt để đăng ký
        run_bg(self, fn, ok)

    def delete_employee(self):
        e = self._selected_emp()
        if e and messagebox.askyesno("Xác nhận", f"Xoá {e['name']} và toàn bộ dữ liệu chấm công?"):
            run_bg(self, lambda: self.api.delete_employee(e["id"]), lambda _: (self._clear_form(), self.load_employees()))

    def open_faces(self):
        emp = self._selected_emp()
        if emp:
            FaceDialog(self, emp)

    # ----------------------------------------------------------- chấm công
    def _build_att(self):
        f = self.tab_att
        bar = ttk.Frame(f)
        bar.pack(fill="x", padx=10, pady=8)
        self.att_from = tk.StringVar(value=(date.today() - timedelta(days=14)).isoformat())
        self.att_to = tk.StringVar(value=date.today().isoformat())
        ttk.Label(bar, text="Từ").pack(side="left")
        ttk.Entry(bar, textvariable=self.att_from, width=12).pack(side="left", padx=4)
        ttk.Label(bar, text="Đến").pack(side="left")
        ttk.Entry(bar, textvariable=self.att_to, width=12).pack(side="left", padx=4)
        self.att_emp = ttk.Combobox(bar, width=28, state="readonly")
        self.att_emp.pack(side="left", padx=6)
        self.att_status = ttk.Combobox(bar, width=18, state="readonly", values=[t for t, _ in STATUS_FILTERS])
        self.att_status.current(0)
        self.att_status.pack(side="left", padx=(0, 6))
        for box in (self.att_emp, self.att_status):
            box.bind("<<ComboboxSelected>>", lambda _: self.load_attendance())
        ttk.Button(bar, text="Lọc", command=self.load_attendance).pack(side="left")
        ttk.Button(bar, text="Xuất CSV…", command=self.export_csv).pack(side="right")
        self.att_sum = ttk.Label(f, text="")
        self.att_sum.pack(anchor="w", padx=10, pady=(0, 6))
        self.att_tree = self._tree(f, ("day", "code", "name", "dep", "shift", "in", "out", "hours", "status"),
                                   ("Ngày", "Mã", "Họ tên", "Phòng ban", "Ca làm", "Vào ca", "Kết thúc ca", "Số giờ", "Trạng thái"),
                                   (90, 60, 150, 100, 100, 110, 110, 60, 240))
        for tag in ("warn", "err", "info"):
            self.att_tree.tag_configure(tag, foreground=COLORS[tag])
        self._emp_ids = [None]

    def _fill_emp_combo(self, rows):
        self._emp_ids = [None] + [e["id"] for e in rows]
        self.att_emp["values"] = ["Tất cả nhân viên"] + [f"{e['code']} – {e['name']}" for e in rows]
        if not self.att_emp.get():
            self.att_emp.current(0)

    def load_attendance(self):
        idx = self.att_emp.current() if self.att_emp.get() else 0
        emp_id = self._emp_ids[idx] if 0 <= idx < len(self._emp_ids) else None

        def ok(rows):
            self.att_tree.delete(*self.att_tree.get_children())
            for g in rows:
                self.att_tree.insert("", "end", values=overview_row(g), tags=(overview_tag(g),))
            self.att_sum.config(text=overview_summary(rows))
        status = STATUS_FILTERS[max(0, self.att_status.current())][1]
        d1, d2 = self.att_from.get().strip(), self.att_to.get().strip()
        run_bg(self, lambda: self.api.attendance_overview(d1, d2, emp_id, status), ok)

    def export_csv(self):
        p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="chamcong.csv",
                                         filetypes=[("CSV (Excel)", "*.csv")])
        if not p:
            return

        def ok(text):
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            messagebox.showinfo("Xuất CSV", f"Đã lưu {p}")
        run_bg(self, lambda: self.api.export_csv(self.att_from.get(), self.att_to.get()), ok)

    # ------------------------------------------------------------- báo cáo
    def _build_rep(self):
        f = self.tab_rep
        bar = ttk.Frame(f)
        bar.pack(fill="x", padx=10, pady=8)
        self.rep_month = tk.StringVar(value=date.today().strftime("%Y-%m"))
        ttk.Label(bar, text="Tháng (YYYY-MM)").pack(side="left")
        ttk.Entry(bar, textvariable=self.rep_month, width=10).pack(side="left", padx=6)
        ttk.Button(bar, text="Xem báo cáo", command=self.load_report).pack(side="left")
        self.rep_tree = self._tree(f, ("code", "name", "dep", "days", "leave", "late", "latemin", "early", "rate"),
                                   ("Mã", "Họ tên", "Phòng ban", "Ngày công", "Nghỉ phép", "Lần muộn", "Phút muộn", "Về sớm", "Đúng giờ"),
                                   (80, 180, 130, 90, 90, 90, 90, 90, 90))

    def load_report(self):
        def ok(rows):
            self.rep_tree.delete(*self.rep_tree.get_children())
            for r in rows:
                self.rep_tree.insert("", "end", values=report_row(r))
        run_bg(self, lambda: self.api.monthly(self.rep_month.get()), ok)

    # ------------------------------------------------------- v2: bảng tiện ích
    def _tree(self, parent, cols, titles, widths):
        t = ttk.Treeview(parent, columns=cols, show="headings")
        for c, ti, w in zip(cols, titles, widths):
            t.heading(c, text=ti)
            t.column(c, width=w)
        t.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        return t

    def _build_acc(self):
        bar = ttk.Frame(self.tab_acc)
        bar.pack(fill="x", padx=10, pady=8)
        ttk.Label(bar, text="Nhật ký ở cửa: quẹt thẻ, mở từ xa, cảm biến cửa (tự làm mới 5 giây)").pack(side="left")
        self.acc_tree = self._tree(self.tab_acc, ("t", "z", "n", "u", "m", "r", "why"),
                                   ("Thời gian", "Khu vực", "Nhân viên", "Thẻ", "Xác thực", "Kết quả", "Lý do"),
                                   (150, 120, 170, 110, 120, 90, 260))
        self.acc_tree.tag_configure("bad", foreground=COLORS["err"])
        self.after(2000, self._acc_poll)

    def _acc_poll(self):
        if self.api.token:
            def ok(rows):
                self.acc_tree.delete(*self.acc_tree.get_children())
                for r in rows:
                    self.acc_tree.insert("", "end", values=access_row(r),
                                         tags=("bad",) if r["result"] in ("DENIED", "FORCED", "FAILED") else ())
            run_bg(self, lambda: self.api.access_logs(100), ok, lambda e: None)
        self.after(5000, self._acc_poll)

    # ------------------------------------------- thiết bị & mở cửa từ xa
    def _build_dev(self):
        bar = ttk.Frame(self.tab_dev)
        bar.pack(fill="x", padx=10, pady=8)
        self.btn_open = ttk.Button(bar, text="Mở cửa từ xa", style="Accent.TButton", command=self.open_door)
        self.btn_open.pack(side="left")
        ttk.Label(bar, text="Lý do (ghi vào nhật ký)").pack(side="left", padx=(14, 4))
        self.open_reason = tk.StringVar()
        ttk.Entry(bar, textvariable=self.open_reason, width=36).pack(side="left")
        ttk.Button(bar, text="Làm mới", command=self.load_devices).pack(side="right")
        self.dev_msg = tk.Label(self.tab_dev, text="Chọn một trạm cửa rồi bấm Mở cửa từ xa", anchor="w",
                                fg=COLORS["info"], font=("Segoe UI", 11, "bold"))
        self.dev_msg.pack(fill="x", padx=10, pady=(0, 6))
        self.dev_tree = self._tree(self.tab_dev, ("id", "k", "z", "on", "door", "lock", "seen"),
                                   ("Thiết bị", "Loại", "Khu vực", "Kết nối", "Cửa", "Khoá", "Liên lạc cuối"),
                                   (140, 100, 150, 120, 100, 130, 170))
        self.dev_tree.tag_configure("off", foreground=COLORS["err"])
        self.devices = {}
        self.after(2000, self._dev_poll)

    def load_devices(self, quiet=False):
        def ok(rows):
            sel = self.dev_tree.selection()
            self.dev_tree.delete(*self.dev_tree.get_children())
            self.devices = {d["id"]: d for d in rows}
            for d in sorted(rows, key=lambda x: x["kind"] != "station"):  # trạm cửa lên đầu
                self.dev_tree.insert("", "end", iid=d["id"], values=device_row(d), tags=() if d["online"] else ("off",))
            keep = [s for s in sel if s in self.devices]  # làm mới không được làm mất dòng đang chọn
            if keep:
                self.dev_tree.selection_set(keep)
        run_bg(self, self.api.devices, ok, (lambda e: None) if quiet else None)

    def _dev_poll(self):
        if self.api.token:
            self.load_devices(quiet=True)
        self.after(3000, self._dev_poll)

    def open_door(self):
        sel = self.dev_tree.selection()
        d = self.devices.get(sel[0]) if sel else None
        if not d or not d.get("zone_id"):
            messagebox.showinfo("Mở cửa từ xa", "Hãy chọn một trạm cửa trong danh sách.")
            return
        warn = "" if d["online"] else "\n\nTrạm đang mất kết nối nên lệnh có thể không tới nơi."
        if not messagebox.askyesno("Mở cửa từ xa", f"Mở {d['zone']} ({d['id']})?{warn}"):
            return
        self.btn_open.state(["disabled"])
        self.dev_msg.config(text=f"{d['zone']}: đang gửi lệnh, chờ trạm xác nhận…", fg=COLORS["info"])

        def show(text, tone):
            self.btn_open.state(["!disabled"])
            self.dev_msg.config(text=text, fg=COLORS[tone])
            self.load_devices(quiet=True)

        def ok(cmd):
            if cmd["status"] == "DONE":
                self.open_reason.set("")
            show(*open_result(cmd))
        reason = self.open_reason.get().strip()
        run_bg(self, lambda: self.api.open_door_wait(d["zone_id"], reason), ok,
               lambda e: show(e.detail if isinstance(e, ApiError) else str(e), "err"))

    def _close(self):
        if self.kiosk_mode:  # bấm Alt+F4 ở quầy cũng phải có mật khẩu
            self.leave_kiosk(then=self._close)
            return
        self.cam.stop()
        self.destroy()


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description="FaceAttend-IoT Desktop")
    ap.add_argument("--server", default=cfg["server"], help="bỏ trống thì lấy ở màn hình Cài đặt")
    ap.add_argument("--camera", type=int, default=cfg["camera"])
    ap.add_argument("--self-test", action="store_true", help="dựng giao diện rồi thoát, để kiểm tra file .exe sau khi đóng gói")
    a = ap.parse_args()
    app = App(normalize_server(a.server), a.camera)
    if a.self_test:
        app.update()
        app.destroy()
        return
    app.mainloop()


if __name__ == "__main__":
    main()
