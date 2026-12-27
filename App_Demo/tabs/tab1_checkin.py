"""Tab 1: Kiosk Check-in / Check-out (TV1 - KB01)."""

from __future__ import annotations

import datetime
import html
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


def _get_member_checkin_state(client: SqlServerClient, ma_hv: int) -> dict[str, Any]:
    row = client.query_one(
        """
        SELECT
            hv.MaHV,
            hv.HoTen,
            hv.MaHang,
            hv.TrangThai AS TrangThaiHV,
            (SELECT COUNT(*) FROM dbo.CHECK_IN c
             WHERE c.MaHV = hv.MaHV AND c.ThoiGianRa IS NULL AND c.KetQuaXacThuc = N'Hợp lệ') AS PhienDangMo,
            (SELECT COUNT(*) FROM dbo.CHECK_IN c WHERE c.MaHV = hv.MaHV) AS TongLuotLog
        FROM dbo.HOI_VIEN hv
        WHERE hv.MaHV = ?
        """,
        (ma_hv,),
    )
    return row or {
        "HoTen": None,
        "MaHang": None,
        "TrangThaiHV": "Không tồn tại",
        "PhienDangMo": 0,
        "TongLuotLog": 0,
    }


def _query_open_sessions(client: SqlServerClient):
    return client.query_df(
        """
        SELECT TOP 15 c.MaCheckIn, c.MaHV, hv.HoTen, c.MaCN, c.ThoiGianVao
        FROM dbo.CHECK_IN c
        JOIN dbo.HOI_VIEN hv ON hv.MaHV = c.MaHV
        WHERE c.ThoiGianRa IS NULL AND c.KetQuaXacThuc = N'Hợp lệ'
        ORDER BY c.ThoiGianVao DESC
        """
    )


