"""Tab 7: Quản lý Tồn kho & Giao dịch Nhập/Xuất kho (TV4 - KB06a)."""

from __future__ import annotations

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


def _get_stock_state(client: SqlServerClient, ma_cn: str, ma_sp: str) -> dict[str, Any]:
    row = client.query_one(
        """
        SELECT tk.MaCN, tk.MaSP, sp.TenSP, tk.SoLuongTon, tk.MucTonToiThieu,
               (SELECT COUNT(*) FROM dbo.LICH_SU_KHO WHERE MaCN = tk.MaCN AND MaSP = tk.MaSP) AS SoGiaoDich
        FROM dbo.TON_KHO tk
        JOIN dbo.SAN_PHAM sp ON sp.MaSP = tk.MaSP
        WHERE tk.MaCN = ? AND tk.MaSP = ?
        """,
        (ma_cn, ma_sp),
    )
    return row or {}


def render(client: SqlServerClient, measure_io: bool) -> None:
    try:
        cn_df = client.query_df("SELECT MaCN, TenCN FROM dbo.CHI_NHANH WHERE TrangThai = N'Hoạt động' ORDER BY MaCN")
        sp_df = client.query_df("SELECT MaSP, TenSP, LoaiSP FROM dbo.SAN_PHAM ORDER BY MaSP")
        nv_df = client.query_df(
            """
            SELECT MaNV, HoTen, ChucVu, MaCNHienTai
            FROM dbo.NHAN_VIEN
            WHERE TrangThai = N'Đang làm'
            ORDER BY MaCNHienTai, MaNV
            """
        )
    except Exception as exc:
        st.error(f"Không tải được danh mục kho: {exc}")
        return

    # --- 1. BÁO CÁO TỒN KHO ---
    render_card_header("Tra cứu Tồn kho & Cảnh báo định mức", "sp_BaoCaoTonKho", accent="cyan")
    cn_filter_labels = ["Tất cả chi nhánh"] + [f"{r.MaCN} — {r.TenCN}" for r in cn_df.itertuples()]
    cn_filter_map = {"Tất cả chi nhánh": None, **{f"{r.MaCN} — {r.TenCN}": r.MaCN for r in cn_df.itertuples()}}

    with st.form("form_stock_report"):
        c1, c2, c3 = st.columns([2, 1.5, 1])
        sel_cn_f = c1.selectbox("Chi nhánh", cn_filter_labels)
        only_low = c2.checkbox("Chỉ hiển thị mặt hàng dưới định mức (CanhBao = 1)", value=False)
        btn_stock = c3.form_submit_button("Xem Tồn kho", type="primary", use_container_width=True)

    if btn_stock:
        params_s = {"MaCN": cn_filter_map[sel_cn_f], "ChiBaoCaoDuoiDinhMuc": 1 if only_low else 0}
        res_s = client.execute_sp("dbo.sp_BaoCaoTonKho", params_s, measure_io=measure_io)
        save_action_result("tab7_stock", {"res": res_s}, rerun=False)

    saved_stock = get_action_result("tab7_stock")
    if saved_stock:
        if not render_result_header("tab7_stock", "Kết quả Tra cứu Tồn kho"):
            res_s = saved_stock["res"]
            render_telemetry(res_s, compact=True)
            if res_s.ok and not res_s.df.empty:
                df_s = res_s.df
                low_cnt = int((df_s["CanhBao"] == 1).sum()) if "CanhBao" in df_s.columns else 0
                k1, k2, k3 = st.columns(3)
                k1.metric("Tổng dòng tồn kho", f"{len(df_s):,}")
                k2.metric("Dưới định mức tối thiểu", f"{low_cnt:,}")
                k3.metric("Tổng số lượng tồn", f"{int(df_s['SoLuongTon'].sum()):,}")

                def _highlight_low(row):
                    if row.get("CanhBao") == 1:
                        return ["background-color: rgba(239, 68, 68, 0.14)"] * len(row)
                    return [""] * len(row)

                st.dataframe(
                    df_s.style.apply(_highlight_low, axis=1),
                    use_container_width=True,
                    hide_index=True,
                    height=310,
                )
            elif res_s.ok:
                st.success("Không có mặt hàng nào đang ở dưới mức tồn tối thiểu!")

    st.divider()

    # --- 2. THỰC HIỆN GIAO DỊCH KHO ---
    col_f, col_log = st.columns([1.15, 1.0], gap="medium")

    with col_f:
        render_card_header("Giao dịch Nhập / Xuất / Điều chỉnh kho", "sp_GiaoDichKho", accent="emerald")
        cn_opts = [f"{r.MaCN} — {r.TenCN}" for r in cn_df.itertuples()]
        cn_map = {f"{r.MaCN} — {r.TenCN}": r.MaCN for r in cn_df.itertuples()}
        sel_cn_l = st.selectbox("Chi nhánh thao tác", cn_opts, key="t7_cn_tx")
        sel_cn_tx = cn_map[sel_cn_l]

        nv_in_cn = nv_df[nv_df["MaCNHienTai"] == sel_cn_tx]
        if nv_in_cn.empty:
            nv_in_cn = nv_df
        nv_opts = [f"NV #{int(r.MaNV)} — {r.HoTen} ({r.ChucVu})" for r in nv_in_cn.itertuples()]
        nv_map = {opt: int(nv_in_cn.iloc[i]["MaNV"]) for i, opt in enumerate(nv_opts)}

        sp_opts = [f"{r.MaSP} — {r.TenSP} ({r.LoaiSP})" for r in sp_df.itertuples()]
        sp_map = {f"{r.MaSP} — {r.TenSP} ({r.LoaiSP})": r.MaSP for r in sp_df.itertuples()}

        with st.form("form_inv_tx"):
            sel_sp_l = st.selectbox("Sản phẩm", sp_opts)
            sel_nv_l = st.selectbox("Nhân viên thực hiện", nv_opts)
            c_loai, c_qty = st.columns(2)
            loai_gd = c_loai.selectbox("Loại giao dịch", ["Nhập", "Xuất", "Điều chỉnh"])
            so_luong = c_qty.number_input(
                "Số lượng thay đổi (+ cho Nhập, - cho Xuất)",
                min_value=-5000,
                max_value=5000,
                value=10,
                step=1,
            )
            ghi_chu = st.text_input("Ghi chú giao dịch", value="Thao tác từ FitLife Hub Demo App")
            btn_tx = st.form_submit_button("Thực thi Giao dịch Kho", type="primary", use_container_width=True)

        if btn_tx:
            ma_sp_tx = sp_map[sel_sp_l]
            before = _get_stock_state(client, sel_cn_tx, ma_sp_tx)
            res_tx = client.execute_sp(
                "dbo.sp_GiaoDichKho",
                {
                    "MaCN": sel_cn_tx,
                    "MaSP": ma_sp_tx,
                    "MaNV": nv_map[sel_nv_l],
                    "LoaiGiaoDich": loai_gd,
                    "SoLuongThayDoi": int(so_luong),
                    "MaHD": None,
                    "GhiChu": ghi_chu.strip() or None,
                },
                measure_io=measure_io,
            )
            after = _get_stock_state(client, sel_cn_tx, ma_sp_tx)
            # Làm mới luôn báo cáo tồn kho nếu đang mở để số tồn kho hiển thị khớp ngay
            if get_action_result("tab7_stock"):
                params_s_cur = {"MaCN": cn_filter_map[sel_cn_f], "ChiBaoCaoDuoiDinhMuc": 1 if only_low else 0}
                st.session_state["action_results"]["tab7_stock"] = {
                    "res": client.execute_sp("dbo.sp_BaoCaoTonKho", params_s_cur, measure_io=False)
                }
            save_action_result(
                "tab7_tx",
                {"res": res_tx, "before": before, "after": after, "label": f"{sel_cn_tx} / {ma_sp_tx}"},
                rerun=True,
            )

        saved_tx = get_action_result("tab7_tx")
        if saved_tx:
            if not render_result_header("tab7_tx", f"Kết quả Giao dịch Kho ({saved_tx['label']})"):
                res_tx = saved_tx["res"]
                render_telemetry(res_tx, compact=True)
                if res_tx.ok:
                    st.success("Giao dịch kho đã COMMIT và cập nhật tồn kho thành công!")
                    if not res_tx.df.empty:
                        st.dataframe(res_tx.df, use_container_width=True, hide_index=True)
                render_before_after_metrics(
                    f"Đối chiếu Tồn kho {saved_tx['label']} Trước → Sau:",
                    saved_tx["before"],
                    saved_tx["after"],
                    [
                        ("SoLuongTon", "Số lượng tồn kho", "int"),
                        ("MucTonToiThieu", "Mức tồn tối thiểu", "int"),
                        ("SoGiaoDich", "Tổng giao dịch ghi sổ", "int"),
                    ],
                )

    with col_log:
        st.markdown("**15 giao dịch kho gần nhất (`LICH_SU_KHO`):**")
        log_df = client.query_df(
            """
            SELECT TOP 15 MaGiaoDichKho, ThoiGian, MaCN, MaSP, LoaiGiaoDich, SoLuongThayDoi, MaNV, MaHD, GhiChu
            FROM dbo.LICH_SU_KHO
            ORDER BY MaGiaoDichKho DESC
            """
        )
        st.dataframe(log_df, use_container_width=True, hide_index=True, height=340)


