/* Web quản trị FaceAttend-IoT (vanilla JS, không cần build). */
const U = window.FAUtils;
const G = window.FAKioskGuide;
const API = (window.FA_API_BASE || "") + "/api";
const $ = (s) => document.querySelector(s);

/* ---------- giao diện Sáng / Tối & đồng hồ ---------- */
function applyTheme(t) {
  const dark = t === "dark";
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
  localStorage.setItem("fa_theme", dark ? "dark" : "light");
  if ($("#btn-theme")) $("#btn-theme").textContent = dark ? "Chế độ Sáng" : "Chế độ Tối";
}
applyTheme(localStorage.getItem("fa_theme") || "light");
if ($("#btn-theme")) {
  $("#btn-theme").onclick = () => {
    const cur = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
    applyTheme(cur === "dark" ? "light" : "dark");
  };
}
function askConfirm(title, message) {
  return new Promise((resolve) => {
    const dlg = $("#confirm-dialog");
    if (!dlg || !dlg.showModal) return resolve(window.confirm(message));
    $("#confirm-title").textContent = title || "Xác nhận";
    $("#confirm-msg").textContent = message || "";
    const cleanup = (ans) => {
      $("#confirm-yes").onclick = null;
      $("#confirm-no").onclick = null;
      dlg.oncancel = null;
      if (dlg.open) dlg.close();
      resolve(ans);
    };
    $("#confirm-yes").onclick = () => cleanup(true);
    $("#confirm-no").onclick = () => cleanup(false);
    dlg.oncancel = () => cleanup(false);
    dlg.showModal();
  });
}
/* Hộp nhập liệu dùng thay window.prompt (Electron không có prompt).
   fields: [{ name, label, type, value, options: [[value, text]] }]. Trả object, hoặc null nếu bấm Huỷ. */
function askFields(title, fields, okText = "Đồng ý") {
  return new Promise((resolve) => {
    const dlg = $("#ask-dialog"), form = $("#ask-form");
    $("#ask-title").textContent = title;
    $("#ask-yes").textContent = okText;
    form.replaceChildren(...fields.map((f) => {
      const label = document.createElement("label");
      const input = document.createElement(f.options ? "select" : "input");
      input.name = f.name;
      if (f.options) for (const [v, text] of f.options) input.add(new Option(text, v));
      else { input.type = f.type || "text"; input.autocomplete = "off"; }
      if (f.value != null) input.value = f.value;
      label.append(f.label, input);
      return label;
    }));
    let ans = null;
    const ok = () => { ans = Object.fromEntries(fields.map((f) => [f.name, form.elements[f.name].value])); dlg.close(); };
    form.onsubmit = (e) => { e.preventDefault(); ok(); };
    $("#ask-yes").onclick = ok;
    $("#ask-no").onclick = () => dlg.close();
    dlg.onclose = () => { form.replaceChildren(); resolve(ans); };
    dlg.showModal();
  });
}
async function askText(title, label, { password = false, value = "" } = {}) {
  const r = await askFields(title, [{ name: "v", label, type: password ? "password" : "text", value }]);
  return r && r.v;
}
function updateClock() {
  if ($("#topbar-clock")) $("#topbar-clock").textContent = new Date().toLocaleTimeString("vi-VN", { hour12: false });
}
updateClock();
setInterval(updateClock, 1000);

/* ---------- đăng nhập ---------- */
let TOKEN = localStorage.getItem("fa_token") || "", ME = null;
async function api(path, opts = {}) {
  opts.headers = Object.assign({}, opts.headers || {}, TOKEN ? { Authorization: "Bearer " + TOKEN } : {});
  const r = await fetch(API + path, opts);
  if (r.status === 401 && !path.startsWith("/auth/")) { showLogin(); throw new Error("Phiên đăng nhập hết hạn"); }
  const isJson = (r.headers.get("content-type") || "").includes("json");
  const body = isJson ? await r.json() : await r.text();
  if (!r.ok) {
    const d = body && body.detail;
    throw new Error(Array.isArray(d) ? "Dữ liệu nhập không hợp lệ: " + d.map((x) => (x.loc || []).slice(-1)[0]).join(", ") : d || r.statusText);
  }
  return body;
}
function toast(msg, ms = 2600) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), ms);
}
const jsonOpts = (method, data) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
async function download(path, filename) {
  const r = await fetch(API + path, { headers: { Authorization: "Bearer " + TOKEN } });
  if (!r.ok) return toast("Lỗi tải file");
  const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = filename; a.click();
}
const badge = (s) => `<span class="badge ${U.statusClass(s)}">${U.statusLabel(s)}</span>`;

/* Chỉ vẽ lại khi nội dung đổi, để bảng tự làm mới không nháy và không mất dòng đang bôi đen. */
function setHtml(sel, html) {
  const el = $(sel);
  if (el._html !== html) { el._html = html; el.innerHTML = html; }
}

/* ---------- điều hướng ---------- */
const loaders = {};
const POLL_MS = 5000, pollers = {}; // màn hình tự làm mới trong lúc đang mở
let pollTimer = null;
function startPolling(view) {
  clearTimeout(pollTimer);
  if (!pollers[view]) return;
  pollTimer = setTimeout(async function tick() {
    const mine = pollTimer;
    if (!$("#login-dialog").open) { try { await pollers[view](); } catch (e) { /* lần sau thử lại */ } }
    if (mine === pollTimer) pollTimer = setTimeout(tick, POLL_MS);
  }, POLL_MS);
}
const VIEW_TITLES = {
  dashboard: "Tổng quan hôm nay", employees: "Quản lý nhân viên", attendance: "Bảng chấm công & Nghỉ có phép",
  report: "Thống kê công tháng", shifts: "Ca làm việc & lịch tuần",
  leaves: "Duyệt đơn nghỉ", payroll: "Bảng lương tháng",
  access: "Kiểm soát ra vào (RFID)", kiosk: "Chấm công khuôn mặt (Kiosk)",
  iot: "Thiết bị phần cứng & Wokwi", admins: "Quản lý tài khoản Quản trị viên",
};
function go(view) {
  const v = $("#view-" + view) ? view : "dashboard";
  document.querySelectorAll("aside button[data-view]").forEach((x) => x.classList.toggle("active", x.dataset.view === v));
  document.querySelectorAll("main > section").forEach((s) => s.classList.add("hidden"));
  $("#view-" + v).classList.remove("hidden");
  if ($("#topbar-title")) $("#topbar-title").textContent = VIEW_TITLES[v] || "FaceAttend-IoT";
  if (v !== "kiosk") stopKiosk();
  startPolling(v);
  Promise.resolve((loaders[v] || (() => {}))()).catch((e) => toast("Lỗi: " + e.message));
}
document.querySelectorAll("aside button[data-view]").forEach((b) => b.addEventListener("click", () => go(b.dataset.view)));

function showLogin() {
  TOKEN = ""; localStorage.removeItem("fa_token");
  if (!$("#login-dialog").open) $("#login-dialog").showModal();
}
$("#login-dialog").addEventListener("cancel", (e) => e.preventDefault());
async function doLogin() {
  const f = $("#login-form");
  try {
    const r = await api("/auth/login", jsonOpts("POST", { username: f.username.value.trim(), password: f.password.value }));
    TOKEN = r.token; localStorage.setItem("fa_token", TOKEN); f.password.value = "";
    $("#login-dialog").close(); $("#login-err").classList.add("hidden");
    await afterLogin();
    if (r.user.must_change) toast("Bạn đang dùng mật khẩu mặc định – hãy bấm 'Đổi MK' ở góc dưới trái");
  } catch (e) { $("#login-err").textContent = e.message; $("#login-err").classList.remove("hidden"); }
}
$("#login-btn").onclick = doLogin;
$("#login-form").addEventListener("keydown", (e) => { if (e.key === "Enter") doLogin(); });
$("#btn-logout").onclick = () => { ME = null; showLogin(); };
$("#btn-my-chpw").onclick = async () => {
  const p = await askFields("Đổi mật khẩu", [
    { name: "old", label: "Mật khẩu hiện tại", type: "password" },
    { name: "nw", label: "Mật khẩu mới (ít nhất 6 ký tự)", type: "password" }], "Đổi mật khẩu");
  if (!p) return;
  try { await api("/auth/change-password", jsonOpts("POST", { old_password: p.old, new_password: p.nw })); toast("Đã đổi mật khẩu"); }
  catch (e) { toast("Lỗi: " + e.message); }
};

async function afterLogin() {
  const me = await api("/me");
  ME = me;
  const u = me.user;
  document.body.className = "role-" + u.role;
  $("#whoami").innerHTML = `<strong style="color:#fff">${U.escapeHtml(u.display_name || u.username)}</strong><br>Quản trị viên · <span class="mono">${U.escapeHtml(u.username)}</span>`;
  go(U.viewsFor(u.role)[0]);
  refreshLeaveCount();
}

/* ---------- tổng quan ---------- */
loaders.dashboard = async () => {
  const today = U.isoDate(new Date());
  $("#today-label").textContent = "Ngày " + U.formatDateVi(today);
  try {
    const s = await api("/reports/daily?day=" + today);
    $("#st-total").textContent = s.total_employees; $("#st-present").textContent = s.present;
    $("#st-late").textContent = s.late; $("#st-absent").textContent = s.absent; $("#st-leave").textContent = s.on_leave || 0;
    const recs = await api("/attendance?limit=12");
    $("#recent-body").innerHTML = recs.map((r) => `<tr><td>${U.formatDateVi(r.ts)} ${U.formatTime(r.ts)}</td>
      <td>${U.escapeHtml(r.name)} <span class="pill">${U.escapeHtml(r.code)}</span></td><td><span class="kind-tag ${r.kind === "IN" ? "in" : "out"}">${U.kindLabel(r.kind)}</span></td>
      <td>${badge(r.status)}</td><td class="mono">${U.escapeHtml(r.device_id)}</td><td class="num">${(+r.score).toFixed(2)}</td></tr>`).join("")
      || `<tr><td colspan="6" class="sub">Chưa có dữ liệu</td></tr>`;
  } catch (e) { toast("Lỗi: " + e.message); }
};
$("#btn-refresh").onclick = loaders.dashboard;