def _render_member_strip(info: dict[str, Any]) -> None:
    if info.get("HoTen"):
        phien = int(info.get("PhienDangMo") or 0)
        pill_cls = "pill-amber" if phien > 0 else "pill-emerald"
        pill_txt = (
            f"Đang mở {phien} phiên"
            if phien > 0
            else f"Hạng {info.get('MaHang') or '—'} • {info.get('TrangThaiHV')}"
        )
        st.markdown(
            f"""
            <div class="member-strip">
                <span><strong>{html.escape(str(info['HoTen']))}</strong> (HV #{int(info['MaHV'])})</span>
                <span class="kpi-pill {pill_cls}">{html.escape(pill_txt)}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            """
            <div class="member-strip">
                <span>Không tìm thấy hội viên với mã này</span>
                <span class="kpi-pill pill-rose">Không tồn tại</span>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render(client: SqlServerClient, measure_io: bool) -> None:
    try:
        cn_df = client.query_df(
            "SELECT MaCN, TenCN, TrangThai, GioMoCua, GioDongCua FROM dbo.CHI_NHANH ORDER BY MaCN"
        )
    except Exception as exc:
        st.error(f"Không tải được danh mục chi nhánh: {exc}")
        return

    cn_options = [f"{r.MaCN} — {r.TenCN} ({r.TrangThai})" for r in cn_df.itertuples()]
    cn_map = {f"{r.MaCN} — {r.TenCN} ({r.TrangThai})": r.MaCN for r in cn_df.itertuples()}

    # Chỉ truy vấn danh sách phiên đang mở 1 lần duy nhất mỗi lượt render
    open_df = _query_open_sessions(client)
    default_hv_out = int(open_df.iloc[0]["MaHV"]) if not open_df.empty else 30001
    default_dt_out = (
        open_df.iloc[0]["ThoiGianVao"] + datetime.timedelta(hours=1)
        if not open_df.empty and isinstance(open_df.iloc[0]["ThoiGianVao"], datetime.datetime)
        else datetime.datetime(2026, 6, 15, 20, 0)
    )

    # Khởi tạo giá trị mặc định cho form Check-out trong session_state
    if "t1_hv_out" not in st.session_state:
        st.session_state["t1_hv_out"] = default_hv_out
    if "t1_d_out" not in st.session_state:
        st.session_state["t1_d_out"] = default_dt_out.date()
    if "t1_t_out" not in st.session_state:
        st.session_state["t1_t_out"] = default_dt_out.time().replace(second=0, microsecond=0)

    col_in, col_out = st.columns(2, gap="medium")

    # --- CỘT TRÁI: XỬ LÝ CHECK-IN ---
    with col_in:
        render_card_header("Xử lý Check-in", "sp_XuLyCheckIn", accent="emerald")
        with st.container(key="card_checkin"):
            ma_hv_in = st.number_input("Mã hội viên", min_value=1, value=30001, step=1, key="t1_hv_in")
            hv_info_in = _get_member_checkin_state(client, int(ma_hv_in))
            _render_member_strip(hv_info_in)

            cn_label = st.selectbox("Chi nhánh", cn_options, key="t1_cn_in")
            thiet_bi = st.text_input("Cổng / Thiết bị quét", value="GATE_CN01_01", key="t1_tb_in")
            c_d, c_t = st.columns(2)
            ngay_quet = c_d.date_input("Ngày check-in", value=datetime.date(2026, 6, 15), key="t1_d_in")
            gio_quet = c_t.time_input("Giờ check-in", value=datetime.time(18, 30), key="t1_t_in")
            submit_in = st.button(
                "Thực hiện Check-in",
                icon=":material/check_circle:",
                type="primary",
                key="btn_checkin",
                use_container_width=True,
            )

        saved_in = get_action_result("tab1_checkin")

        # Chỉ hiển thị dòng EXEC xem trước tĩnh khi chưa mở khung kết quả (tránh lặp 2 dòng SQL)
        if not saved_in:
            dt_preview_in = datetime.datetime.combine(ngay_quet, gio_quet).strftime("%Y-%m-%dT%H:%M:%S")
            st.markdown(
                f"<div class='sql-footer'>EXEC dbo.sp_XuLyCheckIn @MaHV = {int(ma_hv_in)}, @MaCN = '{cn_map[cn_label]}', "
                f"@MaThietBi = '{html.escape(thiet_bi.strip() or 'GATE_CN01_01')}', @ThoiGianQuet = '{dt_preview_in}'</div>",
                unsafe_allow_html=True,
            )

        if submit_in:
            dt_quet = datetime.datetime.combine(ngay_quet, gio_quet)
            before = hv_info_in
            res = client.execute_sp(
                "dbo.sp_XuLyCheckIn",
                {
                    "MaHV": int(ma_hv_in),
                    "MaCN": cn_map[cn_label],
                    "MaThietBi": thiet_bi.strip() or None,
                    "ThoiGianQuet": dt_quet,
                },
                measure_io=measure_io,
            )
            after = _get_member_checkin_state(client, int(ma_hv_in))

            # Nếu Check-in hợp lệ -> tự động đồng bộ MaHV và Ngày/Giờ (+1h) sang form Check-out
            if res.ok and not res.df.empty:
                kq_in = str(res.df.iloc[0].get("KetQuaXacThuc") or "").lower()
                if "hợp lệ" in kq_in:
                    dt_out_auto = dt_quet + datetime.timedelta(hours=1)
                    st.session_state["t1_hv_out"] = int(ma_hv_in)
                    st.session_state["t1_d_out"] = dt_out_auto.date()
                    st.session_state["t1_t_out"] = dt_out_auto.time().replace(second=0, microsecond=0)

            save_action_result("tab1_checkin", {"res": res, "before": before, "after": after}, rerun=True)

        if saved_in:
            _show_checkin_result("tab1_checkin", "Kết quả Check-in", saved_in["res"], saved_in["before"], saved_in["after"])

    # --- CỘT PHẢI: XỬ LÝ CHECK-OUT + PHIÊN ĐANG MỞ ---
    with col_out:
        render_card_header("Xử lý Check-out", "sp_XuLyCheckOut", accent="cyan")
        with st.container(key="card_checkout"):
            ma_hv_out = st.number_input("Mã hội viên", min_value=1, step=1, key="t1_hv_out")
            hv_info_out = _get_member_checkin_state(client, int(ma_hv_out))
            _render_member_strip(hv_info_out)

            c_d2, c_t2 = st.columns(2)
            ngay_ra = c_d2.date_input("Ngày check-out", key="t1_d_out")
            gio_ra = c_t2.time_input("Giờ check-out", key="t1_t_out")
            submit_out = st.button(
                "Thực hiện Check-out",
                icon=":material/logout:",
                key="btn_checkout",
                use_container_width=True,
            )

        if submit_out:
            dt_ra = datetime.datetime.combine(ngay_ra, gio_ra)
            before = hv_info_out
            res = client.execute_sp(
                "dbo.sp_XuLyCheckOut",
                {"MaHV": int(ma_hv_out), "ThoiGianRa": dt_ra},
                measure_io=measure_io,
            )
            after = _get_member_checkin_state(client, int(ma_hv_out))
            save_action_result("tab1_checkout", {"res": res, "before": before, "after": after}, rerun=True)

        saved_out = get_action_result("tab1_checkout")
        if saved_out:
            _show_checkin_result("tab1_checkout", "Kết quả Check-out", saved_out["res"], saved_out["before"], saved_out["after"])

        st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
        if not open_df.empty:
            st.caption(f"Các phiên Check-in hợp lệ đang mở (`ThoiGianRa IS NULL` — {len(open_df)} phiên gần nhất):")
            st.dataframe(open_df, use_container_width=True, hide_index=True, height=220)
        else:
            st.info("Hiện không có phiên Check-in nào đang mở.")


def _show_checkin_result(slot_key: str, title: str, res, before, after) -> None:
    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)
    if render_result_header(slot_key, title):
        return
    render_telemetry(res, target_ms=50.0, compact=True)
    if res.ok and not res.df.empty:
        row = res.df.iloc[0].to_dict()
        kq = str(row.get("KetQuaXacThuc") or row.get("KetQua") or "").strip()
        msg = str(row.get("LyDo") or row.get("ThongBao") or "").strip()
        kq_low = kq.lower()
        if "hợp lệ" in kq_low or "thành công" in kq_low:
            st.success(f"**{kq}** — {msg}")
        elif "từ chối" in kq_low or "thất bại" in kq_low:
            st.warning(f"**{kq}** — {msg}")
        st.dataframe(res.df, use_container_width=True, hide_index=True)

    render_before_after_metrics(
        "Đối chiếu trạng thái CHECK_IN Trước → Sau:",
        before,
        after,
        [
            ("TrangThaiHV", "Trạng thái Hội viên", "text"),
            ("PhienDangMo", "Phiên Check-in đang mở", "int"),
            ("TongLuotLog", "Tổng dòng log CHECK_IN", "int"),
        ],
    )
