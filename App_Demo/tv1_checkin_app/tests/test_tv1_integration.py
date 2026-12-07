"""Live SQL Server Integration & Concurrency Tests against FitLifeHub_Dev.

Only executes when FITLIFE_RUN_INTEGRATION=1 is set so mock unit tests and real DB
integration tests remain strictly separated. Never touches database FitLifeHub.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from db import SqlServerClient  # noqa: E402

pytestmark = pytest.mark.skipif(
    os.environ.get("FITLIFE_RUN_INTEGRATION") != "1",
    reason="Integration tests require FITLIFE_RUN_INTEGRATION=1 against FitLifeHub_Dev",
)

TEST_DB = os.environ.get("FITLIFE_DB", "FitLifeHub_Dev")
assert TEST_DB != "FitLifeHub", "Safety guard: integration tests must never run against FitLifeHub!"


@pytest.fixture
def live_client() -> SqlServerClient:
    client = SqlServerClient(server="localhost", database=TEST_DB)
    ok, msg = client.test_connection()
    assert ok, msg
    yield client
    client.close()


def test_live_all_rbtv_cases_and_kb02_kb03(live_client: SqlServerClient) -> None:
    # Ensure member 30010 is checked out before starting
    live_client.check_out(30010, "2026-12-05T18:00:00")

    # 1. Valid check-in
    r1 = live_client.check_in(30010, "CN001", "GATE_CN01_01", "2026-12-05T18:30:00").rows[0]
    assert r1["KetQuaXacThuc"] == "Hợp lệ"
    assert r1["MaCheckIn"] is not None

    # 2. RBTV99: Duplicate open check-in must be rejected and logged as Từ chối
    r_dup = live_client.check_in(30010, "CN001", "GATE_CN01_01", "2026-12-05T18:35:00").rows[0]
    assert r_dup["KetQuaXacThuc"] == "Từ chối" and "chưa check-out" in r_dup["LyDo"]

    # 3. RBTV52: Check-out before check-in time must be rejected
    r_bad_out = live_client.check_out(30010, "2026-12-05T18:00:00").rows[0]
    assert r_bad_out["KetQua"] == "Từ chối" and "nhỏ hơn thời gian check-in" in r_bad_out["ThongBao"]

    # 4. Valid check-out
    r_out = live_client.check_out(30010, "2026-12-05T20:00:00").rows[0]
    assert r_out["KetQua"] == "Thành công"

    # 5. Check-out when no open check-in exists
    r_no_open = live_client.check_out(30010, "2026-12-05T20:05:00").rows[0]
    assert r_no_open["KetQua"] == "Từ chối"

    # 6. Non-existent member
    r_missing = live_client.check_in(9999999, "CN001", "GATE_CN01_01", "2026-12-05T18:30:00").rows[0]
    assert r_missing["KetQuaXacThuc"] == "Từ chối" and r_missing["MaCheckIn"] is None

    # 7. Inactive member (MaHV = 25)
    r_inactive = live_client.check_in(25, "CN001", "GATE_CN01_01", "2026-12-05T18:30:00").rows[0]
    assert r_inactive["KetQuaXacThuc"] == "Từ chối" and "trạng thái" in r_inactive["LyDo"]

    # 8. Expired / no Gym-Yoga package (MaHV = 1)
    r_pkg = live_client.check_in(1, "CN001", "GATE_CN01_01", "2026-12-05T18:30:00").rows[0]
    assert r_pkg["KetQuaXacThuc"] == "Từ chối" and "gói Gym/Yoga" in r_pkg["LyDo"]

    # 9. Outside opening hours (23:15)
    r_hours = live_client.check_in(30011, "CN001", "GATE_CN01_01", "2026-12-05T23:15:00").rows[0]
    assert r_hours["KetQuaXacThuc"] == "Từ chối" and "khung giờ hoạt động" in r_hours["LyDo"]

    # 10. KB02 lookup & KB03 occupancy + empty range
    daily = live_client.get_daily_checkins("CN001", "2026-10-02", "17:00:00", "20:00:00").rows
    assert len(daily) == 24

    occ_q3 = live_client.get_occupancy_stats(None, "2026-07-01", "2026-09-30", 200).rows
    assert len(occ_q3) == 4
    assert sum(int(x["SoLuotCheckIn"]) for x in occ_q3) == 12687
    assert all("TyLeHienDienDongThoiPhanTram" in x for x in occ_q3)

    occ_empty = live_client.get_occupancy_stats("CN001", "2020-01-01", "2020-01-05", 200).rows
    assert len(occ_empty) == 4 and sum(int(x["SoLuotCheckIn"]) for x in occ_empty) == 0


def test_live_concurrent_two_sessions_rbtv12(live_client: SqlServerClient) -> None:
    """Two independent SQL Server connections race sp_XuLyCheckIn for same MaHV.

    Exactly ONE session must succeed ('Hợp lệ') and the other MUST be rejected ('Từ chối' RBTV99).
    """
    target_hv = 30015
    live_client.check_out(target_hv, "2026-12-05T18:00:00")

    c1 = SqlServerClient(server="localhost", database=TEST_DB)
    c2 = SqlServerClient(server="localhost", database=TEST_DB)
    # Warm up both independent connections before racing
    assert c1.test_connection()[0]
    assert c2.test_connection()[0]

    barrier = threading.Barrier(2)
    outcomes: list[dict] = []
    errors: list[Exception] = []
    lock = threading.Lock()

    def worker(cli: SqlServerClient) -> None:
        try:
            barrier.wait(timeout=5)
            res = cli.check_in(target_hv, "CN001", "GATE_CN01_01", "2026-12-05T18:30:00")
            with lock:
                outcomes.append(res.rows[0])
        except Exception as exc:
            with lock:
                errors.append(exc)

    try:
        t1 = threading.Thread(target=worker, args=(c1,))
        t2 = threading.Thread(target=worker, args=(c2,))
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)
    finally:
        c1.close()
        c2.close()
        live_client.check_out(target_hv, "2026-12-05T20:00:00")

    assert not errors, f"Unexpected concurrency error: {errors}"
    assert len(outcomes) == 2
    statuses = sorted(row["KetQuaXacThuc"] for row in outcomes)
    assert statuses == ["Hợp lệ", "Từ chối"], f"Race allowed invalid statuses: {outcomes}"
    rejected = [row for row in outcomes if row["KetQuaXacThuc"] == "Từ chối"][0]
    assert "chưa check-out" in rejected["LyDo"]

    # Double-check DB never has > 1 open valid row for target_hv
    open_cnt = live_client.execute_query(
        "SELECT COUNT(*) AS Cnt FROM dbo.CHECK_IN WHERE MaHV = 30015 AND KetQuaXacThuc = N'Hợp lệ' AND ThoiGianRa IS NULL",
        {},
    ).rows[0]["Cnt"]
    assert open_cnt == 0


def _get_spid(client: SqlServerClient) -> int:
    return int(client.execute_query("SELECT @@SPID AS Spid", {}).rows[0]["Spid"])


def _wait_for_sql_block(
    admin: SqlServerClient,
    waiter_spid: int,
    blocker_spid: int,
    timeout_s: float = 8.0,
) -> str:
    """Poll SQL Server sys.dm_exec_requests until waiter_spid is actively blocked by blocker_spid."""
    deadline = time.monotonic() + timeout_s
    sql = (
        f"SELECT wait_type FROM sys.dm_exec_requests "
        f"WHERE session_id = {int(waiter_spid)} "
        f"AND blocking_session_id = {int(blocker_spid)} "
        f"AND wait_type LIKE 'LCK_%'"
    )
    while time.monotonic() < deadline:
        rows = admin.execute_query(sql, {}).rows
        if rows:
            return str(rows[0]["wait_type"])
        time.sleep(0.02)
    raise TimeoutError(
        f"Timed out waiting for SQL session {waiter_spid} to block on {blocker_spid}."
    )


def test_live_toctou_member_status_concurrent(live_client: SqlServerClient) -> None:
    """Verify synchronized serialization when HOI_VIEN.TrangThai changes concurrently.

    1) Session B updates HOI_VIEN to N'Ngưng' (uncommitted) -> Session A check-in blocks on HOLDLOCK
       (proven via sys.dm_exec_requests) -> B commits -> A unblocks and MUST reject with RBTV20.
    2) Session A enters sp_XuLyCheckIn, holds S (HOLDLOCK) on HOI_VIEN while paused at CHECK_IN
       by Session Lock -> Session B attempts UPDATE HOI_VIEN and MUST block on Session A until A commits.
    """
    target_hv = 30130
    try:
        # --- Direction 1: B updates HOI_VIEN first, A blocks on HOLDLOCK, B commits -> A rejects ---
        live_client.execute_query(
            f"UPDATE dbo.HOI_VIEN SET TrangThai = N'Hoạt động' WHERE MaHV = {target_hv};", {}
        )
        live_client.check_out(target_hv, "2026-12-05T17:55:00")

        sess_a = SqlServerClient(server="localhost", database=TEST_DB)
        sess_b = SqlServerClient(server="localhost", database=TEST_DB)
        try:
            spid_a = _get_spid(sess_a)
            spid_b = _get_spid(sess_b)

            # B acquires X lock on HOI_VIEN and leaves transaction open
            sess_b.execute_query(
                f"BEGIN TRANSACTION; UPDATE dbo.HOI_VIEN SET TrangThai = N'Ngưng' WHERE MaHV = {target_hv};",
                {},
            )

            a_rows: list[dict] = []
            a_errs: list[Exception] = []

            def run_a() -> None:
                try:
                    a_rows.append(
                        sess_a.check_in(target_hv, "CN001", "SYNC_HV_1", "2026-12-05T18:30:00").rows[0]
                    )
                except Exception as exc:
                    a_errs.append(exc)

            ta = threading.Thread(target=run_a)
            ta.start()
            wait_type = _wait_for_sql_block(live_client, waiter_spid=spid_a, blocker_spid=spid_b)
            assert wait_type.startswith("LCK_")

            sess_b.execute_query("COMMIT TRANSACTION;", {})
            ta.join(timeout=10)
            assert not a_errs, a_errs
            assert len(a_rows) == 1
            assert a_rows[0]["KetQuaXacThuc"] == "Từ chối"
            assert "trạng thái" in a_rows[0]["LyDo"]
        finally:
            try:
                sess_b.execute_query("IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;", {})
            except Exception:
                pass
            sess_a.close()
            sess_b.close()

        # --- Direction 2: A checks HOI_VIEN inside TX first -> B blocks on A until A commits ---
        live_client.execute_query(
            f"UPDATE dbo.HOI_VIEN SET TrangThai = N'Hoạt động' WHERE MaHV = {target_hv};", {}
        )
        live_client.check_out(target_hv, "2026-12-05T18:05:00")
        assert (
            live_client.check_in(target_hv, "CN001", "LOCK_SEED", "2026-12-05T18:10:00").rows[0][
                "KetQuaXacThuc"
            ]
            == "Hợp lệ"
        )

        sess_lock = SqlServerClient(server="localhost", database=TEST_DB)
        sess_a2 = SqlServerClient(server="localhost", database=TEST_DB)
        sess_b2 = SqlServerClient(server="localhost", database=TEST_DB)
        try:
            spid_lock = _get_spid(sess_lock)
            spid_a2 = _get_spid(sess_a2)
            spid_b2 = _get_spid(sess_b2)

            # Lock holder holds X lock ONLY on open CHECK_IN row (does not touch HOI_VIEN)
            sess_lock.execute_query(
                f"BEGIN TRANSACTION; "
                f"UPDATE TOP (1) dbo.CHECK_IN SET ThoiGianRa = '2026-12-05T18:12:00' "
                f"WHERE MaHV = {target_hv} AND KetQuaXacThuc = N'Hợp lệ' AND ThoiGianRa IS NULL;",
                {},
            )

            a2_done: list[dict] = []
            b2_done: list[bool] = []
            errs2: list[Exception] = []

            def run_a2() -> None:
                try:
                    res = sess_a2.check_in(target_hv, "CN001", "SYNC_HV_2", "2026-12-05T18:30:00")
                    tc = sess_a2.execute_query("SELECT @@TRANCOUNT AS Tc", {}).rows[0]["Tc"]
                    assert tc == 0
                    a2_done.append(res.rows[0])
                except Exception as exc:
                    errs2.append(exc)

            def run_b2() -> None:
                try:
                    sess_b2.execute_query(
                        f"UPDATE dbo.HOI_VIEN SET TrangThai = N'Ngưng' WHERE MaHV = {target_hv};",
                        {},
                    )
                    b2_done.append(True)
                except Exception as exc:
                    errs2.append(exc)

            ta2 = threading.Thread(target=run_a2)
            ta2.start()
            # Synchronize: confirm A2 has passed HOI_VIEN & CHI_NHANH HOLDLOCK and is blocked at CHECK_IN
            w_a2 = _wait_for_sql_block(live_client, waiter_spid=spid_a2, blocker_spid=spid_lock)
            assert w_a2.startswith("LCK_")

            tb2 = threading.Thread(target=run_b2)
            tb2.start()
            # Synchronize: confirm B2 trying to change HOI_VIEN is BLOCKED by A2's HOLDLOCK!
            w_b2 = _wait_for_sql_block(live_client, waiter_spid=spid_b2, blocker_spid=spid_a2)
            assert w_b2.startswith("LCK_")

            # Release CHECK_IN lock -> A2 commits check-in first, ONLY THEN does B2 unblock to set N'Ngưng'
            sess_lock.execute_query("COMMIT TRANSACTION;", {})
            ta2.join(timeout=10)
            tb2.join(timeout=10)

            assert not errs2, errs2
            assert len(a2_done) == 1 and len(b2_done) == 1
            assert a2_done[0]["KetQuaXacThuc"] == "Hợp lệ"
        finally:
            try:
                sess_lock.execute_query("IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;", {})
            except Exception:
                pass
            sess_lock.close()
            sess_a2.close()
            sess_b2.close()
    finally:
        live_client.execute_query(
            f"UPDATE dbo.HOI_VIEN SET TrangThai = N'Hoạt động' WHERE MaHV = {target_hv};", {}
        )
        live_client.check_out(target_hv, "2026-12-05T20:00:00")


def test_live_toctou_branch_status_concurrent(live_client: SqlServerClient) -> None:
    """Verify synchronized serialization when CHI_NHANH.TrangThai changes concurrently.

    1) Session B sets CHI_NHANH CN012 to N'Tạm ngưng' (uncommitted) -> A blocks on HOLDLOCK ->
       B commits -> A MUST reject with RBTV70.
    2) Session A holds S (HOLDLOCK) on CHI_NHANH CN012 while paused at CHECK_IN ->
       Session B attempting UPDATE CHI_NHANH MUST block on Session A until A commits.
    """
    branch = "CN012"
    target_hv = 30131
    try:
        # --- Direction 1: B updates CHI_NHANH first -> A blocks -> B commits -> A rejects RBTV70 ---
        live_client.execute_query(
            f"UPDATE dbo.CHI_NHANH SET TrangThai = N'Hoạt động' WHERE MaCN = '{branch}';", {}
        )
        live_client.check_out(target_hv, "2026-12-05T17:55:00")

        sess_a = SqlServerClient(server="localhost", database=TEST_DB)
        sess_b = SqlServerClient(server="localhost", database=TEST_DB)
        try:
            spid_a = _get_spid(sess_a)
            spid_b = _get_spid(sess_b)

            sess_b.execute_query(
                f"BEGIN TRANSACTION; UPDATE dbo.CHI_NHANH SET TrangThai = N'Tạm ngưng' WHERE MaCN = '{branch}';",
                {},
            )

            a_rows: list[dict] = []
            a_errs: list[Exception] = []

            def run_a() -> None:
                try:
                    a_rows.append(
                        sess_a.check_in(target_hv, branch, "SYNC_CN_1", "2026-12-05T18:30:00").rows[0]
                    )
                except Exception as exc:
                    a_errs.append(exc)

            ta = threading.Thread(target=run_a)
            ta.start()
            wait_type = _wait_for_sql_block(live_client, waiter_spid=spid_a, blocker_spid=spid_b)
            assert wait_type.startswith("LCK_")

            sess_b.execute_query("COMMIT TRANSACTION;", {})
            ta.join(timeout=10)
            assert not a_errs, a_errs
            assert len(a_rows) == 1
            assert a_rows[0]["KetQuaXacThuc"] == "Từ chối"
            assert "trạng thái" in a_rows[0]["LyDo"]
        finally:
            try:
                sess_b.execute_query("IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;", {})
            except Exception:
                pass
            sess_a.close()
            sess_b.close()

        # --- Direction 2: A holds HOLDLOCK on CHI_NHANH -> B blocks on A until A commits ---
        live_client.execute_query(
            f"UPDATE dbo.CHI_NHANH SET TrangThai = N'Hoạt động' WHERE MaCN = '{branch}';", {}
        )
        live_client.check_out(target_hv, "2026-12-05T18:05:00")
        assert (
            live_client.check_in(target_hv, branch, "LOCK_CN", "2026-12-05T18:10:00").rows[0][
                "KetQuaXacThuc"
            ]
            == "Hợp lệ"
        )

        sess_lock = SqlServerClient(server="localhost", database=TEST_DB)
        sess_a2 = SqlServerClient(server="localhost", database=TEST_DB)
        sess_b2 = SqlServerClient(server="localhost", database=TEST_DB)
        try:
            spid_lock = _get_spid(sess_lock)
            spid_a2 = _get_spid(sess_a2)
            spid_b2 = _get_spid(sess_b2)

            sess_lock.execute_query(
                f"BEGIN TRANSACTION; "
                f"UPDATE TOP (1) dbo.CHECK_IN SET ThoiGianRa = '2026-12-05T18:12:00' "
                f"WHERE MaHV = {target_hv} AND KetQuaXacThuc = N'Hợp lệ' AND ThoiGianRa IS NULL;",
                {},
            )

            a2_done: list[dict] = []
            b2_done: list[bool] = []
            errs2: list[Exception] = []

            def run_a2() -> None:
                try:
                    res = sess_a2.check_in(target_hv, branch, "SYNC_CN_2", "2026-12-05T18:30:00")
                    tc = sess_a2.execute_query("SELECT @@TRANCOUNT AS Tc", {}).rows[0]["Tc"]
                    assert tc == 0
                    a2_done.append(res.rows[0])
                except Exception as exc:
                    errs2.append(exc)

            def run_b2() -> None:
                try:
                    sess_b2.execute_query(
                        f"UPDATE dbo.CHI_NHANH SET TrangThai = N'Tạm ngưng' WHERE MaCN = '{branch}';",
                        {},
                    )
                    b2_done.append(True)
                except Exception as exc:
                    errs2.append(exc)

            ta2 = threading.Thread(target=run_a2)
            ta2.start()
            w_a2 = _wait_for_sql_block(live_client, waiter_spid=spid_a2, blocker_spid=spid_lock)
            assert w_a2.startswith("LCK_")

            tb2 = threading.Thread(target=run_b2)
            tb2.start()
            w_b2 = _wait_for_sql_block(live_client, waiter_spid=spid_b2, blocker_spid=spid_a2)
            assert w_b2.startswith("LCK_")

            sess_lock.execute_query("COMMIT TRANSACTION;", {})
            ta2.join(timeout=10)
            tb2.join(timeout=10)

            assert not errs2, errs2
            assert len(a2_done) == 1 and len(b2_done) == 1
            assert a2_done[0]["KetQuaXacThuc"] == "Hợp lệ"
        finally:
            try:
                sess_lock.execute_query("IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;", {})
            except Exception:
                pass
            sess_lock.close()
            sess_a2.close()
            sess_b2.close()
    finally:
        live_client.execute_query(
            f"UPDATE dbo.CHI_NHANH SET TrangThai = N'Hoạt động' WHERE MaCN = '{branch}';", {}
        )
        live_client.check_out(target_hv, "2026-12-05T20:00:00")
