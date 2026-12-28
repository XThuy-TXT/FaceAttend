# Phần 2 – App (di động) · 4. Tài liệu kiểm thử

| Bộ kiểm thử | Lệnh | Nội dung |
|---|---|---|
| Hàm thuần của app | `node --test "software/mobile/tests/*.test.js"` | 14 bài: trạng thái thiết bị, lệnh mở cửa chỉ báo thành công khi `DONE`, thông báo lỗi, địa chỉ server, đơn nghỉ, lịch ca tháng, phiếu lương |
| Phần server cho app | `python -m pytest software/server/tests/test_mobile_app.py` | Nhân viên chỉ đăng nhập từ app, chỉ xem dữ liệu của mình, nhân viên nghỉ việc bị khoá, đọc CSDL đồng thời |
| Lịch ca tháng | `python -m pytest software/server/tests/test_calendar.py` | Tình trạng từng ngày, ngày nghỉ, đổi ca, hai ca một ngày, ca cũ |
| Quyền trưởng phòng và nhân viên | `python -m pytest software/server/tests/test_roles.py` | Phạm vi phòng ban, duyệt đơn, các thao tác bị chặn |

## Kiểm thử thủ công trên điện thoại
| ID | Bước | Mong đợi |
|---|---|---|
| A-M01 | Mở app, nhập địa chỉ server, đăng nhập `admin` | Vào màn hình Chấm công |
| A-M02 | Cửa → Mở cửa → xác nhận, khi trạm đang chạy | "Đã mở Cửa chính", nhật ký có dòng "Mở từ xa" |
| A-M03 | Tắt cầu nối rồi mở cửa | "Không mở được…" kèm lý do |
| A-M04 | Đăng nhập `NV003`, gửi đơn xin nghỉ | Có 5 mục: Công, Lịch ca, Xin nghỉ, Lương, Tài khoản; đơn hiện Chờ duyệt |
| A-M06 | Đăng nhập `NV001`, mở Duyệt nghỉ | Thấy đơn của `NV003`, không thấy đơn phòng khác; duyệt xong `NV003` thấy Đã duyệt |
| A-M07 | Đăng nhập `NV003`, mở Công rồi Lịch ca, bấm một ngày đã qua và một ngày chưa đến | Công chỉ có số ngày đi làm; ngày đã qua hiện giờ vào ca, kết thúc ca; ngày chưa đến hiện ca làm |
| A-M05 | Tắt server | "Không kết nối được server…" |
