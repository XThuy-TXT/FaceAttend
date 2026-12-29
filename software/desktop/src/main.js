/* Tiến trình chính: mở cửa sổ và phục vụ giao diện của software/web qua địa chỉ nội bộ faceattend://app.

   - /web/*  : file giao diện đóng gói sẵn trong app (chính là software/web, không có bản sao thứ hai)
   - /api/*  : chuyển tiếp tới máy chủ đã chọn trong Cài đặt
   Địa chỉ nội bộ được khai báo "secure" nên camera dùng được cả khi máy chủ là http://192.168.x.x,
   điều mà trình duyệt thường chặn. */
const { app, BrowserWindow, Menu, ipcMain, net, protocol, session, shell } = require("electron");
const fs = require("node:fs/promises");
const path = require("node:path");
const { normalizeServer, loadConfig, saveConfig, safeFile } = require("./config");

const ORIGIN = "faceattend://app";
const HOME = ORIGIN + "/web/index.html";
const WEB_DIR = app.isPackaged ? path.join(process.resourcesPath, "web") : path.join(__dirname, "..", "..", "web");
const SELF_TEST = process.argv.includes("--self-test");
const API_TIMEOUT_MS = 20000;
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png" };
const CSP = [
  "default-src 'self'", "script-src 'self'", "script-src-attr 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com", "font-src https://fonts.gstatic.com",
  "img-src 'self' blob: data:", "media-src 'self' blob:", "object-src 'none'", "base-uri 'none'", "frame-src 'none'",
].join("; ");

protocol.registerSchemesAsPrivileged([
  { scheme: "faceattend", privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true } },
]);

app.commandLine.appendSwitch("lang", "vi"); // ô chọn ngày hiện dd/mm/yyyy

// Cùng thư mục với bản Desktop trước (%APPDATA%\FaceAttend) nên giữ được địa chỉ máy chủ đã nhập
app.setPath("userData", process.env.FA_DESKTOP_DATA || path.join(app.getPath("appData"), "FaceAttend"));
const CONFIG = path.join(app.getPath("userData"), "config.json");
let config = loadConfig(CONFIG);
let win = null;
let kiosk = false;

const json = (status, body) => new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json; charset=utf-8" },
});

async function proxyApi(req, url) {
  const headers = {};
  for (const k of ["authorization", "content-type", "accept"]) if (req.headers.get(k)) headers[k] = req.headers.get(k);
  const server = config.server;
  try {
    const body = ["GET", "HEAD"].includes(req.method) ? undefined : Buffer.from(await req.arrayBuffer());
    return await net.fetch(server + url.pathname + url.search, {
      method: req.method, headers, body, credentials: "omit", signal: AbortSignal.timeout(API_TIMEOUT_MS),
    });
  } catch (e) {
    const why = e.name === "TimeoutError" ? "Máy chủ không trả lời" : "Không kết nối được máy chủ";
    return json(502, { detail: `${why} ${server}. Kiểm tra máy chủ đang chạy và địa chỉ trong Cài đặt máy chủ.` });
  }
}

async function serveFile(root, rel) {
  const file = safeFile(root, rel);
  try {
    let data = await fs.readFile(file);
    if (file === path.join(WEB_DIR, "index.html")) {
      // Phần chỉ có trên Desktop (cài đặt máy chủ, kiosk toàn màn hình) gắn thêm vào cuối trang
      data = data.toString("utf8")
        .replace("</head>", '<link rel="stylesheet" href="/desktop/desktop.css" /></head>')
        .replace("</body>", '<script src="/desktop/desktop.js"></script></body>');
    }
    const type = TYPES[path.extname(file)] || "application/octet-stream";
    return new Response(data, {
      headers: { "Content-Type": type + "; charset=utf-8", "Content-Security-Policy": CSP, "Cache-Control": "no-store" },
    });
  } catch (_) {
    return new Response("Không tìm thấy", { status: 404 });
  }
}

function handle(req) {
  const url = new URL(req.url);
  if (url.host !== "app") return new Response("", { status: 404 });
  if (url.pathname.startsWith("/api/")) return proxyApi(req, url);
  if (url.pathname.startsWith("/web/")) return serveFile(WEB_DIR, url.pathname.slice(5) || "index.html");
  if (url.pathname.startsWith("/desktop/")) return serveFile(path.join(__dirname, "ui"), url.pathname.slice(9));
  return new Response("", { status: 404 });
}

const fromApp = (url) => String(url || "").startsWith(ORIGIN + "/");

