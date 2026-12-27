"""Tab 8: Dashboard Giám đốc & CSKH Hội viên (TV4 - KB06b)."""

from __future__ import annotations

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


def _format_cskh_display(df):
    """Định dạng các giá trị NULL (None) sang nhãn dễ đọc cho bảng hiển thị CSKH."""
    view = df.copy()
    if "SoBuoiConLai" in view.columns:
        view["SoBuoiConLai"] = view["SoBuoiConLai"].apply(
            lambda v: "—" if (v is None or (isinstance(v, float) and v != v)) else f"{int(v):,}"
        )
    if "LanCheckInCuoi" in view.columns:
        view["LanCheckInCuoi"] = view["LanCheckInCuoi"].apply(
            lambda v: "Chưa từng check-in" if (v is None or str(v) in ("NaT", "None", "nan")) else str(v)[:19]
        )
    if "SoNgayKhongDiTap" in view.columns:
        view["SoNgayKhongDiTap"] = view["SoNgayKhongDiTap"].apply(
            lambda v: "—" if (v is None or (isinstance(v, float) and v != v)) else f"{int(v):,}"
        )
    return view


def render(client: SqlServerClient, measure_io: bool) -> None:
    # --- 1. PHÂN BỔ HẠNG HỘI VIÊN (LƯU STATE ĐỂ KHÔNG BIẾN MẤT KHI BẤM NÚT KHÁC) ---
    c_hd, c_ref = st.columns([4.5, 1.2])
    with c_hd:
        st.markdown(
            '<div class="section-heading">Phân bổ Hạng hội viên toàn hệ thống (70.000+ Hội viên)</div>',
            unsafe_allow_html=True,
        )
    with c_ref:
        btn_reload_tier = st.button(
            "Tải lại",
            icon=":material/refresh:",
            type="primary",
            key="t8_btn_tier",
            use_container_width=True,
        )

    if btn_reload_tier or get_action_result("tab8_tier") is None:
        res_tier = client.execute_sp("dbo.sp_ThongKePhanBoHangHoiVien", {}, measure_io=measure_io)
        save_action_result("tab8_tier", {"res": res_tier}, rerun=False)

    saved_tier = get_action_result("tab8_tier")
    if saved_tier:
        res_tier = saved_tier["res"]
        render_telemetry(res_tier, compact=True, update_hero=btn_reload_tier or get_action_result("tab8_cskh") is None)

        if res_tier.ok and not res_tier.df.empty:
            df_t = res_tier.df
            cols = st.columns(len(df_t))
            for col, row in zip(cols, df_t.itertuples()):
                active_n = int(row.SoHoiVienDangHoatDong)
                total_n = int(row.SoLuongHoiVien)
                inactive_n = max(0, total_n - active_n)
                col.metric(
                    label=f"Hạng {row.TenHang} ({row.TyLePhanTram:.1f}%)",
                    value=f"{total_n:,} HV",
                    delta=f"Hoạt động: {active_n:,} • Ngưng: {inactive_n:,}",
                    delta_color="off",
                )

            df_t_plot = df_t.copy()
            df_t_plot["ChiTieuFmt"] = df_t_plot["TongChiTieuNamCuaHang"].map(fmt_vnd)
            df_t_plot["ChiTieuShort"] = df_t_plot["TongChiTieuNamCuaHang"].map(
                lambda v: f"{float(v) / 1e9:.1f} tỷ"
            )

            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Tỷ lệ phân bổ Hội viên theo Hạng**")
                donut = (
                    alt.Chart(df_t_plot)
                    .mark_arc(innerRadius=55, outerRadius=105)
                    .encode(
                        theta=alt.Theta("SoLuongHoiVien:Q", title="Số lượng hội viên"),
                        color=alt.Color(
                            "TenHang:N",
                            scale=alt.Scale(
                                domain=["Silver", "Gold", "Platinum"],
                                range=["#94A3B8", "#F59E0B", "#10B981"],
                            ),
                            title="Hạng hội viên",
                        ),
                        tooltip=[
                            alt.Tooltip("TenHang:N", title="Hạng"),
                            alt.Tooltip("SoLuongHoiVien:Q", title="Tổng HV", format=","),
                            alt.Tooltip("SoHoiVienDangHoatDong:Q", title="Đang hoạt động", format=","),
                            alt.Tooltip("TyLePhanTram:Q", title="Tỷ lệ (%)", format=".2f"),
                            alt.Tooltip("DiemTichLuyTrungBinh:Q", title="Điểm TB", format=",.1f"),
                        ],
                    )
                    .properties(height=295, padding={"top": 12, "left": 5, "right": 5, "bottom": 5})
                )
                st.altair_chart(style_dark_chart(donut), use_container_width=True)

            with c2:
                st.markdown("**Tổng chi tiêu năm theo từng Hạng**")
                base_bar = alt.Chart(df_t_plot).encode(
                    x=alt.X(
                        "TenHang:N",
                        sort=["Silver", "Gold", "Platinum"],
                        title="Hạng hội viên",
                        axis=alt.Axis(labelAngle=0),
                    ),
                    y=alt.Y(
                        "TongChiTieuNamCuaHang:Q",
                        title="Tổng chi tiêu năm (VNĐ)",
                        axis=alt.Axis(format=",.0f"),
                    ),
                    tooltip=[
                        alt.Tooltip("TenHang:N", title="Hạng"),
                        alt.Tooltip("SoLuongHoiVien:Q", title="Tổng HV", format=","),
                        alt.Tooltip("ChiTieuFmt:N", title="Tổng chi tiêu năm"),
                        alt.Tooltip("DiemTichLuyTrungBinh:Q", title="Điểm TB", format=",.1f"),
                    ],
                )
                bars = base_bar.mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, size=56).encode(
                    color=alt.Color(
                        "TenHang:N",
                        scale=alt.Scale(
                            domain=["Silver", "Gold", "Platinum"],
                            range=["#94A3B8", "#F59E0B", "#10B981"],
                        ),
                        legend=None,
                    )
                )
                txt = base_bar.mark_text(dy=-8, color="#E2E8F0", fontWeight=600, fontSize=11).encode(
                    text="ChiTieuShort:N"
                )
                bar_chart = (bars + txt).properties(
                    height=295, padding={"top": 22, "left": 5, "right": 5, "bottom": 5}
                )
                st.altair_chart(style_dark_chart(bar_chart), use_container_width=True)

            st.dataframe(df_t, use_container_width=True, hide_index=True)

    st.divider()

    # --- 2. HỘI VIÊN SẮP HẾT HẠN / LÂU KHÔNG ĐI TẬP ---
    render_card_header("Bộ lọc danh sách Hội viên cần CSKH", "sp_ThongKeHoiVienSapHetHan", accent="violet")

    with st.form("form_cskh"):
        c1, c2, c3 = st.columns([1.0, 1.0, 2.0])
        so_ngay_toi = c1.number_input("Sắp hết hạn trong (ngày)", min_value=1, max_value=365, value=30, step=5)
        so_ngay_kt = c2.number_input("Không đi tập quá (ngày)", min_value=1, max_value=365, value=30, step=5)
        che_do_label = c3.selectbox(
            "Chế độ lọc (@CheDo)",
            [
                "0 — Cả 2 nhóm (Sắp hết hạn HOẶC lâu không tập)",
                "1 — Chỉ hội viên sắp hết hạn gói",
                "2 — Chỉ hội viên lâu không đi tập",
            ],
            index=0,
        )
        btn_cskh = st.form_submit_button(
            "Chạy Thống kê CSKH",
            icon=":material/manage_accounts:",
            type="primary",
        )

    if btn_cskh:
        params = {
            "SoNgayToi": int(so_ngay_toi),
            "SoNgayKhongTap": int(so_ngay_kt),
            "CheDo": int(che_do_label[0]),
        }
        res_c = client.execute_sp("dbo.sp_ThongKeHoiVienSapHetHan", params, measure_io=measure_io)
        save_action_result("tab8_cskh", {"res": res_c, "che_do": params["CheDo"]}, rerun=False)

    saved_cskh = get_action_result("tab8_cskh")
    if saved_cskh:
        if not render_result_header("tab8_cskh", "Danh sách Hội viên cần CSKH"):
            res_c = saved_cskh["res"]
            render_telemetry(res_c, compact=True)
            if res_c.ok:
                df_c = res_c.df
                if df_c.empty:
                    st.info("Không có hội viên nào thỏa điều kiện lọc hiện tại. Hãy thử tăng số ngày hoặc chọn Chế độ 0 / 2.")
                else:
                    k1, k2, k3 = st.columns(3)
                    k1.metric("Tổng hồ sơ cần CSKH", f"{len(df_c):,}")
                    k2.metric("Số hội viên duy nhất", f"{df_c['MaHV'].nunique():,}")
                    plat_cnt = int((df_c["MaHang"] == "PLATINUM").sum()) if "MaHang" in df_c.columns else 0
                    k3.metric("Hội viên Platinum ưu tiên", f"{plat_cnt:,}")

                    # Ô lọc nhanh nằm ngoài form -> lọc tức thì trong RAM không cần gọi lại SQL Server
                    search_kw = st.text_input(
                        "Lọc nhanh trong kết quả (Tên / SĐT / Hạng / Lý do)",
                        value="",
                        placeholder="Ví dụ: Platinum, 090..., Nguyễn...",
                        key="t8_live_filter",
                    )
                    view_df = df_c
                    kw = search_kw.strip().lower()
                    if kw:
                        mask = (
                            view_df["HoTen"].astype(str).str.lower().str.contains(kw, na=False)
                            | view_df["SoDienThoai"].astype(str).str.lower().str.contains(kw, na=False)
                            | view_df["MaHang"].astype(str).str.lower().str.contains(kw, na=False)
                            | view_df["LyDoCanCSKH"].astype(str).str.lower().str.contains(kw, na=False)
                        )
                        view_df = view_df[mask]

                    max_show = 500
                    if len(view_df) > max_show:
                        st.caption(f"Đang hiển thị {max_show:,} / {len(view_df):,} dòng đầu tiên để trình duyệt chạy mượt.")
                    elif kw:
                        st.caption(f"Khớp **{len(view_df):,}** / {len(df_c):,} dòng với từ khóa `{search_kw.strip()}`.")

                    display_df = _format_cskh_display(view_df.head(max_show))
                    st.dataframe(display_df, use_container_width=True, hide_index=True, height=340)

                    csv_bytes = view_df.head(5000).to_csv(index=False).encode("utf-8-sig")
                    st.download_button(
                        label="Tải danh sách CSKH (.csv — tối đa 5.000 dòng)",
                        icon=":material/download:",
                        data=csv_bytes,
                        file_name=f"FitLifeHub_CSKH_CheDo{saved_cskh['che_do']}.csv",
                        mime="text/csv",
                    )
