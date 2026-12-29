/* Cấu hình lưu trên máy và xử lý đường dẫn. Không phụ thuộc Electron nên unit test được bằng Node. */
const fs = require("node:fs");
const path = require("node:path");

const DEFAULT_SERVER = "http://127.0.0.1:8000";

/* "192.168.1.10" -> "http://192.168.1.10:8000", cùng quy tắc với App điện thoại (mobile/js/logic.js).
   Muốn dùng cổng 80 thì ghi rõ ":80". Chuỗi không hợp lệ -> null. */
function normalizeServer(text) {
  let s = String(text || "").trim();
  if (!s || /\s/.test(s)) return null;
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) s = "http://" + s;
  let u;
  try { u = new URL(s); } catch (_) { return null; }
  if (!["http:", "https:"].includes(u.protocol) || !u.hostname) return null;
  if (u.protocol === "http:" && !u.port && !/^http:\/\/[^/]+:80(\/|$)/i.test(s)) u.port = "8000";
  return u.origin;
}

function loadConfig(file) {
  try {
    return { server: normalizeServer(JSON.parse(fs.readFileSync(file, "utf8")).server) || DEFAULT_SERVER };
  } catch (_) {
    return { server: DEFAULT_SERVER }; // chưa có file hoặc file hỏng
  }
}

function saveConfig(file, cfg) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(cfg, null, 2));
}

/* Đường dẫn URL -> file trong `root`; null nếu trỏ ra ngoài thư mục. */
function safeFile(root, urlPath) {
  let rel;
  try { rel = decodeURIComponent(urlPath); } catch (_) { return null; }
  if (rel.includes("\0")) return null;
  const full = path.resolve(root, "." + path.posix.normalize("/" + rel.replace(/\\/g, "/")));
  return full.startsWith(path.resolve(root) + path.sep) ? full : null;
}

module.exports = { DEFAULT_SERVER, normalizeServer, loadConfig, saveConfig, safeFile };
