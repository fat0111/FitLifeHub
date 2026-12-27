USE FitLifeHub;
GO
SET ANSI_NULLS ON;
GO
SET QUOTED_IDENTIFIER ON;
GO

/* ============================================================================
   FILE        : 07_VanDe5_DieuChuyenNS.sql
   DỰ ÁN       : FitLife Hub - Quản lý chuỗi phòng tập (CSC12002)
   VẤN ĐỀ 5    : Quy trình Điều chuyển nhân sự & Phân bổ hoa hồng PT chính xác
                 theo lịch sử công tác quá khứ
============================================================================ */

-- ============================================================================
-- PHẦN 1: PARTITION & INDEX (Tối ưu tầng vật lý cho tra cứu công tác & hoa hồng)
-- ============================================================================

-- 1. Index tối ưu tra cứu lịch sử điều chuyển và phân bổ hoa hồng/lương theo thời gian
-- Phục vụ: sp_TinhLuongHoaHongPT kết nối giữa ngày dạy trong LICH_HEN_PT và khoảng thời gian công tác
-- Giúp SQL Server thực hiện Index Seek theo MaNV và Range Seek theo [NgayBatDau, NgayKetThuc]
DROP INDEX IF EXISTS IX_LICH_SU_CONG_TAC_DieuChuyenNS ON LICH_SU_CONG_TAC;
GO

CREATE NONCLUSTERED INDEX IX_LICH_SU_CONG_TAC_DieuChuyenNS
ON LICH_SU_CONG_TAC (MaNV, NgayBatDau, NgayKetThuc)
INCLUDE (MaCN, ChucVu, LuongCoBan);
GO

-- 2. Index tối ưu tra cứu lịch sử sử dụng buổi tập PT theo gói đăng ký
-- Phục vụ: Kiểm tra lịch sử trừ buổi tập, đối chiếu gói tập và tổng hợp số buổi đã tập
DROP INDEX IF EXISTS IX_LICH_SU_SU_DUNG_PT_TraCuuBuoiTap ON LICH_SU_SU_DUNG_PT;
GO

CREATE NONCLUSTERED INDEX IX_LICH_SU_SU_DUNG_PT_TraCuuBuoiTap
ON LICH_SU_SU_DUNG_PT (MaDK, ThoiDiemXacNhan)
INCLUDE (SoBuoiSuDung, MaLich);
GO

-- ============================================================================
-- PHẦN 2: FUNCTION & TRIGGER (Tự động hóa đồng bộ dữ liệu dẫn xuất & trừ buổi tập)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- TRIGGER 1: trg_SauKhiSuDungPT trên bảng LICH_SU_SU_DUNG_PT (AFTER INSERT)
-- Mục đích: Giải quyết RBTV68 (và RBTV24)
--   - Khi một buổi tập PT được xác nhận hoàn thành (INSERT vào LICH_SU_SU_DUNG_PT),
--     tự động trừ số buổi còn lại: DANG_KY_GOI.SoBuoiConLai = SoBuoiConLai - SoBuoiSuDung.
--   - Nếu số buổi trừ vượt quá số buổi hiện có (SoBuoiConLai < 0) -> ROLLBACK và quăng lỗi.
--   - Nếu số buổi còn lại về đúng 0 -> Tự động chuyển TrangThai sang N'Hết hạn'.
-- ----------------------------------------------------------------------------
CREATE OR ALTER TRIGGER dbo.trg_SauKhiSuDungPT
ON dbo.LICH_SU_SU_DUNG_PT
AFTER INSERT
AS
BEGIN
    SET NOCOUNT ON;

    -- Kiểm tra nếu không có dòng nào được thêm thì kết thúc
    IF NOT EXISTS (SELECT 1 FROM inserted) RETURN;

    -- BƯỚC 1: Kiểm tra tính hợp lệ về số buổi khả dụng (RBTV24, RBTV68)
    -- Gom nhóm theo MaDK để hỗ trợ xử lý nhiều dòng cùng lúc (Set-based Execution)
    IF EXISTS (
        SELECT 1
        FROM DANG_KY_GOI dk
        JOIN (
            SELECT MaDK, SUM(SoBuoiSuDung) AS TongBuoiDung
            FROM inserted
            GROUP BY MaDK
        ) i ON dk.MaDK = i.MaDK
        WHERE dk.SoBuoiConLai IS NULL
           OR (dk.SoBuoiConLai - i.TongBuoiDung) < 0
    )
    BEGIN
        RAISERROR(N'Lỗi: Số buổi sử dụng vượt quá số buổi khả dụng còn lại của gói tập.', 16, 1); -- RBTV24, RBTV68
        ROLLBACK TRANSACTION;
        RETURN;
    END;

    -- BƯỚC 2: Cập nhật trừ số buổi còn lại trên DANG_KY_GOI
    UPDATE dk
    SET 
        dk.SoBuoiConLai = dk.SoBuoiConLai - i.TongBuoiDung,
        -- Tự động chuyển trạng thái gói sang N'Hết hạn' nếu số buổi còn lại về đúng 0
        dk.TrangThai = CASE 
            WHEN (dk.SoBuoiConLai - i.TongBuoiDung) = 0 THEN N'Hết hạn'
            ELSE dk.TrangThai 
        END
    FROM DANG_KY_GOI dk
    JOIN (
        SELECT MaDK, SUM(SoBuoiSuDung) AS TongBuoiDung
        FROM inserted
        GROUP BY MaDK
    ) i ON dk.MaDK = i.MaDK;

