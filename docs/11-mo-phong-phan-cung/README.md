# 11. Mô phỏng phần cứng

Có hai mức mô phỏng, bổ sung cho nhau:

| | **A. Bo mạch ảo trên web** | **B. Mạch Wokwi** |
|---|---|---|
| Ở đâu | `http://127.0.0.1:8000/web/sim/` (`open_board_sim.bat`) | wokwi.com (trình duyệt) hoặc Wokwi for VS Code |
| Cần Internet | **Không** (chạy cùng server) | Có (Wokwi + MQTT broker công cộng) |
| Mô phỏng | Hành vi firmware (máy trạng thái, chống dội, gửi lại, cờ, LED/còi), sơ đồ mạch tương tác | **Chạy firmware C++ thật** trên CPU ESP32 ảo, GPIO, PIR, nút, LED, còi, WiFi |
| Camera | Webcam máy tính | Webcam máy tính (qua bridge) hoặc ảnh mẫu nhúng trong firmware |
| PIR | Bấm vào cảm biến, hoặc tự phát hiện chuyển động từ webcam | Bấm cảm biến → "Simulate Motion" |
| Dùng khi | Demo bảo vệ, không phụ thuộc mạng | Chứng minh firmware nhúng chạy được, trình bày sơ đồ nối dây |

---

## 11.1. Tài liệu mô tả
**Mục đích:** kiểm thử và trình diễn thiết bị chấm công khi chưa có (hoặc không mang theo) mạch ESP32-CAM thật.

| Mã | Chức năng | Bo ảo | Wokwi |
|---|---|---|---|
| SIM-01 | Cấp/ngắt nguồn, chuỗi khởi động in ra Serial (camera → WiFi → NTP → sẵn sàng) | ✔ | ✔ |
| SIM-02 | Kích hoạt bằng PIR (GPIO13) và nút nhấn (GPIO14), chống dội 2,5 s | ✔ | ✔ |
| SIM-03 | Đóng gói header att_codec 16 byte, hiện từng trường (magic, flags, CRC…) | ✔ (bảng soi gói tin) | ✔ (Serial) |
| SIM-04 | Gửi ảnh, nhận kết quả, LED xanh/đỏ/vàng + còi đúng như firmware | ✔ | ✔ |
| SIM-05 | Thiếu sáng → bật flash GPIO4 + cờ LOW_LIGHT | ✔ | (flash nháy khi chụp) |
| SIM-06 | Mất mạng → thử lại 3 lần với cờ RETRY; lỗi 4xx không gửi lại | ✔ | hết giờ chờ → LED đỏ |
| SIM-07 | Nhận diện khuôn mặt thật qua webcam máy tính | ✔ | ✔ (bridge) |
| SIM-08 | Không đưa ảnh khuôn mặt lên Internet | ✔ (offline) | ✔ (chỉ gửi tín hiệu kích hoạt + kết quả gồm led/trạng thái/mã NV) |

## 11.2. Tài liệu thiết kế

### A. Bo mạch ảo
```mermaid
flowchart LR
  UI[sim/index.html<br/>SVG mạch + Serial + soi gói tin] --> JS[sim.js]
  JS --> DEV[devicesim.js<br/>VirtualDevice = mô hình firmware]
  DEV --> CODEC[attcodec.js<br/>port của att_codec]
  JS -->|getUserMedia| CAM[Webcam = OV2640]
  JS -->|motionRatio| PIR[PIR ảo]
  DEV -->|POST /api/devices/esp32cam-sim/frame<br/>X-FA-Packet, X-Api-Key| S[Server]
```
- `VirtualDevice` **không đụng DOM**; mọi phần cứng (camera, mạng, LED, còi, đồng hồ, sleep) được tiêm vào. Nhờ vậy unit test được bằng Node với đồng hồ giả và mạng giả.
- `attcodec.js` cho kết quả **trùng từng byte** với mã máy `libattcodec` (test so với 3 vector sinh từ DLL/SO).
- PIR ảo: so 2 khung xám 32×24 liên tiếp; nếu hơn 8% điểm ảnh đổi quá 25 mức xám thì coi là có chuyển động.

