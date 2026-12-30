"""Nghiệp vụ chấm công: vào ca (IN) / kết thúc ca (OUT), đa ca, ca đêm, cửa sổ trước ca 30p, khóa chống nhầm 20p, 1 lần OUT sau ca.

Luật phân loại Đúng giờ/Muộn dùng module mã máy att_codec (attcodec.classify) để server và
firmware dùng chung một logic.
"""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta

from . import attcodec
from .db import Database, is_working
from .hr import AFTER_SHIFT_OUT_MIN, hhmm_to_min, shift_bounds

BEFORE_SHIFT_MIN = 30
IN_COOLDOWN_MIN = 20

KINDS = ("IN", "OUT")  # IN = vào ca, OUT = kết thúc ca


def parse_kind(value: str | None) -> str | None:
    """Loại chấm công người dùng chọn: IN, OUT, hoặc None (tự động). Giá trị lạ -> ValueError."""
    v = (value or "").strip().upper()
    if v in ("", "AUTO"):
        return None
    if v not in KINDS:
        raise ValueError("Loại chấm công phải là IN (vào ca), OUT (kết thúc ca) hoặc AUTO")
    return v


class AttendanceService:
    PICK_KIND = "Ca này chưa có giờ vào mà đã quá nửa ca, hãy chọn rõ Vào ca hoặc Kết thúc ca"

    def __init__(
        self,
        db: Database,
        shift_start: int,
        shift_end: int,
        grace: int,
        cooldown_s: int,
        shift_resolver=None,
        leave_resolver=None,
        shifts_resolver=None,
        expected_resolver=None,
        workday_resolver=None,
    ):
        self.db = db
        self.shift_start, self.shift_end = shift_start, shift_end
        self.grace, self.cooldown_s = grace, cooldown_s
        self.shift_resolver = shift_resolver
        self.leave_resolver = leave_resolver
        self.shifts_resolver = shifts_resolver
        self.expected_resolver = expected_resolver  # (nhân viên, ngày) -> các ca phải đi làm
        self.workday_resolver = workday_resolver  # (mã nhân viên, ngày) -> có phải ngày làm việc
        # Một khoá riêng bọc cả bước kiểm tra lẫn bước ghi, để hai lượt quét cùng lúc không tạo bản ghi trùng.
        # Khoá này không lồng vào khoá của db (db tự mở/đóng từng truy vấn), nên không thể kẹt chết.
        self._write_lock = threading.Lock()

    def _default_shift_dict(self) -> dict:
        s, e, g = self.shift_start, self.shift_end, self.grace
        overnight = e < s
        return {
            "id": None,
            "name": "Mặc định",
            "start": s,
            "end": e,
            "grace": g,
            "overnight": overnight,
            "label": f"Mặc định {s // 60:02d}:{s % 60:02d}–{e // 60:02d}:{e % 60:02d}" + (" (+1)" if overnight else ""),
        }

    def shifts_of(self, emp_id: int, day: str) -> list[dict]:
        if self.shifts_resolver:
            rows = self.shifts_resolver(emp_id, day)
            if rows:
                return rows
        if self.shift_resolver:
            return [self.shift_resolver(emp_id, day)]
        return [self._default_shift_dict()]

    def shift_of(self, emp_id: int, day: str) -> tuple[int, int, int, str]:
        s = self.shifts_of(emp_id, day)[0]
        return s["start"], s["end"], s["grace"], s["label"]

    def _any_shift(self, shift_id: int | None) -> dict:
        """Ca theo mã, kể cả ca nhân viên không còn được gán hoặc ca đã xoá."""
        r = self.db.row("SELECT * FROM shifts WHERE id=?", (shift_id,)) if shift_id is not None else None
        if not r:
            return self._default_shift_dict()
        s, e = hhmm_to_min(r["start"]), hhmm_to_min(r["end"])
        return {"id": r["id"], "name": r["name"], "start": s, "end": e, "grace": r["grace"], "overnight": e < s,
                "label": f"{r['name']} {r['start']}–{r['end']}" + (" (+1)" if e < s else "")}

    def _candidate_sessions(self, emp_id: int, now: datetime) -> list[dict]:
        d0 = now.date()
        seen: set[tuple[str, int | None]] = set()
        items: list[dict] = []
        for off in (-1, 0, 1):
            d = d0 + timedelta(days=off)
            d_str = d.isoformat()
            planned = self.shifts_of(emp_id, d_str)
            # Ca đã vào rồi mà sau đó bị đổi sang ca khác: vẫn phải kết thúc được ca đang làm
            ids = {s.get("id") for s in planned}
            attended = {r["shift_id"] for r in self.db.rows(
                "SELECT DISTINCT shift_id FROM attendance WHERE employee_id=? AND day=?", (emp_id, d_str))}
            for sh in planned + [self._any_shift(i) for i in attended - ids]:
                key = (d_str, sh.get("id"))
                if key in seen:
                    continue
                seen.add(key)
                start_dt, end_dt = shift_bounds(d, sh["start"], sh["end"])
                items.append({
                    "shift_day": d,
                    "day_str": d_str,
                    "shift": sh,
                    "start_dt": start_dt,
                    "end_dt": end_dt,
                })
        items.sort(key=lambda x: (x["start_dt"], x["end_dt"]))
        overtime = {r["day"]: r["minutes"] for r in self.db.rows(
            "SELECT day, minutes FROM overtime WHERE employee_id=? AND day>=? AND day<=?",
            (emp_id, (d0 - timedelta(days=1)).isoformat(), (d0 + timedelta(days=1)).isoformat()))}
        for idx, it in enumerate(items):
            next_start = items[idx + 1]["start_dt"] if idx + 1 < len(items) else None
            default_out_end = it["end_dt"] + timedelta(
                minutes=AFTER_SHIFT_OUT_MIN + overtime.get(it["day_str"], 0))  # có đăng ký tăng ca thì được ra muộn hơn
            if next_start is not None:
                in_win_next = next_start - timedelta(minutes=BEFORE_SHIFT_MIN)
                it["out_end"] = min(default_out_end, in_win_next) if in_win_next >= it["end_dt"] else default_out_end
            else:
                it["out_end"] = default_out_end
            it["in_start"] = it["start_dt"] - timedelta(minutes=BEFORE_SHIFT_MIN)
        return items

    def decide_kind(self, emp_id: int, now: datetime) -> str | None:
        """Giữ tương thích ngược cho caller đơn giản."""
        day = now.date().isoformat()
        last = self.db.last_attendance(emp_id, day)
        if last is None:
            return "IN"
        delta = (now - datetime.fromisoformat(last["ts"])).total_seconds()
        if delta < max(self.cooldown_s, IN_COOLDOWN_MIN * 60):
            return None
        return "OUT"

    def _rejected(self, reason: str, sh: dict | None = None, duplicate: bool = False, **extra) -> dict:
        out = {
            "id": extra.pop("id", None),
            "recorded": False,
            "duplicate": duplicate,
            "reason": reason,
            "kind": extra.pop("kind", None),
            "status": extra.pop("status", reason.upper()),
            "minutes_off": extra.pop("minutes_off", 0),
            "shift": sh["label"] if sh else "",
            "shift_id": sh.get("id") if sh else None,
        }
        out.update(extra)
        return out

    def record(
        self,
        emp_id: int,
        now: datetime | None = None,
        device_id: str = "",
        score: float = 0.0,
        manual: bool = False,
        kind: str | None = None,
    ) -> dict:
        """kind = "IN" (vào ca) / "OUT" (kết thúc ca) do người dùng chọn; None = tự nhận biết theo ca.

        Khi đã chọn, lượt không khớp tình trạng của ca bị từ chối, không bao giờ ghi thành loại kia.
        """
        with self._write_lock:
            return self._record(emp_id, now, device_id, score, manual, kind)

    def _record(self, emp_id, now, device_id, score, manual, kind) -> dict:
        now = (now or datetime.now()).replace(microsecond=0)
        if manual and now > datetime.now():
            raise ValueError("Không thể ghi giờ ở tương lai")
        emp = self.db.row("SELECT active, contract_type FROM employees WHERE id=?", (emp_id,))
        if not manual and emp and not is_working(emp):
            return self._rejected("not_working", ts=now.isoformat())
        sessions = self._candidate_sessions(emp_id, now)
        if manual and kind:
            return self._record_manual_kind(emp_id, now, sessions, kind, device_id, score)
        open_session = None  # ca đang mở (đã vào, chưa kết thúc) khi người dùng chọn "Vào ca"

        # Ưu tiên 1: Ca đã có IN nhưng chưa có OUT (đang trong ca hoặc đang trong cửa sổ OUT sau ca).
        # Đổi ca giữa chừng thì có thể mở hai ca cùng lúc: ca vào sau cùng là ca đang làm, xét trước.
        def last_in(s: dict) -> str:
            return max((r["ts"] for r in self.db.list_attendance_for_shift(emp_id, s["day_str"], s["shift"].get("id"))
                        if r["kind"] == "IN"), default="")
        for sess in sorted(sessions, key=last_in, reverse=True):
            sh = sess["shift"]
            recs = self.db.list_attendance_for_shift(emp_id, sess["day_str"], sh.get("id"))
            ins = [r for r in recs if r["kind"] == "IN"]
            outs = [r for r in recs if r["kind"] == "OUT"]
            if not ins or outs:
                continue
            in_rec = ins[-1]
            in_dt = datetime.fromisoformat(in_rec["ts"])
            if not (in_dt <= now <= sess["out_end"]):
                continue
            elapsed_s = (now - in_dt).total_seconds()
            if kind == "IN" and elapsed_s >= IN_COOLDOWN_MIN * 60:
                open_session = open_session or (sh, in_rec)
                continue
            # Khoá 20 phút chỉ chặn quét lặp; đã chủ động chọn "Kết thúc ca" thì không phải nhầm.
            if not manual and kind != "OUT" and elapsed_s < IN_COOLDOWN_MIN * 60:
                rem_min = max(1, int((IN_COOLDOWN_MIN * 60 - elapsed_s + 59) // 60))
                return self._rejected(
                    "in_cooldown_20m",
                    sh,
                    duplicate=True,
                    id=in_rec["id"],
                    ts=in_rec["ts"],
                    day=in_rec["day"],
                    kind=in_rec["kind"],
                    status=in_rec["status"],
                    minutes_off=in_rec["minutes_off"],
                    remaining_min=rem_min,
                )
            # Về sớm chỉ được ghi khi người dùng chủ động chọn "Kết thúc ca"; chế độ tự động thì không.
            if not manual and kind != "OUT" and now < sess["end_dt"]:
                return self._rejected(
                    "too_early_out",
                    sh,
                    duplicate=True,
                    ts=now.isoformat(),
                    day=sess["day_str"],
                    shift_end=sess["end_dt"].strftime("%H:%M"),
                )
            dur_min = max(1, int((sess["end_dt"] - sess["start_dt"]).total_seconds() // 60))
            rel_min = int((now - sess["start_dt"]).total_seconds() // 60)
            st, off = attcodec.classify(rel_min, False, 0, dur_min, sh["grace"])
            rec = self.db.add_attendance({
                "employee_id": emp_id,
                "ts": now.isoformat(),
                "day": sess["day_str"],
                "kind": "OUT",
                "status": attcodec.STATUS_NAMES[st],
                "minutes_off": off,
                "device_id": device_id,
                "score": score,
                "shift_id": sh.get("id"),
            })
            rec["recorded"] = True
            rec["duplicate"] = False
            rec["shift"] = sh["label"]
            rec["shift_name"] = sh["name"]
            return rec

        # Ưu tiên 2: Ca chưa có IN và thời điểm hiện tại nằm trong [start - 30p, end]
        for sess in sessions:
            sh = sess["shift"]
            recs = self.db.list_attendance_for_shift(emp_id, sess["day_str"], sh.get("id"))
            if recs:
                continue
            if kind == "OUT":
                if sess["in_start"] <= now <= sess["out_end"]:
                    past_half = now - sess["start_dt"] > (sess["end_dt"] - sess["start_dt"]) / 2
                    return self._rejected("not_checked_in", sh, ts=now.isoformat(), day=sess["day_str"],
                                          missed_in=past_half, shift_over=now > sess["end_dt"])
                continue
            if sess["in_start"] <= now <= sess["end_dt"]:
                dur_min = max(1, int((sess["end_dt"] - sess["start_dt"]).total_seconds() // 60))
                rel_min = int((now - sess["start_dt"]).total_seconds() // 60)
                # Tự động mà đã quá nửa ca: gần như chắc là quên chấm vào và đang định về, ghi "muộn 500 phút" là sai.
                # Ai vào trễ thật thì chọn "Vào ca"; quên chấm thì quản trị viên ghi bù.
                if manual and kind is None and rel_min > dur_min // 2:
                    raise ValueError(self.PICK_KIND)
                if kind is None and rel_min > dur_min // 2:
                    return self._rejected("not_checked_in", sh, ts=now.isoformat(), day=sess["day_str"], missed_in=True)
                st, off = attcodec.classify(rel_min, True, 0, dur_min, sh["grace"])
                rec = self.db.add_attendance({
                    "employee_id": emp_id,
                    "ts": now.isoformat(),
                    "day": sess["day_str"],
                    "kind": "IN",
                    "status": attcodec.STATUS_NAMES[st],
                    "minutes_off": off,
                    "device_id": device_id,
                    "score": score,
                    "shift_id": sh.get("id"),
                })
                rec["recorded"] = True
                rec["duplicate"] = False
                rec["shift"] = sh["label"]
                rec["shift_name"] = sh["name"]
                return rec

        if open_session:
            sh, in_rec = open_session
            return self._rejected(
                "already_checked_in",
                sh,
                duplicate=True,
                id=in_rec["id"],
                ts=in_rec["ts"],
                day=in_rec["day"],
                kind="IN",
                status=in_rec["status"],
                minutes_off=in_rec["minutes_off"],
            )

        # Ưu tiên 3: Ca đã chấm đủ cả IN và OUT -> chặn quét OUT lần 2
        for sess in sessions:
            sh = sess["shift"]
            recs = self.db.list_attendance_for_shift(emp_id, sess["day_str"], sh.get("id"))
            ins = [r for r in recs if r["kind"] == "IN"]
            outs = [r for r in recs if r["kind"] == "OUT"]
            if ins and outs and sess["in_start"] <= now <= sess["out_end"]:
                return self._rejected(
                    "already_checked_out",
                    sh,
                    duplicate=True,
                    id=outs[-1]["id"],
                    ts=outs[-1]["ts"],
                    day=sess["day_str"],
                )

        # Dự phòng cho thao tác chấm công thủ công của Admin ở mọi thời điểm
        if manual:
            day_str = now.date().isoformat()
            sh = self.shifts_of(emp_id, day_str)[0]
            start_dt, end_dt = shift_bounds(now.date(), sh["start"], sh["end"])
            recs = self.db.list_attendance_for_shift(emp_id, day_str, sh.get("id"))
            kind = "IN" if not any(r["kind"] == "IN" for r in recs) else "OUT"
            if kind == "IN" and now > start_dt + (end_dt - start_dt) / 2:
                raise ValueError(self.PICK_KIND)
            same = [r for r in recs if r["kind"] == kind]
            if same:
                return self._rejected("already_checked_out", sh, duplicate=True, id=same[-1]["id"],
                                      ts=same[-1]["ts"], day=day_str, kind=kind)
            self._check_order(recs, kind, now)
            dur_min = max(1, int((end_dt - start_dt).total_seconds() // 60))
            rel_min = int((now - start_dt).total_seconds() // 60)
            st, off = attcodec.classify(rel_min, kind == "IN", 0, dur_min, sh["grace"])
            rec = self.db.add_attendance({
                "employee_id": emp_id,
                "ts": now.isoformat(),
                "day": day_str,
                "kind": kind,
                "status": attcodec.STATUS_NAMES[st],
                "minutes_off": off,
                "device_id": device_id,
                "score": score,
                "shift_id": sh.get("id"),
            })
            rec["recorded"] = True
            rec["duplicate"] = False
            rec["shift"] = sh["label"]
            rec["shift_name"] = sh["name"]
            return rec

        # Vừa hết ca mà ca đó chưa có lượt nào: gần như chắc là quên vào ca, nhắc ghi bù thay vì báo ngoài giờ
        for sess in sessions:
            sh = sess["shift"]
            if sess["end_dt"] < now <= sess["out_end"] and self._is_expected(emp_id, sess["day_str"], sh.get("id")) \
                    and not self.db.list_attendance_for_shift(emp_id, sess["day_str"], sh.get("id")):
                return self._rejected("not_checked_in", sh, ts=now.isoformat(), day=sess["day_str"],
                                      missed_in=True, shift_over=True)

        # Ngoài cửa sổ ca cho phép
        upcoming = [s for s in sessions if s["start_dt"] > now]
        nxt = upcoming[0]["shift"]["label"] if upcoming else ""
        return self._rejected("outside_shift_window", None, duplicate=False, next_shift=nxt, ts=now.isoformat())

    def _is_expected(self, emp_id: int, day: str, shift_id: int | None) -> bool:
        """Ca này người đó có phải đi làm không (không phải cuối tuần, ngày lễ, ngày nghỉ phép)."""
        return not self.expected_resolver or any(
            s.get("id") == shift_id for s in self.expected_resolver(self.db.get_employee(emp_id), day))

    def _record_manual_kind(self, emp_id: int, now: datetime, sessions: list[dict], kind: str,
                            device_id: str, score: float) -> dict:
        """Quản trị viên ghi bù đúng loại đã chọn vào ca gần thời điểm đó nhất (kể cả ca đêm hôm trước)."""
        def distance(s: dict) -> float:
            if now < s["in_start"]:
                return (s["in_start"] - now).total_seconds()
            return max(0.0, (now - s["out_end"]).total_seconds())

        sess = min(sessions, key=distance)
        sh = sess["shift"]
        recs = self.db.list_attendance_for_shift(emp_id, sess["day_str"], sh.get("id"))
        same = [r for r in recs if r["kind"] == kind]
        if same:
            return self._rejected(
                "already_checked_in" if kind == "IN" else "already_checked_out",
                sh,
                duplicate=True,
                id=same[-1]["id"],
                ts=same[-1]["ts"],
                day=sess["day_str"],
                kind=kind,
            )
        self._check_order(recs, kind, now)
        dur_min = max(1, int((sess["end_dt"] - sess["start_dt"]).total_seconds() // 60))
        rel_min = int((now - sess["start_dt"]).total_seconds() // 60)
        st, off = attcodec.classify(rel_min, kind == "IN", 0, dur_min, sh["grace"])
        rec = self.db.add_attendance({
            "employee_id": emp_id,
            "ts": now.isoformat(),
            "day": sess["day_str"],
            "kind": kind,
            "status": attcodec.STATUS_NAMES[st],
            "minutes_off": off,
            "device_id": device_id,
            "score": score,
            "shift_id": sh.get("id"),
        })
        rec.update(recorded=True, duplicate=False, shift=sh["label"], shift_name=sh["name"])
        return rec

    @staticmethod
    def _check_order(recs: list[dict], kind: str, when: datetime) -> None:
        """Giờ kết thúc ca phải sau giờ vào ca của cùng ca đó."""
        for r in recs:
            ts = datetime.fromisoformat(r["ts"])
            if r["kind"] != kind and (when < ts if kind == "OUT" else when > ts):
                raise ValueError("Giờ kết thúc ca phải sau giờ vào ca")

    def adjust(self, emp_id: int, day: str, shift_id: int | None, in_ts: datetime | None,
               out_ts: datetime | None, by: str = "") -> list[dict]:
        """Quản trị viên sửa giờ vào ca / kết thúc ca của một ca. None = giữ nguyên giờ đang có.

        Lượt chưa có thì được ghi bù; trạng thái đúng giờ / muộn được tính lại theo giờ của ca.
        """
        sh = next((s for s in self.shifts_of(emp_id, day) if s.get("id") == shift_id), None)
        if sh is None and shift_id is not None:  # nhân viên đã được chuyển sang ca khác
            r = self.db.row("SELECT * FROM shifts WHERE id=?", (shift_id,))
            if r:
                sh = {"id": r["id"], "start": hhmm_to_min(r["start"]), "end": hhmm_to_min(r["end"]), "grace": r["grace"]}
        if sh is None:
            sh = self._default_shift_dict()
        start_dt, end_dt = shift_bounds(date.fromisoformat(day), sh["start"], sh["end"])
        recs = self.db.list_attendance_for_shift(emp_id, day, shift_id)
        cur = {"IN": next((r for r in recs if r["kind"] == "IN"), None),
               "OUT": next((r for r in reversed(recs) if r["kind"] == "OUT"), None)}
        new = {"IN": in_ts, "OUT": out_ts}
        final = {k: new[k] or (datetime.fromisoformat(cur[k]["ts"]) if cur[k] else None) for k in KINDS}
        if not in_ts and not out_ts:
            raise ValueError("Chưa nhập giờ nào")
        if final["IN"] and final["OUT"] and final["IN"] >= final["OUT"]:
            raise ValueError("Giờ kết thúc ca phải sau giờ vào ca")
        margin = timedelta(hours=12)
        for k in KINDS:
            if not new[k]:
                continue
            if new[k] > datetime.now():
                raise ValueError("Không thể ghi giờ ở tương lai")
            if not start_dt - margin <= new[k] <= end_dt + margin:
                raise ValueError("Giờ chấm công cách ca làm quá 12 tiếng, hãy kiểm tra lại ngày")
        dur_min = max(1, int((end_dt - start_dt).total_seconds() // 60))
        for k in KINDS:
            if not new[k]:
                continue
            ts = new[k].replace(microsecond=0).isoformat()
            rel_min = int((new[k] - start_dt).total_seconds() // 60)
            st, off = attcodec.classify(rel_min, k == "IN", 0, dur_min, sh["grace"])
            status = attcodec.STATUS_NAMES[st]
            if cur[k] is None:
                rec = self.db.add_attendance({"employee_id": emp_id, "ts": ts, "day": day, "kind": k, "status": status,
                                              "minutes_off": off, "device_id": "manual", "score": 0.0,
                                              "shift_id": shift_id})
                self.db.q("UPDATE attendance SET edited_by=? WHERE id=?", (by, rec["id"]))
            elif cur[k]["ts"] != ts:
                self.db.q("UPDATE attendance SET ts=?, status=?, minutes_off=?, edited_by=?, "
                          "original_ts=COALESCE(original_ts, ?) WHERE id=?",
                          (ts, status, off, by, cur[k]["ts"], cur[k]["id"]))
        return self.db.list_attendance_for_shift(emp_id, day, shift_id)

    def daily_summary(self, day: str, department: str | None = None) -> dict:
        def in_scope(r: dict) -> bool:
            return department is None or r["department"] == department
        emps = [e for e in self.db.list_employees() if is_working(e) and in_scope(e)]
        recs = [r for r in self.db.list_attendance(day, day, limit=100000) if in_scope(r)]
        working = {e["id"] for e in emps}
        ins = {r["employee_id"]: r for r in recs if r["kind"] == "IN" and r["employee_id"] in working}
        late = len({r["employee_id"] for r in recs if r["kind"] == "IN" and r["status"] == "LATE"} & working)
        on_leave = 0
        if self.leave_resolver:
            on_leave = sum(1 for e in emps if e["id"] not in ins and self.leave_resolver(e["id"], day)
                           and (not self.workday_resolver or self.workday_resolver(e["id"], date.fromisoformat(day))))
        absent = max(len(emps) - len(ins) - on_leave, 0)
        if self.expected_resolver:  # chỉ tính người có ca đã bắt đầu; cuối tuần và chưa tới giờ thì chưa vắng
            now, d = datetime.now(), date.fromisoformat(day)
            absent = sum(1 for e in emps if e["id"] not in ins and any(
                shift_bounds(d, s["start"], s["end"])[0] <= now for s in self.expected_resolver(e, day)))
        return {"day": day, "total_employees": len(emps), "present": len(ins),
                "absent": absent, "late": late, "on_leave": on_leave,
                "on_time": len(ins) - late, "events": len(recs)}

    def monthly_report(self, month: str) -> list[dict]:
        """month = 'YYYY-MM'. Tổng hợp công theo nhân viên."""
        recs = self.db.list_attendance(f"{month}-01", f"{month}-31", limit=1000000)
        out = {}
        for e in self.db.list_employees():
            out[e["id"]] = {"employee_id": e["id"], "code": e["code"], "name": e["name"],
                            "department": e["department"], "days_present": 0, "late_count": 0,
                            "late_minutes": 0, "early_leave_count": 0, "shifts_attended": 0, "days": set()}
        days = {}
        for r in recs:
            o = out.get(r["employee_id"])
            if not o:
                continue
            if r["kind"] == "IN":
                days.setdefault(r["employee_id"], set()).add(r["day"])
                o["shifts_attended"] += 1
                if r["status"] == "LATE":
                    o["late_count"] += 1
                    o["late_minutes"] += r["minutes_off"]
            elif r["status"] == "EARLY_LEAVE":
                o["early_leave_count"] += 1
        for emp_id, ds in days.items():
            out[emp_id]["days_present"] = len(ds)
            out[emp_id]["days"] = ds
        return list(out.values())
