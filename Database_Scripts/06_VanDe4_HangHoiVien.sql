USE FitLifeHub;
GO
-- Bắt buộc cho Filtered Index: ghi vào bảng có Filtered Index và tạo thủ tục
-- gọi các bảng đó đều cần hai tùy chọn này bật (SSMS mặc định đã bật).
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

/* ============================================================================
   FILE        : 06_VanDe4_HangHoiVien.sql
   DỰ ÁN       : FitLife Hub - Quản lý chuỗi phòng tập (CSC12002)
   VẤN ĐỀ 4    : Tối ưu hóa Tích điểm Loyalty và Xét hạng Hội viên O(1)
                 bằng cơ chế Denormalization và Trigger thời gian thực
   VẤN ĐỀ 3    : (Nhánh Doanh thu) Phân vùng bảng HOA_DON theo thời gian
   PHỤ TRÁCH   : Thành viên 3

   TIẾN ĐỘ THEO LÁT:
     [a] Function + sp_TaoHoaDon / sp_ThemChiTietHoaDon / sp_ThanhToanHoaDon /
         sp_DoiDiemThuong ............................ XONG (file này)
     [b] Trigger trg_CapNhatThanhToan_Va_Loyalty .... XONG
     [c] Partition + Index 1-3 ....................... XONG
     [d] KB08: sp_BaoCaoDoanhThu, sp_TopGoiDichVuBanChay ... XONG

   Chạy SAU 01_Create_Schema.sql. Có thể chạy lại nhiều lần (CREATE OR ALTER).

   Giỏ hàng (@GioHang) là chuỗi JSON dạng mảng, mỗi phần tử là một dòng:
     [ {"MaGoi":"G01","SoLuong":1}, {"MaSP":"SP01","SoLuong":3} ]
   Mỗi dòng có đúng một trong hai khóa MaGoi hoặc MaSP (khớp RBTV56).
============================================================================ */

-- ============================================================================
-- PHẦN 1: PARTITION & INDEX
-- ============================================================================
-- Chạy sau khi đã nạp dữ liệu (02_Seed_Data.sql). Mọi lệnh có IF NOT EXISTS nên
-- chạy lại được. Muốn đo "trước tối ưu" thì chạy khối GỠ ở cuối phần này.

/* --- 1.1. PARTITION FUNCTION & SCHEME ---------------------------------------
   RANGE RIGHT theo đầu mỗi quý: mỗi phân vùng là [đầu quý, đầu quý kế tiếp).
     - Phân vùng 1       : trước 2024-01-01 (lịch sử, hiện rỗng)
     - Phân vùng 2 .. 16 : 2024 Q1 .. 2027 Q3 (mỗi quý một phân vùng)
     - Phân vùng 17      : từ 2027-10-01 trở về sau (hứng dữ liệu tương lai)
   Dữ liệu mẫu trải từ 2024-01-01 đến 2026-10-26 nên chiếm phân vùng 2 .. 13
   (2024 Q1 .. 2026 Q4), khoảng 7.000 dòng mỗi quý.
   Thêm quý mới về sau bằng SPLIT RANGE (xem ghi chú cuối phần 1). */
IF NOT EXISTS (SELECT 1 FROM sys.partition_functions WHERE name = N'pf_HoaDon_TheoQuy')
    CREATE PARTITION FUNCTION pf_HoaDon_TheoQuy (DATETIME2)
    AS RANGE RIGHT FOR VALUES (
        '2024-01-01', '2024-04-01', '2024-07-01', '2024-10-01',
        '2025-01-01', '2025-04-01', '2025-07-01', '2025-10-01',
        '2026-01-01', '2026-04-01', '2026-07-01', '2026-10-01',
        '2027-01-01', '2027-04-01', '2027-07-01', '2027-10-01');
GO

IF NOT EXISTS (SELECT 1 FROM sys.partition_schemes WHERE name = N'ps_HoaDon_TheoQuy')
    CREATE PARTITION SCHEME ps_HoaDon_TheoQuy
    AS PARTITION pf_HoaDon_TheoQuy ALL TO ([PRIMARY]);
GO

/* --- 1.2. CLUSTERED INDEX PHÂN VÙNG TRÊN HOA_DON ----------------------------
   Khóa (NgayLap, MaHD), UNIQUE:
   - NgayLap đứng đầu để báo cáo theo khoảng ngày chỉ đọc đúng các phân vùng cần
     thiết (partition elimination).
   - Thêm MaHD để chỉ mục duy nhất, không phát sinh cột uniquifier, và MaHD tự động
     có mặt trong mọi nonclustered index của HOA_DON (có lợi khi nối sang
     CHI_TIET_HOA_DON).
   Bảng đang là heap với PK NONCLUSTERED(MaHD) nên không phải đụng tới khóa ngoại.
   PK_HOA_DON vẫn không phân vùng (non-aligned): chấp nhận được vì ta không dùng
   SWITCH PARTITION; tra cứu theo MaHD đi qua PK rồi nhảy thẳng vào đúng phân vùng. */
IF NOT EXISTS (SELECT 1 FROM sys.indexes
               WHERE object_id = OBJECT_ID(N'dbo.HOA_DON') AND name = N'CIX_HOA_DON_NgayLap')
    CREATE UNIQUE CLUSTERED INDEX CIX_HOA_DON_NgayLap
    ON dbo.HOA_DON (NgayLap, MaHD)
    ON ps_HoaDon_TheoQuy (NgayLap);
GO

/* --- 1.3. INDEX 1: BÁO CÁO DOANH THU THEO CHI NHÁNH & THỜI GIAN -------------
   Filtered Covering Index, phân vùng cùng scheme (aligned) với bảng.
   TongTien = ThanhTien + GiamGia (RBTV54) nên báo cáo không cần cột TongTien.
   Lưu ý: câu truy vấn phải viết TrangThai = N'Đã thanh toán' bằng HẰNG SỐ (không
   dùng biến/tham số) thì optimizer mới chọn được filtered index này. */
IF NOT EXISTS (SELECT 1 FROM sys.indexes
               WHERE object_id = OBJECT_ID(N'dbo.HOA_DON') AND name = N'IX_HOA_DON_BaoCaoDoanhThu')
    CREATE NONCLUSTERED INDEX IX_HOA_DON_BaoCaoDoanhThu
    ON dbo.HOA_DON (MaCN, NgayLap)
    INCLUDE (ThanhTien, GiamGia)
    WHERE TrangThai = N'Đã thanh toán'
    ON ps_HoaDon_TheoQuy (NgayLap);
GO

/* --- 1.4. INDEX 2: TOP GÓI DỊCH VỤ / SẢN PHẨM BÁN CHẠY ----------------------
   Covering: đủ cột để gom nhóm theo (MaGoi, MaSP) và cộng SoLuong, ThanhTien
   mà không đụng tới bảng gốc; MaHD dùng để nối với HOA_DON lọc theo thời gian. */
IF NOT EXISTS (SELECT 1 FROM sys.indexes
               WHERE object_id = OBJECT_ID(N'dbo.CHI_TIET_HOA_DON') AND name = N'IX_CHI_TIET_HOA_DON_TopBanChay')
    CREATE NONCLUSTERED INDEX IX_CHI_TIET_HOA_DON_TopBanChay
    ON dbo.CHI_TIET_HOA_DON (MaGoi, MaSP)
    INCLUDE (MaHD, SoLuong, ThanhTien);
GO

/* --- 1.5. INDEX 3: TỔNG TIỀN ĐÃ THANH TOÁN CỦA HÓA ĐƠN ----------------------
   Filtered Index chỉ chứa giao dịch 'Thành công', nên rất nhỏ. Phục vụ phép
   SUM(SoTien) trong sp_ThanhToanHoaDon và trong Trigger (lát b). */
IF NOT EXISTS (SELECT 1 FROM sys.indexes
               WHERE object_id = OBJECT_ID(N'dbo.THANH_TOAN') AND name = N'IX_THANH_TOAN_KiemTraTongTien')
    CREATE NONCLUSTERED INDEX IX_THANH_TOAN_KiemTraTongTien
    ON dbo.THANH_TOAN (MaHD, TrangThaiTT)
    INCLUDE (SoTien)
    WHERE TrangThaiTT = N'Thành công';
GO

