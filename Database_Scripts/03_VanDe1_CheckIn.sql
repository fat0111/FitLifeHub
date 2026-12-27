USE FitLifeHub;
GO

SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

/* ============================================================================
   FILE        : 03_VanDe1_CheckIn.sql
   DỰ ÁN       : FitLife Hub - Quản lý chuỗi phòng tập (CSC12002)
   PHỤ TRÁCH   : Thành viên 1 (TV1)
   VẤN ĐỀ 1    : Tối ưu Check-in < 50ms trong khung giờ cao điểm (17:00 - 20:00)
   MÔ TẢ       :
     - Thiết kế Index tối ưu xác thực vào cổng (DANG_KY_GOI, CHI_NHANH_DICH_VU, CHECK_IN)
     - KHÔNG cài Trigger trên bảng CHECK_IN để tối đa hóa thông lượng INSERT
     - Cài đặt KB01: sp_XuLyCheckIn (RBTV99, RBTV100, RBTV69-72) & sp_XuLyCheckOut (RBTV52)
     - Ghi chú RBTV26 & RBTV52: Đã được cài đặt sẵn trong 01_Create_Schema.sql
============================================================================ */

-- ============================================================================
-- PHẦN 1: PARTITION & INDEX
-- ============================================================================

-- 1. Index 1 (Tối ưu xác thực vào cổng < 50ms - RBTV69):
--    Filtered Covering Index chỉ lập chỉ mục cho các đăng ký gói đang hiệu lực,
--    loại bỏ hoàn toàn các gói Hết hạn / Đã hủy / Tạm dừng khỏi cây B-Tree.
IF EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_DANG_KY_GOI_XacThucVaoCong'
      AND object_id = OBJECT_ID('dbo.DANG_KY_GOI')
)
    DROP INDEX IX_DANG_KY_GOI_XacThucVaoCong ON dbo.DANG_KY_GOI;
GO

CREATE NONCLUSTERED INDEX IX_DANG_KY_GOI_XacThucVaoCong
ON dbo.DANG_KY_GOI (MaHV, TrangThai, NgayBatDau, NgayKetThuc)
INCLUDE (MaGoi)
WHERE TrangThai = N'Đang hiệu lực';
GO

-- 2. Index 2 (Tối ưu kiểm tra dịch vụ cung cấp tại chi nhánh - RBTV70):
--    Composite Index trên (MaCN, MaDV, NgayBatDau, NgayKetThuc) giúp Index Seek
--    trực tiếp khi kiểm tra chi nhánh có cung cấp dịch vụ Gym/Yoga tại ngày quét.
IF EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_CHI_NHANH_DICH_VU_KiemTraDichVu'
      AND object_id = OBJECT_ID('dbo.CHI_NHANH_DICH_VU')
)
    DROP INDEX IX_CHI_NHANH_DICH_VU_KiemTraDichVu ON dbo.CHI_NHANH_DICH_VU;
GO

CREATE NONCLUSTERED INDEX IX_CHI_NHANH_DICH_VU_KiemTraDichVu
ON dbo.CHI_NHANH_DICH_VU (MaCN, MaDV, NgayBatDau, NgayKetThuc);
GO

-- 3. Filtered Index hỗ trợ kiểm tra RBTV99 & sp_XuLyCheckOut tức thì (< 1ms):
--    Chỉ lưu các lượt check-in hợp lệ đang mở (ThoiGianRa IS NULL),
--    tránh quét hàng trăm nghìn dòng lịch sử đã check-out.
IF EXISTS (
    SELECT 1 FROM sys.indexes
    WHERE name = 'IX_CHECK_IN_DangMo'
      AND object_id = OBJECT_ID('dbo.CHECK_IN')
)
    DROP INDEX IX_CHECK_IN_DangMo ON dbo.CHECK_IN;
GO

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
--   TUYỆT ĐỐI KHÔNG cài Trigger trên bảng CHECK_IN nhằm tối đa hóa thông lượng ghi
--   (INSERT) trong khung giờ cao điểm (17:00 - 20:00, > 10.000 lượt), tránh giữ khóa
--   (Lock) lâu trên trang dữ liệu làm vượt ngưỡng < 50ms.
--   Toàn bộ 6 RBTV động (RBTV99, RBTV100, RBTV69, RBTV70, RBTV71, RBTV72) được xử lý tập
--   trung trong Stored Procedure sp_XuLyCheckIn.