/* ---------- nhân viên ---------- */
let employees = [];
let shifts = [];
const shiftName = (id) => { const x = shifts.find((s) => s.id === id); return x ? x.name : "Mặc định"; };
const shiftNames = (e) => {
  const ids = Array.isArray(e.shift_ids) && e.shift_ids.length ? e.shift_ids : (e.shift_id ? [e.shift_id] : []);
  return ids.length ? ids.map(shiftName).join(", ") : "Mặc định";
};
const missingText = (e) => {
  const miss = U.missingSetup(e);
  return miss.length ? `<div class="emp-missing">Còn thiếu: ${miss.join(", ")}</div>` : "";
};
$("#emp-flow").addEventListener("click", (e) => { if (e.target.dataset.go) go(e.target.dataset.go); });
async function loadShifts() { shifts = await api("/shifts"); return shifts; }
loaders.employees = async () => {
  await loadShifts();
  employees = await api("/employees?q=" + encodeURIComponent($("#emp-search").value || ""));
  $("#emp-body").innerHTML = employees.map((e) => `<tr>
    <td class="mono">${U.escapeHtml(e.code)}</td><td>${U.escapeHtml(e.name)}${missingText(e)}</td><td>${U.escapeHtml(e.department)}</td>
    <td>${U.escapeHtml(e.position)}</td><td>${e.role === "MANAGER" ? '<span class="badge info">Trưởng phòng</span>' : U.roleLabel(e.role)}</td><td>${U.contractLabel(e.contract_type)}</td><td>${U.escapeHtml(shiftNames(e))}</td>
    <td class="mono">${U.escapeHtml(e.rfid_uid || "–")}</td><td class="num">${e.faces ? e.faces : '<span class="badge warn">0</span>'}</td>
    <td>${U.isWorking(e) ? '<span class="badge ok">Đang làm</span>' : '<span class="badge muted">Đã nghỉ</span>'}</td>
    <td style="text-align:right;white-space:nowrap"><button class="btn sm" data-face="${e.id}">Khuôn mặt</button>
      <button class="btn sm" data-edit="${e.id}">Sửa</button> <button class="btn sm danger" data-del="${e.id}">Xoá</button></td></tr>`).join("")
    || `<tr><td colspan="11" class="sub">Chưa có nhân viên</td></tr>`;
  await loadDuplicateFaces();
};
async function loadDuplicateFaces() {
  const box = $("#dup-faces");
  let dups = [];
  try { dups = await api("/faces/duplicates"); } catch (e) { /* server bản cũ chưa có API này */ }
  box.classList.toggle("hidden", !dups.length);
  box.textContent = dups.length
    ? "Trùng gương mặt, các nhân viên này chưa chấm công bằng khuôn mặt được: "
      + dups.map((d) => d.employees.map((x) => `${x.code} ${x.name}`).join(" và ")).join("; ")
      + ". Bấm \"Khuôn mặt\" ở người bị đăng ký nhầm rồi xoá ảnh mặt."
    : "";
}
$("#emp-search").addEventListener("input", () => { clearTimeout(loaders._s); loaders._s = setTimeout(loaders.employees, 250); });

let editingId = null;
const EMP_KEYS = ["code", "name", "department", "position", "email", "phone", "active", "hire_date", "contract_type",
  "annual_leave_days", "rfid_uid"];
const EMP_DEFAULT = { active: "1", contract_type: "OFFICIAL", annual_leave_days: 12 };
async function openEmpDialog(emp) {
  editingId = emp ? emp.id : null;
  $("#emp-dialog-title").textContent = emp ? "Sửa nhân viên" : "Thêm nhân viên";
  const f = $("#emp-form");
  f.contract_type.innerHTML = U.CONTRACT_TYPES.map((c) => `<option value="${c}">${U.contractLabel(c)}</option>`).join("");
  const chosen = new Set((emp && Array.isArray(emp.shift_ids) && emp.shift_ids.length)
    ? emp.shift_ids : (emp && emp.shift_id ? [emp.shift_id] : []));
  $("#emp-shifts-box").innerHTML = shifts.map((s) => `
    <label style="display:flex;align-items:center;gap:6px;font-weight:400;color:var(--ink)">
      <input type="checkbox" name="shift_ids_chk" value="${s.id}" ${chosen.has(s.id) ? "checked" : ""} />
      ${U.escapeHtml(s.name)} (${s.start}–${s.end}${s.end < s.start ? " +1" : ""})
    </label>`).join("") || `<span class="sub" style="margin:0">Chưa có ca làm việc</span>`;
  for (const k of EMP_KEYS) f[k].value = emp ? (emp[k] == null ? "" : emp[k]) : (EMP_DEFAULT[k] != null ? EMP_DEFAULT[k] : "");
  f.role.value = (emp && emp.role) || "EMPLOYEE";
  document.querySelectorAll("[data-err]").forEach((x) => (x.textContent = ""));
  $("#emp-pin-bar").classList.toggle("hidden", !emp);
  if (emp) {
    $("#emp-pin-info").textContent = `Tài khoản App: ${emp.username || "chưa có"} · PIN cửa RFID: ${emp.has_pin ? "đã đặt" : "chưa đặt"}`;
  }
  $("#emp-dialog").showModal();
}
async function askPin(empId) {
  const pin = await askText("Đặt PIN cửa RFID", "PIN mở cửa mới (4–8 chữ số)"); if (pin == null) return;
  const err = U.validatePin(pin); if (err) return toast(err);
  try { await api(`/employees/${empId}/pin`, jsonOpts("PUT", { pin })); toast("Đã đặt PIN"); }
  catch (e) { toast("Lỗi: " + e.message); }
}
$("#emp-pin").onclick = () => askPin(editingId);
$("#emp-resetpw").onclick = async () => {
  if (!(await askConfirm("Đặt lại mật khẩu App", "Mật khẩu App của nhân viên này sẽ trở về 123456. Tiếp tục?"))) return;
  try { const r = await api(`/employees/${editingId}/reset-password`, { method: "POST" }); toast("Mật khẩu App mới: " + r.password); }
  catch (e) { toast("Lỗi: " + e.message); }
};
$("#btn-add-emp").onclick = () => openEmpDialog(null);
$("#emp-cancel").onclick = () => $("#emp-dialog").close();
$("#emp-save").onclick = async () => {
  const f = $("#emp-form");
  const data = Object.fromEntries(new FormData(f).entries());
  delete data.shift_ids_chk;
  const role = data.role; delete data.role; // vai trò lưu bằng API riêng
  data.active = +data.active;
  data.annual_leave_days = data.annual_leave_days === "" ? 12 : +data.annual_leave_days;
  data.shift_ids = [...document.querySelectorAll("#emp-shifts-box input:checked")].map((cb) => +cb.value);
  data.shift_id = data.shift_ids.length ? data.shift_ids[0] : null;
  const errs = U.validateEmployee(data);
  if (role === "MANAGER" && !data.department.trim()) errs.role = "Trưởng phòng phải có phòng ban";
  if (data.rfid_uid) data.rfid_uid = U.normalizeUid(data.rfid_uid);
  document.querySelectorAll("[data-err]").forEach((x) => (x.textContent = errs[x.dataset.err] || ""));
  if (Object.keys(errs).length) return;
  try {
    const isNew = !editingId;
    const saved = await api(isNew ? "/employees" : "/employees/" + editingId, jsonOpts(isNew ? "POST" : "PUT", data));
    const old = isNew ? "EMPLOYEE" : (employees.find((x) => x.id === editingId) || {}).role;
    let roleErr = "";
    if (role !== (old || "EMPLOYEE")) {
      try { await api(`/employees/${saved.id}/role`, jsonOpts("PUT", { role })); } catch (e) { roleErr = e.message; }
    }
    $("#emp-dialog").close(); toast(roleErr ? "Đã lưu hồ sơ nhưng chưa đổi được vai trò: " + roleErr : "Đã lưu nhân viên"); loaders.employees();
    if (isNew) openFaceDialog(saved, true); // nhân viên mới phải quét mặt để đăng ký
  } catch (e) { toast("Lỗi: " + e.message); }
};
$("#emp-body").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button");
  if (!btn) return;
  const d = btn.dataset;
  if (d.edit) return openEmpDialog(employees.find((e) => e.id == d.edit));
  if (d.face) return openFaceDialog(employees.find((e) => e.id == d.face));
  if (d.del) {
    const emp = employees.find((e) => e.id == d.del);
    const ok = await askConfirm("Xoá nhân viên", `Bạn chắc chắn muốn xoá "${emp ? emp.name : "#" + d.del}" và toàn bộ dữ liệu chấm công?`);
    if (!ok) return;
    try {
      await api("/employees/" + d.del, { method: "DELETE" });
      toast("Đã xoá nhân viên");
      loaders.employees();
    } catch (e) {
      toast("Không xoá được: " + e.message);
    }
  }
});

