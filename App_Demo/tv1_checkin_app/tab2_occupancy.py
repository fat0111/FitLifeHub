"""Tab 2: Daily Check-in Traffic (KB02) & Occupancy Capacity Dashboard (KB03)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from db import SqlServerClient
from tab1_checkin import BRANCH_OPTIONS


class OccupancyDashboardTab(ctk.CTkFrame):
    """Tab 2 UI: Daily check-in lookup (KB02) and occupancy chart/table (KB03)."""

    def __init__(self, master: Any, db_client: SqlServerClient) -> None:
        super().__init__(master, fg_color="transparent")
        self.db_client = db_client
        self._build_ui()

    def _build_ui(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header + Filter bar
        filter_card = ctk.CTkFrame(self, corner_radius=10)
        filter_card.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 8))

        ctk.CTkLabel(
            filter_card,
            text="THEO DÕI LƯU LƯỢNG TRONG NGÀY (KB02) & CÔNG SUẤT / HIỆN DIỆN THEO KHUNG GIỜ (KB03)",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).grid(row=0, column=0, columnspan=9, sticky="w", padx=14, pady=(10, 6))

        ctk.CTkLabel(filter_card, text="Chi nhánh:").grid(row=1, column=0, padx=(14, 4), pady=8)
        self.branch_combo = ctk.CTkComboBox(
            filter_card,
            values=["ALL - Toàn hệ thống (12 CN)"] + BRANCH_OPTIONS,
            width=220,
        )
        self.branch_combo.set("CN001 - FitLife Hub Quận 1")
        self.branch_combo.grid(row=1, column=1, padx=4, pady=8)

        ctk.CTkLabel(filter_card, text="Từ ngày:").grid(row=1, column=2, padx=(10, 4), pady=8)
        self.from_entry = ctk.CTkEntry(filter_card, width=105)
        self.from_entry.insert(0, "2026-10-02")
        self.from_entry.grid(row=1, column=3, padx=4, pady=8)

        ctk.CTkLabel(filter_card, text="Đến ngày:").grid(row=1, column=4, padx=(10, 4), pady=8)
        self.to_entry = ctk.CTkEntry(filter_card, width=105)
        self.to_entry.insert(0, "2026-10-31")
        self.to_entry.grid(row=1, column=5, padx=4, pady=8)

        ctk.CTkLabel(filter_card, text="Sức chứa/ca:").grid(row=1, column=6, padx=(10, 4), pady=8)
        self.cap_entry = ctk.CTkEntry(filter_card, width=70)
        self.cap_entry.insert(0, "200")
        self.cap_entry.grid(row=1, column=7, padx=4, pady=8)

        btn_load = ctk.CTkButton(
            filter_card,
            text="Tải báo cáo KB02 & KB03",
            fg_color="#0284c7",
            hover_color="#0369a1",
            font=ctk.CTkFont(weight="bold"),
            command=self.refresh_all,
        )
        btn_load.grid(row=1, column=8, padx=(10, 14), pady=8)

        # Split content: Top = KB03 Chart + Table; Bottom = KB02 Daily Check-in List
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        body.grid_rowconfigure(0, weight=3)
        body.grid_rowconfigure(1, weight=2)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)

        # Chart panel (KB03)
        chart_frame = ctk.CTkFrame(body, corner_radius=10)
        chart_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 6))
        chart_frame.grid_rowconfigure(1, weight=1)
        chart_frame.grid_columnconfigure(0, weight=1)

        self.lbl_occ_info = ctk.CTkLabel(
            chart_frame,
            text="Tỷ lệ công suất theo lượt/ca (SoLuot / [SucChua * SoCN * SoNgay])",
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.lbl_occ_info.grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        self.figure = Figure(figsize=(6.2, 3.2), dpi=100, facecolor="#1e293b")
        self.ax = self.figure.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.figure, master=chart_frame)
        self.canvas.get_tk_widget().grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self._draw_empty_chart("Nhấn 'Tải báo cáo KB02 & KB03' để truy vấn SQL Server")

        # Summary Table panel (KB03)
        occ_table_frame = ctk.CTkFrame(body, corner_radius=10)
        occ_table_frame.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 6))
        occ_table_frame.grid_rowconfigure(1, weight=1)
        occ_table_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            occ_table_frame,
            text="Số liệu KB03 theo khung giờ",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))

        occ_cols = ("khung", "soluot", "tytrong", "congsuat", "hiendien")
        self.occ_tree = ttk.Treeview(occ_table_frame, columns=occ_cols, show="headings", height=6)
        self.occ_tree.heading("khung", text="Khung giờ")
        self.occ_tree.heading("soluot", text="Số lượt")
        self.occ_tree.heading("tytrong", text="Tỷ trọng %")
        self.occ_tree.heading("congsuat", text="CS lượt/ca %")
        self.occ_tree.heading("hiendien", text="Hiện diện TB %")
        self.occ_tree.column("khung", width=135, anchor="w")
        self.occ_tree.column("soluot", width=65, anchor="e")
        self.occ_tree.column("tytrong", width=75, anchor="e")
        self.occ_tree.column("congsuat", width=85, anchor="e")
        self.occ_tree.column("hiendien", width=90, anchor="e")
        self.occ_tree.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))

        # Bottom panel: Daily Check-in list (KB02)
        daily_frame = ctk.CTkFrame(body, corner_radius=10)
        daily_frame.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(4, 0))
        daily_frame.grid_rowconfigure(1, weight=1)
        daily_frame.grid_columnconfigure(0, weight=1)

        kb02_bar = ctk.CTkFrame(daily_frame, fg_color="transparent")
        kb02_bar.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 4))

        self.lbl_daily_info = ctk.CTkLabel(
            kb02_bar,
            text="Danh sách hội viên check-in hợp lệ trong ngày (KB02 - dùng ngày 'Từ ngày')",
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.lbl_daily_info.pack(side="left")

        ctk.CTkLabel(kb02_bar, text="Khung giờ:").pack(side="left", padx=(18, 4))
        self.hour_from = ctk.CTkEntry(kb02_bar, width=75)
        self.hour_from.insert(0, "17:00:00")
        self.hour_from.pack(side="left", padx=2)
        ctk.CTkLabel(kb02_bar, text="-").pack(side="left", padx=2)
        self.hour_to = ctk.CTkEntry(kb02_bar, width=75)
        self.hour_to.insert(0, "20:00:00")
        self.hour_to.pack(side="left", padx=2)

        d_cols = ("macheckin", "mahv", "hoten", "hang", "macn", "vao", "ra", "trangthai")
        self.daily_tree = ttk.Treeview(daily_frame, columns=d_cols, show="headings", height=7)
        d_heads = {
            "macheckin": "Mã Log",
            "mahv": "Mã HV",
            "hoten": "Họ tên",
            "hang": "Hạng",
            "macn": "CN",
            "vao": "Giờ vào",
            "ra": "Giờ ra",
            "trangthai": "Trạng thái",
        }
        d_widths = {
            "macheckin": 70,
            "mahv": 65,
            "hoten": 170,
            "hang": 75,
            "macn": 65,
            "vao": 140,
            "ra": 140,
            "trangthai": 90,
        }
        for c in d_cols:
            self.daily_tree.heading(c, text=d_heads[c])
            self.daily_tree.column(c, width=d_widths[c], anchor="w" if c == "hoten" else "center")

        vsb = ttk.Scrollbar(daily_frame, orient="vertical", command=self.daily_tree.yview)
        self.daily_tree.configure(yscrollcommand=vsb.set)
        self.daily_tree.grid(row=1, column=0, sticky="nsew", padx=(10, 0), pady=(0, 10))
        vsb.grid(row=1, column=1, sticky="ns", padx=(0, 10), pady=(0, 10))

    def _draw_empty_chart(self, message: str) -> None:
        self.ax.clear()
        self.ax.set_facecolor("#0f172a")
        self.ax.text(
            0.5,
            0.5,
            message,
            color="#94a3b8",
            ha="center",
            va="center",
            fontsize=10,
        )
        self.ax.set_xticks([])
        self.ax.set_yticks([])
        self.canvas.draw()

    def _validate_inputs(self) -> tuple[str | None, str, str, int, str, str]:
        raw_branch = self.branch_combo.get().split(" - ")[0].strip()
        ma_cn = None if raw_branch == "ALL" else raw_branch

        tu_ngay = self.from_entry.get().strip()
        den_ngay = self.to_entry.get().strip()
        try:
            d_tu = datetime.strptime(tu_ngay, "%Y-%m-%d").date()
            d_den = datetime.strptime(den_ngay, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("Ngày phải đúng định dạng YYYY-MM-DD.") from exc
        if d_den < d_tu:
            raise ValueError("Ngày kết thúc (Đến ngày) phải lớn hơn hoặc bằng Từ ngày.")

        raw_cap = self.cap_entry.get().strip()
        try:
            suc_chua = int(raw_cap)
        except ValueError as exc:
            raise ValueError("Sức chứa/ca phải là số nguyên dương.") from exc
        if suc_chua <= 0:
            raise ValueError("Sức chứa/ca phải lớn hơn 0.")

        gio_tu = self.hour_from.get().strip() or "00:00:00"
        gio_den = self.hour_to.get().strip() or "23:59:59"
        try:
            t_tu = datetime.strptime(gio_tu, "%H:%M:%S").time()
            t_den = datetime.strptime(gio_den, "%H:%M:%S").time()
        except ValueError as exc:
            raise ValueError("Khung giờ phải đúng định dạng HH:MM:SS.") from exc
        if t_den < t_tu:
            raise ValueError("Giờ kết thúc phải lớn hơn hoặc bằng Giờ bắt đầu.")

        return ma_cn, tu_ngay, den_ngay, suc_chua, gio_tu, gio_den

    def _clear_trees(self) -> None:
        for item in self.occ_tree.get_children():
            self.occ_tree.delete(item)
        for item in self.daily_tree.get_children():
            self.daily_tree.delete(item)

    def refresh_all(self) -> None:
        try:
            ma_cn, tu_ngay, den_ngay, suc_chua, gio_tu, gio_den = self._validate_inputs()
        except ValueError as exc:
            self._clear_trees()
            self.lbl_occ_info.configure(text=f"Lỗi nhập liệu: {exc}")
            self.lbl_daily_info.configure(text=f"Lỗi nhập liệu: {exc}")
            self._draw_empty_chart(f"Lỗi nhập liệu: {exc}")
            return

        # 1. Load KB03 Occupancy stats
        try:
            occ_res = self.db_client.get_occupancy_stats(ma_cn, tu_ngay, den_ngay, suc_chua)
            for item in self.occ_tree.get_children():
                self.occ_tree.delete(item)

            labels: list[str] = []
            counts: list[int] = []
            rates: list[float] = []
            for row in occ_res.rows:
                slot = str(row.get("TenKhungGio") or "")
                cnt = int(row.get("SoLuotCheckIn") or 0)
                share = float(row.get("TyTrongLuuLuongPhanTram") or 0.0)
                occ = float(row.get("TyLeLapDayPhanTram") or 0.0)
                conc = float(row.get("TyLeHienDienDongThoiPhanTram") or 0.0)
                labels.append(slot)
                counts.append(cnt)
                rates.append(occ)
                self.occ_tree.insert(
                    "",
                    tk.END,
                    values=(slot, f"{cnt:,}", f"{share:.2f}%", f"{occ:.2f}%", f"{conc:.2f}%"),
                )

            if not occ_res.rows or sum(counts) == 0:
                self.lbl_occ_info.configure(
                    text=f"KB03 ({tu_ngay}..{den_ngay}): Không có dữ liệu check-in hợp lệ ({occ_res.client_elapsed_ms:.2f} ms)"
                )
                self._draw_empty_chart("Không có dữ liệu check-in hợp lệ trong khoảng ngày đã chọn.")
            else:
                self.lbl_occ_info.configure(
                    text=f"Tỷ lệ công suất theo lượt/ca (KB03 - {occ_res.client_elapsed_ms:.2f} ms)"
                )
                self._render_chart(labels, counts, rates)
        except Exception as exc:
            self.lbl_occ_info.configure(text=f"Lỗi KB03: {exc}")
            self._draw_empty_chart(f"Lỗi KB03: {exc}")

        # 2. Load KB02 Daily Check-ins (for tu_ngay)
        try:
            daily_res = self.db_client.get_daily_checkins(ma_cn, tu_ngay, gio_tu, gio_den)
            for item in self.daily_tree.get_children():
                self.daily_tree.delete(item)

            for row in daily_res.rows[:200]:
                self.daily_tree.insert(
                    "",
                    tk.END,
                    values=(
                        row.get("MaCheckIn"),
                        row.get("MaHV"),
                        row.get("HoTen"),
                        row.get("TenHang"),
                        row.get("MaCN"),
                        row.get("ThoiGianVao"),
                        row.get("ThoiGianRa") or "-",
                        row.get("TrangThaiTap"),
                    ),
                )
            if not daily_res.rows:
                self.lbl_daily_info.configure(
                    text=f"KB02 ngày {tu_ngay} ({gio_tu}–{gio_den}): 0 lượt check-in hợp lệ ({daily_res.client_elapsed_ms:.2f} ms)"
                )
            else:
                self.lbl_daily_info.configure(
                    text=(
                        f"KB02 ngày {tu_ngay} ({gio_tu}–{gio_den}): "
                        f"{len(daily_res.rows)} lượt hợp lệ ({daily_res.client_elapsed_ms:.2f} ms)"
                    )
                )
        except Exception as exc:
            self.lbl_daily_info.configure(text=f"Lỗi KB02: {exc}")

    def _render_chart(self, labels: list[str], counts: list[int], rates: list[float]) -> None:
        self.ax.clear()
        self.ax.set_facecolor("#0f172a")
        colors = ["#38bdf8", "#818cf8", "#f97316", "#22c55e"]
        bars = self.ax.bar(labels, rates, color=colors[: len(labels)], width=0.55)
        self.ax.set_ylabel("Công suất theo lượt/ca (%)", color="#e2e8f0", fontsize=9)
        self.ax.tick_params(axis="x", colors="#e2e8f0", labelsize=8)
        self.ax.tick_params(axis="y", colors="#e2e8f0", labelsize=8)
        self.ax.grid(axis="y", linestyle="--", alpha=0.25, color="#94a3b8")

        max_rate = max(rates) if rates else 10.0
        self.ax.set_ylim(0, max(max_rate * 1.25, 10.0))

        for bar, cnt, rate in zip(bars, counts, rates):
            self.ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                bar.get_height() + max(max_rate * 0.03, 0.3),
                f"{rate:.2f}%\n({cnt:,} lượt)",
                ha="center",
                va="bottom",
                color="#f8fafc",
                fontsize=8,
                fontweight="bold",
            )
        self.figure.tight_layout()
        self.canvas.draw()