END;
GO


-- ----------------------------------------------------------------------------
-- TRIGGER 2: trg_DongBoCongTac trên bảng LICH_SU_CONG_TAC (AFTER INSERT, UPDATE)
-- Mục đích: Giải quyết RBTV81
--   - Khi có quyết định điều chuyển nhân sự mới (thêm hoặc cập nhật bản ghi trong
--     LICH_SU_CONG_TAC có NgayKetThuc IS NULL - đợt công tác hiện hành),
--     tự động đồng bộ MaCNHienTai, ChucVu, LuongCoBan sang bảng NHAN_VIEN.
--   - Giúp bảng NHAN_VIEN luôn phản ánh đúng chi nhánh và chức vụ mới nhất mà không
--     cần viết lệnh UPDATE thủ công nhiều lần ở tầng ứng dụng.
-- ----------------------------------------------------------------------------
CREATE OR ALTER TRIGGER dbo.trg_DongBoCongTac
ON dbo.LICH_SU_CONG_TAC
AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;

    -- Chỉ kích hoạt khi có bản ghi công tác đang có hiệu lực (NgayKetThuc IS NULL)
    IF NOT EXISTS (SELECT 1 FROM inserted WHERE NgayKetThuc IS NULL) RETURN;

    -- Sử dụng CTE và ROW_NUMBER() để chọn bản ghi mới nhất của từng nhân viên
    -- (phòng ngừa trường hợp nạp dữ liệu batch có nhiều dòng cho cùng 1 nhân viên)
    ;WITH CongTacMoiNhat AS (
        SELECT 
            MaNV,
            MaCN,
            ChucVu,
            LuongCoBan,
            ROW_NUMBER() OVER(PARTITION BY MaNV ORDER BY NgayBatDau DESC, MaLSCT DESC) AS rn
        FROM inserted
        WHERE NgayKetThuc IS NULL
    )
    UPDATE nv
    SET 
        nv.MaCNHienTai = ct.MaCN,
        nv.ChucVu      = ct.ChucVu,
        nv.LuongCoBan  = ct.LuongCoBan
    FROM NHAN_VIEN nv
    JOIN CongTacMoiNhat ct ON nv.MaNV = ct.MaNV
    WHERE ct.rn = 1;

END;
GO

