"""Dark navy styling, metric card components, and safe formatting helpers for WattWise."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

import streamlit as st

NAVY_BG = "#080F1E"
CARD_BG = "#111C33"
CARD_BORDER = "#1E2D4A"
TEXT_PRIMARY = "#F1F5F9"
TEXT_MUTED = "#94A3B8"
COLOR_GREEN = "#10B981"
COLOR_RED = "#EF4444"
COLOR_BLUE = "#38BDF8"
COLOR_AMBER = "#F59E0B"


def inject_theme_css() -> None:
    """Apply dark navy dashboard styling across all Streamlit pages."""
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        html, body, [class*="css"] {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            color: {TEXT_PRIMARY};
        }}

        .stApp {{
            background-color: {NAVY_BG};
        }}

        section[data-testid="stSidebar"] {{
            background-color: #0C1528;
            border-right: 1px solid {CARD_BORDER};
        }}

        .ww-card {{
            background: linear-gradient(145deg, #111C33 0%, #0E172B 100%);
            border: 1px solid {CARD_BORDER};
            border-radius: 12px;
            padding: 16px 18px;
            margin-bottom: 12px;
            box-shadow: 0 4px 14px rgba(0, 0, 0, 0.28);
        }}

        .ww-card-accent-green {{ border-left: 4px solid {COLOR_GREEN}; }}
        .ww-card-accent-red {{ border-left: 4px solid {COLOR_RED}; }}
        .ww-card-accent-blue {{ border-left: 4px solid {COLOR_BLUE}; }}
        .ww-card-accent-amber {{ border-left: 4px solid {COLOR_AMBER}; }}

        .ww-label {{
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: {TEXT_MUTED};
            margin-bottom: 6px;
        }}

        .ww-value {{
            font-size: 1.65rem;
            font-weight: 700;
            color: {TEXT_PRIMARY};
            line-height: 1.2;
        }}

        .ww-sub {{
            font-size: 0.80rem;
            color: {TEXT_MUTED};
            margin-top: 6px;
        }}

        .ww-badge {{
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 600;
            letter-spacing: 0.03em;
        }}
        .ww-badge-green {{
            background-color: rgba(16, 185, 129, 0.16);
            color: #34D399;
            border: 1px solid rgba(16, 185, 129, 0.4);
        }}
        .ww-badge-red {{
            background-color: rgba(239, 68, 68, 0.16);
            color: #F87171;
            border: 1px solid rgba(239, 68, 68, 0.4);
        }}
        .ww-badge-blue {{
            background-color: rgba(56, 189, 248, 0.16);
            color: #7DD3FC;
            border: 1px solid rgba(56, 189, 248, 0.4);
        }}
        .ww-badge-amber {{
            background-color: rgba(245, 158, 11, 0.16);
            color: #FBBF24;
            border: 1px solid rgba(245, 158, 11, 0.4);
        }}

        .ww-demo-banner {{
            background: rgba(245, 158, 11, 0.12);
            border: 1px solid rgba(245, 158, 11, 0.45);
            color: #FCD34D;
            padding: 10px 16px;
            border-radius: 10px;
            margin-bottom: 16px;
            font-size: 0.88rem;
            font-weight: 500;
        }}

        .ww-hw-banner {{
            background: rgba(16, 185, 129, 0.10);
            border: 1px solid rgba(16, 185, 129, 0.35);
            color: #6EE7B7;
            padding: 10px 16px;
            border-radius: 10px;
            margin-bottom: 16px;
            font-size: 0.88rem;
            font-weight: 500;
        }}

        .ww-section-title {{
            font-size: 1.08rem;
            font-weight: 600;
            color: {TEXT_PRIMARY};
            margin: 14px 0 8px 0;
            padding-bottom: 6px;
            border-bottom: 1px solid {CARD_BORDER};
        }}

        div[data-testid="stDataFrame"] {{
            border: 1px solid {CARD_BORDER};
            border-radius: 10px;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def metric_card(
    label: str,
    value: str,
    sub: str = "",
    accent: str = "blue",
    badge_text: str = "",
    badge_color: str = "blue",
) -> None:
    """Render a dark-navy KPI card with optional status badge."""
    badge_html = (
        f'<span class="ww-badge ww-badge-{badge_color}">{badge_text}</span>'
        if badge_text
        else ""
    )
    st.markdown(
        f"""
        <div class="ww-card ww-card-accent-{accent}">
            <div style="display:flex; justify-content:space-between; align-items:center;">
                <div class="ww-label">{label}</div>
                {badge_html}
            </div>
            <div class="ww-value">{value}</div>
            <div class="ww-sub">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def status_badge(text: str, color: str = "blue") -> str:
    """Return HTML badge string."""
    return f'<span class="ww-badge ww-badge-{color}">{text}</span>'


def fmt_num(value: Any, unit: str = "", decimals: int = 2, missing_label: str = "N/A (Missing)") -> str:
    """Format numeric value safely without ever converting missing (None) values to zero."""
    if value is None:
        return missing_label
    try:
        num = float(value)
        formatted = f"{num:.{decimals}f}"
        return f"{formatted} {unit}".strip()
    except (TypeError, ValueError):
        return missing_label


def fmt_timestamp(ts_iso: Optional[str]) -> str:
    """Format ISO-8601 timestamp into readable local time."""
    if not ts_iso:
        return "Never"
    try:
        dt = datetime.fromisoformat(str(ts_iso).replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return str(ts_iso)


def render_source_banner(latest_data: Optional[Dict[str, Any]]) -> None:
    """Clearly display whether live view is Hardware Connected or Demo Mode."""
    if not latest_data:
        return
    reading = latest_data.get("reading")
    is_demo = bool(latest_data.get("is_demo"))
    esp_conn = bool(latest_data.get("esp32_connected"))
    ts = fmt_timestamp(reading.get("timestamp") if reading else None)

    if esp_conn and not is_demo:
        st.markdown(
            f'<div class="ww-hw-banner">✅ <strong>LIVE HARDWARE MODE</strong> — '
            f'ESP32 DevKit V1 connected via Wi-Fi &bull; Last reading: <code>{ts}</code></div>',
            unsafe_allow_html=True,
        )
    elif is_demo:
        st.markdown(
            f'<div class="ww-demo-banner">🧪 <strong>DEMO / SIMULATION DATA</strong> — '
            f'Displaying clearly labeled simulated readings (real ESP32 sensor data automatically replaces demo values on connection) &bull; Last demo reading: <code>{ts}</code></div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<div class="ww-demo-banner">📡 <strong>WAITING FOR TELEMETRY</strong> — '
            'No recent ESP32 hardware readings received. Connect your ESP32 over Wi-Fi or start Demo Mode from the sidebar.</div>',
            unsafe_allow_html=True,
        )