def _run_inv_preset(client: SqlServerClient, code: str, measure_io: bool) -> None:
    if code == "restock":
        target = client.query_one(
            """
            SELECT TOP 1 tk.MaCN, tk.MaSP, sp.TenSP, tk.SoLuongTon, tk.MucTonToiThieu, nv.MaNV
            FROM dbo.TON_KHO tk
            JOIN dbo.SAN_PHAM sp ON sp.MaSP = tk.MaSP
            JOIN dbo.NHAN_VIEN nv ON nv.MaCNHienTai = tk.MaCN AND nv.TrangThai = N'Đang làm'
            ORDER BY (tk.SoLuongTon - tk.MucTonToiThieu) ASC
            """
        )
        if not target:
            st.warning("Không tìm thấy dữ liệu tồn kho phù hợp.")
            return
        before = _get_stock_state(client, target["MaCN"], target["MaSP"])
        st.info(
            f"Preset Nhập bổ sung (+5): {target['MaCN']} / {target['MaSP']} ({target['TenSP']}) — Tồn hiện tại {int(target['SoLuongTon'])}."
        )
        res = client.execute_sp(
            "dbo.sp_GiaoDichKho",
            {
                "MaCN": target["MaCN"],
                "MaSP": target["MaSP"],
                "MaNV": int(target["MaNV"]),
                "LoaiGiaoDich": "Nhập",
                "SoLuongThayDoi": 5,
                "MaHD": None,
                "GhiChu": "Preset nhập bổ sung từ App Demo",
            },
            measure_io=measure_io,
        )
        after = _get_stock_state(client, target["MaCN"], target["MaSP"])
        render_telemetry(res, title="Kết quả sp_GiaoDichKho (Nhập +5)")
        render_before_after_metrics(
            "Đối chiếu Tồn kho Trước → Sau:",
            before,
            after,
            [
                ("SoLuongTon", "Số lượng tồn", "int"),
                ("MucTonToiThieu", "Định mức tối thiểu", "int"),
                ("SoGiaoDich", "Số dòng LICH_SU_KHO", "int"),
            ],
        )

    elif code == "rbtv38":
        target = client.query_one(
            """
            SELECT TOP 1 tk.MaCN, tk.MaSP, sp.TenSP, tk.SoLuongTon, nv.MaNV
            FROM dbo.TON_KHO tk
            JOIN dbo.SAN_PHAM sp ON sp.MaSP = tk.MaSP
            JOIN dbo.NHAN_VIEN nv ON nv.MaCNHienTai = tk.MaCN AND nv.TrangThai = N'Đang làm'
            ORDER BY tk.SoLuongTon ASC
            """
        )
        if not target:
            return
        over_qty = -(int(target["SoLuongTon"]) + 50)
        st.info(
            f"Preset Vi phạm RBTV38: Tồn kho {target['MaCN']}/{target['MaSP']} chỉ còn {int(target['SoLuongTon'])}, thử xuất {over_qty}."
        )
        res = client.execute_sp(
            "dbo.sp_GiaoDichKho",
            {
                "MaCN": target["MaCN"],
                "MaSP": target["MaSP"],
                "MaNV": int(target["MaNV"]),
                "LoaiGiaoDich": "Xuất",
                "SoLuongThayDoi": over_qty,
                "MaHD": None,
                "GhiChu": "Test xuất kho vượt tồn",
            },
            measure_io=measure_io,
        )
        render_telemetry(res, rbtv_hint="RBTV38: Số lượng tồn kho không được âm sau khi xuất.")

    elif code == "rbtv92":
        nv = client.query_one(
            "SELECT TOP 1 MaNV, HoTen, MaCNHienTai FROM dbo.NHAN_VIEN WHERE TrangThai = N'Đang làm' AND MaCNHienTai = 'CN001'"
        )
        tk = client.query_one("SELECT TOP 1 MaCN, MaSP FROM dbo.TON_KHO WHERE MaCN <> 'CN001'")
        if not (nv and tk):
            return
        st.info(
            f"Preset Vi phạm RBTV92: NV #{int(nv['MaNV'])} ({nv['HoTen']}) thuộc CN001 nhưng thao tác kho tại {tk['MaCN']}."
        )
        res = client.execute_sp(
            "dbo.sp_GiaoDichKho",
            {
                "MaCN": tk["MaCN"],
                "MaSP": tk["MaSP"],
                "MaNV": int(nv["MaNV"]),
                "LoaiGiaoDich": "Nhập",
                "SoLuongThayDoi": 1,
                "MaHD": None,
                "GhiChu": "Test sai chi nhánh",
            },
            measure_io=measure_io,
        )
        render_telemetry(res, rbtv_hint="RBTV92: Nhân viên thao tác kho phải đang công tác tại đúng chi nhánh đó.")

    elif code == "rbtv104":
        used = client.query_one(
            """
            SELECT TOP 1 lsk.MaCN, lsk.MaSP, lsk.MaHD, nv.MaNV
            FROM dbo.LICH_SU_KHO lsk
            JOIN dbo.NHAN_VIEN nv ON nv.MaCNHienTai = lsk.MaCN AND nv.TrangThai = N'Đang làm'
            WHERE lsk.MaHD IS NOT NULL AND lsk.LoaiGiaoDich = N'Xuất'
            ORDER BY lsk.MaGiaoDichKho DESC
            """
        )
        if not used:
            st.warning("Chưa có giao dịch xuất kho gắn MaHD nào trong LICH_SU_KHO.")
            return
        st.info(
            f"Preset Vi phạm RBTV104: Thử xuất kho lặp lại cho (MaCN={used['MaCN']}, MaSP={used['MaSP']}, MaHD=#{int(used['MaHD'])})."
        )
        res = client.execute_sp(
            "dbo.sp_GiaoDichKho",
            {
                "MaCN": used["MaCN"],
                "MaSP": used["MaSP"],
                "MaNV": int(used["MaNV"]),
                "LoaiGiaoDich": "Xuất",
                "SoLuongThayDoi": -1,
                "MaHD": int(used["MaHD"]),
                "GhiChu": "Test xuất kho lặp hóa đơn",
            },
            measure_io=measure_io,
        )
        render_telemetry(res, rbtv_hint="RBTV104: Không được phép xuất kho lặp lại cùng (MaHD, MaSP, MaCN).")
