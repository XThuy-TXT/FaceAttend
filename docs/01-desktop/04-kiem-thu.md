# Phần 1 – Desktop · 4. Tài liệu kiểm thử

## Unit test tự động (`software/desktop/tests`, pytest)
Chạy: `python -m pytest software/desktop/tests -v`

| ID | Test | Mục tiêu | Kết quả |
|---|---|---|---|
| DT-U01 | `test_throttle_interval_and_busy` | Không gửi khi đang bận; đủ 1,5 s mới gửi tiếp (dùng đồng hồ giả) | Đạt |
| DT-U02 | `test_format_result_cases` | 6 trường hợp hiển thị: lỗi mạng, không mặt, không nhận ra, muộn có số phút, trùng | Đạt |
| DT-U03 | `test_employee_row` | Chuyển dict thành dòng bảng; hợp đồng "Đã nghỉ việc" không còn hiện "Đang làm" | Đạt |
| DT-U04 | `test_validate_employee` | Thiếu mã/tên, email sai | Đạt |
| DT-U05 | `test_scale_to_fit` | Giữ tỉ lệ ảnh; kích thước 0 không gây lỗi | Đạt |
| DT-U06 | `test_health_and_list` | Gọi GET đúng URL + query (server HTTP giả lập) | Đạt |
| DT-U07 | `test_create_sends_json` | POST có Content-Type JSON | Đạt |
| DT-U08 | `test_recognize_multipart_and_params` | Multipart chứa đúng byte ảnh, tham số `record=false` | Đạt |
| DT-U09 | `test_http_error_detail` | Lỗi 422 chuyển thành `ApiError` kèm thông điệp tiếng Việt | Đạt |
| DT-U10 | `test_csv_text_and_connection_error` | Nhận CSV dạng text; server tắt thì `status = 0` | Đạt |
| DT-U11 | `test_encode_multipart` | Định dạng boundary đúng RFC 7578 | Đạt |
| DT-U12 | `test_normalize_uid`, `test_account_label` | Chuẩn hoá mã thẻ RFID; dòng tài khoản App | Đạt |
| DT-U13 | `test_overview_rows_match_web` | Bảng công theo ca: muộn, về sớm, vắng, nghỉ phép, giờ đã sửa; tỉ lệ đúng giờ | Đạt |
| DT-U14 | `test_device_row` | Cửa hiện "Đang mở" khi khoá nhả, như servo và LCD của trạm | Đạt |
| DT-U15 | `test_settings.py` | Lưu và đọc cấu hình; file hỏng thì dùng mặc định | Đạt |
| DT-U16 | `test_reset_password_and_overview_paths` | Gọi đúng API đặt lại mật khẩu App và bảng công | Đạt |

## Kiểm thử thủ công (giao diện, webcam)
| ID | Bước | Kết quả mong đợi |
|---|---|---|
| DT-M01 | Mở app khi server tắt | Thanh trạng thái báo mất kết nối, app không treo |
| DT-M02 | Thêm NV thiếu tên | Hộp cảnh báo "Họ tên: Bắt buộc" |
| DT-M03 | Chọn NV → *Khuôn mặt* → *Quét mặt* 3 lần, rồi xoá 1 ảnh | Hiện 3 ảnh, sau khi xoá còn 2; cột "Ảnh mặt" khớp |
| DT-M04 | Đăng ký trong phòng tối | Cảnh báo "Chất lượng thấp" |
| DT-M05 | Tab Kiosk → bật camera → đứng trước webcam | Nền xanh, "Tên – VÀO hh:mm · Đúng giờ/Đi muộn" |
| DT-M06 | Đứng tiếp 10 giây | Nền lam "đã chấm lúc…", nhật ký không thêm dòng |
| DT-M07 | Người chưa đăng ký đứng trước camera | Nền đỏ "Không nhận ra – điểm 0.xx" |
| DT-M08 | Tab Bảng chấm công → Xuất CSV → mở bằng Excel | Tiếng Việt hiển thị đúng |
| DT-M09 | Chạy server + cầu nối + Wokwi, tab Thiết bị → chọn `station-01` → *Mở cửa từ xa* | Báo "đã mở cửa", LCD hiện `MO CUA TU XA`, relay nhả lại sau 5 giây, tab Ra vào có dòng REMOTE |
| DT-M10 | Tắt cầu nối rồi bấm *Mở cửa từ xa* | Sau khoảng 10 giây báo chưa mở được; bật lại cầu nối thì cửa không tự mở |
| DT-M11 | Chọn NV → nhập thẻ RFID → *Cập nhật*, rồi quẹt thẻ đó trên Wokwi | Cột *Thẻ RFID* hiện mã mới, trạm nhận đúng người |
| DT-M12 | Chọn NV → *Đặt lại mật khẩu App* | Báo mật khẩu mới, đăng nhập App được bằng mật khẩu đó |
| DT-M13 | Bấm F11, thử Alt+F4 và Esc | Chỉ còn tab Kiosk; muốn thoát phải nhập mật khẩu quản trị |
| DT-M14 | Chạy `FaceAttendDesktop.exe` trên máy không cài Python | Hiện màn hình đăng nhập, *Cài đặt máy chủ…* lưu được địa chỉ |