-- ============================================================================
-- PHẦN 3: STORED PROCEDURE (KỊCH BẢN 1 - KB01)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 3.1. Thủ tục sp_XuLyCheckIn
--      Tham số:
--        @MaHV         : Mã hội viên quét thẻ/QR
--        @MaCN         : Mã chi nhánh đặt cổng kiểm soát
--        @MaThietBi    : Mã thiết bị/cửa kiểm soát (tùy chọn)
--        @ThoiGianQuet : Thời điểm quét thẻ (mặc định SYSDATETIME())
--      Kiểm tra RBTV100, RBTV69, RBTV70, RBTV71, RBTV72, RBTV99; luôn ghi log vào CHECK_IN
--      (trừ trường hợp MaHV/MaCN không tồn tại vì vi phạm khóa ngoại FK).
--      Kiểm soát đồng thời RBTV99 bằng Transaction ngắn + UPDLOCK, HOLDLOCK.
-- ----------------------------------------------------------------------------
CREATE OR ALTER PROCEDURE dbo.sp_XuLyCheckIn
    @MaHV          BIGINT,
    @MaCN          VARCHAR(10),
    @MaThietBi     VARCHAR(30) = NULL,
    @ThoiGianQuet  DATETIME2   = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @StartTime     DATETIME2 = SYSDATETIME();
    DECLARE @QuetLuc       DATETIME2 = ISNULL(@ThoiGianQuet, @StartTime);
    DECLARE @NgayQuet      DATE      = CAST(@QuetLuc AS DATE);
    DECLARE @GioQuet       TIME      = CAST(@QuetLuc AS TIME);

    DECLARE @HoTenHV       NVARCHAR(100) = NULL;
    DECLARE @TrangThaiHV   NVARCHAR(20)  = NULL;
    DECLARE @NgayDangKyHV  DATETIME2     = NULL;

    DECLARE @TenCN         NVARCHAR(100) = NULL;
    DECLARE @TrangThaiCN   NVARCHAR(20)  = NULL;
    DECLARE @GioMoCua      TIME          = NULL;
    DECLARE @GioDongCua    TIME          = NULL;

    DECLARE @KetQuaXacThuc NVARCHAR(20)  = N'Từ chối';
    DECLARE @LyDo          NVARCHAR(255) = N'';
    DECLARE @MaCheckInMoi  BIGINT        = NULL;

    -- Bước 0: Kiểm tra tham số đầu vào cơ bản
    IF @MaHV IS NULL OR @MaHV <= 0 OR @MaCN IS NULL OR LTRIM(RTRIM(@MaCN)) = ''
    BEGIN
        SET @LyDo = N'Từ chối: Tham số @MaHV hoặc @MaCN không hợp lệ.'; -- Kiểm tra tham số đầu vào
        SELECT
            CAST(NULL AS BIGINT)        AS MaCheckIn,
            @MaHV                       AS MaHV,
            CAST(NULL AS NVARCHAR(100)) AS HoTen,
            @MaCN                       AS MaCN,
            CAST(NULL AS NVARCHAR(100)) AS TenCN,
            @MaThietBi                  AS MaThietBi,
            @QuetLuc                    AS ThoiGianVao,
            N'Từ chối'                  AS KetQuaXacThuc,
            @LyDo                       AS LyDo,
            CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
        RETURN;
    END;

    -- Bước 1 & 2: Mở Transaction ngay trước khi kiểm tra HOI_VIEN và CHI_NHANH
    -- Thứ tự khóa chuẩn để tránh deadlock:
    --   1. HOI_VIEN (HOLDLOCK - Shared lock giữ tới COMMIT)
    --   2. CHI_NHANH (HOLDLOCK - Shared lock giữ tới COMMIT)
    --   3. CHECK_IN (UPDLOCK, HOLDLOCK cho RBTV99 -> X khi INSERT)
    --   4. DANG_KY_GOI / GOI_DICH_VU / DICH_VU / CHI_NHANH_DICH_VU (HOLDLOCK)
    -- Lưu ý: Shared lock (HOLDLOCK) trên CHI_NHANH cho phép hàng nghìn lượt check-in
    -- cùng chi nhánh chạy song song không nghẽn nhau, đồng thời chặn UPDATE trạng thái
    -- chi nhánh/hội viên chen ngang (TOCTOU) giữa lúc kiểm tra và lúc INSERT.
    BEGIN TRY
        BEGIN TRANSACTION;

        -- Bước 1: Kiểm tra tồn tại & trạng thái Hội viên (RBTV100) với HOLDLOCK trong transaction
        SELECT
            @HoTenHV      = HoTen,
            @TrangThaiHV  = TrangThai,
            @NgayDangKyHV = NgayDangKy
        FROM dbo.HOI_VIEN WITH (HOLDLOCK)
        WHERE MaHV = @MaHV;

        IF @HoTenHV IS NULL
        BEGIN
            ROLLBACK TRANSACTION;
            SET @LyDo = N'Từ chối: Mã hội viên không tồn tại trong hệ thống.'; -- Toàn vẹn khóa ngoại (FK)
            SELECT
                CAST(NULL AS BIGINT)        AS MaCheckIn,
                @MaHV                       AS MaHV,
                CAST(NULL AS NVARCHAR(100)) AS HoTen,
                @MaCN                       AS MaCN,
                CAST(NULL AS NVARCHAR(100)) AS TenCN,
                @MaThietBi                  AS MaThietBi,
                @QuetLuc                    AS ThoiGianVao,
                N'Từ chối'                  AS KetQuaXacThuc,
                @LyDo                       AS LyDo,
                CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
            RETURN;
        END;

        -- Bước 2: Kiểm tra tồn tại & trạng thái Chi nhánh (RBTV100, RBTV71) với HOLDLOCK trong transaction
        SELECT
            @TenCN       = TenCN,
            @TrangThaiCN = TrangThai,
            @GioMoCua    = GioMoCua,
            @GioDongCua  = GioDongCua
        FROM dbo.CHI_NHANH WITH (HOLDLOCK)
        WHERE MaCN = @MaCN;

        IF @TenCN IS NULL
        BEGIN
            ROLLBACK TRANSACTION;
            SET @LyDo = N'Từ chối: Mã chi nhánh không tồn tại trong hệ thống.'; -- Toàn vẹn khóa ngoại (FK)
            SELECT
                CAST(NULL AS BIGINT)        AS MaCheckIn,
                @MaHV                       AS MaHV,
                @HoTenHV                    AS HoTen,
                @MaCN                       AS MaCN,
                CAST(NULL AS NVARCHAR(100)) AS TenCN,
                @MaThietBi                  AS MaThietBi,
                @QuetLuc                    AS ThoiGianVao,
                N'Từ chối'                  AS KetQuaXacThuc,
                @LyDo                       AS LyDo,
                CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
            RETURN;
        END;

        -- Bước 3-6: Kiểm tra các điều kiện trạng thái hồ sơ, chi nhánh và khung giờ mở cửa
        IF @TrangThaiHV <> N'Hoạt động'
        BEGIN
            SET @KetQuaXacThuc = N'Từ chối';
            SET @LyDo = N'Từ chối: Tài khoản hội viên đang ở trạng thái "' + @TrangThaiHV + N'".'; -- RBTV100
        END
        ELSE IF @QuetLuc < @NgayDangKyHV
        BEGIN
            SET @KetQuaXacThuc = N'Từ chối';
            SET @LyDo = N'Từ chối: Thời điểm check-in trước ngày đăng ký hội viên.'; -- RBTV72
        END
        ELSE IF @TrangThaiCN <> N'Hoạt động'
        BEGIN
            SET @KetQuaXacThuc = N'Từ chối';
            SET @LyDo = N'Từ chối: Chi nhánh hiện đang ở trạng thái "' + @TrangThaiCN + N'".'; -- RBTV100
        END
        ELSE IF @GioQuet < @GioMoCua OR @GioQuet > @GioDongCua
        BEGIN
            SET @KetQuaXacThuc = N'Từ chối';
            SET @LyDo = N'Từ chối: Ngoài khung giờ hoạt động của chi nhánh (' -- RBTV71
                      + CONVERT(VARCHAR(5), @GioMoCua, 108) + N' - '
                      + CONVERT(VARCHAR(5), @GioDongCua, 108) + N').';
        END
        ELSE
        BEGIN
            -- Bước 7: Kiểm tra RBTV99 với UPDLOCK + HOLDLOCK trên Filtered Index IX_CHECK_IN_DangMo
            --         Chặn 2 session đồng thời cùng tạo 2 lượt hợp lệ đang mở cho cùng @MaHV
            IF EXISTS (
                SELECT 1
                FROM dbo.CHECK_IN WITH (UPDLOCK, HOLDLOCK)
                WHERE MaHV          = @MaHV
                  AND KetQuaXacThuc = N'Hợp lệ'
                  AND ThoiGianRa    IS NULL
            )
            BEGIN
                SET @KetQuaXacThuc = N'Từ chối';
                SET @LyDo = N'Từ chối: Hội viên đang có lượt check-in hợp lệ chưa check-out.'; -- RBTV99
            END
            ELSE
            BEGIN
                -- Bước 8 & 9: Kiểm tra RBTV69 (gói Gym/Yoga hiệu lực) & RBTV70 (chi nhánh cung cấp dịch vụ)
                --             Giữ HOLDLOCK bảo đảm hiệu lực gói/dịch vụ ổn định cho tới khi INSERT hoàn tất
                DECLARE @CoGoiHopLe BIT = 0;
                DECLARE @CoDichVuCN BIT = 0;

                SELECT TOP (1)
                    @CoGoiHopLe = 1,
                    @CoDichVuCN = CASE
                        WHEN EXISTS (
                            SELECT 1
                            FROM dbo.DICH_VU dv WITH (HOLDLOCK)
                            INNER JOIN dbo.CHI_NHANH_DICH_VU cndv WITH (HOLDLOCK)
                                ON cndv.MaCN = @MaCN
                               AND cndv.MaDV = dv.MaDV
                               AND cndv.NgayBatDau <= @NgayQuet
                               AND (cndv.NgayKetThuc IS NULL OR cndv.NgayKetThuc >= @NgayQuet)
                            WHERE dv.LoaiDV    = gdv.LoaiGoi
                              AND dv.TrangThai = N'Đang cung cấp'
                        ) THEN 1
                        ELSE 0
                    END
                FROM dbo.DANG_KY_GOI dk WITH (HOLDLOCK)
                INNER JOIN dbo.GOI_DICH_VU gdv WITH (HOLDLOCK) ON dk.MaGoi = gdv.MaGoi
                WHERE dk.MaHV        = @MaHV
                  AND dk.TrangThai   = N'Đang hiệu lực'
                  AND dk.NgayBatDau <= @NgayQuet
                  AND dk.NgayKetThuc >= @NgayQuet
                  AND gdv.LoaiGoi    IN (N'Gym', N'Yoga')
                ORDER BY
                    CASE
                        WHEN EXISTS (
                            SELECT 1
                            FROM dbo.DICH_VU dv WITH (HOLDLOCK)
                            INNER JOIN dbo.CHI_NHANH_DICH_VU cndv WITH (HOLDLOCK)
                                ON cndv.MaCN = @MaCN
                               AND cndv.MaDV = dv.MaDV
                               AND cndv.NgayBatDau <= @NgayQuet
                               AND (cndv.NgayKetThuc IS NULL OR cndv.NgayKetThuc >= @NgayQuet)
                            WHERE dv.LoaiDV    = gdv.LoaiGoi
                              AND dv.TrangThai = N'Đang cung cấp'
                        ) THEN 0
                        ELSE 1
                    END ASC;

                IF @CoGoiHopLe = 0
                BEGIN
                    SET @KetQuaXacThuc = N'Từ chối';
                    SET @LyDo = N'Từ chối: Hội viên không có gói Gym/Yoga còn hiệu lực vào ngày ' -- RBTV69
                              + CONVERT(VARCHAR(10), @NgayQuet, 103) + N'.';
                END
                ELSE IF @CoDichVuCN = 0
                BEGIN
                    SET @KetQuaXacThuc = N'Từ chối';
                    SET @LyDo = N'Từ chối: Chi nhánh ' + @TenCN + N' không cung cấp dịch vụ tương ứng với gói tập của hội viên.'; -- RBTV70
                END
                ELSE
                BEGIN
                    SET @KetQuaXacThuc = N'Hợp lệ';
                    SET @LyDo = N'Hợp lệ: Cho phép mở cửa kiểm soát tại ' + @TenCN + N'.';
                END;
            END;
        END;

        -- Bước 10: Ghi nhận log vào bảng CHECK_IN (Hợp lệ hoặc Từ chối - RBTV26)
        INSERT INTO dbo.CHECK_IN (
            ThoiGianVao, ThoiGianRa, MaThietBi, KetQuaXacThuc, MaHV, MaCN
        )
        VALUES (
            @QuetLuc, NULL, @MaThietBi, @KetQuaXacThuc, @MaHV, @MaCN
        );

        IF @@ROWCOUNT <> 1
        BEGIN
            ROLLBACK TRANSACTION;
            RAISERROR(N'Lỗi hệ thống: Thao tác ghi vào CHECK_IN thất bại (ROWCOUNT <> 1).', 16, 1);
            RETURN;
        END;

        SET @MaCheckInMoi = SCOPE_IDENTITY();
        IF @MaCheckInMoi IS NULL
        BEGIN
            ROLLBACK TRANSACTION;
            RAISERROR(N'Lỗi hệ thống: Không thu được định danh bản ghi CHECK_IN mới.', 16, 1);
            RETURN;
        END;

        COMMIT TRANSACTION;

        -- Trả về kết quả xác thực tức thì kèm thời gian xử lý trong SQL Server (ms)
        SELECT
            @MaCheckInMoi  AS MaCheckIn,
            @MaHV          AS MaHV,
            @HoTenHV       AS HoTen,
            @MaCN          AS MaCN,
            @TenCN         AS TenCN,
            @MaThietBi     AS MaThietBi,
            @QuetLuc       AS ThoiGianVao,
            @KetQuaXacThuc AS KetQuaXacThuc,
            @LyDo          AS LyDo,
            CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;

        DECLARE @ErrMsg  NVARCHAR(4000) = ERROR_MESSAGE();
        DECLARE @ErrSev  INT            = ERROR_SEVERITY();
        DECLARE @ErrStat INT            = ERROR_STATE();
        RAISERROR(@ErrMsg, @ErrSev, @ErrStat);
    END CATCH;
