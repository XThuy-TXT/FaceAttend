# Phần 1 – Desktop · 4. Tài liệu kiểm thử

## Tự động
Chạy: `cd software/desktop && npm test` (Node.js) và `npm run self-test` (dựng app thật rồi tự thoát, mã 0 là đạt).

| ID | Test | Mục tiêu | Kết quả |
|---|---|---|---|
| DT-U01 | `normalizeServer thêm http và cổng 8000` | Nhập IP trần vẫn đúng địa chỉ; chặn địa chỉ không phải http/https | Đạt |
| DT-U02 | `lưu rồi đọc lại…` | Lưu cấu hình; đọc được file của bản Desktop trước; file hỏng thì dùng mặc định | Đạt |
| DT-U03 | `safeFile không cho ra ngoài thư mục` | Không đọc được file ngoài thư mục giao diện | Đạt |
| DT-U04 | `--self-test` | Hiện màn hình đăng nhập, đủ 11 màn hình, dùng được API camera, không có lỗi JavaScript | Đạt |

Hàm hiển thị, máy trạng thái kiosk, trạng thái cửa và thông báo lỗi camera dùng chung với Web nên nằm ở `software/web/tests`. Luồng mở cửa từ xa qua server và cầu nối: `firmware/tests/test_remote_open.py`.

## Kiểm thử thủ công (giao diện, webcam)
| ID | Bước | Kết quả mong đợi |
|---|---|---|
| DT-M01 | Mở app khi server tắt, bấm Đăng nhập | Báo không kết nối được kèm địa chỉ, app không treo |
| DT-M02 | *Cài đặt máy chủ…* → nhập IP không có cổng → *Thử kết nối* | Báo kết nối được, tự thêm `:8000`; mở lại app vẫn nhớ |
| DT-M03 | Thêm nhân viên mới | Cửa sổ quét mặt tự mở và tự quét; xong hiện ảnh đã đăng ký |
| DT-M04 | Chấm công (Webcam) → bật camera → quay đầu theo mũi tên | Hiện tên, giờ, trạng thái; bản ghi có thiết bị `desktop-kiosk` |
| DT-M05 | Đưa ảnh trên điện thoại vào camera | Bị từ chối |
| DT-M06 | Rút webcam khi đang chấm | Báo mất tín hiệu camera, app không treo |
| DT-M07 | F11, thử Alt+F4, Esc, F5; nhập sai mật khẩu | Không thoát được; nhập đúng mật khẩu mới thoát |
| DT-M08 | Chạy server + cầu nối + Wokwi, *Ra vào & RFID* → **Mở cửa** | Báo đã mở cửa, LCD hiện `MO CUA TU XA`, nhật ký có dòng REMOTE |
| DT-M09 | Tắt cầu nối rồi bấm **Mở cửa** | Sau khoảng 10 giây báo chưa mở được |
| DT-M10 | Bảng chấm công → Xuất CSV → mở bằng Excel | Tiếng Việt hiển thị đúng |
