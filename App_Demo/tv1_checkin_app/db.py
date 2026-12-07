"""Data access layer for TV1 Check-in & Occupancy App (FitLife Hub)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any

try:
    import pyodbc  # type: ignore

    HAS_PYODBC = True
except ImportError:
    pyodbc = None
    HAS_PYODBC = False


DEFAULT_SERVER = os.environ.get("FITLIFE_SQL_SERVER", "localhost")
DEFAULT_DATABASE = os.environ.get("FITLIFE_DB", "FitLifeHub")
_PARAM_BIND_RE = re.compile(r"(?<=\=\s)@([A-Za-z_][A-Za-z0-9_]*)\b")


def _sanitize_db_error(exc: Exception) -> str:
    """Strip sensitive connection strings / credentials from exception messages."""
    msg = str(exc)
    msg = re.sub(r"(?i)(Password|Pwd|User ID|UID)\s*=\s*[^;\"']+", r"\1=***", msg)
    msg = re.sub(r"(?i)DRIVER=\{[^}]+\};?", "", msg)
    return msg.strip() or "Lỗi kết nối hoặc thực thi SQL Server."


@dataclass
class QueryResult:
    """Container for stored procedure / query results and timings."""

    rows: list[dict[str, Any]]
    client_elapsed_ms: float
    backend: str


class _PersistentDotNetWorker:
    """Keeps one PowerShell + open .NET SqlConnection alive to avoid process-spawn overhead."""

    def __init__(self, server: str, database: str, command_timeout: int = 10) -> None:
        self.server = server
        self.database = database
        self.command_timeout = command_timeout
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    def _start_locked(self) -> None:
        self._stop_locked()
        ps_loop = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$connStr = "Server=$($env:FLH_SERVER);Database=$($env:FLH_DB);Integrated Security=True;TrustServerCertificate=True;Connection Timeout=5;"
$conn = New-Object System.Data.SqlClient.SqlConnection($connStr)
try {
    $conn.Open()
    [Console]::Out.WriteLine('{"ready":true}')
    [Console]::Out.Flush()
} catch {
    $errObj = [ordered]@{ ready = $false; error = $_.Exception.Message }
    [Console]::Out.WriteLine(($errObj | ConvertTo-Json -Compress))
    [Console]::Out.Flush()
    exit 1
}

try {
    while ($null -ne ($line = [Console]::In.ReadLine())) {
        if ($line -eq '__EXIT__') { break }
        if ([string]::IsNullOrWhiteSpace($line)) { continue }
        try {
            $req = $line | ConvertFrom-Json
            if ($conn.State -ne [System.Data.ConnectionState]::Open) {
                $conn.Open()
            }
            $cmd = $conn.CreateCommand()
            $cmd.CommandTimeout = [int]$req.timeout
            $cmd.CommandText = [string]$req.sql
            if ($null -ne $req.params) {
                foreach ($prop in $req.params.PSObject.Properties) {
                    $pName = '@' + $prop.Name
                    $val = $prop.Value
                    if ($null -eq $val) {
                        [void]$cmd.Parameters.AddWithValue($pName, [DBNull]::Value)
                    } else {
                        [void]$cmd.Parameters.AddWithValue($pName, $val)
                    }
                }
            }
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            $adapter = New-Object System.Data.SqlClient.SqlDataAdapter($cmd)
            $dt = New-Object System.Data.DataTable
            [void]$adapter.Fill($dt)
            $sw.Stop()

            $outRows = @()
            foreach ($row in $dt.Rows) {
                $obj = [ordered]@{}
                foreach ($col in $dt.Columns) {
                    $v = $row[$col.ColumnName]
                    if ($v -is [DBNull]) {
                        $obj[$col.ColumnName] = $null
                    } elseif ($v -is [DateTime]) {
                        $obj[$col.ColumnName] = $v.ToString('yyyy-MM-dd HH:mm:ss')
                    } else {
                        $obj[$col.ColumnName] = $v
                    }
                }
                $outRows += $obj
            }
            $resp = [ordered]@{
                ok = $true
                elapsed_ms = [math]::Round($sw.Elapsed.TotalMilliseconds, 3)
                rows = $outRows
            }
            [Console]::Out.WriteLine(($resp | ConvertTo-Json -Depth 5 -Compress))
            [Console]::Out.Flush()
        } catch {
            $errResp = [ordered]@{
                ok = $false
                error = $_.Exception.Message
            }
            [Console]::Out.WriteLine(($errResp | ConvertTo-Json -Compress))
            [Console]::Out.Flush()
        }
    }
} finally {
    $conn.Close()
    $conn.Dispose()
}
"""
        env = os.environ.copy()
        env["FLH_SERVER"] = self.server
        env["FLH_DB"] = self.database

        self._proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-Command", ps_loop],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
            bufsize=1,
        )
        assert self._proc.stdout is not None
        ready_line = self._proc.stdout.readline().strip()
        if not ready_line:
            stderr_msg = ""
            if self._proc.stderr is not None:
                stderr_msg = self._proc.stderr.read().strip()
            self._stop_locked()
            raise RuntimeError(stderr_msg or "Không thể khởi tạo kết nối SQL Server.")
        ready_obj = json.loads(ready_line)
        if not ready_obj.get("ready"):
            err = str(ready_obj.get("error") or "Không thể mở kết nối SQL Server.")
            self._stop_locked()
            raise RuntimeError(err)

    def _stop_locked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin is not None and self._proc.poll() is None:
                    self._proc.stdin.write("__EXIT__\n")
                    self._proc.stdin.flush()
                    self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            finally:
                for stream in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
                    try:
                        if stream is not None:
                            stream.close()
                    except Exception:
                        pass
                self._proc = None

    def execute(self, sql: str, params: dict[str, Any]) -> QueryResult:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._start_locked()
            assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None

            payload = json.dumps(
                {"sql": sql, "params": params, "timeout": self.command_timeout},
                default=str,
                ensure_ascii=False,
            )
            t0 = time.perf_counter()
            try:
                self._proc.stdin.write(payload + "\n")
                self._proc.stdin.flush()
                resp_line = self._proc.stdout.readline().strip()
            except Exception as exc:
                self._stop_locked()
                raise RuntimeError(f"Mất kết nối phiên làm việc SQL Server: {_sanitize_db_error(exc)}") from exc

            wall_ms = (time.perf_counter() - t0) * 1000.0
            if not resp_line:
                self._stop_locked()
                raise RuntimeError("Mất kết nối tới SQL Server (worker dừng đột ngột).")

            resp = json.loads(resp_line)
            if not resp.get("ok"):
                raise RuntimeError(str(resp.get("error") or "Lỗi thực thi SQL."))

            rows = resp.get("rows", [])
            if isinstance(rows, dict):
                rows = [rows]
            return QueryResult(
                rows=rows,
                client_elapsed_ms=wall_ms,
                backend="SqlClient",
            )

    def close(self) -> None:
        with self._lock:
            self._stop_locked()