END;
GO

-- ----------------------------------------------------------------------------
-- 3.2. Thủ tục sp_XuLyCheckOut
--      Tham số:
--        @MaHV       : Mã hội viên quét thẻ ra về
--        @ThoiGianRa : Thời điểm check-out (mặc định SYSDATETIME())
--      Tìm lượt check-in hợp lệ đang mở gần nhất và cập nhật đúng 1 dòng (RBTV52)
-- ----------------------------------------------------------------------------
CREATE OR ALTER PROCEDURE dbo.sp_XuLyCheckOut
    @MaHV        BIGINT,
    @ThoiGianRa  DATETIME2 = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @StartTime   DATETIME2     = SYSDATETIME();
    DECLARE @RaLuc       DATETIME2     = ISNULL(@ThoiGianRa, @StartTime);
    DECLARE @MaCheckIn   BIGINT        = NULL;
    DECLARE @ThoiGianVao DATETIME2     = NULL;
    DECLARE @MaCN        VARCHAR(10)   = NULL;
    DECLARE @HoTenHV     NVARCHAR(100) = NULL;

    IF @MaHV IS NULL OR @MaHV <= 0
    BEGIN
        SELECT
            CAST(NULL AS BIGINT)        AS MaCheckIn,
            @MaHV                       AS MaHV,
            CAST(NULL AS NVARCHAR(100)) AS HoTen,
            CAST(NULL AS VARCHAR(10))   AS MaCN,
            CAST(NULL AS DATETIME2)     AS ThoiGianVao,
            @RaLuc                      AS ThoiGianRa,
            N'Từ chối'                  AS KetQua,
            N'Từ chối: Mã hội viên không hợp lệ.' AS ThongBao, -- Kiểm tra tham số đầu vào
            CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
        RETURN;
    END;

    SELECT @HoTenHV = HoTen
    FROM dbo.HOI_VIEN
    WHERE MaHV = @MaHV;

    IF @HoTenHV IS NULL
    BEGIN
        SELECT
            CAST(NULL AS BIGINT)        AS MaCheckIn,
            @MaHV                       AS MaHV,
            CAST(NULL AS NVARCHAR(100)) AS HoTen,
            CAST(NULL AS VARCHAR(10))   AS MaCN,
            CAST(NULL AS DATETIME2)     AS ThoiGianVao,
            @RaLuc                      AS ThoiGianRa,
            N'Thất bại'                 AS KetQua,
            N'Lỗi: Mã hội viên không tồn tại trong hệ thống.' AS ThongBao, -- Toàn vẹn khóa ngoại (FK)
            CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
        RETURN;
    END;

    BEGIN TRY
        BEGIN TRANSACTION;

        -- Tìm lượt check-in hợp lệ đang mở gần nhất qua Filtered Index IX_CHECK_IN_DangMo
        SELECT TOP (1)
            @MaCheckIn   = MaCheckIn,
            @ThoiGianVao = ThoiGianVao,
            @MaCN        = MaCN
        FROM dbo.CHECK_IN WITH (UPDLOCK, HOLDLOCK)
        WHERE MaHV          = @MaHV
          AND KetQuaXacThuc = N'Hợp lệ'
          AND ThoiGianRa    IS NULL
        ORDER BY ThoiGianVao DESC;

        IF @MaCheckIn IS NULL
        BEGIN
            COMMIT TRANSACTION;
            SELECT
                CAST(NULL AS BIGINT)      AS MaCheckIn,
                @MaHV                     AS MaHV,
                @HoTenHV                  AS HoTen,
                CAST(NULL AS VARCHAR(10)) AS MaCN,
                CAST(NULL AS DATETIME2)   AS ThoiGianVao,
                @RaLuc                    AS ThoiGianRa,
                N'Từ chối'                AS KetQua,
                N'Không tìm thấy lượt check-in hợp lệ đang mở của hội viên.' AS ThongBao, -- RBTV99
                CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
            RETURN;
        END;

        -- Kiểm tra RBTV52: ThoiGianRa >= ThoiGianVao
        IF @RaLuc < @ThoiGianVao
        BEGIN
            ROLLBACK TRANSACTION;
            SELECT
                @MaCheckIn           AS MaCheckIn,
                @MaHV                AS MaHV,
                @HoTenHV             AS HoTen,
                @MaCN                AS MaCN,
                @ThoiGianVao         AS ThoiGianVao,
                @RaLuc               AS ThoiGianRa,
                N'Từ chối'           AS KetQua,
                N'Từ chối: Thời gian check-out không được nhỏ hơn thời gian check-in.' AS ThongBao, -- RBTV52
                CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
            RETURN;
        END;

        -- Bao gồm ThoiGianVao & ThoiGianRa IS NULL để đảm bảo chỉ cập nhật đúng 1 bản ghi mở
        -- và tận dụng Partition Elimination sau khi phân vùng
        UPDATE TOP (1) dbo.CHECK_IN
        SET ThoiGianRa = @RaLuc
        WHERE MaCheckIn   = @MaCheckIn
          AND ThoiGianVao = @ThoiGianVao
          AND ThoiGianRa  IS NULL;

        IF @@ROWCOUNT <> 1
        BEGIN
            ROLLBACK TRANSACTION;
            RAISERROR(N'Lỗi hệ thống: Không cập nhật được đúng 1 bản ghi check-out (ROWCOUNT <> 1).', 16, 1);
            RETURN;
        END;

        COMMIT TRANSACTION;

        SELECT
            @MaCheckIn    AS MaCheckIn,
            @MaHV         AS MaHV,
            @HoTenHV      AS HoTen,
            @MaCN         AS MaCN,
            @ThoiGianVao  AS ThoiGianVao,
            @RaLuc        AS ThoiGianRa,
            N'Thành công' AS KetQua,
            N'Check-out thành công. Thời gian tập: '
                + CAST(DATEDIFF(MINUTE, @ThoiGianVao, @RaLuc) AS NVARCHAR(10)) + N' phút.' AS ThongBao,
            CAST(DATEDIFF(MICROSECOND, @StartTime, SYSDATETIME()) / 1000.0 AS DECIMAL(10, 3)) AS ThoiGianXuLyMs;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;

        DECLARE @ErrMsg  NVARCHAR(4000) = ERROR_MESSAGE();
        DECLARE @ErrSev  INT            = ERROR_SEVERITY();
        DECLARE @ErrStat INT            = ERROR_STATE();
        RAISERROR(@ErrMsg, @ErrSev, @ErrStat);
    END CATCH;
