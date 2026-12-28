# App Android FaceAttend

Mã nguồn app điện thoại điều khiển hệ thống điểm danh. App dùng chung giao diện với `software/mobile` (đóng gói sẵn trong APK) và gọi API của server qua WiFi.

| Người dùng | Làm được |
|---|---|
| Quản trị viên (`admin`) | Xem chấm công theo ngày, xem trạng thái thiết bị, mở cửa từ xa, xem nhật ký ra vào, đổi mật khẩu |
| Trưởng phòng (mã NV) | Xem chấm công, nhân viên, lương của phòng mình; duyệt đơn nghỉ; và mọi việc của nhân viên |
| Nhân viên (mã NV) | Xem công, lịch ca, phiếu lương của mình; xin nghỉ; đổi mật khẩu |

## 1. Chạy server trên máy tính
1. Chạy `scripts\win\run_server.bat`. Cho phép Python qua Windows Firewall khi được hỏi.
2. Gõ `ipconfig` trong Command Prompt, ghi lại dòng IPv4, ví dụ `192.168.1.10`.
3. Muốn mở cửa trên trạm Wokwi thì chạy thêm `scripts\win\run_wokwi_bridge.bat` và bật mô phỏng Wokwi.

## 2. Cài app lên điện thoại
1. Chép tệp `release/FaceAttend.apk` vào điện thoại (Android 7.0 trở lên), bấm vào tệp và cho phép cài từ nguồn này.
2. Để điện thoại và máy tính **cùng một mạng WiFi**.
3. Mở app, nhập địa chỉ máy tính (`192.168.1.10`; app tự thêm cổng 8000) rồi đăng nhập:
   - Quản trị: `admin` / `admin123`
   - Trưởng phòng: mã NV, ví dụ `NV001` / `123456`
   - Nhân viên: mã NV, ví dụ `NV003` / `123456`
4. App nhắc đổi mật khẩu mặc định. Hãy đổi trong mục *Tài khoản*.

Không có điện thoại Android: mở `http://<địa chỉ máy tính>:8000/m/` bằng trình duyệt trên máy bất kỳ, giao diện giống hệt.

## 3. Tự dựng APK trên Windows
1. Cài [Android Studio](https://developer.android.com/studio).
2. *Open* → chọn thư mục `software\mobile_android`. Giữ nguyên thư mục `software\mobile` nằm cạnh nó.
3. Đợi Gradle tải xong; nếu Android Studio đề nghị cài SDK 35 thì đồng ý.
4. *Build* → *Build App Bundle(s) / APK(s)* → *Build APK(s)*. Tệp nằm ở `app\build\outputs\apk\debug\app-debug.apk`.

Hoặc dùng dòng lệnh sau khi đã cài SDK: `gradlew.bat assembleDebug`.

## 4. Khi gặp lỗi
| App báo | Cách xử lý |
|---|---|
| Không kết nối được server | Kiểm tra cùng WiFi, đúng địa chỉ, server đang chạy, Firewall cho phép Python ở mạng Private |
| Không mở được … Cầu nối tới trạm không chạy | Chạy `run_wokwi_bridge.bat` |
| Không mở được … Trạm không xác nhận | Bật mô phỏng Wokwi hoặc cấp điện cho trạm |
| App không cài đè được bản cũ | Gỡ bản cũ rồi cài lại (hai bản dựng trên hai máy có chữ ký khác nhau) |

## 5. Giả định và giới hạn
- Chỉ quản trị viên mở cửa được. Trưởng phòng chỉ xem phòng mình, nhân viên chỉ xem dữ liệu của mình; server kiểm tra quyền ở mọi API.
- App chỉ báo "Đã mở" khi trạm xác nhận.
- Server dùng HTTP nên chỉ nên chạy trong mạng WiFi tin cậy, không mở ra Internet.
- Bản này chưa chấm công bằng camera điện thoại và chưa có thông báo đẩy.
