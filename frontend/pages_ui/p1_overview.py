"""Page 1: Overview — Live summary KPIs, power trends, daily energy, and latest alerts."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.api_client import WattWiseAPIClient
from frontend.charts import (
    appliance_comparison_chart,
    live_power_chart,
    period_energy_bar_chart,
)
from frontend.styles import (
    fmt_num,
    fmt_timestamp,
    metric_card,
    render_source_banner,
    status_badge,
)


def render(client: WattWiseAPIClient, source_filter: str = "auto") -> None:
    st.markdown("## 📊 WattWise Overview")

    latest, err = client.get_latest(source=source_filter)
    if err:
        st.error(err)
        return

    render_source_banner(latest)
    reading = latest.get("reading")
    esp_connected = bool(latest.get("esp32_connected"))
    is_demo = bool(latest.get("is_demo"))

    if not reading:
        st.info("No telemetry readings available yet. Connect your ESP32 over Wi-Fi or start Demo Mode in the sidebar.")
        return

    led_p = reading.get("led_power")
    fan_p = reading.get("fan_power")
    if led_p is None and fan_p is None:
        total_p_str = "N/A (Missing)"
    else:
        total_p_val = (float(led_p) if led_p is not None else 0.0) + (
            float(fan_p) if fan_p is not None else 0.0
        )
        total_p_str = f"{total_p_val:.2f} W"

    led_wh = reading.get("led_energy_wh")
    fan_wh = reading.get("fan_energy_wh")
    if led_wh is None and fan_wh is None:
        total_wh_str = "N/A"
    else:
        tot_wh = (float(led_wh) if led_wh is not None else 0.0) + (
            float(fan_wh) if fan_wh is not None else 0.0
        )
        total_wh_str = f"{tot_wh:.3f} Wh ({tot_wh / 1000:.4f} kWh)"

    # Row 1: Core Power & Energy KPIs
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        metric_card(
            "Total Live Power",
            total_p_str,
            f"Last reading: {fmt_timestamp(reading.get('timestamp'))}",
            accent="blue",
            badge_text="DEMO" if is_demo else "LIVE",
            badge_color="amber" if is_demo else "green",
        )
    with c2:
        metric_card(
            "Total Energy Consumed",
            total_wh_str,
            "Persistent cumulative SQLite energy",
            accent="blue",
        )
    with c3:
        led_on = reading.get("led_on")
        metric_card(
            "LED Power & Energy",
            fmt_num(led_p, "W", 2),
            f"Energy: {fmt_num(led_wh, 'Wh', 3)} | Brightness: {reading.get('led_brightness', 'N/A')}%",
            accent="blue",
            badge_text=("ON" if led_on else "OFF") if led_on is not None else "N/A",
            badge_color="green" if led_on else "amber",
        )
    with c4:
        fan_on = reading.get("fan_on")
        metric_card(
            "Fan Power & Energy",
            fmt_num(fan_p, "W", 2),
            f"Energy: {fmt_num(fan_wh, 'Wh', 3)} | PWM: {reading.get('fan_speed_cmd', 'N/A')}%",
            accent="green",
            badge_text=("ON" if fan_on else "OFF") if fan_on is not None else "N/A",
            badge_color="green" if fan_on else "amber",
        )

    # Row 2: Environment, Occupancy & ESP32 Connection Status
    c5, c6, c7, c8 = st.columns(4)
    occ = reading.get("occupancy")
    moving = reading.get("moving_target")
    stationary = reading.get("stationary_target")
    if occ is None:
        occ_str = "N/A (Missing)"
        occ_badge, occ_col = "ERROR", "red"
        occ_sub = "LD2410C data missing"
    elif occ:
        occ_str = "Occupied"
        occ_badge, occ_col = "PRESENT", "green"
        if stationary and not moving:
            occ_sub = "Stationary target detected (sitting still)"
        elif moving:
            occ_sub = "Moving target detected"
        else:
            occ_sub = "Presence active"
    else:
        occ_str = "Unoccupied"
        occ_badge, occ_col = "EMPTY", "blue"
        occ_sub = "No human target in zone"

    with c5:
        metric_card("Room Occupancy", occ_str, occ_sub, accent=occ_col, badge_text=occ_badge, badge_color=occ_col)
    with c6:
        metric_card(
            "Room Temperature",
            fmt_num(reading.get("temperature"), "°C", 1),
            "DHT22 / AM2302 Sensor",
            accent="blue",
        )
    with c7:
        metric_card(
            "Room Humidity",
            fmt_num(reading.get("humidity"), "%", 1),
            "Relative Humidity",
            accent="blue",
        )
    with c8:
        if esp_connected:
            hw_age = latest.get("hardware_last_seen_sec")
            metric_card(
                "ESP32 Connection",
                "Online",
                f"Wi-Fi RSSI: {reading.get('wifi_rssi', 'N/A')} dBm ({hw_age}s ago)",
                accent="green",
                badge_text="CONNECTED",
                badge_color="green",
            )
        else:
            metric_card(
                "ESP32 Connection",
                "Offline" if not is_demo else "Demo Sim",
                "Waiting for ESP32 Wi-Fi HTTP POST" if not is_demo else "Hardware disconnected; Demo active",
                accent="red" if not is_demo else "amber",
                badge_text="OFFLINE" if not is_demo else "DEMO",
                badge_color="red" if not is_demo else "amber",
            )

    # Charts Row
    history, h_err = client.get_history(period="1h", source=source_filter, limit=500)
    analytics, a_err = client.get_analytics(source=source_filter)

    hist_df = pd.DataFrame(history.get("readings", [])) if history and not h_err else pd.DataFrame()

    col_left, col_right = st.columns([2, 1])
    with col_left:
        st.plotly_chart(
            live_power_chart(hist_df, "Live Power Consumption (Last 1 Hour)"),
            use_container_width=True,
        )
    with col_right:
        summary = analytics.get("summary", {}) if analytics and not a_err else {}
        st.plotly_chart(
            appliance_comparison_chart(
                float(summary.get("led_energy_wh") or 0.0),
                float(summary.get("fan_energy_wh") or 0.0),
            ),
            use_container_width=True,
        )

    col_daily, col_alerts = st.columns([1.4, 1])
    with col_daily:
        daily_data = analytics.get("daily", []) if analytics and not a_err else []
        st.plotly_chart(
            period_energy_bar_chart(daily_data, "Daily Energy Consumption (Wh)", "Date"),
            use_container_width=True,
        )

    with col_alerts:
        st.markdown('<div class="ww-section-title">🚨 Latest Alerts</div>', unsafe_allow_html=True)
        alerts = latest.get("latest_alerts", [])
        if not alerts:
            st.markdown(
                f"{status_badge('ALL CLEAR', 'green')} No active anomalies or sensor faults.",
                unsafe_allow_html=True,
            )
        else:
            for al in alerts[:6]:
                sev = al.get("severity", "info")
                badge_col = "red" if sev == "critical" else ("amber" if sev == "warning" else "blue")
                ts_fmt = fmt_timestamp(al.get("timestamp"))
                st.markdown(
                    f"""
                    <div class="ww-card ww-card-accent-{badge_col}" style="padding:10px 14px; margin-bottom:8px;">
                        <div style="display:flex; justify-content:space-between;">
                            <strong>{al.get('title', 'Alert')}</strong>
                            {status_badge(sev.upper(), badge_col)}
                        </div>
                        <div class="ww-sub" style="margin-top:4px;">{al.get('reason', '')}</div>
                        <div class="ww-sub" style="font-size:0.72rem;">🕒 {ts_fmt}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