/* --- 1.6. GHI CHÚ VẬN HÀNH -----------------------------------------------------
   Thêm quý mới (làm trước khi dữ liệu của quý đó xuất hiện):
     ALTER PARTITION SCHEME ps_HoaDon_TheoQuy NEXT USED [PRIMARY];
     ALTER PARTITION FUNCTION pf_HoaDon_TheoQuy() SPLIT RANGE ('2028-01-01');

   GỠ thiết kế để đo "TRƯỚC tối ưu" (bỏ dấu chú thích rồi chạy; chạy lại các khối
   1.1-1.5 để áp dụng lại):

   DROP INDEX IF EXISTS IX_CHI_TIET_HOA_DON_TopBanChay ON dbo.CHI_TIET_HOA_DON;
   DROP INDEX IF EXISTS IX_THANH_TOAN_KiemTraTongTien  ON dbo.THANH_TOAN;
   DROP INDEX IF EXISTS IX_HOA_DON_BaoCaoDoanhThu      ON dbo.HOA_DON;
   DROP INDEX IF EXISTS CIX_HOA_DON_NgayLap            ON dbo.HOA_DON WITH (MOVE TO [PRIMARY]);
   DROP PARTITION SCHEME   ps_HoaDon_TheoQuy;
   DROP PARTITION FUNCTION pf_HoaDon_TheoQuy;
*/


-- ============================================================================
-- PHẦN 2: FUNCTION & TRIGGER
-- ============================================================================

/* --- 2.1. FUNCTION fn_TinhDiemLoyalty ---------------------------------------
   Quy tắc: 1 điểm = 100.000 VNĐ  ->  FLOOR(ThanhTien / 100000)
   Dùng trong Trigger (lát b) và để hiển thị điểm dự kiến ở màn hình thu ngân. */
CREATE OR ALTER FUNCTION dbo.fn_TinhDiemLoyalty (@ThanhTien DECIMAL(18, 2))
RETURNS INT
WITH SCHEMABINDING
AS
BEGIN
    RETURN CASE
               WHEN ISNULL(@ThanhTien, 0) <= 0 THEN 0
               ELSE CAST(FLOOR(@ThanhTien / 100000) AS INT)
           END;
END;
GO

/* --- 2.2. TRIGGER trg_CapNhatThanhToan_Va_Loyalty (AFTER INSERT, UPDATE) ----
   Gom RBTV84, RBTV66, RBTV93, RBTV97, RBTV98, RBTV94-95 vào một Trigger duy nhất trên THANH_TOAN. */

/* Điều kiện kích hoạt: giao dịch có TrangThaiTT = N'Thành công' và tổng các
   giao dịch thành công của hóa đơn >= HOA_DON.ThanhTien.

   Thiết kế:
   - Set-based: xử lý đúng khi một câu INSERT/UPDATE chạm nhiều dòng/nhiều hóa đơn.
   - Idempotent: bước 1 chỉ chuyển các hóa đơn đang 'Chờ thanh toán'. Hóa đơn nào
     thực sự được chuyển sang 'Đã thanh toán' mới đi tiếp vào @Done, nên chạy lại
     Trigger (UPDATE thêm ghi chú, hai giao dịch chen nhau) không cộng điểm hai lần.
     Unique index RBTV06 là chốt chặn cuối.
   - Chi phí O(1) cho mỗi hóa đơn: chỉ cộng dồn lên dòng HOI_VIEN, không quét lại
     hóa đơn 12 tháng (giải quyết Vấn đề 4).
   - Cập nhật HOI_VIEN trước LICH_SU_HANG: khóa dòng hội viên giữ đến hết giao dịch
     nên hai thanh toán cùng hội viên không đụng nhau khi ghi LICH_SU_HANG. */
CREATE OR ALTER TRIGGER dbo.trg_CapNhatThanhToan_Va_Loyalty
ON dbo.THANH_TOAN
AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    -- Hóa đơn có giao dịch thành công trong lần ghi này
    DECLARE @MaHDs TABLE (MaHD BIGINT PRIMARY KEY);

    INSERT INTO @MaHDs (MaHD)
    SELECT DISTINCT MaHD
    FROM inserted
    WHERE TrangThaiTT = N'Thành công';

    IF NOT EXISTS (SELECT 1 FROM @MaHDs) RETURN;

    -- (1) RBTV84: chốt hóa đơn đã trả đủ. Chỉ các hóa đơn thực sự vừa chuyển trạng thái
    --     mới được ghi vào @Done.
    DECLARE @Done TABLE (
        MaHD      BIGINT         NOT NULL PRIMARY KEY,
        MaHV      BIGINT         NULL,
        ThanhTien DECIMAL(18, 2) NOT NULL,
        Diem      INT            NOT NULL DEFAULT 0
    );

    UPDATE h
    SET h.TrangThai = N'Đã thanh toán'
    OUTPUT inserted.MaHD, inserted.MaHV, inserted.ThanhTien INTO @Done (MaHD, MaHV, ThanhTien)
    FROM dbo.HOA_DON h
    JOIN @MaHDs x ON x.MaHD = h.MaHD
    WHERE h.TrangThai = N'Chờ thanh toán'
      AND h.ThanhTien > 0
      AND (SELECT SUM(t.SoTien)
           FROM dbo.THANH_TOAN t
           WHERE t.MaHD = h.MaHD AND t.TrangThaiTT = N'Thành công') >= h.ThanhTien;

    IF NOT EXISTS (SELECT 1 FROM @Done) RETURN;

    -- (2) RBTV66: kích hoạt gói đăng ký của hóa đơn, tính lại ngày theo ngày thanh toán
    DECLARE @Hom DATE = CAST(SYSDATETIME() AS DATE);

    UPDATE d
    SET d.TrangThai   = N'Đang hiệu lực',
        d.NgayBatDau  = @Hom,
        d.NgayKetThuc = ISNULL(DATEADD(MONTH, g.ThoiHanThang, @Hom),
                               DATEADD(DAY, DATEDIFF(DAY, d.NgayBatDau, d.NgayKetThuc), @Hom))
    FROM dbo.DANG_KY_GOI d
    JOIN @Done x ON x.MaHD = d.MaHD
    JOIN dbo.GOI_DICH_VU g ON g.MaGoi = d.MaGoi
    WHERE d.TrangThai = N'Tạm dừng';

    -- Từ đây chỉ còn hóa đơn gắn hội viên
    IF NOT EXISTS (SELECT 1 FROM @Done WHERE MaHV IS NOT NULL) RETURN;

    -- (3) RBTV93: ghi LICH_SU_DIEM (hóa đơn dưới 100.000 đ được 0 điểm nên không ghi,
    --     vì RBTV61 yêu cầu điểm cộng > 0)
    UPDATE @Done
    SET Diem = dbo.fn_TinhDiemLoyalty(ThanhTien)
    WHERE MaHV IS NOT NULL;

    INSERT INTO dbo.LICH_SU_DIEM (LoaiGiaoDich, SoDiem, GhiChu, MaHV, MaHD)
    SELECT N'Cộng', Diem, CONCAT(N'Tích điểm hóa đơn #', MaHD), MaHV, MaHD
    FROM @Done
    WHERE MaHV IS NOT NULL AND Diem > 0;

    -- (4) RBTV97 + RBTV98: cộng dồn DiemTichLuy và TongChiTieuNam trên HOI_VIEN.
    --     Gộp theo hội viên để một câu UPDATE xử lý được nhiều hóa đơn cùng hội viên.
    DECLARE @HV TABLE (MaHV BIGINT NOT NULL PRIMARY KEY, Diem INT NOT NULL, ChiTieu DECIMAL(18, 2) NOT NULL);

    INSERT INTO @HV (MaHV, Diem, ChiTieu)
    SELECT MaHV, SUM(Diem), SUM(ThanhTien)
    FROM @Done
    WHERE MaHV IS NOT NULL
    GROUP BY MaHV;

    UPDATE hv
    SET hv.DiemTichLuy   = hv.DiemTichLuy + m.Diem,
        hv.TongChiTieuNam = hv.TongChiTieuNam + m.ChiTieu
    FROM dbo.HOI_VIEN hv
    JOIN @HV m ON m.MaHV = hv.MaHV;

    -- (5) RBTV98: nâng hạng theo ngưỡng chi tiêu cao nhất đạt được (chỉ nâng, không hạ)
    UPDATE hv
    SET hv.MaHang = nh.MaHang
    FROM dbo.HOI_VIEN hv
    JOIN @HV m ON m.MaHV = hv.MaHV
    JOIN dbo.HANG_HOI_VIEN cur ON cur.MaHang = hv.MaHang
    CROSS APPLY (SELECT TOP (1) h.MaHang, h.ChiTieuToiThieu
                 FROM dbo.HANG_HOI_VIEN h
                 WHERE h.ChiTieuToiThieu <= hv.TongChiTieuNam
                 ORDER BY h.ChiTieuToiThieu DESC) nh
    WHERE nh.ChiTieuToiThieu > cur.ChiTieuToiThieu;

    -- (6) RBTV94, RBTV95: ghi nhận/cập nhật LICH_SU_HANG của năm hiện tại (mỗi hội viên một
    --     dòng mỗi năm theo RBTV04): cập nhật dòng có sẵn, thiếu thì thêm mới.
    DECLARE @Nam INT = YEAR(SYSDATETIME());

    UPDATE ls
    SET ls.TongChiTieu = hv.TongChiTieuNam,
        ls.MaHang      = hv.MaHang,
        ls.NgayCapNhat = SYSDATETIME()
    FROM dbo.LICH_SU_HANG ls
    JOIN dbo.HOI_VIEN hv ON hv.MaHV = ls.MaHV
    JOIN @HV m ON m.MaHV = hv.MaHV
    WHERE ls.NamXetHang = @Nam;

    INSERT INTO dbo.LICH_SU_HANG (NamXetHang, TongChiTieu, MaHV, MaHang)
    SELECT @Nam, hv.TongChiTieuNam, hv.MaHV, hv.MaHang
    FROM dbo.HOI_VIEN hv
    JOIN @HV m ON m.MaHV = hv.MaHV
    WHERE NOT EXISTS (SELECT 1 FROM dbo.LICH_SU_HANG ls
                      WHERE ls.MaHV = hv.MaHV AND ls.NamXetHang = @Nam);
