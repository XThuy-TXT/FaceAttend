/* Hàm thuần của App (không đụng DOM, không gọi mạng) -> kiểm thử được bằng Node. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.MobileLogic = factory();
})(typeof self !== "undefined" ? self : this, function () {
  const KIND_VI = { station: "Trạm cửa", camera: "Camera", other: "Thiết bị" };

  function timeAgo(iso, now) {
    if (!iso) return "chưa từng kết nối";
    const s = Math.max(0, Math.round((now - new Date(iso)) / 1000));
    if (s < 60) return "vừa xong";
    if (s < 3600) return Math.floor(s / 60) + " phút trước";
    if (s < 86400) return Math.floor(s / 3600) + " giờ trước";
    return Math.floor(s / 86400) + " ngày trước";
  }

  /* Trạng thái thiết bị để hiển thị. Server cũ không trả "online" -> ghi "Không rõ", không tự đoán. */
  function deviceView(d, now) {
    const online = typeof d.online === "boolean" ? d.online : null;
    return {
      id: d.id,
      title: d.zone || (d.name && d.name !== d.id ? d.name : d.id),
      kind: KIND_VI[d.kind] || KIND_VI.other,
      label: online === null ? "Không rõ" : online ? "Đang kết nối" : "Mất kết nối",
      tone: online === null ? "muted" : online ? "ok" : "err",
      seen: online ? "" : timeAgo(d.last_seen, now),
      door: { OPEN: "Cửa đang mở", CLOSED: "Cửa đang đóng" }[d.door] || (d.kind === "station" ? "Chưa rõ cửa đóng hay mở" : ""),
    };
  }

  /* Ghép khu vực với trạm của nó cho màn hình Cửa. */
  function doorCards(zones, devices, now) {
    return zones.map((z) => {
      const dev = devices.find((d) => z.device_id && d.id === z.device_id) || null;
      const v = dev ? deviceView(dev, now) : null;
      return {
        zone_id: z.id, name: z.name, device_id: z.device_id || "",
        can_open: !!z.device_id,
        label: !z.device_id ? "Chưa gắn trạm" : v ? v.label : "Chưa từng kết nối",
        tone: !z.device_id ? "muted" : v ? v.tone : "err",
        door: v ? v.door : "",
      };
    });
  }

  /* Trạng thái lệnh mở cửa -> thông báo. Chỉ nói "đã mở" khi trạm xác nhận (DONE). */
  function commandView(c) {
    const at = c.zone ? " " + c.zone : "";
    if (c.status === "DONE") return { done: true, tone: "ok", text: "Đã mở" + at };
    if (c.status === "FAILED") return { done: true, tone: "err", text: "Không mở được" + at + (c.message ? ": " + c.message : "") };
    if (c.status === "SENT") return { done: false, tone: "info", text: "Đã gửi lệnh tới trạm, đang chờ trạm xác nhận…" };
    return { done: false, tone: "info", text: "Đang gửi lệnh mở cửa…" };
  }

  function httpMessage(status, detail) {
    if (status === 0) return "Không kết nối được server. Kiểm tra điện thoại cùng WiFi với máy chạy server.";
    if (status === 404 && (!detail || detail === "Not Found")) return "Server chưa có chức năng này. Hãy cập nhật bản server mới.";
    if (typeof detail === "string" && detail) return detail;
    return "Server báo lỗi (mã " + status + ")";
  }

  /* "192.168.1.10" -> "http://192.168.1.10:8000"; https giữ nguyên cổng; chuỗi không hợp lệ -> null. */
  function normalizeServer(text) {
    let s = String(text || "").trim();
    if (!s || /\s/.test(s)) return null;
    if (!/^https?:\/\//i.test(s)) s = "http://" + s;
    let u;
    try { u = new URL(s); } catch (_) { return null; }
    if (!u.hostname) return null;
    if (u.protocol === "http:" && !u.port && !/^http:\/\/[^/]+:80(\/|$)/i.test(s)) u.port = "8000";
    return u.origin;
  }

  /* "08:00 – 16:30 · về sớm 30 phút" */
  function timesText(r) {
    if (!r.in && !r.out) return "";
    const t = (iso) => (iso ? iso.slice(11, 16) : "--:--");
    return `${t(r.in)} – ${t(r.out)}` + (r.minutes_early ? ` · về sớm ${r.minutes_early} phút` : "");
  }

  function shiftDay(iso, delta) {
    const [y, m, d] = iso.split("-").map(Number);
    const t = new Date(Date.UTC(y, m - 1, d + delta));
    return t.toISOString().slice(0, 10);
  }

  function logView(l) {
    const map = {
      GRANTED: ["Mở cửa", "ok"], DENIED: ["Từ chối", "err"], FAILED: ["Lệnh thất bại", "err"],
      PENDING: ["Đang chờ", "muted"], NEED_PIN: ["Chờ PIN", "muted"], NEED_FACE: ["Chờ khuôn mặt", "muted"],
      FORCED: ["Cửa bị cạy", "err"], CLOSED: ["Đóng cửa", "muted"], OPEN: ["Cửa mở", "muted"],
    };
    const [label, tone] = map[l.result] || [l.result || "", "muted"];
    const who = l.method === "REMOTE" ? "Mở từ xa" : l.name || (l.uid ? "Thẻ " + l.uid : "Cảm biến cửa");
    return { label, tone, who, zone: l.zone || l.device_id || "", reason: l.reason || "" };
  }

  const LEAVE_VI = { ANNUAL: "Phép năm", SICK: "Nghỉ ốm", PERSONAL: "Việc riêng", UNPAID: "Không lương" };
  const LEAVE_STATUS = { PENDING: ["Chờ duyệt", "warn"], APPROVED: ["Đã duyệt", "ok"], REJECTED: ["Từ chối", "err"], CANCELLED: ["Đã huỷ", "muted"] };
  const dm = (iso) => iso.slice(8, 10) + "/" + iso.slice(5, 7);

  /* Một đơn nghỉ -> chữ hiển thị. */
  function leaveView(l) {
    const [label, tone] = LEAVE_STATUS[l.status] || [l.status || "", "muted"];
    const range = l.day_from === l.day_to ? dm(l.day_from) : `${dm(l.day_from)} – ${dm(l.day_to)}`;
    return { label, tone, what: `${LEAVE_VI[l.type] || l.type}, ${l.days} ngày (${range})`, reason: l.reason || "", note: l.note || "" };
  }

  const WEEKDAYS = ["Chủ nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];
  const weekday = (iso) => new Date(iso + "T00:00:00Z").getUTCDay();
  const SHIFT_STATE = { ON_TIME: ["Đúng giờ", "ok"], LATE: ["Đi muộn", "warn"], MISSING: ["Chưa chấm công", "err"], UPCOMING: ["Chưa đến giờ", "muted"] };

  /* Số ô trống trước ngày 1 khi tuần bắt đầu từ thứ Hai. */
  const leadingBlanks = (iso) => (weekday(iso) + 6) % 7;

  /* Một ngày trong lịch tháng -> nhãn trong ô (chips) và chi tiết khi bấm vào (items). */
  function calendarDay(d) {
    const off = d.leave ? { text: "Nghỉ phép", tone: "info", detail: "Nghỉ: " + (LEAVE_VI[d.leave] || d.leave) }
      : d.weekend ? { text: "Nghỉ", tone: "muted", detail: "Nghỉ cuối tuần" } : null;
    const items = d.shifts.map((s) => {
      const [label, tone] = SHIFT_STATE[s.state] || ["Thiếu giờ vào ca", "err"], lines = [];
      if (s.in || s.out) {
        lines.push(["Vào ca", s.in ? s.in.slice(11, 16) + (s.minutes_late ? ` (muộn ${s.minutes_late} phút)` : "") : "Chưa có"]);
        lines.push(["Kết thúc ca", s.out ? s.out.slice(11, 16) + (s.minutes_early ? ` (về sớm ${s.minutes_early} phút)` : "") : "Chưa có"]);
      }
      return { name: s.name, hours: s.start ? `${s.start} – ${s.end}${s.overnight ? " hôm sau" : ""}` : "", label, tone, lines };
    });
    const chips = items.map((i) => ({ text: i.name.replace(/^Ca\s+(.)/, (_, c) => c.toUpperCase()), tone: i.tone }));
    if (off && !items.length) chips.push(off);
    const [y, m, n] = d.day.split("-");
    const title = `${WEEKDAYS[weekday(d.day)]} ${n}/${m}/${y}`;
    return { title, off, items, chips, override: d.override,
      aria: [title, ...items.map((i) => `${i.name} ${i.label}`), off && off.detail].filter(Boolean).join(", ") };
  }

  function formatMoney(n) {
    const v = Math.round(+n || 0);
    return (v < 0 ? "-" : "") + String(Math.abs(v)).replace(/\B(?=(\d{3})+(?!\d))/g, ".") + " ₫";
  }

  /* Phiếu lương -> các dòng [tên, giá trị]; dòng cuối là thực lĩnh. */
  function payslipRows(p) {
    return [
      ["Lương cơ bản", formatMoney(p.base_salary)],
      ["Lương một ngày công", formatMoney(p.daily_rate)],
      ["Ngày có mặt", `${p.days_present}/${p.standard_days}`],
      ["Nghỉ có lương", `${p.paid_leave} ngày`],
      ["Nghỉ không lương", `${p.unpaid_leave} ngày`],
      ["Vắng không phép", `${p.absent} ngày`],
      ["Phụ cấp", formatMoney(p.allowance)],
      ...(p.overtime_hours ? [[`Tăng ca ${p.overtime_hours} giờ`, formatMoney(p.overtime_pay)]] : []),
      [`Trừ đi muộn ${p.late_minutes} phút`, formatMoney(-p.late_penalty)],
      ["Thực lĩnh", formatMoney(p.net_salary)],
    ];
  }

  function shiftMonth(month, delta) {
    const [y, m] = month.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1 + delta, 1)).toISOString().slice(0, 7);
  }

  return { leaveView, calendarDay, leadingBlanks, formatMoney, payslipRows, shiftMonth, timeAgo, deviceView, doorCards, commandView, httpMessage, shiftDay, logView, normalizeServer, timesText };
});
