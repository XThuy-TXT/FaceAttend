# Phần 1 – Desktop · 2. Tài liệu thiết kế

## Công nghệ
Python 3.10+, **Tkinter/ttk** (có sẵn trong Python Windows, không phải cài thêm), **OpenCV** đọc webcam (DirectShow trên Windows), **Pillow** hiển thị ảnh, `urllib` gọi API (không thêm thư viện HTTP).

## Kiến trúc: tách tầng để test được
```mermaid
classDiagram
  class App {
    +Notebook: Kiosk, Nhân viên, Bảng công, Báo cáo, Ra vào, Thiết bị
    +enter_kiosk() leave_kiosk() open_settings()
    -_tick() 25 fps
    -run_bg(fn, on_ok, on_err)
  }
  class Camera {
    +start() bool
    +frame() ndarray
    +jpeg(q) bytes
    +stop()
    -_loop() luồng nền
  }
  class ApiClient {
    +health() list_employees() create_employee()
    +update_employee() delete_employee()
    +enroll_face(id,challenge_id) recognize(jpeg)
    +attendance_overview() daily() monthly() export_csv()
    +reset_app_password() open_door_wait()
  }
  class logic {
    <<module thuần>>
    Throttle
    format_result()
    validate_employee()
    employee_row()
    scale_to_fit()
  }
  App --> Camera
  App --> ApiClient
  App --> logic
  ApiClient ..> Server : HTTP JSON / multipart
```
| File | Trách nhiệm | Test |
|---|---|---|
| `faceattend_desktop/app.py` | Giao diện, sự kiện | kiểm thử thủ công (mục 4) |
| `camera.py` | Đọc webcam trong luồng riêng, khoá `Lock` | thủ công |
| `client.py` | Gọi REST, mã hoá multipart, chuẩn hoá lỗi thành `ApiError(status, detail)` | `tests/test_client.py` |
| `logic.py` | Luật hiển thị, giới hạn tần suất, kiểm tra form | `tests/test_logic.py`, `tests/test_devices.py` |
| `settings.py` | Đọc và lưu địa chỉ máy chủ, camera vào `config.json` | `tests/test_settings.py` |

## Thiết kế luồng (không treo giao diện)
- Mọi lời gọi mạng đi qua `run_bg`: chạy trong `threading.Thread`, trả kết quả về luồng giao diện bằng `root.after(0, …)`. Tkinter không an toàn đa luồng nên chỉ luồng chính được chạm vào widget.
- `Throttle(1.5s)` bảo đảm tại một thời điểm chỉ có một request nhận diện đang chạy, và các request cách nhau tối thiểu 1,5 s. Nhờ vậy server không bị dội ảnh khi mạng chậm.
- Webcam đọc liên tục ở luồng nền; luồng giao diện lấy khung mới nhất mỗi 40 ms (~25 fps).

## Giao diện
Thanh tiêu đề xanh (#0f6e56) hiển thị trạng thái server, và 6 tab:
- **Kiosk**: video bên trái, ô kết quả lớn đổi màu theo tông bên phải, danh sách nhật ký bên dưới.
- **Nhân viên**: Treeview bên trái, form bên phải, nút *Khuôn mặt: quét, xem, xoá ảnh* mở cửa sổ `faces.py`; dưới bảng là tài khoản App và nút *Đặt lại mật khẩu App*.
- **Bảng chấm công**: mỗi ca một dòng (cùng API `/api/attendance/overview` với Web), lọc theo ngày, nhân viên, trạng thái, nút *Xuất CSV…*; muộn hoặc về sớm màu cam, vắng màu đỏ, nghỉ phép màu xanh.
- **Báo cáo tháng**: ô nhập YYYY-MM, bảng tổng hợp.
- **Ra vào (RFID)**: nhật ký ở cửa, tô đỏ lượt bị từ chối, cửa bị cạy, lệnh thất bại.
- **Thiết bị**: cột *Cửa* báo *Đang mở* khi khoá nhả hoặc *Mở khi đã khoá* khi công tắc cửa báo mở mà khoá đang đóng, khớp với servo và LCD (`MO`, `MO!`, `DONG`) của trạm Wokwi.
