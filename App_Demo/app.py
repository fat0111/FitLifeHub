"""FitLife Hub — Ứng dụng Demo Quản trị & Tối ưu CSDL (CSC12002)."""

from __future__ import annotations

import html

import streamlit as st

from db import DEFAULT_DATABASE, DEFAULT_SERVER, SqlServerClient
from tabs import (
    tab1_checkin,
    tab2_occupancy,
    tab3_pt_booking,
    tab4_hr_commission,
    tab5_pos_loyalty,
    tab6_revenue_report,
    tab7_inventory,
    tab8_director_cskh,
)
from ui_helpers import inject_custom_css, render_hero_kpis, render_page_topbar

st.set_page_config(
    page_title="FitLife Hub — Hệ thống Quản lý Phòng tập",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_custom_css()

# Danh mục 8 phân hệ + cấu hình Hero KPI & Topbar cho từng phân hệ
PAGES = [
    {
        "id": "tab1",
        "nav_label": "1. Check-in / Out",
        "icon": ":material/login:",
        "title": "Kiosk Check-in / Check-out (KB01)",
        "tech": "Filtered Covering Index • Partition Tháng",
        "index": "IX_DANG_KY_GOI_XacThucVaoCong",
        "index_pill": "Covering Index",
        "index_sub": "Nonclustered • Filtered",
        "target_ms": 50.0,
        "rbtv_default": "Sẵn sàng quẹt thẻ",
        "rbtv_pill": "GATE_READY • RBTV69–100",
        "module": tab1_checkin,
    },
    {
        "id": "tab2",
        "nav_label": "2. Tỷ lệ lấp đầy",
        "icon": ":material/show_chart:",
        "title": "Thống kê Tỷ lệ Lấp đầy (KB02)",
        "tech": "Covering Index theo khung giờ • Partition Elimination",
        "index": "IX_CHECK_IN_BaoCaoLapDay",
        "index_pill": "Aligned Covering",
        "index_sub": "Partitioned • By Month",
        "target_ms": None,
        "rbtv_default": "Báo cáo thời gian thực",
        "rbtv_pill": "OCCUPANCY • ANALYTICS",
        "module": tab2_occupancy,
    },
    {
        "id": "tab3",
        "nav_label": "3. Đặt lịch PT",
        "icon": ":material/calendar_month:",
        "title": "Đặt lịch PT chống Overbooking (KB03)",
        "tech": "SERIALIZABLE + UPDLOCK • Filtered Index",
        "index": "IX_LICH_HEN_PT_ChongTrungLichHLV",
        "index_pill": "Filtered Index",
        "index_sub": "Range Lock • RBTV07/08",
        "target_ms": None,
        "rbtv_default": "Chống trùng lịch PT",
        "rbtv_pill": "CONCURRENCY • SAFE",
        "module": tab3_pt_booking,
    },
    {
        "id": "tab4",
        "nav_label": "4. Nhân sự & Hoa hồng",
        "icon": ":material/groups:",
        "title": "Điều chuyển Nhân sự & Hoa hồng PT (KB04)",
        "tech": "SCD Type 2 • Trigger đồng bộ & Covering Index",
        "index": "IX_LICH_SU_CONG_TAC_DieuChuyenNS",
        "index_pill": "Covering Index",
        "index_sub": "Zero Worktable Spool",
        "target_ms": None,
        "rbtv_default": "Lịch sử công tác SCD2",
        "rbtv_pill": "RBTV11 • RBTV81–82",
        "module": tab4_hr_commission,
    },
    {
        "id": "tab5",
        "nav_label": "5. POS & Loyalty",
        "icon": ":material/credit_card:",
        "title": "POS Bán hàng & Loyalty O(1) (KB05a)",
        "tech": "Trigger Loyalty O(1) • Chống trùng giao dịch",
        "index": "trg_CapNhatThanhToan_Va_Loyalty",
        "index_pill": "Set-based Trigger",
        "index_sub": "Denormalized O(1) Rank",
        "target_ms": None,
        "rbtv_default": "Quầy thu ngân sẵn sàng",
        "rbtv_pill": "RBTV05 • RBTV93–106",
        "module": tab5_pos_loyalty,
    },
    {
        "id": "tab6",
        "nav_label": "6. Báo cáo Doanh thu",
        "icon": ":material/bar_chart:",
        "title": "Báo cáo Doanh thu & Top Dịch vụ (KB05b)",
        "tech": "Partition Quý (HOA_DON) • Aligned Covering Index",
        "index": "ps_HoaDon_TheoQuy",
        "index_pill": "Partition Scheme",
        "index_sub": "Quarter Pruning • 80K+ rows",
        "target_ms": None,
        "rbtv_default": "Phân tích doanh thu",
        "rbtv_pill": "PARTITION • ELIMINATION",
        "module": tab6_revenue_report,
    },
    {
        "id": "tab7",
        "nav_label": "7. Quản lý Kho",
        "icon": ":material/inventory_2:",
        "title": "Quản lý Tồn kho & Cảnh báo (KB06a)",
        "tech": "UPDLOCK chống âm kho • Filtered Covering Index",
        "index": "IX_TON_KHO_CanhBaoMucTon",
        "index_pill": "Covering Index",
        "index_sub": "Atomic Stock • RBTV38",
        "target_ms": None,
        "rbtv_default": "Kiểm soát xuất/nhập kho",
        "rbtv_pill": "RBTV38 • RBTV92 • 104",
        "module": tab7_inventory,
    },
    {
        "id": "tab8",
        "nav_label": "8. Giám đốc & CSKH",
        "icon": ":material/manage_accounts:",
        "title": "Dashboard Giám đốc & CSKH (KB06b)",
        "tech": "Covering Index 70K+ Hội viên • Filtered CSKH",
        "index": "IX_DANG_KY_GOI_HoiVienSapHetHan",
        "index_pill": "Filtered Index",
        "index_sub": "70K+ Members • Churn Alert",
        "target_ms": None,
        "rbtv_default": "Phân tích hạng & CSKH",
        "rbtv_pill": "EXECUTIVE • DASHBOARD",
        "module": tab8_director_cskh,
    },
]

if "active_page" not in st.session_state:
    st.session_state["active_page"] = "tab1"
if "sql_server" not in st.session_state:
    st.session_state["sql_server"] = DEFAULT_SERVER
if "sql_database" not in st.session_state:
    st.session_state["sql_database"] = DEFAULT_DATABASE

# --- SIDEBAR: BRAND + 8 NAV ITEMS + DB STATUS CARD ---
with st.sidebar:
    st.markdown(
        """
        <div class="brand-box">
            <div class="brand-icon">
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M6.5 6.5v11M17.5 6.5v11M3 9v6M21 9v6M6.5 12h11"/>
                </svg>
            </div>
            <div>
                <div class="brand-title">FitLife Hub</div>
                <div class="brand-sub">CSC12002 • SQL Server</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    for page in PAGES:
        is_active = st.session_state["active_page"] == page["id"]
        btn_key = f"nav_active_{page['id']}" if is_active else f"nav_{page['id']}"
        if st.button(page["nav_label"], icon=page["icon"], key=btn_key, use_container_width=True):
            st.session_state["active_page"] = page["id"]
            st.rerun()

    st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)

    # Khởi tạo client kết nối SQL Server
    try:
        client = SqlServerClient(
            server=st.session_state["sql_server"],
            database=st.session_state["sql_database"],
        )
    except Exception as exc:
        st.error(f"Lỗi ODBC Driver: {exc}")
        st.stop()

    if "conn_info" not in st.session_state:
        st.session_state["conn_info"] = client.test_connection()

    conn_info = st.session_state["conn_info"]
    if conn_info.get("ok"):
        warmup_key = f"warmed_{client.server}_{client.database}"
        if not st.session_state.get(warmup_key):
            client.warmup()
            st.session_state[warmup_key] = True

        st.markdown(
            f"""
            <div class="sb-status-card">
                <div class="sb-status-row">
                    <span class="dot-live"></span>
                    <span>SQL Server: <span style="color:#34D399;">Connected</span></span>
                </div>
                <div class="sb-status-meta">{html.escape(conn_info['db_name'])} • {conn_info['sp_count']} SPs</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            """
            <div class="sb-status-card">
                <div class="sb-status-row">
                    <span class="dot-off"></span>
                    <span>SQL Server: <span style="color:#F87171;">Disconnected</span></span>
                </div>
                <div class="sb-status-meta">Kiểm tra cấu hình kết nối</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    measure_io = st.toggle(
        "STATISTICS IO (Logical Reads)",
        value=True,
        help="Bật SET STATISTICS IO ON trước khi gọi Stored Procedure để đo chính xác số trang đọc.",
    )

    with st.expander("Cấu hình Server & Quy mô DB", expanded=not conn_info.get("ok")):
        srv_in = st.text_input("Server", value=st.session_state["sql_server"])
        db_in = st.text_input("Database", value=st.session_state["sql_database"])
        if st.button("Áp dụng & Kiểm tra kết nối", use_container_width=True, key="btn_test_conn"):
            st.session_state["sql_server"] = srv_in.strip() or DEFAULT_SERVER
            st.session_state["sql_database"] = db_in.strip() or DEFAULT_DATABASE
            new_client = SqlServerClient(
                server=st.session_state["sql_server"],
                database=st.session_state["sql_database"],
            )
            st.session_state["conn_info"] = new_client.test_connection()
            st.rerun()

        if conn_info.get("ok") and st.button("Xem số dòng các bảng", use_container_width=True, key="btn_row_counts"):
            try:
                counts_df = client.query_df(
                    """
                    SELECT t.name AS Bang, SUM(p.rows) AS SoDong
                    FROM sys.tables t
                    JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0, 1)
                    GROUP BY t.name
                    ORDER BY SUM(p.rows) DESC
                    """
                )
                st.dataframe(counts_df, use_container_width=True, hide_index=True, height=240)
            except Exception as exc:
                st.error(f"Lỗi đọc thống kê bảng: {exc}")

# --- MAIN CONTENT: ACTIVE PAGE ---
active_cfg = next(p for p in PAGES if p["id"] == st.session_state["active_page"])

render_page_topbar(
    title=active_cfg["title"],
    tech_badge=active_cfg["tech"],
    db_name=conn_info.get("db_name", st.session_state["sql_database"]),
)

if not conn_info.get("ok"):
    st.error(f"Không kết nối được SQL Server: {conn_info.get('error')}")
    st.info("Mở mục **Cấu hình Server & Quy mô DB** ở góc dưới thanh bên trái để kiểm tra lại.")
    st.stop()

# Placeholder cho 4 Hero KPI cards — tự cập nhật ngay sau khi SP trong trang chạy xong
hero_slot = st.empty()

active_cfg["module"].render(client, measure_io)

with hero_slot.container():
    render_hero_kpis(
        page_key=active_cfg["id"],
        default_index=active_cfg["index"],
        default_index_pill=active_cfg["index_pill"],
        default_index_sub=active_cfg["index_sub"],
        target_ms=active_cfg["target_ms"],
        default_rbtv_text=active_cfg["rbtv_default"],
        default_rbtv_pill=active_cfg["rbtv_pill"],
    )