-- ============================================================================
-- PHẦN 3: STORED PROCEDURE (Nghiệp vụ Hoàn thành buổi tập, Điều chuyển & Tính hoa hồng)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- THỦ TỤC 1: sp_HoanThanhBuoiPT (Kịch bản 5 - KB05)
-- Mục đích: Xác nhận buổi tập PT đã hoàn thành thực tế
--   - Kiểm tra RBTV79: Lịch hẹn phải ở trạng thái N'Đã đặt'.
--   - Kiểm tra RBTV80: Thời điểm xác nhận phải >= ThoiGianBatDau của buổi tập.
--   - Cập nhật LICH_HEN_PT.TrangThai = N'Đã hoàn thành'.
--   - Thêm bản ghi vào LICH_SU_SU_DUNG_PT -> tự động kích hoạt trg_SauKhiSuDungPT trừ buổi (RBTV68).
-- ----------------------------------------------------------------------------
CREATE OR ALTER PROCEDURE dbo.sp_HoanThanhBuoiPT
    @MaLich         BIGINT,
    @SoBuoiSuDung   INT = 1,
    @GhiChu         NVARCHAR(255) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET TRANSACTION ISOLATION LEVEL READ COMMITTED;

    BEGIN TRY
        BEGIN TRANSACTION;

        -- 1. Kiểm tra tham số đầu vào (chống NULL và RBTV28)
        IF (@MaLich IS NULL)
        BEGIN
            RAISERROR(N'Lỗi: Mã lịch hẹn PT không được để trống.', 16, 1); -- Kiểm tra tham số đầu vào
        END;

        IF (@SoBuoiSuDung IS NULL OR @SoBuoiSuDung <= 0)
        BEGIN
            RAISERROR(N'Lỗi: Số buổi sử dụng phải lớn hơn 0.', 16, 1); -- RBTV28
        END;

        -- 2. Kiểm tra sự tồn tại và trạng thái của lịch hẹn (RBTV79)
        DECLARE @TrangThaiLH NVARCHAR(20);
        DECLARE @ThoiGianBatDau DATETIME2;
        DECLARE @MaDK BIGINT;
        DECLARE @MaHV BIGINT;
        DECLARE @MaNV BIGINT;

        SELECT 
            @TrangThaiLH = TrangThai,
            @ThoiGianBatDau = ThoiGianBatDau,
            @MaDK = MaDK,
            @MaHV = MaHV,
            @MaNV = MaNV
        FROM LICH_HEN_PT WITH (UPDLOCK, ROWLOCK)
        WHERE MaLich = @MaLich;

        IF (@TrangThaiLH IS NULL)
        BEGIN
            RAISERROR(N'Lỗi: Lịch hẹn PT không tồn tại.', 16, 1); -- RBTV79
        END;

        IF (@TrangThaiLH <> N'Đã đặt')
        BEGIN
            RAISERROR(N'Lỗi: Chỉ có thể xác nhận hoàn thành cho lịch hẹn đang ở trạng thái [Đã đặt].', 16, 1); -- RBTV79
        END;

        -- 3. Kiểm tra thời điểm xác nhận (RBTV80)
        -- Thời điểm xác nhận phải sau hoặc bằng thời điểm bắt đầu buổi tập
        IF (SYSDATETIME() < @ThoiGianBatDau)
        BEGIN
            RAISERROR(N'Lỗi: Không thể xác nhận hoàn thành khi buổi tập chưa diễn ra (thời điểm xác nhận phải sau hoặc bằng thời gian bắt đầu).', 16, 1); -- RBTV80
        END;

        -- 4. Cập nhật trạng thái lịch hẹn sang N'Đã hoàn thành'
        UPDATE LICH_HEN_PT
        SET TrangThai = N'Đã hoàn thành'
        WHERE MaLich = @MaLich;

        -- 5. Ghi nhận vào LICH_SU_SU_DUNG_PT
        -- Thao tác INSERT này sẽ tự động kích hoạt Trigger trg_SauKhiSuDungPT để trừ số buổi (RBTV68)
        INSERT INTO LICH_SU_SU_DUNG_PT (
            ThoiDiemXacNhan,
            SoBuoiSuDung,
            GhiChu,
            MaLich,
            MaDK
        )
        VALUES (
            SYSDATETIME(),
            @SoBuoiSuDung,
            @GhiChu,
            @MaLich,
            @MaDK
        );

        DECLARE @MaSuDungMoi BIGINT = SCOPE_IDENTITY();

        COMMIT TRANSACTION;

        -- Trả về thông tin xác nhận thành công
        SELECT 
            @MaSuDungMoi AS MaSuDung,
            @MaLich AS MaLich,
            @MaHV AS MaHV,
            @MaNV AS MaNV,
            @MaDK AS MaDK,
            @SoBuoiSuDung AS SoBuoiSuDung,
            N'Xác nhận hoàn thành buổi tập PT thành công' AS ThongBao,
            (SELECT SoBuoiConLai FROM DANG_KY_GOI WHERE MaDK = @MaDK) AS SoBuoiConLaiHienTai;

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


-- ----------------------------------------------------------------------------
-- THỦ TỤC 2: sp_DieuChuyenNhanSu (Kịch bản 6 - KB06 nhánh 1)
-- Mục đích: Luân chuyển nhân sự sang chi nhánh mới, cập nhật chức vụ/mức lương mới
--   - Kiểm tra RBTV103: Nhân viên đang làm việc và chi nhánh đích đang hoạt động.
--   - Kiểm tra RBTV82: NgayChuyen >= NgayVaoLam.
--   - Kiểm tra RBTV09, RBTV10: Đóng đợt công tác hiện tại (NgayKetThuc = NgayChuyen - 1 ngày).
--   - Kiểm tra RBTV11: Đảm bảo chi nhánh mới chưa có Quản lý chi nhánh nếu ChucVuMoi = 'Quản lý chi nhánh'.
--   - Mở đợt công tác mới trong LICH_SU_CONG_TAC -> Trigger trg_DongBoCongTac tự đồng bộ sang NHAN_VIEN (RBTV81).
-- ----------------------------------------------------------------------------
CREATE OR ALTER PROCEDURE dbo.sp_DieuChuyenNhanSu
    @MaNV           BIGINT,
    @MaCNMoi        VARCHAR(10),
    @ChucVuMoi      NVARCHAR(50),
    @LuongCoBanMoi  DECIMAL(18, 2),
    @NgayChuyen     DATE
