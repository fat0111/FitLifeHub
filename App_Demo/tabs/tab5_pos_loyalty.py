"""Tab 5: POS Bán hàng, Thanh toán & Loyalty (TV3 - KB05a)."""

from __future__ import annotations

import html
import json
import uuid
from typing import Any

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
)

# Danh mục quà tặng / voucher quy đổi điểm thưởng tại quầy POS
REWARD_CATALOG: list[tuple[str, int | None, str]] = [
    ("Nước uống / Protein Shake — 10 điểm", 10, "Đổi quà: Nước uống / Protein Shake"),
    ("Voucher giảm 50.000 đ mua sản phẩm — 25 điểm", 25, "Đổi quà: Voucher giảm 50.000 đ sản phẩm"),
    ("1 buổi Spa & Sauna miễn phí — 50 điểm", 50, "Đổi quà: 1 buổi Spa & Sauna miễn phí"),
    ("1 buổi tập PT 1-1 trải nghiệm — 100 điểm", 100, "Đổi quà: 1 buổi tập PT 1-1 trải nghiệm"),
    ("Tùy chỉnh số điểm & ghi chú khác", None, ""),
]


def _get_member_loyalty(client: SqlServerClient, ma_hv: int | None) -> dict[str, Any]:
    if not ma_hv or ma_hv <= 0:
        return {}
    row = client.query_one(
        """
        SELECT hv.MaHV, hv.HoTen, hv.DiemTichLuy, hv.TongChiTieuNam, hv.MaHang,
               h.TenHang, hv.TrangThai
        FROM dbo.HOI_VIEN hv
        LEFT JOIN dbo.HANG_HOI_VIEN h ON h.MaHang = hv.MaHang
        WHERE hv.MaHV = ?
        """,
        (ma_hv,),
    )
    return row or {}


def _get_invoice_state(client: SqlServerClient, ma_hd: int) -> dict[str, Any]:
    row = client.query_one(
        """
        SELECT hd.MaHD, hd.TrangThai AS TrangThaiHD, hd.ThanhTien, hd.MaHV,
               hv.DiemTichLuy, hv.TongChiTieuNam, hv.MaHang
        FROM dbo.HOA_DON hd
        LEFT JOIN dbo.HOI_VIEN hv ON hv.MaHV = hd.MaHV
        WHERE hd.MaHD = ?
        """,
        (ma_hd,),
    )
    return row or {}


