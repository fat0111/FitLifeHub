"""Main entry point for TV1 Check-in & Occupancy App Demo (FitLife Hub)."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk

from db import DEFAULT_DATABASE, DEFAULT_SERVER, SqlServerClient
from tab1_checkin import CheckInKioskTab
from tab2_occupancy import OccupancyDashboardTab


class FitLifeTv1App(ctk.CTk):
    """Standalone Demo App containing Tab 1 (Check-in/Out) and Tab 2 (Occupancy)."""

    def __init__(self, server: str | None = None, database: str | None = None) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("FitLife Hub — Phân hệ TV1: Check-in/Check-out & Tỷ lệ lấp đầy")
        self.geometry("1220x780")
        self.minsize(1040, 680)

        resolved_server = server or os.environ.get("FITLIFE_SQL_SERVER", DEFAULT_SERVER)
        resolved_db = database or os.environ.get("FITLIFE_DB", DEFAULT_DATABASE)
        self.db_client = SqlServerClient(server=resolved_server, database=resolved_db)
        self._configure_treeview_style()
        self._build_layout()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._check_connection()

    def _on_close(self) -> None:
        self.db_client.close()
        self.destroy()

    def _configure_treeview_style(self) -> None:
        style = ttk.Style()
        style.theme_use("default")
        style.configure(
            "Treeview",
            background="#0f172a",
            foreground="#e2e8f0",
            rowheight=26,
            fieldbackground="#0f172a",
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background="#1e293b",
            foreground="#f8fafc",
            font=("Segoe UI", 9, "bold"),
        )
        style.map("Treeview", background=[("selected", "#2563eb")])

    def _build_layout(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Top connection bar
        top_bar = ctk.CTkFrame(self, corner_radius=0, fg_color="#0f172a")
        top_bar.grid(row=0, column=0, sticky="ew")

        ctk.CTkLabel(
            top_bar,
            text="FITLIFE HUB — MODULE TV1",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#38bdf8",
        ).pack(side="left", padx=(16, 20), pady=10)

        ctk.CTkLabel(top_bar, text="Server:").pack(side="left", padx=(0, 4))
        self.server_entry = ctk.CTkEntry(top_bar, width=130)
        self.server_entry.insert(0, self.db_client.server)
        self.server_entry.pack(side="left", padx=(0, 10))

        ctk.CTkLabel(top_bar, text="Database:").pack(side="left", padx=(0, 4))
        self.db_entry = ctk.CTkEntry(top_bar, width=140)
        self.db_entry.insert(0, self.db_client.database)
        self.db_entry.pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            top_bar,
            text="Kết nối lại",
            width=95,
            command=self._reconnect,
        ).pack(side="left", padx=(0, 12))

        self.conn_status_lbl = ctk.CTkLabel(
            top_bar,
            text="Đang kiểm tra kết nối...",
            font=ctk.CTkFont(size=12),
        )
        self.conn_status_lbl.pack(side="right", padx=16)

        # 2 Tabs (Tab 1 & Tab 2)
        self.tabview = ctk.CTkTabview(self)
        self.tabview.grid(row=1, column=0, sticky="nsew", padx=10, pady=8)

        tab1_frame = self.tabview.add("Tab 1: Kiosk Check-in / Check-out")
        tab2_frame = self.tabview.add("Tab 2: Lưu lượng & Tỷ lệ lấp đầy")

        tab1_frame.grid_rowconfigure(0, weight=1)
        tab1_frame.grid_columnconfigure(0, weight=1)
        tab2_frame.grid_rowconfigure(0, weight=1)
        tab2_frame.grid_columnconfigure(0, weight=1)

        self.tab1 = CheckInKioskTab(tab1_frame, self.db_client)
        self.tab1.grid(row=0, column=0, sticky="nsew")

        self.tab2 = OccupancyDashboardTab(tab2_frame, self.db_client)
        self.tab2.grid(row=0, column=0, sticky="nsew")

    def _reconnect(self) -> None:
        self.db_client.set_target(
            self.server_entry.get().strip() or os.environ.get("FITLIFE_SQL_SERVER", DEFAULT_SERVER),
            self.db_entry.get().strip() or os.environ.get("FITLIFE_DB", DEFAULT_DATABASE),
        )
        self._check_connection()

    def _check_connection(self) -> None:
        ok, msg = self.db_client.test_connection()
        self.conn_status_lbl.configure(
            text=msg,
            text_color="#4ade80" if ok else "#f87171",
        )


if __name__ == "__main__":
    app = FitLifeTv1App()
    app.mainloop()
