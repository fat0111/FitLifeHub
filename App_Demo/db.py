"""Data Access Layer (pyodbc) cho Ứng dụng Demo FitLife Hub (CSC12002)."""

from __future__ import annotations

import datetime
import decimal
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
import pyodbc

DEFAULT_SERVER = os.environ.get("FITLIFE_SQL_SERVER", "localhost")
DEFAULT_DATABASE = os.environ.get("FITLIFE_DB", "FitLifeHub")

_IO_LINE_RE = re.compile(
    r"Table\s+'([^']+)'\.\s*Scan count\s+(\d+),\s*logical reads\s+(\d+),\s*physical reads\s+(\d+)",
    re.IGNORECASE,
)


def pick_odbc_driver() -> str:
    """Chọn ODBC Driver SQL Server mới nhất có sẵn trên Windows."""
    available = [d for d in pyodbc.drivers() if "SQL" in d.upper()]
    preferred = [
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
        "SQL Server Native Client 11.0",
        "SQL Server",
    ]
    for name in preferred:
        if name in available:
            return name
    if available:
        return available[0]
    raise RuntimeError(
        "Không tìm thấy ODBC Driver cho SQL Server. Vui lòng cài ODBC Driver 17/18 for SQL Server."
    )


def clean_sql_error(exc: Exception) -> str:
    """Trích xuất thông báo lỗi tiếng Việt gọn gàng từ ngoại lệ pyodbc/SQL Server."""
    raw = str(exc)
    # Tìm chuỗi sau [SQL Server]
    m = re.search(r"\[SQL Server\](.+?)(?:\(\d+\)\s*\(SQL|\Z)", raw, re.DOTALL)
    msg = m.group(1).strip() if m else raw.strip()
    msg = re.sub(r"\s*\(\d+\)\s*\(SQL[A-Za-z]+\).*$", "", msg).strip()
    msg = re.sub(r"'\s*\)$", "", msg).strip()
    return msg or raw


def _normalize_value(val: Any) -> Any:
    if isinstance(val, decimal.Decimal):
        return float(val)
    return val


def _rows_to_df(columns: list[str], raw_rows: list[Any]) -> pd.DataFrame:
    if not columns:
        return pd.DataFrame()
    data = [[_normalize_value(v) for v in row] for row in raw_rows]
    return pd.DataFrame(data, columns=columns)


def _format_sql_literal(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float, decimal.Decimal)):
        return str(val)
    if isinstance(val, datetime.datetime):
        return f"'{val.strftime('%Y-%m-%dT%H:%M:%S')}'"
    if isinstance(val, datetime.date):
        return f"'{val.strftime('%Y-%m-%d')}'"
    if isinstance(val, datetime.time):
        return f"'{val.strftime('%H:%M:%S')}'"
    escaped = str(val).replace("'", "''")
    return f"N'{escaped}'"


def _parse_io_messages(messages: list[tuple[Any, Any]]) -> list[dict[str, Any]]:
    stats: list[dict[str, Any]] = []
    for _, text in messages:
        s = str(text)
        for m in _IO_LINE_RE.finditer(s):
            stats.append(
                {
                    "Bảng": m.group(1),
                    "Scan Count": int(m.group(2)),
                    "Logical Reads": int(m.group(3)),
                    "Physical Reads": int(m.group(4)),
                }
            )
    return stats


@dataclass
class SpResult:
    """Kết quả thực thi một Stored Procedure kèm chỉ số hiệu năng."""

    ok: bool
    sp_name: str
    params: dict[str, Any]
    sql_preview: str
    elapsed_ms: float
    dataframes: list[pd.DataFrame] = field(default_factory=list)
    io_stats: list[dict[str, Any]] = field(default_factory=list)
    total_logical_reads: int | None = None
    error_msg: str | None = None

    @property
    def df(self) -> pd.DataFrame:
        return self.dataframes[0] if self.dataframes else pd.DataFrame()


