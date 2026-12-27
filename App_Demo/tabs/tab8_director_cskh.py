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


def render(client: SqlServerClient, measure_io: bool) -> None:
    # --- 1. PHÂN BỔ HẠNG HỘI VIÊN ---
    st.markdown('<div class="section-heading">Phân bổ Hạng hội viên toàn hệ thống (70.000+ Hội viên)</div>', unsafe_allow_html=True)
    if st.button("Tải lại thống kê phân bổ hạng", icon=":material/refresh:", type="primary", key="t8_btn_tier") or "t8_tier_auto" not in st.session_state:
        st.session_state["t8_tier_auto"] = True
        res_tier = client.execute_sp("dbo.sp_ThongKePhanBoHangHoiVien", {}, measure_io=measure_io)
        render_telemetry(res_tier, compact=True)

        if res_tier.ok and not res_tier.df.empty:
            df_t = res_tier.df
            cols = st.columns(len(df_t))
            for col, row in zip(cols, df_t.itertuples()):
                col.metric(
                    label=f"Hạng {row.TenHang} ({row.TyLePhanTram:.1f}%)",
                    value=f"{int(row.SoLuongHoiVien):,} HV",
                    delta=f"Chi tiêu: {fmt_vnd(row.TongChiTieuNamCuaHang)}",
                    delta_color="off",
                )

            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Tỷ lệ phân bổ Hội viên theo Hạng**")
                donut = (
                    alt.Chart(df_t)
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
                        tooltip=["TenHang", "SoLuongHoiVien", "SoHoiVienDangHoatDong", "TyLePhanTram", "DiemTichLuyTrungBinh"],
                    )
                    .properties(height=290, padding={"top": 10, "left": 5, "right": 5, "bottom": 5})
                )
                st.altair_chart(style_dark_chart(donut), use_container_width=True)

            with c2:
                st.markdown("**Tổng chi tiêu năm theo từng Hạng**")
                bar = (
                    alt.Chart(df_t)
                    .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
                    .encode(
                        x=alt.X(
                            "TenHang:N",
                            sort=["Silver", "Gold", "Platinum"],
                            title="Hạng hội viên",
                            axis=alt.Axis(labelAngle=0),
                        ),
                        y=alt.Y("TongChiTieuNamCuaHang:Q", title="Tổng chi tiêu năm (VNĐ)"),
                        color=alt.Color(
                            "TenHang:N",
                            scale=alt.Scale(
                                domain=["Silver", "Gold", "Platinum"],
                                range=["#94A3B8", "#F59E0B", "#10B981"],
                            ),
                            legend=None,
                        ),
                        tooltip=["TenHang", "SoLuongHoiVien", "TongChiTieuNamCuaHang", "DiemTichLuyTrungBinh"],
                    )
                    .properties(height=290, padding={"top": 10, "left": 5, "right": 5, "bottom": 5})
                )
                st.altair_chart(style_dark_chart(bar), use_container_width=True)

            st.dataframe(df_t, use_container_width=True, hide_index=True)

    st.divider()

    # --- 2. HỘI VIÊN SẮP HẾT HẠN / LÂU KHÔNG ĐI TẬP ---
    render_card_header("Bộ lọc danh sách Hội viên cần CSKH", "sp_ThongKeHoiVienSapHetHan", accent="violet")

    with st.form("form_cskh"):
        c1, c2, c3, c4 = st.columns([1.0, 1.0, 1.6, 1.2])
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
        search_kw = c4.text_input("Lọc nhanh theo Tên / SĐT / Hạng", value="")
        btn_cskh = st.form_submit_button("Chạy Thống kê CSKH", type="primary")

    if btn_cskh:
        params = {
            "SoNgayToi": int(so_ngay_toi),
            "SoNgayKhongTap": int(so_ngay_kt),
            "CheDo": int(che_do_label[0]),
        }

        res_c = client.execute_sp("dbo.sp_ThongKeHoiVienSapHetHan", params, measure_io=measure_io)
        save_action_result("tab8_cskh", {"res": res_c, "che_do": params["CheDo"], "kw": search_kw.strip().lower()}, rerun=False)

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

                    view_df = df_c
                    kw = saved_cskh.get("kw", "")
                    if kw:
                        mask = (
                            view_df["HoTen"].astype(str).str.lower().str.contains(kw, na=False)
                            | view_df["SoDienThoai"].astype(str).str.lower().str.contains(kw, na=False)
                            | view_df["MaHang"].astype(str).str.lower().str.contains(kw, na=False)
                        )
                        view_df = view_df[mask]

                    max_show = 500
                    if len(view_df) > max_show:
                        st.caption(f"Đang hiển thị {max_show:,} / {len(view_df):,} dòng đầu tiên để trình duyệt chạy mượt.")
                    st.dataframe(view_df.head(max_show), use_container_width=True, hide_index=True, height=340)

                    csv_bytes = view_df.head(5000).to_csv(index=False).encode("utf-8-sig")
                    st.download_button(
                        label="Tải danh sách CSKH (.csv — tối đa 5.000 dòng)",
                        data=csv_bytes,
                        file_name=f"FitLifeHub_CSKH_CheDo{saved_cskh['che_do']}.csv",
                        mime="text/csv",
                    )
