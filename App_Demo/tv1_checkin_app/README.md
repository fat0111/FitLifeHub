# Module 1: Check-in/Check-out & Báo cáo Tỷ lệ lấp đầy (`tv1_checkin_app`)

Ứng dụng minh họa cho Phân hệ Thành viên 1 (TV1) trong hệ thống **FitLife Hub**:

- **Tab 1 — Kiosk Check-in / Check-out (`tab1_checkin.py`):**
  - Gọi `dbo.sp_XuLyCheckIn` và `dbo.sp_XuLyCheckOut`.
  - Hiển thị trạng thái **Mở cửa (Xanh = Hợp lệ)** hoặc **Từ chối (Đỏ + Lý do chi tiết RBTV99, RBTV20, RBTV71–72)**.
  - Tách bạch rõ **SQL Execution Time (SP)** (từ `SYSUTCDATETIME()` bên trong Stored Procedure), **Client Round-trip Time**, và đánh giá SLA `< 50ms` (chỉ báo ĐẠT khi SQL thực sự `< 50ms`, không hiển thị ĐẠT giả khi lỗi).
- **Tab 2 — Lưu lượng & Tỷ lệ lấp đầy (`tab2_occupancy.py`):**
  - Gọi `dbo.sp_TraCuuCheckInTrongNgay` (KB02) và `dbo.sp_ThongKeTyLeLapDay` (KB03).
  - Hiển thị biểu đồ cột công suất lượt/ca và bảng 3 chỉ số (**Tỷ trọng %**, **CS lượt/ca %**, **Hiện diện TB %**) theo 4 khung giờ (Sáng, Trưa/Chiều, Cao điểm, Tối) cùng danh sách hội viên check-in hợp lệ trong ngày.

## Cách chạy

```powershell
# Chạy với database thử nghiệm FitLifeHub_Dev (hoặc mặc định FitLifeHub)
$env:FITLIFE_DB = "FitLifeHub_Dev"
python App_Demo\tv1_checkin_app\main.py
```

## Chạy kiểm thử

```powershell
# 1. Unit tests độc lập với mock SQL client (18 tests)
pytest App_Demo\tv1_checkin_app\tests\test_tv1_app.py -v

# 2. Toàn bộ suite bao gồm Integration & Race Condition test thật trên FitLifeHub_Dev (20 tests)
$env:FITLIFE_RUN_INTEGRATION = "1"
$env:FITLIFE_DB = "FitLifeHub_Dev"
pytest App_Demo\tv1_checkin_app\tests -v
```

> Lưu ý: `db.py` ưu tiên dùng `pyodbc` nếu đã cài đặt; khi chưa cài `pyodbc`, module tự động chạy qua kênh tiến trình bền vững `_PersistentDotNetWorker` sử dụng `.NET System.Data.SqlClient` tích hợp sẵn trên Windows để giữ kết nối ấm (round-trip trung bình chỉ ~1,7–3,6 ms).