class SqlServerClient:
    """Client kết nối SQL Server qua Windows Authentication (pyodbc)."""

    def __init__(
        self,
        server: str = DEFAULT_SERVER,
        database: str = DEFAULT_DATABASE,
        timeout: int = 15,
    ) -> None:
        self.server = server.strip() or DEFAULT_SERVER
        self.database = database.strip() or DEFAULT_DATABASE
        self.timeout = timeout
        self.driver = pick_odbc_driver()

    def build_conn_str(self) -> str:
        parts = [
            f"DRIVER={{{self.driver}}}",
            f"SERVER={self.server}",
            f"DATABASE={self.database}",
            "Trusted_Connection=yes",
        ]
        if "18" in self.driver:
            parts.append("Encrypt=yes")
            parts.append("TrustServerCertificate=yes")
        else:
            parts.append("TrustServerCertificate=yes")
        return ";".join(parts) + ";"

    def connect(self) -> pyodbc.Connection:
        return pyodbc.connect(
            self.build_conn_str(),
            autocommit=True,
            timeout=self.timeout,
        )

    def test_connection(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            with self.connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT @@SERVERNAME, DB_NAME(), CAST(SERVERPROPERTY('ProductVersion') AS NVARCHAR(50)), "
                    "(SELECT COUNT(*) FROM sys.procedures)"
                )
                row = cur.fetchone()
                elapsed = (time.perf_counter() - t0) * 1000.0
                return {
                    "ok": True,
                    "server_name": row[0],
                    "db_name": row[1],
                    "version": row[2],
                    "sp_count": int(row[3]),
                    "driver": self.driver,
                    "elapsed_ms": elapsed,
                }
        except Exception as exc:
            return {
                "ok": False,
                "error": clean_sql_error(exc),
                "driver": self.driver,
            }

    def warmup(self) -> None:
        """Khởi động trước Plan Cache & Buffer Pool cho Kiosk (không ghi dữ liệu vào DB)."""
        try:
            with self.connect() as conn:
                cur = conn.cursor()
                for stmt in (
                    "EXEC dbo.sp_XuLyCheckIn @MaHV = -1, @MaCN = 'CN001', @MaThietBi = 'WARMUP'",
                    "EXEC dbo.sp_XuLyCheckOut @MaHV = -1",
                    "SELECT TOP 1 MaCheckIn FROM dbo.CHECK_IN; SELECT TOP 1 MaDK FROM dbo.DANG_KY_GOI;",
                ):
                    try:
                        cur.execute(stmt)
                        while cur.nextset():
                            pass
                    except Exception:
                        pass
        except Exception:
            pass

    def query_df(self, sql: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
        """Truy vấn SELECT chỉ đọc phục vụ danh mục dropdown và đối chiếu Trước/Sau."""
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, params)
            if not cur.description:
                return pd.DataFrame()
            cols = [c[0] for c in cur.description]
            rows = cur.fetchall()
            return _rows_to_df(cols, rows)

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        """Trả về 1 dòng đầu tiên dạng dict (hoặc None nếu rỗng)."""
        df = self.query_df(sql, params)
        if df.empty:
            return None
        return df.iloc[0].to_dict()

    def execute_sp(
        self,
        sp_name: str,
        params: dict[str, Any] | None = None,
        measure_io: bool = True,
    ) -> SpResult:
        """Gọi Stored Procedure theo tên tham số chuẩn, đo thời gian & STATISTICS IO."""
        full_sp = sp_name if "." in sp_name else f"dbo.{sp_name}"
        params = params or {}
        if params:
            placeholders = ", ".join(f"@{k} = ?" for k in params.keys())
            sql = f"EXEC {full_sp} {placeholders}"
            preview_args = ", ".join(
                f"@{k} = {_format_sql_literal(v)}" for k, v in params.items()
            )
            sql_preview = f"EXEC {full_sp} {preview_args};"
            bind_values = tuple(params.values())
        else:
            sql = f"EXEC {full_sp}"
            sql_preview = f"EXEC {full_sp};"
            bind_values = ()

        dataframes: list[pd.DataFrame] = []
        raw_messages: list[tuple[Any, Any]] = []
        t0 = time.perf_counter()

        try:
            with self.connect() as conn:
                cur = conn.cursor()
                if measure_io:
                    cur.execute("SET STATISTICS IO ON")

                t0 = time.perf_counter()
                cur.execute(sql, bind_values)

                while True:
                    if cur.messages:
                        raw_messages.extend(cur.messages)
                    if cur.description:
                        cols = [c[0] for c in cur.description]
                        rows = cur.fetchall()
                        dataframes.append(_rows_to_df(cols, rows))
                    if cur.messages:
                        raw_messages.extend(cur.messages)
                    if not cur.nextset():
                        break

                if cur.messages:
                    raw_messages.extend(cur.messages)

                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if measure_io:
                    try:
                        cur.execute("SET STATISTICS IO OFF")
                    except Exception:
                        pass

            io_stats = _parse_io_messages(raw_messages) if measure_io else []
            total_lr = sum(item["Logical Reads"] for item in io_stats) if measure_io else None
            return SpResult(
                ok=True,
                sp_name=sp_name,
                params=params,
                sql_preview=sql_preview,
                elapsed_ms=elapsed_ms,
                dataframes=dataframes,
                io_stats=io_stats,
                total_logical_reads=total_lr,
            )
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            io_stats = _parse_io_messages(raw_messages) if measure_io else []
            total_lr = (
                sum(item["Logical Reads"] for item in io_stats)
                if (measure_io and io_stats)
                else None
            )
            return SpResult(
                ok=False,
                sp_name=sp_name,
                params=params,
                sql_preview=sql_preview,
                elapsed_ms=elapsed_ms,
                dataframes=dataframes,
                io_stats=io_stats,
                total_logical_reads=total_lr,
                error_msg=clean_sql_error(exc),
            )

    def run_concurrent_pt_booking(
        self,
        params_thread1: dict[str, Any],
        params_thread2: dict[str, Any],
        measure_io: bool = True,
    ) -> tuple[SpResult, SpResult]:
        """Chạy 2 luồng thật trên 2 kết nối độc lập gọi sp_DatLichPT cùng 1 thời điểm."""
        barrier = threading.Barrier(2)
        results: list[SpResult | None] = [None, None]

        def _worker(idx: int, p: dict[str, Any], stagger_s: float) -> None:
            barrier.wait()
            if stagger_s > 0:
                time.sleep(stagger_s)
            results[idx] = self.execute_sp("dbo.sp_DatLichPT", p, measure_io=measure_io)

        t1 = threading.Thread(target=_worker, args=(0, params_thread1, 0.0))
        t2 = threading.Thread(target=_worker, args=(1, params_thread2, 0.15))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        assert results[0] is not None and results[1] is not None
        return results[0], results[1]
