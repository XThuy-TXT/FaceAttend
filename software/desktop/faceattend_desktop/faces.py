"""Cửa sổ khuôn mặt của một nhân viên: quét mặt để đăng ký, xem và xoá từng ảnh đã đăng ký."""
from __future__ import annotations

import io
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
from PIL import Image, ImageTk

from .client import ApiError
from .logic import COLORS, draw_face_guide_pil, live_scan, scale_to_fit

VIDEO_W, VIDEO_H = 480, 360
THUMB = 110
ALIGN_WAIT = 0.4  # chờ trước khi kiểm tra lại vị trí khuôn mặt


class FaceDialog(tk.Toplevel):
    def __init__(self, app, emp: dict, auto_scan: bool = False):
        super().__init__(app)
        self.app, self.api, self.cam, self.emp = app, app.api, app.cam, emp
        self.scan_id = 0        # tăng khi huỷ hoặc đóng, để bỏ kết quả của lượt quét đã cũ
        self.scanning = False
        self.closed = False
        self.guide_state = "idle"
        self.own_cam = not app.cam_on  # camera do cửa sổ này bật thì đóng cửa sổ sẽ tắt
        app.face_dialog = self
        app.cam_epoch += 1      # bỏ lượt chấm công đang quét dở ở kiosk

        self.title(f"Khuôn mặt: {emp['code']} – {emp['name']}")
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self.grab_set()
        self.load_faces()
        self._tick()
        if auto_scan:
            self.toggle_scan()

    def _build(self):
        left = ttk.Frame(self, padding=12)
        left.pack(side="left", fill="y")
        box = tk.Frame(left, bg="#020617", width=VIDEO_W, height=VIDEO_H)
        box.pack()
        box.pack_propagate(False)
        self.video = tk.Label(box, bg="#020617", fg="#94a3b8", text="Bấm Quét mặt để bật camera", font=("Segoe UI", 12))
        self.video.pack(fill="both", expand=True)
        self.guide_lbl = tk.Label(left, bg="#0f172a", fg="#f8fafc", font=("Segoe UI", 11, "bold"), pady=8,
                                  wraplength=VIDEO_W - 20, text="Nhìn thẳng, giữ mặt trong khung, rồi quay nhẹ đầu theo hướng dẫn")
        self.guide_lbl.pack(fill="x", pady=(4, 0))
        bar = ttk.Frame(left)
        bar.pack(fill="x", pady=8)
        self.btn_scan = ttk.Button(bar, text="Quét mặt", style="Accent.TButton", command=self.toggle_scan)
        self.btn_scan.pack(side="left")
        ttk.Button(bar, text="Đóng", command=self.close).pack(side="right")

        right = ttk.Frame(self, padding=(0, 12, 12, 12))
        right.pack(side="right", fill="both", expand=True)
        self.count_lbl = ttk.Label(right, text="Ảnh đã đăng ký", font=("Segoe UI", 11, "bold"))
        self.count_lbl.pack(anchor="w", pady=(0, 6))
        self.canvas = tk.Canvas(right, width=320, height=VIDEO_H, highlightthickness=0)
        sb = ttk.Scrollbar(right, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.list = ttk.Frame(self.canvas)
        self.canvas.create_window((0, 0), window=self.list, anchor="nw")
        self.list.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))

    def _bg(self, fn, on_ok, on_err):
        """Như app.run_bg, nhưng bỏ kết quả nếu cửa sổ đã đóng."""
        def deliver(cb, value):
            if not self.closed:
                cb(value)

        def work():
            try:
                res, cb = fn(), on_ok
            except Exception as e:  # noqa: BLE001
                res, cb = e, on_err
            self.app.after(0, lambda: deliver(cb, res))
        threading.Thread(target=work, daemon=True).start()

    def _say(self, text: str, color: str = "#f8fafc", state: str | None = None):
        if state:
            self.guide_state = state
        self.guide_lbl.config(text=text, fg=color)

    def _error(self, e):
        self._say(e.detail if isinstance(e, ApiError) else str(e), "#fca5a5", "spoof")

    # ------------------------------------------------------------ quét mặt
    def toggle_scan(self):
        if self.scanning:
            self._stop_scan()
            self._say("Đã dừng quét", state="idle")
            return
        if not self.cam.running and not self.cam.start():
            self._say("Không mở được webcam. Kiểm tra quyền camera.", "#fca5a5")
            return
        self.scanning = True
        self.scan_id += 1
        sid = self.scan_id
        self.btn_scan.config(text="Dừng quét")
        self._say("Bước 1/2: Đưa khuôn mặt vào chính giữa khung oval", "#fcd34d", "align")

        def alive():
            return sid == self.scan_id

        def guide(text, color, state):
            self.app.after(0, lambda: self._say(text, color, state) if alive() else None)

        def work():
            while alive():
                scan = live_scan(self.api, self.cam, alive, guide, device_id="desktop-enroll")
                if scan:
                    return self.api.enroll_face(self.emp["id"], scan[1])
                time.sleep(ALIGN_WAIT)
            return None

        def ok(r):
            if r is None or not alive():
                return
            self._stop_scan()
            q = r["quality"]
            self._say(f"Đã đăng ký ảnh thứ {r['faces']}" + (
                "" if q["ok"] else ". Ảnh hơi tối hoặc mặt hơi xa, nên xoá và quét lại"),
                "#6ee7b7" if q["ok"] else "#fcd34d", "ok")
            self.load_faces()
            self.app.load_employees()

        def err(e):
            if alive():
                self._stop_scan()
                self._error(e)
        self._bg(work, ok, err)

    def _stop_scan(self):
        self.scan_id += 1
        self.scanning = False
        self.btn_scan.config(text="Quét mặt")

    def _tick(self):
        if self.closed:
            return
        try:
            fr = self.cam.frame()
            if fr is not None:
                nw, nh = scale_to_fit(fr.shape[1], fr.shape[0], VIDEO_W, VIDEO_H)
                img = Image.fromarray(cv2.cvtColor(cv2.flip(fr, 1), cv2.COLOR_BGR2RGB)).resize((nw, nh))
                self._photo = ImageTk.PhotoImage(draw_face_guide_pil(img, self.guide_state))
                self.video.config(image=self._photo, text="")
        finally:
            self.after(40, self._tick)

    # ------------------------------------------------------- ảnh đã đăng ký
    def load_faces(self):
        def fetch():
            faces = self.api.list_faces(self.emp["id"])
            return [(f, self.api.face_photo(self.emp["id"], f["id"]) if f["has_photo"] else None) for f in faces]
        self._bg(fetch, self._show_faces, self._error)

    def _show_faces(self, items):
        for w in self.list.winfo_children():
            w.destroy()
        self._thumbs = []  # Tkinter không tự giữ ảnh
        self.count_lbl.config(text=f"Ảnh đã đăng ký ({len(items)})")
        if not items:
            ttk.Label(self.list, text="Chưa có ảnh nào.\nNhân viên cần quét mặt thì mới chấm công\nbằng khuôn mặt được.",
                      foreground=COLORS["warn"]).pack(anchor="w")
        for n, (face, jpg) in enumerate(items, 1):
            row = ttk.Frame(self.list)
            row.pack(fill="x", pady=(0, 10))
            box = tk.Frame(row, width=THUMB, height=THUMB, bg="#e2e8f0")
            box.pack(side="left")
            box.pack_propagate(False)
            pic = tk.Label(box, bg="#e2e8f0", fg="#475569", text="Không có ảnh\n(đăng ký\nbản cũ)")
            if jpg:
                im = Image.open(io.BytesIO(jpg))
                im.thumbnail((THUMB, THUMB))
                ph = ImageTk.PhotoImage(im)
                self._thumbs.append(ph)
                pic.config(image=ph, text="", cursor="hand2")
                pic.bind("<Button-1>", lambda _, j=jpg, i=n: self._zoom(j, i))
            pic.pack(fill="both", expand=True)
            info = ttk.Frame(row)
            info.pack(side="left", padx=10)
            ttk.Label(info, text=f"Ảnh {n}", font=("Segoe UI", 10, "bold")).pack(anchor="w")
            ttk.Label(info, text=face["created_at"].replace("T", " ")).pack(anchor="w", pady=(0, 6))
            ttk.Button(info, text="Xoá ảnh này", command=lambda f=face, i=n: self.delete_face(f, i)).pack(anchor="w")

    def _zoom(self, jpg: bytes, n: int):
        top = tk.Toplevel(self)
        top.title(f"{self.emp['name']} – ảnh {n}")
        top.transient(self)
        top.photo = ImageTk.PhotoImage(Image.open(io.BytesIO(jpg)))
        tk.Label(top, image=top.photo, bd=0).pack()
        top.bind("<Escape>", lambda _: top.destroy())
        top.bind("<Destroy>", lambda e: None if self.closed or e.widget is not top else self.grab_set())
        top.grab_set()

    def delete_face(self, face: dict, n: int):
        if not messagebox.askyesno("Xoá ảnh", f"Xoá ảnh {n} của {self.emp['name']}? Không khôi phục lại được.", parent=self):
            return

        def ok(r):
            self._say("Đã xoá ảnh" if r["faces"] else "Đã xoá ảnh cuối cùng, hãy quét lại để chấm công được",
                      "#6ee7b7" if r["faces"] else "#fcd34d")
            self.load_faces()
            self.app.load_employees()
        self._bg(lambda: self.api.delete_face(self.emp["id"], face["id"]), ok,
                 lambda e: (self._error(e), self.load_faces()))

    def close(self):
        self.closed = True
        self.scan_id += 1
        if self.own_cam:
            self.cam.stop()
        self.app.face_dialog = None
        self.destroy()