END;
GO


-- ============================================================================
-- PHẦN 3: STORED PROCEDURE
-- ============================================================================

/* --- 3.1. sp_ThemChiTietHoaDon ----------------------------------------------
   Thêm các dòng (gói/sản phẩm) vào một hóa đơn ĐANG CHỜ THANH TOÁN.
   Cài đặt: RBTV83, RBTV57 (đơn giá hiện hành, cộng dồn tổng tiền),
            RBTV88 (chỉ bán hàng/gói 'Đang kinh doanh'),
            RBTV84 (khóa hóa đơn đã chốt),
            RBTV87, RBTV63-65 (mỗi dòng gói sinh một DANG_KY_GOI ở trạng thái chờ
            kích hoạt = N'Tạm dừng'; Trigger chuyển sang 'Đang hiệu lực' khi
            hóa đơn thanh toán đủ - RBTV66).
   Không dùng Trigger trên CHI_TIET_HOA_DON để tránh kích hoạt dây chuyền. */
CREATE OR ALTER PROCEDURE dbo.sp_ThemChiTietHoaDon
    @MaHD    BIGINT,
    @GioHang NVARCHAR(MAX)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        -- Kiểm tra định dạng giỏ hàng trước khi mở giao dịch
        IF ISNULL(ISJSON(@GioHang), 0) <> 1 OR LEFT(LTRIM(@GioHang), 1) <> N'['
           OR NOT EXISTS (SELECT 1 FROM OPENJSON(@GioHang))
        BEGIN
            RAISERROR(N'Lỗi: Giỏ hàng phải là mảng JSON hợp lệ và không được rỗng.', 16, 1); -- Kiểm tra tham số đầu vào
        END;

        DECLARE @Cart TABLE (MaGoi VARCHAR(10) NULL, MaSP VARCHAR(10) NULL, SoLuong INT NULL);

        INSERT INTO @Cart (MaGoi, MaSP, SoLuong)
        SELECT MaGoi, MaSP, SoLuong
        FROM OPENJSON(@GioHang)
             WITH (MaGoi   VARCHAR(10) '$.MaGoi',
                   MaSP    VARCHAR(10) '$.MaSP',
                   SoLuong INT         '$.SoLuong');

        BEGIN TRANSACTION;

        -- Khóa dòng hóa đơn để không bị thanh toán/hủy chen ngang (RBTV84)
        DECLARE @TrangThai NVARCHAR(20), @MaHV BIGINT;

        SELECT @TrangThai = TrangThai, @MaHV = MaHV
        FROM dbo.HOA_DON WITH (UPDLOCK, HOLDLOCK)
        WHERE MaHD = @MaHD;

        IF @@ROWCOUNT = 0
        BEGIN
            RAISERROR(N'Lỗi: Hóa đơn không tồn tại.', 16, 1); -- Toàn vẹn khóa ngoại (FK)
        END;

        IF @TrangThai <> N'Chờ thanh toán'
        BEGIN
            DECLARE @MsgKhoa NVARCHAR(200) =
                CONCAT(N'Lỗi: Hóa đơn đã ở trạng thái "', @TrangThai, N'", không được thêm chi tiết.');
            RAISERROR(@MsgKhoa, 16, 1); -- RBTV84
        END;

        -- Mỗi dòng: đúng một trong MaGoi/MaSP, số lượng > 0 (RBTV56, RBTV33)
        IF EXISTS (SELECT 1 FROM @Cart
                   WHERE SoLuong IS NULL OR SoLuong <= 0
                      OR (MaGoi IS NULL AND MaSP IS NULL)
                      OR (MaGoi IS NOT NULL AND MaSP IS NOT NULL))
        BEGIN
            RAISERROR(N'Lỗi: Mỗi dòng giỏ hàng phải có đúng một MaGoi hoặc MaSP và SoLuong > 0.', 16, 1); -- RBTV33, RBTV56
        END;

        -- Gói/sản phẩm phải tồn tại
        IF EXISTS (SELECT 1
                   FROM @Cart c
                   LEFT JOIN dbo.GOI_DICH_VU g ON g.MaGoi = c.MaGoi
                   LEFT JOIN dbo.SAN_PHAM    s ON s.MaSP  = c.MaSP
                   WHERE (c.MaGoi IS NOT NULL AND g.MaGoi IS NULL)
                      OR (c.MaSP  IS NOT NULL AND s.MaSP  IS NULL))
        BEGIN
            RAISERROR(N'Lỗi: Có gói dịch vụ hoặc sản phẩm trong giỏ hàng không tồn tại.', 16, 1); -- Toàn vẹn khóa ngoại (FK)
        END;

        -- RBTV88: chỉ bán mặt hàng đang kinh doanh
        IF EXISTS (SELECT 1
                   FROM @Cart c
                   LEFT JOIN dbo.GOI_DICH_VU g ON g.MaGoi = c.MaGoi
                   LEFT JOIN dbo.SAN_PHAM    s ON s.MaSP  = c.MaSP
                   WHERE g.TrangThai <> N'Đang kinh doanh'
                      OR s.TrangThai <> N'Đang kinh doanh')
        BEGIN
            RAISERROR(N'Lỗi: Có gói hoặc sản phẩm không ở trạng thái "Đang kinh doanh".', 16, 1); -- RBTV88
        END;

        -- Mỗi dòng gói = 1 đăng ký gói, nên số lượng gói phải bằng 1
        IF EXISTS (SELECT 1 FROM @Cart WHERE MaGoi IS NOT NULL AND SoLuong <> 1)
        BEGIN
            RAISERROR(N'Lỗi: Mỗi dòng gói dịch vụ chỉ được mua với SoLuong = 1.', 16, 1); -- Kiểm tra tham số đầu vào
        END;

        -- RBTV87: đăng ký gói cần biết hội viên
        IF @MaHV IS NULL AND EXISTS (SELECT 1 FROM @Cart WHERE MaGoi IS NOT NULL)
        BEGIN
            RAISERROR(N'Lỗi: Hóa đơn có mua gói dịch vụ bắt buộc phải gắn hội viên.', 16, 1); -- RBTV87
        END;

        -- RBTV63: gói phải có ThoiHanThang để tính NgayKetThuc; chưa có thì báo lỗi
        IF EXISTS (SELECT 1
                   FROM @Cart c
                   JOIN dbo.GOI_DICH_VU g ON g.MaGoi = c.MaGoi
                   WHERE g.ThoiHanThang IS NULL)
        BEGIN
            RAISERROR(N'Lỗi: Gói dịch vụ chưa có ThoiHanThang nên không tính được ngày kết thúc.', 16, 1); -- RBTV65
        END;

        -- RBTV57: lấy đơn giá hiện hành; RBTV57: ThanhTien = SoLuong * DonGia
        DECLARE @Them TABLE (ThanhTien DECIMAL(18, 2));

        INSERT INTO dbo.CHI_TIET_HOA_DON (SoLuong, DonGia, ThanhTien, MaHD, MaGoi, MaSP)
        OUTPUT INSERTED.ThanhTien INTO @Them (ThanhTien)
        SELECT c.SoLuong,
               COALESCE(g.GiaTien, s.GiaBan),
               c.SoLuong * COALESCE(g.GiaTien, s.GiaBan),
               @MaHD, c.MaGoi, c.MaSP
        FROM @Cart c
        LEFT JOIN dbo.GOI_DICH_VU g ON g.MaGoi = c.MaGoi
        LEFT JOIN dbo.SAN_PHAM    s ON s.MaSP  = c.MaSP;

        -- RBTV83: cộng dồn tổng tiền (không quét lại toàn bộ chi tiết)
        DECLARE @TienThem DECIMAL(18, 2) = (SELECT SUM(ThanhTien) FROM @Them);

        UPDATE dbo.HOA_DON
        SET TongTien  = TongTien + @TienThem,
            ThanhTien = TongTien + @TienThem - GiamGia
        WHERE MaHD = @MaHD;

        -- RBTV87, RBTV63-65: sinh đăng ký gói ở trạng thái chờ kích hoạt.
        -- Ngày ở đây chỉ là tạm tính từ hôm nay; Trigger sẽ tính lại theo ngày
        -- thanh toán khi chuyển sang 'Đang hiệu lực' (RBTV66).
        DECLARE @Hom DATE = CAST(SYSDATETIME() AS DATE);

        INSERT INTO dbo.DANG_KY_GOI (NgayBatDau, NgayKetThuc, SoBuoiConLai, TrangThai, MaHV, MaGoi, MaHD)
        SELECT @Hom,
               DATEADD(MONTH, g.ThoiHanThang, @Hom),
               g.SoBuoiPT,                          -- NULL với gói không phải PT
               N'Tạm dừng',
               @MaHV, c.MaGoi, @MaHD
        FROM @Cart c
        JOIN dbo.GOI_DICH_VU g ON g.MaGoi = c.MaGoi;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        DECLARE @ErrMsg NVARCHAR(4000) = ERROR_MESSAGE(), @ErrSev INT = ERROR_SEVERITY(), @ErrStat INT = CASE WHEN ERROR_STATE() = 0 THEN 1 ELSE ERROR_STATE() END;
        RAISERROR(@ErrMsg, @ErrSev, @ErrStat);
    END CATCH;
