// Cấu hình lưu trên máy và chặn đường dẫn ra ngoài thư mục giao diện
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { DEFAULT_SERVER, normalizeServer, loadConfig, saveConfig, safeFile } = require("../src/config.js");

test("normalizeServer thêm http và cổng 8000", () => {
  assert.strictEqual(normalizeServer("192.168.1.20"), "http://192.168.1.20:8000");
  assert.strictEqual(normalizeServer(" http://192.168.1.20/ "), "http://192.168.1.20:8000");
  assert.strictEqual(normalizeServer("192.168.1.10:9000/abc"), "http://192.168.1.10:9000");
  assert.strictEqual(normalizeServer("http://a.b:80"), "http://a.b");
  assert.strictEqual(normalizeServer("https://a.b/"), "https://a.b");
  for (const bad of ["", "   ", null, "a b", "ftp://a.b", "file:///etc/passwd", "http://"]) assert.strictEqual(normalizeServer(bad), null);
});

test("lưu rồi đọc lại; file hỏng hoặc chưa có thì dùng mặc định", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "fa-"));
  const f = path.join(dir, "FaceAttend", "config.json");
  assert.deepStrictEqual(loadConfig(f), { server: DEFAULT_SERVER });
  saveConfig(f, { server: "http://192.168.1.10:8000" });
  assert.deepStrictEqual(loadConfig(f), { server: "http://192.168.1.10:8000" });
  fs.writeFileSync(f, '{"server": "http://192.168.1.9:8000", "camera": 1}'); // file của bản Desktop trước
  assert.deepStrictEqual(loadConfig(f), { server: "http://192.168.1.9:8000" });
  fs.writeFileSync(f, "hỏng");
  assert.deepStrictEqual(loadConfig(f), { server: DEFAULT_SERVER });
  fs.rmSync(dir, { recursive: true });
});

test("safeFile không cho ra ngoài thư mục", () => {
  const root = path.resolve("/tmp/web");
  assert.strictEqual(safeFile(root, "js/app.js"), path.join(root, "js", "app.js"));
  for (const p of ["../../etc/passwd", "%2e%2e/%2e%2e/etc/passwd", "..\\..\\x", "/etc/passwd"]) {
    const f = safeFile(root, p);
    assert.ok(f === null || f.startsWith(root + path.sep), p);
  }
  assert.strictEqual(safeFile(root, "%00"), null);
  assert.strictEqual(safeFile(root, "%zz"), null);
});
