# Phần 1 – Desktop · 3. Tài liệu triển khai

## Yêu cầu
Windows 10/11, Python 3.9+ (khi cài nhớ tích *tcl/tk* và *Add to PATH*), webcam. Server FaceAttend phải đang chạy (mặc định `http://127.0.0.1:8000`).

## Cài đặt và chạy
```bat
:: một lần, tại thư mục gốc dự án
setup.bat
:: mở server (cửa sổ 1)
run_server.bat
:: mở desktop (cửa sổ 2)
run_desktop.bat
```
Chạy tay:
```bat
.venv\Scripts\activate
cd software\desktop
python -m faceattend_desktop.app --server http://127.0.0.1:8000 --camera 0
```
Tham số: `--server` (máy chủ ở máy khác trong LAN, ví dụ `http://192.168.1.10:8000`), `--camera` (chỉ số webcam: 0 là webcam tích hợp, 1 là webcam USB).

Bỏ trống hai tham số thì app dùng giá trị đã lưu ở nút **Cài đặt…** (Windows lưu tại `%APPDATA%\FaceAttend\config.json`).

## Đóng gói thành file .exe
File `FaceAttendDesktop.exe` chạy được trên máy không cài Python. Nó chỉ là app Desktop: **máy chủ vẫn phải đang chạy** (`run_server.bat`), trên cùng máy hoặc máy khác trong mạng; nhập địa chỉ ở **Cài đặt máy chủ…** trên màn hình đăng nhập.

- **Trên GitHub (không cần máy Windows):** `.github/workflows/desktop-exe.yml` tự đóng gói mỗi khi `software/desktop` thay đổi. Vào tab **Actions** → lần chạy mới nhất → **Artifacts** → `FaceAttendDesktop-windows`.
- **Trên máy Windows:** chạy `scripts\win\build_desktop_exe.bat` (cần cài sẵn Python 3.10–3.13). Script tự tạo môi trường riêng `.venv-exe`, đóng gói rồi mở thử. File nằm ở `software\desktop\dist\FaceAttendDesktop.exe`.

File chưa có chữ ký số nên Windows có thể hiện *Windows protected your PC*; bấm **More info** → **Run anyway**.

## Sự cố thường gặp
| Hiện tượng | Cách xử lý |
|---|---|
| "Không mở được webcam" | Windows → Settings → Privacy → Camera → cho phép ứng dụng desktop; đổi camera sang 1 ở **Cài đặt…** |
| Thanh trạng thái "Mất kết nối server" | Chạy `run_server.bat`; kiểm tra tường lửa nếu server ở máy khác |
| `No module named tkinter` | Cài lại Python, tích *tcl/tk and IDLE* |
