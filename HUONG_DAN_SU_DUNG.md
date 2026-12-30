# Hướng Dẫn Cài Đặt, Build Lại, Vận Hành Wokwi & Kịch Bản Demo Chi Tiết

Tài liệu này được biên soạn theo dạng **tự chủ 100%** để bạn có thể tự cài đặt lại từ đầu trên máy mới, tự tạo/cập nhật mạch mô phỏng Wokwi, bật/tắt hệ thống sạch sẽ và trình bày đầy đủ các luồng demo trước giảng viên mà **không cần AI hỗ trợ thao tác**.

---

## Phần 1: Cài Đặt & Build Lại Từ Đầu (Khi Chuyển Máy Hoặc Cài Mới)

### 1.1. Chuẩn bị môi trường
- **Python 3.10+** (khuyến nghị Python 3.11–3.13; trên Linux cần `python3-venv`; Desktop App cần thêm Node.js 22.12+).
- **GCC / binutils** (tùy chọn nếu muốn tự biên dịch lại thư viện C `libattcodec.so` trên Linux).
- **Node.js 18+** (tùy chọn, dùng để chạy unit test JavaScript).
- **Trình duyệt Chrome / Chromium / Edge** (để mở Web Admin & Wokwi).

### 1.2. Các bước cài đặt từ thư mục gốc `FaceAttend/`

```bash
# Bước 1: Tạo môi trường ảo .venv
python3 -m venv .venv

# Bước 2: Cài toàn bộ thư viện Python
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

# Bước 3: Tải model AI (YuNet + SFace ~38MB vào software/server/models/)
.venv/bin/python scripts/download_models.py

# Bước 4: (Tùy chọn) Biên dịch lại module mã máy C att_codec & chạy dịch ngược
bash firmware/reverse-engineering/build.sh
```

