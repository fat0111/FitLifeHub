USE FitLifeHub;
GO

SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

/* ============================================================================
   FILE        : 05_VanDe3_Log_BaoCao.sql
   DỰ ÁN       : FitLife Hub - Quản lý chuỗi phòng tập (CSC12002)
   PHỤ TRÁCH   : Thành viên 1 (TV1)
   VẤN ĐỀ 3    : Phân vùng bảng CHECK_IN (Partitioning) & Tối ưu Báo cáo lấp đầy
   MÔ TẢ       :
     - Tạo Partition Function pf_CheckIn_TheoThang (RANGE RIGHT theo tháng)
     - Tạo Partition Scheme ps_CheckIn_TheoThang ánh xạ vào [PRIMARY]
       (Lưu ý: ALL TO ([PRIMARY]) chia bảng thành các phân vùng logic/B-Tree
        độc lập trên cùng filegroup [PRIMARY], chưa phân tán qua nhiều filegroup vật lý)
     - Chuyển đổi CHECK_IN sang lưu trữ phân vùng:
       + Clustered Index phân vùng trên (ThoiGianVao, MaCheckIn)
       + Primary Key NONCLUSTERED (MaCheckIn, ThoiGianVao) aligned trên Scheme
       + Unique Index toàn cục UQ_CHECK_IN_MaCheckIn_Global trên (MaCheckIn)
         để bảo đảm tính duy nhất toàn cục của MaCheckIn qua mọi phân vùng
     - Tạo Covering Index IX_CHECK_IN_BaoCaoLapDay phục vụ báo cáo KB02, KB03
     - Cài đặt KB02 (sp_TraCuuCheckInTrongNgay) & KB03 (sp_ThongKeTyLeLapDay)
============================================================================ */

-- ============================================================================
-- PHẦN 1: PARTITION & INDEX
-- ============================================================================

-- 1. Dọn dẹp các Index phụ thuộc trước khi chuyển đổi cấu trúc phân vùng (Idempotent)
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_CHECK_IN_BaoCaoLapDay' AND object_id = OBJECT_ID('dbo.CHECK_IN'))
    DROP INDEX IX_CHECK_IN_BaoCaoLapDay ON dbo.CHECK_IN;
GO

IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_CHECK_IN_DangMo' AND object_id = OBJECT_ID('dbo.CHECK_IN'))
    DROP INDEX IX_CHECK_IN_DangMo ON dbo.CHECK_IN;
GO

IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UQ_CHECK_IN_MaCheckIn_Global' AND object_id = OBJECT_ID('dbo.CHECK_IN'))
    DROP INDEX UQ_CHECK_IN_MaCheckIn_Global ON dbo.CHECK_IN;
GO

-- Đưa bảng CHECK_IN về dạng chưa phân vùng nếu script được chạy lại nhiều lần
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'PK_CHECK_IN' AND object_id = OBJECT_ID('dbo.CHECK_IN'))
    ALTER TABLE dbo.CHECK_IN DROP CONSTRAINT PK_CHECK_IN;
GO

IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'CIX_CHECK_IN_ThoiGianVao' AND object_id = OBJECT_ID('dbo.CHECK_IN'))
    DROP INDEX CIX_CHECK_IN_ThoiGianVao ON dbo.CHECK_IN WITH (MOVE TO [PRIMARY]);
GO

IF EXISTS (
    SELECT 1
    FROM sys.indexes i
    INNER JOIN sys.data_spaces ds ON i.data_space_id = ds.data_space_id
    WHERE i.object_id = OBJECT_ID('dbo.CHECK_IN')
      AND i.index_id = 0
      AND ds.name = 'ps_CheckIn_TheoThang'
)
BEGIN
    CREATE CLUSTERED INDEX CIX_Temp_MovePrimary ON dbo.CHECK_IN (MaCheckIn) ON [PRIMARY];
    DROP INDEX CIX_Temp_MovePrimary ON dbo.CHECK_IN;
END;
GO

IF EXISTS (SELECT 1 FROM sys.partition_schemes WHERE name = 'ps_CheckIn_TheoThang')
    DROP PARTITION SCHEME ps_CheckIn_TheoThang;
GO