END;
GO

/* --- 3.2. sp_TaoHoaDon -------------------------------------------------------
   Tạo hóa đơn mới + toàn bộ giỏ hàng trong một giao dịch.
   Cài đặt: Thẩm quyền NV (nhân viên đang làm tại đúng chi nhánh lập hóa đơn),
            RBTV83/57/88/84/87, RBTV63-65 (gọi sp_ThemChiTietHoaDon), RBTV55 (giảm giá). */
CREATE OR ALTER PROCEDURE dbo.sp_TaoHoaDon
    @MaCN    VARCHAR(10),
    @MaNV    BIGINT,
    @MaHV    BIGINT         = NULL,      -- NULL = khách vãng lai (chỉ mua sản phẩm)
    @GioHang NVARCHAR(MAX),
    @GiamGia DECIMAL(18, 2) = 0,
    @MaHD    BIGINT         = NULL OUTPUT,
    @TraKetQua BIT          = 1          -- 0 = không trả bảng kết quả (dùng khi chạy hàng loạt)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        IF @GiamGia < 0
        BEGIN
            RAISERROR(N'Lỗi: Giảm giá không được âm.', 16, 1); -- RBTV31
        END;

        BEGIN TRANSACTION;

        -- Thẩm quyền NV: nhân viên phải đang làm việc tại chi nhánh lập hóa đơn
        IF NOT EXISTS (SELECT 1 FROM dbo.NHAN_VIEN
                       WHERE MaNV = @MaNV AND MaCNHienTai = @MaCN AND TrangThai = N'Đang làm')
        BEGIN
            RAISERROR(N'Lỗi: Nhân viên không đang làm việc tại chi nhánh lập hóa đơn.', 16, 1); -- Thẩm quyền nhân viên
        END;

        IF @MaHV IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM dbo.HOI_VIEN WHERE MaHV = @MaHV AND TrangThai = N'Hoạt động')
        BEGIN
            RAISERROR(N'Lỗi: Hội viên không tồn tại hoặc không ở trạng thái "Hoạt động".', 16, 1); -- RBTV20
        END;

        -- Tạo hóa đơn rỗng (0 đồng hợp lệ với RBTV31/54/55), sau đó thêm chi tiết
        INSERT INTO dbo.HOA_DON (MaCN, MaNV, MaHV)
        VALUES (@MaCN, @MaNV, @MaHV);

        SET @MaHD = SCOPE_IDENTITY();

        EXEC dbo.sp_ThemChiTietHoaDon @MaHD = @MaHD, @GioHang = @GioHang;

        IF @GiamGia > 0
        BEGIN
            UPDATE dbo.HOA_DON
            SET GiamGia   = @GiamGia,
                ThanhTien = TongTien - @GiamGia
            WHERE MaHD = @MaHD
              AND @GiamGia <= TongTien;            -- RBTV55

            IF @@ROWCOUNT = 0
            BEGIN
                RAISERROR(N'Lỗi: Giảm giá không được vượt quá tổng tiền hóa đơn.', 16, 1); -- RBTV58
            END;
        END;

        COMMIT TRANSACTION;

        IF @TraKetQua = 1
        BEGIN
            SELECT MaHD, NgayLap, TongTien, GiamGia, ThanhTien, TrangThai,
                   DiemDuKien = dbo.fn_TinhDiemLoyalty(ThanhTien)
            FROM dbo.HOA_DON
            WHERE MaHD = @MaHD;
        END;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @MaHD = NULL;
        DECLARE @ErrMsg NVARCHAR(4000) = ERROR_MESSAGE(), @ErrSev INT = ERROR_SEVERITY(), @ErrStat INT = CASE WHEN ERROR_STATE() = 0 THEN 1 ELSE ERROR_STATE() END;
        RAISERROR(@ErrMsg, @ErrSev, @ErrStat);
    END CATCH;
END;
GO

/* --- 3.3. sp_ThanhToanHoaDon -------------------------------------------------
   Ghi nhận một giao dịch thanh toán (INSERT vào THANH_TOAN). Việc chốt hóa đơn,
   kích hoạt gói, cộng điểm, nâng hạng do Trigger (lát b) đảm nhiệm.

   @SoTien = NULL  -> thanh toán toàn bộ số tiền còn thiếu.
   @TrangThaiTT    -> mặc định 'Thành công' (tiền mặt tại quầy). Với VNPay/Thẻ có
                      thể truyền 'Đang xử lý' rồi UPDATE sang 'Thành công' sau;
                      Trigger xử lý cả INSERT lẫn UPDATE.
   RBTV58 (VNPay/Thẻ cần mã giao dịch ngoài) và RBTV05 (mã giao dịch ngoài duy
   nhất) đã có trong schema nên lỗi do CHECK/UNIQUE báo. */
