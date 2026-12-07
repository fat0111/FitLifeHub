"""Tab 1: Kiosk Check-in / Check-out Simulator (SQL Execution & Round-trip latency)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk

from db import SqlServerClient


BRANCH_OPTIONS = [
    "CN001 - FitLife Hub Quận 1",
    "CN002 - FitLife Hub Quận 3",
    "CN003 - FitLife Hub Quận 5",
    "CN004 - FitLife Hub Quận 7",
    "CN005 - FitLife Hub Bình Thạnh",
    "CN006 - FitLife Hub Phú Nhuận",
    "CN007 - FitLife Hub Tân Bình",
    "CN008 - FitLife Hub Thủ Đức",
    "CN009 - FitLife Hub Hoàn Kiếm",
    "CN010 - FitLife Hub Cầu Giấy",
    "CN011 - FitLife Hub Hải Châu",
    "CN012 - FitLife Hub Ninh Kiều",
]


def _parse_optional_datetime(raw: str) -> str | None:
    val = raw.strip()
    if not val:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(val, fmt)
            return dt.strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            continue
    raise ValueError("Thời gian quét phải theo định dạng YYYY-MM-DDTHH:MM:SS.")


class CheckInKioskTab(ctk.CTkFrame):
    """Tab 1 UI: Gate check-in/check-out verification with explicit SQL vs Round-trip SLA."""

    def __init__(self, master: Any, db_client: SqlServerClient) -> None:
        super().__init__(master, fg_color="transparent")
        self.db_client = db_client
        self._build_ui()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=2)
        self.grid_columnconfigure(1, weight=3)
        self.grid_rowconfigure(1, weight=1)

        # Header
        header = ctk.CTkFrame(self, corner_radius=10)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(10, 8))
        ctk.CTkLabel(
            header,
            text="CỔNG KIỂM SOÁT RA/VÀO TỰ ĐỘNG (KB01 - MỤC TIÊU SQL < 50ms)",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(side="left", padx=14, pady=10)

        # Left Panel: Input controls
        form_frame = ctk.CTkFrame(self, corner_radius=10)
        form_frame.grid(row=1, column=0, sticky="nsew", padx=(10, 6), pady=(0, 10))

        ctk.CTkLabel(
            form_frame,
            text="Thông tin quét thẻ / QR",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(14, 8))

        ctk.CTkLabel(form_frame, text="Mã Hội Viên (MaHV):").pack(anchor="w", padx=16)
        self.mahv_entry = ctk.CTkEntry(form_frame, placeholder_text="VD: 30001")
        self.mahv_entry.insert(0, "30001")
        self.mahv_entry.pack(fill="x", padx=16, pady=(2, 10))

        ctk.CTkLabel(form_frame, text="Chi nhánh (MaCN):").pack(anchor="w", padx=16)
        self.branch_combo = ctk.CTkComboBox(form_frame, values=BRANCH_OPTIONS)
        self.branch_combo.set(BRANCH_OPTIONS[0])
        self.branch_combo.pack(fill="x", padx=16, pady=(2, 10))

        ctk.CTkLabel(form_frame, text="Mã thiết bị / Cổng kiểm soát:").pack(anchor="w", padx=16)
        self.device_entry = ctk.CTkEntry(form_frame, placeholder_text="VD: GATE_CN01_01")
        self.device_entry.insert(0, "GATE_CN01_01")
        self.device_entry.pack(fill="x", padx=16, pady=(2, 10))

        ctk.CTkLabel(
            form_frame,
            text="Thời gian quét (để trống = thời điểm hiện tại):",
        ).pack(anchor="w", padx=16)
        self.time_entry = ctk.CTkEntry(
            form_frame,
            placeholder_text="YYYY-MM-DDTHH:MM:SS (VD: 2026-12-05T18:30:00)",
        )
        self.time_entry.insert(0, datetime.now().strftime("%Y-%m-%dT18:30:00"))
        self.time_entry.pack(fill="x", padx=16, pady=(2, 14))

        btn_row = ctk.CTkFrame(form_frame, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 10))
        btn_row.grid_columnconfigure((0, 1), weight=1)

        self.btn_checkin = ctk.CTkButton(
            btn_row,
            text="Quét thẻ Check-in",
            fg_color="#16a34a",
            hover_color="#15803d",
            height=40,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self.handle_check_in,
        )
        self.btn_checkin.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.btn_checkout = ctk.CTkButton(
            btn_row,
            text="Quét thẻ Check-out",
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            height=40,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self.handle_check_out,
        )
        self.btn_checkout.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        ctk.CTkLabel(
            form_frame,
            text="Kịch bản mẫu kiểm thử RBTV:",
            font=ctk.CTkFont(size=12, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(10, 4))

        presets = [
            ("Hợp lệ (MaHV=30001, 18:30)", "30001", "2026-12-05T18:30:00"),
            ("Từ chối RBTV20 - HV Ngưng (MaHV=25)", "25", "2026-12-05T18:30:00"),
            ("Từ chối RBTV69 - Không có gói Gym/Yoga (MaHV=1)", "1", "2026-12-05T18:30:00"),
            ("Từ chối RBTV71 - Ngoài giờ mở cửa (23:15)", "30002", "2026-12-05T23:15:00"),
        ]
        for label, hv, ts in presets:
            ctk.CTkButton(
                form_frame,
                text=label,
                fg_color="#334155",
                hover_color="#475569",
                height=28,
                anchor="w",
                command=lambda m=hv, t=ts: self._apply_preset(m, t),
            ).pack(fill="x", padx=16, pady=2)

        # Right Panel: Status Gate Card + Latency + Recent Gate Log
        right_frame = ctk.CTkFrame(self, corner_radius=10)
        right_frame.grid(row=1, column=1, sticky="nsew", padx=(6, 10), pady=(0, 10))
        right_frame.grid_rowconfigure(2, weight=1)
        right_frame.grid_columnconfigure(0, weight=1)

        self.status_card = ctk.CTkFrame(right_frame, corner_radius=10, fg_color="#1e293b")
        self.status_card.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 8))

        self.status_badge = ctk.CTkLabel(
            self.status_card,
            text="SẴN SÀNG QUÉT THẺ",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#e2e8f0",
        )
        self.status_badge.pack(anchor="w", padx=16, pady=(12, 4))

        self.status_detail = ctk.CTkLabel(
            self.status_card,
            text="Nhập Mã Hội Viên và nhấn Quét thẻ Check-in / Check-out.",
            font=ctk.CTkFont(size=13),
            wraplength=540,
            justify="left",
        )
        self.status_detail.pack(anchor="w", padx=16, pady=(0, 8))

        metrics_row = ctk.CTkFrame(right_frame, fg_color="transparent")
        metrics_row.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))
        metrics_row.grid_columnconfigure((0, 1, 2), weight=1)

        self.lbl_sql_ms = self._make_metric_box(metrics_row, 0, "SQL Execution Time (SP)", "-- ms")
        self.lbl_client_ms = self._make_metric_box(metrics_row, 1, "Client Round-trip Time", "-- ms")
        self.lbl_sla = self._make_metric_box(metrics_row, 2, "SLA theo SQL (< 50ms)", "--")

        # History table
        table_container = ctk.CTkFrame(right_frame, fg_color="transparent")
        table_container.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 14))
        table_container.grid_rowconfigure(1, weight=1)
        table_container.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            table_container,
            text="Nhật ký giao dịch vừa thực hiện trên Kiosk",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(2, 6))

        cols = ("ma_checkin", "loai", "mahv", "hoten", "macn", "ketqua", "sql_ms", "rt_ms", "thoigian")
        self.tree = ttk.Treeview(table_container, columns=cols, show="headings", height=10)
        headings = {
            "ma_checkin": "Mã Log",
            "loai": "Thao tác",
            "mahv": "Mã HV",
            "hoten": "Họ tên",
            "macn": "CN",
            "ketqua": "Kết quả",
            "sql_ms": "SQL (ms)",
            "rt_ms": "RT (ms)",
            "thoigian": "Thời điểm",
        }
        widths = {
            "ma_checkin": 65,
            "loai": 72,
            "mahv": 58,
            "hoten": 135,
            "macn": 60,
            "ketqua": 78,
            "sql_ms": 68,
            "rt_ms": 68,
            "thoigian": 125,
        }
        for c in cols:
            self.tree.heading(c, text=headings[c])
            self.tree.column(c, width=widths[c], anchor="center" if c != "hoten" else "w")

        vsb = ttk.Scrollbar(table_container, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=1, column=0, sticky="nsew")
        vsb.grid(row=1, column=1, sticky="ns")

    def _make_metric_box(self, parent: Any, col: int, title: str, default: str) -> ctk.CTkLabel:
        box = ctk.CTkFrame(parent, corner_radius=8)
        box.grid(row=0, column=col, sticky="ew", padx=4)
        ctk.CTkLabel(box, text=title, font=ctk.CTkFont(size=11), text_color="#94a3b8").pack(
            pady=(6, 0)
        )
        val_lbl = ctk.CTkLabel(box, text=default, font=ctk.CTkFont(size=15, weight="bold"))
        val_lbl.pack(pady=(2, 8))
        return val_lbl

    def _apply_preset(self, mahv: str, ts: str) -> None:
        self.mahv_entry.delete(0, tk.END)
        self.mahv_entry.insert(0, mahv)
        self.time_entry.delete(0, tk.END)
        self.time_entry.insert(0, ts)

    def _parse_inputs(self) -> tuple[int, str, str | None, str | None]:
        raw_hv = self.mahv_entry.get().strip()
        if not raw_hv:
            raise ValueError("Vui lòng nhập Mã Hội Viên (MaHV).")
        try:
            mahv = int(raw_hv)
        except ValueError as exc:
            raise ValueError("Mã Hội Viên (MaHV) phải là số nguyên dương.") from exc
        if mahv <= 0:
            raise ValueError("Mã Hội Viên (MaHV) phải lớn hơn 0.")

        macn = self.branch_combo.get().split(" - ")[0].strip()
        if not macn:
            raise ValueError("Vui lòng chọn Chi nhánh.")
        device = self.device_entry.get().strip() or None
        ts = _parse_optional_datetime(self.time_entry.get())
        return mahv, macn, device, ts

    def handle_check_in(self) -> None:
        try:
            mahv, macn, device, ts = self._parse_inputs()
            res = self.db_client.check_in(mahv, macn, device, ts)
            if not res.rows:
                raise RuntimeError("Stored procedure không trả về dữ liệu.")
            row = res.rows[0]
            status = str(row.get("KetQuaXacThuc") or "").strip()
            reason = str(row.get("LyDo") or "").strip()
            raw_ms = row.get("ThoiGianXuLyMs")
            sql_ms = float(raw_ms) if raw_ms is not None else None
            is_ok = status == "Hợp lệ"

            self._update_status_card(
                ok=is_ok,
                title="MỞ CỬA — HỢP LỆ" if is_ok else "TỪ CHỐI VÀO CỔNG",
                detail=f"Hội viên: {row.get('HoTen') or 'N/A'} (MaHV={mahv}) | {reason}",
                sql_ms=sql_ms,
                client_ms=res.client_elapsed_ms,
            )
            self.tree.insert(
                "",
                0,
                values=(
                    row.get("MaCheckIn") or "-",
                    "Check-in",
                    row.get("MaHV"),
                    row.get("HoTen") or "N/A",
                    row.get("MaCN"),
                    status or "Lỗi",
                    f"{sql_ms:.3f}" if sql_ms is not None else "--",
                    f"{res.client_elapsed_ms:.2f}",
                    str(row.get("ThoiGianVao") or ""),
                ),
            )
        except Exception as exc:
            self._update_status_card(False, "LỖI THỰC THI", str(exc), None, None)

    def handle_check_out(self) -> None:
        try:
            mahv, _, _, ts = self._parse_inputs()
            res = self.db_client.check_out(mahv, ts)
            if not res.rows:
                raise RuntimeError("Stored procedure không trả về dữ liệu.")
            row = res.rows[0]
            status = str(row.get("KetQua") or "").strip()
            msg = str(row.get("ThongBao") or "").strip()
            raw_ms = row.get("ThoiGianXuLyMs")
            sql_ms = float(raw_ms) if raw_ms is not None else None
            is_ok = status == "Thành công"

            self._update_status_card(
                ok=is_ok,
                title="CHECK-OUT THÀNH CÔNG" if is_ok else "CHECK-OUT KHÔNG HỢP LỆ",
                detail=f"Hội viên: {row.get('HoTen') or 'N/A'} (MaHV={mahv}) | {msg}",
                sql_ms=sql_ms,
                client_ms=res.client_elapsed_ms,
            )
            self.tree.insert(
                "",
                0,
                values=(
                    row.get("MaCheckIn") or "-",
                    "Check-out",
                    row.get("MaHV"),
                    row.get("HoTen") or "N/A",
                    row.get("MaCN") or "-",
                    status or "Lỗi",
                    f"{sql_ms:.3f}" if sql_ms is not None else "--",
                    f"{res.client_elapsed_ms:.2f}",
                    str(row.get("ThoiGianRa") or ""),
                ),
            )
        except Exception as exc:
            self._update_status_card(False, "LỖI THỰC THI", str(exc), None, None)

    def _update_status_card(
        self,
        ok: bool,
        title: str,
        detail: str,
        sql_ms: float | None,
        client_ms: float | None,
    ) -> None:
        bg = "#14532d" if ok else "#7f1d1d"
        fg = "#86efac" if ok else "#fecaca"
        self.status_card.configure(fg_color=bg)
        self.status_badge.configure(text=title, text_color=fg)
        self.status_detail.configure(text=detail, text_color="#f8fafc")

        if sql_ms is None or client_ms is None:
            self.lbl_sql_ms.configure(text="-- ms")
            self.lbl_client_ms.configure(text="-- ms")
            self.lbl_sla.configure(text="KHÔNG XÁC ĐỊNH", text_color="#fbbf24")
            return

        self.lbl_sql_ms.configure(text=f"{sql_ms:.3f} ms")
        self.lbl_client_ms.configure(text=f"{client_ms:.2f} ms")

        # Đánh giá SLA < 50ms dựa trên SQL Execution Time (theo định nghĩa KB01 trong cv1.md),
        # đồng thời hiển thị chú thích nếu Client Round-trip vượt 50ms.
        sql_ok = sql_ms < 50.0
        rt_ok = client_ms < 50.0
        if sql_ok and rt_ok:
            self.lbl_sla.configure(text="ĐẠT (SQL & RT < 50ms)", text_color="#4ade80")
        elif sql_ok:
            self.lbl_sla.configure(text="ĐẠT SQL (RT >= 50ms)", text_color="#facc15")
        else:
            self.lbl_sla.configure(text="VƯỢT NGƯỠNG (>= 50ms)", text_color="#f87171")