IF EXISTS (SELECT 1 FROM sys.partition_functions WHERE name = 'pf_CheckIn_TheoThang')
    DROP PARTITION FUNCTION pf_CheckIn_TheoThang;
GO

-- 2. Tạo Partition Function theo tháng (RANGE RIGHT trên DATETIME2)
--    41 mốc ranh giới đầu tháng từ 02/2024 đến 06/2027 -> 42 phân vùng độc lập:
--    P1 (< 2024-02-01), P2..P41 (mỗi tháng 1 phân vùng), P42 (>= 2027-06-01).
CREATE PARTITION FUNCTION pf_CheckIn_TheoThang (DATETIME2)
AS RANGE RIGHT FOR VALUES (
    '2024-02-01T00:00:00', '2024-03-01T00:00:00', '2024-04-01T00:00:00', '2024-05-01T00:00:00',
    '2024-06-01T00:00:00', '2024-07-01T00:00:00', '2024-08-01T00:00:00', '2024-09-01T00:00:00',
    '2024-10-01T00:00:00', '2024-11-01T00:00:00', '2024-12-01T00:00:00',
    '2025-01-01T00:00:00', '2025-02-01T00:00:00', '2025-03-01T00:00:00', '2025-04-01T00:00:00',
    '2025-05-01T00:00:00', '2025-06-01T00:00:00', '2025-07-01T00:00:00', '2025-08-01T00:00:00',
    '2025-09-01T00:00:00', '2025-10-01T00:00:00', '2025-11-01T00:00:00', '2025-12-01T00:00:00',
    '2026-01-01T00:00:00', '2026-02-01T00:00:00', '2026-03-01T00:00:00', '2026-04-01T00:00:00',
    '2026-05-01T00:00:00', '2026-06-01T00:00:00', '2026-07-01T00:00:00', '2026-08-01T00:00:00',
    '2026-09-01T00:00:00', '2026-10-01T00:00:00', '2026-11-01T00:00:00', '2026-12-01T00:00:00',
    '2027-01-01T00:00:00', '2027-02-01T00:00:00', '2027-03-01T00:00:00', '2027-04-01T00:00:00',
    '2027-05-01T00:00:00', '2027-06-01T00:00:00'
);
GO

-- 3. Tạo Partition Scheme ánh xạ toàn bộ phân vùng vào Filegroup [PRIMARY]
--    (Phân vùng logic theo B-Tree trên cùng [PRIMARY] để kích hoạt Partition Elimination)
CREATE PARTITION SCHEME ps_CheckIn_TheoThang
AS PARTITION pf_CheckIn_TheoThang
ALL TO ([PRIMARY]);
GO

-- 4. Chuyển đổi bảng CHECK_IN sang lưu trữ phân vùng:
--    - Clustered Index phân vùng trên (ThoiGianVao, MaCheckIn)
--    - Khóa chính ghép (MaCheckIn, ThoiGianVao) aligned trên Scheme (đúng yêu cầu cv1.md)
--    - Unique Index toàn cục UQ_CHECK_IN_MaCheckIn_Global trên (MaCheckIn) để bảo đảm
--      tính duy nhất toàn cục của MaCheckIn trên mọi phân vùng (tránh trùng MaCheckIn khác tháng)
CREATE CLUSTERED INDEX CIX_CHECK_IN_ThoiGianVao
ON dbo.CHECK_IN (ThoiGianVao, MaCheckIn)
ON ps_CheckIn_TheoThang (ThoiGianVao);
GO

ALTER TABLE dbo.CHECK_IN
ADD CONSTRAINT PK_CHECK_IN
PRIMARY KEY NONCLUSTERED (MaCheckIn, ThoiGianVao)
ON ps_CheckIn_TheoThang (ThoiGianVao);
GO

CREATE UNIQUE NONCLUSTERED INDEX UQ_CHECK_IN_MaCheckIn_Global
ON dbo.CHECK_IN (MaCheckIn)
ON [PRIMARY];
GO

