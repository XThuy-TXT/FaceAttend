# Phần 1 – Desktop · 2. Tài liệu thiết kế

## Công nghệ
**Electron** (Chromium + Node.js), JavaScript thuần, đóng gói bằng **electron-builder**. Giao diện lấy thẳng từ `software/web`, không có bản sao: sửa Web thì Desktop đổi theo ở lần đóng gói sau.

## Kiến trúc
```mermaid
flowchart LR
  subgraph Desktop["FaceAttendDesktop.exe"]
    UI["Giao diện<br/>software/web + src/ui"] -- "faceattend://app/api/…" --> MAIN["Tiến trình chính<br/>src/main.js"]
    UI -- "preload.js (IPC)" --> MAIN
    MAIN --> CFG[("config.json")]
  end
  CAM[Webcam] --> UI
  MAIN -- "HTTP" --> API[Server FaceAttend]
```
| File | Trách nhiệm | Test |
|---|---|---|
| `src/main.js` | Mở cửa sổ, phục vụ file giao diện, chuyển tiếp `/api` tới máy chủ, quyền camera, khoá kiosk | `--self-test`, thủ công |
| `src/preload.js` | Cầu nối duy nhất giữa trang và tiến trình chính (5 hàm) | `--self-test` |
| `src/config.js` | Chuẩn hoá địa chỉ, đọc/lưu cấu hình, chặn đường dẫn ra ngoài thư mục | `tests/config.test.js` |
| `src/ui/desktop.js`, `desktop.css` | Cài đặt máy chủ, kiosk toàn màn hình | thủ công |
| `../web/**` | Mọi màn hình còn lại | `software/web/tests` |

## Quyết định thiết kế
- **Địa chỉ nội bộ `faceattend://app`.** Chromium chỉ cho dùng camera ở nguồn "an toàn". Trang mở từ `http://192.168.x.x` bị chặn camera; địa chỉ nội bộ được khai báo an toàn nên không bị. `/api` được tiến trình chính chuyển tiếp nên không phải mở CORS riêng cho Desktop.
- **Camera do Chromium quản lý**, đọc ngoài luồng giao diện. Có từ hai camera trở lên thì hiện ô chọn; lựa chọn được nhớ.
- **Bảng tự làm mới chỉ vẽ lại khi dữ liệu đổi** (`setHtml` trong `web/js/app.js`) nên không nháy.
- **Tên thiết bị** ghi trong bản ghi chấm công là `desktop-kiosk` (Web là `web-kiosk`).

## Bảo mật
- `contextIsolation`, `sandbox` bật, `nodeIntegration` tắt; trang không gọi được Node.js.
- Chỉ cấp quyền camera và toàn màn hình, không cấp micro. CSP chỉ cho chạy script nằm trong app.
- Không cho điều hướng ra trang ngoài; liên kết web mở bằng trình duyệt mặc định.
- Đổi máy chủ thì xoá phiên đăng nhập của máy chủ cũ.