CREATE OR ALTER PROCEDURE dbo.sp_ThanhToanHoaDon
    @MaHD            BIGINT,
    @HinhThucTT      NVARCHAR(30),
    @SoTien          DECIMAL(18, 2) = NULL,
    @MaGiaoDichNgoai VARCHAR(100)   = NULL,
    @TrangThaiTT     NVARCHAR(20)   = N'Thành công',
    @MaTT            BIGINT         = NULL OUTPUT,
    @TraKetQua       BIT            = 1   -- 0 = không trả bảng kết quả (dùng khi chạy hàng loạt)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        BEGIN TRANSACTION;

        DECLARE @TrangThai NVARCHAR(20), @ThanhTien DECIMAL(18, 2);

        -- Khóa hóa đơn: hai quầy cùng thanh toán một hóa đơn sẽ được xếp hàng
        SELECT @TrangThai = TrangThai, @ThanhTien = ThanhTien
        FROM dbo.HOA_DON WITH (UPDLOCK, HOLDLOCK)
        WHERE MaHD = @MaHD;

        IF @@ROWCOUNT = 0
        BEGIN
            RAISERROR(N'Lỗi: Hóa đơn không tồn tại.', 16, 1); -- Toàn vẹn khóa ngoại (FK)
        END;

        IF @TrangThai <> N'Chờ thanh toán'
        BEGIN
            DECLARE @MsgDong NVARCHAR(200) =
                CONCAT(N'Lỗi: Hóa đơn đã ở trạng thái "', @TrangThai, N'", không thể thanh toán thêm.');
            RAISERROR(@MsgDong, 16, 1); -- RBTV84
        END;

        IF @ThanhTien <= 0
        BEGIN
            RAISERROR(N'Lỗi: Hóa đơn chưa có chi tiết hoặc có thành tiền bằng 0.', 16, 1); -- Kiểm tra dữ liệu hóa đơn
        END;

        DECLARE @DaTra DECIMAL(18, 2) =
            ISNULL((SELECT SUM(SoTien) FROM dbo.THANH_TOAN
                    WHERE MaHD = @MaHD AND TrangThaiTT = N'Thành công'), 0);
        DECLARE @ConThieu DECIMAL(18, 2) = @ThanhTien - @DaTra;

        SET @SoTien = ISNULL(@SoTien, @ConThieu);

        IF @SoTien <= 0 OR @SoTien > @ConThieu
        BEGIN
            DECLARE @MsgTien NVARCHAR(200) =
                CONCAT(N'Số tiền thanh toán phải lớn hơn 0 và không vượt số còn thiếu (', @ConThieu, N').');
            RAISERROR(@MsgTien, 16, 1); -- RBTV84
        END;

        INSERT INTO dbo.THANH_TOAN (SoTien, HinhThucTT, MaGiaoDichNgoai, TrangThaiTT, MaHD)
        VALUES (@SoTien, @HinhThucTT, @MaGiaoDichNgoai, @TrangThaiTT, @MaHD);

        SET @MaTT = SCOPE_IDENTITY();

        COMMIT TRANSACTION;

        -- Kết quả sau khi Trigger chạy (nếu chưa có Trigger, hóa đơn vẫn 'Chờ thanh toán')
        IF @TraKetQua = 1
        BEGIN
            SELECT h.MaHD,
                   h.TrangThai,
                   h.ThanhTien,
                   DiemCong    = ISNULL((SELECT d.SoDiem FROM dbo.LICH_SU_DIEM d
                                         WHERE d.MaHD = h.MaHD AND d.LoaiGiaoDich = N'Cộng'), 0),
                   hv.DiemTichLuy,
                   hv.TongChiTieuNam,
                   HangHienTai = hang.TenHang
            FROM dbo.HOA_DON h
            LEFT JOIN dbo.HOI_VIEN      hv   ON hv.MaHV    = h.MaHV
            LEFT JOIN dbo.HANG_HOI_VIEN hang ON hang.MaHang = hv.MaHang
            WHERE h.MaHD = @MaHD;
        END;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        SET @MaTT = NULL;
        DECLARE @ErrMsg NVARCHAR(4000) = ERROR_MESSAGE(), @ErrSev INT = ERROR_SEVERITY(), @ErrStat INT = CASE WHEN ERROR_STATE() = 0 THEN 1 ELSE ERROR_STATE() END;
        RAISERROR(@ErrMsg, @ErrSev, @ErrStat);
    END CATCH;
END;
GO

/* --- 3.4. sp_DoiDiemThuong ---------------------------------------------------
   Hội viên tiêu điểm. @SoDiemDoi là số điểm DƯƠNG muốn đổi; LICH_SU_DIEM lưu
   số ÂM theo RBTV61.
   Cài đặt: RBTV13, RBTV97 (không trừ quá số dư). Dùng một câu UPDATE có điều
   kiện nên kiểm tra và trừ là một thao tác nguyên tử, không cần khóa thêm.
   Đổi điểm không làm thay đổi TongChiTieuNam hay hạng. */
CREATE OR ALTER PROCEDURE dbo.sp_DoiDiemThuong
    @MaHV      BIGINT,
    @SoDiemDoi INT,
    @GhiChu    NVARCHAR(255) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        IF @SoDiemDoi IS NULL OR @SoDiemDoi <= 0
        BEGIN
            RAISERROR(N'Lỗi: Số điểm đổi phải lớn hơn 0.', 16, 1); -- Kiểm tra tham số đầu vào
        END;

        BEGIN TRANSACTION;

        UPDATE dbo.HOI_VIEN
        SET DiemTichLuy = DiemTichLuy - @SoDiemDoi
        WHERE MaHV = @MaHV
          AND TrangThai = N'Hoạt động'
          AND DiemTichLuy >= @SoDiemDoi;           -- RBTV13, RBTV97

        IF @@ROWCOUNT = 0
        BEGIN
            RAISERROR(N'Lỗi: Hội viên không tồn tại, không hoạt động hoặc không đủ điểm để đổi.', 16, 1); -- RBTV13, RBTV97
        END;

        INSERT INTO dbo.LICH_SU_DIEM (LoaiGiaoDich, SoDiem, GhiChu, MaHV, MaHD)
        VALUES (N'Trừ', -@SoDiemDoi, @GhiChu, @MaHV, NULL);

        COMMIT TRANSACTION;

        SELECT MaHV, DiemTichLuy FROM dbo.HOI_VIEN WHERE MaHV = @MaHV;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        DECLARE @ErrMsg NVARCHAR(4000) = ERROR_MESSAGE(), @ErrSev INT = ERROR_SEVERITY(), @ErrStat INT = CASE WHEN ERROR_STATE() = 0 THEN 1 ELSE ERROR_STATE() END;
        RAISERROR(@ErrMsg, @ErrSev, @ErrStat);
    END CATCH;
END;
GO

/* --- 3.5. KỊCH BẢN 8 (KB08) --------------------------------------------------
   sp_BaoCaoDoanhThu     (@MaCN, @TuNgay DATE, @DenNgay DATE, @TheoLoai VARCHAR(10))
   sp_TopGoiDichVuBanChay (@MaCN, @TopN INT, @SoThang INT) */

/* Cả hai thủ tục chỉ ĐỌC. Cách viết truy vấn phía client (Phần D của đề):
   - Lọc ngày dạng nửa mở NgayLap >= @Tu AND NgayLap < @Den, không bọc YEAR()/
     MONTH() quanh cột, để dùng được index và loại bỏ phân vùng.
   - TrangThai = N'Đã thanh toán' viết bằng hằng số để khớp Filtered Index 1.
   - OPTION (RECOMPILE): tham số @MaCN tùy chọn (NULL = toàn hệ thống) biến thành
     hằng số khi biên dịch, nên không phải viết điều kiện (@MaCN IS NULL OR ...)
     chạy chậm vì plan dùng chung.
   - Gom nhóm trước, nối bảng tên sau (không nối bảng danh mục trên từng dòng). */

/* --- 3.5.1. sp_BaoCaoDoanhThu ------------------------------------------------
   @MaCN     : NULL = toàn hệ thống (12 chi nhánh), hoặc mã một chi nhánh
   @TuNgay, @DenNgay : khoảng ngày, gồm cả hai đầu
   @TheoLoai : 'NGAY' | 'THANG' | 'QUY' | 'NAM' (mặc định 'THANG')
   Kết quả 1: mỗi dòng là (chi nhánh, kỳ): số hóa đơn, TongTien, GiamGia,
              DoanhThuThucTe (= ThanhTien). TongTien = ThanhTien + GiamGia (RBTV54).
   Kết quả 2 (chỉ khi @MaCN = NULL): so sánh các chi nhánh trong cả khoảng, có xếp hạng
              và tỷ trọng. Hiện đủ 12 chi nhánh, kể cả chi nhánh chưa có doanh thu.
   Chỉ tính hóa đơn 'Đã thanh toán'. Mọi số liệu lấy từ một lần quét index. */
CREATE OR ALTER PROCEDURE dbo.sp_BaoCaoDoanhThu
    @MaCN     VARCHAR(10) = NULL,
    @TuNgay   DATE,
    @DenNgay  DATE,
    @TheoLoai VARCHAR(10) = 'THANG'
