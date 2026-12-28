# Phần 2 – App (di động) · 2. Tài liệu thiết kế

## Thành phần
| Tệp | Vai trò |
|---|---|
| `software/mobile/index.html`, `css/app.css` | Giao diện một trang, tự theo chế độ sáng / tối của điện thoại |
| `software/mobile/js/logic.js` | Hàm thuần: trạng thái thiết bị, trạng thái lệnh mở cửa, gộp ngày công, địa chỉ server |
| `software/mobile/js/app.js` | Gọi API và cập nhật màn hình |
| `software/mobile/sw.js`, `manifest.json` | Dùng khi mở bằng trình duyệt; không lưu `/api/` |
| `software/mobile_android/` | Dự án Android (Java, WebView) đóng gói giao diện trên thành APK |

## Luồng mở cửa
```mermaid
sequenceDiagram
  participant A as App
  participant S as Server
  participant B as Cầu nối
  participant T as Trạm
  A->>S: POST /api/access/open {zone_id}
  S-->>A: 202, id, PENDING
  B->>S: POST /api/commands/claim
  B->>T: lệnh unlock
  T-->>B: xác nhận
  B->>S: POST /api/commands/{id}/ack
  loop mỗi 0,5 giây
    A->>S: GET /api/access/open/{id}
  end
  S-->>A: DONE hoặc FAILED kèm lý do
```

## API sử dụng
| Màn hình | API |
|---|---|
| Đăng nhập, tài khoản | `POST /api/auth/login` (gửi `client: "app"`), `GET /api/me`, `POST /api/auth/change-password` |
| Chấm công | `GET /api/reports/daily`, `GET /api/attendance/overview` |
| Cửa | `GET /api/zones`, `GET /api/devices`, `GET /api/access/logs`, `POST /api/access/open`, `GET /api/access/open/{id}` |
| Thiết bị | `GET /api/devices` |
| Công của tôi | `GET /api/me/attendance`, `GET /api/me/monthly` |
| Lịch ca, xin nghỉ, lương của tôi | `GET /api/me/schedule`, `GET/POST /api/me/leaves`, `POST /api/me/leaves/{id}/cancel`, `GET /api/me/payslip` |
| Phòng tôi (trưởng phòng) | `GET /api/reports/daily`, `/api/attendance/overview`, `/api/employees`, `/api/shifts`, `/api/payroll` |
| Duyệt nghỉ (trưởng phòng) | `GET /api/leaves`, `POST /api/leaves/{id}/decide` |

## Phân quyền
- Website và Desktop chỉ nhận tài khoản `ADMIN`. Nhân viên chỉ đăng nhập được khi gửi `client: "app"`.
- Nhân viên chỉ gọi được `/api/me*` và `/api/auth/*`. Trưởng phòng gọi thêm được các API trong `MANAGER_ROUTES` (`main.py`), dữ liệu lọc theo phòng của mình. Các API khác trả 403.
- Nhân viên đã nghỉ việc hoặc bị khoá hồ sơ thì phiên đang mở cũng hết hiệu lực.