-- 5. Index 3 (Tối ưu báo cáo tỷ lệ lấp đầy & tra cứu trong ngày - KB02, KB03):
--    Composite Covering Index đồng bộ (aligned) trên Partition Scheme ps_CheckIn_TheoThang,
--    bao phủ đầy đủ MaHV và ThoiGianRa để loại bỏ hoàn toàn Key Lookup.
CREATE NONCLUSTERED INDEX IX_CHECK_IN_BaoCaoLapDay
ON dbo.CHECK_IN (MaCN, ThoiGianVao, KetQuaXacThuc)
INCLUDE (MaHV, ThoiGianRa)
ON ps_CheckIn_TheoThang (ThoiGianVao);
GO

-- 6. Tái tạo Filtered Index IX_CHECK_IN_DangMo trên [PRIMARY] (phục vụ KB01 - RBTV99 & Check-out)
--    Đặt trên 1 B-tree duy nhất giúp truy vấn theo MaHV không phải probe qua 42 partition
CREATE NONCLUSTERED INDEX IX_CHECK_IN_DangMo
ON dbo.CHECK_IN (MaHV, ThoiGianVao DESC)
INCLUDE (MaCheckIn, MaCN, KetQuaXacThuc, ThoiGianRa)
WHERE ThoiGianRa IS NULL AND KetQuaXacThuc = N'Hợp lệ'
ON [PRIMARY];
GO


-- ============================================================================
-- PHẦN 2: FUNCTION & TRIGGER
-- ============================================================================
-- Lưu ý kiến trúc:
--   Không sử dụng Trigger trên bảng CHECK_IN để bảo đảm tốc độ ghi giờ cao điểm.
--   Báo cáo tỷ lệ lấp đầy được tính toán trực tiếp qua truy vấn SARGABLE kết hợp
--   Partition Elimination và Covering Index IX_CHECK_IN_BaoCaoLapDay.


-- ============================================================================
-- PHẦN 3: STORED PROCEDURE (KỊCH BẢN 2 - KB02 & KỊCH BẢN 3 - KB03)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 3.1. KỊCH BẢN 2 (KB02) - Thủ tục sp_TraCuuCheckInTrongNgay
--      Tham số:
--        @MaCN        : Mã chi nhánh (NULL = tra cứu toàn hệ thống)
--        @Ngay        : Ngày cần tra cứu
--        @KhungGioTu  : Giờ bắt đầu (mặc định '00:00:00')
--        @KhungGioDen : Giờ kết thúc (mặc định '23:59:59')
-- ----------------------------------------------------------------------------
CREATE OR ALTER PROCEDURE dbo.sp_TraCuuCheckInTrongNgay
    @MaCN         VARCHAR(10) = NULL,
    @Ngay         DATE,
    @KhungGioTu   TIME        = '00:00:00',
    @KhungGioDen  TIME        = '23:59:59'
