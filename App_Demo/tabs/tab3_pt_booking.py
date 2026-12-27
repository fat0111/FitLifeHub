"""Tab 3: Đặt lịch PT chống Overbooking & Hoàn thành buổi tập (TV2 - KB03 & KB04a)."""

from __future__ import annotations

import datetime
from typing import Any

import streamlit as st

from db import SqlServerClient
from ui_helpers import (
    get_action_result,
    render_before_after_metrics,
    render_card_header,
    render_result_header,
    render_telemetry,
    save_action_result,
)


def _find_pt_demo_pair(client: SqlServerClient) -> dict[str, Any] | None:
    """Tìm 1 HLV PT đang làm + 2 hội viên khác nhau có gói PT còn buổi để demo Overbooking."""
    hlv = client.query_one(
        """
        SELECT TOP 1 nv.MaNV, nv.HoTen AS TenHLV, nv.MaCNHienTai AS MaCN
        FROM dbo.NHAN_VIEN nv
        JOIN dbo.CHI_NHANH cn ON cn.MaCN = nv.MaCNHienTai AND cn.TrangThai = N'Hoạt động'
        JOIN dbo.CHI_NHANH_DICH_VU cndv ON cndv.MaCN = nv.MaCNHienTai
        JOIN dbo.DICH_VU dv ON dv.MaDV = cndv.MaDV AND dv.LoaiDV = N'PT' AND dv.TrangThai = N'Đang cung cấp'
        WHERE nv.ChucVu = N'HLV' AND nv.TrangThai = N'Đang làm'
        ORDER BY nv.MaNV ASC
        """
    )
    if not hlv:
        return None

    hvs = client.query_df(
        """
        SELECT TOP 2 dk.MaDK, dk.MaHV, hv.HoTen, dk.SoBuoiConLai, dk.NgayBatDau, dk.NgayKetThuc
        FROM dbo.DANG_KY_GOI dk
        JOIN dbo.HOI_VIEN hv ON hv.MaHV = dk.MaHV
        JOIN dbo.GOI_DICH_VU g ON g.MaGoi = dk.MaGoi
        WHERE hv.TrangThai = N'Hoạt động'
          AND dk.TrangThai = N'Đang hiệu lực'
          AND g.LoaiGoi = N'PT'
          AND dk.SoBuoiConLai >= 2
          AND dk.NgayKetThuc >= DATEADD(DAY, 2, CAST(SYSDATETIME() AS DATE))
        ORDER BY dk.SoBuoiConLai DESC, dk.NgayKetThuc DESC
        """
    )
    if len(hvs) < 2:
        return None

    target_date = datetime.date.today() + datetime.timedelta(days=1)
    for r in hvs.itertuples():
        bd = r.NgayBatDau.date() if isinstance(r.NgayBatDau, datetime.datetime) else r.NgayBatDau
        if bd > target_date:
            target_date = bd

    hv1_id = int(hvs.iloc[0]["MaHV"])
    hv2_id = int(hvs.iloc[1]["MaHV"])

    slot_start = None
    for day_offset in range(0, 7):
        cand_date = target_date + datetime.timedelta(days=day_offset)
        booked = client.query_df(
            """
            SELECT ThoiGianBatDau, ThoiGianKetThuc
            FROM dbo.LICH_HEN_PT
            WHERE (MaNV = ? OR MaHV IN (?, ?))
              AND TrangThai <> N'Hủy'
              AND CAST(ThoiGianBatDau AS DATE) = ?
            """,
            (int(hlv["MaNV"]), hv1_id, hv2_id, cand_date),
        )
        for hour in range(7, 21):
            cand_s = datetime.datetime.combine(cand_date, datetime.time(hour, 0))
            cand_e = cand_s + datetime.timedelta(hours=1)
            conflict = any(
                b.ThoiGianBatDau < cand_e and b.ThoiGianKetThuc > cand_s
                for b in booked.itertuples()
            )
            if not conflict:
                slot_start = cand_s
                break
        if slot_start is not None:
            break

    if slot_start is None:
        slot_start = datetime.datetime.combine(
            target_date + datetime.timedelta(days=7), datetime.time(9, 0)
        )

    return {
        "MaNV": int(hlv["MaNV"]),
        "TenHLV": hlv["TenHLV"],
        "MaCN": hlv["MaCN"],
        "HV1": hvs.iloc[0].to_dict(),
        "HV2": hvs.iloc[1].to_dict(),
        "BatDau": slot_start,
        "KetThuc": slot_start + datetime.timedelta(hours=1),
    }


