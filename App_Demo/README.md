# App Demo - Hệ thống Quản lý Phòng tập FitLife Hub

Thư mục này chứa mã nguồn và tài liệu hướng dẫn cho ứng dụng minh họa (Demo Application) của hệ thống **FitLife Hub** phục vụ đánh giá đồ án môn **Cơ sở dữ liệu nâng cao (CSC12002)**.

---


## 1. Kiến trúc tổng thể hệ thống

Ứng dụng được xây dựng theo kiến trúc phân tầng (**N-tier Architecture**), trong đó toàn bộ nghiệp vụ, ràng buộc toàn vẹn và kiểm soát đồng thời được cài đặt trực tiếp tại tầng CSDL (**Microsoft SQL Server**):

```mermaid
flowchart TD
    subgraph UI["1. Presentation Layer (Tầng Giao Diện - 1 Ứng Dụng Hợp Nhất 8 Tabs)"]
        direction LR
        subgraph M1["Phân hệ TV1"]
            T1["Tab 1: Kiosk Check-in/Out<br/>(Đo độ trễ < 50ms)"]
            T2["Tab 2: Tỷ lệ Lấp đầy<br/>(Thống kê theo khung giờ)"]
        end
        subgraph M2["Phân hệ TV2"]
            T3["Tab 3: Đặt lịch PT<br/>(Demo Overbooking 2 luồng)"]
            T4["Tab 4: Điều chuyển NS<br/>(Tính hoa hồng PT lịch sử)"]
        end
        subgraph M3["Phân hệ TV3"]
            T5["Tab 5: Quầy POS Thu ngân<br/>(Tích điểm, thăng hạng O(1))"]
            T6["Tab 6: Báo cáo Doanh thu<br/>(Top dịch vụ bán chạy)"]
        end
        subgraph M4["Phân hệ TV4"]
            T7["Tab 7: Quản lý Tồn kho<br/>(Cảnh báo dưới định mức)"]
            T8["Tab 8: Dashboard Giám đốc<br/>(CSKH sắp hết hạn)"]
        end
    end

    subgraph DAL["2. Data Access Layer (Tầng Truy Cập Dữ Liệu)"]
        CONN["Kết nối CSDL (SqlClient / pyodbc / ADO.NET)<br/>Server=localhost; Database=FitLifeHub; Trusted_Connection=True;"]
    end

    subgraph DB["3. Database Layer (Microsoft SQL Server - FitLifeHub)"]
        direction TB
        SCHEMA["20 Bảng Quan hệ & 63 Ràng buộc Toàn vẹn Tĩnh"]
        LOGIC["Stored Procedures Nghiệp vụ & Functions Tra cứu"]
        TRIGGERS["AFTER Triggers (Loyalty O(1), Trừ kho, Trừ buổi PT)"]
        PARTITION["Partition Scheme: CHECK_IN (tháng), HOA_DON (quý)"]
        INDEXES["Covering Indexes & Concurrency Control (SERIALIZABLE + UPDLOCK)"]
    end

    UI --> DAL
    DAL --> DB
```

---

## 2. Phân chia 4 Module & 8 Tab chức năng theo thành viên

Hệ thống được chia thành 4 module độc lập, mỗi thành viên chịu trách nhiệm cài đặt và demo module tương ứng với vấn đề nghiệp vụ mình phụ trách:

### Module 1: Check-in & Báo cáo Lấp đầy (`tabs/tab1_checkin.py`, `tabs/tab2_occupancy.py`)
* **Thành viên phụ trách:**
* **Giao diện chức năng:**
  1. **Tab 1: Màn hình Cổng kiểm soát (Kiosk Check-in):**
     * Nhập/quét Mã hội viên (`MaHV`) và Mã chi nhánh (`MaCN`).
     * Gọi Stored Procedure `dbo.sp_XuLyCheckIn` hoặc `dbo.sp_XuLyCheckOut`.
     * Hiển thị thời gian phản hồi thực tế (Latency đo bằng mili-giây) chứng minh mục tiêu **< 50ms**.
     * Hiển thị thông báo trạng thái: `Hợp lệ` (mở cửa) hoặc `Từ chối` (kèm lý do: hết hạn gói, gói không đúng chi nhánh, hết buổi tập).
  2. **Tab 2: Màn hình Báo cáo Lấp đầy (Occupancy Dashboard):**
     * Chọn Chi nhánh và Khoảng ngày cần thống kê.
     * Gọi Stored Procedure `dbo.sp_ThongKeTyLeLapDay`.
     * Hiển thị biểu đồ/bảng số lượt check-in theo từng khung giờ (Sáng, Trưa, Cao điểm, Tối) và tính % lấp đầy phòng tập.

