# Phần 12 – Quản lý nhân viên · 5. Vai trò và luồng quản lý nhân viên

## Ai làm được gì
| Việc | Quản trị viên | Trưởng phòng | Nhân viên |
|---|---|---|---|
| Đăng nhập ở đâu | Website, Desktop, App | App | App |
| Thêm, sửa, xoá nhân viên, gán vai trò | Có | | |
| Đăng ký khuôn mặt, thẻ RFID, PIN | Có | | |
| Ca làm, sửa giờ chấm công | Có | | |
| Xem danh sách nhân viên | Cả công ty | Phòng mình | |
| Xem chấm công theo ngày | Cả công ty | Phòng mình | Của mình |
| Duyệt đơn nghỉ | Cả công ty | Phòng mình, trừ đơn của chính mình | |
| Xem lương | Cả công ty, nhập được lương | Phòng mình, chỉ xem | Phiếu của mình |
| Xin nghỉ, huỷ đơn đang chờ, xem lịch ca | | Có | Có |
| Mở cửa từ xa, xem thiết bị | Có | | |

Chấm công bằng khuôn mặt hoặc thẻ tại máy chấm công thì không cần đăng nhập.

Ví dụ:
- **Quản trị viên** `admin`: nhân viên mới vào làm thì tạo hồ sơ, chọn phòng, ca, quét khuôn mặt và nhập lương.
- **Trưởng phòng** `NV001` (Kỹ thuật): thấy NV003 đi muộn hôm nay, duyệt đơn nghỉ của NV003. Không thấy NV005 vì NV005 thuộc phòng Kế toán.
- **Nhân viên** `NV003`: đi muộn 10 phút thì tự xem được trên App nhưng không sửa được; gửi đơn xin nghỉ và theo dõi kết quả duyệt.

## Luồng từ lúc vào làm đến lúc nghỉ việc
```mermaid
flowchart TD
  A["1. Quản trị viên thêm nhân viên:<br/>phòng ban, vai trò, ca làm"] --> B["2. Quản trị viên quét khuôn mặt,<br/>gán thẻ RFID nếu có"]
  B --> C["3. Quản trị viên nhập lương"]
  C --> D["4. Nhân viên đăng nhập App,<br/>đổi mật khẩu 123456"]
  D --> E["5. Nhân viên chấm công<br/>vào ca và kết thúc ca"]
  E --> F{"Cần nghỉ?"}
  F -- Có --> G["6. Gửi đơn trên App"]
  G --> H{"7. Người gửi là<br/>trưởng phòng?"}
  H -- Không --> I["Trưởng phòng duyệt trên App"]
  H -- Phải --> J["Quản trị viên duyệt trên Website"]
  I --> E
  J --> E
  F -- Không --> K["8. Cuối tháng: quản trị viên xem bảng lương,<br/>nhân viên xem phiếu lương"]
  K --> E
  K --> L["9. Nghỉ việc: khoá tài khoản App,<br/>giữ lịch sử chấm công"]
```

| Bước | Ai | Màn hình | Kết quả |
|---|---|---|---|
| 1 | Quản trị viên | Website → Nhân viên → Thêm nhân viên | Có hồ sơ và tài khoản App (tên đăng nhập là mã nhân viên) |
| 2 | Quản trị viên | Cửa sổ quét mặt tự mở sau khi lưu | Chấm công được bằng khuôn mặt |
| 3 | Quản trị viên | Website → Bảng lương → Sửa lương, chọn tháng áp dụng | Tính được lương |
| 4 | Nhân viên | App → Tài khoản | Mật khẩu riêng |
| 5 | Nhân viên | Máy chấm công (Website Kiosk, Desktop, trạm cửa) | Bản ghi vào ca, kết thúc ca; muộn hoặc về sớm tính theo ca |
| 6 | Nhân viên, trưởng phòng | App → Xin nghỉ | Đơn ở trạng thái Chờ duyệt |
| 7 | Trưởng phòng, hoặc quản trị viên | App → Duyệt nghỉ, hoặc Website → Duyệt đơn nghỉ | Ngày nghỉ được duyệt không tính vắng; lịch ca hiện "Nghỉ" |
| 8 | Quản trị viên, nhân viên | Website → Bảng lương; App → Lương | Lương và phụ cấp theo ngày công, phép có lương, ngày lễ; trừ phút muộn |
| 9 | Quản trị viên | Website → Nhân viên → Sửa: Hợp đồng "Đã nghỉ việc", Trạng thái "Nghỉ" | Không đăng nhập, không chấm công được nữa |

Trang Nhân viên trên Website có sẵn mục "Luồng quản lý nhân viên" và ghi "Còn thiếu: …" dưới tên người chưa làm xong bước 1 đến 3.

| Màn hình | Ảnh |
|---|---|
| App · nhân viên (sáng) và trưởng phòng (tối) | ![](../images/app_vai_tro.png) |
| Website · luồng và vai trò | ![](../images/web_luong_nhan_vien.png) |

## Quy tắc
- Gán vai trò ở Website → Nhân viên → Sửa → *Vai trò trên App*. Trưởng phòng phải thuộc một phòng ban và quản lý đúng phòng ban ghi trong hồ sơ. Đổi vai trò có hiệu lực ngay.
- Một phòng có thể có nhiều trưởng phòng; họ duyệt được đơn của nhau.
- Phòng chưa có trưởng phòng thì quản trị viên duyệt đơn.
- Đơn đã duyệt hoặc từ chối thì không sửa được trên App; quản trị viên xoá ngày nghỉ ở Bảng chấm công nếu cần.
- Xoá nhân viên sẽ xoá luôn lịch sử chấm công. Người nghỉ việc nên dùng bước 9.
- Quyền được kiểm tra ở server (`role_allows`, `staff`, `dept_scope` trong `main.py`); App chỉ ẩn hiện nút.

## Demo nhanh
1. App đăng nhập `NV003` / `123456` → Xin nghỉ → gửi đơn.
2. App đăng nhập `NV001` / `123456` → Duyệt nghỉ (có số đơn chờ) → Duyệt.
3. Quay lại `NV003`: đơn thành Đã duyệt, Lịch ca hiện "Nghỉ".
4. Website → Nhân viên → sửa `NV004` thành Trưởng phòng → đăng nhập App bằng `NV004`: thấy phòng Kinh doanh.
