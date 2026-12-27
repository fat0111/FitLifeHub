USE FitLifeHub;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
GO

/* ============================================================================
   FILE        : 04_VanDe2_OverbookingPT.sql
   DỰ ÁN       : FitLife Hub - Quản lý chuỗi phòng tập (CSC12002)
   VẤN ĐỀ 2    : Chống Overbooking lịch hẹn Huấn luyện viên cá nhân (PT)
                 bằng Transaction Concurrency Control & Lock
============================================================================ */

-- ============================================================================
-- PHẦN 1: PARTITION & INDEX (Tối ưu tầng vật lý cho truy vấn kiểm tra lịch)
-- ============================================================================

-- 1. Index tối ưu kiểm tra trùng lịch Huấn luyện viên (RBTV07)
-- Giúp truy vấn tìm lịch trùng theo HLV trong sp_DatLichPT chỉ thực hiện Index Seek
DROP INDEX IF EXISTS IX_LICH_HEN_PT_ChongTrungLichHLV ON LICH_HEN_PT;
GO

CREATE NONCLUSTERED INDEX IX_LICH_HEN_PT_ChongTrungLichHLV
ON LICH_HEN_PT (MaNV, ThoiGianBatDau, ThoiGianKetThuc)
INCLUDE (MaHV, TrangThai, MaCN)
WHERE TrangThai <> N'Hủy';
GO

-- 2. Index tối ưu kiểm tra trùng lịch Hội viên (RBTV08)
-- Đảm bảo một hội viên không bị đặt 2 lịch hẹn PT chồng lấn thời gian
DROP INDEX IF EXISTS IX_LICH_HEN_PT_ChongTrungLichHV ON LICH_HEN_PT;
GO

CREATE NONCLUSTERED INDEX IX_LICH_HEN_PT_ChongTrungLichHV
ON LICH_HEN_PT (MaHV, ThoiGianBatDau, ThoiGianKetThuc)
INCLUDE (MaNV, TrangThai, MaCN)
WHERE TrangThai <> N'Hủy';
GO

-- 3. Index kiểm tra số lịch hẹn đang đặt của gói tập (Chống đặt vượt số buổi khả dụng)
DROP INDEX IF EXISTS IX_LICH_HEN_PT_KiemTraSoBuoiDat ON LICH_HEN_PT;
GO

CREATE NONCLUSTERED INDEX IX_LICH_HEN_PT_KiemTraSoBuoiDat
ON LICH_HEN_PT (MaDK, TrangThai)
WHERE TrangThai = N'Đã đặt';
GO

-- 4. Index hỗ trợ hàm tra cứu chi nhánh công tác của HLV tại thời điểm bất kỳ
DROP INDEX IF EXISTS IX_LICH_SU_CONG_TAC_TraCuuChiNhanhHLV ON LICH_SU_CONG_TAC;
GO

CREATE NONCLUSTERED INDEX IX_LICH_SU_CONG_TAC_TraCuuChiNhanhHLV
ON LICH_SU_CONG_TAC (MaNV, ChucVu, NgayBatDau, NgayKetThuc)
INCLUDE (MaCN);
GO


-- ============================================================================
-- PHẦN 2: FUNCTION & TRIGGER (Hàm nghiệp vụ bổ trợ)
-- ============================================================================

/*
   LƯU Ý KIẾN TRÚC:
   Tuyệt đối KHÔNG cài đặt Trigger kiểm tra trùng lịch trên bảng LICH_HEN_PT.
   Lý do: Khi nhiều Session đồng thời kích hoạt Trigger, việc thực hiện SELECT và UPDATE/INSERT
   bên trong Trigger dễ dẫn tới khóa dây chuyền (Cascade Lock) và hiện tượng Deadlock nghiêm trọng.
   Toàn bộ cơ chế kiểm soát đồng thời được cô lập trong Stored Procedure sp_DatLichPT với mức
   SERIALIZABLE và gợi ý khóa UPDLOCK, HOLDLOCK.
*/

