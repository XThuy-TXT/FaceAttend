# Chống giả mạo khuôn mặt (Anti-Spoofing & Liveness Detection)

## 1. Mục tiêu
Khắc phục điểm yếu của hệ thống nhận diện khuôn mặt chỉ dựa trên 1 khung hình tĩnh (có thể bị giả mạo bằng ảnh in trên giấy hoặc ảnh hiển thị trên màn hình điện thoại).

## 2. Cơ chế 2 tầng trong `server/app/liveness.py`

### Tầng 1: Passive Anti-Spoofing & Định vị khung hình (`check_framing`, `analyze_passive`)
Áp dụng cho **mọi nguồn ảnh** (ESP32-CAM gửi ảnh đơn lẫn Webcam):
- **Kiểm tra khung hình (`check_framing`)**: dùng bounding box và kích thước ảnh để kiểm tra độ lệch tâm (`|dx|, |dy| <= 0.24`), tỷ lệ chiều cao khuôn mặt (`0.18 <= h/H <= 0.78`), không cắt sát mép, độ sáng `40 <= brightness <= 235`.
- **Phân tích thụ động (`analyze_passive`)** trên ROI khuôn mặt chuẩn hóa `96×96`:
  1. **Độ sắc nét (`Laplacian variance`)**: phát hiện ảnh in mờ hoặc bề mặt phẳng.
  2. **Phổ tần số cao 2D FFT (`hf_ratio`)**: phát hiện nhiễu lưới Moiré đặc trưng khi chụp lại màn hình.
  3. **Điểm lóa phản quang (`specular_ratio` trên HSV)**: phát hiện ánh sáng phản chiếu từ mặt kính điện thoại (`V > 240, S < 35`).
  4. **Độ phong phú sắc độ (`chroma_std` trên YCrCb)**: phát hiện ảnh in phẳng thiếu chiều sâu màu.

### Tầng 2: Active Challenge-Response (`ChallengeStore`, `feed_action_frame`, `verify_active_challenge`)
Áp dụng cho các client tương tác (**Web Kiosk**, **Desktop App**):
1. Client gọi `POST /api/liveness/challenge` để nhận `challenge_id` dùng 1 lần (hết hạn sau 20 giây) và thử thách ngẫu nhiên (`turn_left` hoặc `turn_right`).
2. Client hướng dẫn người dùng giữ mặt trong khung oval (ảnh `front`), sau đó quay nhẹ đầu theo mũi tên chỉ dẫn. Trong lúc quay, client gửi ảnh liên tục (mỗi 0,2 giây, tối đa 3,5 giây) tới `POST /api/liveness/action-check`; server trả `state` (`continue` / `passed` / `stop`) và câu hướng dẫn `hint` ("Quay sang TRÁI thêm chút nữa"…).
3. Với mỗi ảnh, server kiểm tra đồng thời các điều kiện dưới đây. Phải có **2 ảnh khác nhau liên tiếp cùng đạt**, tối đa 20 ảnh cho một thử thách:
   - **Chuyển động thực** giữa 2 khung hình (`mean_abs_diff >= 2.2`, chặn phát lại ảnh tĩnh).
   - **Cùng một người** (`cosine(vec_front, vec_action) >= 0.42`).
   - **Góc quay đầu 3D (`yaw_ratio`)** tính từ 5 điểm landmark của YuNet (`(nose_x - mid_eye_x) / eye_dist`) thay đổi đúng chiều thử thách (`|delta_yaw| >= 0.15`).
4. Client gọi `POST /api/recognize` kèm `challenge_id` để chấm công. Server nhận diện trên ảnh `front` đã dùng cho thử thách, không dùng ảnh gửi kèm.

Trượt 2 lượt liên tiếp thì thiết bị bị khoá 5 giây; `POST /api/liveness/frame-check?device_id=` báo khoá ngay ở bước căn mặt (`retry_after`).

**Giới hạn đã biết:** trong thử nghiệm mô phỏng, ảnh in phẳng nghiêng khoảng 60 độ có thể vượt qua phép đo góc quay đầu ở một khung hình. Yêu cầu 2 ảnh liên tiếp không loại bỏ hoàn toàn cách này.

## 3. Kiểm thử
Xem unit test đầy đủ tại [`server/tests/test_liveness.py`](../../server/tests/test_liveness.py) và [`web/tests/kiosk_guide.test.js`](../../web/tests/kiosk_guide.test.js).
