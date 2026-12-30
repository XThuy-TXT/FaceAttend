"""Nghiệp vụ quản lý nhân viên: phòng ban, ca làm việc, nghỉ phép, bảng lương."""
from __future__ import annotations

import calendar
import os
from datetime import date, datetime, timedelta

from .db import Database, is_working, now_iso

LEAVE_TYPES = {"ANNUAL": "Phép năm", "SICK": "Ốm", "PERSONAL": "Việc riêng (không lương)", "UNPAID": "Không lương"}
AFTER_SHIFT_OUT_MIN = 180  # sau khi hết ca còn được chấm "Kết thúc ca" trong khoảng này
PAID_LEAVE = {"ANNUAL", "SICK"}
HOURS_PER_DAY = 8  # lương giờ = lương ngày / 8
MAX_OVERTIME_HOURS = 12
MIN_DAY_GAP_MIN = 60  # hai ca ở hai ngày liền nhau phải cách nhau ít nhất chừng này
DEFAULT_SHIFTS = [
    ("Hành chính", "08:00", "17:00", 10),
    ("Ca sáng", "06:00", "14:00", 5),
    ("Ca chiều", "14:00", "22:00", 5),
    ("Ca đêm", "22:00", "06:00", 10),
]


# Ngày lễ dương lịch cố định, tự có trong danh sách. Tết Nguyên đán, Giỗ Tổ (âm lịch), ngày nghỉ liền kề 2/9
# và ngày nghỉ bù thay đổi theo năm, quản trị viên tự thêm.
FIXED_HOLIDAYS = [("01-01", "Tết Dương lịch"), ("04-30", "Ngày Giải phóng miền Nam"),
                  ("05-01", "Ngày Quốc tế Lao động"), ("09-02", "Quốc khánh"), ("11-24", "Ngày Văn hoá Việt Nam")]


def shift_is_overnight(start_min: int, end_min: int) -> bool:
    return end_min < start_min


def shift_bounds(shift_day: date, start_min: int, end_min: int) -> tuple[datetime, datetime]:
    base = datetime.combine(shift_day, datetime.min.time())
    start_dt = base + timedelta(minutes=start_min)
    end_offset = end_min + (1440 if end_min < start_min else 0)
    end_dt = base + timedelta(minutes=end_offset)
    return start_dt, end_dt


class HRError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def hhmm_to_min(s: str) -> int:
    h, m = s.split(":")
    if not (0 <= int(h) < 24 and 0 <= int(m) < 60):
        raise ValueError(s)
    return int(h) * 60 + int(m)


def weekdays_between(d1: date, d2: date) -> list[date]:
    """Các ngày làm việc (thứ 2 - thứ 6) trong [d1, d2]."""
    out, d = [], d1
    while d <= d2:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def month_range(month: str) -> tuple[date, date]:
    y, m = map(int, month.split("-"))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