AS
BEGIN
    SET NOCOUNT ON;

    SET @TheoLoai = UPPER(LTRIM(RTRIM(ISNULL(@TheoLoai, ''))));

    IF @TheoLoai NOT IN ('NGAY', 'THANG', 'QUY', 'NAM')
    BEGIN
        BEGIN RAISERROR(N'Lỗi: @TheoLoai phải là NGAY, THANG, QUY hoặc NAM.', 16, 1); RETURN; END; -- Kiểm tra tham số đầu vào
    END;

    IF @TuNgay IS NULL OR @DenNgay IS NULL OR @TuNgay > @DenNgay
    BEGIN
        BEGIN RAISERROR(N'Lỗi: Khoảng ngày không hợp lệ (@TuNgay phải nhỏ hơn hoặc bằng @DenNgay).', 16, 1); RETURN; END; -- Kiểm tra tham số đầu vào
    END;

    IF @MaCN IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.CHI_NHANH WHERE MaCN = @MaCN)
    BEGIN
        BEGIN RAISERROR(N'Lỗi: Chi nhánh không tồn tại.', 16, 1); RETURN; END; -- Toàn vẹn khóa ngoại (FK)
    END;

    DECLARE @Tu  DATETIME2 = CAST(@TuNgay AS DATETIME2);
    DECLARE @Den DATETIME2 = DATEADD(DAY, 1, CAST(@DenNgay AS DATETIME2));

    CREATE TABLE #KetQua (
        MaCN     VARCHAR(10)    NOT NULL,
        KyBatDau DATE           NOT NULL,
        SoHoaDon INT            NOT NULL,
        TongTien DECIMAL(18, 2) NOT NULL,
        GiamGia  DECIMAL(18, 2) NOT NULL,
        DoanhThu DECIMAL(18, 2) NOT NULL,
        PRIMARY KEY (MaCN, KyBatDau)
    );

    INSERT INTO #KetQua (MaCN, KyBatDau, SoHoaDon, TongTien, GiamGia, DoanhThu)
    SELECT h.MaCN,
           k.KyBatDau,
           COUNT(*),
           SUM(h.ThanhTien + h.GiamGia),
           SUM(h.GiamGia),
           SUM(h.ThanhTien)
    FROM dbo.HOA_DON h
    CROSS APPLY (SELECT KyBatDau = CASE @TheoLoai
                     WHEN 'NGAY'  THEN CAST(h.NgayLap AS DATE)
                     WHEN 'THANG' THEN DATEFROMPARTS(YEAR(h.NgayLap), MONTH(h.NgayLap), 1)
                     WHEN 'QUY'   THEN DATEFROMPARTS(YEAR(h.NgayLap), (DATEPART(QUARTER, h.NgayLap) - 1) * 3 + 1, 1)
                     ELSE              DATEFROMPARTS(YEAR(h.NgayLap), 1, 1)
                 END) k
    WHERE h.TrangThai = N'Đã thanh toán'
      AND h.NgayLap >= @Tu
      AND h.NgayLap <  @Den
      AND (@MaCN IS NULL OR h.MaCN = @MaCN)
    GROUP BY h.MaCN, k.KyBatDau
    OPTION (RECOMPILE);

    -- Kết quả 1: theo chi nhánh và kỳ
    SELECT k.MaCN,
           cn.TenCN,
           Ky = CASE @TheoLoai
                    WHEN 'NGAY'  THEN CONVERT(VARCHAR(10), k.KyBatDau, 23)
                    WHEN 'THANG' THEN CONVERT(VARCHAR(7),  k.KyBatDau, 23)
                    WHEN 'QUY'   THEN CONCAT(YEAR(k.KyBatDau), '-Q', DATEPART(QUARTER, k.KyBatDau))
                    ELSE              CAST(YEAR(k.KyBatDau) AS VARCHAR(4))
                END,
           k.SoHoaDon,
           k.TongTien,
           k.GiamGia,
           DoanhThuThucTe = k.DoanhThu
    FROM #KetQua k
    JOIN dbo.CHI_NHANH cn ON cn.MaCN = k.MaCN
    ORDER BY k.KyBatDau, k.MaCN;

    -- Kết quả 2: so sánh các chi nhánh (toàn hệ thống)
    IF @MaCN IS NULL
    BEGIN
        SELECT XepHang = RANK() OVER (ORDER BY ISNULL(SUM(k.DoanhThu), 0) DESC),
               cn.MaCN,
               cn.TenCN,
               SoHoaDon       = ISNULL(SUM(k.SoHoaDon), 0),
               TongTien       = ISNULL(SUM(k.TongTien), 0),
               GiamGia        = ISNULL(SUM(k.GiamGia), 0),
               DoanhThuThucTe = ISNULL(SUM(k.DoanhThu), 0),
               TyTrongPhanTram = CAST(100.0 * ISNULL(SUM(k.DoanhThu), 0)
                                      / NULLIF(SUM(SUM(k.DoanhThu)) OVER (), 0) AS DECIMAL(5, 2))
        FROM dbo.CHI_NHANH cn
        LEFT JOIN #KetQua k ON k.MaCN = cn.MaCN
        GROUP BY cn.MaCN, cn.TenCN
        ORDER BY XepHang, cn.MaCN;
    END;
END;
GO

/* --- 3.5.2. sp_TopGoiDichVuBanChay -------------------------------------------
   @MaCN    : NULL = toàn hệ thống, hoặc mã một chi nhánh
   @TopN    : số dòng lấy (mặc định 10)
   @SoThang : cửa sổ thời gian tính lùi, mặc định 6 tháng
   @DenNgay : ngày kết thúc của cửa sổ, mặc định hôm nay. Tham số này thêm ngoài đề
              để đo hiệu năng lặp lại được trên cùng một cửa sổ cố định.
   Cửa sổ là [@DenNgay + 1 ngày - @SoThang tháng, @DenNgay + 1 ngày).
   Gói và sản phẩm xếp chung một bảng. DoanhThu = tổng ThanhTien của dòng chi tiết
   (chưa trừ giảm giá cấp hóa đơn, vì giảm giá không được phân bổ xuống từng dòng).
   SoLuotMua = số dòng hóa đơn; SoLuongBan = tổng SoLuong. */
CREATE OR ALTER PROCEDURE dbo.sp_TopGoiDichVuBanChay
    @MaCN    VARCHAR(10) = NULL,
    @TopN    INT         = 10,
    @SoThang INT         = 6,
    @DenNgay DATE        = NULL
AS
BEGIN
    SET NOCOUNT ON;

    IF @TopN IS NULL OR @TopN <= 0
    BEGIN
        BEGIN RAISERROR(N'Lỗi: @TopN phải lớn hơn 0.', 16, 1); RETURN; END; -- Kiểm tra tham số đầu vào
    END;

    IF @SoThang IS NULL OR @SoThang <= 0
    BEGIN
        BEGIN RAISERROR(N'Lỗi: @SoThang phải lớn hơn 0.', 16, 1); RETURN; END; -- Kiểm tra tham số đầu vào
    END;

    IF @MaCN IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dbo.CHI_NHANH WHERE MaCN = @MaCN)
    BEGIN
        BEGIN RAISERROR(N'Lỗi: Chi nhánh không tồn tại.', 16, 1); RETURN; END; -- Toàn vẹn khóa ngoại (FK)
    END;

    DECLARE @Den DATETIME2 = DATEADD(DAY, 1, CAST(ISNULL(@DenNgay, CAST(SYSDATETIME() AS DATE)) AS DATETIME2));
    DECLARE @Tu  DATETIME2 = DATEADD(MONTH, -@SoThang, @Den);

    WITH Ban AS (
        SELECT c.MaGoi,
               c.MaSP,
               SoLuotMua  = COUNT(*),
               SoLuongBan = SUM(c.SoLuong),
               DoanhThu   = SUM(c.ThanhTien)
        FROM dbo.CHI_TIET_HOA_DON c
        JOIN dbo.HOA_DON h ON h.MaHD = c.MaHD
        WHERE h.TrangThai = N'Đã thanh toán'
          AND h.NgayLap >= @Tu
          AND h.NgayLap <  @Den
          AND (@MaCN IS NULL OR h.MaCN = @MaCN)
        GROUP BY c.MaGoi, c.MaSP
    )
    SELECT TOP (@TopN)
           XepHang = ROW_NUMBER() OVER (ORDER BY b.DoanhThu DESC, b.SoLuongBan DESC, b.MaGoi, b.MaSP),
           Loai    = CASE WHEN b.MaGoi IS NOT NULL THEN N'Gói dịch vụ' ELSE N'Sản phẩm' END,
           Ma      = COALESCE(b.MaGoi, b.MaSP),
           Ten     = COALESCE(g.TenGoi, s.TenSP),
           b.SoLuotMua,
           b.SoLuongBan,
           b.DoanhThu
    FROM Ban b
    LEFT JOIN dbo.GOI_DICH_VU g ON g.MaGoi = b.MaGoi
    LEFT JOIN dbo.SAN_PHAM    s ON s.MaSP  = b.MaSP
    ORDER BY b.DoanhThu DESC, b.SoLuongBan DESC, b.MaGoi, b.MaSP
    OPTION (RECOMPILE);
