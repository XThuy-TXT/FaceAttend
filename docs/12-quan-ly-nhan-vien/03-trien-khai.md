# Phần 12 – Quản lý nhân viên + trạm phần cứng · 3. Tài liệu triển khai

## Nâng cấp từ bản 1
1. Chép mã mới đè lên thư mục cũ (giữ nguyên `server/data/`).
2. Chạy `run_server.bat`. Lần đầu server tự động: thêm cột/bảng mới vào CSDL cũ, tạo `admin/admin123`, tạo tài khoản `<mã NV>/123456` cho mọi nhân viên, tạo 3 ca mặc định và 1 khu vực là *Cửa chính* = `station-01`. Muốn có cửa khác thì thêm ở Website → *Ra vào & RFID*.
3. `run_server.bat` gọi `seed_demo.py`, tệp này chỉ tạo dữ liệu ở lần đầu, khi hệ thống chưa có nhân viên nào; đã có dữ liệu thì không thêm, không ghi đè. Dữ liệu mẫu gồm lương, thẻ RFID, PIN `1234`, ca và 2 đơn nghỉ mẫu cho 5 nhân viên demo.

| Nhân viên | Thẻ Wokwi | Ca | Vai trò |
|---|---|---|---|
| NV001 Nguyễn Văn An | Xanh dương 01:02:03:04 | Hành chính | Trưởng phòng Kỹ thuật |
| NV002 Trần Thị Bình | Xanh lá 11:22:33:44 | Hành chính | Trưởng phòng Nhân sự |
| NV003 Lê Hoàng Cường | Vàng 55:66:77:88 | Ca sáng | Nhân viên |
| NV004 Phạm Minh Dũng | Móc khoá C0:FF:EE:99 | Ca chiều | Nhân viên |
| NV005 Võ Thị Hà | (chưa có thẻ) | Hành chính | Nhân viên |
| (không ai) | Đỏ AA:BB:CC:DD | | thẻ lạ ⇒ bị từ chối |

## Biến môi trường mới
| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `FA_SECRET` | tự sinh `server/data/secret.key` | Khoá ký token. Đổi khoá thì mọi người phải đăng nhập lại |
| `FA_ADMIN_PASSWORD` | `admin123` | Mật khẩu admin tạo ở lần chạy đầu |
| `FA_LATE_PENALTY` | `1000` | Tiền phạt mỗi phút đi muộn (đồng), khi chưa sửa mức phạt trên Website |

> `secret.key` và `faceattend.db` nằm trong `.gitignore`, **không** đưa lên GitHub.

## Đăng nhập trên từng giao diện
| Giao diện | Cách vào | Tài khoản |
|---|---|---|
| Web quản trị | `http://<IP>:8000/` | `admin/admin123` |
| Desktop | `run_desktop.bat` → hộp đăng nhập | chỉ ADMIN |
| App mở bằng trình duyệt | `http://<IP>:8000/m/` | trưởng phòng `NV001/123456`, nhân viên `NV003/123456`, hoặc `admin` |
| App Android | nhập IP server, mã NV, mật khẩu | như trên |

## Chạy trạm ảo trên web (không cần Internet)
1. `run_server.bat`
2. Mở `http://127.0.0.1:8000/web/sim/station.html` (hoặc bấm "Trạm RFID ảo ↗" ở thanh bên Web), hoặc chạy `open_station_sim.bat`.
3. Bấm thẻ (hoặc phím `b g y r n k`), bấm phím trên bàn phím ảo, gạt *Cửa* để thử báo động.

## Chạy trạm trên Wokwi
1. Vào https://wokwi.com → *New project* → *ESP32*.
2. Xoá nội dung `sketch.ino` và `diagram.json` mặc định, dán nội dung từ `firmware/station/` vào. Tạo thêm `libraries.txt` cùng nội dung.
3. Đổi `TOPIC_ID` cho khác nhóm khác (giữ giống tham số `--topic` của bridge).
4. Trên máy chạy server: `run_wokwi_bridge.bat`. Bridge này phục vụ cả ESP32-CAM ảo lẫn trạm RFID.
5. Bấm ▶ trên Wokwi. Bấm vào RC522 và chọn thẻ (Tap), bấm phím trên keypad, gạt công tắc *Cửa*.

## Lắp phần cứng thật (khi có linh kiện)
Dùng nguyên `firmware/station/sketch.ino`. Chỉ cần đổi WiFi (`"Wokwi-GUEST"` thành SSID thật) và nên dùng broker MQTT riêng (Mosquitto trong LAN) thay `broker.hivemq.com`. Relay khoá điện từ 12 V cần nguồn riêng và diode chống ngược. Nối công tắc cửa (reed switch) với trở kéo lên 10 kΩ vào GPIO34.