/* ---------- đăng ký khuôn mặt ---------- */
let faceEmp = null, faceStream = null;
async function startCam(video) {
  if (!navigator.mediaDevices) throw new Error("trình duyệt chỉ cho dùng camera ở địa chỉ https hoặc localhost; hãy dùng app Desktop");
  const want = { width: 640, height: 480 }, chosen = localStorage.getItem("fa_camera");
  const open = (v) => navigator.mediaDevices.getUserMedia({ video: v, audio: false });
  let s;
  try { s = await open(chosen ? { ...want, deviceId: { exact: chosen } } : want); }
  catch (e) {
    if (!chosen || !["OverconstrainedError", "NotFoundError"].includes(e.name)) throw e;
    localStorage.removeItem("fa_camera"); // camera đã chọn không còn cắm: dùng camera mặc định
    s = await open(want);
  }
  video.srcObject = s;
  fillCameras(s);
  // Chờ có hình rồi mới quét, nếu không ảnh đầu tiên gửi lên server sẽ là ảnh đen
  if (!video.videoWidth) await new Promise((res) => { video.addEventListener("loadeddata", res, { once: true }); setTimeout(res, 5000); });
  return s;
}
async function fillCameras(stream) {
  const cams = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
  const track = stream.getVideoTracks()[0], sel = $("#cam-select");
  sel.replaceChildren(...cams.map((c, i) => new Option(c.label || `Camera ${i + 1}`, c.deviceId)));
  if (track) sel.value = track.getSettings().deviceId || "";
  $("#cam-pick").classList.toggle("hidden", cams.length < 2);
}
function grab(video) {
  const c = document.createElement("canvas");
  c.width = video.videoWidth || 640; c.height = video.videoHeight || 480;
  c.getContext("2d").drawImage(video, 0, 0, c.width, c.height);
  return new Promise((res) => c.toBlob(res, "image/jpeg", 0.85));
}
function setFaceGuide(stage, text) {
  $("#face-stage").className = "camera-stage state-" + stage;
  $("#face-hud").textContent = text;
}
function faceResult(tone, text) { $("#face-result").className = "result " + tone; $("#face-result").textContent = text; }
let faceScan = 0; // tăng khi dừng hoặc đóng, để bỏ kết quả của lượt quét đã cũ
function stopFaceScan() { faceScan++; $("#face-scan").textContent = "Quét mặt"; $("#face-scan").dataset.on = ""; }
async function scanFace() {
  if (!faceStream) return faceResult("err", "Chưa mở được camera");
  const my = ++faceScan, alive = () => my === faceScan && faceStream;
  $("#face-scan").textContent = "Dừng quét"; $("#face-scan").dataset.on = "1";
  faceResult("info", "Đang quét…");
  setFaceGuide("align", "Bước 1/2: Đưa khuôn mặt vào chính giữa khung oval");
  try {
    let scan = null;
    while (alive() && !scan) {
      scan = await liveScan($("#face-video"), "web-enroll", alive, {
        align: (hint) => setFaceGuide("align", "Bước 1/2: " + hint),
        turn: (ch, hint) => setFaceGuide("challenge", "Bước 2/2: " + hint),
      });
      if (!scan) await sleep(ALIGN_WAIT_MS);
    }
    if (!alive()) return;
    const fd = new FormData(); fd.append("challenge_id", scan.challengeId);
    const r = await api(`/employees/${faceEmp.id}/faces`, { method: "POST", body: fd });
    if (!alive()) return;
    setFaceGuide("ok", `Đã đăng ký ảnh thứ ${r.faces}`);
    faceResult(r.quality.ok ? "ok" : "warn", `Đã đăng ký ảnh thứ ${r.faces}`
      + (r.quality.ok ? "" : ". Ảnh hơi tối hoặc mặt hơi xa, nên xoá và quét lại"));
    await loadFaces();
  } catch (e) {
    if (!alive()) return;
    setFaceGuide("spoof", "Chưa đăng ký được"); faceResult("err", e.message);
  }
  stopFaceScan();
}
let faceUrls = [];
function clearFaceList() { faceUrls.forEach((u) => URL.revokeObjectURL(u)); faceUrls = []; $("#face-list").innerHTML = ""; }
async function loadFaces() {
  const emp = faceEmp, faces = await api(`/employees/${emp.id}/faces`);
  // Ảnh cần token đăng nhập nên phải tải bằng fetch, không đặt thẳng vào src
  const pics = await Promise.all(faces.map((f) => (f.has_photo
    ? fetch(`${API}/employees/${emp.id}/faces/${f.id}/photo`, { headers: { Authorization: "Bearer " + TOKEN } })
      .then((r) => (r.ok ? r.blob() : null)) : null)));
  if (faceEmp !== emp || !$("#face-dialog").open) return;
  clearFaceList();
  $("#face-count").textContent = `(${faces.length})`;
  $("#face-clear").disabled = !faces.length;
  $("#face-list").innerHTML = faces.map((f, i) => {
    const url = pics[i] ? URL.createObjectURL(pics[i]) : "";
    if (url) faceUrls.push(url);
    return `<figure>${url ? `<a href="${url}" target="_blank"><img src="${url}" alt="Ảnh ${i + 1}" /></a>`
      : '<div class="no-photo">Không có ảnh (đăng ký bản cũ)</div>'}
      <figcaption>Ảnh ${i + 1}<br>${U.escapeHtml(f.created_at.replace("T", " "))}</figcaption>
      <button class="btn sm danger" data-face-del="${f.id}" data-n="${i + 1}">Xoá</button></figure>`;
  }).join("") || '<p class="sub">Chưa có ảnh nào. Nhân viên cần quét mặt thì mới chấm công bằng khuôn mặt được.</p>';
}
async function openFaceDialog(emp, autoScan = false) {
  faceEmp = emp; $("#face-emp-name").textContent = emp.name;
  clearFaceList(); $("#face-count").textContent = "";
  setFaceGuide("align", "Giữ khuôn mặt trong khung oval rồi quay nhẹ đầu theo hướng dẫn");
  faceResult("info", 'Bấm "Quét mặt", nhìn thẳng rồi quay nhẹ đầu theo hướng dẫn.');
  $("#face-dialog").showModal();
  loadFaces().catch((e) => faceResult("err", e.message));
  try {
    const s = await startCam($("#face-video"));
    if (faceEmp !== emp || !$("#face-dialog").open) return s.getTracks().forEach((t) => t.stop());
    faceStream = s;
  } catch (e) { return faceResult("err", U.cameraError(e)); }
  if (autoScan) scanFace();
}
$("#face-scan").onclick = () => {
  if (!$("#face-scan").dataset.on) return scanFace();
  stopFaceScan(); setFaceGuide("align", "Đã dừng quét"); faceResult("info", "Đã dừng quét");
};
$("#face-list").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("[data-face-del]");
  if (!btn || !(await askConfirm("Xoá ảnh", `Xoá ảnh ${btn.dataset.n} của ${faceEmp.name}? Không khôi phục lại được.`))) return;
  try {
    const r = await api(`/employees/${faceEmp.id}/faces/${btn.dataset.faceDel}`, { method: "DELETE" });
    faceResult(r.faces ? "ok" : "warn", r.faces ? "Đã xoá ảnh" : "Đã xoá ảnh cuối cùng, hãy quét lại để chấm công được");
  } catch (e) { faceResult("err", e.message); }
  loadFaces().catch((e) => faceResult("err", e.message));
});
$("#face-clear").onclick = async () => {
  if (!(await askConfirm("Xoá ảnh mặt", "Xoá toàn bộ ảnh khuôn mặt đã đăng ký của nhân viên này?"))) return;
  try {
    await api(`/employees/${faceEmp.id}/faces`, { method: "DELETE" });
    faceResult("ok", "Đã xoá hết ảnh mặt");
    await loadFaces();
  } catch (e) { faceResult("err", e.message); }
};
$("#face-close").onclick = () => { $("#face-dialog").close(); };
$("#face-dialog").addEventListener("close", () => {
  stopFaceScan();
  if (faceStream) faceStream.getTracks().forEach((t) => t.stop());
  faceStream = null; faceEmp = null; clearFaceList(); loaders.employees();
});

/* ---------- bảng chấm công & nghỉ có phép thủ công ---------- */
async function fillDeptOptions(selId) {
  const emps = await api("/employees");
  employees = emps;
  const depts = [...new Set(emps.map((e) => e.department).filter(Boolean))].sort();
  const sel = $(selId), cur = sel.value;
  sel.innerHTML = '<option value="">Tất cả phòng</option>' + depts.map((d) => `<option value="${U.escapeHtml(d)}">${U.escapeHtml(d)}</option>`).join("");
  if (depts.includes(cur)) sel.value = cur;
}
function setAttRange(preset) {
  const d = new Date(), to = U.isoDate(d);
  if (preset === "today") { $("#att-from").value = to; $("#att-to").value = to; }
  else if (preset === "week") { d.setDate(d.getDate() - 6); $("#att-from").value = U.isoDate(d); $("#att-to").value = to; }
  else if (preset === "month") { $("#att-from").value = to.slice(0, 8) + "01"; $("#att-to").value = to; }
}
document.querySelectorAll("[data-range]").forEach((b) => b.addEventListener("click", () => {
  setAttRange(b.dataset.range);
  loaders.attendance();
}));

let attRows = [], attSeq = 0;
loaders.attendance = async () => {
  const seq = ++attSeq;
  if (!$("#att-from").value) setAttRange("week");
  await fillDeptOptions("#att-dept");
  const p = new URLSearchParams({
    day_from: $("#att-from").value,
    day_to: $("#att-to").value,
    q: $("#att-q").value.trim(),
    department: $("#att-dept").value,
    status: $("#att-status").value,
  });
  $("#btn-export").onclick = (ev) => {
    ev.preventDefault();
    download("/attendance/export.csv?view=table&" + p.toString(), "chamcong.csv");
  };
  const rows = await api("/attendance/overview?" + p.toString());
  if (seq !== attSeq) return; // người dùng đã lọc tiếp trong lúc chờ
  attRows = rows;
  const cLeave = rows.filter((r) => r.status === "LEAVE").length;
  const cLate = rows.filter((r) => r.status === "LATE").length;
  const cEarly = rows.filter((r) => r.minutes_early).length;
  const cAbsent = rows.filter((r) => r.status === "ABSENT").length;
  $("#att-summary").textContent = `Hiển thị ${rows.length} dòng · Đi muộn: ${cLate} · Về sớm: ${cEarly} · Vắng không phép: ${cAbsent} · Nghỉ có phép: ${cLeave}`;

  $("#att-body").innerHTML = rows.map((g, i) => {
    const isLeave = g.status === "LEAVE";
    const isAbsent = g.status === "ABSENT";
    const leaveTag = g.leave_id
      ? `${badge("LEAVE")} <span class="sub" style="margin:0">${U.escapeHtml(U.leaveTypeLabel(g.leave_type))}${g.reason ? " · " + U.escapeHtml(g.reason) : ""}</span>`
      : "";
    const statusHtml = isLeave
      ? leaveTag
      : `${g.status === "EARLY_LEAVE" && g.minutes_early ? "" : badge(g.status)}${g.minutes_late ? ` <span class="sub" style="margin:0">${g.minutes_late} phút</span>` : ""}${g.minutes_early ? ` ${badge("EARLY_LEAVE")} <span class="sub" style="margin:0">${g.minutes_early} phút</span>` : ""}${g.missing_out ? ' <span class="badge warn">Thiếu giờ ra</span>' : ""}${g.out && !g.in ? ' <span class="badge err" title="Chưa có giờ vào nên chưa tính công. Bấm Sửa giờ để ghi bù">Thiếu giờ vào</span>' : ""}${g.half_day ? ' <span class="badge warn" title="Làm chưa được nửa ca">Nửa công</span>' : ""}${g.unscheduled ? ' <span class="badge warn" title="Đi làm cuối tuần hoặc ngày lễ mà chưa được xếp ca nên chưa tính công. Xếp ca ngày này ở Ca làm việc, Lịch tuần thì được tính">Chưa xếp ca</span>' : ""}${isAbsent && g.reason ? ` <span class="sub" style="margin:0">${U.escapeHtml(g.reason)}</span>` : ""}${leaveTag ? " " + leaveTag : ""}`;
    const edited = (kind) => {
      const x = (g.edits || []).find((e) => e.kind === kind);
      if (!x) return "";
      const was = x.original_ts ? `giờ gốc ${U.formatTime(x.original_ts)}` : "ghi bù";
      return ` <span class="edited" title="${U.escapeHtml(`${x.by} đã sửa, ${was}`)}">đã sửa</span>`;
    };
    const actions = [
      isLeave ? "" : `<button class="btn sm" data-edit-att="${i}">Sửa giờ</button>`,
      g.leave_id ? `<button class="btn sm danger" data-del-leave="${g.leave_id}">Xoá phép</button>` : "",
      (g.record_ids && g.record_ids.length) ? `<button class="btn sm danger" data-del-att="${g.record_ids.join(",")}">Xoá</button>` : "",
    ].filter(Boolean).join(" ");
    return `<tr>
      <td>${U.formatDateVi(g.day)}</td>
      <td class="mono">${U.escapeHtml(g.code)}</td>
      <td>${U.escapeHtml(g.name)}</td>
      <td>${U.escapeHtml(g.department || "–")}</td>
      <td>${U.escapeHtml(g.shift_name || "Mặc định")}</td>
      <td class="mono">${U.formatTime(g.in) || "–"}${edited("IN")}</td>
      <td class="mono">${U.formatTime(g.out) || "–"}${edited("OUT")}</td>
      <td class="num">${g.hours || "–"}</td>
      <td>${statusHtml}</td>
      <td style="text-align:right;white-space:nowrap">${actions}</td>
    </tr>`;
  }).join("") || `<tr><td colspan="10" class="sub">Không có dữ liệu phù hợp bộ lọc</td></tr>`;
};
$("#btn-att-filter").onclick = loaders.attendance;
$("#att-q").addEventListener("input", () => { clearTimeout(loaders._aq); loaders._aq = setTimeout(loaders.attendance, 250); });
$("#att-dept").onchange = loaders.attendance;
$("#att-status").onchange = loaders.attendance;

