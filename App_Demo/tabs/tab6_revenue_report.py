"""Tab 6: Báo cáo Doanh thu & Top Gói dịch vụ bán chạy (TV3 - KB05b)."""

from __future__ import annotations

import datetime

import altair as alt
import streamlit as st

from db import SqlServerClient
from ui_helpers import (
    fmt_vnd,
    get_action_result,
    render_card_header,
    render_result_header,
    render_telemetry,
    save_action_result,
    style_dark_chart,
)


def render(client: SqlServerClient, measure_io: bool) -> None:
    try:
        cn_df = client.query_df("SELECT MaCN, TenCN FROM dbo.CHI_NHANH ORDER BY MaCN")
    except Exception as exc:
        st.error(f"Không tải được danh mục chi nhánh: {exc}")
        return

    cn_labels = ["Tất cả chi nhánh (Toàn hệ thống)"] + [f"{r.MaCN} — {r.TenCN}" for r in cn_df.itertuples()]
    cn_map = {f"{r.MaCN} — {r.TenCN}": r.MaCN for r in cn_df.itertuples()}
    cn_map["Tất cả chi nhánh (Toàn hệ thống)"] = None

    # --- 1. BÁO CÁO DOANH THU ---
    render_card_header("Báo cáo doanh thu đa chiều & Tỷ trọng chi nhánh", "sp_BaoCaoDoanhThu", accent="emerald")
    with st.form("form_revenue"):
        c1, c2, c3, c4 = st.columns([1.8, 1.1, 1.1, 1.0])
        sel_cn = c1.selectbox("Chi nhánh", cn_labels)
        tu_ngay = c2.date_input("Từ ngày", value=datetime.date(2026, 1, 1))
        den_ngay = c3.date_input("Đến ngày", value=datetime.date(2026, 12, 31))
        theo_loai = c4.selectbox("Nhóm theo kỳ", ["QUY", "THANG", "NGAY", "NAM"], index=0)
        btn_rev = st.form_submit_button("Xem Báo cáo Doanh thu", type="primary")

    if btn_rev:
        params = {
            "MaCN": cn_map[sel_cn],
            "TuNgay": tu_ngay,
            "DenNgay": den_ngay,
            "TheoLoai": theo_loai,
        }

        res_rev = client.execute_sp("dbo.sp_BaoCaoDoanhThu", params, measure_io=measure_io)
        save_action_result("tab6_rev", {"res": res_rev}, rerun=False)

    saved_rev = get_action_result("tab6_rev")
    if saved_rev:
        if not render_result_header("tab6_rev", "Kết quả Báo cáo Doanh thu"):
            res_rev = saved_rev["res"]
            render_telemetry(res_rev, compact=True)
            if res_rev.ok and res_rev.dataframes:
                df_period = res_rev.dataframes[0]
                df_rank = res_rev.dataframes[1] if len(res_rev.dataframes) > 1 else None

                if not df_period.empty:
                    k1, k2, k3 = st.columns(3)
                    k1.metric("Tổng số hóa đơn", f"{int(df_period['SoHoaDon'].sum()):,}")
                    k2.metric("Tổng giảm giá", fmt_vnd(df_period["GiamGia"].sum()))
                    k3.metric("Doanh thu thực tế", fmt_vnd(df_period["DoanhThuThucTe"].sum()))

                    ch_col1, ch_col2 = st.columns([1.35, 1.0])
                    with ch_col1:
                        st.markdown("**Biểu đồ Doanh thu theo kỳ & chi nhánh**")
                        chart_p = (
                            alt.Chart(df_period)
                            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                            .encode(
                                x=alt.X("Ky:N", title="Kỳ báo cáo", axis=alt.Axis(labelAngle=0)),
                                y=alt.Y("DoanhThuThucTe:Q", title="Doanh thu thực tế (VNĐ)"),
                                color=alt.Color("MaCN:N", title="Chi nhánh"),
                                tooltip=["Ky", "MaCN", "TenCN", "SoHoaDon", "DoanhThuThucTe"],
                            )
                            .properties(height=320, padding={"top": 10, "left": 5, "right": 5, "bottom": 5})
                        )
                        st.altair_chart(style_dark_chart(chart_p), use_container_width=True)

                    with ch_col2:
                        if df_rank is not None and not df_rank.empty:
                            st.markdown("**Xếp hạng tỷ trọng Chi nhánh**")
                            chart_r = (
                                alt.Chart(df_rank)
                                .mark_bar(cornerRadiusEnd=5, color="#10B981")
                                .encode(
                                    y=alt.Y("MaCN:N", sort="-x", title="Chi nhánh"),
                                    x=alt.X("DoanhThuThucTe:Q", title="Doanh thu (VNĐ)"),
                                    tooltip=["XepHang", "MaCN", "TenCN", "SoHoaDon", "DoanhThuThucTe", "TyTrongPhanTram"],
                                )
                                .properties(height=320, padding={"top": 10, "left": 5, "right": 5, "bottom": 5})
                            )
                            st.altair_chart(style_dark_chart(chart_r), use_container_width=True)

                    t_sub1, t_sub2 = st.tabs(["Chi tiết theo kỳ", "Xếp hạng chi nhánh"])
                    with t_sub1:
                        st.dataframe(df_period, use_container_width=True, hide_index=True, height=280)
                    with t_sub2:
                        if df_rank is not None and not df_rank.empty:
                            st.dataframe(df_rank, use_container_width=True, hide_index=True)
                else:
                    st.info("Không có doanh thu nào trong khoảng thời gian đã chọn (dữ liệu nằm từ 2024-01 đến 2026-12).")

    st.divider()

    # --- 2. TOP GÓI DỊCH VỤ & SẢN PHẨM BÁN CHẠY ---
    render_card_header("Top Gói dịch vụ & Sản phẩm bán chạy", "sp_TopGoiDichVuBanChay", accent="cyan")
    with st.form("form_top_selling"):
        c1, c2, c3, c4 = st.columns([1.8, 0.9, 0.9, 1.2])
        sel_cn_top = c1.selectbox("Chi nhánh", cn_labels, key="t6_top_cn")
        top_n = c2.number_input("Top N", min_value=3, max_value=30, value=10, step=1)
        so_thang = c3.number_input("Số tháng gần nhất", min_value=1, max_value=36, value=6, step=1)
        den_ngay_top = c4.date_input("Tính đến ngày", value=datetime.date(2026, 12, 7))
        btn_top = st.form_submit_button("Xem Top bán chạy", type="primary")

    if btn_top:
        params_top = {
            "MaCN": cn_map[sel_cn_top],
            "TopN": int(top_n),
            "SoThang": int(so_thang),
            "DenNgay": den_ngay_top,
        }
        res_top = client.execute_sp("dbo.sp_TopGoiDichVuBanChay", params_top, measure_io=measure_io)
        save_action_result("tab6_top", {"res": res_top}, rerun=False)

    saved_top = get_action_result("tab6_top")
    if saved_top:
        if not render_result_header("tab6_top", "Kết quả Top Gói & Sản phẩm bán chạy"):
            res_top = saved_top["res"]
            render_telemetry(res_top, compact=True)
            if res_top.ok and not res_top.df.empty:
                df_t = res_top.df
                st.markdown("**Top Gói dịch vụ & Sản phẩm mang lại doanh thu cao nhất**")
                chart_t = (
                    alt.Chart(df_t)
                    .mark_bar(cornerRadiusEnd=5)
                    .encode(
                        y=alt.Y("Ten:N", sort="-x", title="Gói dịch vụ / Sản phẩm", axis=alt.Axis(labelLimit=200)),
                        x=alt.X("DoanhThu:Q", title="Doanh thu (VNĐ)"),
                        color=alt.Color("Loai:N", title="Phân loại"),
                        tooltip=["XepHang", "Loai", "Ma", "Ten", "SoLuotMua", "SoLuongBan", "DoanhThu"],
                    )
                    .properties(height=350, padding={"top": 10, "left": 5, "right": 5, "bottom": 5})
                )
                st.altair_chart(style_dark_chart(chart_t), use_container_width=True)
                st.dataframe(df_t, use_container_width=True, hide_index=True)
            elif res_top.ok:
                st.info("Không có dữ liệu bán chạy trong khoảng thời gian này.")
