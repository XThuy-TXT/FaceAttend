/* Phần chỉ có trên Desktop: chọn máy chủ và kiosk toàn màn hình. Chạy sau web/js/app.js nên dùng lại
   $, api, go, askConfirm, askText, jsonOpts, toast của trang. */
(function () {
  const D = window.faDesktop;

  /* ---------- cài đặt máy chủ ---------- */
  const dlg = document.createElement("dialog");
  dlg.id = "server-dialog";
  dlg.style.width = "min(480px,92vw)";
  dlg.innerHTML = `<h2 style="margin-top:0">Cài đặt máy chủ</h2>
    <form class="form" style="grid-template-columns:1fr" id="server-form">
      <label>Địa chỉ máy chủ<input name="server" placeholder="192.168.1.10" autocomplete="off" spellcheck="false" /></label>
    </form>
    <p class="sub" style="margin:6px 0 0">Nhập IP của máy đang chạy server. Không ghi cổng thì app tự dùng cổng 8000.</p>
    <div class="result info hidden" id="server-result" role="status" style="margin-top:10px"></div>
    <div class="toolbar" style="margin:16px 0 0"><button class="btn" type="button" id="server-test">Thử kết nối</button>
      <span class="spacer"></span><button class="btn" type="button" id="server-cancel">Huỷ</button>
      <button class="btn primary" type="button" id="server-save">Lưu</button></div>`;
  document.body.appendChild(dlg);
  const field = $("#server-form").server;
  const say = (tone, text) => { $("#server-result").className = "result " + tone; $("#server-result").textContent = text; };

  async function openServer() {
    field.value = (await D.config()).server;
    $("#server-result").className = "result info hidden";
    dlg.showModal();
    field.select();
  }
  async function test() {
    say("info", "Đang thử kết nối…");
    const r = await D.testServer(field.value);
    say(r.ok ? "ok" : "err", r.message);
    return r;
  }
  async function save() {
    const r = await test();
    if (!r.server) return;
    if (!r.ok && !(await askConfirm("Chưa kết nối được", `${r.message} Vẫn lưu địa chỉ này?`))) return;
    if (r.server !== (await D.config()).server) localStorage.removeItem("fa_token"); // phiên đăng nhập thuộc về máy chủ cũ
    await D.setServer(r.server);
    location.reload();
  }
  $("#server-test").onclick = test;
  $("#server-cancel").onclick = () => dlg.close();
  $("#server-save").onclick = save;
  $("#server-form").onsubmit = (e) => { e.preventDefault(); save(); };

  function button(id, text, cls, onclick) {
    const b = document.createElement("button");
    Object.assign(b, { id, type: "button", className: cls, textContent: text, onclick });
    return b;
  }
  const foot = button("btn-server", "Cài đặt máy chủ…", "btn sm", openServer);
  foot.style.margin = "0 0 10px";
  $("#sysinfo").before(foot);
  const bar = $("#login-btn").parentElement;
  bar.insertBefore(button("btn-server-login", "Cài đặt máy chủ…", "btn", openServer), $("#login-btn"));

  /* ---------- kiosk toàn màn hình ---------- */
  const locked = () => document.body.classList.contains("kiosk-lock");
  async function enterKiosk() {
    if (locked() || !ME || document.querySelector("dialog[open]")) return;
    go("kiosk");
    document.body.classList.add("kiosk-lock");
    await D.setKiosk(true);
    // Ở quầy không ai được tắt bước chống giả mạo hay tắt ghi công
    for (const id of ["#kiosk-liveness", "#kiosk-record"]) { $(id).checked = true; $(id).disabled = true; }
    updateLivenessBadge();
    if (!kioskStream) $("#btn-kiosk").click();
  }
  let asking = false;
  async function leaveKiosk() {
    if (!locked() || asking) return;
    asking = true;
    try {
      const pw = await askText("Thoát chế độ kiosk", "Mật khẩu quản trị viên", { password: true });
      if (pw == null) return;
      // Kiểm tra bằng đăng nhập lại, không thay phiên đang dùng
      await api("/auth/login", jsonOpts("POST", { username: ME.user.username, password: pw }));
      await unlock();
    } catch (e) { toast(e.message); } finally { asking = false; }
  }
  async function unlock() {
    await D.setKiosk(false);
    document.body.classList.remove("kiosk-lock");
    for (const id of ["#kiosk-liveness", "#kiosk-record"]) $(id).disabled = false;
  }
  D.onAskExit(leaveKiosk);
  $("#btn-theme").before(button("btn-fullscreen", "Kiosk toàn màn hình (F11)", "theme-btn", enterKiosk));
  $("#btn-theme").before(button("btn-kiosk-exit", "Thoát kiosk", "theme-btn", leaveKiosk));
  document.addEventListener("keydown", (e) => {
    if (e.key === "F11") { e.preventDefault(); if (locked()) leaveKiosk(); else enterKiosk(); }
    else if (e.key === "Escape" && locked() && !document.querySelector("dialog[open]")) leaveKiosk();
  });
  // Hết phiên khi đang ở kiosk: bỏ khoá để quản trị viên đăng nhập lại được (màn hình đăng nhập đã che mọi thứ)
  new MutationObserver(() => { if ($("#login-dialog").open && locked()) unlock(); })
    .observe($("#login-dialog"), { attributes: true, attributeFilter: ["open"] });
})();