AS
BEGIN
    SET NOCOUNT ON;

    IF @Ngay IS NULL
    BEGIN
        RAISERROR(N'Lỗi: Tham số @Ngay không được NULL.', 16, 1); -- Kiểm tra tham số đầu vào
        RETURN;
    END;

    IF @KhungGioDen < @KhungGioTu
    BEGIN
        RAISERROR(N'Lỗi: @KhungGioDen phải lớn hơn hoặc bằng @KhungGioTu.', 16, 1); -- Kiểm tra tham số đầu vào
        RETURN;
    END;

    DECLARE @FracTu  INT = DATEPART(NANOSECOND, @KhungGioTu) / 100;
    DECLARE @FracDen INT = CASE
                               WHEN @KhungGioDen = CAST('23:59:59' AS TIME) THEN 9999999
                               ELSE DATEPART(NANOSECOND, @KhungGioDen) / 100
                           END;

    DECLARE @TuThoiDiem DATETIME2 = DATETIME2FROMPARTS(
        YEAR(@Ngay), MONTH(@Ngay), DAY(@Ngay),
        DATEPART(HOUR, @KhungGioTu), DATEPART(MINUTE, @KhungGioTu), DATEPART(SECOND, @KhungGioTu), @FracTu, 7
    );
    DECLARE @DenThoiDiem DATETIME2 = DATETIME2FROMPARTS(
        YEAR(@Ngay), MONTH(@Ngay), DAY(@Ngay),
        DATEPART(HOUR, @KhungGioDen), DATEPART(MINUTE, @KhungGioDen), DATEPART(SECOND, @KhungGioDen), @FracDen, 7
    );

    IF @MaCN IS NOT NULL
    BEGIN
        SELECT
            ci.MaCheckIn,
            ci.MaHV,
            hv.HoTen,
            hv.MaHang,
            hhv.TenHang,
            ci.MaCN,
            cn.TenCN,
            ci.ThoiGianVao,
            ci.ThoiGianRa,
            ci.MaThietBi,
            CASE
                WHEN ci.ThoiGianRa IS NULL THEN N'Đang tập'
                ELSE N'Đã ra về'
            END AS TrangThaiTap,
            CASE
                WHEN ci.ThoiGianRa IS NULL THEN DATEDIFF(MINUTE, ci.ThoiGianVao, SYSDATETIME())
                ELSE DATEDIFF(MINUTE, ci.ThoiGianVao, ci.ThoiGianRa)
            END AS ThoiLuongPhut
        FROM dbo.CHECK_IN ci
        INNER JOIN dbo.HOI_VIEN hv       ON ci.MaHV  = hv.MaHV
        INNER JOIN dbo.HANG_HOI_VIEN hhv ON hv.MaHang = hhv.MaHang
        INNER JOIN dbo.CHI_NHANH cn      ON ci.MaCN  = cn.MaCN
        WHERE ci.MaCN          = @MaCN
          AND ci.ThoiGianVao  >= @TuThoiDiem
          AND ci.ThoiGianVao  <= @DenThoiDiem
          AND ci.KetQuaXacThuc = N'Hợp lệ'
        ORDER BY ci.ThoiGianVao DESC
        OPTION (RECOMPILE);
    END
    ELSE
    BEGIN
        SELECT
            ci.MaCheckIn,
            ci.MaHV,
            hv.HoTen,
            hv.MaHang,
            hhv.TenHang,
            ci.MaCN,
            cn.TenCN,
            ci.ThoiGianVao,
            ci.ThoiGianRa,
            ci.MaThietBi,
            CASE
                WHEN ci.ThoiGianRa IS NULL THEN N'Đang tập'
                ELSE N'Đã ra về'
            END AS TrangThaiTap,
            CASE
                WHEN ci.ThoiGianRa IS NULL THEN DATEDIFF(MINUTE, ci.ThoiGianVao, SYSDATETIME())
                ELSE DATEDIFF(MINUTE, ci.ThoiGianVao, ci.ThoiGianRa)
            END AS ThoiLuongPhut
        FROM dbo.CHECK_IN ci
        INNER JOIN dbo.HOI_VIEN hv       ON ci.MaHV  = hv.MaHV
        INNER JOIN dbo.HANG_HOI_VIEN hhv ON hv.MaHang = hhv.MaHang
        INNER JOIN dbo.CHI_NHANH cn      ON ci.MaCN  = cn.MaCN
        WHERE ci.ThoiGianVao  >= @TuThoiDiem
          AND ci.ThoiGianVao  <= @DenThoiDiem
          AND ci.KetQuaXacThuc = N'Hợp lệ'
        ORDER BY ci.ThoiGianVao DESC
        OPTION (RECOMPILE);
    END;
END;
GO

-- ----------------------------------------------------------------------------
-- 3.2. KỊCH BẢN 3 (KB03) - Thủ tục sp_ThongKeTyLeLapDay
--      Tham số:
--        @MaCN               : Mã chi nhánh (NULL = toàn hệ thống)
--        @TuNgay             : Ngày bắt đầu thống kê
--        @DenNgay            : Ngày kết thúc thống kê
--        @SucChuaMoiChiNhanh : Sức chứa thiết kế mỗi ca/chi nhánh (mặc định 200)
--      Phân biệt rõ 3 chỉ số trong kết quả trả về:
--        1. TyTrongLuuLuongPhanTram      : Tỷ trọng lượt check-in theo khung giờ
--           = (SoLuotCheckIn khung giờ / Tổng SoLuotCheckIn cả 4 khung) * 100%
--        2. TyLeLapDayPhanTram           : Tỷ lệ sử dụng công suất theo lượt/ca/ngày
--           = SoLuotCheckIn * 100% / (SucChuaMoiChiNhanh * SoChiNhanh * SoNgay)
--           (Giả định công suất thiết kế mỗi khung giờ mỗi ngày = @SucChuaMoiChiNhanh/CN)
--        3. SoHienDienDongThoiTB & TyLeHienDienDongThoiPhanTram:
--           Số người hiện diện đồng thời trung bình (lấy mẫu theo từng giờ nguyên
--           trong khung giờ: Sáng 06-10h, Trưa 11-16h, Cao điểm 17-19h, Tối 20-21h;
--           điều kiện ThoiGianVao <= MocGio AND ThoiGianRa > MocGio hoặc chưa check-out
--           trong cùng ngày) chia cho sức chứa cùng thời điểm (SucChua * SoChiNhanh).
-- ----------------------------------------------------------------------------
CREATE OR ALTER PROCEDURE dbo.sp_ThongKeTyLeLapDay
    @MaCN                VARCHAR(10) = NULL,
    @TuNgay              DATE,
    @DenNgay             DATE,
    @SucChuaMoiChiNhanh  INT         = 200