### B. Wokwi (trạm All-in-One)
```mermaid
flowchart LR
  W[ESP32 ảo trên Wokwi<br/>firmware/station] -- MQTT --> BR[(broker.hivemq.com)]
  BR -- MQTT --> BRG[scripts/wokwi_bridge.py<br/>trên máy bạn]
  BRG -->|webcam| CAM[Webcam]
  BRG -->|HTTP| S[Server :8000]
  BRG -- "kết quả, lệnh mở cửa" --> BR --> W
```
- Vì sao cần bridge: Wokwi miễn phí không gọi được localhost, nên dùng MQTT broker công cộng làm trung gian.
- Topic gốc `faceattend/<TOPIC_ID>/`, trạm gửi: `trigger`, `status`, `station/<trạm>/scan`, `station/<trạm>/door`, `station/<trạm>/ack`; trạm nhận: `display`, `result`, `station/<trạm>/reply`, `station/<trạm>/cmd`.
- **Đổi `TOPIC_ID` thành chuỗi riêng của nhóm**: broker là công cộng, ai biết chuỗi này cũng gửi được lệnh mở cửa.
- Mất broker thì trạm thử nối lại mỗi 5 giây và gửi lại trạng thái cửa sau khi nối được.

| Linh kiện Wokwi | id | Nối tới ESP32 |
|---|---|---|
| LCD 20×4 I2C (0x27, 0x26) | lcdMain, lcdStatus | SDA→21, SCL→22 |
| Đầu đọc thẻ MFRC522 | rfid1 | SDA→5, SCK→18, MOSI→23, MISO→19, RST→3V3, nguồn 3.3V |
| Bàn phím 4×4 | keypad1 | R1–R4→13, 14, 27, 26; C1–C4→25, 33, 32, 15 |
| Cảm biến chuyển động PIR | pir1 | OUT→35 |
| Công tắc cửa | door1 | 2→34, 1→GND, 3→3V3 |
| Rơ-le khoá cửa + LED "KHOA MO" | relay1, ledLock | IN→16 |
| Cánh cửa (servo) | doorServo | PWM→4, V+→5V, GND |
| Còi | bz1 | 2→17 |
| LED báo động, LED flash (220 Ω) | ledAlarm, ledFlash | 2, 12 |

Cánh cửa: tay servo màu cam nằm dọc thân servo khi đóng (90°), chìa ra ngoài khi mở (0°). Cửa mở khi rơ-le mở khoá, hoặc khi gạt công tắc cửa (giả lập cạy cửa). Chân RST của MFRC522 nối 3V3 để nhường GPIO4 cho servo; thư viện khởi động lại đầu đọc bằng lệnh phần mềm.

## 11.3. Tài liệu triển khai

### A. Bo mạch ảo
1. `run_server.bat`
2. Mở `http://127.0.0.1:8000/web/sim/`, hoặc bấm *Bo mạch ảo (mô phỏng)* ở thanh bên của Web quản trị, hoặc chạy `open_board_sim.bat`.
3. Bấm **Cấp nguồn 5V** → cho phép dùng camera → bấm vào **PIR** hoặc **nút đỏ** (phím `b`), hoặc chỉ cần đi vào khung hình khi bật *PIR tự động*.
4. Muốn ra LED xanh: đăng ký khuôn mặt trước (Desktop hoặc Web → Nhân viên → Khuôn mặt).

### B. Wokwi (trình duyệt)
1. Vào https://wokwi.com → *New Project* → **ESP32**.
2. Chép nội dung 3 tệp trong `hardware/wokwi/` vào các tab cùng tên: `sketch.ino`, `diagram.json`, `libraries.txt`.
3. Sửa `TOPIC_ID` thành chuỗi riêng của nhóm.
4. Trên máy bạn: chạy `run_server.bat`, sửa `--topic` trong `run_wokwi_bridge.bat` cho giống bước 3 rồi chạy nó.
5. Bấm ▶. Thử: phím `D` (thẻ mẫu), phím `C` hoặc PIR (camera), phím `B` (vào ca / kết thúc ca), gạt công tắc cửa, và nút mở cửa từ xa trên Desktop.