def _get_pt_package_state(client: SqlServerClient, ma_dk: int, ma_lich: int | None = None) -> dict[str, Any]:
    row = client.query_one(
        """
        SELECT MaDK, SoBuoiConLai, TrangThai AS TrangThaiGoi
        FROM dbo.DANG_KY_GOI WHERE MaDK = ?
        """,
        (ma_dk,),
    ) or {"SoBuoiConLai": 0, "TrangThaiGoi": "—"}
    if ma_lich is not None:
        lh = client.query_one(
            "SELECT TrangThai AS TrangThaiLich FROM dbo.LICH_HEN_PT WHERE MaLich = ?",
            (ma_lich,),
        )
        row["TrangThaiLich"] = lh["TrangThaiLich"] if lh else "—"
    return row


def render(client: SqlServerClient, measure_io: bool) -> None:
    # --- 1. DEMO OVERBOOKING 2 LUỒNG ĐỒNG THỜI ---
    st.markdown(
        '<div class="preset-box"><b>Mô phỏng Overbooking 2 luồng đồng thời (RBTV07):</b> '
        'Khởi chạy đồng thời 2 thread (2 kết nối SQL Server độc lập) cùng đặt 1 HLV vào cùng 1 khung giờ. '
        'Luồng 1 giữ khóa 2 giây (@WaitDelay=\'00:00:02\') rồi COMMIT; Luồng 2 bị chặn chờ khóa và ROLLBACK ngay lập tức.</div>',
        unsafe_allow_html=True,
    )
    c_ov, c_bench = st.columns([1.2, 1.0], gap="medium")
    with c_ov:
        run_overbooking = st.button(
            "Chạy mô phỏng Overbooking 2 luồng đồng thời",
            icon=":material/bolt:",
            type="primary",
            key="t3_concurrent",
            use_container_width=True,
        )
    with c_bench:
        st.caption(
            "So sánh kiểm tra trùng lịch: Trước tối ưu `868 trang` (Scan) → "
            "Sau Filtered Index **`10 trang` (Seek, giảm 98.8% I/O)**."
        )

    if run_overbooking:
        pair = _find_pt_demo_pair(client)
        if not pair:
            st.warning("Không tìm thấy đủ 1 HLV PT và 2 Hội viên có gói PT còn hạn/còn buổi trong DB.")
        else:
            p1 = {
                "MaHV": int(pair["HV1"]["MaHV"]),
                "MaNV": pair["MaNV"],
                "MaCN": pair["MaCN"],
                "MaDK": int(pair["HV1"]["MaDK"]),
                "ThoiGianBatDau": pair["BatDau"],
                "ThoiGianKetThuc": pair["KetThuc"],
                "WaitDelay": "00:00:02",
            }
            p2 = {
                "MaHV": int(pair["HV2"]["MaHV"]),
                "MaNV": pair["MaNV"],
                "MaCN": pair["MaCN"],
                "MaDK": int(pair["HV2"]["MaDK"]),
                "ThoiGianBatDau": pair["BatDau"],
                "ThoiGianKetThuc": pair["KetThuc"],
                "WaitDelay": None,
            }
            with st.spinner("Đang đồng bộ 2 luồng giao dịch SQL Server (khóa 2 giây)..."):
                r1, r2 = client.run_concurrent_pt_booking(p1, p2, measure_io=measure_io)
            save_action_result(
                "tab3_overbooking",
                {"res": r1, "r1": r1, "r2": r2, "pair": pair},
                rerun=True,
            )

    saved_ov = get_action_result("tab3_overbooking")
    if saved_ov:
        if not render_result_header("tab3_overbooking", "Kết quả mô phỏng Overbooking 2 luồng"):
            pair = saved_ov["pair"]
            r1 = saved_ov["r1"]
            r2 = saved_ov["r2"]
            st.info(
                f"Đã chạy đồng thời 2 luồng cho **HLV #{pair['MaNV']} ({pair['TenHLV']})** tại **{pair['MaCN']}** — "
                f"Khung giờ **{pair['BatDau'].strftime('%Y-%m-%d %H:%M')} → {pair['KetThuc'].strftime('%H:%M')}**:\n"
                f"- Luồng 1: HV #{int(pair['HV1']['MaHV'])} ({pair['HV1']['HoTen']}, MaDK={int(pair['HV1']['MaDK'])})\n"
                f"- Luồng 2: HV #{int(pair['HV2']['MaHV'])} ({pair['HV2']['HoTen']}, MaDK={int(pair['HV2']['MaDK'])})"
            )
            col_t1, col_t2 = st.columns(2)
            with col_t1:
                st.markdown(f"##### Luồng 1 (Giữ khóa 2s • {r1.elapsed_ms:.0f} ms)")
                render_telemetry(r1, compact=True, update_hero=True)
                if r1.ok and not r1.df.empty:
                    st.success("COMMIT thành công — Lịch hẹn đã được ghi nhận!")
                    st.dataframe(r1.df, use_container_width=True, hide_index=True)
            with col_t2:
                st.markdown(f"##### Luồng 2 (Chờ Range Lock • {r2.elapsed_ms:.0f} ms)")
                render_telemetry(r2, compact=True, update_hero=False)
                if not r2.ok:
                    st.info("Bị chặn bởi Range Lock (UPDLOCK, HOLDLOCK) và ROLLBACK đúng chuẩn RBTV07!")

    st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)

    # --- 2. FORM ĐẶT LỊCH PT THỦ CÔNG ---
    col_book, col_done = st.columns(2, gap="medium")

    with col_book:
        render_card_header("Đặt lịch hẹn PT", "sp_DatLichPT", accent="emerald")
        pt_pkgs = client.query_df(
            """
            SELECT TOP 25 dk.MaDK, dk.MaHV, hv.HoTen, dk.SoBuoiConLai, dk.NgayKetThuc
            FROM dbo.DANG_KY_GOI dk
            JOIN dbo.HOI_VIEN hv ON hv.MaHV = dk.MaHV
            JOIN dbo.GOI_DICH_VU g ON g.MaGoi = dk.MaGoi
            WHERE hv.TrangThai = N'Hoạt động' AND dk.TrangThai = N'Đang hiệu lực'
              AND g.LoaiGoi = N'PT' AND dk.SoBuoiConLai > 0
              AND dk.NgayKetThuc >= DATEADD(DAY, 2, CAST(SYSDATETIME() AS DATE))
            ORDER BY dk.NgayKetThuc DESC, dk.SoBuoiConLai DESC
            """
        )
        hlvs = client.query_df(
            """
            SELECT TOP 30 MaNV, HoTen, MaCNHienTai
            FROM dbo.NHAN_VIEN
            WHERE ChucVu = N'HLV' AND TrangThai = N'Đang làm'
            ORDER BY MaCNHienTai, MaNV
            """
        )
        if pt_pkgs.empty or hlvs.empty:
            st.warning("Chưa có dữ liệu gói PT còn hạn hoặc HLV đang làm việc.")
        else:
            pkg_opts = [
                f"MaDK #{int(r.MaDK)} — HV #{int(r.MaHV)} ({r.HoTen}) | Còn {int(r.SoBuoiConLai)} buổi | Hạn {str(r.NgayKetThuc)[:10]}"
                for r in pt_pkgs.itertuples()
            ]
            pkg_map = {opt: pt_pkgs.iloc[i].to_dict() for i, opt in enumerate(pkg_opts)}

            hlv_opts = [f"HLV #{int(r.MaNV)} — {r.HoTen} ({r.MaCNHienTai})" for r in hlvs.itertuples()]
            hlv_map = {opt: hlvs.iloc[i].to_dict() for i, opt in enumerate(hlv_opts)}

            with st.form("form_book_pt"):
                sel_pkg = st.selectbox("Chọn Hội viên & Gói PT", pkg_opts)
                sel_hlv = st.selectbox("Chọn Huấn luyện viên (HLV)", hlv_opts)
                c_d, c_s, c_e = st.columns(3)
                d_book = c_d.date_input("Ngày tập", value=datetime.date.today() + datetime.timedelta(days=2))
                t_start = c_s.time_input("Bắt đầu", value=datetime.time(10, 0))
                t_end = c_e.time_input("Kết thúc", value=datetime.time(11, 0))
                btn_book = st.form_submit_button(
                    "Đặt lịch PT",
                    icon=":material/event_available:",
                    type="primary",
                    use_container_width=True,
                )

            if btn_book:
                pkg = pkg_map[sel_pkg]
                hlv = hlv_map[sel_hlv]
                res = client.execute_sp(
                    "dbo.sp_DatLichPT",
                    {
                        "MaHV": int(pkg["MaHV"]),
                        "MaNV": int(hlv["MaNV"]),
                        "MaCN": hlv["MaCNHienTai"],
                        "MaDK": int(pkg["MaDK"]),
                        "ThoiGianBatDau": datetime.datetime.combine(d_book, t_start),
                        "ThoiGianKetThuc": datetime.datetime.combine(d_book, t_end),
                    },
                    measure_io=measure_io,
                )
                save_action_result("tab3_book", {"res": res}, rerun=True)

            saved_book = get_action_result("tab3_book")
            if saved_book:
                if not render_result_header("tab3_book", "Kết quả Đặt lịch PT"):
                    res_b = saved_book["res"]
                    render_telemetry(res_b, compact=True)
                    if res_b.ok and not res_b.df.empty:
                        st.success("Đặt lịch PT thành công!")
                        st.dataframe(res_b.df, use_container_width=True, hide_index=True)

    # --- 3. FORM XÁC NHẬN HOÀN THÀNH BUỔI PT ---
    with col_done:
        render_card_header("Xác nhận hoàn thành buổi tập PT", "sp_HoanThanhBuoiPT", accent="cyan")

        pending_df = client.query_df(
            """
            SELECT TOP 25 lh.MaLich, lh.MaHV, lh.MaNV, lh.MaDK, lh.MaCN, lh.ThoiGianBatDau, dk.SoBuoiConLai
            FROM dbo.LICH_HEN_PT lh
            JOIN dbo.DANG_KY_GOI dk ON dk.MaDK = lh.MaDK
            WHERE lh.TrangThai = N'Đã đặt'
              AND lh.ThoiGianBatDau <= SYSDATETIME()
              AND dk.SoBuoiConLai > 0
            ORDER BY lh.ThoiGianBatDau DESC
            """
        )
        if pending_df.empty:
            st.info("Hiện không còn lịch hẹn 'Đã đặt' nào đã qua giờ bắt đầu để xác nhận hoàn thành.")
        else:
            lh_opts = [
                f"Lịch #{int(r.MaLich)} | HV #{int(r.MaHV)} — HLV #{int(r.MaNV)} | {str(r.ThoiGianBatDau)[:16]} | Còn {int(r.SoBuoiConLai)} buổi"
                for r in pending_df.itertuples()
            ]
            lh_map = {opt: pending_df.iloc[i].to_dict() for i, opt in enumerate(lh_opts)}

            with st.form("form_complete_pt"):
                sel_lh = st.selectbox("Chọn lịch hẹn PT đã diễn ra", lh_opts)
                so_buoi = st.number_input("Số buổi sử dụng", min_value=1, max_value=5, value=1, step=1)
                ghi_chu = st.text_input("Ghi chú buổi tập", value="Hoàn thành tốt mục tiêu bài tập")
                btn_done = st.form_submit_button(
                    "Xác nhận hoàn thành (Trừ buổi)",
                    icon=":material/task_alt:",
                    use_container_width=True,
                )

            if btn_done:
                lh = lh_map[sel_lh]
                ma_lich = int(lh["MaLich"])
                ma_dk = int(lh["MaDK"])
                before = _get_pt_package_state(client, ma_dk, ma_lich)
                res = client.execute_sp(
                    "dbo.sp_HoanThanhBuoiPT",
                    {
                        "MaLich": ma_lich,
                        "SoBuoiSuDung": int(so_buoi),
                        "GhiChu": ghi_chu.strip() or None,
                    },
                    measure_io=measure_io,
                )
                after = _get_pt_package_state(client, ma_dk, ma_lich)
                save_action_result("tab3_complete", {"res": res, "before": before, "after": after}, rerun=True)

        saved_done = get_action_result("tab3_complete")
        if saved_done:
            if not render_result_header("tab3_complete", "Kết quả Hoàn thành buổi PT"):
                res_d = saved_done["res"]
                render_telemetry(res_d, compact=True)
                if res_d.ok:
                    st.success("Đã xác nhận hoàn thành buổi tập PT và kích hoạt Trigger trừ buổi!")
                    if not res_d.df.empty:
                        st.dataframe(res_d.df, use_container_width=True, hide_index=True)
                render_before_after_metrics(
                    "Đối chiếu trạng thái Trước → Sau Trigger trg_SauKhiSuDungPT:",
                    saved_done["before"],
                    saved_done["after"],
                    [
                        ("SoBuoiConLai", "Số buổi PT còn lại", "int"),
                        ("TrangThaiGoi", "Trạng thái Gói PT", "text"),
                        ("TrangThaiLich", "Trạng thái Lịch hẹn", "text"),
                    ],
                )

    # --- 4. BẢNG 10 LỊCH HẸN PT MỚI NHẤT (CẬP NHẬT LIVE) ---
    st.divider()
    st.markdown("**10 lịch hẹn PT gần nhất (`LICH_HEN_PT`)**")
    recent_pt = client.query_df(
        """
        SELECT TOP 10 lh.MaLich, lh.MaHV, hv.HoTen AS TenHoiVien, lh.MaNV AS MaHLV,
               lh.MaCN, lh.ThoiGianBatDau, lh.ThoiGianKetThuc, lh.TrangThai
        FROM dbo.LICH_HEN_PT lh
        JOIN dbo.HOI_VIEN hv ON hv.MaHV = lh.MaHV
        ORDER BY lh.MaLich DESC
        """
    )
    st.dataframe(recent_pt, use_container_width=True, hide_index=True, height=260)