$("#att-body").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button"); if (!btn) return;
  if (btn.dataset.editAtt) return openAttEdit(attRows[+btn.dataset.editAtt]);
  if (btn.dataset.delLeave) {
    const lv = attRows.find((r) => r.leave_id == btn.dataset.delLeave) || {};
    const whole = lv.leave_from !== lv.leave_to ? ` Đơn này gồm nhiều ngày (${U.formatDateVi(lv.leave_from)} – ${U.formatDateVi(lv.leave_to)}), tất cả sẽ bị xoá.` : "";
    if (!(await askConfirm("Xoá ngày nghỉ có phép", "Huỷ và xoá bản ghi nghỉ có phép này?" + whole))) return;
    try { await api("/leaves/" + btn.dataset.delLeave, { method: "DELETE" }); toast("Đã xoá ngày nghỉ phép"); loaders.attendance(); }
    catch (e) { toast("Lỗi: " + e.message); }
  }
  if (btn.dataset.delAtt) {
    if (!(await askConfirm("Xoá bản ghi chấm công", "Xoá toàn bộ lượt quét của dòng chấm công này?"))) return;
    try {
      for (const id of btn.dataset.delAtt.split(",")) await api("/attendance/" + id, { method: "DELETE" });
      toast("Đã xoá bản ghi chấm công"); loaders.attendance();
    } catch (e) { toast("Lỗi: " + e.message); }
  }
});

let editingAtt = null;
function openAttEdit(g) {
  editingAtt = g;
  const f = $("#ea-form");
  $("#ea-who").textContent = `${g.code} – ${g.name} · ${g.shift_label} · ngày ${U.formatDateVi(g.day)}`;
  f.in_ts.value = (g.in || "").slice(0, 16); f.out_ts.value = (g.out || "").slice(0, 16);
  $("#ea-err").textContent = "";
  $("#edit-att-dialog").showModal();
}
$("#ea-save").onclick = async () => {
  const f = $("#ea-form"), g = editingAtt;
  // Chỉ gửi ô đã đổi, để giữ nguyên số giây của giờ không sửa
  const changed = (v, old) => (v && v !== (old || "").slice(0, 16) ? v + ":00" : null);
  const in_ts = changed(f.in_ts.value, g.in), out_ts = changed(f.out_ts.value, g.out);
  if ((g.in && !f.in_ts.value) || (g.out && !f.out_ts.value)) { $("#ea-err").textContent = "Không để trống giờ đã có. Muốn bỏ lượt chấm, dùng nút Xoá."; return; }
  if (!in_ts && !out_ts) { $("#ea-err").textContent = "Bạn chưa thay đổi giờ nào."; return; }
  try {
    await api("/attendance/adjust", jsonOpts("PUT", { employee_id: g.employee_id, day: g.day, shift_id: g.shift_id, in_ts, out_ts }));
    $("#edit-att-dialog").close(); toast("Đã sửa giờ chấm công"); loaders.attendance();
  } catch (e) { $("#ea-err").textContent = e.message; }
};

$("#btn-add-leave").onclick = async () => {
  const emps = employees.length ? employees : await api("/employees");
  const f = $("#ml-form"), today = U.isoDate(new Date());
  f.employee_id.innerHTML = emps.map((e) => `<option value="${e.id}">${U.escapeHtml(e.code + " – " + e.name)}</option>`).join("");
  f.day_from.value = today; f.day_to.value = today; f.reason.value = "";
  $("#manual-leave-dialog").showModal();
};
$("#ml-save").onclick = async () => {
  const f = $("#ml-form");
  const body = {
    employee_id: +f.employee_id.value,
    type: f.type.value,
    day_from: f.day_from.value,
    day_to: f.day_to.value,
    reason: f.reason.value.trim(),
  };
  try {
    await api("/leaves/manual", jsonOpts("POST", body));
    $("#manual-leave-dialog").close();
    toast("Đã ghi nhận nghỉ có phép");
    loaders.attendance();
  } catch (e) { toast("Lỗi: " + e.message); }
};