AS
BEGIN
    SET NOCOUNT ON;

    IF @TuNgay IS NULL OR @DenNgay IS NULL
    BEGIN
        RAISERROR(N'Lỗi: @TuNgay và @DenNgay không được NULL.', 16, 1); -- Kiểm tra tham số đầu vào
        RETURN;
    END;

    IF @DenNgay < @TuNgay
    BEGIN
        RAISERROR(N'Lỗi: @DenNgay phải lớn hơn hoặc bằng @TuNgay.', 16, 1); -- Kiểm tra tham số đầu vào
        RETURN;
    END;

    IF @SucChuaMoiChiNhanh IS NULL OR @SucChuaMoiChiNhanh <= 0
    BEGIN
        RAISERROR(N'Lỗi: @SucChuaMoiChiNhanh phải lớn hơn 0.', 16, 1); -- Kiểm tra tham số đầu vào
        RETURN;
    END;

    DECLARE @TuThoiDiem  DATETIME2 = CAST(@TuNgay AS DATETIME2);
    DECLARE @DenThoiDiem DATETIME2 = DATEADD(NANOSECOND, -100, DATEADD(DAY, 1, CAST(@DenNgay AS DATETIME2)));
    DECLARE @SoNgay      INT       = DATEDIFF(DAY, @TuNgay, @DenNgay) + 1;
    DECLARE @SoChiNhanh  INT       = CASE
                                         WHEN @MaCN IS NOT NULL THEN 1
                                         ELSE NULLIF((SELECT COUNT(*) FROM dbo.CHI_NHANH WHERE TrangThai = N'Hoạt động'), 0)
                                     END;
    DECLARE @SucChuaTongCa BIGINT  = CAST(@SucChuaMoiChiNhanh AS BIGINT) * ISNULL(@SoChiNhanh, 1) * @SoNgay;
    DECLARE @SucChuaTucThoi BIGINT = CAST(@SucChuaMoiChiNhanh AS BIGINT) * ISNULL(@SoChiNhanh, 1);

    -- Đọc bảng CHECK_IN đúng 1 lần qua IX_CHECK_IN_BaoCaoLapDay (kích hoạt Partition Elimination)
    CREATE TABLE #CheckInTrongKy (
        ThoiGianVao DATETIME2 NOT NULL,
        ThoiGianRa  DATETIME2 NULL
    );

    IF @MaCN IS NOT NULL
    BEGIN
        INSERT INTO #CheckInTrongKy (ThoiGianVao, ThoiGianRa)
        SELECT ci.ThoiGianVao, ci.ThoiGianRa
        FROM dbo.CHECK_IN ci
        WHERE ci.MaCN          = @MaCN
          AND ci.ThoiGianVao  >= @TuThoiDiem
          AND ci.ThoiGianVao  <= @DenThoiDiem
          AND ci.KetQuaXacThuc = N'Hợp lệ'
        OPTION (RECOMPILE);
    END
    ELSE
    BEGIN
        INSERT INTO #CheckInTrongKy (ThoiGianVao, ThoiGianRa)
        SELECT ci.ThoiGianVao, ci.ThoiGianRa
        FROM dbo.CHECK_IN ci
        WHERE ci.ThoiGianVao  >= @TuThoiDiem
          AND ci.ThoiGianVao  <= @DenThoiDiem
          AND ci.KetQuaXacThuc = N'Hợp lệ'
        OPTION (RECOMPILE);
    END;

    CREATE CLUSTERED INDEX CIX_Tmp_CheckInTrongKy
    ON #CheckInTrongKy (ThoiGianVao, ThoiGianRa);

    -- 1. Thống kê số lượt check-in hợp lệ theo 4 khung giờ
    CREATE TABLE #ThongKeLuot (
        MaKhungGio TINYINT NOT NULL PRIMARY KEY,
        SoLuot     INT     NOT NULL
    );

    INSERT INTO #ThongKeLuot (MaKhungGio, SoLuot)
    SELECT
        CASE
            WHEN DATEPART(HOUR, ThoiGianVao) >= 5  AND DATEPART(HOUR, ThoiGianVao) < 11 THEN 1
            WHEN DATEPART(HOUR, ThoiGianVao) >= 11 AND DATEPART(HOUR, ThoiGianVao) < 17 THEN 2
            WHEN DATEPART(HOUR, ThoiGianVao) >= 17 AND DATEPART(HOUR, ThoiGianVao) < 20 THEN 3
            WHEN DATEPART(HOUR, ThoiGianVao) >= 20 AND CAST(ThoiGianVao AS TIME) <= CAST('22:00:00' AS TIME) THEN 4
            ELSE 0
        END AS MaKhungGio,
        COUNT(*) AS SoLuot
    FROM #CheckInTrongKy
    GROUP BY
        CASE
            WHEN DATEPART(HOUR, ThoiGianVao) >= 5  AND DATEPART(HOUR, ThoiGianVao) < 11 THEN 1
            WHEN DATEPART(HOUR, ThoiGianVao) >= 11 AND DATEPART(HOUR, ThoiGianVao) < 17 THEN 2
            WHEN DATEPART(HOUR, ThoiGianVao) >= 17 AND DATEPART(HOUR, ThoiGianVao) < 20 THEN 3
            WHEN DATEPART(HOUR, ThoiGianVao) >= 20 AND CAST(ThoiGianVao AS TIME) <= CAST('22:00:00' AS TIME) THEN 4
            ELSE 0
        END;

    -- 2. Lấy mẫu số người hiện diện đồng thời tại các mốc giờ nguyên trong từng khung giờ
    ;WITH MocGio AS (
        SELECT
            DATEADD(HOUR, g.Gio, DATEADD(DAY, d.n, CAST(@TuNgay AS DATETIME2))) AS ThoiDiemMau,
            g.MaKhungGio
        FROM (
            SELECT TOP (@SoNgay) ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) - 1 AS n
            FROM sys.all_objects a CROSS JOIN sys.all_objects b
        ) d
        CROSS JOIN (VALUES
            (6, 1), (7, 1), (8, 1), (9, 1), (10, 1),
            (11, 2), (12, 2), (13, 2), (14, 2), (15, 2), (16, 2),
            (17, 3), (18, 3), (19, 3),
            (20, 4), (21, 4)
        ) AS g(Gio, MaKhungGio)
    ),
    HienDienTaiMoc AS (
        SELECT
            m.MaKhungGio,
            m.ThoiDiemMau,
            COUNT(c.ThoiGianVao) AS SoNguoiTaiMoc
        FROM MocGio m
        LEFT JOIN #CheckInTrongKy c
            ON c.ThoiGianVao >= DATEADD(HOUR, -12, m.ThoiDiemMau)
           AND c.ThoiGianVao <= m.ThoiDiemMau
           AND (
                (c.ThoiGianRa IS NOT NULL AND c.ThoiGianRa > m.ThoiDiemMau)
                OR (c.ThoiGianRa IS NULL AND CAST(c.ThoiGianVao AS DATE) = CAST(m.ThoiDiemMau AS DATE))
               )
        GROUP BY m.MaKhungGio, m.ThoiDiemMau
    ),
    HienDienTB AS (
        SELECT
            MaKhungGio,
            AVG(CAST(SoNguoiTaiMoc AS DECIMAL(10, 2))) AS SoHienDienDongThoiTB
        FROM HienDienTaiMoc
        GROUP BY MaKhungGio
    ),
    DanhMucKhungGio AS (
        SELECT MaKhungGio, TenKhungGio
        FROM (VALUES
            (1, N'Sáng (05h-11h)'),
            (2, N'Trưa/Chiều (11h-17h)'),
            (3, N'Cao điểm (17h-20h)'),
            (4, N'Tối (20h-22h)')
        ) AS t(MaKhungGio, TenKhungGio)
    )
    SELECT
        dm.MaKhungGio,
        dm.TenKhungGio,
        ISNULL(@MaCN, N'ALL') AS MaCN,
        @TuNgay AS TuNgay,
        @DenNgay AS DenNgay,
        @SoNgay AS SoNgay,
        @SucChuaTongCa AS SucChuaThietKe,
        ISNULL(tk.SoLuot, 0) AS SoLuotCheckIn,
        CAST(ISNULL(tk.SoLuot, 0) * 100.0 / NULLIF(SUM(ISNULL(tk.SoLuot, 0)) OVER (), 0) AS DECIMAL(6, 2)) AS TyTrongLuuLuongPhanTram,
        CAST(ISNULL(tk.SoLuot, 0) * 100.0 / NULLIF(@SucChuaTongCa, 0) AS DECIMAL(8, 2)) AS TyLeLapDayPhanTram,
        CAST(ISNULL(hd.SoHienDienDongThoiTB, 0) AS DECIMAL(10, 2)) AS SoHienDienDongThoiTB,
        CAST(ISNULL(hd.SoHienDienDongThoiTB, 0) * 100.0 / NULLIF(@SucChuaTucThoi, 0) AS DECIMAL(8, 2)) AS TyLeHienDienDongThoiPhanTram
    FROM DanhMucKhungGio dm
    LEFT JOIN #ThongKeLuot tk ON dm.MaKhungGio = tk.MaKhungGio
    LEFT JOIN HienDienTB hd    ON dm.MaKhungGio = hd.MaKhungGio
    ORDER BY dm.MaKhungGio ASC;

    DROP TABLE #ThongKeLuot;
    DROP TABLE #CheckInTrongKy;