def _render_loyalty_strip(info: dict[str, Any], allow_walkin: bool = False, ma_hv: int = 0) -> None:
    if allow_walkin and ma_hv == 0:
        st.markdown(
            """
            <div class="member-strip">
                <span><strong>Khách vãng lai</strong> (không tích điểm Loyalty)</span>
                <span class="kpi-pill pill-cyan">MaHV = NULL</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    if info.get("HoTen"):
        hang = str(info.get("MaHang") or "—")
        pts = int(info.get("DiemTichLuy") or 0)
        spend = fmt_vnd(info.get("TongChiTieuNam"))
        tt = str(info.get("TrangThai") or "")
        pill_cls = "pill-emerald" if tt == "Hoạt động" else "pill-rose"
        st.markdown(
            f"""
            <div class="member-strip">
                <span><strong>{html.escape(str(info['HoTen']))}</strong> (HV #{int(info['MaHV'])}) • Chi tiêu năm: <strong>{html.escape(spend)}</strong> • <strong>{pts:,} điểm</strong></span>
                <span class="kpi-pill {pill_cls}">{html.escape(hang)} • {html.escape(tt)}</span>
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
        cn_df = client.query_df("SELECT MaCN, TenCN FROM dbo.CHI_NHANH WHERE TrangThai = N'Hoạt động' ORDER BY MaCN")
        nv_df = client.query_df(
            """
            SELECT MaNV, HoTen, ChucVu, MaCNHienTai
            FROM dbo.NHAN_VIEN
            WHERE TrangThai = N'Đang làm'
            ORDER BY MaCNHienTai, MaNV
            """
        )
        goi_df = client.query_df(
            """
            SELECT MaGoi, TenGoi, LoaiGoi, GiaTien, ThoiHanThang, SoBuoiPT
            FROM dbo.GOI_DICH_VU
            WHERE TrangThai = N'Đang kinh doanh'
            ORDER BY GiaTien DESC
            """
        )
        sp_df = client.query_df(
            """
            SELECT MaSP, TenSP, LoaiSP, GiaBan
            FROM dbo.SAN_PHAM
            WHERE TrangThai = N'Đang kinh doanh'
            ORDER BY GiaBan ASC
            """
        )
        # Gợi ý nhanh 3 mã HV tiêu biểu (Silver sắp lên Gold, Gold sắp lên Platinum, Platinum nhiều điểm)
        samples = client.query_df(
            """
            SELECT MaHV, MaHang, TongChiTieuNam, DiemTichLuy FROM (
                SELECT TOP 1 MaHV, MaHang, TongChiTieuNam, DiemTichLuy, 1 AS Ord
                FROM dbo.HOI_VIEN WHERE TrangThai = N'Hoạt động' AND MaHang = 'SILVER'
                ORDER BY TongChiTieuNam DESC
                UNION ALL
                SELECT TOP 1 MaHV, MaHang, TongChiTieuNam, DiemTichLuy, 2 AS Ord
                FROM dbo.HOI_VIEN WHERE TrangThai = N'Hoạt động' AND MaHang = 'GOLD'
                ORDER BY TongChiTieuNam DESC
                UNION ALL
                SELECT TOP 1 MaHV, MaHang, TongChiTieuNam, DiemTichLuy, 3 AS Ord
                FROM dbo.HOI_VIEN WHERE TrangThai = N'Hoạt động' AND MaHang = 'PLATINUM'
                ORDER BY DiemTichLuy DESC
            ) s ORDER BY Ord
            """
        )
    except Exception as exc:
        st.error(f"Không tải được danh mục POS: {exc}")
        return

    default_buy_hv = int(samples.iloc[0]["MaHV"]) if not samples.empty else 100
    default_redeem_hv = int(samples.iloc[-1]["MaHV"]) if not samples.empty else 100

    if not samples.empty:
        hint_parts = [
            f"**{r.MaHang}:** `MaHV = {int(r.MaHV)}` ({fmt_vnd(r.TongChiTieuNam)}, {int(r.DiemTichLuy):,} điểm)"
            for r in samples.itertuples()
        ]
        st.caption(
            "Tra cứu trực tiếp toàn bộ **70.000+ hội viên** theo `MaHV` (Index Seek). Gợi ý nhanh: "
            + "  •  ".join(hint_parts)
        )

    # --- 1. TẠO HÓA ĐƠN & THANH TOÁN ---
    col_create, col_pay = st.columns(2, gap="medium")

    with col_create:
        render_card_header("Lập hóa đơn bán hàng", "sp_TaoHoaDon", accent="emerald")
        cn_opts = [f"{r.MaCN} — {r.TenCN}" for r in cn_df.itertuples()]
        cn_map = {f"{r.MaCN} — {r.TenCN}": r.MaCN for r in cn_df.itertuples()}

        goi_opts = ["(Không chọn gói)"] + [
            f"{r.MaGoi} — {r.TenGoi} ({fmt_vnd(r.GiaTien)})" for r in goi_df.itertuples()
        ]
        goi_map = {f"{r.MaGoi} — {r.TenGoi} ({fmt_vnd(r.GiaTien)})": r.MaGoi for r in goi_df.itertuples()}

        sp_opts = ["(Không chọn sản phẩm)"] + [
            f"{r.MaSP} — {r.TenSP} ({fmt_vnd(r.GiaBan)})" for r in sp_df.itertuples()
        ]
        sp_map = {f"{r.MaSP} — {r.TenSP} ({fmt_vnd(r.GiaBan)})": r.MaSP for r in sp_df.itertuples()}

        with st.container(key="card_pos_create"):
            c_cn, c_nv = st.columns(2)
            sel_cn_label = c_cn.selectbox("Chi nhánh lập hóa đơn", cn_opts, key="t5_cn")
            sel_cn = cn_map[sel_cn_label]

            nv_in_cn = nv_df[nv_df["MaCNHienTai"] == sel_cn]
            if nv_in_cn.empty:
                nv_in_cn = nv_df
            nv_opts = [f"NV #{int(r.MaNV)} — {r.HoTen} ({r.ChucVu})" for r in nv_in_cn.itertuples()]
            nv_map = {opt: int(nv_in_cn.iloc[i]["MaNV"]) for i, opt in enumerate(nv_opts)}

            sel_nv_l = c_nv.selectbox("Nhân viên lập HĐ (thuộc CN)", nv_opts, key=f"t5_nv_{sel_cn}")

            ma_hv_buy = st.number_input(
                "Mã hội viên mua hàng (nhập 0 nếu khách vãng lai)",
                min_value=0,
                value=default_buy_hv,
                step=1,
                key="t5_hv_buy_id",
            )
            hv_buy_info = _get_member_loyalty(client, int(ma_hv_buy))
            _render_loyalty_strip(hv_buy_info, allow_walkin=True, ma_hv=int(ma_hv_buy))

            c_g, c_gq = st.columns([2.5, 1])
            sel_goi = c_g.selectbox("Gói dịch vụ", goi_opts, index=1 if len(goi_opts) > 1 else 0, key="t5_goi")
            qty_goi = c_gq.number_input("SL gói", min_value=1, max_value=5, value=1, key="t5_qty_goi")

            c_s, c_sq = st.columns([2.5, 1])
            sel_sp = c_s.selectbox("Sản phẩm bán lẻ", sp_opts, index=0, key="t5_sp")
            qty_sp = c_sq.number_input("SL SP", min_value=1, max_value=20, value=1, key="t5_qty_sp")

            giam_gia = st.number_input("Giảm giá (VNĐ)", min_value=0, value=0, step=50_000, key="t5_disc")
            btn_create = st.button(
                "Tạo hóa đơn (Chờ thanh toán)",
                icon=":material/receipt_long:",
                type="primary",
                key="btn_create_inv",
                use_container_width=True,
            )

        if btn_create:
            cart: list[dict[str, Any]] = []
            if sel_goi in goi_map:
                cart.append({"MaGoi": goi_map[sel_goi], "SoLuong": int(qty_goi)})
            if sel_sp in sp_map:
                cart.append({"MaSP": sp_map[sel_sp], "SoLuong": int(qty_sp)})
            if not cart:
                st.warning("Vui lòng chọn ít nhất 1 gói dịch vụ hoặc 1 sản phẩm.")
            else:
                res = client.execute_sp(
                    "dbo.sp_TaoHoaDon",
                    {
                        "MaCN": sel_cn,
                        "MaNV": nv_map[sel_nv_l],
                        "MaHV": int(ma_hv_buy) if int(ma_hv_buy) > 0 else None,
                        "GioHang": json.dumps(cart, ensure_ascii=False),
                        "GiamGia": float(giam_gia),
                    },
                    measure_io=measure_io,
                )
                save_action_result("tab5_create", {"res": res}, rerun=True)

        saved_create = get_action_result("tab5_create")
        if saved_create:
            if not render_result_header("tab5_create", "Kết quả Lập hóa đơn"):
                res_c = saved_create["res"]
                render_telemetry(res_c, compact=True)
                if res_c.ok and not res_c.df.empty:
                    st.success("Tạo hóa đơn thành công! Hóa đơn mới đã xuất hiện ở khung thanh toán bên phải.")
                    st.dataframe(res_c.df, use_container_width=True, hide_index=True)

    with col_pay:
        render_card_header("Thanh toán & Kích hoạt Loyalty", "sp_ThanhToanHoaDon", accent="cyan")
        pending_hd = client.query_df(
            """
            SELECT TOP 25 hd.MaHD, hd.MaCN, hd.MaHV, hv.HoTen, hd.ThanhTien, hd.NgayLap, hd.TrangThai
            FROM dbo.HOA_DON hd
            LEFT JOIN dbo.HOI_VIEN hv ON hv.MaHV = hd.MaHV
            WHERE hd.TrangThai = N'Chờ thanh toán'
            ORDER BY hd.MaHD DESC
            """
        )
        if pending_hd.empty:
            with st.container(key="card_pos_pay_empty"):
                st.info("Hiện chưa có hóa đơn ở trạng thái 'Chờ thanh toán'. Hãy tạo 1 hóa đơn ở cột bên trái!")
        else:
            hd_opts = [
                f"HD #{int(r.MaHD)} — {r.MaCN} | HV #{int(r.MaHV) if r.MaHV and r.MaHV == r.MaHV else 0} ({r.HoTen or 'Khách lẻ'}) | {fmt_vnd(r.ThanhTien)}"
                for r in pending_hd.itertuples()
            ]
            hd_map = {opt: pending_hd.iloc[i].to_dict() for i, opt in enumerate(hd_opts)}
            with st.container(key="card_pos_pay"):
                sel_hd_l = st.selectbox("Chọn hóa đơn chờ thanh toán", hd_opts, key="t5_pay_hd")
                c_m, c_tx = st.columns(2)
                hinh_thuc = c_m.selectbox("Hình thức thanh toán", ["Tiền mặt", "VNPay", "Thẻ"], key="t5_pay_method")
                if hinh_thuc == "Tiền mặt":
                    ma_gd = c_tx.text_input(
                        "Mã giao dịch ngoài",
                        value="",
                        placeholder="Không áp dụng cho Tiền mặt",
                        disabled=True,
                        key="t5_tx_cash",
                    )
                else:
                    prefix = "VNP" if hinh_thuc == "VNPay" else "CARD"
                    auto_key = f"t5_auto_tx_{prefix}"
                    if auto_key not in st.session_state:
                        st.session_state[auto_key] = f"{prefix}_DEMO_{uuid.uuid4().hex[:8].upper()}"
                    ma_gd = c_tx.text_input(
                        f"Mã giao dịch ngoài ({hinh_thuc})",
                        key=auto_key,
                    )
                btn_pay = st.button(
                    "Xác nhận Thanh toán",
                    icon=":material/payments:",
                    key="btn_pay_inv",
                    use_container_width=True,
                )

            if btn_pay:
                hd_row = hd_map[sel_hd_l]
                ma_hd = int(hd_row["MaHD"])
                before = _get_invoice_state(client, ma_hd)
                if hinh_thuc == "Tiền mặt":
                    ext_tx = None
                else:
                    ext_tx = ma_gd.strip() or f"VNP_DEMO_{uuid.uuid4().hex[:8].upper()}"
                    # Làm mới mã tự sinh cho lần thanh toán tiếp theo
                    prefix = "VNP" if hinh_thuc == "VNPay" else "CARD"
                    st.session_state.pop(f"t5_auto_tx_{prefix}", None)

                res_p = client.execute_sp(
                    "dbo.sp_ThanhToanHoaDon",
                    {
                        "MaHD": ma_hd,
                        "HinhThucTT": hinh_thuc,
                        "MaGiaoDichNgoai": ext_tx,
                    },
                    measure_io=measure_io,
                )
                after = _get_invoice_state(client, ma_hd)
                save_action_result("tab5_pay", {"res": res_p, "before": before, "after": after}, rerun=True)

        saved_pay = get_action_result("tab5_pay")
        if saved_pay:
            if not render_result_header("tab5_pay", "Kết quả Thanh toán & Loyalty"):
                res_p = saved_pay["res"]
                render_telemetry(res_p, compact=True)
                if res_p.ok and not res_p.df.empty:
                    st.success("Thanh toán thành công — Trigger Loyalty đã tự động cộng điểm & xét nâng hạng!")
                    st.dataframe(res_p.df, use_container_width=True, hide_index=True)
                render_before_after_metrics(
                    "Đối chiếu trạng thái Hóa đơn & Loyalty Hội viên Trước → Sau:",
                    saved_pay["before"],
                    saved_pay["after"],
                    [
                        ("TrangThaiHD", "Trạng thái HĐ", "text"),
                        ("DiemTichLuy", "Điểm tích lũy", "int"),
                        ("TongChiTieuNam", "Tổng chi tiêu năm", "vnd"),
                        ("MaHang", "Hạng hội viên", "text"),
                    ],
                )

    st.divider()

    # --- 3. ĐỔI ĐIỂM THƯỞNG (DANH MỤC QUÀ TẶNG / VOUCHER + TRA CỨU BẤT KỲ MaHV) ---
    render_card_header("Đổi điểm thưởng & Xuất phiếu quà tặng", "sp_DoiDiemThuong", accent="violet")
    with st.container(key="card_pos_redeem"):
        c_hv, c_rw = st.columns([1.0, 2.0])
        ma_hv_r = int(
            c_hv.number_input(
                "Mã hội viên đổi điểm (MaHV)",
                min_value=1,
                value=default_redeem_hv,
                step=1,
                key="t5_redeem_hv_id",
            )
        )
        reward_labels = [item[0] for item in REWARD_CATALOG]
        sel_reward_label = c_rw.selectbox("Chọn phần thưởng / Voucher quy đổi", reward_labels, key="t5_reward_sel")
        sel_reward = next(item for item in REWARD_CATALOG if item[0] == sel_reward_label)

        hv_r_info = _get_member_loyalty(client, ma_hv_r)
        _render_loyalty_strip(hv_r_info)

        if sel_reward[1] is not None:
            so_diem = int(sel_reward[1])
            ghi_chu = sel_reward[2]
            cur_pts = int(hv_r_info.get("DiemTichLuy") or 0)
            if hv_r_info.get("HoTen"):
                if cur_pts >= so_diem:
                    st.caption(
                        f"Phần thưởng: **{sel_reward[2].replace('Đổi quà: ', '')}** — "
                        f"Cần **{so_diem} điểm** (đủ điểm, sau khi đổi còn **{cur_pts - so_diem:,} điểm**)."
                    )
                else:
                    st.caption(
                        f"Phần thưởng cần **{so_diem} điểm**, hội viên hiện chỉ có **{cur_pts:,} điểm** "
                        f"(còn thiếu {so_diem - cur_pts:,} điểm — bấm đổi sẽ kích hoạt chặn RBTV13/97)."
                    )
        else:
            c_p, c_n = st.columns([1.0, 2.0])
            so_diem = int(c_p.number_input("Số điểm cần đổi", min_value=1, value=10, step=5, key="t5_custom_pts"))
            ghi_chu = c_n.text_input("Nội dung quà / Ghi chú", value="Đổi ưu đãi tùy chỉnh tại quầy", key="t5_custom_note")

        btn_redeem = st.button(
            f"Xác nhận Đổi thưởng (-{so_diem:,} điểm)",
            icon=":material/redeem:",
            type="primary",
            key="btn_redeem_pts",
        )

    if btn_redeem:
        before_r = hv_r_info
        res_r = client.execute_sp(
            "dbo.sp_DoiDiemThuong",
            {"MaHV": ma_hv_r, "SoDiemDoi": int(so_diem), "GhiChu": ghi_chu.strip() or None},
            measure_io=measure_io,
        )
        after_r = _get_member_loyalty(client, ma_hv_r)
        save_action_result(
            "tab5_redeem",
            {
                "res": res_r,
                "before": before_r,
                "after": after_r,
                "reward": ghi_chu.strip() or f"Đổi {so_diem} điểm",
                "points": int(so_diem),
            },
            rerun=True,
        )

    saved_redeem = get_action_result("tab5_redeem")
    if saved_redeem:
        if not render_result_header("tab5_redeem", "Phiếu xác nhận Đổi điểm thưởng"):
            res_r = saved_redeem["res"]
            render_telemetry(res_r, compact=True)
            if res_r.ok:
                st.success(
                    f"Xuất phiếu thành công: **{saved_redeem['reward']}** "
                    f"(đã trừ **{saved_redeem['points']:,} điểm**)."
                )
                if not res_r.df.empty:
                    st.dataframe(res_r.df, use_container_width=True, hide_index=True)
            render_before_after_metrics(
                "Đối chiếu Điểm tích lũy Trước → Sau:",
                saved_redeem["before"],
                saved_redeem["after"],
                [
                    ("DiemTichLuy", "Điểm tích lũy", "int"),
                    ("MaHang", "Hạng hiện tại (không bị hạ)", "text"),
                ],
            )