class HRService:
    def __init__(self, db: Database, default_shift: tuple[int, int, int]):
        self.db = db
        self.default_shift = default_shift  # (start_min, end_min, grace)
        self._holidays: dict[str, str] | None = None  # {ngày: tên}, đọc lại sau mỗi lần sửa danh sách
        self.late_penalty = int(os.environ.get("FA_LATE_PENALTY", "1000"))  # VND / phút muộn, khi chưa chỉnh trên Website

    # ================= phòng ban =================
    def list_departments(self) -> list[dict]:
        return self.db.rows(
            "SELECT d.*, m.name AS manager_name, "
            "(SELECT COUNT(*) FROM employees e WHERE e.department=d.name AND e.active=1 "
            "AND COALESCE(e.contract_type,'')<>'RESIGNED') AS headcount "
            "FROM departments d LEFT JOIN employees m ON m.id=d.manager_id ORDER BY d.name")

    def upsert_department(self, name: str, manager_id: int | None = None) -> dict:
        name = name.strip()
        if not name:
            raise HRError(422, "Tên phòng ban không được trống")
        if self.db.row("SELECT id FROM departments WHERE name=?", (name,)):
            self.db.q("UPDATE departments SET manager_id=? WHERE name=?", (manager_id, name))
        else:
            self.db.q("INSERT INTO departments(name, manager_id) VALUES (?,?)", (name, manager_id))
        return self.db.row("SELECT * FROM departments WHERE name=?", (name,))

    def sync_departments(self) -> None:
        """Tạo phòng ban cho các tên đã gõ ở hồ sơ nhân viên (dữ liệu v1)."""
        for r in self.db.rows("SELECT DISTINCT department FROM employees WHERE department <> ''"):
            if not self.db.row("SELECT id FROM departments WHERE name=?", (r["department"],)):
                self.db.q("INSERT INTO departments(name) VALUES (?)", (r["department"],))

    # ================= ca làm việc =================
    def ensure_default_shifts(self) -> None:
        if not self.db.row("SELECT id FROM shifts"):
            for n, s, e, g in DEFAULT_SHIFTS:
                self.db.q("INSERT INTO shifts(name,start,end,grace) VALUES (?,?,?,?)", (n, s, e, g))
        elif not self.db.get_meta("night_shift_added") and not self.db.row("SELECT id FROM shifts WHERE name='Ca đêm'"):
            self.db.q("INSERT INTO shifts(name,start,end,grace) VALUES (?,?,?,?)", ("Ca đêm", "22:00", "06:00", 10))
        self.db.set_meta("night_shift_added", "1")  # chỉ thêm một lần: quản trị viên xoá ca này thì không tạo lại

    def list_shifts(self) -> list[dict]:
        rows = self.db.rows(
            "SELECT s.*, ("
            "  SELECT COUNT(*) FROM ("
            "    SELECT es.employee_id AS eid FROM employee_shifts es WHERE es.shift_id=s.id"
            "    UNION "
            "    SELECT e.id AS eid FROM employees e WHERE e.shift_id=s.id"
            "  ) x JOIN employees emp ON emp.id=x.eid WHERE emp.active=1 "
            "  AND COALESCE(emp.contract_type,'')<>'RESIGNED'"
            ") AS employees FROM shifts s WHERE COALESCE(s.deleted,0)=0 ORDER BY start, id"
        )
        for r in rows:
            r["overnight"] = hhmm_to_min(r["end"]) < hhmm_to_min(r["start"])
        return rows

    def _validate_shift(self, start: str, end: str, grace: int) -> None:
        try:
            a, b = hhmm_to_min(start), hhmm_to_min(end)
        except (ValueError, AttributeError):
            raise HRError(422, "Giờ phải có dạng HH:MM") from None
        if b == a:
            raise HRError(422, "Giờ kết thúc không được trùng giờ bắt đầu")
        if not 0 <= grace <= 120:
            raise HRError(422, "Thời gian ân hạn từ 0 đến 120 phút")

    def _shift_dict(self, r: dict) -> dict:
        s_min, e_min = hhmm_to_min(r["start"]), hhmm_to_min(r["end"])
        overnight = e_min < s_min
        return {
            "id": r["id"],
            "name": r["name"],
            "start": s_min,
            "end": e_min,
            "start_str": r["start"],
            "end_str": r["end"],
            "grace": r["grace"],
            "overnight": overnight,
            "label": f"{r['name']} {r['start']}–{r['end']}" + (" (+1)" if overnight else ""),
        }

    def validate_shift_pair_gap(self, s1: dict, s2: dict, min_gap_min: int = 180) -> None:
        d0 = date(2026, 12, 14)
        a_intervals = [shift_bounds(d0 + timedelta(days=o), s1["start"], s1["end"]) for o in (-1, 0, 1)]
        b_intervals = [shift_bounds(d0 + timedelta(days=o), s2["start"], s2["end"]) for o in (-1, 0, 1)]
        for a0, a1 in a_intervals:
            for b0, b1 in b_intervals:
                if a0 < b1 and b0 < a1:
                    raise HRError(422, f"Ca '{s1['name']}' và '{s2['name']}' bị trùng giờ nhau")
                if a1 <= b0:
                    gap = (b0 - a1).total_seconds() / 60.0
                else:
                    gap = (a0 - b1).total_seconds() / 60.0
                if gap < min_gap_min:
                    raise HRError(
                        422,
                        f"Hai ca '{s1['name']}' và '{s2['name']}' phải cách nhau tối thiểu {min_gap_min // 60} tiếng "
                        f"(hiện cách {int(gap)} phút)",
                    )

    def validate_employee_shifts(self, shift_ids: list[int], min_gap_min: int = 180) -> None:
        uniq = []
        for sid in shift_ids:
            if sid is not None and int(sid) not in uniq:
                uniq.append(int(sid))
        if not uniq:
            return
        loaded = []
        for sid in uniq:
            r = self.db.row("SELECT * FROM shifts WHERE id=? AND COALESCE(deleted,0)=0", (sid,))
            if not r:
                raise HRError(404, f"Không tìm thấy ca #{sid}")
            loaded.append(self._shift_dict(r))
        for i in range(len(loaded)):
            for j in range(i + 1, len(loaded)):
                self.validate_shift_pair_gap(loaded[i], loaded[j], min_gap_min=min_gap_min)

    def _shift_name(self, name: str, shift_id: int | None = None) -> str:
        name = name.strip()
        if not name:
            raise HRError(422, "Tên ca không được trống")
        other = self.db.row("SELECT id FROM shifts WHERE name=?", (name,))
        if other and other["id"] != shift_id:
            raise HRError(409, "Tên ca đã tồn tại")
        return name

    def create_shift(self, name: str, start: str, end: str, grace: int = 10) -> dict:
        self._validate_shift(start, end, grace)
        name = self._shift_name(name)
        cur = self.db.q("INSERT INTO shifts(name,start,end,grace) VALUES (?,?,?,?)", (name, start, end, grace))
        r = self.db.row("SELECT * FROM shifts WHERE id=?", (cur.lastrowid,))
        r["overnight"] = hhmm_to_min(r["end"]) < hhmm_to_min(r["start"])
        return r

    def update_shift(self, shift_id: int, name: str, start: str, end: str, grace: int) -> dict:
        self._validate_shift(start, end, grace)
        if not self.db.row("SELECT id FROM shifts WHERE id=? AND COALESCE(deleted,0)=0", (shift_id,)):
            raise HRError(404, "Không tìm thấy ca")
        name = self._shift_name(name, shift_id)
        candidate = {"id": shift_id, "name": name, "start": hhmm_to_min(start), "end": hhmm_to_min(end), "grace": grace}
        emp_rows = self.db.rows(
            "SELECT employee_id FROM employee_shifts WHERE shift_id=? "
            "UNION SELECT id AS employee_id FROM employees WHERE shift_id=?",
            (shift_id, shift_id),
        )
        for er in emp_rows:
            for other_id in self.db.get_employee_shift_ids(er["employee_id"]):
                if other_id != shift_id:
                    other = self.db.row("SELECT * FROM shifts WHERE id=?", (other_id,))
                    if other:
                        self.validate_shift_pair_gap(candidate, self._shift_dict(other))
        self._keep_old_hours(shift_id, start, end)
        self.db.q("UPDATE shifts SET name=?, start=?, end=?, grace=? WHERE id=?", (name, start, end, grace, shift_id))
        r = self.db.row("SELECT * FROM shifts WHERE id=?", (shift_id,))
        r["overnight"] = hhmm_to_min(r["end"]) < hhmm_to_min(r["start"])
        return r

    def _keep_old_hours(self, shift_id: int, start: str, end: str) -> None:
        """Giờ mới chỉ tính từ hôm nay: các ngày trước chuyển sang một bản ẩn giữ giờ cũ, để công và lương không đổi."""
        old, today = self.db.row("SELECT * FROM shifts WHERE id=?", (shift_id,)), date.today().isoformat()
        if (old["start"], old["end"]) == (start, end):
            return
        if not (self.db.row("SELECT 1 FROM attendance WHERE shift_id=? AND day<?", (shift_id, today))
                or self.db.row("SELECT 1 FROM shift_overrides WHERE shift_id=? AND day<?", (shift_id, today))):
            return
        name = base = f"{old['name']} (giờ cũ đến {today[8:10]}/{today[5:7]}/{today[:4]})"
        n = 1
        while self.db.row("SELECT 1 FROM shifts WHERE name=?", (name,)):
            n += 1
            name = f"{base} {n}"
        copy = self.db.q("INSERT INTO shifts(name,start,end,grace,deleted,copy_of,used_until) VALUES (?,?,?,?,1,?,?)",
                         (name, old["start"], old["end"], old["grace"], shift_id, today)).lastrowid
        self.db.q("UPDATE attendance SET shift_id=? WHERE shift_id=? AND day<?", (copy, shift_id, today))
        self.db.q("UPDATE shift_overrides SET shift_id=? WHERE shift_id=? AND day<?", (copy, shift_id, today))

    def delete_shift(self, shift_id: int) -> None:
        """Ngừng dùng một ca. Ca đã từng dùng được giữ lại dạng ẩn để các ngày cũ vẫn đọc đúng tên và giờ."""
        sh = self.db.row("SELECT * FROM shifts WHERE id=? AND COALESCE(deleted,0)=0", (shift_id,))
        if not sh:
            raise HRError(404, "Không tìm thấy ca")
        emps = [r["id"] for r in self.db.rows(
            "SELECT employee_id AS id FROM employee_shifts WHERE shift_id=? "
            "UNION SELECT id FROM employees WHERE shift_id=?", (shift_id, shift_id))]
        for emp_id in emps:
            self.db.set_employee_shift_ids(emp_id, [i for i in self.db.get_employee_shift_ids(emp_id) if i != shift_id])
        # Chỉ bỏ lịch xếp riêng của những ngày từ hôm nay trở đi mà người đó chưa chấm công;
        # ngày đã đi làm theo ca này thì giữ lịch để công vẫn được tính.
        self.db.q("DELETE FROM shift_overrides WHERE shift_id=? AND day>=? AND NOT EXISTS ("
                  "SELECT 1 FROM attendance a WHERE a.employee_id=shift_overrides.employee_id "
                  "AND a.day=shift_overrides.day)", (shift_id, date.today().isoformat()))
        used = (self.db.row("SELECT 1 FROM attendance WHERE shift_id=?", (shift_id,))
                or self.db.row("SELECT 1 FROM shift_overrides WHERE shift_id=?", (shift_id,))
                or self.db.row("SELECT 1 FROM shift_history WHERE ','||shift_ids||',' LIKE ?", (f"%,{shift_id},%",)))
        if not used:
            self.db.q("DELETE FROM shifts WHERE id=?", (shift_id,))
            return
        name, n = f"{sh['name']} (đã xoá)", 1
        while self.db.row("SELECT 1 FROM shifts WHERE name=?", (name,)):
            n += 1
            name = f"{sh['name']} (đã xoá {n})"
        self.db.q("UPDATE shifts SET deleted=1, name=? WHERE id=?", (name, shift_id))

    def set_override(self, emp_id: int, day: str, shift_id: int | None) -> None:
        try:
            day = date.fromisoformat(day).isoformat()
        except ValueError:
            raise HRError(422, "Ngày phải có dạng YYYY-MM-DD") from None
        if shift_id is None:
            old = self.db.row("SELECT shift_id FROM shift_overrides WHERE employee_id=? AND day=?", (emp_id, day))
            self.db.q("DELETE FROM shift_overrides WHERE employee_id=? AND day=?", (emp_id, day))
            try:  # trở về ca đang gán, ca đó cũng không được chồng ngày bên cạnh
                if old and self.is_workday(emp_id, date.fromisoformat(day)):
                    for s in self.shifts_for(emp_id, day):
                        self._check_neighbour_days(emp_id, day, s)
            except HRError:
                self.db.q("INSERT INTO shift_overrides(employee_id,day,shift_id) VALUES (?,?,?)", (emp_id, day, old["shift_id"]))
                raise
        else:
            self.validate_employee_shifts([shift_id])
            self._check_neighbour_days(emp_id, day, self.shift_by_id(shift_id))
            self.db.q("INSERT INTO shift_overrides(employee_id,day,shift_id) VALUES (?,?,?) "
                      "ON CONFLICT(employee_id,day) DO UPDATE SET shift_id=excluded.shift_id", (emp_id, day, shift_id))

    def _check_neighbour_days(self, emp_id: int, day: str, new: dict) -> None:
        """Ca xếp cho một ngày không được chồng hoặc sát ca của ngày trước và ngày sau (ca đêm kéo sang sáng hôm sau)."""
        d = date.fromisoformat(day)
        a0, a1 = shift_bounds(d, new["start"], new["end"])
        for other in (d - timedelta(days=1), d + timedelta(days=1)):
            if not self.is_workday(emp_id, other) or self.leave_on(emp_id, other.isoformat()):
                continue
            for s in self.shifts_for(emp_id, other.isoformat()):
                b0, b1 = shift_bounds(other, s["start"], s["end"])
                gap = ((b0 - a1) if other > d else (a0 - b1)).total_seconds() / 60
                if gap < MIN_DAY_GAP_MIN:
                    raise HRError(422, f"Ca '{new['name']}' ngày {d:%d/%m} " + ("bị chồng giờ với" if gap < 0 else "quá sát")
                                  + f" ca '{s['name']}' ngày {other:%d/%m}. Hai ca phải cách nhau ít nhất "
                                  f"{MIN_DAY_GAP_MIN} phút, hãy đổi ca ngày {other:%d/%m} trước")

    def _as_of(self, r: dict, day: str) -> dict:
        """Ca theo đúng giờ của ngày đó: ngày trước khi sửa giờ thì lấy bản giữ giờ cũ."""
        return self.db.row("SELECT * FROM shifts WHERE copy_of=? AND used_until>? ORDER BY used_until, id LIMIT 1",
                           (r["id"], day)) or r

    def shifts_for(self, emp_id: int, day: str) -> list[dict]:
        """Ca áp dụng cho 1 người trong 1 ngày: đổi ca riêng > ca được gán vào thời điểm đó > mặc định công ty."""
        ov = self.db.row(
            "SELECT s.* FROM shift_overrides o JOIN shifts s ON s.id=o.shift_id WHERE o.employee_id=? AND o.day=?",
            (emp_id, day),
        )
        if ov:
            return [self._shift_dict(self._as_of(ov, day))]
        past = self.db.assignment_on(emp_id, day)
        sids = past["ids"] if past else self.db.get_employee_shift_ids(emp_id)
        if sids:
            placeholders = ",".join("?" * len(sids))
            rows = self.db.rows(f"SELECT * FROM shifts WHERE id IN ({placeholders}) ORDER BY start, id", sids)
            if rows:
                return sorted((self._shift_dict(self._as_of(r, day)) for r in rows), key=lambda s: s["start"])
        s, e, g = self.default_shift
        overnight = e < s
        return [{
            "id": None,
            "name": "Mặc định",
            "start": s,
            "end": e,
            "start_str": f"{s // 60:02d}:{s % 60:02d}",
            "end_str": f"{e // 60:02d}:{e % 60:02d}",
            "grace": g,
            "overnight": overnight,
            "label": f"Mặc định {s // 60:02d}:{s % 60:02d}–{e // 60:02d}:{e % 60:02d}" + (" (+1)" if overnight else ""),
        }]

    def shift_for(self, emp_id: int, day: str) -> dict:
        """Ca áp dụng chính cho 1 người 1 ngày (giữ tương thích ngược)."""
        return self.shifts_for(emp_id, day)[0]

    def shift_by_id(self, shift_id: int | None) -> dict | None:
        """Đọc một ca theo mã, kể cả ca đã xoá (dùng cho các ngày cũ)."""
        r = self.db.row("SELECT * FROM shifts WHERE id=?", (shift_id,)) if shift_id is not None else None
        return self._shift_dict(r) if r else None

    # ================= ngày lễ =================
    def holidays(self) -> dict[str, str]:
        if self._holidays is None:
            self._holidays = {r["day"]: r["name"] for r in self.db.rows("SELECT * FROM holidays ORDER BY day")}
        return self._holidays

    def ensure_fixed_holidays(self, today: date | None = None) -> None:
        """Thêm sẵn ngày lễ cố định của năm nay và năm sau, mỗi năm một lần (xoá rồi thì không tạo lại).
        Chỉ thêm ngày chưa tới, để bảng lương đã tính không đổi."""
        today = today or date.today()
        for year in (today.year, today.year + 1):
            if self.db.get_meta(f"holidays_{year}"):
                continue
            for md, name in FIXED_HOLIDAYS:
                if f"{year}-{md}" > today.isoformat():
                    self.db.q("INSERT OR IGNORE INTO holidays(day,name) VALUES (?,?)", (f"{year}-{md}", name))
            self.db.set_meta(f"holidays_{year}", "1")
        self._holidays = None

    def list_holidays(self, year: int) -> list[dict]:
        return [{"day": d, "name": n} for d, n in self.holidays().items() if d.startswith(f"{year:04d}-")]

    def add_holidays(self, name: str, day_from: str, day_to: str = "") -> list[dict]:
        name = name.strip()
        if not name:
            raise HRError(422, "Tên ngày lễ không được trống")
        try:
            d1 = date.fromisoformat(day_from)
            d2 = date.fromisoformat(day_to) if day_to else d1
        except ValueError:
            raise HRError(422, "Ngày phải có dạng YYYY-MM-DD") from None
        if not 0 <= (d2 - d1).days <= 30:
            raise HRError(422, "Ngày kết thúc phải từ ngày bắt đầu trở đi, mỗi lần thêm tối đa 31 ngày")
        days = [(d1 + timedelta(days=i)).isoformat() for i in range((d2 - d1).days + 1)]
        for day in days:
            self.db.q("INSERT INTO holidays(day,name) VALUES (?,?) ON CONFLICT(day) DO UPDATE SET name=excluded.name",
                      (day, name))
        self._holidays = None
        return [{"day": d, "name": name} for d in days]

    def delete_holiday(self, day: str) -> bool:
        gone = self.db.q("DELETE FROM holidays WHERE day=?", (day,)).rowcount > 0
        self._holidays = None
        return gone

    # ================= tăng ca và tiền phạt muộn =================
    def overtime_rate(self, d: date) -> float:
        """Hệ số lương làm thêm giờ: ngày thường 150%, cuối tuần 200%, ngày lễ 300%."""
        return 3 if d.isoformat() in self.holidays() else 2 if d.weekday() >= 5 else 1.5

    def list_overtime(self, month: str, employee_id: int | None = None) -> list[dict]:
        try:
            d1, d2 = month_range(month)
        except ValueError:
            raise HRError(422, "Tháng phải có dạng YYYY-MM") from None
        rows = self.db.rows(
            "SELECT o.*, e.code, e.name, e.department, EXISTS(SELECT 1 FROM attendance a WHERE a.employee_id=o.employee_id "
            "AND a.day=o.day AND a.kind='IN') AS attended FROM overtime o JOIN employees e ON e.id=o.employee_id "
            "WHERE o.day>=? AND o.day<=?" + (" AND o.employee_id=?" if employee_id else "") + " ORDER BY o.day DESC, e.code",
            (d1.isoformat(), d2.isoformat()) + ((employee_id,) if employee_id else ()))
        for r in rows:
            r["hours"] = r.pop("minutes") / 60
            r["rate"] = self.overtime_rate(date.fromisoformat(r["day"]))
        return rows

    def set_overtime(self, emp_id: int, day: str, hours: float, note: str = "") -> dict:
        """Đăng ký giờ làm thêm của một người trong một ngày; đăng ký lại cùng ngày thì thay số giờ cũ."""
        emp = self.db.get_employee(emp_id)
        if not emp:
            raise HRError(404, "Không tìm thấy nhân viên")
        try:
            day = date.fromisoformat(day).isoformat()
        except ValueError:
            raise HRError(422, "Ngày phải có dạng YYYY-MM-DD") from None
        if not 0 < hours <= MAX_OVERTIME_HOURS or hours * 2 != int(hours * 2):
            raise HRError(422, f"Số giờ tăng ca phải từ 0,5 đến {MAX_OVERTIME_HOURS}, theo bước nửa giờ")
        if day < (emp.get("hire_date") or "")[:10]:
            raise HRError(422, "Ngày tăng ca trước ngày vào làm của nhân viên")
        left = self.employment(emp)[1]
        if left and day >= left:
            raise HRError(422, "Nhân viên đã nghỉ việc vào ngày này")
        self.db.q("INSERT INTO overtime(employee_id,day,minutes,note) VALUES (?,?,?,?) ON CONFLICT(employee_id,day) "
                  "DO UPDATE SET minutes=excluded.minutes, note=excluded.note", (emp_id, day, int(hours * 60), note.strip()))
        return next(r for r in self.list_overtime(day[:7], emp_id) if r["day"] == day)

    def delete_overtime(self, emp_id: int, day: str) -> bool:
        return self.db.q("DELETE FROM overtime WHERE employee_id=? AND day=?", (emp_id, day)).rowcount > 0

    def late_penalty_on(self, month: str) -> int:
        """Tiền phạt mỗi phút đi muộn áp dụng cho một tháng."""
        r = self.db.row("SELECT amount FROM penalty_history WHERE month_from<=? ORDER BY month_from DESC LIMIT 1", (month,))
        return r["amount"] if r else self.late_penalty

    def set_late_penalty(self, amount: int, month_from: str) -> None:
        """Đổi mức phạt từ một tháng trở đi, các tháng trước giữ mức cũ."""
        try:
            month_from = month_range(month_from)[0].strftime("%Y-%m")
        except ValueError:
            raise HRError(422, "Tháng phải có dạng YYYY-MM") from None
        if not 0 <= amount <= 1_000_000:
            raise HRError(422, "Tiền phạt mỗi phút từ 0 đến 1.000.000 đồng")
        self.db.q("DELETE FROM penalty_history WHERE month_from>?", (month_from,))
        self.db.q("INSERT INTO penalty_history(month_from,amount) VALUES (?,?) ON CONFLICT(month_from) "
                  "DO UPDATE SET amount=excluded.amount", (month_from, amount))

    # ================= ngày công =================
    def shift_credit(self, day: str, shift_id: int | None, in_ts: str | None, out_ts: str | None) -> float:
        """Công của một ca: 1, hoặc 0.5 khi thời gian làm trong giờ ca chưa được nửa ca.
        Chưa có lượt ra thì chưa biết làm bao lâu, tạm tính đủ (đã có nhãn "Thiếu giờ ra")."""
        if not in_ts:
            return 0
        if not out_ts:
            return 1
        s = self.shift_by_id(shift_id)
        start, end = shift_bounds(date.fromisoformat(day), *((s["start"], s["end"]) if s else self.default_shift[:2]))
        worked = min(end, datetime.fromisoformat(out_ts)) - max(start, datetime.fromisoformat(in_ts))
        return 0.5 if worked < (end - start) / 2 else 1

    def work_credits(self, emp_id: int, d1: date, d2: date) -> tuple[dict[str, float], int]:
        """({ngày đi làm: số công}, số ngày đi làm vào cuối tuần hoặc ngày lễ mà chưa được xếp ca, không tính công).
        Mỗi ngày nhiều nhất một công."""
        shifts: dict[tuple, dict] = {}
        for r in self.db.rows("SELECT day, shift_id, kind, ts FROM attendance WHERE employee_id=? AND day>=? AND day<=? "
                              "ORDER BY ts", (emp_id, d1.isoformat(), d2.isoformat())):
            s = shifts.setdefault((r["day"], r["shift_id"]), {})
            if r["kind"] == "OUT" or "IN" not in s:
                s[r["kind"]] = r["ts"]
        days: dict[str, float] = {}
        for (day, shift_id), s in shifts.items():
            if "IN" in s:
                days[day] = min(1, days.get(day, 0) + self.shift_credit(day, shift_id, s["IN"], s.get("OUT")))
        extra = [d for d in days if not self.is_workday(emp_id, date.fromisoformat(d))]
        for d in extra:
            del days[d]
        return days, len(extra)

    # ================= ngày phải đi làm =================
    def is_workday(self, emp_id: int, d: date) -> bool:
        """Thứ 2 đến thứ 6 trừ ngày lễ, hoặc ngày nghỉ được quản trị viên xếp ca riêng."""
        return (d.weekday() < 5 and d.isoformat() not in self.holidays()) or bool(self.db.row(
            "SELECT 1 FROM shift_overrides WHERE employee_id=? AND day=?", (emp_id, d.isoformat())))

    def work_days(self, emp_id: int, d1: date, d2: date) -> list[date]:
        return [d for d in (d1 + timedelta(days=i) for i in range((d2 - d1).days + 1)) if self.is_workday(emp_id, d)]

    def employment(self, emp: dict) -> tuple[str, str]:
        """(ngày vào làm, ngày không còn làm nữa hoặc ''). Chưa nhập ngày vào làm thì lấy ngày tạo hồ sơ,
        hoặc ngày chấm công đầu tiên nếu có công được ghi bù trước đó."""
        span = self.db.row("SELECT MIN(day) AS a, MAX(day) AS b FROM attendance WHERE employee_id=?", (emp["id"],))
        created = emp["created_at"][:10]
        joined = (emp.get("hire_date") or "")[:10] or min(created, span["a"] or created)
        if is_working(emp):
            return joined, ""
        if emp.get("left_on"):
            return joined, emp["left_on"]
        last = span["b"]  # hồ sơ đã khoá trước khi có cột left_on: coi như nghỉ sau ngày công cuối
        return joined, (date.fromisoformat(last) + timedelta(days=1)).isoformat() if last else created

    def _assigned_too_late(self, emp: dict, day: str, sh: dict) -> bool:
        """Ca được gán (hoặc hồ sơ được tạo) trong ngày, khi ca đó đã bắt đầu rồi: không thể tính vắng."""
        start = shift_bounds(date.fromisoformat(day), sh["start"], sh["end"])[0].isoformat()
        if emp["created_at"][:10] == day and start < emp["created_at"]:
            return True
        cur = self.db.assignment_on(emp["id"], day)
        if not cur or cur["set_at"][:10] != day or start >= cur["set_at"] or sh["id"] not in (cur["ids"] or [None]):
            return False
        prev = self.db.assignment_on(emp["id"], (date.fromisoformat(day) - timedelta(days=1)).isoformat())
        return not prev or prev["day_from"] == cur["day_from"] or sh["id"] not in (prev["ids"] or [None])

    def expected_shifts(self, emp: dict, day: str, employment: tuple[str, str] | None = None) -> list[dict]:
        """Các ca nhân viên phải đi trong ngày. Dùng chung cho Vắng ở tổng quan, bảng chấm công và bảng lương."""
        joined, left = employment or self.employment(emp)
        if day < joined or (left and day >= left):
            return []
        if not self.is_workday(emp["id"], date.fromisoformat(day)) or self.leave_on(emp["id"], day):
            return []
        worked = {r["shift_id"] for r in self.db.rows(
            "SELECT DISTINCT shift_id FROM attendance WHERE employee_id=? AND day=?", (emp["id"], day))}
        planned = self.shifts_for(emp["id"], day)
        if worked - {s["id"] for s in planned}:  # đã đi làm theo ca khác: không đòi thêm ca đang gán
            return [s for s in planned if s["id"] in worked]
        return [s for s in planned if s["id"] in worked or not self._assigned_too_late(emp, day, s)]

    def schedule(self, day_from: str, days: int, emp_ids: list[int]) -> list[dict]:
        d0 = date.fromisoformat(day_from)
        out = []
        for emp_id in emp_ids:
            row = {"employee_id": emp_id, "days": []}
            for i in range(days):
                d = (d0 + timedelta(days=i)).isoformat()
                shs = self.shifts_for(emp_id, d)
                leave = self.leave_on(emp_id, d)
                ov = self.db.row("SELECT 1 FROM shift_overrides WHERE employee_id=? AND day=?", (emp_id, d))
                label = " | ".join(s["label"] for s in shs)
                row["days"].append({"day": d, "shift": label, "shift_id": shs[0]["id"],
                                    "shift_ids": [s["id"] for s in shs],
                                    "leave": leave["type"] if leave else None,
                                    "weekend": (d0 + timedelta(days=i)).weekday() >= 5,
                                    "holiday": self.holidays().get(d), "override": bool(ov)})
            out.append(row)
        return out

    def calendar(self, emp_id: int, month: str, now: datetime | None = None) -> list[dict]:
        """Lịch tháng của một người: mỗi ngày có các ca và tình trạng chấm công từng ca.
        state của ca: ON_TIME | LATE | MISSING (đã tới giờ mà chưa chấm vào ca) | UPCOMING (chưa tới giờ)."""
        now = now or datetime.now()
        try:
            d1, d2 = month_range(month)
        except ValueError:
            raise HRError(422, "Tháng phải có dạng YYYY-MM") from None
        emp = self.db.get_employee(emp_id)
        joined, left = self.employment(emp)
        shifts = {r["id"]: self._shift_dict(r) for r in self.db.rows("SELECT * FROM shifts")}
        records: dict[str, dict] = {}
        for r in reversed(self.db.list_attendance(d1.isoformat(), d2.isoformat(), emp_id, limit=100000)):  # cũ trước
            s = records.setdefault(r["day"], {}).setdefault(r["shift_id"], {"in": None, "out": None})
            if r["kind"] == "OUT":
                s.update(out=r["ts"], minutes_early=r["minutes_off"] if r["status"] == "EARLY_LEAVE" else 0)
            elif not s["in"]:
                s.update({"in": r["ts"]}, minutes_late=r["minutes_off"] if r["status"] == "LATE" else 0,
                         state="LATE" if r["status"] == "LATE" else "ON_TIME")
        out = []
        for n in range(d2.day):
            d = d1 + timedelta(days=n)
            day, done = d.isoformat(), records.get(d.isoformat(), {})
            override = bool(self.db.row("SELECT 1 FROM shift_overrides WHERE employee_id=? AND day=?", (emp_id, day)))
            holiday = None if override else self.holidays().get(day)
            weekend = d.weekday() >= 5 and not override and not holiday
            leave = None if weekend or holiday else self.leave_on(emp_id, day)
            planned = self.shifts_for(emp_id, day)
            ids = {s["id"] for s in planned}
            # Ngày nghỉ, hoặc ngày cũ chấm theo ca khác ca đang gán: chỉ hiện ca đã chấm, không báo thiếu.
            if weekend or holiday or leave or day < joined or (left and day >= left) or set(done) - ids:
                planned = [s for s in planned if s["id"] in done]
            planned += [shifts.get(i) or {"id": i, "name": "Ca đã xoá", "start": 0, "end": 0, "start_str": "", "end_str": "",
                                          "overnight": False} for i in done if i not in ids]
            items = []
            for s in sorted(planned, key=lambda x: x["start"]):
                start_dt, end_dt = shift_bounds(d, s["start"], s["end"])
                late = now >= start_dt
                if late and s["id"] not in done and self._assigned_too_late(emp, day, s):
                    if now > end_dt:
                        continue
                    late = False  # vừa được gán khi ca đang chạy: chưa tính là thiếu
                item = {"name": s["name"], "start": s["start_str"], "end": s["end_str"], "overnight": s["overnight"],
                        "in": None, "out": None, "minutes_late": 0, "minutes_early": 0,
                        "state": "MISSING" if late else "UPCOMING"}
                item.update(done.get(s["id"], {}))
                items.append(item)
            # App hiện nguyên văn "Nghỉ: <leave>" khi không phải mã loại phép, nên tên ngày lễ đi cùng trường này
            out.append({"day": day, "weekend": weekend, "leave": holiday or (leave["type"] if leave else None),
                        "holiday": holiday, "override": override, "shifts": items})
        return out

    # ================= nghỉ phép =================
    def leave_on(self, emp_id: int, day: str) -> dict | None:
        return self.db.row("SELECT * FROM leave_requests WHERE employee_id=? AND status='APPROVED' "
                           "AND day_from<=? AND day_to>=?", (emp_id, day, day))

    def balance(self, emp_id: int, year: int | None = None) -> dict:
        year = year or date.today().year
        emp = self.db.row("SELECT annual_leave_days FROM employees WHERE id=?", (emp_id,))
        quota = float(emp["annual_leave_days"] if emp and emp["annual_leave_days"] is not None else 12)
        # Tính theo từng ngày làm việc trong năm: đơn vắt qua năm mới thì mỗi năm trừ phần của mình,
        # ngày có đi làm thì không mất phép.
        d1, d2 = max(date(year, 1, 1), self._hired(emp_id)), date(year, 12, 31)
        present = {r["day"] for r in self.db.rows(
            "SELECT DISTINCT day FROM attendance WHERE employee_id=? AND kind='IN' AND day>=? AND day<=?",
            (emp_id, d1.isoformat(), d2.isoformat()))}
        days: dict[str, set[str]] = {"APPROVED": set(), "PENDING": set()}
        for lv in self.db.rows("SELECT * FROM leave_requests WHERE employee_id=? AND type='ANNUAL' "
                               "AND status IN ('APPROVED','PENDING') AND day_from<=? AND day_to>=?",
                               (emp_id, d2.isoformat(), d1.isoformat())):
            a, b = max(d1, date.fromisoformat(lv["day_from"])), min(d2, date.fromisoformat(lv["day_to"]))
            days[lv["status"]] |= {d.isoformat() for d in self.work_days(emp_id, a, b)}
        used = len(days["APPROVED"] - present)
        pending = len(days["PENDING"] - days["APPROVED"] - present)
        return {"year": year, "quota": quota, "used": used, "pending": pending, "remaining": quota - used}

    def _hired(self, emp_id: int) -> date:
        """Ngày vào làm đã nhập ở hồ sơ; chưa nhập (hoặc nhập sai dạng) thì không giới hạn."""
        r = self.db.row("SELECT hire_date FROM employees WHERE id=?", (emp_id,))
        try:
            return date.fromisoformat((r["hire_date"] or "")[:10])
        except (TypeError, ValueError):
            return date.min

    def _check_hired(self, emp_id: int, day_from: date) -> None:
        hired = self._hired(emp_id)
        if day_from < hired:
            raise HRError(422, f"Nhân viên vào làm từ {hired:%d/%m/%Y}, không ghi nghỉ trước ngày đó")

    def create_leave(self, emp_id: int, ltype: str, day_from: str, day_to: str, reason: str = "") -> dict:
        if ltype not in LEAVE_TYPES:
            raise HRError(422, f"Loại nghỉ phải là một trong {list(LEAVE_TYPES)}")
        try:
            d1, d2 = date.fromisoformat(day_from), date.fromisoformat(day_to)
        except ValueError:
            raise HRError(422, "Ngày phải có dạng YYYY-MM-DD") from None
        if d2 < d1:
            raise HRError(422, "Ngày kết thúc phải từ ngày bắt đầu trở đi")
        self._check_hired(emp_id, d1)
        work = self.work_days(emp_id, d1, d2)
        days = len(work)
        if days == 0:
            raise HRError(422, "Khoảng ngày này toàn ngày nghỉ (cuối tuần hoặc ngày lễ)")
        if self.db.row("SELECT id FROM leave_requests WHERE employee_id=? AND status IN ('PENDING','APPROVED') "
                       "AND day_from<=? AND day_to>=?", (emp_id, day_to, day_from)):
            raise HRError(409, "Trùng với một đơn nghỉ khác")
        if ltype == "ANNUAL":
            for year in range(d1.year, d2.year + 1):
                need, b = sum(d.year == year for d in work), self.balance(emp_id, year)
                left = b["remaining"] - b["pending"]
                if need and left < need:
                    raise HRError(422, f"Không đủ phép năm {year}: còn {left:g} ngày, xin {need} ngày")
        cur = self.db.q("INSERT INTO leave_requests(employee_id,type,day_from,day_to,days,reason,created_at) "
                        "VALUES (?,?,?,?,?,?,?)", (emp_id, ltype, day_from, day_to, days, reason, now_iso()))
        return self.get_leave(cur.lastrowid)

    def _with_working_days(self, lv: dict | None) -> dict | None:
        """Tính lại số ngày nghỉ thật sự theo lịch hiện tại (ngày lễ thêm sau sẽ bớt đi), chỉ để hiển thị."""
        if lv:
            lv["days"] = len(self.work_days(lv["employee_id"], date.fromisoformat(lv["day_from"]),
                                            date.fromisoformat(lv["day_to"])))
        return lv

    def get_leave(self, leave_id: int) -> dict | None:
        return self._with_working_days(self.db.row(
            "SELECT l.*, e.name, e.code, e.department FROM leave_requests l "
            "JOIN employees e ON e.id=l.employee_id WHERE l.id=?", (leave_id,)))

    def list_leaves(self, status: str | None = None, employee_id: int | None = None,
                    department: str | None = None) -> list[dict]:
        sql = ("SELECT l.*, e.name, e.code, e.department FROM leave_requests l "
               "JOIN employees e ON e.id=l.employee_id WHERE 1=1")
        p: list = []
        if status:
            sql += " AND l.status=?"; p.append(status)
        if employee_id:
            sql += " AND l.employee_id=?"; p.append(employee_id)
        if department is not None:
            sql += " AND e.department=?"; p.append(department)
        return [self._with_working_days(r) for r in self.db.rows(sql + " ORDER BY l.created_at DESC, l.id DESC", p)]

    def decide_leave(self, leave_id: int, approve: bool, approver_id: int, note: str = "") -> dict:
        lv = self.get_leave(leave_id)
        if not lv:
            raise HRError(404, "Không tìm thấy đơn")
        if lv["status"] != "PENDING":
            raise HRError(409, "Đơn đã được xử lý")
        if approve and self.db.row("SELECT id FROM leave_requests WHERE employee_id=? AND id<>? AND status='APPROVED' "
                                   "AND day_from<=? AND day_to>=?",
                                   (lv["employee_id"], leave_id, lv["day_to"], lv["day_from"])):
            raise HRError(409, "Nhân viên đã có ngày nghỉ được duyệt trùng với đơn này, hãy từ chối đơn "
                               "hoặc xoá ngày nghỉ đã ghi trước")
        self.db.q("UPDATE leave_requests SET status=?, approver_id=?, note=?, decided_at=? WHERE id=?",
                  ("APPROVED" if approve else "REJECTED", approver_id, note, now_iso(), leave_id))
        return self.get_leave(leave_id)

    def cancel_leave(self, leave_id: int, emp_id: int) -> dict:
        lv = self.get_leave(leave_id)
        if not lv or lv["employee_id"] != emp_id:
            raise HRError(404, "Không tìm thấy đơn")
        if lv["status"] != "PENDING":
            raise HRError(409, "Chỉ huỷ được đơn đang chờ duyệt")
        self.db.q("UPDATE leave_requests SET status='CANCELLED', decided_at=? WHERE id=?", (now_iso(), leave_id))
        return self.get_leave(leave_id)

    def create_manual_leave(self, emp_id: int, ltype: str, day_from: str, day_to: str,
                            reason: str = "", approver_id: int = 1) -> dict:
        """Admin ghi nhận trực tiếp buổi/ngày nghỉ có phép (tự động APPROVED)."""
        if ltype not in LEAVE_TYPES:
            raise HRError(422, f"Loại nghỉ phải là một trong {list(LEAVE_TYPES)}")
        if not self.db.get_employee(emp_id):
            raise HRError(404, "Không tìm thấy nhân viên")
        try:
            d1, d2 = date.fromisoformat(day_from), date.fromisoformat(day_to)
        except ValueError:
            raise HRError(422, "Ngày phải có dạng YYYY-MM-DD") from None
        if d2 < d1:
            raise HRError(422, "Ngày kết thúc phải từ ngày bắt đầu trở đi")
        self._check_hired(emp_id, d1)
        same = self.db.row("SELECT status FROM leave_requests WHERE employee_id=? AND status IN ('APPROVED','PENDING') "
                           "AND day_from<=? AND day_to>=? ORDER BY status", (emp_id, day_to, day_from))
        if same and same["status"] == "APPROVED":
            raise HRError(409, "Nhân viên đã có ngày nghỉ phép trùng trong khoảng này")
        if same:
            raise HRError(409, "Nhân viên đang có đơn xin nghỉ chờ duyệt trùng ngày, hãy duyệt hoặc từ chối đơn đó")
        days = len(self.work_days(emp_id, d1, d2))
        if days == 0:
            raise HRError(422, "Khoảng ngày này toàn ngày nghỉ (cuối tuần hoặc ngày lễ), không cần ghi nghỉ")
        now = now_iso()
        cur = self.db.q(
            "INSERT INTO leave_requests(employee_id,type,day_from,day_to,days,reason,status,approver_id,created_at,decided_at) "
            "VALUES (?,?,?,?,?,?,'APPROVED',?,?,?)",
            (emp_id, ltype, day_from, day_to, days, reason, approver_id, now, now),
        )
        return self.get_leave(cur.lastrowid)

    def delete_leave(self, leave_id: int) -> bool:
        return self.db.delete_leave(leave_id)

    def leave_days_in(self, emp_id: int, d1: date, d2: date) -> dict[str, str]:
        """{ngày: loại} các ngày làm việc nghỉ có duyệt trong [d1, d2], không tính trước ngày vào làm."""
        d1 = max(d1, self._hired(emp_id))
        out: dict[str, str] = {}
        left = self.employment(self.db.get_employee(emp_id))[1]
        for lv in self.db.rows("SELECT * FROM leave_requests WHERE employee_id=? AND status='APPROVED' "
                               "AND day_from<=? AND day_to>=?", (emp_id, d2.isoformat(), d1.isoformat())):
            a = max(d1, date.fromisoformat(lv["day_from"]))
            b = min(d2, date.fromisoformat(lv["day_to"]))
            for d in self.work_days(emp_id, a, b):
                if not left or d.isoformat() < left:
                    out[d.isoformat()] = lv["type"]
        return out

    def out_overdue(self, day: str, shift_id: int | None, now: datetime, emp_id: int) -> bool:
        """Đã hết hạn kết thúc ca (sau giờ hết ca 3 tiếng, cộng giờ tăng ca đã đăng ký) mà ca vẫn chưa có lượt ra."""
        s = self.shift_by_id(shift_id)
        start, end = (s["start"], s["end"]) if s else self.default_shift[:2]
        ot = self.db.row("SELECT minutes FROM overtime WHERE employee_id=? AND day=?", (emp_id, day))
        return now > shift_bounds(date.fromisoformat(day), start, end)[1] + timedelta(
            minutes=AFTER_SHIFT_OUT_MIN + (ot["minutes"] if ot else 0))

    # ================= bảng lương =================
    def payroll(self, month: str, today: date | None = None, employee_id: int | None = None,
                department: str | None = None) -> list[dict]:
        """Lương tháng = lương ngày × ngày hưởng lương + phụ cấp theo ngày hưởng lương + tiền tăng ca − phạt đi muộn.
        Ngày hưởng lương = ngày công + phép có lương + ngày lễ. Lương ngày = lương cơ bản / ngày công chuẩn
        (số ngày thứ 2 - thứ 6 của tháng, gồm cả ngày lễ). Phụ cấp nhiều nhất bằng mức tháng.
        Làm dưới nửa ca = nửa công, khi đó không phạt đi muộn thêm. Cuối tuần, ngày lễ chỉ tính công khi được xếp ca.
        Tiền tăng ca = lương ngày / 8 × số giờ đăng ký × 150% (ngày thường), 200% (cuối tuần), 300% (ngày lễ),
        chỉ trả cho ngày có chấm công vào ca.
        Mức lương và mức phạt muộn lấy theo tháng (salary_history, penalty_history). Ca thiếu lượt kết thúc được đếm ở missing_out để quản trị viên xem lại.
        Người đã nghỉ việc vẫn có tên ở những tháng họ có công hoặc phép có lương."""
        d1, d2 = month_range(month)
        # Hôm nay chỉ tính vắng khi ca đã hết; xem theo ngày cụ thể thì tính trọn ngày đó
        now = datetime.combine(today + timedelta(days=1), datetime.min.time()) if today else datetime.now()
        today = today or now.date()
        standard = len(weekdays_between(d1, d2))
        upto = min(d2, today)  # tháng đang chạy: chỉ tính vắng tới hôm nay
        sql, p = "SELECT * FROM employees WHERE 1=1", []
        if employee_id:
            sql += " AND id=?"; p.append(employee_id)
        if department is not None:
            sql += " AND department=?"; p.append(department)
        rate = self.late_penalty_on(month)
        overtime: dict[int, list[dict]] = {}
        for r in self.list_overtime(month, employee_id):
            overtime.setdefault(r["employee_id"], []).append(r)
        out = []
        for e in self.db.rows(sql + " ORDER BY code", p):
            joined, left = span = self.employment(e)
            recs = self.db.rows("SELECT day, kind, shift_id, status, minutes_off FROM attendance WHERE employee_id=? "
                                "AND day>=? AND day<=?", (e["id"], d1.isoformat(), d2.isoformat()))
            att = [r for r in recs if r["kind"] == "IN"]
            outs = {(r["day"], r["shift_id"]) for r in recs if r["kind"] == "OUT"}
            missing_out = sum(1 for k in {(r["day"], r["shift_id"]) for r in att} - outs if self.out_overdue(*k, now, e["id"]))
            present = {a["day"] for a in att}
            credits, unscheduled = self.work_credits(e["id"], d1, d2)
            worked = sum(credits.values())
            ots = overtime.get(e["id"], [])
            ot_paid = [r for r in ots if r["attended"]]
            # Ngày nghỉ đi làm theo giờ tăng ca đã đăng ký: trả theo giờ, không cần nhắc xếp ca
            unscheduled -= len({r["day"] for r in ot_paid} - credits.keys())
            late_min = sum(a["minutes_off"] for a in att if a["status"] == "LATE" and credits.get(a["day"]) == 1)
            leaves = {d: t for d, t in self.leave_days_in(e["id"], d1, d2).items() if not left or d < left}
            paid_leave = sum(1 for d, t in leaves.items() if t in PAID_LEAVE and d not in present)
            unpaid_leave = sum(1 for d, t in leaves.items() if t not in PAID_LEAVE and d not in present)
            holidays = 0
            for d in self.holidays():
                if d1.isoformat() <= d <= upto.isoformat() and joined <= d and (not left or d < left) \
                        and date.fromisoformat(d).weekday() < 5:
                    lv = self.leave_on(e["id"], d)  # đang nghỉ không lương thì ngày lễ cũng không có lương
                    holidays += not lv or lv["type"] in PAID_LEAVE
            if left and not present and not paid_leave and not holidays:
                continue
            absent = 0
            for d in self.work_days(e["id"], d1, upto):
                if d.isoformat() in present:
                    continue
                ends = [shift_bounds(d, s["start"], s["end"])[1] for s in self.expected_shifts(e, d.isoformat(), span)]
                absent += bool(ends) and max(ends) < now
            pay = self.db.salary_on(e["id"], month)
            base, daily = pay["base_salary"], pay["base_salary"] / standard
            paid_days = worked + paid_leave + holidays
            allowance = round(pay["allowance"] * min(1, paid_days / standard))
            penalty = late_min * rate
            ot_pay = round(sum(daily / HOURS_PER_DAY * r["hours"] * r["rate"] for r in ot_paid))
            net = max(0, round((daily * paid_days + allowance + ot_pay - penalty) / 1000) * 1000)
            out.append({"employee_id": e["id"], "code": e["code"], "name": e["name"], "department": e["department"],
                        "standard_days": standard, "days_present": worked, "paid_leave": paid_leave + holidays,
                        "holidays": holidays, "half_days": sum(1 for c in credits.values() if c < 1),
                        "unscheduled_days": unscheduled,
                        "unpaid_leave": unpaid_leave, "absent": absent, "late_minutes": late_min,
                        "base_salary": base, "allowance": allowance, "allowance_full": pay["allowance"], "daily_rate": round(daily),
                        "overtime_hours": sum(r["hours"] for r in ot_paid), "overtime_pay": ot_pay,
                        "overtime_unpaid_hours": sum(r["hours"] for r in ots if not r["attended"]),
                        "late_penalty_rate": rate, "late_penalty": penalty, "net_salary": net, "missing_out": missing_out})
        return out


def today_iso() -> str:
    return datetime.now().date().isoformat()
