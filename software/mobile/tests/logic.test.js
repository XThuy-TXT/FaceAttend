// Chạy: node --test "software/mobile/tests/*.test.js"
const test = require("node:test");
const assert = require("node:assert");
const L = require("../js/logic.js");
const now = new Date("2026-12-28T10:00:00");

test("timeAgo: phút, giờ, ngày và thiết bị chưa từng kết nối", () => {
  assert.equal(L.timeAgo("2026-12-28T09:59:30", now), "vừa xong");
  assert.equal(L.timeAgo("2026-12-28T09:45:00", now), "15 phút trước");
  assert.equal(L.timeAgo("2026-12-28T07:00:00", now), "3 giờ trước");
  assert.equal(L.timeAgo("2026-12-25T10:00:00", now), "3 ngày trước");
  assert.equal(L.timeAgo(null, now), "chưa từng kết nối");
});

test("deviceView: không đoán trạng thái khi server không trả online", () => {
  assert.equal(L.deviceView({ id: "a" }, now).label, "Không rõ");
  assert.equal(L.deviceView({ id: "a", online: true }, now).label, "Đang kết nối");
  assert.equal(L.deviceView({ id: "a", online: false }, now).tone, "err");
  assert.equal(L.deviceView({ id: "a", kind: "station", door: "OPEN" }, now).door, "Cửa đang mở");
  assert.equal(L.deviceView({ id: "a", kind: "camera", door: null }, now).door, "");
});

test("doorCards: ghép khu vực với trạm, khu vực chưa gắn trạm thì không mở được", () => {
  const c = L.doorCards(
    [{ id: 1, name: "Cửa chính", device_id: "s1" }, { id: 2, name: "Kho", device_id: "" }],
    [{ id: "s1", kind: "station", online: true, door: "CLOSED" }], now);
  assert.deepEqual([c[0].can_open, c[0].label, c[0].door], [true, "Đang kết nối", "Cửa đang đóng"]);
  assert.deepEqual([c[1].can_open, c[1].label], [false, "Chưa gắn trạm"]);
});

test("commandView: chỉ báo đã mở khi DONE", () => {
  for (const s of ["PENDING", "SENT"]) {
    const v = L.commandView({ status: s, zone: "Cửa chính" });
    assert.equal(v.done, false);
    assert.ok(!v.text.includes("Đã mở"));
  }
  assert.equal(L.commandView({ status: "DONE", zone: "Cửa chính" }).text, "Đã mở Cửa chính");
  assert.equal(L.commandView({ status: "FAILED", zone: "Kho", message: "Trạm mất kết nối" }).text, "Không mở được Kho: Trạm mất kết nối");
});

test("httpMessage: mất mạng, server cũ, lỗi có nội dung", () => {
  assert.match(L.httpMessage(0), /Không kết nối/);
  assert.match(L.httpMessage(404, "Not Found"), /chưa có chức năng/);
  assert.equal(L.httpMessage(404, "Không tìm thấy khu vực"), "Không tìm thấy khu vực");
  assert.equal(L.httpMessage(422, [{ msg: "x" }]), "Server báo lỗi (mã 422)");
});

test("shiftDay: qua tháng và qua năm", () => {
  assert.equal(L.shiftDay("2026-12-31", 1), "2027-01-01");
  assert.equal(L.shiftDay("2026-03-01", -1), "2026-02-28");
});

test("logView: mở từ xa và quẹt thẻ", () => {
  assert.equal(L.logView({ method: "REMOTE", result: "GRANTED" }).who, "Mở từ xa");
  assert.equal(L.logView({ method: "RFID", result: "DENIED", uid: "01:02" }).who, "Thẻ 01:02");
  assert.equal(L.logView({ method: "DOOR", result: "FORCED" }).label, "Cửa bị cạy");
});

test("normalizeServer: thêm http và cổng 8000, https giữ nguyên, sai thì null", () => {
  assert.equal(L.normalizeServer(" 192.168.1.10 "), "http://192.168.1.10:8000");
  assert.equal(L.normalizeServer("192.168.1.10:9000/m/"), "http://192.168.1.10:9000");
  assert.equal(L.normalizeServer("https://abc.example.com"), "https://abc.example.com");
  assert.equal(L.normalizeServer(""), null);
  assert.equal(L.normalizeServer("a b"), null);
});