### B'. Wokwi trong VS Code (tuỳ chọn)
Cài extension *Wokwi Simulator*, biên dịch bằng Arduino CLI/PlatformIO, thêm `wokwi.toml` trỏ tới file `.bin`/`.elf` đã build, rồi *F1 → Wokwi: Start Simulator*.

## 11.4. Tài liệu kiểm thử

### Unit test tự động
| ID | File | Nội dung | Kết quả |
|---|---|---|---|
| SIM-U01..04 | `web/tests/attcodec.test.js` | CRC chuẩn; `packHeader` trùng byte với mã máy (3 vector); unpack + 4 mã lỗi; hex/describe | Đạt |
| SIM-U05..11 | `web/tests/devicesim.test.js` | Boot; nhận diện thành công (header hợp lệ, LED xanh, bíp 120 ms); chống dội 2,5 s; mất mạng → 3 lần, cờ RETRY, LED đỏ; 4xx không gửi lại; thiếu sáng → flash + LOW_LIGHT + LED vàng; motionRatio/meanBrightness | Đạt |
| SIM-U12 | `firmware/tests/test_wokwi.py::test_sketch_pins_match_real_firmware` | Chân sketch Wokwi = chân firmware thật | Đạt |
| SIM-U13 | `…::test_diagram_wiring_matches_sketch` | diagram.json nối đúng chân khai báo trong sketch, không dây treo | Đạt |
| SIM-U14 | `…::test_sample_jpeg_is_valid_and_fits_mqtt_buffer` | Ảnh mẫu là JPEG hợp lệ, vừa bộ đệm | Đạt |
| SIM-U15..18 | `…::test_trigger_*`, `test_frame_*`, `test_bad_packets_*`, `test_server_error_*` | Bridge đóng gói lại header đúng, không lộ họ tên, chuyển tiếp nguyên gói, xử lý gói hỏng / không có camera / lỗi server | Đạt |

### Kiểm thử tích hợp
- **Bo mạch ảo + server thật** (Playwright, camera giả của Chromium): cấp nguồn → bấm nút → Serial in `[200] {"led":"yellow","status":"no_face",…}`, bảng gói tin hiển thị đủ 7 trường, không có lỗi JS. Ảnh: `docs/images/sim_board.png`.
- **Bridge + broker MQTT thật (amqtt) + server thật**: một "thiết bị Wokwi giả" publish `frame` (ảnh mẫu) và `trigger`. Kết quả nhận về là `{"led":"yellow","status":"no_face"}` và `{"led":"red","status":"NO_CAMERA"}` (chạy với `--no-webcam`).

### Kiểm thử thủ công
| ID | Bước | Mong đợi |
|---|---|---|
| SIM-M01 | Bo ảo: cấp nguồn, đứng trước webcam (đã đăng ký mặt) | LED xanh sáng + bíp, kết quả "Tên – Vào: đúng giờ/đi muộn" |
| SIM-M02 | Bo ảo: tắt server rồi bấm nút | Serial "HTTP lỗi 0" ×3, LED đỏ |
| SIM-M03 | Bo ảo: đổi API key sai | Serial "HTTP lỗi 401" ×1 (không gửi lại), LED đỏ |
| SIM-M04 | Wokwi: chạy mô phỏng | Serial in "WiFi Wokwi-GUEST… OK", "MQTT broker.hivemq.com … OK" |
| SIM-M05 | Wokwi + bridge: Simulate Motion, công tắc trái | Bridge in "[trigger] … chụp webcam"; Wokwi nhận kết quả, LED tương ứng |
| SIM-M06 | Wokwi: công tắc phải, bấm nút | LED vàng (ảnh mẫu không có mặt) |
| SIM-M07 | Wokwi chạy, bridge tắt | Sau 8 s: "Hết thời gian chờ kết quả", LED đỏ |

### Biên bản chạy trên wokwi.com (27/12/2026, mạch hai LCD)
Chạy bản trước khi thêm cánh cửa, chỉ đổi `TOPIC_ID` sang chuỗi thử. **Phản hồi của server được gửi giả lập qua MQTT**, chưa chạy cùng server, bridge và webcam thật.

