"""Page 8: System and Sensor Health — Full hardware/software stack diagnostics."""

from __future__ import annotations

import streamlit as st

from frontend.api_client import WattWiseAPIClient
from frontend.styles import fmt_timestamp, metric_card, status_badge


def render(client: WattWiseAPIClient, source_filter: str = "auto") -> None:
    st.markdown("## 🩺 System & Sensor Health")

    health, err = client.get_health()
    net_info, _ = client.get_network_info()

    if err:
        st.error(err)
        return

    comps = health.get("components", {})

    ordered = [
        ("esp32", "ESP32 DevKit V1", "Main Wi-Fi Microcontroller"),
        ("ina219_led", "INA219 #1 (LED)", "12V LED Voltage/Current/Power (0x40)"),
        ("ina219_fan", "INA219 #2 (Fan)", "12V Fan Voltage/Current/Power (0x41)"),
        ("ld2410c", "HLK-LD2410C", "24GHz mmWave Human Presence Radar"),
        ("dht22", "DHT22 / AM2302", "Room Temperature & Humidity"),
        ("wifi", "Wi-Fi Link", "ESP32 ↔ Laptop LAN Connection"),
        ("fastapi", "FastAPI Backend", "REST API & Validation Server"),
        ("sqlite", "SQLite Database", "Persistent Historical Storage"),
        ("ai_model", "AI Models (Joblib)", "Random Forest + Isolation Forest"),
    ]

    # Grid of 3x3 health cards
    for row_start in range(0, len(ordered), 3):
        cols = st.columns(3)
        for offset in range(3):
            key, title, desc = ordered[row_start + offset]
            info = comps.get(key, {})
            status = str(info.get("status", "UNKNOWN")).upper()

            if status in ("OK", "TRAINED"):
                accent, badge_col = "green", "green"
            elif status in ("NOT_TRAINED", "MISSING"):
                accent, badge_col = "amber", "amber"
            else:
                accent, badge_col = "red", "red"

            last_ok = fmt_timestamp(info.get("last_successful_reading"))
            extra = ""
            if key == "wifi":
                rssi = info.get("rssi_dbm")
                extra = f" | RSSI: {rssi} dBm" if rssi is not None else ""
            elif key == "sqlite":
                extra = f" | Rows: {info.get('total_records', 0)}"
            elif key == "ai_model":
                extra = f" | Records: {info.get('training_records', 0)}"
            elif key == "esp32":
                extra = f" | HW Online: {info.get('hardware_connected', False)}"

            err_msg = info.get("error")
            sub_line = f"{desc}{extra}<br>Last good reading: <code>{last_ok}</code>"
            if err_msg:
                sub_line += f"<br><span style='color:#FCA5A5;'>Issue: {err_msg}</span>"

            with cols[offset]:
                metric_card(
                    title,
                    status,
                    sub_line,
                    accent=accent,
                    badge_text=status,
                    badge_color=badge_col,
                )

    # LAN Configuration Box for ESP32 (explicitly avoiding localhost)
    if net_info:
        st.markdown('<div class="ww-section-title">🌐 ESP32 Wi-Fi Endpoint Configuration (LAN IP)</div>', unsafe_allow_html=True)
        lan_ip = net_info.get("lan_ip")
        post_url = net_info.get("esp32_post_url")
        ctrl_url = net_info.get("esp32_control_url")
        st.info(
            f"**Use your laptop's LAN IP (never `localhost`) in `esp32_firmware/wattwise_esp32/config.h`:**\n\n"
            f"- Detected Laptop LAN IP: `{lan_ip}`\n"
            f"- Telemetry POST URL: `{post_url}`\n"
            f"- Control Poll GET URL: `{ctrl_url}`"
        )