test("timesText: hiện số phút về sớm", () => {
  assert.equal(L.timesText({ in: "2026-12-28T08:00:00", out: "2026-12-28T16:30:00", minutes_early: 30 }), "08:00 – 16:30 · về sớm 30 phút");
  assert.equal(L.timesText({ in: null, out: null }), "");
});

test("leaveView: một ngày, nhiều ngày và trạng thái", () => {
  const l = { type: "ANNUAL", status: "PENDING", day_from: "2026-12-28", day_to: "2026-12-29", days: 2 };
  assert.deepEqual([L.leaveView(l).what, L.leaveView(l).label], ["Phép năm, 2 ngày (28/12 – 29/12)", "Chờ duyệt"]);
  assert.equal(L.leaveView({ ...l, type: "SICK", day_to: l.day_from, days: 1 }).what, "Nghỉ ốm, 1 ngày (28/12)");
});

test("calendarDay: màu theo tình trạng, chi tiết giờ, ngày nghỉ", () => {
  const s = { name: "Ca sáng", start: "06:00", end: "14:00", overnight: false, in: null, out: null, minutes_late: 0, minutes_early: 0, state: "UPCOMING" };
  const day = (x, d) => L.calendarDay({ day: "2026-12-28", weekend: false, leave: null, override: false, shifts: [{ ...s, ...x }], ...d });
  const up = day({});
  assert.equal(up.title, "Thứ Hai 28/12/2026");
  assert.deepEqual([up.chips, up.items[0].hours, up.items[0].lines], [[{ text: "Sáng", tone: "muted" }], "06:00 – 14:00", []]);
  assert.equal(day({ state: "MISSING" }).chips[0].tone, "err");
  assert.equal(day({ state: "ON_TIME", in: "2026-12-28T05:58:00" }).chips[0].tone, "ok");
  const late = day({ state: "LATE", in: "2026-12-28T06:12:00", minutes_late: 12 });
  assert.equal(late.chips[0].tone, "warn");
  assert.deepEqual(late.items[0].lines, [["Vào ca", "06:12 (muộn 12 phút)"], ["Kết thúc ca", "Chưa có"]]);
  assert.deepEqual([day({}, { leave: "ANNUAL", shifts: [] }).chips[0].text, day({}, { leave: "ANNUAL", shifts: [] }).off.detail], ["Nghỉ phép", "Nghỉ: Phép năm"]);
  assert.equal(day({}, { weekend: true, shifts: [] }).off.detail, "Nghỉ cuối tuần");
});

test("leadingBlanks: tuần bắt đầu từ thứ Hai", () => {
  assert.equal(L.leadingBlanks("2026-06-01"), 0); // thứ Hai
  assert.equal(L.leadingBlanks("2026-11-01"), 6); // Chủ nhật
});

test("payslipRows: định dạng tiền, dòng cuối là thực lĩnh", () => {
  const r = L.payslipRows({ base_salary: 22000000, daily_rate: 956522, days_present: 3, standard_days: 23, paid_leave: 2, unpaid_leave: 0,
    absent: 1, allowance: 1000000, late_minutes: 20, late_penalty: 20000, net_salary: 5763000 });
  assert.deepEqual(r[r.length - 1], ["Thực lĩnh", "5.763.000 ₫"]);
  assert.deepEqual(r[7], ["Trừ đi muộn 20 phút", "-20.000 ₫"]);
  assert.ok(!r.some(([k]) => k.startsWith("Tăng ca")));
  assert.deepEqual(L.payslipRows({ overtime_hours: 2.5, overtime_pay: 450000 })[7], ["Tăng ca 2.5 giờ", "450.000 ₫"]);
  assert.equal(L.formatMoney(-0), "0 ₫");
});

test("shiftMonth: qua năm", () => {
  assert.equal(L.shiftMonth("2026-12", 1), "2027-01");
  assert.equal(L.shiftMonth("2026-01", -1), "2025-12");
});