---

### Module 2: Quản lý Lịch hẹn PT & Điều chuyển Nhân sự (`tabs/tab3_pt_booking.py`, `tabs/tab4_hr_commission.py`)
* **Thành viên phụ trách:**
* **Giao diện chức năng:**
  1. **Tab 3: Màn hình Đặt lịch Huấn luyện viên (PT Booking):**
     * Chọn Hội viên (`MaHV`), Huấn luyện viên (`MaNV`), Gói PT (`MaDK`), Thời gian bắt đầu và Thời gian kết thúc.
     * Gọi Stored Procedure `dbo.sp_DatLichPT`.
     * Nút **Demo Concurrent Booking (Mô phỏng Overbooking):** Kích hoạt 2 luồng (threads) đồng thời gửi yêu cầu đặt lịch cùng một HLV tại cùng khung giờ.
     * Kết quả hiển thị: Luồng 1 thành công (COMMIT), Luồng 2 bị chặn/từ chối do xung đột (ROLLBACK theo RBTV07/RBTV08).
     * Nút **Xác nhận hoàn thành buổi tập:** Gọi `dbo.sp_HoanThanhBuoiPT` để kích hoạt Trigger tự động trừ `SoBuoiConLai` trên `DANG_KY_GOI`.
  2. **Tab 4: Màn hình Điều chuyển Nhân sự & Tính hoa hồng:**
     * Form điều chuyển: Chọn Nhân viên (`MaNV`), Chi nhánh mới (`MaCNMoi`), Chức vụ mới, Lương mới và Ngày chuyển -> Gọi `dbo.sp_DieuChuyenNhanSu`.
     * Tra cứu & Tính hoa hồng: Chọn Huấn luyện viên và Tháng/Năm -> Gọi `dbo.sp_TinhLuongHoaHongPT` để phân bổ hoa hồng đúng chi nhánh tại thời điểm dạy.

---

### Module 3: Quản lý Hội viên, Tích điểm & Hóa đơn (`tabs/tab5_pos_loyalty.py`, `tabs/tab6_revenue_report.py`)
* **Thành viên phụ trách:**
* **Giao diện chức năng:**
  1. **Tab 5: Quầy Thu Ngân & Thanh toán O(1) (POS Checkout):**
     * Chọn Hội viên, hiển thị sẵn Hạng hiện tại (`MaHang`), Điểm tích lũy (`DiemTichLuy`), Tổng chi tiêu năm (`TongChiTieuNam`).
     * Thêm Gói dịch vụ hoặc Sản phẩm bán lẻ vào giỏ hàng -> Gọi `dbo.sp_TaoHoaDon`.
     * Xác nhận thanh toán -> Gọi `dbo.sp_ThanhToanHoaDon` (Tiền mặt / VNPay / Thẻ).
     * Khi cập nhật `TrangThaiTT = N'Thành công'`, Trigger `trg_CapNhatThanhToan_Va_Loyalty` tự động kích hoạt:
       * Tích lũy điểm (1 điểm / 100.000 VNĐ).
       * Tăng tổng chi tiêu năm.
       * Cập nhật hạng thành viên tức thời theo độ phức tạp **$O(1)$** (nhảy hạng Silver -> Gold -> Platinum trực tiếp trên màn hình).
  2. **Tab 6: Báo cáo Doanh thu & Top Dịch vụ:**
     * Bộ lọc Chi nhánh và Khoảng thời gian -> Gọi `dbo.sp_BaoCaoDoanhThu` hiển thị biểu đồ doanh thu theo Ngày/Tháng/Quý.
     * Thống kê Top N gói dịch vụ/sản phẩm có doanh thu cao nhất 6 tháng gần nhất -> Gọi `dbo.sp_TopGoiDichVuBanChay`.

---