END;
GO


-- ============================================================================
-- PHẦN 4: LỆNH EXEC TEST & ĐO HIỆU NĂNG (SET STATISTICS TIME, IO ON)
-- ============================================================================
-- Test lát (a) và (b), toàn bộ nằm trong một giao dịch và ROLLBACK ở cuối,
-- không để lại dữ liệu.

/*
SET STATISTICS TIME ON;
SET STATISTICS IO ON;
GO

BEGIN TRANSACTION;

DECLARE @nv BIGINT, @hv BIGINT, @hd BIGINT, @tt BIGINT;

INSERT INTO CHI_NHANH (MaCN, TenCN, DiaChi, SoDienThoai, GioMoCua, GioDongCua)
VALUES ('CN_TEST', N'Chi nhánh thử', N'1 Đường Thử', '0901234567', '06:00', '22:00');

INSERT INTO NHAN_VIEN (HoTen, SoDienThoai, ChucVu, LuongCoBan, NgayVaoLam, MaCNHienTai)
VALUES (N'Thu Ngân A', '0911111111', N'Lễ tân', 8000000, '2026-01-01', 'CN_TEST');
SET @nv = SCOPE_IDENTITY();

INSERT INTO HOI_VIEN (HoTen, SoDienThoai, CCCD, NgaySinh)
VALUES (N'Hội Viên A', '0922222222', '012345678901', '2000-01-01');
SET @hv = SCOPE_IDENTITY();

INSERT INTO GOI_DICH_VU (MaGoi, TenGoi, LoaiGoi, ThoiHanThang, GiaTien)
VALUES ('G_TEST', N'Gym 3 tháng', N'Gym', 3, 1500000);

INSERT INTO SAN_PHAM (MaSP, TenSP, LoaiSP, DonViTinh, GiaBan)
VALUES ('SP_TEST', N'Nước suối', N'Đồ uống', N'Chai', 10000);

-- Kỳ vọng: TongTien = 1.500.000 + 3 x 10.000 = 1.530.000; DiemDuKien = 15
EXEC dbo.sp_TaoHoaDon
     @MaCN = 'CN_TEST', @MaNV = @nv, @MaHV = @hv,
     @GioHang = N'[{"MaGoi":"G_TEST","SoLuong":1},{"MaSP":"SP_TEST","SoLuong":3}]',
     @MaHD = @hd OUTPUT;

SELECT * FROM HOA_DON WHERE MaHD = @hd;
SELECT * FROM CHI_TIET_HOA_DON WHERE MaHD = @hd;
SELECT * FROM DANG_KY_GOI WHERE MaHD = @hd;     -- 1 dòng, 'Tạm dừng', kết thúc sau 3 tháng

-- Lát (b): thanh toán hai lần. Lần 1 chưa đủ tiền nên hóa đơn vẫn chờ.
EXEC dbo.sp_ThanhToanHoaDon @MaHD = @hd, @HinhThucTT = N'Tiền mặt', @SoTien = 500000, @MaTT = @tt OUTPUT;
SELECT TrangThai FROM HOA_DON WHERE MaHD = @hd;               -- 'Chờ thanh toán'

-- Lần 2 trả phần còn lại (1.030.000) nên Trigger chốt hóa đơn.
-- Kỳ vọng: 'Đã thanh toán', DiemCong = 15, DiemTichLuy = 15,
--          TongChiTieuNam = 1.530.000, hạng Silver
EXEC dbo.sp_ThanhToanHoaDon @MaHD = @hd, @HinhThucTT = N'Tiền mặt', @MaTT = @tt OUTPUT;
SELECT * FROM DANG_KY_GOI WHERE MaHD = @hd;                   -- 'Đang hiệu lực', bắt đầu hôm nay
SELECT * FROM LICH_SU_DIEM WHERE MaHV = @hv;                  -- 1 dòng 'Cộng' = 15
SELECT * FROM LICH_SU_HANG WHERE MaHV = @hv;                  -- 1 dòng, năm hiện tại, Silver

-- Nâng hạng: hóa đơn 14.000.000 đưa tổng chi tiêu lên 15.530.000 (>= ngưỡng Gold 15.000.000)
INSERT INTO GOI_DICH_VU (MaGoi, TenGoi, LoaiGoi, ThoiHanThang, GiaTien)
VALUES ('G_BIG', N'Gym 12 tháng', N'Gym', 12, 14000000);

DECLARE @hd2 BIGINT;
EXEC dbo.sp_TaoHoaDon
     @MaCN = 'CN_TEST', @MaNV = @nv, @MaHV = @hv,
     @GioHang = N'[{"MaGoi":"G_BIG","SoLuong":1}]',
     @MaHD = @hd2 OUTPUT;
EXEC dbo.sp_ThanhToanHoaDon @MaHD = @hd2, @HinhThucTT = N'Tiền mặt', @MaTT = @tt OUTPUT;

-- Kỳ vọng: DiemTichLuy = 15 + 140 = 155, hạng Gold; LICH_SU_HANG vẫn 1 dòng (đã cập nhật)
SELECT DiemTichLuy, TongChiTieuNam, MaHang FROM HOI_VIEN WHERE MaHV = @hv;
SELECT * FROM LICH_SU_HANG WHERE MaHV = @hv;

-- Đổi điểm: đổi 50 thì còn 105; đổi 500 phải bị từ chối (RBTV13/RBTV97).
-- Lưu ý: lỗi trong thủ tục sẽ ROLLBACK toàn bộ giao dịch test, nên để lệnh này ở cuối.
EXEC dbo.sp_DoiDiemThuong @MaHV = @hv, @SoDiemDoi = 50;
BEGIN TRY
    EXEC dbo.sp_DoiDiemThuong @MaHV = @hv, @SoDiemDoi = 500;
END TRY
BEGIN CATCH
    SELECT ERROR_NUMBER() AS Loi, ERROR_MESSAGE() AS ThongBao;   -- 50041
END CATCH;

IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;

SET STATISTICS TIME OFF;
SET STATISTICS IO OFF;
GO
*/

-- Kiểm tra lát (c): phân vùng, index và partition elimination.
/*
-- Số dòng mỗi phân vùng của HOA_DON (cột "Từ ngày" là cận dưới của phân vùng)
SELECT p.partition_number AS [Phân vùng],
       CAST(prv.value AS DATETIME2(0)) AS [Từ ngày],
       p.rows AS [Số dòng]
FROM sys.partitions p
JOIN sys.indexes i ON i.object_id = p.object_id AND i.index_id = p.index_id
JOIN sys.partition_schemes ps ON ps.data_space_id = i.data_space_id
LEFT JOIN sys.partition_range_values prv
       ON prv.function_id = ps.function_id AND prv.boundary_id = p.partition_number - 1
WHERE p.object_id = OBJECT_ID(N'dbo.HOA_DON') AND p.index_id = 1
ORDER BY p.partition_number;

-- Danh sách index của 3 bảng và loại/điều kiện lọc
SELECT OBJECT_NAME(i.object_id) AS [Bảng], i.name AS [Index], i.type_desc AS [Loại],
       i.is_unique, i.has_filter, i.filter_definition, ds.name AS [Lưu tại]
FROM sys.indexes i
JOIN sys.data_spaces ds ON ds.data_space_id = i.data_space_id
WHERE i.object_id IN (OBJECT_ID(N'dbo.HOA_DON'), OBJECT_ID(N'dbo.CHI_TIET_HOA_DON'), OBJECT_ID(N'dbo.THANH_TOAN'))
  AND i.type > 0
ORDER BY OBJECT_NAME(i.object_id), i.index_id;

-- Bật Actual Execution Plan rồi chạy: kỳ vọng Index Seek/Scan trên
-- IX_HOA_DON_BaoCaoDoanhThu và "Actual Partition Count" = 1 (chỉ đọc 2025 Q3)
SET STATISTICS IO ON;
SELECT MaCN, SUM(ThanhTien) AS DoanhThu, SUM(GiamGia) AS GiamGia, SUM(ThanhTien + GiamGia) AS TongTien
FROM dbo.HOA_DON
WHERE TrangThai = N'Đã thanh toán'
  AND NgayLap >= '2025-07-01' AND NgayLap < '2025-10-01'
GROUP BY MaCN;
SET STATISTICS IO OFF;
*/

