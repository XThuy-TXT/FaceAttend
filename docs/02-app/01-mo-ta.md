# Phần 2 – App (di động) · 1. Tài liệu mô tả

## Mục đích
App điện thoại để **điều khiển và theo dõi** hệ thống điểm danh: quản trị viên xem chấm công, xem trạng thái thiết bị và mở cửa từ xa; trưởng phòng theo dõi phòng mình và duyệt đơn nghỉ; nhân viên xem công, lịch ca, phiếu lương và xin nghỉ.

App Android cài bằng tệp APK (`software/mobile_android`). Giao diện nằm ở `software/mobile`, server cũng phục vụ giao diện này tại `/m/` để mở bằng trình duyệt trên iPhone hoặc máy tính.

## Chức năng
| Mã | Chức năng | Ai dùng |
|---|---|---|
| A-01 | Đăng nhập bằng tên đăng nhập hoặc mã nhân viên, phiên 12 giờ, đổi mật khẩu | Tất cả |
| A-02 | Chấm công theo ngày: tổng hợp, danh sách, tìm nhân viên | Quản trị viên |
| A-03 | Trạng thái thiết bị: kết nối, cửa đóng hay mở | Quản trị viên |
| A-04 | Mở cửa từ xa, có bước xác nhận, chỉ báo thành công khi trạm xác nhận | Quản trị viên |
| A-05 | Nhật ký ra vào | Quản trị viên |
| A-06 | Công của tôi: tổng số ngày đi làm trong tháng, chọn được tháng | Nhân viên, trưởng phòng |
| A-07 | Lịch ca theo tháng: mỗi ngày hiện ca làm, màu theo tình trạng (đúng giờ, đi muộn, chưa chấm công, nghỉ phép); bấm vào ngày để xem giờ vào ca và kết thúc ca, ngày chưa đến thì xem ca làm | Nhân viên, trưởng phòng |
| A-08 | Xin nghỉ, xem số phép còn lại, huỷ đơn đang chờ | Nhân viên, trưởng phòng |
| A-09 | Phiếu lương theo tháng | Nhân viên, trưởng phòng |
| A-10 | Phòng tôi: chấm công theo ngày, danh sách nhân viên, lương của phòng | Trưởng phòng |
| A-11 | Duyệt hoặc từ chối đơn nghỉ của phòng, kèm ghi chú | Trưởng phòng |

## Giới hạn
- Chưa chấm công bằng camera điện thoại. App không gửi thông báo đẩy; mở App mới thấy đơn mới.
- Chưa giới hạn số lần đăng nhập sai. Mật khẩu nhân viên mặc định là `123456`, app nhắc đổi nhưng không bắt buộc.
- Server dùng HTTP, chỉ nên chạy trong mạng WiFi tin cậy.