| Thao tác | Kết quả trên mạch |
|---|---|
| Khởi động | `WiFi OK`, `MQTT OK`, hai LCD hiện đúng |
| Phím B | Đổi sang "VAO CA"; sau lượt được chấp nhận tự về "TU DONG" |
| Phím D và chạm thẻ xanh vào MFRC522 | Gửi đúng mã thẻ `01:02:03:04` |
| Server cho mở (5 s) | Rơ-le và LED "KHOA MO" bật, tự tắt sau khoảng 5 s mô phỏng |
| Nhập PIN 1234 rồi # | PIN hiện dấu `*`, gửi kèm mã thẻ |
| Phím C, cảm biến PIR | LED flash sáng, gói 16 byte đúng CRC |
| Nhận ra mặt nhưng `unlock_ms = 0` | "KHONG MO CUA", rơ-le không bật |
| Khuôn mặt hợp lệ | Hiện kết quả, rơ-le bật |
| Lệnh mở cửa từ xa | "MO CUA TU XA", rơ-le bật, trạm gửi `ack` |
| Lệnh gửi cho trạm khác | Bị bỏ qua |
| Gạt công tắc cửa, server báo động | "CANH BAO AN NINH", LED đỏ và còi |
| Phím A | Đổi trạm (đã bỏ từ 28/12/2026, mạch chỉ còn cửa chính) |

Khi bàn phím không nhận phím, hãy giữ chuột lâu hơn hoặc bấm lại. Chưa thử tình huống mất broker rồi nối lại.

Ảnh của lần chạy này (mạch chưa có cánh cửa):

![Mở cửa từ xa](../images/wokwi_mo_cua_tu_xa.png)
![Khuôn mặt hợp lệ, mở cửa](../images/wokwi_khuon_mat_mo_cua.png)

### Biên bản chạy cánh cửa (28/12/2026)
Phản hồi của server vẫn được gửi giả lập qua MQTT.

| Thao tác | Kết quả trên mạch | Bản đã chạy |
|---|---|---|
| Khởi động | Cánh cửa đóng, WiFi và MQTT nối được | Bản hiện tại |
| Phím D (thẻ mẫu), server cho mở 5 s | Rơ-le bật, cánh cửa mở rồi tự đóng | Bản hiện tại |
| Gạt công tắc cửa, server báo động | Cánh cửa mở, LCD "CANH BAO AN NINH", LED đỏ và còi | Bản hiện tại |
| Gạt công tắc về | Cánh cửa đóng | Bản hiện tại |
| Chạm thẻ vào MFRC522 (RST nối 3V3) | Đọc đúng mã thẻ `01:02:03:04` | Bản thử đầu, khác góc và màu tay servo |
| Lệnh mở cửa từ xa | Cánh cửa mở rồi tự đóng | Bản thử thứ hai, khác góc và màu tay servo |

![Thẻ hợp lệ, cánh cửa mở](../images/wokwi_canh_cua_mo.png)
![Cạy cửa, báo động](../images/wokwi_bao_dong_cua.png)

### Biên bản chạy bản chỉ còn cửa chính (28/12/2026)
Chạy bản hiện tại trên wokwi.com, chỉ đổi `TOPIC_ID` và mã kết nối MQTT sang chuỗi thử. Phản hồi của server được gửi giả lập.

| Thao tác | Kết quả trên mạch |
|---|---|
| Khởi động | Biên dịch được, `WiFi OK`, `MQTT OK`, LCD hiện `TRAM: station-01` |
| Phím A | Không có tác dụng, vẫn là `station-01` |
| Phím D (thẻ mẫu), server cho mở | Gửi mã thẻ từ `station-01`, cánh cửa mở rồi tự đóng |
| Lệnh mở cửa gửi cho `station-02` | Bị bỏ qua |
| Lệnh mở cửa từ xa cho `station-01` | LCD `MO CUA TU XA`, cánh cửa mở rồi tự đóng |

> Các mã SIM-U12..U18, SIM-M05..M07 ở trên mô tả mạch cũ `firmware/wokwi/`, không còn trong mã nguồn. Kết quả biên dịch: xem [mục 8](../08-firmware-esp32cam/README.md).
