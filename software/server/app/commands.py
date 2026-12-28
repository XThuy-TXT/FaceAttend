"""Mở cửa từ xa và trạng thái thiết bị.

Đường đi của lệnh (server không nối thẳng tới trạm, trạm chỉ nói MQTT qua scripts/wokwi_bridge.py):
  Desktop/App -> POST /api/access/open            tạo lệnh PENDING, ghi access_logs (method REMOTE)
  bridge      -> POST /api/commands/claim         lấy lệnh, chuyển SENT, gửi MQTT station/<id>/cmd
  trạm        -> MQTT station/<id>/ack -> bridge -> POST /api/commands/{id}/ack   DONE hoặc FAILED
Lệnh có hạn: quá hạn thì huỷ, không để cửa tự mở muộn khi bridge vừa kết nối lại.
"""
from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime

from .access import UNLOCK_MS, ascii_line
from .db import Database, now_iso

CLAIM_TTL_S = 10    # bridge phải lấy lệnh trong khoảng này
ACK_TTL_S = 8       # trạm phải xác nhận trong khoảng này kể từ lúc bridge lấy lệnh
ONLINE_TTL_S = 45   # firmware gửi trạng thái mỗi 15 giây: mất 3 nhịp thì coi là mất kết nối
KEEP_S = 3600


