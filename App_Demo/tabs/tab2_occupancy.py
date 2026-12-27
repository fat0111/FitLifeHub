"""Tab 2: Tra cứu Check-in trong ngày & Báo cáo tỷ lệ lấp đầy (TV1 - KB02)."""

from __future__ import annotations

import datetime

import altair as alt
import pandas as pd
import streamlit as st

from db import SqlServerClient
from ui_helpers import (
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

    # --- PHẦN A: TRA CỨU CHECK-IN TRONG NGÀY ---
    render_card_header("Tra cứu lượt Check-in trong ngày", "sp_TraCuuCheckInTrongNgay", accent="cyan")
    with st.form("form_tracuu_checkin"):
        c1, c2, c3, c4 = st.columns([2, 1.3, 1, 1])
        cn_sel_1 = c1.selectbox("Chi nhánh", cn_labels, index=0, key="t2_cn1")
        ngay_sel = c2.date_input("Ngày tra cứu", value=datetime.date(2024, 9, 3), key="t2_ngay")
        gio_tu = c3.time_input("Từ giờ", value=datetime.time(5, 0), key="t2_gtu")
        gio_den = c4.time_input("Đến giờ", value=datetime.time(22, 0), key="t2_gden")
        btn_day = st.form_submit_button("Tra cứu Check-in", type="primary")

    if btn_day:
        params_day = {
            "MaCN": cn_map[cn_sel_1],
            "Ngay": ngay_sel,
            "KhungGioTu": gio_tu,
            "KhungGioDen": gio_den,
        }
        res_day = client.execute_sp("dbo.sp_TraCuuCheckInTrongNgay", params_day, measure_io=measure_io)
        save_action_result("tab2_day", {"res": res_day}, rerun=False)

    saved_day = get_action_result("tab2_day")
    if saved_day:
        if not render_result_header("tab2_day", "Kết quả Tra cứu Check-in trong ngày"):
            res_day = saved_day["res"]
            render_telemetry(res_day, compact=True)
            if res_day.ok:
                df_day = res_day.df
                if df_day.empty:
                    st.info(
                        "Không có lượt check-in nào trong ngày/khung giờ đã chọn "
                        "(dữ liệu mẫu tập trung từ 2024-01-01 đến 2026-10-26)."
                    )
                else:
                    total_in = len(df_day)
                    active_cnt = (
                        int(df_day["TrangThaiTap"].astype(str).str.contains("Đang", case=False, na=False).sum())
                        if "TrangThaiTap" in df_day.columns
                        else 0
                    )
                    done_cnt = total_in - active_cnt
                    avg_dur = (
                        pd.to_numeric(df_day["ThoiLuongPhut"], errors="coerce").dropna().mean()
                        if "ThoiLuongPhut" in df_day.columns
                        else float("nan")
                    )
                    dur_str = f"{avg_dur:.1f} phút" if pd.notna(avg_dur) else "—"

                    k1, k2, k3 = st.columns(3)
                    k1.metric("Tổng lượt Check-in", f"{total_in:,}")
                    k2.metric("Đang tập / Đã rời phòng", f"{active_cnt:,} / {done_cnt:,}")
                    k3.metric("Thời lượng tập trung bình", dur_str)

                    st.dataframe(df_day, use_container_width=True, hide_index=True, height=280)

    st.divider()

    # --- PHẦN B: THỐNG KÊ TỶ LỆ LẤP ĐẦY ---
    render_card_header("Thống kê Tỷ lệ lấp đầy theo khung giờ", "sp_ThongKeTyLeLapDay", accent="emerald")
    with st.form("form_lapday"):
        c1, c2, c3, c4 = st.columns([2, 1.2, 1.2, 1.1])
        cn_sel_2 = c1.selectbox("Chi nhánh", cn_labels, index=1 if len(cn_labels) > 1 else 0, key="t2_cn2")
        tu_ngay = c2.date_input("Từ ngày", value=datetime.date(2026, 6, 1), key="t2_tu")
        den_ngay = c3.date_input("Đến ngày", value=datetime.date(2026, 6, 30), key="t2_den")
        suc_chua = c4.number_input("Sức chứa/CN", min_value=10, value=200, step=10, key="t2_sc")
        btn_occ = st.form_submit_button("Chạy Báo cáo Tỷ lệ lấp đầy", type="primary")

    if btn_occ:
        params_occ = {
            "MaCN": cn_map[cn_sel_2],
            "TuNgay": tu_ngay,
            "DenNgay": den_ngay,
            "SucChuaMoiChiNhanh": int(suc_chua),
        }
        res_occ = client.execute_sp("dbo.sp_ThongKeTyLeLapDay", params_occ, measure_io=measure_io)
        save_action_result("tab2_occ", {"res": res_occ}, rerun=False)

    saved_occ = get_action_result("tab2_occ")
    if saved_occ:
        if not render_result_header("tab2_occ", "Kết quả Thống kê Tỷ lệ lấp đầy"):
            res_occ = saved_occ["res"]
            render_telemetry(res_occ, compact=True)
            if res_occ.ok:
                df_occ = res_occ.df
                if df_occ.empty or int(df_occ["SoLuotCheckIn"].sum()) == 0:
                    st.info(
                        "Không phát sinh lượt check-in nào trong khoảng ngày đã chọn "
                        "(dữ liệu mẫu nằm trong khoảng 2024-01-01 đến 2026-10-26)."
                    )
                else:
                    total_occ = int(df_occ["SoLuotCheckIn"].sum())
                    peak_row = df_occ.loc[df_occ["SoLuotCheckIn"].idxmax()]
                    max_conc = float(df_occ["SoHienDienDongThoiTB"].max())

                    m1, m2, m3 = st.columns(3)
                    m1.metric("Tổng lượt Check-in trong kỳ", f"{total_occ:,}")
                    m2.metric(
                        "Khung giờ đông nhất",
                        str(peak_row["TenKhungGio"]),
                        delta=f"{float(peak_row['TyTrongLuuLuongPhanTram']):.1f}% lưu lượng",
                        delta_color="off",
                    )
                    m3.metric("Hiện diện đồng thời TB cao nhất", f"{max_conc:.2f} người")

                    df_plot = df_occ.copy()
                    df_plot["LabelPct"] = df_plot["TyLeLapDayPhanTram"].map(lambda v: f"{float(v):.2f}%")

                    ch1, ch2 = st.columns(2)
                    with ch1:
                        st.markdown("**Số lượt Check-in theo khung giờ**")
                        base_cnt = alt.Chart(df_plot).encode(
                            x=alt.X(
                                "TenKhungGio:N",
                                sort=None,
                                title="Khung giờ",
                                axis=alt.Axis(labelAngle=0, labelLimit=160),
                            ),
                            y=alt.Y("SoLuotCheckIn:Q", title="Số lượt Check-in"),
                            tooltip=["TenKhungGio", "SoLuotCheckIn", "TyTrongLuuLuongPhanTram"],
                        )
                        bars_cnt = base_cnt.mark_bar(
                            cornerRadiusTopLeft=6, cornerRadiusTopRight=6, color="#10B981"
                        )
                        txt_cnt = base_cnt.mark_text(
                            dy=-8, color="#E2E8F0", fontWeight=600, fontSize=11
                        ).encode(text=alt.Text("SoLuotCheckIn:Q", format=","))
                        chart_cnt = (bars_cnt + txt_cnt).properties(
                            height=290, padding={"top": 22, "left": 5, "right": 5, "bottom": 5}
                        )
                        st.altair_chart(style_dark_chart(chart_cnt), use_container_width=True)

                    with ch2:
                        st.markdown("**Tỷ lệ lấp đầy trung bình (%)**")
                        base_pct = alt.Chart(df_plot).encode(
                            x=alt.X(
                                "TenKhungGio:N",
                                sort=None,
                                title="Khung giờ",
                                axis=alt.Axis(labelAngle=0, labelLimit=160),
                            ),
                            y=alt.Y("TyLeLapDayPhanTram:Q", title="Tỷ lệ lấp đầy (%)"),
                            tooltip=["TenKhungGio", "TyLeLapDayPhanTram", "SoHienDienDongThoiTB"],
                        )
                        bars_pct = base_pct.mark_bar(
                            cornerRadiusTopLeft=6, cornerRadiusTopRight=6, color="#38BDF8"
                        )
                        txt_pct = base_pct.mark_text(
                            dy=-8, color="#E2E8F0", fontWeight=600, fontSize=11
                        ).encode(text="LabelPct:N")
                        chart_pct = (bars_pct + txt_pct).properties(
                            height=290, padding={"top": 22, "left": 5, "right": 5, "bottom": 5}
                        )
                        st.altair_chart(style_dark_chart(chart_pct), use_container_width=True)

                    st.dataframe(df_occ, use_container_width=True, hide_index=True)