-- Hàm tra cứu Mã chi nhánh nơi HLV đang công tác tại một mốc thời gian cụ thể
-- Đã bổ sung điều kiện ChucVu = N'HLV' để tránh nhận nhầm giai đoạn làm vị trí khác trong quá khứ
CREATE OR ALTER FUNCTION dbo.fn_LayChiNhanhHLV (
    @MaNV BIGINT,
    @ThoiDiem DATETIME2
)
RETURNS VARCHAR(10)
AS
BEGIN
    DECLARE @MaCN VARCHAR(10) = NULL;
    DECLARE @NgayHen DATE = CAST(@ThoiDiem AS DATE);

    SELECT TOP 1 @MaCN = MaCN
    FROM LICH_SU_CONG_TAC
    WHERE MaNV = @MaNV
      AND ChucVu = N'HLV'
      AND NgayBatDau <= @NgayHen
      AND (NgayKetThuc IS NULL OR NgayKetThuc >= @NgayHen)
    ORDER BY NgayBatDau DESC;

    RETURN @MaCN;
END;
GO


-- ============================================================================
-- PHẦN 3: STORED PROCEDURE (Nghiệp vụ Đặt lịch PT & Kiểm soát Concurrency)
-- ============================================================================

CREATE OR ALTER PROCEDURE dbo.sp_DatLichPT
    @MaHV             BIGINT,
    @MaNV             BIGINT,
    @MaCN             VARCHAR(10),
    @MaDK             BIGINT,
    @ThoiGianBatDau   DATETIME2,
    @ThoiGianKetThuc  DATETIME2,
    @WaitDelay        VARCHAR(10) = NULL -- Tham số tùy chọn: hỗ trợ mô phỏng kiểm thử đồng thời (VD: '00:00:05')
