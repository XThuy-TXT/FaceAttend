# Phần 1 – Desktop · 3. Tài liệu triển khai

## Dùng file .exe
Yêu cầu: Windows 10/11 64-bit, webcam. Không cần cài thêm gì. **Máy chủ phải đang chạy** (`run_server.bat`), trên cùng máy hoặc máy khác trong mạng.

1. Mở `FaceAttendDesktop.exe`. Lần đầu mất vài giây để giải nén.
2. Máy chủ ở máy khác: bấm **Cài đặt máy chủ…** trên màn hình đăng nhập, nhập IP (ví dụ `192.168.1.10`), bấm **Thử kết nối** rồi **Lưu**. Không ghi cổng thì app dùng cổng 8000.
3. Đăng nhập bằng tài khoản quản trị viên.

Địa chỉ máy chủ lưu tại `%APPDATA%\FaceAttend\config.json`.

File chưa có chữ ký số nên Windows có thể hiện *Windows protected your PC*; bấm **More info** → **Run anyway**.

## Chạy từ mã nguồn
Cần **Node.js 22.12 trở lên**. Trên Windows bấm đúp `scripts\win\run_desktop.bat`, hoặc:
```bash
cd software/desktop
npm ci
npm start
```

## Đóng gói thành file .exe
- **Trên GitHub:** `.github/workflows/desktop-exe.yml` tự đóng gói mỗi khi `software/desktop` hoặc `software/web` thay đổi. Vào tab **Actions** → lần chạy mới nhất → **Artifacts** → `FaceAttendDesktop-windows`.
- **Trên máy Windows:** chạy `scripts\win\build_desktop_exe.bat`.
- **Trên macOS:** `cd software/desktop && npm ci && npm run dist`.

File nằm ở `software/desktop/dist/FaceAttendDesktop.exe` (khoảng 100 MB vì có sẵn Chromium).

## Sự cố thường gặp
| Hiện tượng | Cách xử lý |
|---|---|
| "Chưa được phép dùng camera" | Windows → Settings → Privacy & security → Camera → bật *Let desktop apps access your camera* |
| "Không tìm thấy camera nào" | Cắm webcam; trong Parallels: menu **Devices → Camera**, chọn camera của Mac |
| "Camera đang bị ứng dụng khác chiếm" | Đóng Zoom, Teams, trình duyệt đang mở camera; tắt webcam của `wokwi_bridge.py` bằng `--no-webcam` |
| "Không kết nối được máy chủ" | Chạy `run_server.bat`; kiểm tra IP, cùng mạng, tường lửa cổng 8000 |