$("#btn-add-att").onclick = async () => {
  const emps = employees.length ? employees : await api("/employees");
  const f = $("#ma-form");
  f.employee_id.innerHTML = emps.map((e) => `<option value="${e.id}">${U.escapeHtml(e.code + " – " + e.name)}</option>`).join("");
  const d = new Date();
  f.ts.value = `${U.isoDate(d)}T${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  $("#manual-att-dialog").showModal();
};
$("#ma-save").onclick = async () => {
  const f = $("#ma-form");
  const ts = f.ts.value.length === 16 ? f.ts.value + ":00" : f.ts.value;
  try {
    const r = await api(`/attendance/manual?employee_id=${+f.employee_id.value}&ts=${encodeURIComponent(ts)}&kind=${f.kind.value}`, { method: "POST" });
    if (!r.recorded) {
      toast(`Không ghi được: ca này đã có lượt "${U.kindLabel(r.kind) || "chấm công"}"${r.ts ? " lúc " + U.formatTime(r.ts) : ""}`);
      return;
    }
    $("#manual-att-dialog").close();
    toast(`Đã ghi nhận: ${U.kindLabel(r.kind)} ${U.formatTime(r.ts)}`);
    loaders.attendance();
  } catch (e) { toast("Lỗi: " + e.message); }
};

/* ---------- thống kê tháng ---------- */
let reportRows = [];
function renderReport() {
  const q = ($("#rep-q").value || "").trim().toLowerCase();
  const dept = $("#rep-dept").value;
  const rows = reportRows.filter((r) =>
    (!q || (r.code || "").toLowerCase().includes(q) || (r.name || "").toLowerCase().includes(q)) &&
    (!dept || (r.department || "") === dept)
  );
  const totDays = rows.reduce((a, r) => a + (r.days_present || 0), 0);
  const totLeave = rows.reduce((a, r) => a + (r.leave_days || 0), 0);
  const totLate = rows.reduce((a, r) => a + (r.late_count || 0), 0);
  const came = rows.reduce((a, r) => a + (r.shifts_attended || 0), 0);
  const rate = came ? Math.max(0, Math.round(((came - totLate) / came) * 100)) : 0;
  $("#rep-kpi-days").textContent = totDays;
  $("#rep-kpi-leave").textContent = totLeave;
  $("#rep-kpi-late").textContent = totLate;
  $("#rep-kpi-rate").textContent = came ? `${rate}%` : "–";

  $("#rep-body").innerHTML = rows.map((r) => {
    const rRate = r.shifts_attended ? Math.max(0, Math.round(((r.shifts_attended - r.late_count) / r.shifts_attended) * 100)) : 0;
    const barCls = rRate >= 85 ? "" : rRate >= 60 ? "warn" : "err";
    return `<tr>
      <td class="mono">${U.escapeHtml(r.code)}</td><td>${U.escapeHtml(r.name)}</td><td>${U.escapeHtml(r.department || "–")}</td>
      <td class="num">${r.days_present}</td><td class="num">${r.leave_days || 0}</td><td class="num">${r.late_count}</td>
      <td class="num">${r.late_minutes}</td><td class="num">${r.early_leave_count}</td>
      <td><span class="bar-track"><span class="bar-fill ${barCls}" style="width:${rRate}%"></span></span><span class="mono">${r.shifts_attended ? rRate + "%" : "–"}</span></td>
    </tr>`;
  }).join("") || `<tr><td colspan="9" class="sub">Không có dữ liệu</td></tr>`;
}
loaders.report = async () => {
  if (!$("#rep-month").value) $("#rep-month").value = U.isoDate(new Date()).slice(0, 7);
  await fillDeptOptions("#rep-dept");
  reportRows = await api("/reports/monthly?month=" + $("#rep-month").value);
  renderReport();
};
$("#btn-rep").onclick = loaders.report;
$("#rep-month").onchange = () => loaders.report().catch((e) => toast("Lỗi: " + e.message));
$("#rep-q").addEventListener("input", renderReport);
$("#rep-dept").onchange = renderReport;

/* ---------- kiosk webcam + hướng dẫn & chống giả mạo ---------- */
let kioskStream = null, kioskTimer = null, busy = false, kioskEpoch = 0;
let kioskLast = null;  // lượt vừa ghi công: { id, until, guide }
const KEEP_RESULT_MS = 20000;
const KIOSK_ID = window.faDesktop ? "desktop-kiosk" : "web-kiosk"; // tên thiết bị ghi trong nhật ký
const kioskKind = () => document.querySelector('input[name="kiosk-kind"]:checked').value;
const TURN_MS = 3500, TURN_INTERVAL_MS = 200, ALIGN_WAIT_MS = 400;
const sleep = (ms) => new Promise((res) => setTimeout(res, ms));

function setKioskGuide(g, arrowText = "", progressPct = 0) {
  const stage = $("#kiosk-stage");
  if (stage && g && g.stageClass) {
    stage.className = "camera-stage " + g.stageClass;
  }
  if ($("#kiosk-hud") && g && g.hudText) $("#kiosk-hud").textContent = g.hudText;
  const arr = $("#kiosk-arrow");
  if (arr) {
    arr.textContent = arrowText || "";
    arr.classList.toggle("hidden", !arrowText);
  }
  if ($("#kiosk-bar")) $("#kiosk-bar").style.width = `${progressPct}%`;
  const steps = document.querySelectorAll("#kiosk-steps li");
  const order = ["align", "challenge", "done"];
  const idx = order.indexOf((g && g.activeStep) || "align");
  steps.forEach((li, i) => {
    li.classList.toggle("done", i < idx || (g && g.activeStep === "done" && i <= idx));
    li.classList.toggle("active", i === idx && g.activeStep !== "done");
  });
}

function updateLivenessBadge() {
  const b = $("#liveness-badge");
  if (!b) return;
  const on = !$("#kiosk-liveness") || $("#kiosk-liveness").checked;
  b.innerHTML = `<span class="dot"></span>Anti-Spoofing: ${on ? "BẬT" : "TẮT"}`;
  b.style.color = on ? "var(--ok)" : "var(--warn)";
  b.style.background = on ? "var(--ok-bg)" : "var(--warn-bg)";
}
if ($("#kiosk-liveness")) $("#kiosk-liveness").addEventListener("change", updateLivenessBadge);

function scheduleKiosk(delayMs) {
  clearTimeout(kioskTimer);
  kioskTimer = setTimeout(kioskTick, delayMs);
}

async function waitWithCountdown(totalSec, baseMsg, myEpoch) {
  for (let s = totalSec; s >= 1; s--) {
    if (!kioskStream || myEpoch !== kioskEpoch) return false;
    if ($("#kiosk-hud")) $("#kiosk-hud").textContent = `${baseMsg} (lượt tiếp theo sau ${s}s)`;
    await sleep(1000);
  }
  return kioskStream && myEpoch === kioskEpoch;
}

/* Một lượt quét mặt người thật: căn mặt rồi quay đầu, dùng chung cho chấm công và đăng ký.
   Trả { front, challengeId }, hoặc null nếu mặt chưa vào khung hay lượt quét bị huỷ (alive() = false). */
async function liveScan(video, deviceId, alive, on) {
  const probeFd = new FormData();
  probeFd.append("image", await grab(video), "probe.jpg");
  if (!alive()) return null;
  const fc = await api("/liveness/frame-check?device_id=" + deviceId, { method: "POST", body: probeFd });
  if (!alive()) return null;
  if (!fc.has_face || !(fc.framing && fc.framing.ok)) {
    on.align((fc.framing && fc.framing.hints && fc.framing.hints[0]) || "Đưa khuôn mặt vào chính giữa khung oval");
    return null;
  }
  if (on.aligned) on.aligned();
  const front = await grab(video);
  const ch = await api("/liveness/challenge", { method: "POST" });
  if (!alive()) return null;
  on.turn(ch, ch.instruction);
  // Chụp liên tục trong lúc người dùng quay đầu, xong ngay khi server báo đạt
  const deadline = Date.now() + TURN_MS;
  for (let first = true; Date.now() < deadline; first = false) {
    await sleep(TURN_INTERVAL_MS);
    if (!alive()) return null;
    const turnFd = new FormData();
    turnFd.append("challenge_id", ch.challenge_id);
    turnFd.append("image", await grab(video), "action.jpg");
    if (first) turnFd.append("front", front, "front.jpg");
    const r = await api("/liveness/action-check", { method: "POST", body: turnFd });
    if (!alive()) return null;
    if (r.state !== "continue") break;
    if (r.hint) on.turn(ch, r.hint);
  }
  return { front, challengeId: ch.challenge_id };
}

async function kioskTick() {
  if (busy || !kioskStream) return;
  busy = true;
  const myEpoch = kioskEpoch;
  let nextDelay = 1200;
  try {
    const useLiveness = $("#kiosk-liveness") ? $("#kiosk-liveness").checked : true;
    const rec = $("#kiosk-record").checked;
    const fd = new FormData();
    if (useLiveness) {
      let hint = "";
      const scan = await liveScan($("#kiosk-video"), KIOSK_ID, () => kioskStream && myEpoch === kioskEpoch, {
        align: (h) => { hint = h; },
        aligned: () => setKioskGuide(G.stepState("ALIGNING"), "GIỮ YÊN MẶT TRONG KHUNG", 40),
        turn: (ch, h) => {
          const arrow = ch.action === "turn_left" ? "← QUAY NHẸ ĐẦU SANG TRÁI" : "QUAY NHẸ ĐẦU SANG PHẢI →";
          setKioskGuide(G.stepState("CHALLENGE", h), arrow, 75);
        },
      });
      if (!kioskStream || myEpoch !== kioskEpoch) { busy = false; return; }
      if (!scan) {
        setKioskGuide({ stageClass: "state-align", hudText: "Bước 1/2: " + hint, activeStep: "align" }, "", 15);
        if (!G.keepLastResult(kioskLast, null, kioskKind(), Date.now())) {
          $("#kiosk-result").className = "result warn";
          $("#kiosk-result").textContent = hint;
        }
        busy = false;
        scheduleKiosk(ALIGN_WAIT_MS);
        return;
      }

      setKioskGuide(G.stepState("VERIFYING"), "ĐANG XÁC THỰC…", 95);
      fd.append("image", scan.front, "front.jpg");
      fd.append("challenge_id", scan.challengeId);
    } else {
      setKioskGuide(G.stepState("ALIGNING"), "", 50);
      fd.append("image", await grab($("#kiosk-video")), "frame.jpg");
    }
    const kind = kioskKind();  // đọc ngay trước khi gửi, để bấm nút lúc đang quay đầu vẫn có tác dụng
    const res = await api(`/recognize?device_id=${KIOSK_ID}&record=${rec}&require_liveness=${useLiveness}&kind=${kind}`, {
      method: "POST",
      body: fd,
    });
    if (myEpoch !== kioskEpoch) { busy = false; return; }
    const keepLast = G.keepLastResult(kioskLast, res, kind, Date.now());
    const g = keepLast && res.recognized ? kioskLast.guide : G.guideStateFromResponse(res);
    setKioskGuide(g, "", res.recognized ? 100 : 0);
    if (!keepLast) {
      const m = U.recognitionMessage(res);
      $("#kiosk-result").className = "result " + m.tone;
      $("#kiosk-result").textContent = m.text;
    }
    $("#kiosk-raw").textContent = JSON.stringify(res, null, 2);
    // Ghi xong thì về "Tự động", để người chấm sau không bị ghi nhầm về sớm
    if (res.attendance && res.attendance.recorded) {
      kioskLast = { id: res.employee.id, until: Date.now() + KEEP_RESULT_MS, guide: g };
      // Người dùng vừa bấm nút khác trong lúc chờ server thì giữ lựa chọn mới đó
      if (kioskKind() === kind) document.querySelector('input[name="kiosk-kind"][value="AUTO"]').checked = true;
    }

    if (res.recognized) {
      busy = false;
      const keep = await waitWithCountdown(3, g.hudText, myEpoch);
      if (keep) scheduleKiosk(200);
      return;
    }
    nextDelay = res.reason === "cooldown_spoof" ? ((res.retry_after || 5) * 1000) : 3000;
  } catch (e) {
    setKioskGuide({ stageClass: "state-spoof", hudText: e.message, activeStep: "align" }, "", 0);
    $("#kiosk-result").className = "result err";
    $("#kiosk-result").textContent = e.message;
    nextDelay = 3000;
  }
  busy = false;
  if (kioskStream && myEpoch === kioskEpoch) scheduleKiosk(nextDelay);
}
function stopKiosk() {
  kioskEpoch++;
  kioskLast = null;
  clearTimeout(kioskTimer); kioskTimer = null;
  if (kioskStream) kioskStream.getTracks().forEach((t) => t.stop()); kioskStream = null;
  $("#btn-kiosk").textContent = "Bật camera";
  setKioskGuide(G.stepState("IDLE"), "", 0);
}
function kioskCameraFailed(text) {
  $("#kiosk-result").className = "result err"; $("#kiosk-result").textContent = text;
}
async function startKiosk() {
  const btn = $("#btn-kiosk"), my = kioskEpoch;
  btn.disabled = true; btn.textContent = "Đang mở camera…";
  try {
    const s = await startCam($("#kiosk-video"));
    if (my !== kioskEpoch) return s.getTracks().forEach((t) => t.stop()); // đã chuyển màn hình trong lúc chờ
    kioskStream = s;
    s.getVideoTracks()[0].onended = () => { // rút dây webcam giữa chừng
      if (kioskStream !== s) return;
      stopKiosk(); kioskCameraFailed("Mất tín hiệu camera. Kiểm tra dây cắm rồi bật lại.");
    };
    btn.textContent = "Tắt camera";
    $("#kiosk-result").className = "result info"; $("#kiosk-result").textContent = "Đưa khuôn mặt vào khung oval";
    setKioskGuide(G.stepState("ALIGNING"), "", 10);
    kioskTick();
  } catch (e) { btn.textContent = "Bật camera"; kioskCameraFailed(U.cameraError(e)); }
  finally { btn.disabled = false; }
}
$("#btn-kiosk").onclick = () => (kioskStream ? stopKiosk() : startKiosk());
$("#cam-select").onchange = async () => {
  localStorage.setItem("fa_camera", $("#cam-select").value);
  if (kioskStream) { stopKiosk(); await startKiosk(); }
};

/* ---------- mở cửa từ xa ---------- */
const OPEN_WAIT_MS = 25000;
async function openDoor(zoneId, zoneName) {
  const r = await askFields(`Mở cửa từ xa: ${zoneName}`, [{ name: "reason", label: "Lý do (ghi vào nhật ký)" }], "Mở cửa");
  if (!r) return;
  try {
    toast(`${zoneName}: đang chờ trạm xác nhận…`, OPEN_WAIT_MS);
    let cmd = await api("/access/open", jsonOpts("POST", { zone_id: zoneId, reason: r.reason.trim() }));
    const end = Date.now() + OPEN_WAIT_MS;
    while (["PENDING", "SENT"].includes(cmd.status) && Date.now() < end) {
      await sleep(400);
      cmd = await api("/access/open/" + cmd.id);
    }
    toast(U.openResult(cmd), 6000);
  } catch (e) { toast("Lỗi: " + e.message, 6000); }
  if (pollers.access && !$("#view-access").classList.contains("hidden")) loadLogs().catch(() => {});
}
document.addEventListener("click", (ev) => {
  const btn = ev.target.closest("[data-open-zone]");
  if (btn) openDoor(+btn.dataset.openZone, btn.dataset.zoneName);
});

/* ---------- IoT & Wokwi ---------- */
loaders.iot = async () => {
  const s = await api("/iot/status");
  setHtml("#iot-status", `<p><span class="pill ${s.mode === "connected" ? "on" : ""}">${s.mode}</span></p>
    <table><tr><td>Broker</td><td class="mono">${s.host || "(chưa cấu hình – chế độ offline)"}:${s.port}</td></tr>
    <tr><td>Topic</td><td class="mono">${s.topic}</td></tr><tr><td>Đã gửi</td><td>${s.sent}</td></tr><tr><td>Đang chờ gửi</td><td>${s.pending}</td></tr></table>`);
  const devs = await api("/devices");
  setHtml("#dev-body", devs.map((d) => {
    const st = d.kind === "station";
    return `<tr><td class="mono">${U.escapeHtml(d.id)}</td><td>${U.deviceKindLabel(d.kind)}</td><td>${U.escapeHtml(d.zone || "–")}</td>
      <td><span class="badge ${d.online ? "ok" : "muted"}">${d.online ? "Đang kết nối" : "Mất kết nối"}</span></td>
      <td>${st ? U.doorLabel(d) : "–"}</td><td>${st ? U.relayLabel(d.relay) : "–"}</td>
      <td>${d.last_seen ? U.formatDateVi(d.last_seen) + " " + d.last_seen.slice(11, 19) : "Chưa từng kết nối"}</td><td class="num">${d.frames}</td>
      <td style="text-align:right">${d.zone_id ? `<button class="btn sm" data-open-zone="${d.zone_id}" data-zone-name="${U.escapeHtml(d.zone)}">Mở cửa</button>` : ""}</td></tr>`;
  }).join("") || `<tr><td colspan="9" class="sub">Chưa có thiết bị gửi dữ liệu</td></tr>`);
  const ev = await api("/iot/events?limit=30");
  setHtml("#iot-body", ev.map((e) => `<tr><td>${new Date(e.ts).toLocaleTimeString("vi-VN")}</td><td>${U.escapeHtml(e.type)}</td><td class="mono">${U.escapeHtml(JSON.stringify(e.data))}</td></tr>`).join("")
    || `<tr><td colspan="3" class="sub">Chưa có sự kiện</td></tr>`);
};
pollers.iot = loaders.iot;

/* ---------- ca làm việc + lịch ---------- */
let editingShift = null;
loaders.shifts = async () => {
  await loadShifts();
  $("#shift-body").innerHTML = shifts.map((s) => `<tr><td>${U.escapeHtml(s.name)} ${(s.overnight || s.end < s.start) ? '<span class="badge info">Qua đêm</span>' : ""}</td><td class="mono">${s.start}–${s.end}</td><td class="num">${s.grace}'</td>
    <td style="text-align:right"><button class="btn sm" data-sedit="${s.id}">Sửa</button> <button class="btn sm danger" data-sdel="${s.id}">Xoá</button></td></tr>`).join("");
  if (!$("#sch-from").value) {
    const d = new Date(); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); $("#sch-from").value = U.isoDate(d);
  }
  const rows = await api(`/schedule?day_from=${$("#sch-from").value}&days=7`);
  const days = rows.length ? rows[0].days.map((d) => d.day) : [];
  const wd = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
  $("#sch-table").className = "sched";
  $("#sch-table").innerHTML = `<thead><tr><th>Nhân viên</th>${days.map((d) => `<th>${wd[new Date(d + "T00:00").getDay()]} ${U.formatDateVi(d).slice(0, 5)}</th>`).join("")}</tr></thead><tbody>` +
    rows.map((r) => `<tr><td>${U.escapeHtml(r.name)} <span class="pill">${U.escapeHtml(r.code)}</span></td>` + r.days.map((d) => {
      const off = !d.override && (d.holiday || d.weekend);  // ngày nghỉ đã xếp ca thì hiện ca
      const cls = off ? "off" : d.leave ? "leave" : "";
      const txt = off ? U.escapeHtml(d.holiday ? "Lễ: " + d.holiday : "Nghỉ") : d.leave ? U.leaveTypeLabel(d.leave) : U.escapeHtml(d.shift);
      return `<td class="cell ${cls}" data-emp="${r.employee_id}" data-day="${d.day}" data-shift="${d.override ? d.shift_id : ""}" title="${d.override ? "Đã đổi ca" : ""}">${txt}${d.override ? " ✱" : ""}</td>`;
    }).join("") + "</tr>").join("") + "</tbody>";
  await loadHolidays();
};
async function loadHolidays() {
  if (!$("#hol-year").value) $("#hol-year").value = new Date().getFullYear();
  const wd = ["Chủ nhật", "Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7"];
  const rows = await api("/holidays?year=" + encodeURIComponent($("#hol-year").value));
  $("#hol-body").innerHTML = rows.map((h) => `<tr><td>${wd[new Date(h.day + "T00:00").getDay()]}, ${U.formatDateVi(h.day)}</td><td>${U.escapeHtml(h.name)}</td>
    <td style="text-align:right"><button class="btn sm danger" data-hdel="${h.day}">Xoá</button></td></tr>`).join("")
    || `<tr><td colspan="3" class="sub">Năm này chưa có ngày lễ nào</td></tr>`;
}
$("#hol-year").onchange = () => loadHolidays().catch((e) => toast("Lỗi: " + e.message));
$("#btn-add-hol").onclick = async () => {
  const r = await askFields("Thêm ngày lễ", [{ name: "name", label: "Tên ngày lễ" }, { name: "day_from", label: "Từ ngày", type: "date" },
    { name: "day_to", label: "Đến ngày (bỏ trống nếu một ngày)", type: "date" }], "Thêm");
  if (!r) return;
  try {
    const added = await api("/holidays", jsonOpts("POST", r));
    $("#hol-year").value = added[0].day.slice(0, 4);
    toast(`Đã thêm ${added.length} ngày lễ`); loaders.shifts();
  } catch (e) { toast("Lỗi: " + e.message); }
};
$("#hol-body").addEventListener("click", async (ev) => {
  const day = ev.target.dataset.hdel; if (!day) return;
  if (!(await askConfirm("Xoá ngày lễ", `Xoá ngày lễ ${U.formatDateVi(day)}? Ngày này sẽ tính lại là ngày làm việc.`))) return;
  try { await api("/holidays/" + day, { method: "DELETE" }); toast("Đã xoá ngày lễ"); loaders.shifts(); }
  catch (e) { toast("Lỗi: " + e.message); }
});
$("#btn-sch").onclick = loaders.shifts;
$("#sch-table").addEventListener("click", async (ev) => {
  const td = ev.target.closest("td.cell"); if (!td) return;
  const r = await askFields(`Đổi ca ngày ${U.formatDateVi(td.dataset.day)}`, [{ name: "shift", label: "Ca làm việc", value: td.dataset.shift,
    options: [["", "Theo ca mặc định của nhân viên"], ...shifts.map((s) => [s.id, `${s.name} (${s.start}–${s.end})`])] }], "Lưu");
  if (!r) return;
  try {
    await api("/schedule/override", jsonOpts("PUT", { employee_id: +td.dataset.emp, day: td.dataset.day, shift_id: r.shift ? +r.shift : null }));
    toast(!r.shift && td.classList.contains("off")
      ? "Ngày này vẫn là ngày nghỉ. Muốn tính công thì chọn một ca cụ thể."
      : "Đã cập nhật lịch");
    loaders.shifts();
  } catch (e) { toast("Lỗi: " + e.message); }
});
function openShift(s) {
  editingShift = s ? s.id : null; const f = $("#shift-form");
  f.name.value = s ? s.name : ""; f.start.value = s ? s.start : "08:00"; f.end.value = s ? s.end : "17:00"; f.grace.value = s ? s.grace : 10;
  $("#shift-dialog").showModal();
}
$("#btn-add-shift").onclick = () => openShift(null);
$("#shift-body").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button"); if (!btn) return;
  if (btn.dataset.sedit) openShift(shifts.find((s) => s.id == btn.dataset.sedit));
  if (btn.dataset.sdel && await askConfirm("Xoá ca làm việc", "Xoá ca này? Nhân viên đang dùng sẽ về ca mặc định.")) {
    await api("/shifts/" + btn.dataset.sdel, { method: "DELETE" }); loaders.shifts();
  }
});
$("#shift-save").onclick = async () => {
  const f = $("#shift-form");
  const d = { name: f.name.value.trim(), start: f.start.value, end: f.end.value, grace: +f.grace.value || 0 };
  try {
    await api(editingShift ? "/shifts/" + editingShift : "/shifts", jsonOpts(editingShift ? "PUT" : "POST", d));
    $("#shift-dialog").close(); toast("Đã lưu ca"); loaders.shifts();
  } catch (e) { toast("Lỗi: " + e.message); }
};

/* ---------- duyệt đơn nghỉ ---------- */
let leaveRows = [], decidingLeave = null;
function setLeaveCount(n) {
  $("#leave-count").textContent = n;
  $("#leave-count").classList.toggle("hidden", !n);
}
async function refreshLeaveCount() {
  try { setLeaveCount((await api("/leaves?status=PENDING")).length); } catch (e) { /* không chặn màn hình chính */ }
}
function renderLeaves() {
  const st = $("#lv-status").value, q = $("#lv-q").value.trim().toLowerCase();
  const rows = leaveRows.filter((l) => (!st || l.status === st) &&
    (!q || l.code.toLowerCase().includes(q) || l.name.toLowerCase().includes(q)));
  $("#lv-body").innerHTML = rows.map((l) => {
    const range = U.formatDateVi(l.day_from) + (l.day_to !== l.day_from ? " – " + U.formatDateVi(l.day_to) : "");
    const actions = l.status === "PENDING"
      ? `<button class="btn sm primary" data-lv-ok="${l.id}">Duyệt</button> <button class="btn sm danger" data-lv-no="${l.id}">Từ chối</button>`
      : (l.decided_at ? `<span class="sub" style="margin:0">${U.formatDateVi(l.decided_at)} ${U.formatTime(l.decided_at)}</span>` : "");
    return `<tr>
      <td>${U.formatDateVi(l.created_at)} ${U.formatTime(l.created_at)}</td>
      <td>${U.escapeHtml(l.name)} <span class="pill">${U.escapeHtml(l.code)}</span></td>
      <td>${U.escapeHtml(l.department || "–")}</td>
      <td>${U.escapeHtml(U.leaveTypeLabel(l.type))}</td>
      <td>${range}</td>
      <td class="num">${l.days}</td>
      <td>${U.escapeHtml(l.reason || "–")}</td>
      <td><span class="badge ${U.leaveStatusClass(l.status)}">${U.escapeHtml(U.leaveStatusLabel(l.status))}</span>${l.note ? `<div class="sub" style="margin:2px 0 0">${U.escapeHtml(l.note)}</div>` : ""}</td>
      <td style="text-align:right;white-space:nowrap">${actions}</td>
    </tr>`;
  }).join("") || `<tr><td colspan="9" class="sub">${st === "PENDING" && !q ? "Không còn đơn nào chờ duyệt" : "Không có đơn phù hợp bộ lọc"}</td></tr>`;
}
loaders.leaves = async () => {
  leaveRows = await api("/leaves");
  const count = (s) => leaveRows.filter((l) => l.status === s).length;
  $("#lv-kpi-pending").textContent = count("PENDING");
  $("#lv-kpi-approved").textContent = count("APPROVED");
  $("#lv-kpi-rejected").textContent = count("REJECTED");
  setLeaveCount(count("PENDING"));
  renderLeaves();
};
$("#btn-lv-refresh").onclick = () => loaders.leaves().catch((e) => toast("Lỗi: " + e.message));
$("#lv-status").onchange = renderLeaves;
$("#lv-q").addEventListener("input", renderLeaves);

async function openLeaveDialog(l, approve) {
  let bal = null;
  if (l.type === "ANNUAL") {
    try { bal = (await api(`/employees/${l.employee_id}?year=${l.day_from.slice(0, 4)}`)).leave_balance; }
    catch (e) { return toast("Lỗi: " + e.message); }
  }
  decidingLeave = { id: l.id, approve };
  $("#lv-dialog-title").textContent = approve ? "Duyệt đơn nghỉ" : "Từ chối đơn nghỉ";
  $("#lv-detail").innerHTML = `<strong>${U.escapeHtml(l.name)}</strong> <span class="pill">${U.escapeHtml(l.code)}</span>
    <div style="margin-top:6px">${U.escapeHtml(U.leaveTypeLabel(l.type))} · ${U.formatDateVi(l.day_from)} – ${U.formatDateVi(l.day_to)} · ${l.days} ngày</div>
    <div class="sub" style="margin:4px 0 0">Lý do: ${U.escapeHtml(l.reason || "không ghi")}</div>
    ${bal ? `<div class="sub" style="margin:4px 0 0">Phép năm ${bal.year}: đã dùng ${bal.used}/${bal.quota} ngày, còn ${bal.remaining} ngày</div>` : ""}`;
  $("#lv-note-label").textContent = approve ? "Ghi chú (không bắt buộc)" : "Lý do từ chối *";
  $("#lv-note-err").textContent = "";
  $("#lv-form").note.value = "";
  $("#lv-save").textContent = approve ? "Duyệt" : "Từ chối";
  $("#lv-save").className = "btn " + (approve ? "primary" : "danger");
  $("#leave-dialog").showModal();
}
$("#lv-body").addEventListener("click", (ev) => {
  const btn = ev.target.closest("button"); if (!btn) return;
  const id = btn.dataset.lvOk || btn.dataset.lvNo;
  openLeaveDialog(leaveRows.find((l) => l.id == id), !!btn.dataset.lvOk);
});
$("#lv-save").onclick = async () => {
  const { id, approve } = decidingLeave, note = $("#lv-form").note.value.trim();
  if (!approve && !note) { $("#lv-note-err").textContent = "Hãy ghi lý do để nhân viên biết"; return; }
  $("#lv-save").disabled = true;
  try {
    await api(`/leaves/${id}/decide`, jsonOpts("POST", { approve, note }));
    toast(approve ? "Đã duyệt đơn nghỉ" : "Đã từ chối đơn nghỉ");
  } catch (e) { toast("Lỗi: " + e.message); }
  $("#lv-save").disabled = false;
  $("#leave-dialog").close();
  loaders.leaves().catch((e) => toast("Lỗi: " + e.message));
};

/* ---------- bảng lương ---------- */
let payRows = [], salaryEmp = null;
function renderPayroll() {
  const q = $("#pay-q").value.trim().toLowerCase(), dept = $("#pay-dept").value;
  const rows = payRows.filter((r) => (!dept || r.department === dept) &&
    (!q || r.code.toLowerCase().includes(q) || r.name.toLowerCase().includes(q)));
  const t = U.payrollTotals(rows);
  $("#pay-kpi-net").textContent = U.formatMoney(t.net);
  $("#pay-kpi-allowance").textContent = U.formatMoney(t.allowance);
  $("#pay-kpi-penalty").textContent = U.formatMoney(t.penalty);
  $("#pay-kpi-missing").textContent = t.missing + " người";
  $("#pay-body").innerHTML = rows.map((r) => `<tr>
    <td class="mono">${U.escapeHtml(r.code)}</td><td>${U.escapeHtml(r.name)}</td><td>${U.escapeHtml(r.department || "–")}</td>
    <td class="num">${r.standard_days}</td><td class="num">${r.days_present}${r.missing_out ? `<br><span class="badge warn" style="white-space:nowrap" title="Ca có giờ vào nhưng thiếu giờ kết thúc, vẫn tính công. Xem và sửa ở Bảng chấm công">${r.missing_out} ca thiếu giờ ra</span>` : ""}${r.half_days ? `<br><span class="sub" style="margin:0;white-space:nowrap">${r.half_days} ngày nửa công</span>` : ""}${r.unscheduled_days ? `<br><span class="badge warn" style="white-space:nowrap" title="Đi làm cuối tuần hoặc ngày lễ mà chưa được xếp ca nên chưa tính công. Xếp ca ngày đó ở Ca làm việc, Lịch tuần thì được tính">${r.unscheduled_days} ngày chưa xếp ca</span>` : ""}</td><td class="num">${r.paid_leave}${r.holidays ? `<br><span class="sub" style="margin:0;white-space:nowrap">gồm ${r.holidays} ngày lễ</span>` : ""}</td>
    <td class="num">${r.unpaid_leave}</td><td class="num">${r.absent}</td><td class="num">${r.late_minutes}</td>
    <td class="num">${r.base_salary > 0 ? U.formatMoney(r.base_salary) : '<span class="badge warn">Chưa nhập</span>'}</td>
    <td class="num">${U.formatMoney(r.allowance)}</td><td class="num">${U.formatMoney(r.overtime_pay)}${r.overtime_hours ? `<br><span class="sub" style="margin:0;white-space:nowrap">${r.overtime_hours} giờ</span>` : ""}${r.overtime_unpaid_hours ? `<br><span class="badge warn" style="white-space:nowrap" title="Đã đăng ký tăng ca nhưng ngày đó không có lượt vào ca nên chưa tính tiền">${r.overtime_unpaid_hours} giờ chưa tính</span>` : ""}</td><td class="num">${U.formatMoney(-r.late_penalty)}</td>
    <td class="num"><strong>${U.formatMoney(r.net_salary)}</strong></td>
    <td style="text-align:right"><button class="btn sm" data-sal="${r.employee_id}" style="white-space:nowrap" title="Sửa lương và phụ cấp">Sửa</button></td></tr>`).join("")
    || `<tr><td colspan="15" class="sub">Không có nhân viên phù hợp</td></tr>`;
  $("#pay-foot").innerHTML = rows.length ? `<tr><td colspan="10">Tổng (${rows.length} nhân viên)</td>
    <td class="num">${U.formatMoney(t.allowance)}</td><td class="num">${U.formatMoney(t.overtime)}</td><td class="num">${U.formatMoney(-t.penalty)}</td>
    <td class="num">${U.formatMoney(t.net)}</td><td></td></tr>` : "";
}
loaders.payroll = async () => {
  const thisMonth = U.isoDate(new Date()).slice(0, 7);
  if (!$("#pay-month").value) $("#pay-month").value = thisMonth;
  const month = $("#pay-month").value;
  await fillDeptOptions("#pay-dept");
  const rows = await api("/payroll?month=" + encodeURIComponent(month));
  if (month !== $("#pay-month").value) return; // người dùng đã chọn tháng khác trong lúc chờ
  payRows = rows;
  $("#pen-now").textContent = `Phạt đi muộn: ${U.formatMoney((await api("/late-penalty?month=" + encodeURIComponent(month))).amount)} mỗi phút`;
  await loadOvertime(month);
  $("#pay-note").textContent = month === thisMonth ? "Tháng đang chạy: công tạm tính đến hôm nay, đã cộng cả ngày phép được duyệt đến cuối tháng." : "";
  renderPayroll();
};
async function loadOvertime(month) {
  const rows = await api("/overtime?month=" + encodeURIComponent(month));
  $("#ot-body").innerHTML = rows.map((r) => `<tr><td>${U.formatDateVi(r.day)}</td><td class="mono">${U.escapeHtml(r.code)}</td><td>${U.escapeHtml(r.name)}</td>
    <td class="num">${r.hours}</td><td class="num">${r.rate * 100}%</td><td>${U.escapeHtml(r.note || "–")}</td>
    <td>${r.attended ? '<span class="badge ok">Tính lương</span>' : '<span class="badge warn" title="Ngày này chưa có lượt vào ca nên chưa tính tiền">Chưa có chấm công</span>'}</td>
    <td style="text-align:right"><button class="btn sm danger" data-odel="${r.employee_id}" data-oday="${r.day}">Xoá</button></td></tr>`).join("")
    || `<tr><td colspan="8" class="sub">Tháng này chưa đăng ký tăng ca</td></tr>`;
}
$("#btn-add-ot").onclick = async () => {
  try {
    const month = $("#pay-month").value, today = U.isoDate(new Date());
    const emps = (await api("/employees")).filter((e) => e.active && e.contract_type !== "RESIGNED");
    if (!emps.length) return toast("Chưa có nhân viên đang làm");
    const r = await askFields("Đăng ký tăng ca", [
      { name: "employee_id", label: "Nhân viên", options: emps.map((e) => [e.id, `${e.code} · ${e.name}`]) },
      { name: "day", label: "Ngày", type: "date", value: today.startsWith(month) ? today : month + "-01" },
      { name: "hours", label: "Số giờ làm thêm (0,5 đến 12)", value: "2" }, { name: "note", label: "Lý do" }], "Lưu");
    if (!r) return;
    const hours = Number(r.hours.trim().replace(",", "."));
    if (!r.day || !(hours > 0)) return toast("Hãy chọn ngày và nhập số giờ");
    await api("/overtime", jsonOpts("POST", { employee_id: +r.employee_id, day: r.day, hours, note: r.note }));
    $("#pay-month").value = r.day.slice(0, 7);
    toast("Đã lưu giờ tăng ca"); reloadPayroll();
  } catch (e) { toast("Lỗi: " + e.message); }
};
$("#ot-body").addEventListener("click", async (ev) => {
  const { odel, oday } = ev.target.dataset; if (!odel) return;
  if (!(await askConfirm("Xoá giờ tăng ca", `Xoá giờ tăng ca ngày ${U.formatDateVi(oday)}? Bảng lương sẽ tính lại.`))) return;
  try { await api(`/overtime/${odel}/${oday}`, { method: "DELETE" }); toast("Đã xoá giờ tăng ca"); reloadPayroll(); }
  catch (e) { toast("Lỗi: " + e.message); }
});
$("#btn-pen").onclick = async () => {
  try {
    const month = $("#pay-month").value, now = await api("/late-penalty?month=" + encodeURIComponent(month));
    const r = await askFields("Tiền phạt đi muộn", [{ name: "amount", label: "Số tiền mỗi phút muộn (₫), 0 là không phạt", type: "number", value: now.amount },
      { name: "month_from", label: "Áp dụng từ tháng (các tháng trước giữ mức cũ)", type: "month", value: month }], "Lưu");
    if (!r) return;
    if (!/^\d{1,7}$/.test(r.amount) || !r.month_from) return toast("Hãy nhập số tiền nguyên, không âm và chọn tháng");
    await api("/late-penalty", jsonOpts("PUT", { amount: +r.amount, month_from: r.month_from }));
    toast("Đã lưu tiền phạt"); reloadPayroll();
  } catch (e) { toast("Lỗi: " + e.message); }
};
const reloadPayroll = () => loaders.payroll().catch((e) => toast("Lỗi: " + e.message));
$("#btn-pay").onclick = reloadPayroll;
$("#pay-month").onchange = reloadPayroll;
$("#pay-q").addEventListener("input", renderPayroll);
$("#pay-dept").onchange = renderPayroll;
$("#btn-pay-export").onclick = (ev) => {
  ev.preventDefault();
  const m = $("#pay-month").value;
  download("/payroll/export.csv?month=" + encodeURIComponent(m), `bangluong-${m}.csv`);
};
$("#pay-body").addEventListener("click", (ev) => {
  const btn = ev.target.closest("button"); if (!btn) return;
  const r = payRows.find((x) => x.employee_id == btn.dataset.sal), f = $("#sal-form");
  salaryEmp = r.employee_id;
  $("#sal-name").textContent = r.name;
  f.base_salary.value = r.base_salary || ""; f.allowance.value = r.allowance_full;
  f.salary_from.value = $("#pay-month").value;
  $("#sal-err-base_salary").textContent = ""; $("#sal-err-allowance").textContent = ""; $("#sal-err-salary_from").textContent = "";
  $("#salary-dialog").showModal();
});
$("#sal-save").onclick = async () => {
  const f = $("#sal-form"), d = { base_salary: f.base_salary.value, allowance: f.allowance.value, salary_from: f.salary_from.value };
  const errs = U.validateSalary(d);
  for (const k of ["base_salary", "allowance", "salary_from"]) $("#sal-err-" + k).textContent = errs[k] || "";
  if (Object.keys(errs).length) return;
  try {
    await api("/employees/" + salaryEmp, jsonOpts("PUT", { base_salary: +d.base_salary, allowance: +d.allowance || 0, salary_from: d.salary_from }));
    $("#salary-dialog").close(); toast(`Đã lưu lương, áp dụng từ tháng ${d.salary_from.slice(5)}/${d.salary_from.slice(0, 4)}`); reloadPayroll();
  } catch (e) { toast("Lỗi: " + e.message); }
};

/* ---------- khu vực + nhật ký ra vào ---------- */
let zones = [], editingZone = null;
loaders.access = async () => {
  zones = await api("/zones");
  const emps = await api("/employees");
  const nameOf = (id) => (emps.find((e) => e.id === id) || {}).code || "#" + id;
  $("#zone-body").innerHTML = zones.map((z) => {
    const req = ["RFID", z.require_pin && "PIN", z.require_face && "Khuôn mặt", z.only_in_shift && "trong ca"].filter(Boolean).join(" + ");
    return `<tr><td>${U.escapeHtml(z.name)} ${z.is_entrance ? '<span class="badge ok">chấm công</span>' : ""}</td><td class="mono">${U.escapeHtml(z.device_id)}</td>
      <td class="mono">${U.escapeHtml(z.camera_id || "–")}</td><td>${req}</td><td>${z.all_staff ? "Tất cả" : z.employee_ids.map(nameOf).join(", ") || "<span class='sub'>chưa ai</span>"}</td>
      <td style="text-align:right;white-space:nowrap">${z.device_id ? `<button class="btn sm primary" data-open-zone="${z.id}" data-zone-name="${U.escapeHtml(z.name)}">Mở cửa</button> ` : ""}<button class="btn sm" data-zedit="${z.id}">Sửa</button> <button class="btn sm danger" data-zdel="${z.id}">Xoá</button></td></tr>`;
  }).join("");
  $("#zone-emps").innerHTML = emps.map((e) => `<option value="${e.id}">${U.escapeHtml(e.code + " – " + e.name)}</option>`).join("");
  await loadLogs();
};
async function loadLogs() {
  const logs = await api("/access/logs?limit=100");
  setHtml("#log-body", logs.map((l) => `<tr><td>${U.formatDateVi(l.ts)} ${l.ts.slice(11, 19)}</td><td>${U.escapeHtml(l.zone || l.device_id)}</td>
    <td>${l.name ? U.escapeHtml(l.name) + ` <span class="pill">${U.escapeHtml(l.code)}</span>` : '<span class="sub">?</span>'}</td>
    <td class="mono">${U.escapeHtml(l.uid || "–")}</td><td>${U.escapeHtml(l.method || "")}</td>
    <td><span class="badge ${U.accessClass(l.result)}">${U.accessLabel(l.result)}</span></td><td class="sub" style="margin:0">${U.escapeHtml(l.reason || "")}</td></tr>`).join("")
    || `<tr><td colspan="7" class="sub">Chưa có lượt quẹt thẻ</td></tr>`);
}
pollers.access = loadLogs;
$("#btn-logs").onclick = loadLogs;
function openZone(z) {
  editingZone = z ? z.id : null; const f = $("#zone-form");
  for (const k of ["name", "device_id", "camera_id"]) f[k].value = z ? z[k] || "" : "";
  for (const k of ["is_entrance", "all_staff", "require_pin", "require_face", "only_in_shift"]) f[k].checked = z ? !!z[k] : false;
  [...$("#zone-emps").options].forEach((o) => (o.selected = !!z && z.employee_ids.includes(+o.value)));
  $("#zone-dialog").showModal();
}
$("#btn-add-zone").onclick = () => openZone(null);
$("#zone-body").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button"); if (!btn) return;
  if (btn.dataset.zedit) openZone(zones.find((z) => z.id == btn.dataset.zedit));
  if (btn.dataset.zdel && await askConfirm("Xoá khu vực", "Xoá khu vực kiểm soát ra vào này?")) {
    await api("/zones/" + btn.dataset.zdel, { method: "DELETE" }); loaders.access();
  }
});
$("#zone-save").onclick = async () => {
  const f = $("#zone-form"), d = {};
  for (const k of ["name", "device_id", "camera_id"]) d[k] = f[k].value.trim();
  for (const k of ["is_entrance", "all_staff", "require_pin", "require_face", "only_in_shift"]) d[k] = f[k].checked ? 1 : 0;
  d.employee_ids = [...$("#zone-emps").selectedOptions].map((o) => +o.value);
  try { await api(editingZone ? "/zones/" + editingZone : "/zones", jsonOpts(editingZone ? "PUT" : "POST", d)); $("#zone-dialog").close(); loaders.access(); }
  catch (e) { toast("Lỗi: " + e.message); }
};

/* ---------- quản lý tài khoản quản trị viên ---------- */
loaders.admins = async () => {
  const rows = await api("/admins");
  const meId = ME && ME.user ? ME.user.id : -1;
  $("#admin-body").innerHTML = rows.map((a) => {
    const isMe = a.id === meId;
    return `<tr>
      <td class="mono">${U.escapeHtml(a.username)} ${isMe ? '<span class="badge info">Bạn</span>' : ""}</td>
      <td>${U.escapeHtml(a.display_name || "–")}</td>
      <td>${a.active ? '<span class="badge ok">Hoạt động</span>' : '<span class="badge err">Đã khoá</span>'}</td>
      <td class="mono">${U.formatDateVi(a.created_at)}</td>
      <td style="text-align:right;white-space:nowrap">
        <button class="btn sm" data-adm-pw="${a.id}">Đặt MK</button>
        ${isMe ? "" : `<button class="btn sm" data-adm-toggle="${a.id}" data-cur="${a.active}">${a.active ? "Khoá" : "Mở"}</button>
        <button class="btn sm danger" data-adm-del="${a.id}" data-uname="${U.escapeHtml(a.username)}">Xoá</button>`}
      </td>
    </tr>`;
  }).join("");
};
$("#btn-add-admin").onclick = () => {
  $("#adm-form").reset();
  $("#admin-dialog").showModal();
};
$("#adm-save").onclick = async () => {
  const f = $("#adm-form");
  try {
    await api("/admins", jsonOpts("POST", {
      username: f.username.value.trim(),
      display_name: f.display_name.value.trim(),
      password: f.password.value,
    }));
    $("#admin-dialog").close();
    toast("Đã tạo tài khoản quản trị viên");
    loaders.admins();
  } catch (e) { toast("Lỗi: " + e.message); }
};
$("#admin-body").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button"); if (!btn) return;
  const d = btn.dataset;
  if (d.admPw) {
    const pw = await askText("Đặt lại mật khẩu", "Mật khẩu mới (ít nhất 6 ký tự)", { password: true }); if (!pw) return;
    try { await api("/admins/" + d.admPw, jsonOpts("PUT", { password: pw })); toast("Đã cập nhật mật khẩu"); }
    catch (e) { toast("Lỗi: " + e.message); }
  }
  if (d.admToggle) {
    const next = d.cur === "1" ? 0 : 1;
    try { await api("/admins/" + d.admToggle, jsonOpts("PUT", { active: next })); toast(next ? "Đã mở khoá tài khoản" : "Đã khoá tài khoản"); loaders.admins(); }
    catch (e) { toast("Lỗi: " + e.message); }
  }
  if (d.admDel) {
    if (!(await askConfirm("Xoá quản trị viên", `Xoá vĩnh viễn tài khoản "${d.uname}"?`))) return;
    try { await api("/admins/" + d.admDel, { method: "DELETE" }); toast("Đã xoá tài khoản"); loaders.admins(); }
    catch (e) { toast("Lỗi: " + e.message); }
  }
});

/* ---------- khởi động ---------- */
/* Hỏi lại định kỳ: mở trang hoặc Desktop trước khi bật server thì dòng này tự đúng lại khi server chạy. */
const refreshHealth = () => api("/health").then((h) => {
  $("#sysinfo").innerHTML = `Server v${h.version}<br>att_codec: ${h.attcodec}<br>Mẫu mặt: ${h.faces_loaded}<br>Liveness: ${h.liveness || "off"}<br>IoT: ${h.iot}`;
  updateLivenessBadge();
}).catch(() => ($("#sysinfo").textContent = "Mất kết nối server"));
refreshHealth(); setInterval(refreshHealth, 15000);
if (TOKEN) afterLogin().catch(() => showLogin()); else showLogin();