AS
BEGIN
    SET NOCOUNT ON;

    -- BẮT BUỘC: Sử dụng mức cô lập cao nhất SERIALIZABLE để kích hoạt Range Lock (khóa phạm vi)
    -- ngăn chặn hoàn toàn hiện tượng Phantom Read và Race Condition giữa 2 giao dịch đồng thời
    SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;

    BEGIN TRY
        BEGIN TRANSACTION;

        -- --------------------------------------------------------------------
        -- 1. KIỂM TRA THAM SỐ ĐẦU VÀO & TÍNH HỢP LỆ VỀ THỜI GIAN (RBTV53, RBTV101)
        -- --------------------------------------------------------------------
        -- Chặn tham số đầu vào bị NULL
        IF (@MaHV IS NULL OR @MaNV IS NULL OR @MaCN IS NULL OR @MaDK IS NULL
            OR @ThoiGianBatDau IS NULL OR @ThoiGianKetThuc IS NULL)
        BEGIN
            RAISERROR(N'Lỗi: Thông tin đặt lịch (Hội viên, HLV, Chi nhánh, Gói tập, Thời gian) không được để trống.', 16, 1); -- Kiểm tra tham số đầu vào
        END;

        IF (@ThoiGianKetThuc <= @ThoiGianBatDau)
        BEGIN
            RAISERROR(N'Lỗi: Thời gian kết thúc phải lớn hơn thời gian bắt đầu buổi tập.', 16, 1); -- RBTV53
        END;

        -- Chặn đặt lịch trong quá khứ
        IF (@ThoiGianBatDau <= SYSDATETIME())
        BEGIN
            RAISERROR(N'Lỗi: Thời gian bắt đầu buổi tập phải lớn hơn thời điểm hiện tại.', 16, 1); -- Kiểm tra tham số đầu vào
        END;

        IF (CAST(@ThoiGianBatDau AS DATE) <> CAST(@ThoiGianKetThuc AS DATE))
        BEGIN
            RAISERROR(N'Lỗi: Buổi tập PT phải bắt đầu và kết thúc trong cùng một ngày.', 16, 1); -- RBTV101
        END;

        -- Thời lượng mỗi buổi tập PT hợp lệ từ 30 phút (1800 giây) đến 180 phút (10800 giây)
        IF (DATEDIFF(SECOND, @ThoiGianBatDau, @ThoiGianKetThuc) < 1800
            OR DATEDIFF(SECOND, @ThoiGianBatDau, @ThoiGianKetThuc) > 10800)
        BEGIN
            RAISERROR(N'Lỗi: Thời lượng mỗi buổi tập PT phải từ 30 phút đến tối đa 180 phút (3 giờ).', 16, 1); -- RBTV101
        END;

        -- --------------------------------------------------------------------
        -- 2. KIỂM TRA HỘI VIÊN VÀ GÓI ĐĂNG KÝ (RBTV102, RBTV74, RBTV75, RBTV76)
        -- --------------------------------------------------------------------
        -- Kiểm tra hội viên tồn tại và đang hoạt động
        IF NOT EXISTS (
            SELECT 1 FROM HOI_VIEN 
            WHERE MaHV = @MaHV AND TrangThai = N'Hoạt động'
        )
        BEGIN
            RAISERROR(N'Lỗi: Hội viên không tồn tại hoặc tài khoản đang bị khóa/ngừng hoạt động.', 16, 1); -- RBTV102
        END;

        -- Kiểm tra gói đăng ký MaDK: phải thuộc về đúng MaHV, còn hạn, đúng loại gói 'PT', SoBuoiConLai > 0
        DECLARE @SoBuoiConLai INT;
        DECLARE @NgayBatDauGoi DATE, @NgayKetThucGoi DATE;
        DECLARE @LoaiGoi NVARCHAR(30), @TrangThaiDK NVARCHAR(20);

        SELECT 
            @SoBuoiConLai = dk.SoBuoiConLai,
            @NgayBatDauGoi = dk.NgayBatDau,
            @NgayKetThucGoi = dk.NgayKetThuc,
            @LoaiGoi = gdv.LoaiGoi,
            @TrangThaiDK = dk.TrangThai
        FROM DANG_KY_GOI dk WITH (UPDLOCK, HOLDLOCK)
        JOIN GOI_DICH_VU gdv ON dk.MaGoi = gdv.MaGoi
        WHERE dk.MaDK = @MaDK AND dk.MaHV = @MaHV;

        IF (@TrangThaiDK IS NULL)
        BEGIN
            RAISERROR(N'Lỗi: Gói đăng ký không tồn tại hoặc không thuộc quyền sở hữu của hội viên này.', 16, 1); -- RBTV75
        END;

        IF (@LoaiGoi <> N'PT')
        BEGIN
            RAISERROR(N'Lỗi: Gói dịch vụ đăng ký không phải là gói tập với Huấn luyện viên (PT).', 16, 1); -- RBTV74
        END;

        IF (@TrangThaiDK <> N'Đang hiệu lực')
        BEGIN
            RAISERROR(N'Lỗi: Gói tập không ở trạng thái [Đang hiệu lực].', 16, 1); -- RBTV76
        END;

        DECLARE @NgayHen DATE = CAST(@ThoiGianBatDau AS DATE);
        IF (@NgayHen < @NgayBatDauGoi OR @NgayHen > @NgayKetThucGoi)
        BEGIN
            RAISERROR(N'Lỗi: Thời điểm đặt lịch nằm ngoài thời hạn hiệu lực của gói tập.', 16, 1); -- RBTV76
        END;

        IF (@SoBuoiConLai IS NULL OR @SoBuoiConLai <= 0)
        BEGIN
            RAISERROR(N'Lỗi: Gói tập PT đã hết số buổi khả dụng (SoBuoiConLai = 0).', 16, 1); -- RBTV76
        END;

        -- KIỂM TRA SỐ BUỔI KHẢ DỤNG THỰC TẾ:
        -- Khóa và đếm số lịch hẹn đang ở trạng thái N'Đã đặt' (chờ tập) của gói này
        -- để ngăn chặn việc đặt vượt số buổi còn lại của gói
        DECLARE @SoLichDangDat INT = 0;
        SELECT @SoLichDangDat = COUNT(*)
        FROM LICH_HEN_PT WITH (UPDLOCK, HOLDLOCK)
        WHERE MaDK = @MaDK AND TrangThai = N'Đã đặt';

        IF (@SoLichDangDat >= @SoBuoiConLai)
        BEGIN
            RAISERROR(N'Lỗi: Số lượng lịch hẹn đang đặt đã đạt tối đa số buổi còn lại của gói tập.', 16, 1); -- RBTV76
        END;

        -- --------------------------------------------------------------------
        -- 3. KIỂM TRA HUẤN LUYỆN VIÊN (RBTV73, RBTV77, RBTV102)
        -- --------------------------------------------------------------------
        IF NOT EXISTS (
            SELECT 1 FROM NHAN_VIEN 
            WHERE MaNV = @MaNV 
              AND ChucVu = N'HLV' 
              AND TrangThai = N'Đang làm'
        )
        BEGIN
            RAISERROR(N'Lỗi: Nhân viên không tồn tại, không phải là HLV hoặc không ở trạng thái [Đang làm].', 16, 1); -- RBTV73, RBTV102
        END;

        -- Kiểm tra HLV có đang công tác tại chi nhánh được chọn tại thời điểm hẹn hay không (đã lọc ChucVu = N'HLV')
        DECLARE @MaCN_HLV VARCHAR(10) = dbo.fn_LayChiNhanhHLV(@MaNV, @ThoiGianBatDau);
        IF (@MaCN_HLV IS NULL OR @MaCN_HLV <> @MaCN)
        BEGIN
            RAISERROR(N'Lỗi: Huấn luyện viên không công tác tại chi nhánh này vào thời điểm đặt lịch.', 16, 1); -- RBTV77
        END;

        -- --------------------------------------------------------------------
        -- 4. KIỂM TRA CHI NHÁNH & GIỜ HOẠT ĐỘNG (RBTV78, RBTV102)
        -- --------------------------------------------------------------------
        DECLARE @GioMoCua TIME, @GioDongCua TIME, @TrangThaiCN NVARCHAR(20);
        SELECT 
            @GioMoCua = GioMoCua,
            @GioDongCua = GioDongCua,
            @TrangThaiCN = TrangThai
        FROM CHI_NHANH
        WHERE MaCN = @MaCN;

        IF (@TrangThaiCN IS NULL OR @TrangThaiCN <> N'Hoạt động')
        BEGIN
            RAISERROR(N'Lỗi: Chi nhánh không tồn tại hoặc đang tạm ngưng / đóng cửa.', 16, 1); -- RBTV78, RBTV102
        END;

        -- Kiểm tra chi nhánh có cung cấp dịch vụ PT tại thời điểm này không
        IF NOT EXISTS (
            SELECT 1 
            FROM CHI_NHANH_DICH_VU cndv
            JOIN DICH_VU dv ON cndv.MaDV = dv.MaDV
            WHERE cndv.MaCN = @MaCN
              AND dv.LoaiDV = N'PT'
              AND dv.TrangThai = N'Đang cung cấp'
              AND cndv.NgayBatDau <= @NgayHen
              AND (cndv.NgayKetThuc IS NULL OR cndv.NgayKetThuc >= @NgayHen)
        )
        BEGIN
            RAISERROR(N'Lỗi: Chi nhánh hiện không cung cấp dịch vụ Huấn luyện viên cá nhân (PT).', 16, 1); -- RBTV78
        END;

        -- Kiểm tra khung giờ hẹn phải nằm hoàn toàn trong giờ hoạt động của chi nhánh
        DECLARE @GioBatDau TIME = CAST(@ThoiGianBatDau AS TIME);
        DECLARE @GioKetThuc TIME = CAST(@ThoiGianKetThuc AS TIME);

        IF (@GioBatDau < @GioMoCua OR @GioKetThuc > @GioDongCua)
        BEGIN
            RAISERROR(N'Lỗi: Khung giờ tập phải nằm trong giờ mở cửa của chi nhánh.', 16, 1); -- RBTV78
        END;

        -- --------------------------------------------------------------------
        -- 5. CHỐNG OVERBOOKING BẰNG RANGE LOCK (RBTV07, RBTV08)
        -- Sử dụng WITH (UPDLOCK, HOLDLOCK) để giữ khóa phạm vi (Range Lock)
        -- trong mức cô lập SERIALIZABLE, ngăn ngừa hoàn toàn Phantom Read.
        -- --------------------------------------------------------------------

        -- Kiểm tra trùng lịch Huấn luyện viên (RBTV07)
        IF EXISTS (
            SELECT 1 
            FROM LICH_HEN_PT WITH (UPDLOCK, HOLDLOCK)
            WHERE MaNV = @MaNV
              AND TrangThai <> N'Hủy'
              AND ThoiGianBatDau < @ThoiGianKetThuc
              AND ThoiGianKetThuc > @ThoiGianBatDau
        )
        BEGIN
            RAISERROR(N'Lỗi: Huấn luyện viên đã có lịch hẹn khác trong khung giờ này!', 16, 1); -- RBTV07 (OVERBOOKING)
        END;

        -- Kiểm tra trùng lịch Hội viên (RBTV08)
        IF EXISTS (
            SELECT 1 
            FROM LICH_HEN_PT WITH (UPDLOCK, HOLDLOCK)
            WHERE MaHV = @MaHV
              AND TrangThai <> N'Hủy'
              AND ThoiGianBatDau < @ThoiGianKetThuc
              AND ThoiGianKetThuc > @ThoiGianBatDau
        )
        BEGIN
            RAISERROR(N'Lỗi: Hội viên đã có một lịch hẹn PT khác trùng khung giờ này!', 16, 1); -- RBTV08
        END;

        -- Nếu có yêu cầu trễ (dùng cho kịch bản mô phỏng 2 Session tranh chấp đồng thời)
        IF (@WaitDelay IS NOT NULL)
        BEGIN
            WAITFOR DELAY @WaitDelay;
        END;

        -- --------------------------------------------------------------------
        -- 6. GHI NHẬN LỊCH HẸN HỢP LỆ VÀO CƠ SỞ DỮ LIỆU
        -- --------------------------------------------------------------------
        INSERT INTO LICH_HEN_PT (
            ThoiGianBatDau,
            ThoiGianKetThuc,
            TrangThai,
            MaHV,
            MaNV,
            MaCN,
            MaDK
        )
        VALUES (
            @ThoiGianBatDau,
            @ThoiGianKetThuc,
            N'Đã đặt',
            @MaHV,
            @MaNV,
            @MaCN,
            @MaDK
        );

        DECLARE @MaLichMoi BIGINT = SCOPE_IDENTITY();

        COMMIT TRANSACTION;

        -- Trả về thông tin đặt lịch thành công
        SELECT 
            @MaLichMoi AS MaLich,
            N'Đặt lịch PT thành công' AS ThongBao,
            @MaHV AS MaHV,
            @MaNV AS MaNV,
            @MaCN AS MaCN,
            @ThoiGianBatDau AS ThoiGianBatDau,
            @ThoiGianKetThuc AS ThoiGianKetThuc;

    END TRY
    BEGIN CATCH
        IF (@@TRANCOUNT > 0)
            ROLLBACK TRANSACTION;

        DECLARE @ErrMsg NVARCHAR(4000) = ERROR_MESSAGE();
        DECLARE @ErrSeverity INT = ERROR_SEVERITY();
        DECLARE @ErrState INT = ERROR_STATE();
        IF (@ErrState = 0) SET @ErrState = 1;
        RAISERROR(@ErrMsg, @ErrSeverity, @ErrState);
    END CATCH;
