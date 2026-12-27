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


def _subtract_months(d: datetime.date, months: int) -> datetime.date:
    """Tính gần đúng ngày bắt đầu khi lùi về trước N tháng (để hiển thị chú thích rõ ràng)."""
    total = d.year * 12 + (d.month - 1) - months
    y, m0 = divmod(total, 12)
    m = m0 + 1
    # Giới hạn ngày hợp lệ trong tháng (tránh lỗi 30/02, 31/04...)
    import calendar
    last_day = calendar.monthrange(y, m)[1]
    return datetime.date(y, m, min(d.day, last_day))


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
        btn_rev = st.form_submit_button(
            "Xem Báo cáo Doanh thu",
            icon=":material/bar_chart:",
            type="primary",
        )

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

                    # Gom tổng theo kỳ để biểu đồ cột sạch, dễ đọc (không chồng 12 dải màu gây rối)
                    df_by_ky = (
                        df_period.groupby("Ky", as_index=False)
                        .agg(SoHoaDon=("SoHoaDon", "sum"), DoanhThuThucTe=("DoanhThuThucTe", "sum"))
                    )
                    df_by_ky["DoanhThuFmt"] = df_by_ky["DoanhThuThucTe"].map(fmt_vnd)
                    x_angle = 0 if len(df_by_ky) <= 6 else -45

                    base_p = alt.Chart(df_by_ky).encode(
                        x=alt.X("Ky:N", sort=None, title="Kỳ báo cáo", axis=alt.Axis(labelAngle=x_angle)),
                        y=alt.Y("DoanhThuThucTe:Q", title="Doanh thu thực tế (VNĐ)", axis=alt.Axis(format=",.0f")),
                        tooltip=[
                            alt.Tooltip("Ky:N", title="Kỳ"),
                            alt.Tooltip("SoHoaDon:Q", title="Số hóa đơn", format=","),
                            alt.Tooltip("DoanhThuFmt:N", title="Doanh thu thực tế"),
                        ],
                    )
                    bar_kw = {"cornerRadiusTopLeft": 6, "cornerRadiusTopRight": 6, "color": "#10B981"}
                    if len(df_by_ky) <= 4:
                        bar_kw["size"] = 56
                    bars_p = base_p.mark_bar(**bar_kw)
                    if len(df_by_ky) <= 6:
                        df_by_ky["ShortLbl"] = df_by_ky["DoanhThuThucTe"].map(
                            lambda v: f"{v / 1e9:.2f} tỷ" if v >= 1e9 else f"{v / 1e6:.0f} tr"
                        )
                        txt_p = (
                            alt.Chart(df_by_ky)
                            .mark_text(dy=-8, color="#E2E8F0", fontWeight=600, fontSize=11)
                            .encode(
                                x=alt.X("Ky:N", sort=None),
                                y=alt.Y("DoanhThuThucTe:Q"),
                                text="ShortLbl:N",
                            )
                        )
                        chart_p = (bars_p + txt_p).properties(
                            height=320, padding={"top": 22, "left": 5, "right": 5, "bottom": 5}
                        )
                    else:
                        chart_p = bars_p.properties(
                            height=320, padding={"top": 12, "left": 5, "right": 5, "bottom": 5}
                        )

                    show_rank = df_rank is not None and len(df_rank) > 1
                    if show_rank:
                        ch_col1, ch_col2 = st.columns([1.2, 1.0])
                        with ch_col1:
                            st.markdown("**Tổng doanh thu thực tế theo kỳ**")
                            st.altair_chart(style_dark_chart(chart_p), use_container_width=True)
                        with ch_col2:
                            st.markdown("**Xếp hạng doanh thu theo Chi nhánh**")
                            df_r_plot = df_rank.copy()
                            df_r_plot["DoanhThuFmt"] = df_r_plot["DoanhThuThucTe"].map(fmt_vnd)
                            chart_r = (
                                alt.Chart(df_r_plot)
                                .mark_bar(cornerRadiusEnd=5, color="#38BDF8")
                                .encode(
                                    y=alt.Y("MaCN:N", sort="-x", title="Chi nhánh"),
                                    x=alt.X("DoanhThuThucTe:Q", title="Doanh thu (VNĐ)", axis=alt.Axis(format=",.0f")),
                                    tooltip=[
                                        alt.Tooltip("XepHang:Q", title="Hạng"),
                                        alt.Tooltip("TenCN:N", title="Chi nhánh"),
                                        alt.Tooltip("SoHoaDon:Q", title="Số hóa đơn", format=","),
                                        alt.Tooltip("DoanhThuFmt:N", title="Doanh thu"),
                                        alt.Tooltip("TyTrongPhanTram:Q", title="Tỷ trọng (%)", format=".2f"),
                                    ],
                                )
                                .properties(height=320, padding={"top": 10, "left": 5, "right": 5, "bottom": 5})
                            )
                            st.altair_chart(style_dark_chart(chart_r), use_container_width=True)
                    else:
                        st.markdown("**Tổng doanh thu thực tế theo kỳ**")
                        st.altair_chart(style_dark_chart(chart_p), use_container_width=True)

                    t_sub1, t_sub2 = st.tabs(["Chi tiết theo kỳ × chi nhánh", "Xếp hạng chi nhánh"])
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
        c1, c2, c3, c4 = st.columns([1.8, 0.85, 1.05, 1.2])
        sel_cn_top = c1.selectbox("Chi nhánh", cn_labels, key="t6_top_cn")
        top_n = c2.number_input("Top N", min_value=3, max_value=30, value=10, step=1)
        so_thang = c3.number_input("Lùi về trước (tháng)", min_value=1, max_value=36, value=6, step=1)
        den_ngay_top = c4.date_input("Mốc ngày kết thúc", value=datetime.date.today())
        start_preview = _subtract_months(den_ngay_top, int(so_thang))
        st.caption(
            f"Phạm vi thống kê: **{int(so_thang)} tháng gần nhất** "
            f"(từ `{start_preview.strftime('%d/%m/%Y')}` đến `{den_ngay_top.strftime('%d/%m/%Y')}`)."
        )
        btn_top = st.form_submit_button(
            "Xem Top bán chạy",
            icon=":material/leaderboard:",
            type="primary",
        )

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
                m1, m2, m3 = st.columns(3)
                m1.metric("Tổng lượt mua (Top N)", f"{int(df_t['SoLuotMua'].sum()):,}")
                m2.metric("Tổng số lượng bán", f"{int(df_t['SoLuongBan'].sum()):,}")
                m3.metric("Tổng doanh thu Top N", fmt_vnd(df_t["DoanhThu"].sum()))

                df_t_plot = df_t.copy()
                df_t_plot["DoanhThuFmt"] = df_t_plot["DoanhThu"].map(fmt_vnd)
                st.markdown("**Top Gói dịch vụ & Sản phẩm mang lại doanh thu cao nhất**")
                chart_t = (
                    alt.Chart(df_t_plot)
                    .mark_bar(cornerRadiusEnd=5)
                    .encode(
                        y=alt.Y("Ten:N", sort="-x", title="Gói dịch vụ / Sản phẩm", axis=alt.Axis(labelLimit=200)),
                        x=alt.X("DoanhThu:Q", title="Doanh thu (VNĐ)", axis=alt.Axis(format=",.0f")),
                        color=alt.Color("Loai:N", title="Phân loại"),
                        tooltip=[
                            alt.Tooltip("XepHang:Q", title="Hạng"),
                            alt.Tooltip("Loai:N", title="Phân loại"),
                            alt.Tooltip("Ten:N", title="Tên"),
                            alt.Tooltip("SoLuotMua:Q", title="Số lượt mua", format=","),
                            alt.Tooltip("SoLuongBan:Q", title="Số lượng bán", format=","),
                            alt.Tooltip("DoanhThuFmt:N", title="Doanh thu"),
                        ],
                    )
                    .properties(height=350, padding={"top": 10, "left": 5, "right": 5, "bottom": 5})
                )
                st.altair_chart(style_dark_chart(chart_t), use_container_width=True)
                st.dataframe(df_t, use_container_width=True, hide_index=True)
            elif res_top.ok:
                st.info("Không có dữ liệu bán chạy trong khoảng thời gian này.")