AS
BEGIN
    SET NOCOUNT ON;
    SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;

    BEGIN TRY
        BEGIN TRANSACTION;

        -- 0. Kiểm tra tham số đầu vào không được để trống
        IF (@MaNV IS NULL OR @MaCNMoi IS NULL OR @ChucVuMoi IS NULL
            OR @LuongCoBanMoi IS NULL OR @NgayChuyen IS NULL)
        BEGIN
            RAISERROR(N'Lỗi: Thông tin điều chuyển nhân sự không được để trống.', 16, 1); -- Kiểm tra tham số đầu vào
        END;

        -- 1. Kiểm tra nhân viên tồn tại và đang làm việc (RBTV103)
        DECLARE @NgayVaoLam DATE;
        DECLARE @TrangThaiNV NVARCHAR(20);
        SELECT 
            @NgayVaoLam = NgayVaoLam,
            @TrangThaiNV = TrangThai
        FROM NHAN_VIEN WITH (UPDLOCK, ROWLOCK)
        WHERE MaNV = @MaNV;

        IF (@TrangThaiNV IS NULL)
        BEGIN
            RAISERROR(N'Lỗi: Nhân viên không tồn tại trong hệ thống.', 16, 1); -- RBTV103
        END;

        IF (@TrangThaiNV <> N'Đang làm')
        BEGIN
            RAISERROR(N'Lỗi: Không thể điều chuyển nhân sự đã tạm nghỉ hoặc nghỉ việc.', 16, 1); -- RBTV103
        END;

        -- 2. Kiểm tra chi nhánh mới (RBTV103)
        IF NOT EXISTS (
            SELECT 1 FROM CHI_NHANH 
            WHERE MaCN = @MaCNMoi AND TrangThai = N'Hoạt động'
        )
        BEGIN
            RAISERROR(N'Lỗi: Chi nhánh mới không tồn tại hoặc không ở trạng thái [Hoạt động].', 16, 1); -- RBTV103
        END;

        -- 3. Kiểm tra chức vụ và mức lương hợp lệ (RBTV45, RBTV29)
        IF (@ChucVuMoi NOT IN (N'HLV', N'Lễ tân', N'Quản lý chi nhánh', N'Nhân viên bán hàng'))
        BEGIN
            RAISERROR(N'Lỗi: Chức vụ mới không hợp lệ.', 16, 1); -- RBTV45
        END;

        IF (@LuongCoBanMoi <= 0)
        BEGIN
            RAISERROR(N'Lỗi: Lương cơ bản mới phải lớn hơn 0.', 16, 1); -- RBTV29
        END;

        -- 4. Kiểm tra ngày chuyển công tác (RBTV82)
        IF (@NgayChuyen < @NgayVaoLam)
        BEGIN
            RAISERROR(N'Lỗi: Ngày điều chuyển không được sớm hơn ngày vào làm của nhân viên.', 16, 1); -- RBTV82
        END;

        -- 5. Kiểm tra đợt công tác hiện tại (RBTV09, RBTV10)
        DECLARE @MaLSCTHienTai BIGINT;
        DECLARE @NgayBatDauHienTai DATE;
        DECLARE @MaCNHienTai VARCHAR(10);
        DECLARE @ChucVuHienTai NVARCHAR(50);
        DECLARE @LuongHienTai DECIMAL(18,2);

        SELECT TOP 1
            @MaLSCTHienTai = MaLSCT,
            @NgayBatDauHienTai = NgayBatDau,
            @MaCNHienTai = MaCN,
            @ChucVuHienTai = ChucVu,
            @LuongHienTai = LuongCoBan
        FROM LICH_SU_CONG_TAC WITH (UPDLOCK, HOLDLOCK)
        WHERE MaNV = @MaNV AND NgayKetThuc IS NULL
        ORDER BY NgayBatDau DESC;

        IF (@MaLSCTHienTai IS NOT NULL)
        BEGIN
            IF (@NgayChuyen <= @NgayBatDauHienTai)
            BEGIN
                RAISERROR(N'Lỗi: Ngày điều chuyển mới phải sau ngày bắt đầu của đợt công tác hiện tại.', 16, 1); -- RBTV09
            END;

            IF (@MaCNMoi = @MaCNHienTai AND @ChucVuMoi = @ChucVuHienTai AND @LuongCoBanMoi = @LuongHienTai)
            BEGIN
                RAISERROR(N'Lỗi: Thông tin điều chuyển (Chi nhánh, Chức vụ, Lương) không có sự thay đổi.', 16, 1); -- Kiểm tra tham số đầu vào
            END;
        END;

        -- 6. Kiểm tra RBTV11: Mỗi chi nhánh tại một thời điểm chỉ có tối đa 1 Quản lý chi nhánh
        IF (@ChucVuMoi = N'Quản lý chi nhánh')
        BEGIN
            IF EXISTS (
                SELECT 1 
                FROM LICH_SU_CONG_TAC WITH (UPDLOCK, HOLDLOCK)
                WHERE MaCN = @MaCNMoi 
                  AND ChucVu = N'Quản lý chi nhánh'
                  AND MaNV <> @MaNV
                  AND (NgayKetThuc IS NULL OR NgayKetThuc >= @NgayChuyen)
            )
            BEGIN
                RAISERROR(N'Lỗi: Chi nhánh mới đã có Quản lý chi nhánh đang công tác.', 16, 1); -- RBTV11
            END;
        END;

        -- 7. Đóng đợt công tác cũ (nếu có đợt đang mở)
        IF (@MaLSCTHienTai IS NOT NULL)
        BEGIN
            UPDATE LICH_SU_CONG_TAC
            SET NgayKetThuc = DATEADD(DAY, -1, @NgayChuyen)
            WHERE MaLSCT = @MaLSCTHienTai;
        END;

        -- 8. Mở đợt công tác mới
        -- Thao tác INSERT này sẽ tự động kích hoạt Trigger trg_DongBoCongTac để cập nhật bảng NHAN_VIEN (RBTV81)
        INSERT INTO LICH_SU_CONG_TAC (
            ChucVu,
            LuongCoBan,
            NgayBatDau,
            NgayKetThuc,
            MaNV,
            MaCN
        )
        VALUES (
            @ChucVuMoi,
            @LuongCoBanMoi,
            @NgayChuyen,
            NULL,
            @MaNV,
            @MaCNMoi
        );

        DECLARE @MaLSCTMoi BIGINT = SCOPE_IDENTITY();

        COMMIT TRANSACTION;

        -- Trả về kết quả điều chuyển thành công
        SELECT 
            @MaLSCTMoi AS MaLSCTMoi,
            @MaNV AS MaNV,
            @MaCNMoi AS MaCNMoi,
            @ChucVuMoi AS ChucVuMoi,
            @LuongCoBanMoi AS LuongCoBanMoi,
            @NgayChuyen AS NgayBatDau,
            N'Điều chuyển nhân sự thành công, đã đồng bộ thông tin sang hồ sơ nhân viên.' AS ThongBao;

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