-- ============================================================================
-- ĐO HIỆU NĂNG (lát d). Chạy từng khối một, chỉ trên máy phát triển.
-- THỨ TỰ: (1) chưa chạy Phần 1 -> đo "TRƯỚC"; (2) chạy Phần 1 -> đo "SAU".
-- Bật Actual Execution Plan (Ctrl+M) trước khi chạy để chụp hình kế hoạch.
-- ============================================================================

-- Vấn đề 3 - KB08: lặp lại đúng các lệnh này ở trạng thái trước và sau.
-- Cửa sổ ngày cố định để hai lần đo so sánh được với nhau.
/*
SET STATISTICS IO ON;
SET STATISTICS TIME ON;
GO
CHECKPOINT;
DBCC DROPCLEANBUFFERS;   -- đo "cold cache"; bỏ dòng này nếu không có quyền
GO
EXEC dbo.sp_BaoCaoDoanhThu @MaCN = NULL,    @TuNgay = '2025-01-01', @DenNgay = '2025-12-31', @TheoLoai = 'THANG';
EXEC dbo.sp_BaoCaoDoanhThu @MaCN = 'CN001', @TuNgay = '2025-07-01', @DenNgay = '2025-09-30', @TheoLoai = 'NGAY';
EXEC dbo.sp_BaoCaoDoanhThu @MaCN = NULL,    @TuNgay = '2024-01-01', @DenNgay = '2026-10-31', @TheoLoai = 'QUY';
EXEC dbo.sp_TopGoiDichVuBanChay @MaCN = NULL,    @TopN = 10, @SoThang = 6, @DenNgay = '2026-10-31';
EXEC dbo.sp_TopGoiDichVuBanChay @MaCN = 'CN001', @TopN = 5,  @SoThang = 6, @DenNgay = '2026-10-31';
GO
SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO
*/

-- Vấn đề 4 - Khối A: một lần "cách cũ" (tính lại 12 tháng hóa đơn của một hội viên).
-- Chụp STATISTICS IO / TIME của lệnh SELECT này.
/*
SET STATISTICS IO ON;
SET STATISTICS TIME ON;
SELECT TongChiTieuNam = ISNULL(SUM(ThanhTien), 0),
       DiemTichLuy    = ISNULL(SUM(dbo.fn_TinhDiemLoyalty(ThanhTien)), 0)
FROM dbo.HOA_DON
WHERE MaHV = 12345
  AND TrangThai = N'Đã thanh toán'
  AND NgayLap >= DATEADD(MONTH, -12, SYSDATETIME());
SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
*/

-- Vấn đề 4 - Khối B: một lần "cách mới" (thanh toán, Trigger cộng dồn O(1)).
-- Chụp STATISTICS IO / TIME của lệnh sp_ThanhToanHoaDon. Có ROLLBACK nên không để lại dữ liệu.
/*
BEGIN TRANSACTION;
DECLARE @nv BIGINT, @cn VARCHAR(10), @hd BIGINT;
SELECT TOP (1) @nv = MaNV, @cn = MaCNHienTai
FROM dbo.NHAN_VIEN WHERE ChucVu = N'Nhân viên bán hàng' ORDER BY MaNV;

EXEC dbo.sp_TaoHoaDon @MaCN = @cn, @MaNV = @nv, @MaHV = 12345,
     @GioHang = N'[{"MaGoi":"GOI02","SoLuong":1}]', @MaHD = @hd OUTPUT, @TraKetQua = 0;

SET STATISTICS IO ON;
SET STATISTICS TIME ON;
EXEC dbo.sp_ThanhToanHoaDon @MaHD = @hd, @HinhThucTT = N'Tiền mặt', @TraKetQua = 0;
SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;

SELECT DiemTichLuy, TongChiTieuNam, MaHang FROM dbo.HOI_VIEN WHERE MaHV = 12345;
ROLLBACK TRANSACTION;
*/

-- Vấn đề 4 - Khối C: 1.000 lần mỗi cách, đo tổng thời gian.
-- Cách cũ chỉ đo phần "tính lại"; cách mới đo TRỌN gói thanh toán (ghi THANH_TOAN +
-- Trigger + cộng điểm + nâng hạng). Nếu cách mới vẫn nhanh hơn thì kết luận càng chắc.
-- Lưu ý: chi phí cách cũ phụ thuộc trạng thái vật lý của HOA_DON (chưa/đã phân vùng).
-- Toàn bộ nằm trong một giao dịch và ROLLBACK ở cuối.
/*
SET NOCOUNT ON;
BEGIN TRANSACTION;

DECLARE @nv BIGINT, @cn VARCHAR(10);
SELECT TOP (1) @nv = MaNV, @cn = MaCNHienTai
FROM dbo.NHAN_VIEN WHERE ChucVu = N'Nhân viên bán hàng' ORDER BY MaNV;

CREATE TABLE #HV (STT INT IDENTITY(1,1) PRIMARY KEY, MaHV BIGINT NOT NULL, MaHD BIGINT NULL);
INSERT INTO #HV (MaHV)
SELECT TOP (1000) MaHV FROM dbo.HOI_VIEN WHERE TrangThai = N'Hoạt động' ORDER BY MaHV;

DECLARE @i INT = 1, @n INT = (SELECT COUNT(*) FROM #HV), @hv BIGINT, @hd BIGINT;
DECLARE @t0 DATETIME2, @x DECIMAL(18, 2);

-- Chuẩn bị (không tính giờ): mỗi hội viên một hóa đơn chờ thanh toán, gói GOI02 (1.500.000 đ)
WHILE @i <= @n
BEGIN
    SELECT @hv = MaHV FROM #HV WHERE STT = @i;
    EXEC dbo.sp_TaoHoaDon @MaCN = @cn, @MaNV = @nv, @MaHV = @hv,
         @GioHang = N'[{"MaGoi":"GOI02","SoLuong":1}]', @MaHD = @hd OUTPUT, @TraKetQua = 0;
    UPDATE #HV SET MaHD = @hd WHERE STT = @i;
    SET @i += 1;
END;

-- Cách cũ: tính lại 12 tháng hóa đơn cho từng hội viên
SET @t0 = SYSDATETIME();
SET @i = 1;
WHILE @i <= @n
BEGIN
    SELECT @hv = MaHV FROM #HV WHERE STT = @i;
    SELECT @x = SUM(ThanhTien)
    FROM dbo.HOA_DON
    WHERE MaHV = @hv AND TrangThai = N'Đã thanh toán' AND NgayLap >= DATEADD(MONTH, -12, SYSDATETIME());
    SET @i += 1;
END;
PRINT CONCAT(N'Cách cũ - tính lại 12 tháng x ', @n, N' lần: ', DATEDIFF(MILLISECOND, @t0, SYSDATETIME()), N' ms');

-- Cách mới: thanh toán qua Trigger
SET @t0 = SYSDATETIME();
SET @i = 1;
WHILE @i <= @n
BEGIN
    SELECT @hd = MaHD FROM #HV WHERE STT = @i;
    EXEC dbo.sp_ThanhToanHoaDon @MaHD = @hd, @HinhThucTT = N'Tiền mặt', @TraKetQua = 0;
    SET @i += 1;
END;
PRINT CONCAT(N'Cách mới - thanh toán + Trigger x ', @n, N' lần: ', DATEDIFF(MILLISECOND, @t0, SYSDATETIME()), N' ms');

-- Kiểm tra: kỳ vọng 1000 hóa đơn đã thanh toán và 1000 dòng cộng điểm mới
SELECT DaThanhToan = COUNT(*)
FROM dbo.HOA_DON h JOIN #HV v ON v.MaHD = h.MaHD
WHERE h.TrangThai = N'Đã thanh toán';

IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
DROP TABLE IF EXISTS #HV;
*/