END;
GO


-- ============================================================================
-- PHẦN 4: LỆNH EXEC TEST & ĐO HIỆU NĂNG (SET STATISTICS TIME, IO ON)
-- ============================================================================
/*
-- Kiểm tra phân bổ số dòng trên các Partition của CHECK_IN
SELECT
    p.partition_number AS PartitionNumber,
    prv.value          AS BoundaryStart,
    p.rows             AS RowCountInPartition
FROM sys.partitions p
LEFT JOIN sys.partition_range_values prv
    ON prv.function_id = (SELECT function_id FROM sys.partition_functions WHERE name = 'pf_CheckIn_TheoThang')
   AND prv.boundary_id = p.partition_number - 1
WHERE p.object_id = OBJECT_ID('dbo.CHECK_IN')
  AND p.index_id IN (0, 1)
ORDER BY p.partition_number;
GO

SET STATISTICS TIME ON;
SET STATISTICS IO ON;
GO

-- 1. Kiểm thử KB02: Tra cứu danh sách check-in trong ngày tại CN001 khung giờ cao điểm
EXEC dbo.sp_TraCuuCheckInTrongNgay
    @MaCN        = 'CN001',
    @Ngay        = '2026-10-02',
    @KhungGioTu  = '17:00:00',
    @KhungGioDen = '20:00:00';
GO

-- 2. Kiểm thử KB03: Báo cáo tỷ lệ lấp đầy tại CN001 trong tháng 10/2026 (chỉ quét 1 partition)
EXEC dbo.sp_ThongKeTyLeLapDay
    @MaCN               = 'CN001',
    @TuNgay             = '2026-10-01',
    @DenNgay            = '2026-10-31',
    @SucChuaMoiChiNhanh = 200;
GO

-- 3. Kiểm thử KB03: Báo cáo tỷ lệ lấp đầy toàn hệ thống (12 chi nhánh) quý 3/2026 (chỉ quét 3 partitions)
EXEC dbo.sp_ThongKeTyLeLapDay
    @MaCN               = NULL,
    @TuNgay             = '2026-07-01',
    @DenNgay            = '2026-09-30',
    @SucChuaMoiChiNhanh = 200;
GO

SET STATISTICS TIME OFF;
SET STATISTICS IO OFF;
GO
*/