-- ----------------------------------------------------------------------------
-- THỦ TỤC 3: sp_TinhLuongHoaHongPT (Kịch bản 6 - KB06 nhánh 2)
-- Mục đích: GIẢI QUYẾT TRIỆT ĐỂ VẤN ĐỀ 5
--   - Tính hoa hồng và lương cho từng HLV trong một tháng cụ thể.
--   - Kết nối LICH_HEN_PT với LICH_SU_CONG_TAC dựa theo mốc thời gian buổi dạy
--     rơi vào khoảng [NgayBatDau, NgayKetThuc] của đợt công tác nào để phân bổ
--     chính xác doanh thu/hoa hồng về ĐÚNG chi nhánh nơi HLV thực tế dạy lúc đó.
-- ----------------------------------------------------------------------------
CREATE OR ALTER PROCEDURE dbo.sp_TinhLuongHoaHongPT
    @Thang          INT,
    @Nam            INT,
    @MaCN           VARCHAR(10)   = NULL, -- NULL: xem toàn bộ 12 chi nhánh
    @MaNV           BIGINT        = NULL, -- NULL: xem tất cả HLV
    @TyLeHoaHong    DECIMAL(5, 2) = 0.15  -- Mặc định hoa hồng 15% doanh thu buổi dạy
AS
BEGIN
    SET NOCOUNT ON;
    SET TRANSACTION ISOLATION LEVEL READ COMMITTED;

    -- 1. Kiểm tra tham số tháng, năm và tỷ lệ hoa hồng
    IF (@Thang IS NULL OR @Nam IS NULL OR @Thang < 1 OR @Thang > 12 OR @Nam < 2000 OR @Nam > 2100)
    BEGIN
        RAISERROR(N'Lỗi: Tháng phải từ 1 đến 12 và Năm phải hợp lệ.', 16, 1); -- Kiểm tra tham số đầu vào
        RETURN;
    END;

    IF (@TyLeHoaHong IS NULL OR @TyLeHoaHong < 0 OR @TyLeHoaHong > 1)
    BEGIN
        RAISERROR(N'Lỗi: Tỷ lệ hoa hồng phải nằm trong khoảng từ 0 đến 1 (VD: 0.15 cho 15%%).', 16, 1); -- Kiểm tra tham số đầu vào
        RETURN;
    END;

    DECLARE @NgayDauThang DATE = DATEFROMPARTS(@Nam, @Thang, 1);
    DECLARE @NgayCuoiThang DATE = EOMONTH(@NgayDauThang);
    DECLARE @BatDauThang DATETIME2 = CAST(@NgayDauThang AS DATETIME2);
    DECLARE @KetThucThang DATETIME2 = DATEADD(DAY, 1, CAST(@NgayCuoiThang AS DATETIME2));

    -- 2. Truy vấn tính hoa hồng kết nối qua lịch sử công tác
    -- TRỌNG TÂM VẤN ĐỀ 5: Nối LICH_HEN_PT với LICH_SU_CONG_TAC theo điều kiện ngày dạy
    -- nằm trong [NgayBatDau, NgayKetThuc] để phân bổ buổi dạy về ĐÚNG chi nhánh công tác lúc đó
    SELECT 
        lsct.MaCN,
        cn.TenCN,
        nv.MaNV,
        nv.HoTen AS TenHLV,
        @Thang AS Thang,
        @Nam AS Nam,
        -- Lương cơ bản ghi nhận theo đợt công tác tại chi nhánh đó
        MAX(lsct.LuongCoBan) AS LuongCoBan,
        -- Tổng số buổi dạy thực tế đã hoàn thành tại chi nhánh trong tháng
        COUNT(sd.MaSuDung) AS TongSoBuoiDay,
        -- Tổng doanh thu từ các buổi dạy hoàn thành
        ISNULL(SUM(sd.SoBuoiSuDung * (gdv.GiaTien / NULLIF(gdv.SoBuoiPT, 0))), 0) AS TongDoanhThuBuoiDay,
        -- Tiền hoa hồng HLV nhận được (15% doanh thu buổi dạy)
        ISNULL(SUM(sd.SoBuoiSuDung * (gdv.GiaTien / NULLIF(gdv.SoBuoiPT, 0)) * @TyLeHoaHong), 0) AS TienHoaHong,
        -- Tổng thu nhập dự kiến tại chi nhánh = Lương cơ bản + Hoa hồng
        MAX(lsct.LuongCoBan) + ISNULL(SUM(sd.SoBuoiSuDung * (gdv.GiaTien / NULLIF(gdv.SoBuoiPT, 0)) * @TyLeHoaHong), 0) AS TongThuNhap
    FROM LICH_SU_SU_DUNG_PT sd
    JOIN LICH_HEN_PT lh ON sd.MaLich = lh.MaLich
    JOIN DANG_KY_GOI dk ON lh.MaDK = dk.MaDK
    JOIN GOI_DICH_VU gdv ON dk.MaGoi = gdv.MaGoi
    JOIN NHAN_VIEN nv ON lh.MaNV = nv.MaNV
    -- Kết nối khớp chi nhánh công tác lịch sử tại thời điểm diễn ra buổi tập
    JOIN LICH_SU_CONG_TAC lsct 
        ON lh.MaNV = lsct.MaNV
       AND CAST(lh.ThoiGianBatDau AS DATE) >= lsct.NgayBatDau
       AND (lsct.NgayKetThuc IS NULL OR CAST(lh.ThoiGianBatDau AS DATE) <= lsct.NgayKetThuc)
    JOIN CHI_NHANH cn ON lsct.MaCN = cn.MaCN
    WHERE lh.TrangThai = N'Đã hoàn thành'
      AND lh.ThoiGianBatDau >= @BatDauThang
      AND lh.ThoiGianBatDau < @KetThucThang
      AND (@MaCN IS NULL OR lsct.MaCN = @MaCN)
      AND (@MaNV IS NULL OR nv.MaNV = @MaNV)
    GROUP BY 
        lsct.MaCN,
        cn.TenCN,
        nv.MaNV,
        nv.HoTen
    ORDER BY 
        lsct.MaCN,
        TongThuNhap DESC;