> **Trên Windows**: Chỉ cần mở thư mục `scripts\win\` và bấm đúp **`setup.bat`** (tự tạo `.venv`, cài thư viện và tải model AI).

### 1.3. Kiểm tra nhanh trước khi chạy
- Kiểm tra webcam có nhận trên Linux không:
  ```bash
  ls -la /dev/video*
  fuser -v /dev/video*
  ```
  *(Phải đảm bảo không có ứng dụng nào khác như Zoom/OBS/tab khác đang chiếm độc quyền `/dev/video0`.)*
- Kiểm tra toàn bộ unit test:
  ```bash
  .venv/bin/python -m pytest -q
  node --test "software/web/tests/*.test.js"
  ```

---

## Phần 2: Tự Tạo & Nạp Mạch Lên Wokwi Từ Con Số 0

Mạch Wokwi của hệ thống sử dụng **2 màn hình LCD 20×4 I2C siêu nét** (`0x27` nền xanh dương + `0x26` nền xanh lá) kết hợp đầu đọc RFID, bàn phím, PIR, relay khóa cửa, còi và LED:
- **LCD #1 (`0x27`, xanh dương)**: Hiển thị to, rõ **Kết quả chấm công** (từ cả Web Kiosk Khuôn mặt lẫn Quẹt thẻ RFID), lý do từ chối hoặc cảnh báo giả mạo.
- **LCD #2 (`0x26`, xanh lá)**: Hiển thị **Trạng thái hệ thống** liên tục (`TRAM`, `WIFI:OK`, `MQTT:ON`, bộ đếm `OK`/`TU CHOI`, trạng thái `CUA:DONG/MO`, `NGUON:FACE/RFID`).

### 2.1. Các bước nạp 3 file lên wokwi.com
1. Truy cập **https://wokwi.com** và đăng nhập tài khoản của bạn.
2. Bấm **New Project** → chọn **ESP32** (hoặc mở lại dự án có sẵn của bạn).
3. Mở 3 file tương ứng trong thư mục `firmware/station/` (hoặc bản sao trong `hardware/wokwi/`):
   - File 1 — **`libraries.txt`**: Copy toàn bộ nội dung [`firmware/station/libraries.txt`](firmware/station/libraries.txt) dán đè vào tab `libraries.txt` trên Wokwi (`PubSubClient`, `ArduinoJson`, `MFRC522`, `LiquidCrystal I2C`, `Keypad`).
   - File 2 — **`diagram.json`**: Copy toàn bộ nội dung [`firmware/station/diagram.json`](firmware/station/diagram.json) dán đè vào tab `diagram.json` trên Wokwi (chú ý 2 màn hình `lcdMain` địa chỉ `0x27` và `lcdStatus` địa chỉ `0x26`).
   - File 3 — **`sketch.ino`**: Copy toàn bộ nội dung [`firmware/station/sketch.ino`](firmware/station/sketch.ino) dán đè vào tab `sketch.ino` trên Wokwi.
4. **Kiểm tra dòng `TOPIC_ID`** ở đầu file `sketch.ino` (mặc định là `"faceattend-do81edp"`). Nếu đổi tên nhóm riêng (ví dụ `"faceattend-nhom5"`), nhớ dùng đúng chuỗi đó cho cờ `--topic` khi chạy `wokwi_bridge.py`.
5. Bấm nút **Save** (góc trên bên trái) để lưu lại trên tài khoản Wokwi.
6. Bấm nút **Play (Start Simulation)** màu xanh lá:
   - Chờ 10–15 giây để Wokwi biên dịch.
   - Kiểm tra **Serial Monitor** (ô trắng phía dưới phải) hiện đủ:
     ```text
     WiFi OK 10.10.0.2
     MQTT OK, topic faceattend/faceattend-do81edp/display & faceattend/faceattend-do81edp/station/station-01
     ```
   - Kiểm tra **LCD #1 (Xanh dương)** hiện `FACEATTEND-IOT v2` / `SAN SANG CHAM CONG` và **LCD #2 (Xanh lá)** hiện `TRAM: station-01` / `WIFI:OK   MQTT:ON`.

### 2.2. Bản đồ phím tắt & linh kiện tương tác trên Wokwi
| Linh kiện / Phím | Thao tác trên Wokwi | Tác dụng |
|---|---|---|
| **Phím `D` (Keypad)** | Bấm phím `D` | Quẹt luân phiên 3 thẻ RFID mẫu (`01:02:03:04` → `11:22:33:44` → `AA:BB:CC:DD`) |
| **Đầu đọc MFRC522** | Click vào bảng xanh `MFRC522` khi đang chạy → chọn/nhập UID thẻ | Quẹt thẻ có UID tùy ý |
| **Phím `0–9`, `*`, `#`** | Bấm khi trạm yêu cầu nhập PIN | Nhập PIN (`*` để xóa, `#` để gửi). Cửa chính mặc định không hỏi PIN |
| **Phím `B`** | Bấm phím `B` | Đổi loại chấm công: `TU DONG` → `VAO CA` → `KET THUC CA` (hiện ở dòng 2 của LCD #1) |
| **Phím `C`** | Bấm phím `C` | Nháy đèn Flash & ra lệnh cho cầu nối chụp 1 ảnh từ webcam chấm công qua AI |
| **Cảm biến `PIR`** | Click vào cảm biến tròn trắng → bấm **Simulate motion** | Tự kích hoạt chụp Camera AI như khi có người tiến lại |
| **Công tắc cửa `door1`** | Click công tắc gạt bên dưới khi Relay đang ĐÓNG | Mô phỏng **cạy cửa trái phép** → còi hú + LED đỏ nháy + LCD cảnh báo + ghi log `FORCED` |

---

## Phần 3: Quy Trình Khởi Động & Tắt Hệ Thống Đúng Chuẩn

### 3.1. Khởi động từ thư mục gốc `FaceAttend/`

> **Lưu ý quan trọng**: Luôn đứng tại thư mục gốc `FaceAttend/` và chạy kèm `--app-dir software/server` để tránh lỗi đường dẫn `.venv` hoặc `data/`.

**Terminal 1 — Máy chủ AI & Web API (`port 8000`):**
```bash
cd /home/phamquocviet/Downloads/FaceAttend
.venv/bin/python -m uvicorn asgi:app --app-dir software/server --host 0.0.0.0 --port 8000
```
*(Tùy chọn tạo dữ liệu mẫu, chỉ có tác dụng khi hệ thống chưa có nhân viên nào, trước khi mở server: `.venv/bin/python software/server/seed_demo.py`)*

**Terminal 2 — Cầu nối MQTT hai chiều với Wokwi:**
```bash
cd /home/phamquocviet/Downloads/FaceAttend
.venv/bin/python -u scripts/wokwi_bridge.py --topic faceattend-do81edp
```
*(Nếu demo bằng **Web Kiosk camera**, bridge chỉ mở `/dev/video0` khi Wokwi nhấn phím `C`/PIR nên **không tranh camera** với trình duyệt. Nếu máy không có webcam hoặc muốn ngắt hoàn toàn quyền webcam của bridge, thêm `--no-webcam`.)*

**Trình duyệt:**
1. Tab 1: Mở **http://127.0.0.1:8000/web/** → đăng nhập mặc định `admin` / `admin123`.
2. Tab 2: Mở dự án trên **https://wokwi.com** → bấm **Start Simulation**.

*(Tùy chọn) Mở thêm Desktop App ở Terminal 3 nếu cần:*
```bash
cd /home/phamquocviet/Downloads/FaceAttend/software/desktop
npm ci && npm start
```

### 3.2. Cách tắt sạch toàn bộ Demo sau khi trình bày
1. **Trên Wokwi**: Bấm nút **Stop** (hình vuông) trên thanh điều khiển mô phỏng.
2. **Trên Web Kiosk**: Nếu đang bật camera, bấm nút **Tắt camera** (hoặc đóng tab).
3. **Tại Terminal 1 & Terminal 2**: Nhấn **`Ctrl + C`** ở mỗi cửa sổ Terminal để dừng tiến trình sạch sẽ.
4. **Kiểm tra dọn sạch (trên Linux nếu bị kẹt cổng `8000` hoặc kẹt camera)**:
   ```bash
   pkill -f "uvicorn asgi:app" || true
   pkill -f "wokwi_bridge.py" || true
   ss -tulpn | grep 8000 || echo "Cong 8000 da trong"
   fuser -v /dev/video* 2>&1 || echo "Camera da giai phong"
   ```

---

## Phần 4: Quy Tắc Nghiệp Vụ Chấm Công Đã Cài Đặt

1. **Ca làm việc & Ca đêm**: Hỗ trợ đầy đủ ca ngày và **ca qua đêm** (VD `22:00 – 06:00`). Một nhân viên có thể được phân nhiều ca nhưng các ca **phải cách nhau tối thiểu 3 tiếng (180 phút)**.
2. **Cửa sổ chấm vào (`IN`)**: Chỉ hợp lệ từ **trước giờ bắt đầu ca 30 phút** cho tới hết giờ ca (`[start - 30p, end]`).
   - Chấm trước/đúng giờ + thời gian ân hạn (`grace`) → **`Đúng giờ` (`ON_TIME`)**.
   - Sau thời gian ân hạn → **`Đi muộn` (`LATE`)** kèm số phút muộn.
   - Chấm ngoài khung giờ ca → **Từ chối (`outside_shift_window`)** và báo ngay lên màn hình Wokwi.
   - Kết thúc ca không chấm và không có phép duyệt → Hệ thống tự động ghi **`Vắng không phép` (`ABSENT`)** vào Bảng chấm công. Vắng chỉ tính từ ngày vào làm, vào ngày phải đi làm và khi ca đã bắt đầu (Tổng quan) hoặc đã hết (Bảng chấm công, Bảng lương).
   - **Quên chấm vào ca:** ở chế độ **Tự động**, đã quá nửa ca mà chưa vào ca thì hệ thống không tự ghi "muộn mấy trăm phút", chỉ nhắc báo quản trị viên ghi bù. Người vừa mới đến thật thì chọn rõ **Vào ca**. Quét trong 3 tiếng sau giờ tan ca mà ca chưa có lượt nào thì cũng được nhắc ghi bù.
   - **Đổi ca:** ca mới chỉ tính từ ngày gán, các ngày cũ giữ ca cũ. Đổi ca khi đang làm thì vẫn kết thúc được ca đang làm. Ca đã xoá vẫn hiện ở ngày cũ với chữ "(đã xoá)".
   - **Chọn loại chấm công:** Web Kiosk, Desktop và trạm Wokwi (phím `B`) có 3 lựa chọn **Tự động**, **Vào ca**, **Kết thúc ca**. Tự động nhận biết theo ca như các quy tắc dưới đây. Khi chọn rõ, lượt sai tình trạng bị từ chối chứ không ghi thành loại kia: chọn *Vào ca* khi đã vào ca (`already_checked_in`), chọn *Kết thúc ca* khi chưa vào ca (`not_checked_in`).
   - **Quản trị viên chỉnh giờ:** giờ bắt đầu/kết thúc của ca sửa ở mục **Ca làm việc**; giờ đã chấm của nhân viên sửa bằng nút **Sửa giờ** ở **Bảng chấm công** (hệ thống tính lại trạng thái muộn, giữ giờ gốc và tên người sửa).
3. **Chống chấm nhầm & Chấm ra (`OUT`)**:
   - **Web Kiosk / Desktop delay quét**: **3 giây** giữa các lượt.
   - **20 phút đầu tiên** sau khi chấm `IN`: ở chế độ **Tự động**, mọi lượt quét lại bị bỏ qua (`in_cooldown_20m`), không ghi nhầm thành ra ca. Chọn rõ **Kết thúc ca** thì vẫn ghi được ngay, với trạng thái `Về sớm` nếu chưa hết ca.
   - Từ phút 21 đến trước khi kết thúc ca: báo đang trong ca (`too_early_out`) nếu để **Tự động**. Muốn **về sớm** thì chọn **Kết thúc ca**: hệ thống ghi lượt ra với trạng thái `Về sớm` (`EARLY_LEAVE`) và số phút về sớm vào Bảng chấm công. Ghi xong, lựa chọn tự trở về Tự động.
   - Sau khi hết giờ ca (trong vòng **180 phút**): cho phép chấm **`OUT`** (`Kết thúc ca`), và **chỉ nhận đúng 1 lần `OUT`** cho mỗi ca (`already_checked_out` nếu quét tiếp).
   - **Đang trong ca**, đã kết thúc ca hoặc quên vào ca, quét mặt cũng mở cửa chính như quẹt thẻ (cách nhau ít nhất 60 giây), không ghi thêm công.
   - Đi làm từ nửa ca trở lên là một ngày công, dưới nửa ca là **nửa công**. Cuối tuần và ngày lễ chỉ tính công khi quản trị viên đã xếp ca ngày đó ở **Ca làm việc → Lịch tuần** (chưa xếp thì có nhãn **Chưa xếp ca**).
   - **Ngày lễ** xem và thêm ở **Ca làm việc → Ngày lễ**: nghỉ hưởng nguyên lương, không tính vắng, không trừ phép. Tết Nguyên đán và Giỗ Tổ phải thêm theo lịch từng năm.
   - **Lương:** phụ cấp tính theo ngày công; sửa lương thì chọn tháng áp dụng, các tháng trước giữ mức cũ.
   - **Tăng ca:** vào **Bảng lương → + Tăng ca**, chọn nhân viên, ngày và số giờ. Tiền tăng ca = lương ngày ÷ 8 × số giờ × 150% (ngày thường), 200% (cuối tuần) hoặc 300% (ngày lễ), chỉ tính cho ngày có chấm công.
   - **Tiền phạt đi muộn:** mặc định 1.000 đồng mỗi phút, đổi ở **Bảng lương → Sửa tiền phạt**.
   - **Xếp ca từng ngày:** ca đêm không được chồng hoặc sát (dưới 60 phút) ca sáng hôm sau.
   - Ca thiếu lượt kết thúc vẫn tính công nhưng được đánh dấu **Thiếu giờ ra** ở Bảng chấm công và Bảng lương để quản trị viên xem lại.

---

## Phần 5: Kịch Bản Demo Chi Tiết 5 Luồng Trước Giảng Viên

> **Mẹo chuẩn bị 1 phút trước giờ bảo vệ**: Nếu bạn bảo vệ đồ án vào khung giờ ngoài ca hành chính (ví dụ 10:30 hoặc 15:30), hãy mở mục **Ca làm việc & lịch** tạo thêm 1 **Ca Demo** có giờ bắt đầu = `(giờ hiện tại + 2 phút)`, giờ kết thúc = `(giờ hiện tại + 15 phút)`, rồi gán cho nhân viên demo để thử được cả `Đúng giờ`, `Khoá 20p`, `Chưa hết ca` và `Chấm ra` ngay tại buổi bảo vệ!

### Luồng 1: Thiết lập Ca đêm, Đa ca & Ràng buộc cách nhau 3 tiếng
1. Vào **Ca làm việc & lịch** → kiểm tra sẵn **Ca đêm (`22:00 – 06:00`)** có nhãn **Qua đêm**, bấm `+ Ca` tạo thử một ca qua đêm khác hoặc **Ca Demo**.
2. Vào **Quản lý nhân viên** → bấm **Sửa** 1 nhân viên (VD `NV001`):
   - **Thử lỗi ràng buộc**: Tích chọn cùng lúc **Ca sáng (`06:00–14:00`)** và **Ca chiều (`14:00–22:00`)** → bấm **Lưu** → Hệ thống báo lỗi chặn rõ *"Hai ca phải cách nhau tối thiểu 3 tiếng"*.
   - **Chọn hợp lệ**: Bỏ tích, chỉ chọn **Ca Demo** (hoặc 2 ca cách nhau ≥ 3 tiếng) → bấm **Lưu** thành công.
   - Gắn thẻ RFID (VD `01:02:03:04`), đặt PIN (`1234`) và bấm **Khuôn mặt** → **Quét mặt** cho nhân viên đó: nhìn thẳng rồi quay nhẹ đầu theo hướng dẫn. Nên quét 2–3 lần. Khi thêm nhân viên mới, cửa sổ này tự mở.
   - Cũng trong cửa sổ **Khuôn mặt** (Website và Desktop): xem các ảnh đã đăng ký và xoá từng ảnh. Mẫu đăng ký từ bản cũ không lưu ảnh nên hiện *Không có ảnh*; muốn có ảnh thì xoá rồi quét lại.
   - Mỗi gương mặt chỉ thuộc một nhân viên. Đăng ký trùng sẽ bị từ chối và báo gương mặt đang thuộc ai. Nếu dữ liệu cũ đã trùng, trang Nhân viên hiện danh sách; các nhân viên đó chưa chấm công bằng khuôn mặt được cho tới khi xoá ảnh mặt của người bị đăng ký nhầm.

### Luồng 2: Chấm công Khuôn mặt, Anti-Spoofing 2 lớp & Đồng bộ Wokwi
1. Chuyển qua tab **Chấm công Kiosk** (đảm bảo công tắc **Xác thực người thật (Liveness)** đang BẬT) → bấm **Bật camera**.
2. **Thử giả mạo bằng điện thoại / ảnh in**: Đưa ảnh khuôn mặt trên màn hình điện thoại vào trước webcam:
   - Trên Web Kiosk: Khung oval chuyển **đỏ**, báo từ chối nghi vấn giả mạo / chưa đủ chuyển động 3D (`spoof_suspected` / `liveness_failed`). Thử tiếp lần 2 sẽ kích hoạt khoá tạm 5s (`cooldown_spoof`).
   - **Quan sát sang Wokwi**: Cầu nối tự động đẩy về **LCD #1 (Xanh dương)** hiện cảnh báo `CANH BAO [FACE] / NGHI ANH / MAN HINH`, **LCD #2 (Xanh lá)** tăng bộ đếm `TU CHOI`, LED đỏ sáng và còi bíp dài!
3. **Thử người thật chấm công**: Đưa mặt thật vào giữa khung oval → giữ yên ở Bước 1 → xoay nhẹ đầu theo mũi tên xanh ở Bước 2:
   - **Trên Web Kiosk**: Khung chuyển **xanh lá**, hiện tên + trạng thái `VÀO — Đúng giờ` (hoặc `Đi muộn X phút`), sau đó đếm ngược **3 giây** cho lượt tiếp theo.
   - **Quan sát sang Wokwi**: **LCD #1** hiển thị tức thì `OK <MãNV> [FACE]`, tên ca, `VAO HH:MM Dung gio`, `Mo cua 5s - Moi vao`; **LCD #2** tăng `OK:+1`, `NGUON:FACE`, `CUA:MO`; **Relay bật & LED xanh lá sáng 5 giây**!
4. **Thử chống chấm nhầm trong 20 phút**: Để **Tự động**, Kiosk quét lại mặt bạn sau 3 giây. Trong 20 giây đầu màn hình vẫn giữ thông báo đã ghi công, sau đó hệ thống báo *"Đã chấm vào ca — bỏ qua quét lặp 20 phút"*, **LCD #1** hiện `DA CHAM VAO CA / Khoa trung ...p`, **không tạo bản ghi `OUT` nhầm** trong Bảng chấm công.

### Luồng mở cửa từ xa bằng Desktop
1. Server, cầu nối và Wokwi đang chạy. Mở Desktop, đăng nhập quản trị, vào **Thiết bị & Wokwi**; `station-01` phải hiện *Đang kết nối* (chậm nhất 15 giây).
2. Bấm **Mở cửa** ở dòng `station-01`, ghi lý do (nếu cần) → **Mở cửa**. Trang Web cũng có nút này.
3. **Quan sát sang Wokwi**: LCD #1 hiện `MO CUA TU XA`, relay bật 5 giây. Desktop báo *đã mở cửa*, mục *Ra vào & RFID* có dòng `REMOTE`.

### Luồng 3: Quẹt thẻ RFID, Ngoài giờ ca & Bảo mật cửa trên Wokwi
1. **Ngoài giờ ca**: Chuẩn bị 1 nhân viên (VD `NV002`, thẻ `11:22:33:44`) đang gắn ca không nằm trong giờ hiện tại. Trên Wokwi bấm **`D`** tới thẻ `11:22:33:44`:
   - **LCD #1** báo `NV002 [RFID] / NGOAI GIO CA / Khong cham duoc`, còi báo lỗi, cửa **KHÔNG** mở.
2. **Thẻ hợp lệ trong ca**: Dùng thẻ nhân viên đang trong ca → **LCD #1** báo `Xin chao NV...` + `VAO HH:MM` + số ngày phép, **Relay mở cửa 5s**.
3. **Thẻ lạ không hợp lệ**: Quẹt thẻ `AA:BB:CC:DD` → **LCD #1** báo `THE KHONG HOP LE`, **LCD #2** tăng `TU CHOI`. Quẹt sai 3 lần liên tiếp phát cảnh báo `access_alert`.
4. **Cảnh báo cạy cửa**: Đảm bảo `CUA:DONG`, gạt công tắc `door1` sang mở → **LCD #1** chớp `! CANH BAO AN NINH !`, còi hú 3 hồi, LED đỏ nháy và mục **Kiểm soát ra vào** trên Web ghi nhận dòng **`Cửa bị cạy` (`FORCED`)**.

### Luồng 4: Bảng chấm công tự ghi Vắng không phép & Nghỉ có phép thủ công
1. Mở mục **Bảng chấm công & Nghỉ có phép**, bấm **Tháng này** (hoặc **7 ngày qua**):
   - Chỉ cho giảng viên thấy cột **Ca làm** và các dòng tự động gắn badge đỏ **`Vắng không phép` (`ABSENT`)** ở những ca đã qua mà nhân viên không chấm công.
   - Lọc nhanh theo trạng thái **Vắng không phép**, tìm theo tên/mã hoặc phòng ban.
2. Bấm **`+ Ghi nhận nghỉ có phép`**: Chọn nhân viên vừa vắng + ngày tương ứng + lý do → bấm **Lưu** → dòng `ABSENT` chuyển sang **`Nghỉ có phép`** (`LEAVE`) màu xanh dương và số ngày nghỉ phép năm được đồng bộ trong **Thống kê công tháng**.
3. Bấm **Xuất CSV** để tải đúng các dòng đang lọc về máy.

### Luồng vai trò: nhân viên xin nghỉ, trưởng phòng duyệt
1. Mở App (hoặc `http://127.0.0.1:8000/m/`), đăng nhập `NV003` / `123456` → **Xin nghỉ** → gửi đơn.
2. Đăng xuất, đăng nhập `NV001` / `123456` (trưởng phòng Kỹ thuật) → **Duyệt nghỉ** → **Duyệt**.
3. Đăng nhập lại `NV003`: đơn thành **Đã duyệt**, **Lịch ca** hiện ngày nghỉ.

Bảng quyền và sơ đồ đầy đủ: [`docs/12-quan-ly-nhan-vien/05-vai-tro-va-luong.md`](docs/12-quan-ly-nhan-vien/05-vai-tro-va-luong.md).

### Luồng 5: Giao diện Sáng/Tối & Quản lý tài khoản Quản trị viên
1. Bấm nút **Chế độ Tối / Chế độ Sáng** trên thanh Topbar để trình diễn giao diện thích ứng mượt mà.
2. Vào mục **Quản trị viên** → tạo thử một tài khoản quản trị mới, khoá/mở lại và kiểm tra lớp bảo vệ không cho tự xoá chính tài khoản đang đăng nhập.
