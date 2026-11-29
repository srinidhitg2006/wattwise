"""Page 2: Live Energy Monitoring — Detailed LED & Fan electrical metrics and selectable periods."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.api_client import WattWiseAPIClient
from frontend.charts import appliance_vip_chart, live_power_chart
from frontend.styles import fmt_num, fmt_timestamp, metric_card, render_source_banner


def render(client: WattWiseAPIClient, source_filter: str = "auto") -> None:
    st.markdown("## ⚡ Live Energy Monitoring")

    latest, err = client.get_latest(source=source_filter)
    if err:
        st.error(err)
        return
    render_source_banner(latest)
    reading = latest.get("reading")
    if not reading:
        st.info("No telemetry readings available yet.")
        return

    # Period selector
    period_col, _ = st.columns([1, 2])
    with period_col:
        period = st.selectbox(
            "Select Time Period",
            options=["15m", "1h", "6h", "24h", "7d", "all"],
            index=1,
            format_func=lambda x: {
                "15m": "Last 15 Minutes",
                "1h": "Last 1 Hour",
                "6h": "Last 6 Hours",
                "24h": "Last 24 Hours",
                "7d": "Last 7 Days",
                "all": "All Stored History",
            }[x],
        )

    # LED & Fan Metric Sections side-by-side
    led_col, fan_col = st.columns(2)

    with led_col:
        st.markdown('<div class="ww-section-title">💡 12V LED Strip (INA219 #1 — 0x40)</div>', unsafe_allow_html=True)
        led_on = reading.get("led_on")
        led_wh = reading.get("led_energy_wh")
        led_kwh_str = f"{float(led_wh) / 1000:.5f} kWh" if led_wh is not None else "N/A"
        r1a, r1b = st.columns(2)
        with r1a:
            metric_card(
                "LED Status & Brightness",
                "ON" if led_on else ("OFF" if led_on is not None else "N/A"),
                f"Brightness: {reading.get('led_brightness', 'N/A')}%",
                accent="blue",
                badge_text=("ACTIVE" if led_on else "OFF") if led_on is not None else "MISSING",
                badge_color="green" if led_on else "amber",
            )
            metric_card("LED Voltage", fmt_num(reading.get("led_voltage"), "V", 2), "Bus Voltage", accent="blue")
            metric_card("LED Power", fmt_num(reading.get("led_power"), "W", 3), "Instantaneous Load", accent="blue")
        with r1b:
            metric_card("LED Current", fmt_num(reading.get("led_current"), "A", 3), "Shunt Current", accent="blue")
            metric_card(
                "Cumulative LED Energy",
                fmt_num(led_wh, "Wh", 3),
                led_kwh_str,
                accent="blue",
            )
            metric_card("Last Reading", fmt_timestamp(reading.get("timestamp")), f"Device: {reading.get('device_id', 'esp32')}", accent="blue")

    with fan_col:
        st.markdown('<div class="ww-section-title">🌀 12V PWM Fan (INA219 #2 — 0x41)</div>', unsafe_allow_html=True)
        fan_on = reading.get("fan_on")
        fan_wh = reading.get("fan_energy_wh")
        fan_kwh_str = f"{float(fan_wh) / 1000:.5f} kWh" if fan_wh is not None else "N/A"
        r2a, r2b = st.columns(2)
        with r2a:
            metric_card(
                "Fan Status & Speed Cmd",
                "ON" if fan_on else ("OFF" if fan_on is not None else "N/A"),
                f"PWM Command: {reading.get('fan_speed_cmd', 'N/A')}%",
                accent="green",
                badge_text=("RUNNING" if fan_on else "OFF") if fan_on is not None else "MISSING",
                badge_color="green" if fan_on else "amber",
            )
            metric_card("Fan Voltage", fmt_num(reading.get("fan_voltage"), "V", 2), "Bus Voltage", accent="green")
            metric_card("Fan Power", fmt_num(reading.get("fan_power"), "W", 3), "Instantaneous Load", accent="green")
        with r2b:
            metric_card("Fan Current", fmt_num(reading.get("fan_current"), "A", 3), "Shunt Current", accent="green")
            metric_card(
                "Cumulative Fan Energy",
                fmt_num(fan_wh, "Wh", 3),
                fan_kwh_str,
                accent="green",
            )
            metric_card("Control Mode", f"LED: {reading.get('led_mode','?').upper()} | Fan: {reading.get('fan_mode','?').upper()}", "Confirmed ESP32 Telemetry", accent="green")

    # Live Interactive Graphs
    hist, h_err = client.get_history(period=period, source=source_filter, limit=2000)
    if h_err:
        st.warning(h_err)
        return

    df = pd.DataFrame(hist.get("readings", []))
    st.plotly_chart(live_power_chart(df, f"Combined Power Timeline ({period})"), use_container_width=True)

    g1, g2 = st.columns(2)
    with g1:
        st.plotly_chart(appliance_vip_chart(df, "led"), use_container_width=True)
    with g2:
        st.plotly_chart(appliance_vip_chart(df, "fan"), use_container_width=True)