### Module 4: Quản lý Tồn kho & Thống kê Doanh thu (`tabs/tab7_inventory.py`, `tabs/tab8_director_cskh.py`)
* **Thành viên phụ trách:**
* **Giao diện chức năng:**
  1. **Tab 7: Màn hình Quản lý Tồn kho (Inventory Management):**
     * Xem danh sách tồn kho từng sản phẩm theo từng chi nhánh (`TON_KHO`).
     * Tự động tô đỏ (cảnh báo) các sản phẩm có `SoLuongTon <= MucTonToiThieu` -> Gọi `dbo.sp_BaoCaoTonKho`.
     * Chức năng **Giao dịch kho:** Thực hiện Nhập hàng hoặc Điều chỉnh -> Gọi `dbo.sp_GiaoDichKho` (Trigger `trg_CapNhatTonKho` tự động cập nhật tồn kho an toàn, không âm).
  2. **Tab 8: Dashboard Giám đốc & CSKH:**
     * Biểu đồ tỷ lệ phân bổ hạng hội viên (`Silver` / `Gold` / `Platinum`) trên toàn hệ thống -> Gọi `dbo.sp_ThongKePhanBoHangHoiVien`.
     * Danh sách hội viên sắp hết hạn gói tập trong N ngày tới hoặc không đi tập trong 30 ngày qua để CSKH liên hệ -> Gọi `dbo.sp_ThongKeHoiVienSapHetHan`.

---

## 3. Hướng dẫn thiết lập & Chạy ứng dụng

### Yêu cầu môi trường
* Hệ điều hành: Windows 10/11
* Hệ quản trị CSDL: Microsoft SQL Server 2019 trở lên (Windows Authentication) + ODBC Driver 17/18 for SQL Server
* Python 3.10+ với các thư viện trong `requirements.txt` (`streamlit`, `pyodbc`, `pandas`, `altair`)

### Cấu trúc mã nguồn Ứng dụng hợp nhất (`App_Demo/`)
```text
App_Demo/
├── app.py                   # Ứng dụng Streamlit hợp nhất 8 Tabs + Sidebar cấu hình kết nối & đo STATISTICS IO
├── db.py                    # Tầng kết nối pyodbc, gọi dbo.sp_*, parser STATISTICS IO, chạy 2 luồng Overbooking thật
├── ui_helpers.py            # Hiển thị KPI thời gian (ms), Logical Reads, đối chiếu Trước → Sau & thông báo RBTV
├── requirements.txt         # Danh sách thư viện Python cần thiết
├── tabs/
│   ├── tab1_checkin.py      # Tab 1: Kiosk Check-in/Out (<50ms) + 5 Preset Verify
│   ├── tab2_occupancy.py    # Tab 2: Tra cứu Check-in trong ngày & Báo cáo Lấp đầy theo khung giờ
│   ├── tab3_pt_booking.py   # Tab 3: Demo Overbooking 2 luồng thật + Đặt lịch & Hoàn thành PT
│   ├── tab4_hr_commission.py# Tab 4: Điều chuyển nhân sự SCD2 & Tính lương hoa hồng PT lịch sử
│   ├── tab5_pos_loyalty.py  # Tab 5: Quầy POS lập hóa đơn, thanh toán nhảy điểm/hạng O(1) & đổi điểm
│   ├── tab6_revenue_report.py # Tab 6: Báo cáo Doanh thu theo kỳ/chi nhánh & Top Gói/SP bán chạy
│   ├── tab7_inventory.py    # Tab 7: Quản lý Tồn kho, cảnh báo đỏ dưới định mức & giao dịch kho
│   └── tab8_director_cskh.py# Tab 8: Dashboard Giám đốc (Phân bổ Hạng HV) & Danh sách CSKH xuất CSV
```

### Các bước khởi chạy
1. **Khởi tạo CSDL:** Mở SQL Server Management Studio (SSMS), chạy tuần tự các script trong `Database_Scripts/` từ `01_Create_Schema.sql` đến `08_Kho_Va_ThongKe.sql`.
2. **Cài đặt thư viện Python:**
   ```powershell
   cd d:\FitLifeHub\App_Demo
   pip install -r requirements.txt
   ```
3. **Khởi chạy Ứng dụng Demo 8 Tabs:**
   ```powershell
   streamlit run d:\FitLifeHub\App_Demo\app.py
   ```
4. Mở trình duyệt tại `http://localhost:8501`. Mặc định ứng dụng kết nối Windows Authentication tới `Server=localhost; Database=FitLifeHub;` (có thể đổi trực tiếp ở thanh Sidebar bên trái và bật/tắt chế độ đo **Logical Reads**).