class CommandError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class DeviceCommandService:
    def __init__(self, db: Database, access, iot, clock=time.time):
        self.db, self.access, self.iot, self.clock = db, access, iot, clock
        self._lock = threading.RLock()
        self._cmds: dict[str, dict] = {}
        self._state: dict[str, dict] = {}
        # Lệnh chỉ nằm trong bộ nhớ: server khởi động lại thì lệnh dở dang không bao giờ được gửi nữa.
        self.db.q("UPDATE access_logs SET result='FAILED', reason=reason || ' · server khởi động lại' "
                  "WHERE method='REMOTE' AND result='PENDING'")

    # ================= lệnh mở cửa =================
    @staticmethod
    def _public(c: dict) -> dict:
        return {k: c[k] for k in ("id", "status", "message", "zone_id", "zone", "device_id", "unlock_ms")}

    def _finish(self, c: dict, status: str, message: str) -> None:
        c["status"], c["message"] = status, message
        self.db.q("UPDATE access_logs SET result=?, reason=? WHERE id=?",
                  ("GRANTED" if status == "DONE" else "FAILED",
                   c["who"] if status == "DONE" else f"{c['who']} · {message}", c["log_id"]))
        self.iot.publish("remote_open", {"device_id": c["device_id"], "zone": c["zone"], "result": status})

    def _sweep(self) -> None:
        now = self.clock()
        for c in list(self._cmds.values()):
            if c["status"] == "PENDING" and now - c["created"] > CLAIM_TTL_S:
                self._finish(c, "FAILED", "Cầu nối tới trạm không chạy, lệnh đã huỷ")
            elif c["status"] == "SENT" and now - c["sent"] > ACK_TTL_S:
                self._finish(c, "FAILED", "Trạm không xác nhận, hãy kiểm tra cửa trực tiếp")
            elif now - c["created"] > KEEP_S:
                del self._cmds[c["id"]]

    def sweep(self) -> None:
        with self._lock:
            self._sweep()

    def request_open(self, zone_id: int, user: dict, reason: str = "") -> dict:
        zone = self.access.get_zone(zone_id)
        if not zone:
            raise CommandError(404, "Không tìm thấy khu vực")
        device_id = (zone["device_id"] or "").strip()
        if not device_id:
            raise CommandError(409, f"{zone['name']} chưa gắn trạm")
        reason = " ".join(reason.split())
        with self._lock:
            self._sweep()
            if any(c["device_id"] == device_id and c["status"] in ("PENDING", "SENT") for c in self._cmds.values()):
                raise CommandError(409, f"{zone['name']} đang có lệnh mở cửa chưa xong")
            now = self.clock()
            who = f"Mở từ xa bởi {user['username']}" + (f": {reason}" if reason else "")
            log_id = self.db.q(
                "INSERT INTO access_logs(ts,zone_id,employee_id,uid,method,result,reason,device_id) "
                "VALUES (?,?,?,'','REMOTE','PENDING',?,?)",
                (datetime.fromtimestamp(now).replace(microsecond=0).isoformat(), zone["id"],
                 user.get("employee_id"), who, device_id)).lastrowid
            c = {"id": uuid.uuid4().hex, "status": "PENDING", "message": "Đang chờ cầu nối nhận lệnh",
                 "zone_id": zone["id"], "zone": zone["name"], "device_id": device_id, "unlock_ms": UNLOCK_MS,
                 "created": now, "sent": 0.0, "log_id": log_id, "who": who}
            self._cmds[c["id"]] = c
            return self._public(c)

    def get(self, cmd_id: str) -> dict:
        with self._lock:
            self._sweep()
            if cmd_id not in self._cmds:
                raise CommandError(404, "Không tìm thấy lệnh")
            return self._public(self._cmds[cmd_id])

    def claim(self) -> list[dict]:
        """Bridge lấy các lệnh đang chờ. Mỗi lệnh chỉ được giao một lần.
        Nội dung sẽ đi qua broker công cộng nên không kèm tên người bấm hay lý do."""
        with self._lock:
            self._sweep()
            out = []
            for c in self._cmds.values():
                if c["status"] == "PENDING":
                    c.update(status="SENT", sent=self.clock(), message="Đã gửi tới trạm, chờ xác nhận")
                    out.append({"id": c["id"], "device_id": c["device_id"], "cmd": "unlock",
                                "unlock_ms": c["unlock_ms"],
                                "lines": ["MO CUA TU XA", ascii_line(c["zone"], 20), "Moi vao"]})
            return out

    def ack(self, cmd_id: str, device_id: str, ok: bool) -> dict:
        with self._lock:
            c = self._cmds.get(cmd_id)
            if not c or c["device_id"] != device_id:
                raise CommandError(404, "Không tìm thấy lệnh")
            self._touch(device_id)
            # Xác nhận tới muộn vẫn được ghi nhận, vì cửa đã thật sự mở.
            if c["sent"] and c["status"] != "DONE":
                if ok:
                    self.access.note_unlock(device_id)  # mở hợp lệ: cửa mở sau đó không bị ghi FORCED
                    self._finish(c, "DONE", "Trạm xác nhận đã mở cửa")
                elif c["status"] == "SENT":
                    self._finish(c, "FAILED", "Trạm từ chối lệnh")
            return self._public(c)

    # ================= trạng thái thiết bị =================
    def _touch(self, device_id: str) -> dict:
        st = self._state.setdefault(device_id, {"seen": 0.0, "door": None, "relay": None})
        st["seen"] = self.clock()
        return st

    def note(self, device_id: str, door: bool | None = None, relay: bool | None = None) -> None:
        """Trạm vừa liên lạc (quẹt thẻ, báo cửa, nhịp trạng thái). Chỉ nhận trạm đã gắn khu vực."""
        if not self.db.row("SELECT id FROM zones WHERE device_id=?", (device_id,)):
            raise CommandError(404, "Trạm chưa gắn khu vực")
        with self._lock:
            st = self._touch(device_id)
            if door is not None:
                st["door"] = door
            if relay is not None:
                st["relay"] = relay
        self.db.q("INSERT INTO devices(id,name,last_seen,frames) VALUES (?,?,?,0) "
                  "ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen", (device_id, device_id, now_iso()))

    def devices(self) -> list[dict]:
        rows = {d["id"]: d for d in self.db.list_devices()}
        zones = self.db.rows("SELECT id, name, device_id, camera_id FROM zones ORDER BY id")
        stations = {z["device_id"]: z for z in zones if z["device_id"]}
        cameras = {z["camera_id"] for z in zones if z["camera_id"]}
        for dev_id in stations:
            rows.setdefault(dev_id, {"id": dev_id, "name": dev_id, "last_seen": None, "frames": 0})
        label = {True: "OPEN", False: "CLOSED", None: None}
        now, out = self.clock(), []
        for d in rows.values():
            z = stations.get(d["id"])
            st = self._state.get(d["id"])
            if st:
                online = now - st["seen"] <= ONLINE_TTL_S
            else:  # camera chỉ có mốc last_seen trong CSDL
                online = bool(d["last_seen"]) and now - datetime.fromisoformat(d["last_seen"]).timestamp() <= ONLINE_TTL_S
            live = st if st and online else {"door": None, "relay": None}
            kind = "station" if z else ("camera" if d["id"] in cameras or d["id"].startswith("esp32") else "other")
            out.append({**d, "kind": kind, "online": online, "zone_id": z["id"] if z else None,
                        "zone": z["name"] if z else "", "door": label[live["door"]], "relay": label[live["relay"]]})
        return sorted(out, key=lambda d: d["id"])
