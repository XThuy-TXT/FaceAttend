/* Cầu nối nhỏ nhất có thể giữa trang và tiến trình chính. */
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("faDesktop", {
  config: () => ipcRenderer.invoke("config:get"),
  testServer: (text) => ipcRenderer.invoke("server:test", text),
  setServer: (text) => ipcRenderer.invoke("server:set", text),
  setKiosk: (on) => ipcRenderer.invoke("kiosk:set", on),
  onAskExit: (fn) => ipcRenderer.on("kiosk:ask-exit", () => fn()),
});
