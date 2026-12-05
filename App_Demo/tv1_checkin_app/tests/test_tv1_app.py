"""Unit tests (mock DB) for TV1 Check-in & Occupancy App modules."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from db import QueryResult, SqlServerClient, _sanitize_db_error  # noqa: E402
from main import FitLifeTv1App  # noqa: E402


@pytest.fixture(scope="module")
def _shared_app():
    """Create one CTk root per module (Tkinter on Windows forbids repeated root destroy/recreate)."""
    original_test = SqlServerClient.test_connection
    SqlServerClient.test_connection = lambda self: (True, "Mock Connected")  # type: ignore[method-assign]
    try:
        app = FitLifeTv1App()
    finally:
        SqlServerClient.test_connection = original_test  # type: ignore[method-assign]
    app.withdraw()
    try:
        yield app
    finally:
        app.db_client.close()
        app.destroy()


@pytest.fixture
def app_with_mock_db(_shared_app: FitLifeTv1App):
    """Reset shared FitLifeTv1App state between tests."""
    app = _shared_app
    app.tab1._apply_preset("30001", "2026-12-05T18:30:00")
    for item in app.tab1.tree.get_children():
        app.tab1.tree.delete(item)
    app.tab2.branch_combo.set("CN001 - FitLife Hub Quận 1")
    app.tab2.from_entry.delete(0, "end")
    app.tab2.from_entry.insert(0, "2026-10-02")
    app.tab2.to_entry.delete(0, "end")
    app.tab2.to_entry.insert(0, "2026-10-31")
    app.tab2.cap_entry.delete(0, "end")
    app.tab2.cap_entry.insert(0, "200")
    app.tab2._clear_trees()
    yield app


# ---------------------------------------------------------------------------
# DB layer unit tests
# ---------------------------------------------------------------------------

def test_sql_client_set_target_resets_connection() -> None:
    client = SqlServerClient(server="localhost", database="FitLifeHub")
    mock_conn = MagicMock()
    client._conn = mock_conn

    client.set_target("localhost", "FitLifeHub_Dev")
    mock_conn.close.assert_called_once()
    assert client.database == "FitLifeHub_Dev"
    assert client._conn is None


def test_pyodbc_placeholder_binding_replaces_values_not_param_names() -> None:
    sql = (
        "EXEC dbo.sp_XuLyCheckIn @MaHV = @MaHV, @MaCN = @MaCN, "
        "@MaThietBi = @MaThietBi, @ThoiGianQuet = @ThoiGianQuet"
    )
    formatted, values = SqlServerClient._bind_odbc_placeholders(
        sql,
        {
            "MaCN": "CN001",
            "MaHV": 30001,
            "ThoiGianQuet": "2026-12-05T18:30:00",
            "MaThietBi": "GATE_CN01_01",
        },
    )
    assert formatted == (
        "EXEC dbo.sp_XuLyCheckIn @MaHV = ?, @MaCN = ?, "
        "@MaThietBi = ?, @ThoiGianQuet = ?"
    )
    assert values == [30001, "CN001", "GATE_CN01_01", "2026-12-05T18:30:00"]


def test_sanitize_db_error_hides_credentials() -> None:
    raw = RuntimeError("DRIVER={ODBC Driver 18 for SQL Server};Server=localhost;Pwd=secret123;User ID=sa;")
    sanitized = _sanitize_db_error(raw)
    assert "secret123" not in sanitized
    assert "ODBC Driver" not in sanitized
    assert "Pwd=***" in sanitized


def test_sql_client_wrappers_pass_expected_params() -> None:
    client = SqlServerClient(server="localhost", database="FitLifeHub_Dev")
    captured: list[tuple[str, dict]] = []

    def fake_exec(sql: str, params: dict) -> QueryResult:
        captured.append((sql, params))
        return QueryResult(rows=[], client_elapsed_ms=1.2, backend="mock")

    client.execute_query = fake_exec  # type: ignore[method-assign]

    client.check_in(30001, "CN001", "GATE_CN01_01", "2026-12-05T18:30:00")
    assert "sp_XuLyCheckIn" in captured[-1][0]
    assert captured[-1][1]["MaHV"] == 30001

    client.check_out(30001, "2026-12-05T20:00:00")
    assert "sp_XuLyCheckOut" in captured[-1][0]

    client.get_daily_checkins("CN001", "2026-10-02", "17:00:00", "20:00:00")
    assert "sp_TraCuuCheckInTrongNgay" in captured[-1][0]

    client.get_occupancy_stats(None, "2026-10-01", "2026-10-31", 200)
    assert "sp_ThongKeTyLeLapDay" in captured[-1][0]
    assert captured[-1][1]["MaCN"] is None


# ---------------------------------------------------------------------------
# 15 Functional & Edge-Case UI Unit Tests (Mock DB)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "case_id,mahv,ket_qua,ly_do,expected_badge",
    [
        ("1_checkin_success", "30001", "Hợp lệ", "Hợp lệ: Cho phép mở cửa kiểm soát tại FitLife Hub Quận 1.", "HỢP LỆ"),
        ("2_member_not_found", "9999999", "Từ chối", "Từ chối (RBTV66): Mã hội viên không tồn tại trong hệ thống.", "TỪ CHỐI"),
        ("3_member_inactive", "25", "Từ chối", "Từ chối (RBTV66): Tài khoản hội viên đang ở trạng thái \"Ngưng\".", "TỪ CHỐI"),
        ("4_package_expired", "70001", "Từ chối", "Từ chối (RBTV67): Hội viên không có gói Gym/Yoga còn hiệu lực.", "TỪ CHỐI"),
        ("5_branch_inactive", "30001", "Từ chối", "Từ chối (RBTV68): Chi nhánh hiện đang ở trạng thái \"Tạm ngưng\".", "TỪ CHỐI"),
        ("6_branch_no_service", "30001", "Từ chối", "Từ chối (RBTV68): Chi nhánh không cung cấp dịch vụ tương ứng.", "TỪ CHỐI"),
        ("7_outside_hours", "30002", "Từ chối", "Từ chối (RBTV69): Ngoài khung giờ hoạt động của chi nhánh.", "TỪ CHỐI"),
        ("8_already_open", "30001", "Từ chối", "Từ chối (RBTV12): Hội viên đang có lượt check-in hợp lệ chưa check-out.", "TỪ CHỐI"),
    ],
)
def test_tab1_checkin_cases_1_to_8(
    app_with_mock_db: FitLifeTv1App,
    case_id: str,
    mahv: str,
    ket_qua: str,
    ly_do: str,
    expected_badge: str,
) -> None:
    def fake_exec(sql: str, params: dict) -> QueryResult:
        return QueryResult(
            rows=[{
                "MaCheckIn": 150001 if ket_qua == "Hợp lệ" else None,
                "MaHV": int(mahv),
                "HoTen": "Hội Viên Test" if case_id != "2_member_not_found" else None,
                "MaCN": "CN001",
                "TenCN": "FitLife Hub Quận 1",
                "ThoiGianVao": "2026-12-05 18:30:00",
                "KetQuaXacThuc": ket_qua,
                "LyDo": ly_do,
                "ThoiGianXuLyMs": 2.15,
            }],
            client_elapsed_ms=6.2,
            backend="mock",
        )

    app_with_mock_db.db_client.execute_query = fake_exec  # type: ignore[method-assign]
    app_with_mock_db.tab1._apply_preset(mahv, "2026-12-05T18:30:00")
    app_with_mock_db.tab1.handle_check_in()
    assert expected_badge in app_with_mock_db.tab1.status_badge.cget("text")
    assert ly_do in app_with_mock_db.tab1.status_detail.cget("text")


@pytest.mark.parametrize(
    "ket_qua,thong_bao,expected_badge",
    [
        ("Thành công", "Check-out thành công. Thời gian tập: 90 phút.", "CHECK-OUT THÀNH CÔNG"),
        ("Từ chối", "Không tìm thấy lượt check-in hợp lệ đang mở của hội viên.", "KHÔNG HỢP LỆ"),
        ("Từ chối", "Từ chối (RBTV49): Thời gian check-out không được nhỏ hơn thời gian check-in.", "KHÔNG HỢP LỆ"),
    ],
)
def test_tab1_checkout_cases_9_to_11(
    app_with_mock_db: FitLifeTv1App,
    ket_qua: str,
    thong_bao: str,
    expected_badge: str,
) -> None:
    def fake_exec(sql: str, params: dict) -> QueryResult:
        return QueryResult(
            rows=[{
                "MaCheckIn": 150001 if ket_qua == "Thành công" else None,
                "MaHV": 30001,
                "HoTen": "Hội Viên 30001",
                "MaCN": "CN001",
                "ThoiGianVao": "2026-12-05 18:30:00",
                "ThoiGianRa": "2026-12-05 20:00:00",
                "KetQua": ket_qua,
                "ThongBao": thong_bao,
                "ThoiGianXuLyMs": 1.80,
            }],
            client_elapsed_ms=4.9,
            backend="mock",
        )

    app_with_mock_db.db_client.execute_query = fake_exec  # type: ignore[method-assign]
    app_with_mock_db.tab1.handle_check_out()
    assert expected_badge in app_with_mock_db.tab1.status_badge.cget("text")
    assert thong_bao in app_with_mock_db.tab1.status_detail.cget("text")


def test_tab1_case_12_sp_error_and_case_13_db_disconnected(app_with_mock_db: FitLifeTv1App) -> None:
    # Case 12: Stored procedure raises SQL error -> SLA must NOT show ĐẠT
    def raise_sp_err(sql: str, params: dict) -> QueryResult:
        raise RuntimeError("Msg 50000: Lỗi hệ thống trong Stored Procedure.")

    app_with_mock_db.db_client.execute_query = raise_sp_err  # type: ignore[method-assign]
    app_with_mock_db.tab1.handle_check_in()
    assert "LỖI THỰC THI" in app_with_mock_db.tab1.status_badge.cget("text")
    assert "KHÔNG XÁC ĐỊNH" in app_with_mock_db.tab1.lbl_sla.cget("text")
    assert "ĐẠT" not in app_with_mock_db.tab1.lbl_sla.cget("text")

    # Case 13: Database disconnected -> real test_connection returns False & UI shows error
    disconnected_client = SqlServerClient(server="localhost", database="FitLifeHub_Dev")

    def raise_conn_err(sql: str, params: dict) -> QueryResult:
        raise RuntimeError("Login timeout expired; cannot connect to SQL Server.")

    disconnected_client.execute_query = raise_conn_err  # type: ignore[method-assign]
    ok, msg = SqlServerClient.test_connection(disconnected_client)
    assert ok is False
    assert "Lỗi kết nối" in msg

    app_with_mock_db.db_client.execute_query = raise_conn_err  # type: ignore[method-assign]
    app_with_mock_db.tab1.handle_check_in()
    assert "LỖI THỰC THI" in app_with_mock_db.tab1.status_badge.cget("text")
    assert "KHÔNG XÁC ĐỊNH" in app_with_mock_db.tab1.lbl_sla.cget("text")


def test_cases_14_empty_data_and_validation(app_with_mock_db: FitLifeTv1App) -> None:
    # Case 14a: Tab 1 receives empty rows from SP
    app_with_mock_db.db_client.execute_query = lambda sql, p: QueryResult(rows=[], client_elapsed_ms=1.0, backend="mock")  # type: ignore[method-assign]
    app_with_mock_db.tab1.handle_check_in()
    assert "LỖI THỰC THI" in app_with_mock_db.tab1.status_badge.cget("text")
    assert "ĐẠT" not in app_with_mock_db.tab1.lbl_sla.cget("text")

    # Case 14b: Tab 2 handles empty / zero check-ins cleanly
    def fake_empty_tab2(sql: str, params: dict) -> QueryResult:
        if "sp_ThongKeTyLeLapDay" in sql:
            return QueryResult(
                rows=[
                    {"TenKhungGio": "Sáng (05h-11h)", "SoLuotCheckIn": 0, "TyTrongLuuLuongPhanTram": 0.0, "TyLeLapDayPhanTram": 0.0, "TyLeHienDienDongThoiPhanTram": 0.0},
                    {"TenKhungGio": "Cao điểm (17h-20h)", "SoLuotCheckIn": 0, "TyTrongLuuLuongPhanTram": 0.0, "TyLeLapDayPhanTram": 0.0, "TyLeHienDienDongThoiPhanTram": 0.0},
                ],
                client_elapsed_ms=3.5,
                backend="mock",
            )
        return QueryResult(rows=[], client_elapsed_ms=2.0, backend="mock")

    app_with_mock_db.db_client.execute_query = fake_empty_tab2  # type: ignore[method-assign]
    app_with_mock_db.tab2.refresh_all()
    assert "Không có dữ liệu" in app_with_mock_db.tab2.lbl_occ_info.cget("text")
    assert "0 lượt" in app_with_mock_db.tab2.lbl_daily_info.cget("text")

    # Tab 2 input validation: DenNgay < TuNgay and SucChua <= 0
    app_with_mock_db.tab2.from_entry.delete(0, "end")
    app_with_mock_db.tab2.from_entry.insert(0, "2026-10-31")
    app_with_mock_db.tab2.to_entry.delete(0, "end")
    app_with_mock_db.tab2.to_entry.insert(0, "2026-10-01")
    app_with_mock_db.tab2.refresh_all()
    assert "Lỗi nhập liệu" in app_with_mock_db.tab2.lbl_occ_info.cget("text")

    app_with_mock_db.tab2.to_entry.delete(0, "end")
    app_with_mock_db.tab2.to_entry.insert(0, "2026-10-31")
    app_with_mock_db.tab2.cap_entry.delete(0, "end")
    app_with_mock_db.tab2.cap_entry.insert(0, "0")
    app_with_mock_db.tab2.refresh_all()
    assert "lớn hơn 0" in app_with_mock_db.tab2.lbl_occ_info.cget("text")


def test_case_15_sla_display_distinction(app_with_mock_db: FitLifeTv1App) -> None:
    # 15a: Both SQL < 50 and RT < 50
    app_with_mock_db.tab1._update_status_card(True, "OK", "Detail", sql_ms=4.5, client_ms=12.0)
    assert "ĐẠT (SQL & RT < 50ms)" == app_with_mock_db.tab1.lbl_sla.cget("text")

    # 15b: SQL < 50 but Client Round-trip >= 50 -> explicitly distinguishes RT >= 50ms!
    app_with_mock_db.tab1._update_status_card(True, "OK", "Detail", sql_ms=4.5, client_ms=85.0)
    assert "ĐẠT SQL (RT >= 50ms)" == app_with_mock_db.tab1.lbl_sla.cget("text")

    # 15c: SQL >= 50 -> VƯỢT NGƯỠNG
    app_with_mock_db.tab1._update_status_card(True, "OK", "Detail", sql_ms=65.0, client_ms=80.0)
    assert "VƯỢT NGƯỠNG (>= 50ms)" == app_with_mock_db.tab1.lbl_sla.cget("text")

    # 15d: Error / None -> KHÔNG XÁC ĐỊNH
    app_with_mock_db.tab1._update_status_card(False, "ERR", "Fail", sql_ms=None, client_ms=None)
    assert "KHÔNG XÁC ĐỊNH" == app_with_mock_db.tab1.lbl_sla.cget("text")