END;
GO

-- ============================================================================
-- PHẦN 4: LỆNH EXEC TEST & ĐO HIỆU NĂNG (SET STATISTICS TIME, IO ON)
-- ============================================================================

/*
-- HƯỚNG DẪN KIỂM THỬ (SỬ DỤNG DỮ LIỆU BIG DATA TỪ 02_Seed_Data.sql):
-- Dữ liệu có sẵn từ 02_Seed_Data.sql:
-- - HLV: MaNV = 13 (15/01/2022–31/12/2023 công tác tại CN002 với lương 10.500.000; từ 01/01/2024 tại CN001 với lương 12.000.000).
-- - Lịch hẹn PT: 75.000 dòng (MaLich 70.001..73.000 ở trạng thái N'Đã đặt').


-- 1. TEST CASE 1: XÁC NHẬN HOÀN THÀNH BUỔI TẬP (sp_HoanThanhBuoiPT & trg_SauKhiSuDungPT)
---------------------------------------------------------------------------------------
USE FitLifeHub;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

DECLARE @MaLichTest BIGINT;
SELECT TOP 1 @MaLichTest = MaLich
FROM LICH_HEN_PT
WHERE TrangThai = N'Đã đặt'
  AND ThoiGianBatDau <= SYSDATETIME()
ORDER BY MaLich;

IF (@MaLichTest IS NOT NULL)
BEGIN
    EXEC dbo.sp_HoanThanhBuoiPT 
        @MaLich = @MaLichTest, 
        @SoBuoiSuDung = 1, 
        @GhiChu = N'Xác nhận hoàn thành buổi tập từ dữ liệu Seed';

    -- Kiểm tra kết quả: TrangThai chuyển N'Đã hoàn thành' và SoBuoiConLai giảm 1
    SELECT 
        dk.MaDK,
        dk.SoBuoiConLai,
        dk.TrangThai AS TrangThaiGoi,
        lh.MaLich,
        lh.TrangThai AS TrangThaiLichHen
    FROM DANG_KY_GOI dk
    JOIN LICH_HEN_PT lh ON dk.MaDK = lh.MaDK
    WHERE lh.MaLich = @MaLichTest;
END
ELSE
BEGIN
    PRINT N'Không còn lịch hẹn [Đã đặt] trong quá khứ để test.';
END;
GO

-- 2. TEST CASE 2: ĐIỀU CHUYỂN HLV SANG CHI NHÁNH MỚI (sp_DieuChuyenNhanSu & trg_DongBoCongTac)
---------------------------------------------------------------------------------------
USE FitLifeHub;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

DECLARE @NgayChuyenTest DATE = CAST(SYSDATETIME() AS DATE);
EXEC dbo.sp_DieuChuyenNhanSu 
    @MaNV = 13, 
    @MaCNMoi = 'CN002', 
    @ChucVuMoi = N'HLV', 
    @LuongCoBanMoi = 14000000, 
    @NgayChuyen = @NgayChuyenTest;

-- Kiểm tra kết quả: LICH_SU_CONG_TAC đóng đợt cũ/mở đợt mới và NHAN_VIEN tự đồng bộ sang CN002
SELECT MaLSCT, MaNV, MaCN, ChucVu, LuongCoBan, NgayBatDau, NgayKetThuc 
FROM LICH_SU_CONG_TAC 
WHERE MaNV = 13
ORDER BY NgayBatDau;

SELECT MaNV, HoTen, ChucVu, LuongCoBan, MaCNHienTai 
FROM NHAN_VIEN 
WHERE MaNV = 13;
GO

-- 3. TEST CASE 3: TÍNH HOA HỒNG LỊCH SỬ & ĐO LƯỜNG HIỆU NĂNG (sp_TinhLuongHoaHongPT)
---------------------------------------------------------------------------------------
USE FitLifeHub;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
SET STATISTICS TIME ON;
SET STATISTICS IO ON;
GO

-- Tháng 07/2023, HLV MaNV = 13 công tác tại CN002 (lương 10.500.000) -> phân bổ đúng về CN002
EXEC dbo.sp_TinhLuongHoaHongPT 
    @Thang = 7, 
    @Nam = 2023, 
    @MaNV = 13,
    @TyLeHoaHong = 0.15;
GO

SET STATISTICS TIME OFF;
SET STATISTICS IO OFF;
GO

-- 4. TEST CASE 4: KIỂM THỬ BẮT LỖI NGOẠI LỆ (NEGATIVE TEST CASES)
---------------------------------------------------------------------------------------
USE FitLifeHub;
GO
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;

-- Case 4.1: Xác nhận hoàn thành lại một lịch hẹn đã hoàn thành (Kỳ vọng lỗi RBTV79)
BEGIN TRY
    EXEC dbo.sp_HoanThanhBuoiPT @MaLich = 1, @SoBuoiSuDung = 1;
END TRY
BEGIN CATCH
    PRINT N'[Thành công bắt lỗi RBTV79]: ' + ERROR_MESSAGE();
END CATCH;

-- Case 4.2: Điều chuyển trước ngày vào làm của nhân viên (Kỳ vọng lỗi RBTV82)
BEGIN TRY
    EXEC dbo.sp_DieuChuyenNhanSu 
        @MaNV = 13, 
        @MaCNMoi = 'CN001', 
        @ChucVuMoi = N'HLV', 
        @LuongCoBanMoi = 12000000, 
        @NgayChuyen = '2020-01-01'; -- Ngày vào làm trong Seed Data là 2022-01-15
END TRY
BEGIN CATCH
    PRINT N'[Thành công bắt lỗi RBTV82]: ' + ERROR_MESSAGE();
END CATCH;
GO

-- 5. TEST I/O: SO SÁNH LOGICAL READS TRƯỚC VÀ SAU TỐI ƯU (SARGable + COVERING INDEX)
---------------------------------------------------------------------------------------
USE FitLifeHub;
GO
SET STATISTICS IO ON;
SET STATISTICS TIME ON;

DECLARE @Thang INT = 7;
DECLARE @Nam INT = 2023;
DECLARE @MaNV BIGINT = 13;
DECLARE @TyLeHoaHong DECIMAL(5,4) = 0.15;
DECLARE @NgayDauThang DATE = DATEFROMPARTS(@Nam, @Thang, 1);
DECLARE @NgayCuoiThang DATE = EOMONTH(@NgayDauThang);
DECLARE @BatDauThang DATETIME2 = CAST(@NgayDauThang AS DATETIME2);
DECLARE @KetThucThang DATETIME2 = DATEADD(DAY, 1, CAST(@NgayCuoiThang AS DATETIME2));

-- Trước tối ưu: Non-SARGable CAST + cưỡng bức quét bảng INDEX(0) trên LICH_HEN_PT & LICH_SU_CONG_TAC
SELECT 
    lsct.MaCN,
    cn.TenCN,
    nv.MaNV,
    nv.HoTen AS TenHLV,
    @Thang AS Thang,
    @Nam AS Nam,
    MAX(lsct.LuongCoBan) AS LuongCoBan,
    COUNT(sd.MaSuDung) AS TongSoBuoiDay,
    ISNULL(SUM(sd.SoBuoiSuDung * (gdv.GiaTien / NULLIF(gdv.SoBuoiPT, 0))), 0) AS TongDoanhThuBuoiDay,
    ISNULL(SUM(sd.SoBuoiSuDung * (gdv.GiaTien / NULLIF(gdv.SoBuoiPT, 0)) * @TyLeHoaHong), 0) AS TienHoaHong,
    MAX(lsct.LuongCoBan) + ISNULL(SUM(sd.SoBuoiSuDung * (gdv.GiaTien / NULLIF(gdv.SoBuoiPT, 0)) * @TyLeHoaHong), 0) AS TongThuNhap
FROM LICH_SU_SU_DUNG_PT sd
JOIN LICH_HEN_PT lh WITH (INDEX(0)) ON sd.MaLich = lh.MaLich
JOIN DANG_KY_GOI dk ON lh.MaDK = dk.MaDK
JOIN GOI_DICH_VU gdv ON dk.MaGoi = gdv.MaGoi
JOIN NHAN_VIEN nv ON lh.MaNV = nv.MaNV
JOIN LICH_SU_CONG_TAC lsct WITH (INDEX(0))
    ON lh.MaNV = lsct.MaNV
   AND CAST(lh.ThoiGianBatDau AS DATE) >= lsct.NgayBatDau
   AND (lsct.NgayKetThuc IS NULL OR CAST(lh.ThoiGianBatDau AS DATE) <= lsct.NgayKetThuc)
JOIN CHI_NHANH cn ON lsct.MaCN = cn.MaCN
WHERE lh.TrangThai = N'Đã hoàn thành'
  AND CAST(lh.ThoiGianBatDau AS DATE) >= @NgayDauThang
  AND CAST(lh.ThoiGianBatDau AS DATE) <= @NgayCuoiThang
  AND nv.MaNV = @MaNV
GROUP BY lsct.MaCN, cn.TenCN, nv.MaNV, nv.HoTen
ORDER BY lsct.MaCN, TongThuNhap DESC;

-- Sau tối ưu: Gọi trực tiếp sp_TinhLuongHoaHongPT (SARGable DATETIME2 + Covering Index IX_LICH_SU_CONG_TAC_DieuChuyenNS)
EXEC dbo.sp_TinhLuongHoaHongPT 
    @Thang = 7, 
    @Nam = 2023, 
    @MaNV = 13,
    @TyLeHoaHong = 0.15;

SET STATISTICS IO OFF;
SET STATISTICS TIME OFF;
GO
*/

