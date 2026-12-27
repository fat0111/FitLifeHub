"""UI Design System (Dark Observability / Glassmorphism) cho FitLife Hub Demo App."""

from __future__ import annotations

import datetime
import html
from decimal import Decimal
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from db import SpResult


# ---------------------------------------------------------------------------
# Global CSS — Dark Navy / Emerald / Cyan / Violet Glassmorphic Dashboard
# ---------------------------------------------------------------------------
def inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

        html, body, [class*="css"] {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        }

        /* Main canvas */
        .stApp {
            background: radial-gradient(circle at 18% 0%, rgba(16, 185, 129, 0.08) 0%, transparent 38%),
                        radial-gradient(circle at 82% 0%, rgba(6, 182, 212, 0.07) 0%, transparent 40%),
                        #0B1120;
            color: #E2E8F0;
        }

        .block-container {
            padding-top: 1.65rem;
            padding-bottom: 2.5rem;
            padding-left: 2rem;
            padding-right: 2rem;
            max-width: 1480px;
        }

        /* Hide default Streamlit chrome clutter */
        #MainMenu { visibility: hidden; }
        footer { visibility: hidden; }
        header[data-testid="stHeader"] {
            background: rgba(11, 17, 32, 0.65);
            backdrop-filter: blur(8px);
        }

        /* Sidebar */
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0D1426 0%, #0A101F 100%);
            border-right: 1px solid rgba(148, 163, 184, 0.14);
            width: 265px !important;
        }
        section[data-testid="stSidebar"] > div:first-child {
            padding-top: 1.1rem;
            padding-left: 0.9rem;
            padding-right: 0.9rem;
        }

        /* Brand block in sidebar */
        .brand-box {
            display: flex;
            align-items: center;
            gap: 0.72rem;
            padding: 0.25rem 0.25rem 1rem 0.25rem;
            margin-bottom: 0.7rem;
            border-bottom: 1px solid rgba(148, 163, 184, 0.12);
        }
        .brand-icon {
            width: 38px;
            height: 38px;
            border-radius: 11px;
            background: linear-gradient(135deg, #10B981 0%, #059669 100%);
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 0 18px rgba(16, 185, 129, 0.35);
            flex-shrink: 0;
        }
        .brand-title {
            font-size: 1.05rem;
            font-weight: 700;
            color: #F8FAFC;
            line-height: 1.2;
            letter-spacing: -0.01em;
        }
        .brand-sub {
            font-size: 0.72rem;
            color: #64748B;
            font-weight: 500;
            margin-top: 2px;
        }

        /* Sidebar Navigation Buttons (flush left, icon + label together) */
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] {
            margin-bottom: -0.35rem;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] [data-testid="stButton"] {
            width: 100% !important;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button,
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button[data-testid^="stBaseButton"] {
            width: 100% !important;
            display: flex !important;
            justify-content: flex-start !important;
            align-items: center !important;
            text-align: left !important;
            gap: 0.55rem !important;
            background: transparent !important;
            border: 1px solid transparent !important;
            border-radius: 9px !important;
            color: #94A3B8 !important;
            font-size: 0.88rem !important;
            font-weight: 500 !important;
            padding: 0.52rem 0.72rem !important;
            transition: all 0.16s ease !important;
            box-shadow: none !important;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button > *,
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button span[data-testid="stIconMaterial"] {
            margin-left: 0 !important;
            margin-right: 0 !important;
            justify-content: flex-start !important;
            text-align: left !important;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button > span,
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button > div {
            display: flex !important;
            width: 100% !important;
            justify-content: flex-start !important;
            align-items: center !important;
            gap: 0.55rem !important;
            text-align: left !important;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button [data-testid="stIconMaterial"] {
            flex: 0 0 auto !important;
            width: auto !important;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button [data-testid="stMarkdownContainer"] {
            flex: 1 1 auto !important;
            width: auto !important;
            display: block !important;
            text-align: left !important;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button p {
            margin: 0 !important;
            padding: 0 !important;
            text-align: left !important;
            width: 100% !important;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_"] button:hover {
            background: rgba(148, 163, 184, 0.08) !important;
            color: #F1F5F9 !important;
            border-color: rgba(148, 163, 184, 0.14) !important;
        }
        section[data-testid="stSidebar"] div[class*="st-key-nav_active_"] button,
        section[data-testid="stSidebar"] div[class*="st-key-nav_active_"] button[data-testid^="stBaseButton"] {
            background: linear-gradient(90deg, rgba(16, 185, 129, 0.18) 0%, rgba(16, 185, 129, 0.05) 100%) !important;
            border: 1px solid rgba(16, 185, 129, 0.35) !important;
            border-left: 3px solid #10B981 !important;
            color: #34D399 !important;
            font-weight: 600 !important;
            box-shadow: 0 0 18px rgba(16, 185, 129, 0.12) !important;
        }

        /* Sidebar DB Status Card */
        .sb-status-card {
            background: rgba(15, 23, 42, 0.85);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 12px;
            padding: 0.8rem 0.9rem;
            margin-top: 0.5rem;
            margin-bottom: 0.6rem;
        }
        .sb-status-row {
            display: flex;
            align-items: center;
            gap: 0.45rem;
            font-size: 0.82rem;
            font-weight: 600;
            color: #F1F5F9;
        }
        .dot-live {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #10B981;
            box-shadow: 0 0 8px #10B981;
            display: inline-block;
        }
        .dot-off {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #EF4444;
            box-shadow: 0 0 8px #EF4444;
            display: inline-block;
        }
        .sb-status-meta {
            font-size: 0.74rem;
            color: #94A3B8;
            margin-top: 0.25rem;
            padding-left: 0.95rem;
            font-family: 'JetBrains Mono', monospace;
        }

        /* Top Page Header Bar */
        .topbar {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 1rem;
            padding-bottom: 0.95rem;
            margin-bottom: 1.1rem;
            border-bottom: 1px solid rgba(148, 163, 184, 0.14);
        }
        .topbar-left {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 0.8rem;
        }
        .topbar-title {
            font-size: 1.42rem;
            font-weight: 700;
            color: #F8FAFC;
            letter-spacing: -0.02em;
            margin: 0;
        }
        .tech-pill {
            display: inline-flex;
            align-items: center;
            padding: 0.28rem 0.78rem;
            border-radius: 999px;
            font-size: 0.76rem;
            font-weight: 600;
            color: #34D399;
            background: rgba(16, 185, 129, 0.12);
            border: 1px solid rgba(16, 185, 129, 0.34);
            letter-spacing: 0.01em;
        }
        .topbar-right {
            display: flex;
            align-items: center;
            gap: 0.9rem;
        }
        .env-meta {
            text-align: right;
            line-height: 1.3;
        }
        .env-chip {
            display: inline-block;
            font-size: 0.7rem;
            font-weight: 600;
            color: #94A3B8;
            background: rgba(30, 41, 59, 0.8);
            border: 1px solid rgba(148, 163, 184, 0.18);
            border-radius: 6px;
            padding: 0.15rem 0.5rem;
        }
        .env-time {
            font-size: 0.7rem;
            color: #64748B;
            margin-top: 3px;
            font-family: 'JetBrains Mono', monospace;
        }
        .admin-badge {
            display: inline-flex;
            align-items: center;
            gap: 0.5rem;
            padding: 0.32rem 0.7rem 0.32rem 0.38rem;
            border-radius: 999px;
            background: rgba(30, 41, 59, 0.65);
            border: 1px solid rgba(148, 163, 184, 0.18);
            color: #E2E8F0;
            font-size: 0.8rem;
            font-weight: 500;
        }
        .admin-avatar {
            width: 26px;
            height: 26px;
            border-radius: 50%;
            background: linear-gradient(135deg, #06B6D4 0%, #3B82F6 100%);
            color: #FFFFFF;
            font-size: 0.72rem;
            font-weight: 700;
            display: flex;
            align-items: center;
            justify-content: center;
        }

        /* 4-Card Hero KPI Strip */
        .kpi-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 0.95rem;
            margin-bottom: 1.25rem;
        }
        @media (max-width: 1100px) {
            .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        .kpi-card {
            position: relative;
            background: linear-gradient(180deg, rgba(22, 33, 56, 0.92) 0%, rgba(15, 23, 42, 0.95) 100%);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 13px;
            padding: 1rem 1.1rem 0.9rem 1.1rem;
            overflow: hidden;
            box-shadow: 0 8px 24px rgba(2, 6, 23, 0.32);
        }
        .kpi-card::before {
            content: "";
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 3px;
        }
        .kpi-emerald::before { background: linear-gradient(90deg, #10B981, #34D399); }
        .kpi-cyan::before    { background: linear-gradient(90deg, #06B6D4, #38BDF8); }
        .kpi-violet::before  { background: linear-gradient(90deg, #8B5CF6, #C084FC); }
        .kpi-amber::before   { background: linear-gradient(90deg, #F59E0B, #FBBF24); }
        .kpi-rose::before    { background: linear-gradient(90deg, #EF4444, #FB7185); }

        .kpi-emerald { box-shadow: 0 8px 26px rgba(16, 185, 129, 0.08); }
        .kpi-cyan    { box-shadow: 0 8px 26px rgba(6, 182, 212, 0.08); }
        .kpi-violet  { box-shadow: 0 8px 26px rgba(139, 92, 246, 0.08); }
        .kpi-rose    { box-shadow: 0 8px 26px rgba(239, 68, 68, 0.10); }

        .kpi-label {
            font-size: 0.78rem;
            font-weight: 500;
            color: #94A3B8;
            margin-bottom: 0.38rem;
        }
        .kpi-value {
            font-size: 1.55rem;
            font-weight: 700;
            color: #F8FAFC;
            line-height: 1.2;
            letter-spacing: -0.02em;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .kpi-value-sm {
            font-size: 1.15rem;
            font-weight: 700;
            color: #F8FAFC;
            line-height: 1.3;
            font-family: 'JetBrains Mono', monospace;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .kpi-bottom {
            display: flex;
            align-items: flex-end;
            justify-content: space-between;
            margin-top: 0.6rem;
            gap: 0.5rem;
        }
        .kpi-pill {
            display: inline-flex;
            align-items: center;
            gap: 0.3rem;
            padding: 0.16rem 0.55rem;
            border-radius: 6px;
            font-size: 0.71rem;
            font-weight: 600;
        }
        .pill-emerald { background: rgba(16, 185, 129, 0.16); color: #34D399; border: 1px solid rgba(16, 185, 129, 0.3); }
        .pill-cyan    { background: rgba(6, 182, 212, 0.16); color: #38BDF8; border: 1px solid rgba(6, 182, 212, 0.3); }
        .pill-violet  { background: rgba(139, 92, 246, 0.18); color: #C4B5FD; border: 1px solid rgba(139, 92, 246, 0.32); }
        .pill-amber   { background: rgba(245, 158, 11, 0.16); color: #FBBF24; border: 1px solid rgba(245, 158, 11, 0.32); }
        .pill-rose    { background: rgba(239, 68, 68, 0.18); color: #FCA5A5; border: 1px solid rgba(239, 68, 68, 0.35); }

        .kpi-sub {
            font-size: 0.72rem;
            color: #64748B;
            margin-top: 0.38rem;
        }

        /* Section heading */
        .section-heading {
            font-size: 0.98rem;
            font-weight: 700;
            color: #F8FAFC;
            margin: 0.15rem 0 0.15rem 0;
        }
        .section-sub {
            font-size: 0.8rem;
            color: #94A3B8;
            margin-bottom: 0.65rem;
        }

        /* Live member info badge strip */
        .member-strip {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 0.5rem;
            padding: 0.48rem 0.78rem;
            margin-bottom: 0.65rem;
            background: rgba(15, 23, 42, 0.72);
            border: 1px solid rgba(148, 163, 184, 0.18);
            border-radius: 9px;
            font-size: 0.8rem;
            color: #CBD5E1;
        }
        .member-strip strong { color: #F8FAFC; }

        /* Action Card Header docked seamlessly onto st.form */
        .card-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0.85rem 1.15rem;
            background: rgba(20, 30, 52, 0.95);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-bottom: 1px solid rgba(148, 163, 184, 0.1);
            border-radius: 13px 13px 0 0;
            position: relative;
            overflow: hidden;
            margin-bottom: -1px;
        }
        .card-header::before {
            content: "";
            position: absolute;
            top: 0; left: 0; right: 0;
            height: 3px;
        }
        .card-emerald::before { background: linear-gradient(90deg, #10B981, #34D399); }
        .card-cyan::before    { background: linear-gradient(90deg, #06B6D4, #38BDF8); }
        .card-violet::before  { background: linear-gradient(90deg, #8B5CF6, #C084FC); }
        .card-amber::before   { background: linear-gradient(90deg, #F59E0B, #FBBF24); }

        .card-title {
            font-size: 1.02rem;
            font-weight: 700;
            color: #F8FAFC;
        }
        .sp-chip {
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.74rem;
            font-weight: 500;
            color: #38BDF8;
            background: rgba(6, 182, 212, 0.12);
            border: 1px solid rgba(56, 189, 248, 0.28);
            border-radius: 7px;
            padding: 0.18rem 0.58rem;
        }

        /* Glassmorphic Form & Action Card Containers */
        div[data-testid="stForm"],
        div[class*="st-key-card_"] {
            background: linear-gradient(180deg, rgba(19, 28, 49, 0.92) 0%, rgba(14, 21, 38, 0.96) 100%);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 0 0 13px 13px;
            padding: 1.05rem 1.15rem 1.15rem 1.15rem;
            box-shadow: 0 10px 28px rgba(2, 6, 23, 0.35);
        }

        /* Inputs inside dark glass cards */
        div[data-baseweb="input"] > div,
        div[data-baseweb="select"] > div,
        div[data-baseweb="base-input"] {
            background-color: #0D1526 !important;
            border-color: rgba(148, 163, 184, 0.22) !important;
            border-radius: 8px !important;
            color: #F1F5F9 !important;
        }
        div[data-baseweb="input"] > div:focus-within,
        div[data-baseweb="select"] > div:focus-within {
            border-color: #10B981 !important;
            box-shadow: 0 0 0 1px rgba(16, 185, 129, 0.35) !important;
        }

        /* Primary Submit Button (Emerald glow) */
        button[kind="primary"] {
            background: linear-gradient(135deg, #10B981 0%, #059669 100%) !important;
            border: 1px solid rgba(52, 211, 153, 0.5) !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
            border-radius: 9px !important;
            box-shadow: 0 4px 16px rgba(16, 185, 129, 0.28) !important;
            transition: all 0.16s ease !important;
        }
        button[kind="primary"]:hover {
            filter: brightness(1.08);
            box-shadow: 0 6px 22px rgba(16, 185, 129, 0.42) !important;
        }

        /* Cyan Submit Button for Checkout / Secondary Actions */
        div[class*="st-key-form_checkout"] button[kind="primaryFormSubmit"],
        div[class*="st-key-form_checkout"] button[kind="secondaryFormSubmit"],
        div[class*="st-key-form_checkout"] button[kind="primary"],
        div[class*="st-key-form_checkout"] button[kind="secondary"],
        div[class*="st-key-form_complete_pt"] button[kind="secondaryFormSubmit"],
        div[class*="st-key-form_complete_pt"] button[kind="secondary"],
        div[class*="st-key-form_pay_invoice"] button[kind="secondaryFormSubmit"],
        div[class*="st-key-form_pay_invoice"] button[kind="secondary"],
        div[class*="st-key-btn_pay_inv"] button,
        div[class*="st-key-btn_checkout"] button {
            background: linear-gradient(135deg, #06B6D4 0%, #0284C7 100%) !important;
            border: 1px solid rgba(56, 189, 248, 0.5) !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
            border-radius: 9px !important;
            box-shadow: 0 4px 16px rgba(6, 182, 212, 0.28) !important;
        }

        /* Secondary default buttons */
        button[kind="secondary"] {
            background: rgba(30, 41, 59, 0.65);
            border: 1px solid rgba(148, 163, 184, 0.22);
            color: #E2E8F0;
            border-radius: 9px;
            font-weight: 500;
        }
        button[kind="secondary"]:hover {
            border-color: #38BDF8;
            color: #FFFFFF;
            background: rgba(30, 41, 59, 0.95);
        }

        /* Metric cards (for Before/After & sub-metrics) */
        div[data-testid="stMetric"] {
            background: linear-gradient(180deg, rgba(22, 33, 56, 0.85) 0%, rgba(15, 23, 42, 0.92) 100%);
            border: 1px solid rgba(148, 163, 184, 0.15);
            padding: 0.78rem 0.95rem;
            border-radius: 11px;
        }
        div[data-testid="stMetricLabel"] {
            font-size: 0.78rem;
            color: #94A3B8;
        }
        div[data-testid="stMetricValue"] {
            font-size: 1.32rem;
            color: #F8FAFC;
            font-weight: 700;
        }

        /* Preset callout box (fallback on tabs without grid) */
        .preset-box {
            background: rgba(16, 185, 129, 0.08);
            border: 1px solid rgba(16, 185, 129, 0.25);
            border-left: 3px solid #10B981;
            color: #CBD5E1;
            padding: 0.7rem 1rem;
            border-radius: 10px;
            margin-bottom: 0.7rem;
            font-size: 0.86rem;
            line-height: 1.48;
        }

        /* Execution Performance Benchmark Card (Before vs After Index) */
        .perf-card {
            background: rgba(15, 23, 42, 0.88);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 12px;
            padding: 0.95rem 1.1rem;
            margin-top: 0.8rem;
        }
        .perf-title {
            font-size: 0.86rem;
            font-weight: 600;
            color: #E2E8F0;
            margin-bottom: 0.7rem;
        }
        .perf-row-top {
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 0.78rem;
            margin-bottom: 0.28rem;
        }
        .perf-bar-bg {
            width: 100%;
            height: 7px;
            background: rgba(148, 163, 184, 0.14);
            border-radius: 999px;
            overflow: hidden;
            margin-bottom: 0.75rem;
        }
        .perf-bar-red {
            height: 100%;
            border-radius: 999px;
            background: linear-gradient(90deg, #EF4444, #F97316);
        }
        .perf-bar-green {
            height: 100%;
            border-radius: 999px;
            background: linear-gradient(90deg, #10B981, #34D399);
            box-shadow: 0 0 10px rgba(16, 185, 129, 0.55);
        }
        .sql-footer {
            margin-top: 0.55rem;
            padding: 0.55rem 0.75rem;
            background: rgba(9, 14, 26, 0.85);
            border: 1px solid rgba(148, 163, 184, 0.14);
            border-radius: 8px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.75rem;
            color: #94A3B8;
            overflow-x: auto;
            white-space: nowrap;
        }

        /* Telemetry status pills */
        .telemetry-header {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 0.45rem;
            margin: 0.35rem 0 0.55rem 0;
        }
        .pill {
            display: inline-flex;
            align-items: center;
            gap: 0.35rem;
            padding: 0.22rem 0.65rem;
            border-radius: 999px;
            font-weight: 600;
            font-size: 0.78rem;
            line-height: 1.2;
        }
        .pill-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            display: inline-block;
        }
        .badge-ok {
            background: rgba(16, 185, 129, 0.14);
            color: #34D399;
            border: 1px solid rgba(16, 185, 129, 0.35);
        }
        .badge-ok .pill-dot { background: #10B981; }
        .badge-err {
            background: rgba(239, 68, 68, 0.15);
            color: #FCA5A5;
            border: 1px solid rgba(239, 68, 68, 0.35);
        }
        .badge-err .pill-dot { background: #EF4444; }
        .badge-sla-pass {
            background: rgba(6, 182, 212, 0.14);
            color: #38BDF8;
            border: 1px solid rgba(56, 189, 248, 0.32);
        }
        .badge-sla-warn {
            background: rgba(245, 158, 11, 0.15);
            color: #FBBF24;
            border: 1px solid rgba(251, 191, 36, 0.32);
        }
        .badge-sp {
            background: rgba(30, 41, 59, 0.85);
            color: #CBD5E1;
            font-family: 'JetBrains Mono', monospace;
            font-weight: 500;
            border: 1px solid rgba(148, 163, 184, 0.24);
        }

        /* Result panel header bar with close button */
        .res-panel-title {
            font-size: 0.92rem;
            font-weight: 700;
            color: #F1F5F9;
            padding-top: 0.35rem;
        }
        div[class*="st-key-close_res_"] button {
            background: rgba(30, 41, 59, 0.75) !important;
            border: 1px solid rgba(148, 163, 184, 0.25) !important;
            color: #94A3B8 !important;
            border-radius: 8px !important;
            padding: 0.22rem 0.55rem !important;
            font-size: 0.8rem !important;
            min-height: 2rem !important;
        }
        div[class*="st-key-close_res_"] button:hover {
            background: rgba(239, 68, 68, 0.18) !important;
            border-color: rgba(248, 113, 113, 0.5) !important;
            color: #FCA5A5 !important;
        }

        /* Expander & Dataframe dark polish */
        div[data-testid="stExpander"] {
            background: rgba(15, 23, 42, 0.65);
            border: 1px solid rgba(148, 163, 184, 0.15);
            border-radius: 10px;
        }
        hr {
            border-color: rgba(148, 163, 184, 0.14) !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Formatting & Altair Dark Helper
# ---------------------------------------------------------------------------
def fmt_vnd(amount: Any) -> str:
    """Format a number as Vietnamese Dong string."""
    if amount is None:
        return "0 đ"
    try:
        val = float(amount) if isinstance(amount, Decimal) else float(amount)
        if pd.isna(val):
            return "0 đ"
        return f"{val:,.0f} đ"
    except Exception:
        return str(amount)


format_vnd = fmt_vnd


def style_dark_chart(chart: alt.Chart) -> alt.Chart:
    """Apply clean dark-navy transparent styling to any Altair chart."""
    return (
        chart.configure(background="transparent")
        .configure_view(strokeWidth=0, fill="transparent")
        .configure_axis(
            labelColor="#94A3B8",
            titleColor="#CBD5E1",
            gridColor="rgba(148, 163, 184, 0.12)",
            domainColor="rgba(148, 163, 184, 0.22)",
            tickColor="rgba(148, 163, 184, 0.22)",
            labelFont="Inter",
            titleFont="Inter",
            labelFontSize=11,
            titleFontSize=12,
        )
        .configure_legend(
            labelColor="#CBD5E1",
            titleColor="#E2E8F0",
            labelFont="Inter",
            titleFont="Inter",
        )
    )


def _fmt_value(val: Any, fmt: str) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "—"
    if fmt == "vnd":
        return fmt_vnd(val)
    if fmt == "int":
        try:
            return f"{int(round(float(val))):,}"
        except Exception:
            return str(val)
    if fmt == "float":
        try:
            return f"{float(val):,.2f}"
        except Exception:
            return str(val)
    return str(val)


# ---------------------------------------------------------------------------
# Reusable Visual Components matching the Mockup
# ---------------------------------------------------------------------------
def render_page_topbar(title: str, tech_badge: str, db_name: str = "FitLifeHub") -> None:
    """Render the sleek top header bar with title, tech pill, and environment info."""
    now_str = datetime.datetime.now().strftime("%H:%M:%S")
    st.markdown(
        f"""
        <div class="topbar">
            <div class="topbar-left">
                <h1 class="topbar-title">{html.escape(title)}</h1>
                <span class="tech-pill">{html.escape(tech_badge)}</span>
            </div>
            <div class="topbar-right">
                <div class="env-meta">
                    <span class="env-chip">Demo Environment • {html.escape(db_name)}</span>
                    <div class="env-time">Last updated: {now_str}</div>
                </div>
                <div class="admin-badge">
                    <span class="admin-avatar">FL</span>
                    <span>Admin (CSC12002)</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _sparkline_svg(color: str, variant: str = "up") -> str:
    if variant == "wave":
        pts = "2,18 14,16 24,18 32,8 40,17 50,15 62,16"
    else:
        pts = "2,19 14,14 24,16 36,9 48,11 62,3"
    return (
        f'<svg width="64" height="22" viewBox="0 0 64 22" fill="none" xmlns="http://www.w3.org/2000/svg">'
        f'<polyline points="{pts}" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        f"</svg>"
    )


def _inspect_business_outcome(res: SpResult) -> tuple[str, float | None]:
    """Phân loại kết quả nghiệp vụ ('ok' | 'denied' | 'error') và trích xuất ThoiGianXuLyMs của SQL Server nếu có."""
    sql_ms: float | None = None
    if not res.ok:
        return "error", None
    if not res.df.empty:
        row = res.df.iloc[0].to_dict()
        raw_ms = row.get("ThoiGianXuLyMs")
        if raw_ms is not None and not (isinstance(raw_ms, float) and pd.isna(raw_ms)):
            try:
                sql_ms = float(raw_ms)
            except Exception:
                sql_ms = None
        status_txt = str(row.get("KetQuaXacThuc") or row.get("KetQua") or "").strip().lower()
        if "từ chối" in status_txt or "thất bại" in status_txt:
            return "denied", sql_ms
    return "ok", sql_ms


def render_hero_kpis(
    page_key: str,
    default_index: str,
    default_index_pill: str,
    default_index_sub: str,
    target_ms: float | None = None,
    default_rbtv_text: str = "Sẵn sàng kiểm thử",
    default_rbtv_pill: str = "SQL SERVER • READY",
) -> None:
    """Render the 4-card glassmorphic KPI strip at top of page, auto-updating from last SP execution."""
    last: SpResult | None = st.session_state.get("last_telemetry", {}).get(page_key)

    if last is not None:
        outcome, sql_ms = _inspect_business_outcome(last)
        ms_val = f"{last.elapsed_ms:.1f} ms"
        ms_sub = f"SQL Engine: {sql_ms:.2f} ms" if sql_ms is not None else "Latency (End-to-end)"

        if target_ms is not None:
            if last.elapsed_ms <= target_ms:
                ms_pill_cls = "pill-emerald"
                ms_pill_txt = f"< {target_ms:.0f}ms PASS"
            else:
                ms_pill_cls = "pill-amber"
                ms_pill_txt = f"Mục tiêu < {target_ms:.0f}ms"
        else:
            ms_pill_cls = "pill-emerald" if outcome == "ok" else ("pill-amber" if outcome == "denied" else "pill-rose")
            ms_pill_txt = "Completed" if outcome != "error" else "Rollback"

        lr_val = f"{last.total_logical_reads:,} pages" if last.total_logical_reads is not None else "—"
        lr_pill_txt = "Index Seek / IO" if (last.total_logical_reads or 0) < 500 else "STATISTICS IO"

        if outcome == "ok":
            rbtv_card_cls = "kpi-emerald"
            rbtv_val = "Hợp lệ • COMMIT"
            rbtv_pill_cls = "pill-emerald"
            rbtv_pill_txt = f"{last.sp_name.replace('dbo.', '')} • OK"
        elif outcome == "denied":
            rbtv_card_cls = "kpi-amber"
            rbtv_val = "Từ chối • Ghi log"
            rbtv_pill_cls = "pill-amber"
            rbtv_pill_txt = "GATE_DENIED • RBTV26"
        else:
            rbtv_card_cls = "kpi-rose"
            rbtv_val = "Bị chặn • ROLLBACK"
            rbtv_pill_cls = "pill-rose"
            rbtv_pill_txt = "RBTV VIOLATION"
    else:
        ms_val = "—"
        ms_sub = "Latency (End-to-end)"
        ms_pill_cls = "pill-emerald"
        ms_pill_txt = f"SLA < {target_ms:.0f}ms" if target_ms else "Chờ thực thi"
        lr_val = "—"
        lr_pill_txt = "STATISTICS IO ON"
        rbtv_card_cls = "kpi-emerald"
        rbtv_val = default_rbtv_text
        rbtv_pill_cls = "pill-emerald"
        rbtv_pill_txt = default_rbtv_pill

    spark_em = _sparkline_svg("#34D399", "up")
    spark_cy = _sparkline_svg("#38BDF8", "wave")

    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="kpi-card kpi-emerald">
                <div class="kpi-label">Thời gian thực thi</div>
                <div class="kpi-value">{html.escape(ms_val)}</div>
                <div class="kpi-bottom">
                    <div>
                        <span class="kpi-pill {ms_pill_cls}">{html.escape(ms_pill_txt)}</span>
                        <div class="kpi-sub">{html.escape(ms_sub)}</div>
                    </div>
                    {spark_em}
                </div>
            </div>
            <div class="kpi-card kpi-cyan">
                <div class="kpi-label">Logical Reads</div>
                <div class="kpi-value">{html.escape(lr_val)}</div>
                <div class="kpi-bottom">
                    <div>
                        <span class="kpi-pill pill-cyan">{html.escape(lr_pill_txt)}</span>
                        <div class="kpi-sub">STATISTICS IO</div>
                    </div>
                    {spark_cy}
                </div>
            </div>
            <div class="kpi-card kpi-violet">
                <div class="kpi-label">Kỹ thuật / Index áp dụng</div>
                <div class="kpi-value-sm" title="{html.escape(default_index)}">{html.escape(default_index)}</div>
                <div class="kpi-bottom">
                    <div>
                        <span class="kpi-pill pill-violet">{html.escape(default_index_pill)}</span>
                        <div class="kpi-sub">{html.escape(default_index_sub)}</div>
                    </div>
                </div>
            </div>
            <div class="kpi-card {rbtv_card_cls}">
                <div class="kpi-label">Trạng thái RBTV</div>
                <div class="kpi-value" style="font-size:1.25rem;">{html.escape(rbtv_val)}</div>
                <div class="kpi-bottom">
                    <div>
                        <span class="kpi-pill {rbtv_pill_cls}">{html.escape(rbtv_pill_txt)}</span>
                        <div class="kpi-sub">Ràng buộc toàn vẹn</div>
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def record_telemetry(page_key: str, res: SpResult) -> None:
    """Save latest SP execution result for top Hero KPI strip."""
    store = st.session_state.setdefault("last_telemetry", {})
    store[page_key] = res


def save_action_result(slot_key: str, payload: dict[str, Any], rerun: bool = True) -> None:
    """Lưu kết quả thao tác vào session_state để hiển thị bền vững kèm nút đóng (✕), đồng thời rerun làm mới dropdown/bảng."""
    results = st.session_state.setdefault("action_results", {})
    results[slot_key] = payload

    # Cập nhật luôn Hero KPI của trang hiện tại trước khi rerun
    active_page = st.session_state.get("active_page")
    res_obj = payload.get("res")
    if active_page and isinstance(res_obj, SpResult):
        record_telemetry(active_page, res_obj)

    if rerun:
        st.rerun()


def get_action_result(slot_key: str) -> dict[str, Any] | None:
    """Lấy kết quả đã lưu của một khối chức năng (nếu chưa bị bấm nút đóng ✕)."""
    return st.session_state.get("action_results", {}).get(slot_key)


def clear_action_result(slot_key: str) -> None:
    """Xóa kết quả khỏi session_state khi người dùng bấm dấu ✕."""
    results = st.session_state.get("action_results")
    if isinstance(results, dict):
        results.pop(slot_key, None)


def render_result_header(slot_key: str, title: str) -> bool:
    """Hiển thị thanh tiêu đề kết quả kèm nút ✕ gọn ở góc phải để tắt khung kết quả."""
    c_title, c_close = st.columns([9, 1])
    with c_title:
        st.markdown(f'<div class="res-panel-title">{html.escape(title)}</div>', unsafe_allow_html=True)
    with c_close:
        if st.button("", icon=":material/close:", key=f"close_res_{slot_key}", help="Đóng kết quả"):
            clear_action_result(slot_key)
            st.rerun()
            return True
    return False


def render_card_header(title: str, sp_name: str, accent: str = "emerald") -> None:
    """Render glass card top header bar docked directly above an st.form."""
    st.markdown(
        f"""
        <div class="card-header card-{accent}">
            <span class="card-title">{html.escape(title)}</span>
            <span class="sp-chip">{html.escape(sp_name)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_perf_comparison_card(
    before_label: str,
    before_val: float,
    after_label: str,
    after_val: float,
    unit: str = "ms",
    badge_text: str | None = None,
) -> None:
    """Render the sleek Before vs After optimization comparison bar card from the mockup."""
    pct_after = max(4.0, min(100.0, (after_val / before_val) * 100.0)) if before_val > 0 else 10.0
    faster_pct = max(0.0, (1.0 - (after_val / before_val)) * 100.0) if before_val > 0 else 0.0
    badge = badge_text or f"{faster_pct:.1f}% Faster • Index Seek"
    fmt_b = f"{before_val:,.1f} {unit}" if unit == "ms" else f"{int(before_val):,} {unit}"
    fmt_a = f"{after_val:,.1f} {unit}" if unit == "ms" else f"{int(after_val):,} {unit}"

    st.markdown(
        f"""
        <div class="perf-card">
            <div class="perf-title">Hiệu năng truy vấn (Before vs After Optimization)</div>
            <div class="perf-row-top">
                <span style="color:#94A3B8;">{html.escape(before_label)}: <strong style="color:#F87171;">{fmt_b}</strong></span>
                <span style="color:#64748B;font-family:'JetBrains Mono',monospace;">{fmt_b}</span>
            </div>
            <div class="perf-bar-bg">
                <div class="perf-bar-red" style="width:96%;"></div>
            </div>
            <div class="perf-row-top">
                <span style="color:#94A3B8;">{html.escape(after_label)}: <strong style="color:#34D399;">{fmt_a}</strong></span>
                <span class="kpi-pill pill-emerald">{html.escape(badge)}</span>
            </div>
            <div class="perf-bar-bg" style="margin-bottom:0;">
                <div class="perf-bar-green" style="width:{pct_after:.1f}%;"></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_telemetry(
    res: SpResult,
    target_ms: float | None = None,
    title: str | None = None,
    rbtv_hint: str | None = None,
    compact: bool = False,
    update_hero: bool = True,
) -> None:
    """Render SP execution telemetry: status, latency, Logical Reads, error msg & SQL/IO details."""
    active_page = st.session_state.get("active_page")
    if update_hero and active_page:
        record_telemetry(active_page, res)

    outcome, sql_ms = _inspect_business_outcome(res)

    if title:
        st.markdown(f"**{title}**")

    badges: list[str] = []
    if outcome == "ok":
        badges.append('<span class="pill badge-ok"><span class="pill-dot"></span>COMMIT / Thành công</span>')
    elif outcome == "denied":
        badges.append('<span class="pill badge-sla-warn"><span class="pill-dot" style="background:#F59E0B;"></span>Từ chối • Đã ghi log (RBTV26)</span>')
    else:
        badges.append('<span class="pill badge-err"><span class="pill-dot"></span>Bị chặn / ROLLBACK</span>')

    badges.append(f'<span class="pill badge-sp">{html.escape(res.sp_name)}</span>')

    if sql_ms is not None:
        badges.append(f'<span class="pill badge-sla-pass">SQL Engine: {sql_ms:.2f} ms</span>')

    if target_ms is not None and res.ok:
        if res.elapsed_ms <= target_ms:
            badges.append(
                f'<span class="pill badge-sla-pass">End-to-end: {res.elapsed_ms:.1f} ms (&lt; {target_ms:.0f} ms)</span>'
            )
        else:
            badges.append(
                f'<span class="pill badge-sla-warn">End-to-end: {res.elapsed_ms:.1f} ms (Mục tiêu &lt; {target_ms:.0f} ms)</span>'
            )

    st.markdown(f'<div class="telemetry-header">{"".join(badges)}</div>', unsafe_allow_html=True)

    if not compact:
        c1, c2, c3 = st.columns(3)
        c1.metric("Thời gian phản hồi", f"{res.elapsed_ms:.2f} ms")
        if res.total_logical_reads is not None:
            c2.metric("Tổng Logical Reads", f"{res.total_logical_reads:,} trang")
        else:
            c2.metric("Logical Reads", "Đang tắt đo IO" if res.ok else "—")

        rows_total = sum(len(df) for df in res.dataframes) if res.dataframes else 0
        c3.metric("Dòng kết quả trả về", f"{rows_total:,}")

    if not res.ok:
        st.error(f"**Thông báo từ SQL Server:** {res.error_msg}")
        if rbtv_hint:
            st.caption(f"Gợi ý kiểm chứng: {rbtv_hint}")

    st.markdown(f'<div class="sql-footer">{html.escape(res.sql_preview)}</div>', unsafe_allow_html=True)

    with st.expander("Chi tiết STATISTICS IO từng bảng", expanded=False):
        if res.io_stats:
            io_df = pd.DataFrame(res.io_stats)
            st.dataframe(io_df, use_container_width=True, hide_index=True)
        elif res.total_logical_reads is not None:
            st.caption("Không phát sinh trang đọc dữ liệu (hoặc giao dịch dừng ở bước kiểm tra tham số).")
        else:
            st.caption("Bật tùy chọn 'STATISTICS IO' ở góc dưới thanh bên trái để xem số trang đọc.")


def render_before_after_metrics(
    title: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    specs: list[tuple[str, str, str]],
) -> None:
    """Display Before -> After database state comparison cards."""
    if not before and not after:
        return

    b = before or {}
    a = after or {}
    st.markdown(f"**{title}**")
    cols = st.columns(len(specs))
    for col, (key, label, fmt) in zip(cols, specs):
        b_val = b.get(key)
        a_val = a.get(key)
        a_str = _fmt_value(a_val, fmt)
        b_str = _fmt_value(b_val, fmt)

        delta_str: str | None = None
        if fmt in ("int", "vnd", "float"):
            try:
                bf = float(b_val) if b_val is not None else 0.0
                af = float(a_val) if a_val is not None else 0.0
                diff = af - bf
                if abs(diff) > 1e-9:
                    sign = "+" if diff > 0 else ""
                    if fmt == "vnd":
                        delta_str = f"{sign}{diff:,.0f} đ"
                    elif fmt == "int":
                        delta_str = f"{sign}{int(round(diff)):,}"
                    else:
                        delta_str = f"{sign}{diff:,.2f}"
                else:
                    delta_str = "Không đổi"
            except Exception:
                delta_str = None
        else:
            delta_str = f"Trước: {b_str}" if b_str != a_str else "Không đổi"

        col.metric(
            label=label,
            value=a_str,
            delta=delta_str,
            delta_color="off" if delta_str == "Không đổi" else "normal",
        )
