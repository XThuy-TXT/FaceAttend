# Phần 1 – Desktop · 1. Tài liệu mô tả

## Mục đích
Ứng dụng chạy trên máy tính Windows đặt ở quầy lễ tân/bảo vệ. Có hai vai trò:
1. **Kiosk chấm công**: dùng webcam của máy tính thay cho ESP32-CAM (dự phòng khi thiết bị hỏng, hoặc dùng ở chi nhánh nhỏ).
2. **Công cụ quản trị**: có đủ chức năng của trang Web, giao diện giống hệt vì dùng chung một bộ mã.

## Người dùng
Bảo vệ, lễ tân (kiosk); nhân sự, quản trị (quản lý). Chỉ tài khoản quản trị viên đăng nhập được.

## Chức năng
**Dùng chung với Web:** tổng quan, chấm công bằng webcam, bảng chấm công (sửa giờ, chấm thủ công, xuất CSV), thống kê tháng, nhân viên và khuôn mặt, ca làm và lịch tuần, duyệt đơn nghỉ, bảng lương, khu vực và nhật ký ra vào, thiết bị, mở cửa từ xa, tài khoản quản trị viên, chế độ sáng/tối. Mô tả từng màn hình: [tài liệu Web](../03-web/01-mo-ta.md).

**Chỉ có trên Desktop:**

| Mã | Chức năng | Yêu cầu hệ thống |
|---|---|---|
| D-01 | Dùng được webcam cả khi máy chủ là `http://192.168.x.x` (trình duyệt chặn camera ở địa chỉ này) | FR-01 |
| D-02 | *Cài đặt máy chủ…*: nhập IP, thử kết nối, lưu cho lần chạy sau | – |
| D-03 | *Kiosk toàn màn hình* (F11): ẩn menu quản trị, luôn ghi công và luôn xác thực người thật; thoát phải nhập mật khẩu quản trị viên, kể cả khi bấm Alt+F4 | FR-05, FR-14 |
| D-04 | Một file `FaceAttendDesktop.exe`, không cần cài đặt | – |

## Use case tiêu biểu: chấm công tại kiosk
1. Quản trị viên đăng nhập, bấm **F11**; camera tự bật.
2. Nhân viên đưa mặt vào khung oval rồi quay nhẹ đầu theo mũi tên.
3. App báo tên, giờ và trạng thái; sau 3 giây nhận người tiếp theo.

**Ngoại lệ:** không thấy mặt (cam), không nhận ra hoặc nghi giả mạo (đỏ), không mở được camera hoặc mất máy chủ (đỏ, kèm cách xử lý).