class SqlServerClient:
    """Connects to Microsoft SQL Server via pyodbc or persistent .NET SqlClient fallback."""

    def __init__(
        self,
        server: str = DEFAULT_SERVER,
        database: str = DEFAULT_DATABASE,
        command_timeout: int = 10,
    ) -> None:
        self.server = server
        self.database = database
        self.command_timeout = command_timeout
        self._conn = None
        self._worker: _PersistentDotNetWorker | None = None
        self._lock = threading.Lock()

    def _build_odbc_conn_str(self) -> str:
        drivers = []
        if HAS_PYODBC:
            drivers = [d for d in pyodbc.drivers() if "SQL Server" in d]
        preferred = (
            "ODBC Driver 18 for SQL Server",
            "ODBC Driver 17 for SQL Server",
            "SQL Server",
        )
        driver = next((d for d in preferred if d in drivers), "ODBC Driver 17 for SQL Server")
        return (
            f"DRIVER={{{driver}}};"
            f"SERVER={self.server};"
            f"DATABASE={self.database};"
            "Trusted_Connection=yes;"
            "TrustServerCertificate=yes;"
        )

    def _get_odbc_connection(self):
        if self._conn is not None:
            return self._conn
        self._conn = pyodbc.connect(self._build_odbc_conn_str(), timeout=5)
        self._conn.autocommit = True
        self._conn.timeout = self.command_timeout
        return self._conn

    def set_target(self, server: str, database: str) -> None:
        """Update server/database target and reset cached connection."""
        if server != self.server or database != self.database:
            self.close()
            self.server = server
            self.database = database

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
        if self._worker is not None:
            try:
                self._worker.close()
            except Exception:
                pass
            self._worker = None

    def test_connection(self) -> tuple[bool, str]:
        """Verify connectivity to the configured SQL Server database."""
        try:
            res = self.execute_query(
                "SELECT DB_NAME() AS DbName, @@SERVERNAME AS ServerName",
                {},
            )
            if res.rows:
                row = res.rows[0]
                return True, f"Đã kết nối: {row.get('ServerName')} / {row.get('DbName')} ({res.backend})"
            return False, "Không nhận được phản hồi từ SQL Server."
        except Exception as exc:
            return False, f"Lỗi kết nối SQL Server: {_sanitize_db_error(exc)}"

    def execute_query(self, sql: str, params: dict[str, Any]) -> QueryResult:
        """Execute parameterized SQL/SP and return rows as list of dicts."""
        if HAS_PYODBC:
            return self._execute_via_pyodbc(sql, params)
        return self._execute_via_dotnet(sql, params)

    @staticmethod
    def _bind_odbc_placeholders(sql: str, params: dict[str, Any]) -> tuple[str, list[Any]]:
        """Safely bind '= @ParamName' placeholders left-to-right for pyodbc."""
        ordered_values: list[Any] = []

        def _repl(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in params:
                raise KeyError(f"Thiếu giá trị tham số SQL: @{key}")
            ordered_values.append(params[key])
            return "?"

        formatted_sql = _PARAM_BIND_RE.sub(_repl, sql)
        return formatted_sql, ordered_values

    def _execute_via_pyodbc(self, sql: str, params: dict[str, Any]) -> QueryResult:
        with self._lock:
            formatted_sql, ordered_values = self._bind_odbc_placeholders(sql, params)
            cursor = None
            try:
                conn = self._get_odbc_connection()
                cursor = conn.cursor()
                t0 = time.perf_counter()
                cursor.execute(formatted_sql, ordered_values)
                rows: list[dict[str, Any]] = []
                if cursor.description:
                    cols = [col[0] for col in cursor.description]
                    for r in cursor.fetchall():
                        rows.append({cols[i]: r[i] for i in range(len(cols))})
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                return QueryResult(rows=rows, client_elapsed_ms=elapsed_ms, backend="pyodbc")
            except Exception as exc:
                self.close()
                raise RuntimeError(_sanitize_db_error(exc)) from exc
            finally:
                if cursor is not None:
                    try:
                        cursor.close()
                    except Exception:
                        pass

    def _execute_via_dotnet(self, sql: str, params: dict[str, Any]) -> QueryResult:
        if self._worker is None:
            self._worker = _PersistentDotNetWorker(
                self.server,
                self.database,
                command_timeout=self.command_timeout,
            )
        try:
            return self._worker.execute(sql, params)
        except Exception as exc:
            raise RuntimeError(_sanitize_db_error(exc)) from exc

    # ------------------------------------------------------------------
    # TV1 Stored Procedure Wrappers
    # ------------------------------------------------------------------

    def get_branches(self) -> list[dict[str, Any]]:
        res = self.execute_query(
            "SELECT MaCN, TenCN, TrangThai, CONVERT(VARCHAR(5), GioMoCua, 108) AS GioMoCua, "
            "CONVERT(VARCHAR(5), GioDongCua, 108) AS GioDongCua "
            "FROM dbo.CHI_NHANH ORDER BY MaCN",
            {},
        )
        return res.rows

    def check_in(
        self,
        ma_hv: int,
        ma_cn: str,
        ma_thiet_bi: str | None = None,
        thoi_gian_quet: str | None = None,
    ) -> QueryResult:
        sql = (
            "EXEC dbo.sp_XuLyCheckIn "
            "@MaHV = @MaHV, @MaCN = @MaCN, "
            "@MaThietBi = @MaThietBi, @ThoiGianQuet = @ThoiGianQuet"
        )
        return self.execute_query(
            sql,
            {
                "MaHV": ma_hv,
                "MaCN": ma_cn,
                "MaThietBi": ma_thiet_bi,
                "ThoiGianQuet": thoi_gian_quet,
            },
        )

    def check_out(
        self,
        ma_hv: int,
        thoi_gian_ra: str | None = None,
    ) -> QueryResult:
        sql = "EXEC dbo.sp_XuLyCheckOut @MaHV = @MaHV, @ThoiGianRa = @ThoiGianRa"
        return self.execute_query(
            sql,
            {
                "MaHV": ma_hv,
                "ThoiGianRa": thoi_gian_ra,
            },
        )

    def get_daily_checkins(
        self,
        ma_cn: str | None,
        ngay: str,
        khung_gio_tu: str = "00:00:00",
        khung_gio_den: str = "23:59:59",
    ) -> QueryResult:
        sql = (
            "EXEC dbo.sp_TraCuuCheckInTrongNgay "
            "@MaCN = @MaCN, @Ngay = @Ngay, "
            "@KhungGioTu = @KhungGioTu, @KhungGioDen = @KhungGioDen"
        )
        return self.execute_query(
            sql,
            {
                "MaCN": ma_cn,
                "Ngay": ngay,
                "KhungGioTu": khung_gio_tu,
                "KhungGioDen": khung_gio_den,
            },
        )

    def get_occupancy_stats(
        self,
        ma_cn: str | None,
        tu_ngay: str,
        den_ngay: str,
        suc_chua: int = 200,
    ) -> QueryResult:
        sql = (
            "EXEC dbo.sp_ThongKeTyLeLapDay "
            "@MaCN = @MaCN, @TuNgay = @TuNgay, "
            "@DenNgay = @DenNgay, @SucChuaMoiChiNhanh = @SucChuaMoiChiNhanh"
        )
        return self.execute_query(
            sql,
            {
                "MaCN": ma_cn,
                "TuNgay": tu_ngay,
                "DenNgay": den_ngay,
                "SucChuaMoiChiNhanh": suc_chua,
            },
        )
