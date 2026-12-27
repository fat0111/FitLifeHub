"""Tab 4: Điều chuyển Nhân sự & Tính hoa hồng PT theo lịch sử (TV2 - KB04)."""

from __future__ import annotations

import datetime
import html
from typing import Any

import altair as alt
import streamlit as st

from db import SqlServerClient
from ui_helpers import (
    fmt_vnd,
    get_action_result,
    render_before_after_metrics,
    render_card_header,
    render_result_header,
    render_telemetry,
    save_action_result,
    style_dark_chart,
)


def _get_emp_state(client: SqlServerClient, ma_nv: int) -> dict[str, Any]:
    row = client.query_one(
        """
        SELECT MaNV, HoTen, MaCNHienTai, ChucVu, LuongCoBan, TrangThai, NgayVaoLam,
               (SELECT COUNT(*) FROM dbo.LICH_SU_CONG_TAC WHERE MaNV = nv.MaNV) AS SoDotCongTac
        FROM dbo.NHAN_VIEN nv
        WHERE MaNV = ?
        """,
        (ma_nv,),
    )
    return row or {}


def render(client: SqlServerClient, measure_io: bool) -> None:
    try:
        cn_df = client.query_df("SELECT MaCN, TenCN, TrangThai FROM dbo.CHI_NHANH ORDER BY MaCN")
        nv_df = client.query_df(
            """
            SELECT MaNV, HoTen, ChucVu, MaCNHienTai, LuongCoBan, NgayVaoLam, TrangThai
            FROM dbo.NHAN_VIEN
            WHERE TrangThai = N'Đang làm'
            ORDER BY MaNV ASC
            """
        )
    except Exception as exc:
        st.error(f"Không tải được dữ liệu nhân sự: {exc}")
        return

    if nv_df.empty:
        st.warning("Không có nhân viên nào đang làm việc trong hệ thống.")
        return

    # --- 1. CHỌN NHÂN VIÊN & ĐIỀU CHUYỂN NHÂN SỰ (SCD TYPE 2) ---
    # Hiển thị đầy đủ Chức vụ | Chi nhánh | Lương ngay trong dropdown, đồng thời tăng version key sau khi chuyển để luôn giữ đúng MaNV đang chọn
    nv_by_id = {int(r.MaNV): nv_df.iloc[i].to_dict() for i, r in enumerate(nv_df.itertuples())}
    nv_ids = list(nv_by_id.keys())
    nv_labels = {
        mid: f"NV #{mid} — {row['HoTen']} | {row['ChucVu']} | {row['MaCNHienTai']} | {fmt_vnd(row['LuongCoBan'])}"
        for mid, row in nv_by_id.items()
    }
    active_cns = cn_df[cn_df["TrangThai"] == "Hoạt động"]
    cn_opts = [f"{r.MaCN} — {r.TenCN}" for r in active_cns.itertuples()]
    cn_map = {f"{r.MaCN} — {r.TenCN}": r.MaCN for r in active_cns.itertuples()}

    nv_ver = int(st.session_state.get("t4_nv_ver", 0))
    pinned_id = st.session_state.get("t4_pinned_nv_id")
    default_nv_idx = nv_ids.index(pinned_id) if pinned_id in nv_ids else 0

    ma_nv_sel = int(
        st.selectbox(
            "Chọn nhân viên cần điều chuyển / xem lịch sử công tác",
            options=nv_ids,
            index=default_nv_idx,
            format_func=lambda mid: nv_labels[mid],
            key=f"t4_sel_nv_v{nv_ver}",
        )
    )
    st.session_state["t4_pinned_nv_id"] = ma_nv_sel
    sel_nv = nv_by_id[ma_nv_sel]

    # Gợi ý ngày chuyển sau ngày bắt đầu đợt công tác hiện tại
    last_ct = client.query_one(
        "SELECT TOP 1 NgayBatDau FROM dbo.LICH_SU_CONG_TAC WHERE MaNV = ? ORDER BY NgayBatDau DESC",
        (ma_nv_sel,),
    )
    default_move_date = datetime.date.today()
    if last_ct and last_ct.get("NgayBatDau"):
        nbd = last_ct["NgayBatDau"]
        if isinstance(nbd, datetime.datetime):
            nbd = nbd.date()
        if default_move_date <= nbd:
            default_move_date = nbd + datetime.timedelta(days=1)

    # Mặc định gợi ý chi nhánh khác với chi nhánh hiện tại của nhân viên
    default_cn_idx = 0
    for idx, label in enumerate(cn_opts):
        if cn_map[label] != sel_nv["MaCNHienTai"]:
            default_cn_idx = idx
            break

    roles = ["HLV", "Lễ tân", "Nhân viên bán hàng", "Quản lý chi nhánh"]
    default_role_idx = roles.index(sel_nv["ChucVu"]) if sel_nv["ChucVu"] in roles else 0

    col_f, col_hist = st.columns([1.15, 1.0], gap="medium")
    with col_f:
        render_card_header("Điều chuyển nhân sự (SCD Type 2)", "sp_DieuChuyenNhanSu", accent="emerald")
        with st.form(f"form_transfer_{ma_nv_sel}"):
            c1, c2 = st.columns(2)
            cn_moi_label = c1.selectbox("Chi nhánh mới", cn_opts, index=default_cn_idx)
            chuc_vu_moi = c2.selectbox("Chức vụ mới", roles, index=default_role_idx)
            c3, c4 = st.columns(2)
            luong_moi = c3.number_input(
                "Lương cơ bản mới (VNĐ)",
                min_value=1_000_000,
                value=int(float(sel_nv["LuongCoBan"])) + 500_000,
                step=500_000,
            )
            ngay_chuyen = c4.date_input("Ngày hiệu lực điều chuyển", value=default_move_date)
            btn_move = st.form_submit_button(
                "Thực hiện Điều chuyển",
                icon=":material/swap_horiz:",
                type="primary",
                use_container_width=True,
            )

        if btn_move:
            before = _get_emp_state(client, ma_nv_sel)
            res = client.execute_sp(
                "dbo.sp_DieuChuyenNhanSu",
                {
                    "MaNV": ma_nv_sel,
                    "MaCNMoi": cn_map[cn_moi_label],
                    "ChucVuMoi": chuc_vu_moi,
                    "LuongCoBanMoi": float(luong_moi),
                    "NgayChuyen": ngay_chuyen,
                },
                measure_io=measure_io,
            )
            after = _get_emp_state(client, ma_nv_sel)
            st.session_state["t4_pinned_nv_id"] = ma_nv_sel
            st.session_state["t4_nv_ver"] = nv_ver + 1
            save_action_result("tab4_move", {"res": res, "before": before, "after": after}, rerun=True)

        saved_move = get_action_result("tab4_move")
        if saved_move:
            if not render_result_header("tab4_move", "Kết quả Điều chuyển nhân sự"):
                res_m = saved_move["res"]
                render_telemetry(res_m, compact=True)
                if res_m.ok:
                    st.success("Điều chuyển thành công — Đã đóng đợt cũ, mở đợt mới và đồng bộ NHAN_VIEN qua Trigger!")
                    if not res_m.df.empty:
                        st.dataframe(res_m.df, use_container_width=True, hide_index=True)
                render_before_after_metrics(
                    "Đối chiếu bảng NHAN_VIEN & LICH_SU_CONG_TAC Trước → Sau:",
                    saved_move["before"],
                    saved_move["after"],
                    [
                        ("MaCNHienTai", "Chi nhánh hiện tại", "text"),
                        ("ChucVu", "Chức vụ", "text"),
                        ("LuongCoBan", "Lương cơ bản", "vnd"),
                        ("SoDotCongTac", "Tổng đợt công tác", "int"),
                    ],
                )

    with col_hist:
        render_card_header(f"Lịch sử công tác — NV #{ma_nv_sel}", "LICH_SU_CONG_TAC", accent="violet")
        with st.container(key="card_hr_hist"):
            st.caption(f"Họ tên: **{sel_nv['HoTen']}** • Hiện tại: `{sel_nv['MaCNHienTai']}` ({sel_nv['ChucVu']})")
            hist_df = client.query_df(
                """
                SELECT MaLSCT, MaCN, ChucVu, LuongCoBan, NgayBatDau, NgayKetThuc
                FROM dbo.LICH_SU_CONG_TAC
                WHERE MaNV = ?
                ORDER BY NgayBatDau DESC, MaLSCT DESC
                """,
                (ma_nv_sel,),
            )
            st.dataframe(hist_df, use_container_width=True, hide_index=True, height=235)

    st.divider()

    # --- 2. TÍNH LƯƠNG & HOA HỒNG PT THEO LỊCH SỬ ---
    render_card_header("Tính lương & Hoa hồng PT theo lịch sử công tác", "sp_TinhLuongHoaHongPT", accent="cyan")
    cn_filter_opts = ["Tất cả chi nhánh"] + cn_opts
    cn_filter_map = {"Tất cả chi nhánh": None, **cn_map}

    hlv_df = nv_df[nv_df["ChucVu"] == "HLV"]
    hlv_opts = ["Tất cả HLV"] + [
        f"HLV #{int(r.MaNV)} — {r.HoTen} ({r.MaCNHienTai})" for r in hlv_df.itertuples()
    ]
    hlv_map: dict[str, int | None] = {"Tất cả HLV": None}
    for i, opt in enumerate(hlv_opts[1:]):
        hlv_map[opt] = int(hlv_df.iloc[i]["MaNV"])

    with st.form("form_commission"):
        c1, c2, c3, c4, c5 = st.columns([0.8, 0.9, 1.5, 1.6, 1.1])
        thang = c1.number_input("Tháng", min_value=1, max_value=12, value=7, step=1)
        nam = c2.number_input("Năm", min_value=2020, max_value=2030, value=2023, step=1)
        cn_f = c3.selectbox("Chi nhánh", cn_filter_opts)
        hlv_f = c4.selectbox("Huấn luyện viên (@MaNV)", hlv_opts)
        ty_le = c5.slider("Tỷ lệ hoa hồng", min_value=0.05, max_value=0.40, value=0.15, step=0.01)
        btn_comm = st.form_submit_button(
            "Tính Lương & Hoa hồng PT",
            icon=":material/payments:",
            type="primary",
        )

    if btn_comm:
        params_comm = {
            "Thang": int(thang),
            "Nam": int(nam),
            "MaCN": cn_filter_map[cn_f],
            "MaNV": hlv_map[hlv_f],
            "TyLeHoaHong": float(ty_le),
        }
        res_c = client.execute_sp("dbo.sp_TinhLuongHoaHongPT", params_comm, measure_io=measure_io)
        save_action_result("tab4_comm", {"res": res_c}, rerun=False)

    saved_comm = get_action_result("tab4_comm")
    if saved_comm:
        if not render_result_header("tab4_comm", "Kết quả Lương & Hoa hồng PT"):
            res_c = saved_comm["res"]
            render_telemetry(res_c, compact=True)
            if res_c.ok and not res_c.df.empty:
                df_c = res_c.df
                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Số HLV có buổi dạy", f"{df_c['MaNV'].nunique():,}")
                k2.metric("Tổng buổi PT hoàn thành", f"{int(df_c['TongSoBuoiDay'].sum()):,}")
                k3.metric("Tổng doanh thu buổi dạy", fmt_vnd(df_c["TongDoanhThuBuoiDay"].sum()))
                k4.metric("Tổng tiền hoa hồng", fmt_vnd(df_c["TienHoaHong"].sum()))

                top_df = df_c.nlargest(15, "TienHoaHong")
                st.markdown("**Top 15 HLV có hoa hồng cao nhất kỳ (đúng chi nhánh lịch sử)**")
                chart = (
                    alt.Chart(top_df)
                    .mark_bar(cornerRadiusEnd=5)
                    .encode(
                        y=alt.Y("TenHLV:N", sort="-x", title="Huấn luyện viên (Top 15)", axis=alt.Axis(labelLimit=180)),
                        x=alt.X("TienHoaHong:Q", title="Tiền hoa hồng (VNĐ)"),
                        color=alt.Color("MaCN:N", title="Chi nhánh"),
                        tooltip=["TenHLV", "TenCN", "TongSoBuoiDay", "TongDoanhThuBuoiDay", "TienHoaHong", "TongThuNhap"],
                    )
                    .properties(height=340, padding={"top": 10, "left": 5, "right": 5, "bottom": 5})
                )
                st.altair_chart(style_dark_chart(chart), use_container_width=True)
                st.dataframe(df_c, use_container_width=True, hide_index=True, height=300)
            elif res_c.ok:
                st.info("Không có buổi PT hoàn thành nào trong tháng/năm đã chọn (dữ liệu tập trung mạnh ở Tháng 7/2023).")
