# Phần 1 – Desktop · 1. Tài liệu mô tả

## Mục đích
Ứng dụng chạy trên máy tính Windows đặt ở quầy lễ tân/bảo vệ. Có hai vai trò:
1. **Kiosk chấm công**: dùng webcam của máy tính thay cho ESP32-CAM (dự phòng khi thiết bị hỏng, hoặc dùng ở chi nhánh nhỏ).
2. **Công cụ quản trị offline-first**: quản lý nhân viên, chụp đăng ký khuôn mặt ngay tại chỗ, xem và xuất bảng công.

## Người dùng
Bảo vệ, lễ tân (kiosk); nhân sự, quản trị (quản lý).

## Chức năng
| Mã | Chức năng | Yêu cầu hệ thống |
|---|---|---|
| D-01 | Bật/tắt webcam, hiển thị hình ảnh trực tiếp (lật gương) | FR-01 |
| D-02 | Tự gửi khung hình nhận diện mỗi 1,5 s, hiện tên và trạng thái theo màu (xanh/cam/đỏ/lam) | FR-05, FR-07 |
| D-03 | Nhật ký các lượt quét thành công trong phiên | FR-10 |
| D-04 | Danh sách nhân viên (có vai trò, thẻ RFID, trạng thái đang làm / đã nghỉ việc), tìm kiếm, thêm/sửa/xoá, gán thẻ RFID, đặt lại mật khẩu App, kiểm tra dữ liệu nhập | FR-08 |
| D-05 | Đăng ký khuôn mặt: quét trực tiếp bằng webcam có kiểm tra người thật, tự mở khi thêm nhân viên; xem và xoá từng ảnh | FR-06, FR-08 |
| D-06 | Bảng chấm công theo ca như trang Web: giờ vào, giờ kết thúc, số giờ, đi muộn, về sớm, vắng, nghỉ phép; lọc theo ngày, nhân viên, trạng thái | FR-09 |
| D-07 | Xuất CSV (mở được bằng Excel tiếng Việt) | FR-09 |
| D-08 | Báo cáo tháng, có ngày nghỉ phép và tỉ lệ đúng giờ | FR-10 |
| D-09 | Thanh trạng thái: người đăng nhập, phiên bản server, backend att_codec, số mẫu mặt, chế độ IoT | – |
| D-10 | (Bản 2) Hộp đăng nhập khi mở app; chỉ quản trị viên được dùng Desktop | FR-13, FR-14 |
| D-13 | (Bản 2) Tab *Ra vào (RFID)*: nhật ký quẹt thẻ tự làm mới 5 giây, tô đỏ lượt bị từ chối/cạy cửa | FR-24 |
| D-14 | Tab *Thiết bị*: trạm và camera, đang kết nối hay không, cửa, khoá, lần liên lạc cuối; tự làm mới 3 giây | – |
| D-15 | Nút *Mở cửa từ xa*: chọn trạm, hỏi lại, chờ trạm xác nhận rồi mới báo đã mở; ghi nhật ký kèm người bấm và lý do | – |
| D-16 | Kiosk toàn màn hình (F11): ẩn các tab quản trị, luôn bật xác thực người thật, thoát phải nhập mật khẩu quản trị viên | – |
| D-17 | Màn hình *Cài đặt*: địa chỉ máy chủ và camera, lưu lại cho lần chạy sau | – |

**Chỉ có trên Web:** duyệt đơn nghỉ, bảng lương, ca làm và lịch tuần, sửa giờ chấm công, cấu hình khu vực, tài khoản quản trị viên.

## Use case tiêu biểu: chấm công tại kiosk
1. Bảo vệ mở app, bấm **Bật camera**.
2. Nhân viên đứng trước webcam.
3. App gửi ảnh lên `/api/recognize`, server trả kết quả.
4. App hiện "Nguyễn Văn An – VÀO 07:58 · Đúng giờ" nền xanh và thêm dòng vào nhật ký.
5. Nếu nhân viên đứng tiếp, lượt sau bị đánh dấu trùng (nền lam, "đã chấm lúc 07:58").

**Ngoại lệ:** không thấy mặt (cam), không nhận ra (đỏ), mất server (đỏ, kèm hướng dẫn chạy server).
