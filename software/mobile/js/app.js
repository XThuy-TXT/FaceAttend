/* App FaceAttend. Quản trị viên: chấm công, cửa, thiết bị. Trưởng phòng: phòng mình, duyệt nghỉ. Nhân viên: công, lịch ca, xin nghỉ, lương. */
(function () {
  "use strict";
  const L = window.MobileLogic;
  const $ = (id) => document.getElementById(id);
  const TOKEN = "fa_mobile_token", SERVER = "fa_mobile_server";
  // Trong APK giao diện nằm sẵn trong máy (file://) nên phải biết địa chỉ server; mở qua /m/ thì cùng địa chỉ.
  const NATIVE = location.protocol === "file:";
  // Server kiểm tra quyền lại ở mọi API; bảng này chỉ quyết định hiện nút nào.
  const VIEWS = { ADMIN: ["att", "door", "dev", "acc"], MANAGER: ["team", "approve", "me", "acc"], EMPLOYEE: ["mine", "sched", "leave", "pay", "acc"] };
  // Trưởng phòng có nhiều màn hình hơn nên gom vào hai nhóm, mỗi nhóm có hàng nút phụ ở trên.
  const GROUPS = { team: [["att", "Chấm công"], ["emps", "Nhân viên"], ["tpay", "Lương"]], me: [["mine", "Công"], ["sched", "Lịch ca"], ["leave", "Nghỉ"], ["pay", "Lương"]] };
  const REFRESH_MS = 10000, POLL_MS = 500, POLL_LIMIT_MS = 25000;
  const TITLES = { sched: "Lịch ca của tôi", leave: "Xin nghỉ", pay: "Phiếu lương", emps: "Nhân viên phòng", tpay: "Lương phòng", approve: "Duyệt đơn nghỉ", mine: "Công của tôi", att: "Chấm công", door: "Cửa", dev: "Thiết bị", acc: "Tài khoản" };
  const STATUS = {
    ON_TIME: ["Đúng giờ", "ok"], LATE: ["Đi muộn", "warn"], EARLY_LEAVE: ["Về sớm", "warn"],
    NORMAL_OUT: ["Kết thúc ca", "ok"], LEAVE: ["Nghỉ phép", "info"], ABSENT: ["Vắng", "err"],
  };
  const pad = (n) => String(n).padStart(2, "0");
  const hhmm = (iso) => (iso ? iso.slice(11, 16) : "--:--");
  const todayIso = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };

  const lastTab = { team: "att", me: "mine" }; // nhóm -> màn hình đang xem trong nhóm
  let view = "acc", rows = [], loadNo = 0, myId = null, month = todayIso().slice(0, 7);
  const commands = {}; // zone_id -> {text, tone, busy}: giữ kết quả lệnh khi danh sách tự làm mới

  // Dữ liệu từ server luôn đưa vào bằng textContent, không ghép HTML.
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function fill(list, items, emptyText) {
    $(list).replaceChildren(...(items.length ? items : [el("li", "empty", emptyText)]));
  }

  async function api(path, opts) {
    const o = Object.assign({ headers: {} }, opts);
    const tok = localStorage.getItem(TOKEN);
    if (tok) o.headers.Authorization = "Bearer " + tok;
    if (o.json) { o.body = JSON.stringify(o.json); o.headers["Content-Type"] = "application/json"; }
    let r;
    try { r = await fetch((NATIVE ? localStorage.getItem(SERVER) || "" : "") + path, o); } catch (_) { throw Object.assign(new Error(L.httpMessage(0)), { status: 0 }); }
    const body = await r.json().catch(() => ({}));
    if (!r.ok) {
      const err = Object.assign(new Error(L.httpMessage(r.status, body.detail)), { status: r.status });
      if (r.status === 401 && tok && !o.keepSession) showLogin("Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.");
      throw err;
    }
    return body;
  }

  // ---------- đăng nhập ----------
  function showLogin(msg) {
    localStorage.removeItem(TOKEN);
    $("app").hidden = true; $("login").hidden = false;
    $("loginError").textContent = msg || "";
    for (const d of document.querySelectorAll("dialog[open]")) d.close();
  }
  async function start() {
    if (!localStorage.getItem(TOKEN)) return showLogin();
    $("login").hidden = true; $("app").hidden = false;
    const role = localStorage.getItem("fa_mobile_role");
    const views = VIEWS[role] || VIEWS.EMPLOYEE;
    $("apCount").hidden = true;
    for (const b of document.querySelectorAll("nav button")) b.hidden = !views.includes(b.dataset.view);
    show(views[0]);
    try {
      const { user } = await api("/api/me");
      myId = user.employee_id;
      if (user.role !== role) { localStorage.setItem("fa_mobile_role", user.role); return start(); }
      $("who").textContent = `${user.employee_name || user.display_name || user.username} (${user.username})`;
      $("mustChange").hidden = !user.must_change;
      if (role === "MANAGER") { const wait = await api("/api/leaves?status=PENDING"); setCount(wait); if (view === "approve") refresh(); }
    } catch (_) { /* refresh() đã báo lỗi mạng */ }
  }
  $("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("loginError").textContent = "";
    if (NATIVE) {
      const origin = L.normalizeServer($("server").value);
      if (!origin) { $("loginError").textContent = "Nhập địa chỉ máy chạy server, ví dụ 192.168.1.10."; $("server").focus(); return; }
      localStorage.setItem(SERVER, origin); $("server").value = origin;
    }
    $("loginBtn").disabled = true;
    try {
      const r = await api("/api/auth/login", { method: "POST", json: { username: $("username").value.trim(), password: $("password").value, client: "app" } });
      localStorage.setItem(TOKEN, r.token);
      localStorage.setItem("fa_mobile_role", r.user.role);
      $("password").value = "";
      start();
    } catch (err) { $("loginError").textContent = err.message; }
    $("loginBtn").disabled = false;
  });
  $("logout").addEventListener("click", () => showLogin());

  // ---------- chuyển màn hình & làm mới ----------
  function show(v) {
    const group = GROUPS[v] ? v : Object.keys(GROUPS).find((g) => isShown(g) && GROUPS[g].some(([k]) => k === v));
    if (GROUPS[v]) v = lastTab[v]; else if (group) lastTab[group] = v;
    view = v;
    $("tabs").hidden = !group;
    if (group) $("tabs").replaceChildren(...GROUPS[group].map(([k, label]) => {
      const b = el("button", "", label);
      if (k === v) b.setAttribute("aria-current", "true");
      b.addEventListener("click", () => show(k));
      return b;
    }));
    $("title").textContent = TITLES[v];
    for (const k of Object.keys(TITLES)) $("v-" + k).hidden = k !== v;
    for (const b of document.querySelectorAll("nav button")) {
      if (b.dataset.view === (group || v)) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    }
    $("updated").textContent = "";
    window.scrollTo(0, 0);
    refresh();
  }
  const isShown = (v) => !document.querySelector(`nav button[data-view="${v}"]`).hidden;
  document.querySelector("nav").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (b) show(b.dataset.view);
  });
  const loaders = { sched: loadSchedule, leave: loadLeaves, pay: loadPay, emps: loadTeam, tpay: loadTeamPay, approve: loadApprovals, mine: loadMine, att: loadAttendance, door: loadDoors, dev: loadDevices };
  async function refresh() {
    if (!loaders[view] || $("app").hidden) return;
    const no = ++loadNo; // bỏ kết quả cũ nếu người dùng đã đổi ngày / đổi màn hình
    try {
      const render = await loaders[view]();
      if (no !== loadNo) return;
      render();
      $("offline").hidden = true;
      const d = new Date();
      $("updated").textContent = `Cập nhật ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
    } catch (err) {
      if (no !== loadNo || err.status === 401) return;
      $("offline").textContent = err.message; $("offline").hidden = false;
    }
  }
  setInterval(() => { if (!document.hidden) refresh(); }, REFRESH_MS);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

  // ---------- công của tôi (nhân viên) ----------
  async function loadMine() {
    const m = await api("/api/me/monthly?month=" + month);
    return () => {
      $("myDaysCount").textContent = m ? m.days_present : 0;
      $("myDaysText").textContent = `ngày đi làm trong ${monthText()}`;
    };
  }
  function stats(id, cells) {
    $(id).replaceChildren(...cells.map(([k, v]) => { const d = el("div"); d.append(el("dt", "", k), el("dd", "", v)); return d; }));
  }

  // ---------- lịch ca, xin nghỉ, phiếu lương của tôi ----------
  let calKey = "", picked = todayIso();
  async function loadSchedule() {
    const m = month, days = await api("/api/me/calendar?month=" + m);
    return () => {
      const today = todayIso(), key = JSON.stringify([today, days]);
      if (key === calKey) return; // không vẽ lại khi số liệu chưa đổi, tránh mất ô đang chọn bằng bàn phím
      calKey = key;
      const cells = days.map((d) => {
        const v = L.calendarDay(d), b = el("button", d.day === today ? "today" : "");
        b.type = "button"; b.dataset.day = d.day; b.setAttribute("aria-label", v.aria);
        b.append(el("b", "", +d.day.slice(8)), ...v.chips.map((c) => el("span", "chip " + c.tone, c.text)));
        b.addEventListener("click", () => { pick(d.day, v); $("dayDetail").scrollIntoView({ block: "nearest" }); });
        return [d.day, b, v];
      });
      $("calGrid").replaceChildren(...Array.from({ length: L.leadingBlanks(m + "-01") }, () => el("span")), ...cells.map((c) => c[1]));
      const cur = cells.find((c) => c[0] === picked) || cells.find((c) => c[0] === today) || cells[0];
      pick(cur[0], cur[2]);
    };
  }
  function pick(day, v) {
    picked = day;
    for (const b of $("calGrid").querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.day === day));
    $("dayTitle").textContent = (day === todayIso() ? "Hôm nay, " : "") + v.title;
    const items = v.items.map((i) => {
      const li = el("li");
      li.append(el("strong", "", i.name), el("span", "tag " + i.tone, i.label));
      if (i.hours) li.append(el("small", "wide", "Giờ làm " + i.hours));
      for (const [k, t] of i.lines) li.append(el("span", "", k), el("span", "money", t));
      return li;
    });
    if (v.off) items.unshift(el("li", "", v.off.detail));
    if (v.override) items.push(el("li", "empty", "Ngày này được đổi ca riêng."));
    fill("dayDetail", items, "Không có ca làm.");
  }

  async function loadLeaves() {
    const { balance: b, items } = await api("/api/me/leaves");
    return () => {
      $("leaveYear").textContent = `Phép năm ${b.year} (ngày)`;
      stats("leaveStats", [["Được nghỉ", b.quota], ["Đã nghỉ", b.used], ["Chờ duyệt", b.pending], ["Còn lại", b.remaining - b.pending]]);
      fill("leaveList", items.map((l) => {
        const li = leaveItem(l, L.leaveView(l).what);
        if (l.status === "PENDING") li.append(actions(["Huỷ đơn", "secondary", () => cancelLeave(l)]));
        return li;
      }), "Bạn chưa gửi đơn nào.");
    };
  }
  function leaveItem(l, title, sub) {
    const v = L.leaveView(l), li = el("li");
    li.append(el("strong", "", title), el("span", "tag " + v.tone, v.label));
    for (const t of [sub, v.reason && "Lý do: " + v.reason, v.note && "Phản hồi: " + v.note]) if (t) li.append(el("small", "wide", t));
    return li;
  }
  function actions(...buttons) {
    const box = el("div", "actions");
    box.append(...buttons.map(([text, cls, run]) => {
      const b = el("button", cls, text); b.type = "button";
      b.addEventListener("click", run);
      return b;
    }));
    return box;
  }
  function leaveMsg(tone, text) { $("lvMsg").className = tone; $("lvMsg").textContent = text; }
  async function cancelLeave(l) {
    try { await api(`/api/me/leaves/${l.id}/cancel`, { method: "POST" }); leaveMsg("ok", "Đã huỷ đơn."); }
    catch (err) { leaveMsg("err", err.message); }
    refresh();
  }
  $("lvFrom").addEventListener("change", () => { if (!$("lvTo").value || $("lvTo").value < $("lvFrom").value) $("lvTo").value = $("lvFrom").value; });
  $("leaveForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("lvSend").disabled = true;
    try {
      await api("/api/me/leaves", { method: "POST", json: { type: $("lvType").value, day_from: $("lvFrom").value, day_to: $("lvTo").value, reason: $("lvReason").value.trim() } });
      e.target.reset(); leaveMsg("ok", "Đã gửi đơn, đang chờ duyệt.");
      refresh();
    } catch (err) { leaveMsg("err", err.message); }
    $("lvSend").disabled = false;
  });

  const monthText = () => `tháng ${month.slice(5)}/${month.slice(0, 4)}`;
  const partial = () => (month === todayIso().slice(0, 7) ? ", tạm tính đến hôm nay" : "");
  function setMonth(m) {
    month = m || todayIso().slice(0, 7);
    for (const i of document.querySelectorAll("[data-month] input")) i.value = month;
  }
  for (const bar of document.querySelectorAll("[data-month]")) {
    const arrow = (n, label, icon) => {
      const b = el("button", "icon"); b.setAttribute("aria-label", label);
      b.innerHTML = `<svg><use href="#${icon}"/></svg>`;
      b.addEventListener("click", () => { setMonth(L.shiftMonth(month, n)); refresh(); });
      return b;
    };
    const input = el("input"); input.type = "month"; input.setAttribute("aria-label", "Chọn tháng");
    input.addEventListener("change", () => { setMonth(/^\d{4}-\d{2}$/.test(input.value) ? input.value : ""); refresh(); });
    bar.append(arrow(-1, "Tháng trước", "i-prev"), input, arrow(1, "Tháng sau", "i-next"));
  }
  setMonth(month);

  async function loadPay() {
    const p = await api("/api/me/payslip?month=" + month);
    return () => {
      if (!p || !p.base_salary) return $("paySlip").replaceChildren(el("p", "card", "Chưa có lương cơ bản trong hồ sơ. Hãy báo quản trị viên."));
      const list = el("ul", "list"), lines = L.payslipRows(p);
      list.append(...lines.map(([k, v], i) => {
        const last = i === lines.length - 1, li = el("li", last ? "total" : "");
        li.append(el(last ? "strong" : "span", "", k), el(last ? "strong" : "span", "money", v));
        if (last && partial()) li.append(el("small", "wide", "Tạm tính đến hôm nay, gồm cả ngày phép đã duyệt trong tháng."));
        return li;
      }));
      $("paySlip").replaceChildren(list);
    };
  }

  // ---------- phòng của tôi (trưởng phòng) ----------
  let team = [], shiftNames = {};
  async function loadTeam() {
    const [emps, shifts] = await Promise.all([api("/api/employees"), api("/api/shifts")]);
    return () => {
      team = emps; shiftNames = Object.fromEntries(shifts.map((s) => [s.id, `${s.name} ${s.start}–${s.end}`]));
      renderTeam();
    };
  }
  function renderTeam() {
    const q = $("empSearch").value.trim().toLowerCase();
    fill("empList", team.filter((e) => !q || (e.name + " " + e.code).toLowerCase().includes(q)).map((e) => {
      const li = el("li"), working = e.active && e.contract_type !== "RESIGNED";
      li.append(el("strong", "", e.name), el("span", "tag " + (!working ? "muted" : e.role === "MANAGER" ? "info" : "ok"), !working ? "Đã nghỉ" : e.role === "MANAGER" ? "Trưởng phòng" : "Đang làm"),
        el("small", "wide", [e.code, e.position, e.phone].filter(Boolean).join(" · ")),
        el("small", "wide", (e.shift_ids || []).map((i) => shiftNames[i]).filter(Boolean).join(", ") || "Ca mặc định của công ty"));
      return li;
    }), q ? "Không có nhân viên nào khớp." : "Phòng chưa có nhân viên.");
  }
  $("empSearch").addEventListener("input", renderTeam);

  async function loadTeamPay() {
    const list = await api("/api/payroll?month=" + month);
    return () => {
      $("tpaySum").textContent = `Tổng thực lĩnh ${monthText()}${partial()}: ${L.formatMoney(list.reduce((s, p) => s + p.net_salary, 0))}`;
      fill("tpayList", list.map((p) => {
        const li = el("li");
        li.append(el("strong", "", p.name), el("span", "money", p.base_salary ? L.formatMoney(p.net_salary) : "Chưa nhập lương"),
          el("small", "wide", `${p.code} · có mặt ${p.days_present}/${p.standard_days} · nghỉ ${p.paid_leave + p.unpaid_leave} · vắng ${p.absent} · muộn ${p.late_minutes} phút`));
        return li;
      }), "Phòng chưa có nhân viên.");
    };
  }

  // ---------- duyệt đơn nghỉ (trưởng phòng) ----------
  function setCount(pendingLeaves) {
    const n = pendingLeaves.filter((l) => l.employee_id !== myId).length;
    $("apCount").textContent = n; $("apCount").hidden = !n;
  }
  async function loadApprovals() {
    const list = await api("/api/leaves");
    return () => {
      const who = (l) => `${l.name} (${l.code})`, wait = list.filter((l) => l.status === "PENDING");
      setCount(wait);
      fill("apList", wait.map((l) => {
        const li = leaveItem(l, who(l), L.leaveView(l).what);
        li.append(l.employee_id === myId ? el("small", "wide", "Đơn của bạn do quản trị viên duyệt.")
          : actions(["Từ chối", "secondary", () => askDecide(l, false)], ["Duyệt", "primary", () => askDecide(l, true)]));
        return li;
      }), "Không có đơn nào chờ duyệt.");
      fill("apDone", list.filter((l) => l.status === "APPROVED" || l.status === "REJECTED").slice(0, 20)
        .map((l) => leaveItem(l, who(l), L.leaveView(l).what)), "Chưa xử lý đơn nào.");
    };
  }
  let deciding = null;
  function askDecide(l, approve) {
    deciding = { id: l.id, approve };
    $("decideTitle").textContent = approve ? "Duyệt đơn nghỉ?" : "Từ chối đơn nghỉ?";
    $("decideText").textContent = `${l.name}: ${L.leaveView(l).what}. Không sửa lại được trên App sau khi xác nhận.`;
    $("decideYes").textContent = approve ? "Duyệt" : "Từ chối";
    $("decideNote").value = ""; $("decideErr").textContent = "";
    $("decideDlg").showModal();
  }
  $("decideNo").addEventListener("click", () => $("decideDlg").close());
  $("decideYes").addEventListener("click", async () => {
    $("decideYes").disabled = true;
    try {
      await api(`/api/leaves/${deciding.id}/decide`, { method: "POST", json: { approve: deciding.approve, note: $("decideNote").value.trim() } });
      $("decideDlg").close(); refresh();
    } catch (err) { $("decideErr").textContent = err.message; }
    $("decideYes").disabled = false;
  });

  // ---------- chấm công (quản trị: cả công ty, trưởng phòng: phòng mình) ----------
  async function loadAttendance() {
    const day = $("day").value || todayIso();
    const [sum, list] = await Promise.all([
      api("/api/reports/daily?day=" + day),
      api(`/api/attendance/overview?day_from=${day}&day_to=${day}`),
    ]);
    return () => {
      stats("stats", [["Có mặt", sum.present], ["Đi muộn", sum.late], ["Nghỉ phép", sum.on_leave], [day === todayIso() ? "Chưa đến" : "Vắng", sum.absent]]);
      rows = list;
      renderRows();
    };
  }
  function renderRows() {
    const q = $("search").value.trim().toLowerCase();
    const items = rows.filter((r) => !q || (r.name + " " + r.code).toLowerCase().includes(q)).map((r) => {
      const li = el("li"), [label, tone] = STATUS[r.status] || [r.status, "muted"];
      li.append(el("strong", "", r.name), el("span", "tag " + tone, r.minutes_late ? `${label} ${r.minutes_late} phút` : label),
        el("small", "", `${r.code} · ${r.shift_name}`),
        el("small", "", L.timesText(r)));
      return li;
    });
    fill("attList", items, q ? "Không có nhân viên nào khớp." : "Chưa có lượt chấm công trong ngày này.");
  }
  $("search").addEventListener("input", renderRows);
  $("day").addEventListener("change", refresh);
  const moveDay = (n) => { $("day").value = L.shiftDay($("day").value || todayIso(), n); refresh(); };
  $("dayPrev").addEventListener("click", () => moveDay(-1));
  $("dayNext").addEventListener("click", () => moveDay(1));

  // ---------- cửa ----------
  async function loadDoors() {
    const [zones, devices, logs] = await Promise.all([api("/api/zones"), api("/api/devices"), api("/api/access/logs?limit=20")]);
    return () => {
      doors = L.doorCards(zones, devices, new Date());
      renderDoors();
      fill("logList", logs.map((l) => {
        const v = L.logView(l), li = el("li");
        li.append(el("strong", "", v.who), el("span", "tag " + v.tone, v.label),
          el("small", "", [v.zone, v.reason].filter(Boolean).join(" · ")),
          el("small", "", `${l.ts.slice(8, 10)}/${l.ts.slice(5, 7)} ${hhmm(l.ts)}`));
        return li;
      }), "Chưa có lượt ra vào nào.");
    };
  }
  let doors = [];
  function renderDoors() {
    fill("doorList", doors.map((d) => {
      const li = el("li"), head = el("div", "head"), left = el("div"), cmd = commands[d.zone_id];
      left.append(el("strong", "", d.name), el("div", "muted", d.door));
      head.append(left, el("span", "tag " + d.tone, d.label));
      const b = el("button", "primary", cmd && cmd.busy ? "Đang mở…" : "Mở cửa");
      b.disabled = !d.can_open || !!(cmd && cmd.busy);
      b.setAttribute("aria-label", "Mở " + d.name);
      b.addEventListener("click", () => askOpen(d));
      li.append(head, b);
      if (cmd) { const p = el("p", cmd.tone, cmd.text); p.setAttribute("role", "status"); li.append(p); }
      return li;
    }), "Chưa có khu vực nào. Thêm khu vực trên Website quản trị.");
  }
  let pending = null;
  function askOpen(d) {
    pending = d;
    $("openTitle").textContent = `Mở ${d.name}?`;
    $("openText").textContent = "Khoá sẽ mở trong vài giây. Lần mở này được ghi vào nhật ký kèm tên đăng nhập của bạn.";
    $("openDlg").showModal();
  }
  $("openNo").addEventListener("click", () => $("openDlg").close());
  $("openYes").addEventListener("click", () => { $("openDlg").close(); openDoor(pending); });

  async function openDoor(d) {
    const set = (v, busy) => { commands[d.zone_id] = { text: v.text, tone: v.tone, busy }; renderDoors(); };
    set(L.commandView({ status: "PENDING" }), true);
    try {
      let c = await api("/api/access/open", { method: "POST", json: { zone_id: d.zone_id, reason: "App điện thoại" } });
      const end = Date.now() + POLL_LIMIT_MS;
      let v = L.commandView(c);
      while (!v.done && Date.now() < end) {
        set(v, true);
        await new Promise((r) => setTimeout(r, POLL_MS));
        try { c = await api("/api/access/open/" + encodeURIComponent(c.id)); v = L.commandView(c); }
        catch (err) { if (err.status !== 0) throw err; } // rớt mạng thoáng qua: hỏi lại tới hết giờ
      }
      set(v.done ? v : { tone: "warn", text: "Chưa nhận được xác nhận từ trạm. Xem nhật ký để biết cửa đã mở chưa." }, false);
    } catch (err) { set({ tone: "err", text: err.message }, false); }
    if (view === "door") refresh();
  }

  // ---------- thiết bị ----------
  async function loadDevices() {
    const devices = await api("/api/devices");
    return () => fill("devList", devices.map((d) => {
      const v = L.deviceView(d, new Date()), li = el("li");
      li.append(el("strong", "", v.title), el("span", "tag " + v.tone, v.label),
        el("small", "", [v.kind, v.id, v.door].filter(Boolean).join(" · ")), el("small", "", v.seen));
      return li;
    }), "Chưa có thiết bị nào kết nối tới server.");
  }

  // ---------- tài khoản ----------
  $("pwForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const m = $("pwMsg");
    try {
      await api("/api/auth/change-password", { method: "POST", keepSession: true, json: { old_password: $("pwOld").value, new_password: $("pwNew").value } });
      m.className = "ok"; m.textContent = "Đã đổi mật khẩu."; e.target.reset(); $("mustChange").hidden = true;
    } catch (err) { m.className = "err"; m.textContent = err.message; }
  });

  $("day").value = todayIso();
  $("serverBox").hidden = !NATIVE;
  $("server").value = localStorage.getItem(SERVER) || "";
  if (!NATIVE && "serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
  start();
})();
