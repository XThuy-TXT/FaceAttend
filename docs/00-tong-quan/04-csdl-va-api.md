# 0.4. Thiết kế CSDL và API

## CSDL (SQLite, file `server/data/faceattend.db`)
```mermaid
erDiagram
  employees ||--o{ face_embeddings : "có"
  employees ||--o{ attendance : "có"
  employees { int id PK
    text code UK
    text name
    text department
    text position
    text email
    text phone
    int active
    text created_at }
  face_embeddings { int id PK
    int employee_id FK
    blob vector "128 float32 = 512 byte"
    text created_at }
  attendance { int id PK
    int employee_id FK
    text ts
    text day
    text kind "IN/OUT"
    text status "ON_TIME/LATE/EARLY_LEAVE/NORMAL_OUT"
    int minutes_off
    text device_id
    real score }
  devices { text id PK
    text name
    text last_seen
    int frames }
```
Xoá nhân viên sẽ xoá dây chuyền (`ON DELETE CASCADE`) toàn bộ mẫu mặt và dữ liệu chấm công.

## REST API (xem đầy đủ, thử trực tiếp tại `http://127.0.0.1:8000/docs`)
| Method | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/api/health` | Trạng thái server, backend att_codec, số mẫu mặt, IoT |
| GET | `/api/config` | Giờ ca, grace, ngưỡng |
| GET/POST | `/api/employees` | Danh sách (tìm `q`) / thêm |
| GET/PUT/DELETE | `/api/employees/{id}` | Xem / sửa / xoá |
| GET | `/api/employees/by-code/{code}` | Tra theo mã (quản trị/trưởng phòng) |
| GET/POST/DELETE | `/api/employees/{id}/faces` | Danh sách ảnh mặt / đăng ký bằng `challenge_id` của lượt quét đã đạt (chỉ nhận `image` khi `FA_LIVENESS=0`) / xoá hết |
| GET | `/api/employees/{id}/faces/{face_id}/photo` | Ảnh JPEG đã đăng ký |
| DELETE | `/api/employees/{id}/faces/{face_id}` | Xoá một ảnh |
| POST | `/api/liveness/challenge` | Lấy thử thách quay đầu dùng một lần |
| POST | `/api/liveness/frame-check?device_id=` | Kiểm tra vị trí khuôn mặt, báo nếu đang bị khoá |
| POST | `/api/liveness/action-check` | Gửi từng ảnh trong lúc quay đầu (`challenge_id`, `image`, `front` ở ảnh đầu) |
| POST | `/api/recognize?device_id=&record=` | Nhận diện + chấm công từ ảnh (web, app, desktop) |
| POST | `/api/devices/{id}/frame` | Cho ESP32: thân là JPEG thô, header `X-Api-Key`, `X-FA-Packet` |
| GET | `/api/devices` | Danh sách thiết bị |
| GET | `/api/attendance?day_from&day_to&employee_id&limit` | Bản ghi chấm công |
| POST | `/api/attendance/manual?employee_id&ts` | Chấm công thủ công (bổ sung, sửa sai) |
| GET | `/api/attendance/export.csv` | Xuất CSV |
| GET | `/api/reports/daily?day` · `/api/reports/monthly?month` | Báo cáo |
| GET | `/api/iot/status` · `/api/iot/events` | Trạng thái MQTT, sự kiện |

### Bản 2 – quản lý nhân viên (cần `Authorization: Bearer`, trừ đăng nhập và API thiết bị)
| Method | Đường dẫn | Mô tả |
|---|---|---|
| POST | `/api/auth/login` · `/api/auth/change-password` | Đăng nhập (trả token 12 giờ) · đổi mật khẩu |
| GET | `/api/me` · `/api/me/attendance` · `/api/me/monthly` · `/api/me/schedule` · `/api/me/calendar?month=` · `/api/me/payslip` | Dữ liệu của chính người đăng nhập |
| GET/POST | `/api/me/leaves` · POST `/api/me/leaves/{id}/cancel` | Đơn nghỉ của tôi |
| GET | `/api/leaves?status=` · POST `/api/leaves/{id}/decide` | Duyệt nghỉ phép (trưởng phòng/quản trị) |
| GET/POST/PUT/DELETE | `/api/shifts` · PUT `/api/schedule/override` · GET `/api/schedule` | Ca làm việc, đổi ca, lịch tuần |
| GET/POST | `/api/departments` | Phòng ban + trưởng phòng |
| GET | `/api/payroll?month=` · `/api/payroll/export.csv` | Bảng lương |
| GET/POST | `/api/overtime?month=` · DELETE `/api/overtime/{employee_id}/{day}` | Đăng ký tăng ca (chỉ ADMIN) |
| GET/PUT | `/api/late-penalty?month=` | Tiền phạt mỗi phút đi muộn theo tháng (chỉ ADMIN) |
| PUT | `/api/employees/{id}/pin` · `/role` (`MANAGER` hoặc `EMPLOYEE`) · POST `/reset-password` | PIN cửa, vai trò, đặt lại mật khẩu |
| GET/POST/PUT/DELETE | `/api/zones` · GET `/api/access/logs` | Khu vực cửa, nhật ký ra vào |
| POST | `/api/access/scan` · `/api/access/door` · `/api/devices/{cam}/face-check` | Cho trạm RFID (API key) |
| POST | `/api/access/open` | Mở cửa từ xa (chỉ ADMIN), thân `{"zone_id":1,"reason":"…"}`. Trả 202 kèm `id` lệnh |
| GET | `/api/access/open/{id}` | Trạng thái lệnh: `PENDING` → `SENT` → `DONE` hoặc `FAILED`. Chỉ `DONE` là cửa đã mở |
| POST | `/api/commands/claim` · `/api/commands/{id}/ack` · `/api/devices/{trạm}/status` | Cho cầu nối (API key): lấy lệnh, gửi xác nhận, báo trạng thái cửa và khoá |

Chi tiết bảng mới và ma trận quyền: [`docs/12-quan-ly-nhan-vien/02-thiet-ke.md`](../12-quan-ly-nhan-vien/02-thiet-ke.md).

Phản hồi rút gọn cho ESP32: `{"ok":true,"led":"green|yellow|red","name":"…","status":"ON_TIME|LATE|no_face|unknown","unlock_ms":5000,"packet":{…}}`. `unlock_ms` bằng 0 khi lượt chấm không được ghi (chấm trùng, ngoài giờ ca, người lạ): trạm không được mở cửa.