END;
GO


-- ============================================================================
-- PHẦN 4: LỆNH EXEC TEST & BENCHMARK THỐNG KÊ (MIN / AVG / MEDIAN / P95 / MAX)
-- ============================================================================
/*
SET STATISTICS TIME ON;
SET STATISTICS IO ON;
GO

-- 1. Kiểm thử các RBTV cốt lõi
EXEC dbo.sp_XuLyCheckIn  @MaHV = 30001, @MaCN = 'CN001', @MaThietBi = 'GATE_CN01_01', @ThoiGianQuet = '2026-12-05T18:30:00';
EXEC dbo.sp_XuLyCheckIn  @MaHV = 30001, @MaCN = 'CN001', @MaThietBi = 'GATE_CN01_01', @ThoiGianQuet = '2026-12-05T18:35:00'; -- RBTV99
EXEC dbo.sp_XuLyCheckOut @MaHV = 30001, @ThoiGianRa = '2026-12-05T18:00:00'; -- RBTV52
EXEC dbo.sp_XuLyCheckOut @MaHV = 30001, @ThoiGianRa = '2026-12-05T20:00:00'; -- Hợp lệ
EXEC dbo.sp_XuLyCheckIn  @MaHV = 25,    @MaCN = 'CN001', @MaThietBi = 'GATE_CN01_01', @ThoiGianQuet = '2026-12-05T18:30:00'; -- RBTV100
EXEC dbo.sp_XuLyCheckIn  @MaHV = 1,     @MaCN = 'CN001', @MaThietBi = 'GATE_CN01_01', @ThoiGianQuet = '2026-12-05T18:30:00'; -- RBTV69
EXEC dbo.sp_XuLyCheckIn  @MaHV = 30002, @MaCN = 'CN001', @MaThietBi = 'GATE_CN01_01', @ThoiGianQuet = '2026-12-05T23:15:00'; -- RBTV71
GO

SET STATISTICS TIME OFF;
SET STATISTICS IO OFF;
GO

-- 2. Benchmark đa lần (50 lượt Check-in + 50 lượt Check-out) và thống kê Min / Avg / Median / P95 / Max
DECLARE @KetQuaDo TABLE (
    LoaiLenh NVARCHAR(20)   NOT NULL,
    Ms       DECIMAL(10, 3) NOT NULL
);
DECLARE @TmpIn TABLE (
    MaCheckIn BIGINT, MaHV BIGINT, HoTen NVARCHAR(100), MaCN VARCHAR(10), TenCN NVARCHAR(100),
    MaThietBi VARCHAR(30), ThoiGianVao DATETIME2, KetQuaXacThuc NVARCHAR(20), LyDo NVARCHAR(255), ThoiGianXuLyMs DECIMAL(10,3)
);
DECLARE @TmpOut TABLE (
    MaCheckIn BIGINT, MaHV BIGINT, HoTen NVARCHAR(100), MaCN VARCHAR(10),
    ThoiGianVao DATETIME2, ThoiGianRa DATETIME2, KetQua NVARCHAR(20), ThongBao NVARCHAR(255), ThoiGianXuLyMs DECIMAL(10,3)
);

DECLARE @i INT = 30010;
WHILE @i < 30060
BEGIN
    DELETE FROM @TmpIn;
    INSERT INTO @TmpIn EXEC dbo.sp_XuLyCheckIn @MaHV = @i, @MaCN = 'CN001', @MaThietBi = 'GATE_CN01_01', @ThoiGianQuet = '2026-12-05T18:15:00';
    INSERT INTO @KetQuaDo SELECT N'Check-in', ThoiGianXuLyMs FROM @TmpIn;

    DELETE FROM @TmpOut;
    INSERT INTO @TmpOut EXEC dbo.sp_XuLyCheckOut @MaHV = @i, @ThoiGianRa = '2026-12-05T19:45:00';
    INSERT INTO @KetQuaDo SELECT N'Check-out', ThoiGianXuLyMs FROM @TmpOut;

    SET @i += 1;
END;

SELECT DISTINCT
    LoaiLenh,
    COUNT(*) OVER (PARTITION BY LoaiLenh) AS SoMau,
    MIN(Ms) OVER (PARTITION BY LoaiLenh) AS MinMs,
    CAST(AVG(Ms) OVER (PARTITION BY LoaiLenh) AS DECIMAL(10,3)) AS AvgMs,
    CAST(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY Ms) OVER (PARTITION BY LoaiLenh) AS DECIMAL(10,3)) AS MedianMs,
    CAST(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY Ms) OVER (PARTITION BY LoaiLenh) AS DECIMAL(10,3)) AS P95Ms,
    MAX(Ms) OVER (PARTITION BY LoaiLenh) AS MaxMs
FROM @KetQuaDo;
GO
*/