END;
GO


-- ============================================================================
-- PHẦN 4: LỆNH EXEC TEST & ĐO HIỆU NĂNG (SET STATISTICS TIME, IO ON)
-- ============================================================================

/*
-- HƯỚNG DẪN KIỂM THỬ (SỬ DỤNG DỮ LIỆU BIG DATA TỪ 02_Seed_Data.sql):
-- Dữ liệu có sẵn từ 02_Seed_Data.sql:
-- - HLV: MaNV = 13 (ChucVu = N'HLV', đang công tác tại CN001).
-- - Hội viên 1: MaHV = 1, gói MaDK = 1 (GOI09 - PT, còn hạn đến 2027-12-31, 12 buổi).
-- - Hội viên 2: MaHV = 2, gói MaDK = 2 (GOI10 - PT, còn hạn đến 2027-12-31, 12 buổi).


-- 1. TEST CASE 1: ĐẶT LỊCH HẸN HỢP LỆ & ĐO LƯỜNG HIỆU NĂNG
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET STATISTICS TIME ON;
SET STATISTICS IO ON;
GO

-- Đặt lịch lúc 08:00 đến 09:00 ngày mai (trong tương lai)
DECLARE @BatDau DATETIME2 = DATEADD(HOUR, 8, CAST(CAST(DATEADD(DAY, 1, SYSDATETIME()) AS DATE) AS DATETIME2));
DECLARE @KetThuc DATETIME2 = DATEADD(HOUR, 9, CAST(CAST(DATEADD(DAY, 1, SYSDATETIME()) AS DATE) AS DATETIME2));

-- Xóa lịch hẹn cũ của khung giờ này (nếu đã test trước đó) để có thể test lại từ đầu
DELETE FROM LICH_HEN_PT 
WHERE MaNV = 13 
  AND ThoiGianBatDau = @BatDau;

EXEC dbo.sp_DatLichPT
    @MaHV = 1,
    @MaNV = 13,
    @MaCN = 'CN001',
    @MaDK = 1,
    @ThoiGianBatDau = @BatDau,
    @ThoiGianKetThuc = @KetThuc;
GO

SET STATISTICS TIME OFF;
SET STATISTICS IO OFF;
GO

-- 2. TEST CASE 2: KỊCH BẢN MÔ PHỎNG OVERBOOKING TRÊN 2 CỬA SỔ SSMS (SESSION CONCURRENCY)
---------------------------------------------------------------------------------------
-- KỊCH BẢN THỰC NGHIỆM:
-- Hội viên 1 (MaHV = 1) và Hội viên 2 (MaHV = 2) cùng đặt Huấn luyện viên MaNV = 13
-- tại chi nhánh CN001 vào khung giờ 14:00 - 15:00 ngày mốt.
-- Session 1 gửi request trước và giữ khóa trong 5 giây (@WaitDelay = '00:00:05').
-- Session 2 gửi request ngay sau đó: bị khóa phạm vi chặn lại (Blocking).
-- Khi Session 1 COMMIT, Session 2 tiếp tục và lập tức bị bắt lỗi RBTV07 (Overbooking).

---------------------------------------------------------------------------------------
-- CỬA SỔ 1 (SESSION 1) - Mở Tab mới trong SSMS và chạy:
USE FitLifeHub;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

-- Khung giờ: 14:00 - 15:00 ngày mốt
DECLARE @BatDau DATETIME2 = DATEADD(HOUR, 14, CAST(CAST(DATEADD(DAY, 2, SYSDATETIME()) AS DATE) AS DATETIME2));
DECLARE @KetThuc DATETIME2 = DATEADD(HOUR, 15, CAST(CAST(DATEADD(DAY, 2, SYSDATETIME()) AS DATE) AS DATETIME2));

-- Xóa lịch hẹn cũ của khung giờ này (nếu đã test trước đó) để luôn sẵn sàng test
DELETE FROM LICH_HEN_PT WHERE MaNV = 13 AND ThoiGianBatDau = @BatDau;

EXEC dbo.sp_DatLichPT
    @MaHV = 1,
    @MaNV = 13,
    @MaCN = 'CN001',
    @MaDK = 1,
    @ThoiGianBatDau = @BatDau,
    @ThoiGianKetThuc = @KetThuc,
    @WaitDelay = '00:00:05'; -- Giữ giao dịch trong 5 giây để kích hoạt khóa Range Lock
GO

---------------------------------------------------------------------------------------
-- CỬA SỔ 2 (SESSION 2) - Mở Tab thứ hai trong SSMS và bấm Execute ngay khi Cửa sổ 1 đang chạy:
USE FitLifeHub;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

-- CÙNG KHUNG GIỜ: 14:00 - 15:00 ngày mốt
DECLARE @BatDau DATETIME2 = DATEADD(HOUR, 14, CAST(CAST(DATEADD(DAY, 2, SYSDATETIME()) AS DATE) AS DATETIME2));
DECLARE @KetThuc DATETIME2 = DATEADD(HOUR, 15, CAST(CAST(DATEADD(DAY, 2, SYSDATETIME()) AS DATE) AS DATETIME2));

EXEC dbo.sp_DatLichPT
    @MaHV = 2,       -- Hội viên khác!
    @MaNV = 13,      -- CÙNG HUẤN LUYỆN VIÊN
    @MaCN = 'CN001',
    @MaDK = 2,
    @ThoiGianBatDau = @BatDau,
    @ThoiGianKetThuc = @KetThuc;
GO
-- KẾT QUẢ QUAN SÁT:
-- Session 2 lập tức rơi vào trạng thái Executing query... (Blocked do UPDLOCK, HOLDLOCK của Session 1).
-- Sau đúng 5 giây, khi Session 1 COMMIT thành công, Session 2 được nhả khóa và quăng ra lỗi:
-- Msg 50000: Lỗi: Huấn luyện viên đã có lịch hẹn khác trong khung giờ này! (-- RBTV07)

-- 3. TEST I/O: SO SÁNH LOGICAL READS TRƯỚC VÀ SAU TỐI ƯU (FILTERED INDEX)
---------------------------------------------------------------------------------------
USE FitLifeHub;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET STATISTICS IO ON;
SET STATISTICS TIME ON;
GO

DECLARE @BatDau DATETIME2 = DATEADD(HOUR, 8, CAST(CAST(DATEADD(DAY, 1, SYSDATETIME()) AS DATE) AS DATETIME2));
DECLARE @KetThuc DATETIME2 = DATEADD(HOUR, 9, CAST(CAST(DATEADD(DAY, 1, SYSDATETIME()) AS DATE) AS DATETIME2));

-- Trước tối ưu: truy vấn kiểm tra trùng lịch HLV cưỡng bức quét toàn bộ bảng (Clustered Index Scan)
SELECT TOP 1 1
FROM dbo.LICH_HEN_PT WITH (INDEX(0))
WHERE MaNV = 13
  AND TrangThai <> N'Hủy'
  AND ThoiGianBatDau < @KetThuc
  AND ThoiGianKetThuc > @BatDau;

-- Xóa lịch hẹn cũ của khung giờ này (nếu đã test trước đó) trước khi gọi SP
DELETE FROM LICH_HEN_PT
WHERE MaNV = 13
  AND ThoiGianBatDau = @BatDau;

-- Sau tối ưu: gọi trực tiếp sp_DatLichPT (dùng Filtered Index IX_LICH_HEN_PT_ChongTrungLichHLV -> 10 logical reads)
EXEC dbo.sp_DatLichPT
    @MaHV = 1,
    @MaNV = 13,
    @MaCN = 'CN001',
    @MaDK = 1,
    @ThoiGianBatDau = @BatDau,
    @ThoiGianKetThuc = @KetThuc;
GO

SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO
*/
