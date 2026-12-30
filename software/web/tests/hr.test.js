// Unit test hàm thuần của phân hệ quản lý nhân viên (v2)
const test = require("node:test");
const assert = require("node:assert");
const U = require("../js/utils.js");

test("định dạng tiền VND", () => {
  assert.strictEqual(U.formatMoney(12500000), "12.500.000 ₫");
  assert.strictEqual(U.formatMoney(0), "0 ₫");
  assert.strictEqual(U.formatMoney(-20000), "-20.000 ₫");
  assert.strictEqual(U.formatMoney("999"), "999 ₫");
});

test("phân quyền màn hình theo vai trò", () => {
  assert.ok(U.canSee("ADMIN", "iot"));
  assert.ok(U.canSee("ADMIN", "admins"));
  assert.ok(U.canSee("ADMIN", "payroll") && U.canSee("ADMIN", "leaves"));
  assert.ok(!U.canSee("ADMIN", "me"));
  assert.deepStrictEqual(U.viewsFor("EMPLOYEE"), []);
  assert.ok(!U.canSee("HACKER", "admins"));
});

test("chuẩn hoá UID thẻ RFID giống server", () => {
  assert.strictEqual(U.normalizeUid("1:2:3:4"), "01:02:03:04");
  assert.strictEqual(U.normalizeUid("c0 ff ee 99"), "C0:FF:EE:99");
  assert.strictEqual(U.normalizeUid("01020304"), "01:02:03:04");
  assert.strictEqual(U.normalizeUid("123"), "");
  assert.ok(U.validateEmployee({ code: "NV1", name: "A", rfid_uid: "xyz" }).rfid_uid);
});

test("cộng dồn bảng lương", () => {
  const rows = [
    { net_salary: 5763000, allowance: 1000000, overtime_pay: 300000, late_penalty: 20000, base_salary: 22000000 },
    { net_salary: 0, allowance: 0, late_penalty: 0, base_salary: 0 },
  ];
  assert.deepStrictEqual(U.payrollTotals(rows), { net: 5763000, allowance: 1000000, overtime: 300000, penalty: 20000, missing: 1 });
  assert.deepStrictEqual(U.payrollTotals([]), { net: 0, allowance: 0, overtime: 0, penalty: 0, missing: 0 });
});

test("kiểm tra lương và phụ cấp", () => {
  assert.deepStrictEqual(U.validateSalary({ base_salary: "18000000", allowance: "" }), {});
  assert.ok(U.validateSalary({ base_salary: "", allowance: "0" }).base_salary);
  assert.ok(U.validateSalary({ base_salary: "-1", allowance: "0" }).base_salary);
  assert.ok(U.validateSalary({ base_salary: "1", allowance: "1.5" }).allowance);
});

test("PIN", () => {
  assert.strictEqual(U.validatePin("1234"), "");
  assert.ok(U.validatePin("12"));
  assert.ok(U.validatePin("12a4"));
});

test("đếm ngày làm việc và kiểm tra đơn nghỉ", () => {
  assert.strictEqual(U.weekdaysBetween("2026-12-14", "2026-12-20"), 5);
  assert.strictEqual(U.weekdaysBetween("2026-12-19", "2026-12-20"), 0);
  assert.deepStrictEqual(U.validateLeave({ type: "SICK", day_from: "2026-12-14", day_to: "2026-12-15" }, "2026-12-14"), {});
  assert.ok(U.validateLeave({ type: "ANNUAL", day_from: "2026-12-16", day_to: "2026-12-15" }).day_to);
  assert.ok(U.validateLeave({ type: "ANNUAL", day_from: "2026-12-19", day_to: "2026-12-20" }).day_to);
  assert.ok(U.validateLeave({ type: "ANNUAL", day_from: "2026-12-01", day_to: "2026-12-02" }, "2026-12-10").day_from);
  assert.ok(U.validateLeave({ type: "X" }).type);
});

test("nhãn tiếng Việt", () => {
  assert.strictEqual(U.leaveTypeLabel("ANNUAL"), "Phép năm");
  assert.strictEqual(U.leaveStatusClass("PENDING"), "warn");
  assert.strictEqual(U.contractLabel("PROBATION"), "Thử việc");
  assert.strictEqual(U.roleLabel("MANAGER"), "Trưởng phòng");
  assert.strictEqual(U.accessLabel("NEED_FACE"), "Chờ khuôn mặt");
  assert.strictEqual(U.accessClass("FORCED"), "err");
  assert.strictEqual(U.accessLabel("CLOSED"), "Đóng cửa");
  const res = (o, a) => ({ recognized: true, employee: { name: "An" }, attendance: { recorded: false, shift: "Ca sáng", ...a }, ...o });
  assert.match(U.recognitionMessage(res({ door_opened: true }, { reason: "too_early_out" })).text, /đã mở cửa, không ghi thêm công/);
  assert.match(U.recognitionMessage(res({}, { reason: "not_checked_in", missed_in: true })).text, /quản trị viên ghi bù/);
  assert.match(U.recognitionMessage(res({}, { reason: "not_checked_in" })).text, /chưa thể kết thúc ca/);
  assert.strictEqual(U.minToHHMM(485), "08:05");
});

test("missingSetup: báo bước còn thiếu, bỏ qua người đã nghỉ", () => {
  const full = { active: 1, department: "Kỹ thuật", shift_ids: [1], faces: 3, base_salary: 1 };
  assert.deepEqual(U.missingSetup(full), []);
  assert.deepEqual(U.missingSetup({ active: 1, shift_ids: [], faces: 0, base_salary: 0 }), ["phòng ban", "ca làm", "khuôn mặt", "lương"]);
  assert.deepEqual(U.missingSetup({ active: 0 }), []);
  assert.deepEqual(U.missingSetup({ active: 1, contract_type: "RESIGNED" }), []);
});

test("đã nghỉ việc theo hợp đồng hoặc trạng thái thì không còn là đang làm", () => {
  assert.strictEqual(U.isWorking({ active: 1, contract_type: "FULL_TIME" }), true);
  assert.strictEqual(U.isWorking({ active: 1, contract_type: "RESIGNED" }), false);
  assert.strictEqual(U.isWorking({ active: 0, contract_type: "FULL_TIME" }), false);
});

test("Mở cửa sau khi kết thúc ca hoặc quên vào ca: nói đúng tình trạng, không báo là đang trong ca", () => {
  const msg = (a) => U.recognitionMessage({ recognized: true, door_opened: true, employee: { name: "An" }, attendance: { recorded: false, ...a } });
  assert.match(msg({ reason: "already_checked_out" }).text, /đã kết thúc ca này rồi, đã mở cửa/);
  assert.match(msg({ reason: "not_checked_in", missed_in: true }).text, /chưa ghi công.*ghi bù/);
  const over = msg({ reason: "not_checked_in", missed_in: true, shift_over: true });
  assert.match(over.text, /Ca đã hết/); assert.doesNotMatch(over.text, /Vào ca/); assert.equal(over.tone, "warn");
  assert.match(msg({ reason: "too_early_out" }).text, /đang trong ca/);
});

test("validateSalary: tháng áp dụng", () => {
  assert.ok(U.validateSalary({ base_salary: "1", allowance: "", salary_from: "" }).salary_from);
  assert.deepEqual(U.validateSalary({ base_salary: "1", allowance: "", salary_from: "2026-12" }), {});
});
