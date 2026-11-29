"""WattWise — Main Streamlit Dashboard Entry Point."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is importable when launched via `streamlit run frontend/app.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from frontend.api_client import DEFAULT_API_URL, WattWiseAPIClient
from frontend.pages_ui import (
    p1_overview,
    p2_live_monitoring,
    p3_occupancy_automation,
    p4_appliance_control,
    p5_ai_intelligence,
    p6_energy_analytics,
    p7_reports,
    p8_system_health,
)
from frontend.styles import inject_theme_css

st.set_page_config(
    page_title="WattWise — Smart IoT Energy Dashboard",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_theme_css()

PAGES = {
    "📊 Overview": ("overview", p1_overview.render, True),
    "⚡ Live Energy Monitoring": ("live", p2_live_monitoring.render, True),
    "🛰️ Occupancy & Automation": ("occupancy", p3_occupancy_automation.render, True),
    "🎛️ Appliance Control": ("control", p4_appliance_control.render, False),
    "🧠 AI Energy Intelligence": ("ai", p5_ai_intelligence.render, False),
    "📊 Energy Analytics": ("analytics", p6_energy_analytics.render, False),
    "📄 Reports": ("reports", p7_reports.render, False),
    "🩺 System & Sensor Health": ("health", p8_system_health.render, True),
}


def main() -> None:
    with st.sidebar:
        st.markdown(
            """
            <div style="padding: 6px 0 12px 0;">
                <div style="font-size:1.45rem; font-weight:700; color:#F1F5F9;">⚡ WattWise</div>
                <div style="font-size:0.80rem; color:#94A3B8;">IoT Energy &amp; AI Management</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        selected_label = st.radio(
            "Navigation",
            options=list(PAGES.keys()),
            label_visibility="collapsed",
        )

        st.divider()
        api_url = st.text_input("FastAPI Backend URL", value=DEFAULT_API_URL)
        client = WattWiseAPIClient(base_url=api_url)

        source_mode = st.selectbox(
            "Data View Mode",
            options=["auto", "hardware", "demo"],
            index=0,
            format_func=lambda x: {
                "auto": "Auto (Hardware Priority)",
                "hardware": "Hardware Only (ESP32)",
                "demo": "Demo Mode Only",
            }[x],
        )

        auto_refresh = st.toggle("Live Auto-Refresh", value=True)
        refresh_sec = st.slider("Refresh Interval (sec)", min_value=2, max_value=5, value=3)

        st.divider()
        st.markdown("**🧪 Demo Mode Controls**")
        latest_peek, peek_err = client.get_latest(source="auto")
        demo_running = bool((latest_peek or {}).get("demo_running"))

        dcol1, dcol2 = st.columns(2)
        with dcol1:
            if not demo_running:
                if st.button("▶ Start Demo", use_container_width=True, disabled=bool(peek_err)):
                    client.start_demo()
                    st.rerun()
            else:
                if st.button("⏹ Stop Demo", use_container_width=True):
                    client.stop_demo()
                    st.rerun()
        with dcol2:
            if st.button("📥 Seed History", use_container_width=True, disabled=bool(peek_err)):
                with st.spinner("Seeding demo dataset..."):
                    res, s_err = client.seed_demo(120)
                if s_err:
                    st.error(s_err)
                else:
                    st.success(f"Seeded {res.get('seeded_records')} demo points")
                    st.rerun()

        if st.button("⚠️ Inject Demo Anomaly", use_container_width=True, disabled=bool(peek_err)):
            _, a_err = client.trigger_demo_anomaly()
            if a_err:
                st.error(a_err)
            else:
                st.toast("Injected simulated anomaly reading")

        net_info, _ = client.get_network_info()
        if net_info:
            st.divider()
            st.caption(
                f"ESP32 Wi-Fi Target (LAN):\n`{net_info.get('esp32_post_url')}`"
            )

    _key, render_fn, supports_live_fragment = PAGES[selected_label]

    if supports_live_fragment and auto_refresh:
        @st.fragment(run_every=refresh_sec)
        def _live_section() -> None:
            render_fn(client, source_mode)

        _live_section()
    else:
        if not supports_live_fragment:
            r_col1, r_col2 = st.columns([6, 1])
            with r_col2:
                if st.button("🔄 Refresh", use_container_width=True):
                    st.rerun()
        render_fn(client, source_mode)


if __name__ == "__main__":
    main()