function setupPermissions() {
  const ses = session.defaultSession;
  const allowed = (perm, url) => fromApp(url) && ["media", "fullscreen"].includes(perm);
  ses.setPermissionRequestHandler((wc, perm, cb, details) =>
    cb(allowed(perm, details.requestingUrl) && !(details.mediaTypes || []).includes("audio")));
  ses.setPermissionCheckHandler((wc, perm, origin) => allowed(perm, origin.replace(/\/*$/, "/")));
}

function createWindow() {
  win = new BrowserWindow({
    width: 1320, height: 840, minWidth: 980, minHeight: 620, show: false, backgroundColor: "#f8fafc",
    title: "FaceAttend-IoT", autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, sandbox: true, nodeIntegration: false,
      spellcheck: false, backgroundThrottling: false },
  });
  win.once("ready-to-show", () => { if (!SELF_TEST) win.show(); });
  win.on("close", (e) => {
    if (!kiosk) return;
    e.preventDefault(); // Alt+F4 ở quầy cũng phải có mật khẩu
    win.webContents.send("kiosk:ask-exit");
  });
  win.on("closed", () => { win = null; });
  win.webContents.on("will-navigate", (e, url) => { if (!fromApp(url)) e.preventDefault(); });
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("blob:" + ORIGIN + "/")) { // xem ảnh khuôn mặt cỡ lớn
      return { action: "allow", overrideBrowserWindowOptions: { width: 700, height: 560, autoHideMenuBar: true, parent: win } };
    }
    if (/^https?:\/\//i.test(url) && !kiosk) shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("before-input-event", (e, input) => {
    // Tải lại trang sẽ làm mất màn hình khoá của kiosk
    if (kiosk && (input.key === "F5" || ((input.control || input.meta) && input.key.toLowerCase() === "r"))) e.preventDefault();
  });
  win.webContents.on("render-process-gone", (_, d) => { if (d.reason !== "clean-exit" && win && !SELF_TEST) win.reload(); });
  return win.loadURL(HOME);
}

function setupIpc() {
  const on = (name, fn) => ipcMain.handle(name, (e, ...args) => {
    if (!e.senderFrame || !fromApp(e.senderFrame.url)) throw new Error("Không được phép");
    return fn(...args);
  });
  on("config:get", () => ({ server: config.server, version: app.getVersion() }));
  on("server:test", async (text) => {
    const server = normalizeServer(text);
    if (!server) return { ok: false, message: "Địa chỉ không hợp lệ. Ví dụ: 192.168.1.10" };
    try {
      const r = await net.fetch(server + "/api/health", { signal: AbortSignal.timeout(5000), credentials: "omit" });
      const h = await r.json();
      if (!r.ok || !h.version) throw new Error("không phải server FaceAttend");
      return { ok: true, server, message: `Kết nối được ${server} (Server v${h.version})` };
    } catch (_) {
      return { ok: false, server, message: `Không kết nối được ${server}. Kiểm tra máy chủ đang chạy và cùng mạng.` };
    }
  });
  on("server:set", (text) => {
    const server = normalizeServer(text);
    if (!server || kiosk) return null;
    config = { ...config, server };
    saveConfig(CONFIG, config);
    return server;
  });
  on("kiosk:set", (value) => {
    kiosk = !!value;
    if (win) { win.setKiosk(kiosk); win.setAlwaysOnTop(kiosk); }
    return kiosk;
  });
}

/* Dùng khi đóng gói: dựng giao diện, kiểm tra màn hình đăng nhập rồi thoát. Mã thoát 0 = đạt. */
async function selfTest() {
  const errors = [];
  setTimeout(() => { console.error("self-test: quá thời gian"); app.exit(2); }, 45000);
  app.once("web-contents-created", (_, wc) => wc.on("console-message", (e) => {
    if (e.level === "error" && !/fonts\.g|502/.test(e.message)) errors.push(e.message);
  }));
  await createWindow();
  const r = await win.webContents.executeJavaScript(`new Promise((done) => setTimeout(() => done({
    login: document.querySelector("#login-dialog").open, secure: isSecureContext, camera: !!navigator.mediaDevices,
    desktop: !!document.querySelector("#btn-server"), views: document.querySelectorAll("aside button[data-view]").length }), 1500))`);
  const ok = r.login && r.secure && r.camera && r.desktop && r.views >= 11 && !errors.length;
  console.log("self-test", JSON.stringify({ ok, ...r, errors }));
  app.exit(ok ? 0 : 1);
}

if (!SELF_TEST && !app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.on("window-all-closed", () => app.quit());
  app.whenReady().then(() => {
    if (process.platform !== "darwin") Menu.setApplicationMenu(null);
    protocol.handle("faceattend", handle);
    setupPermissions();
    setupIpc();
    return SELF_TEST ? selfTest() : createWindow();
  }).catch((e) => { console.error(e); app.exit(1); });
}
