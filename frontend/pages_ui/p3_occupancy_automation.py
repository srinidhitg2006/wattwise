"""Page 3: Occupancy and Automation — HLK-LD2410C mmWave presence & deterministic rules."""

from __future__ import annotations

import streamlit as st

from frontend.api_client import WattWiseAPIClient
from frontend.styles import fmt_num, fmt_timestamp, metric_card, render_source_banner, status_badge


def render(client: WattWiseAPIClient, source_filter: str = "auto") -> None:
    st.markdown("## 🛰️ Occupancy & Deterministic Automation")

    latest, err = client.get_latest(source=source_filter)
    ctrl, c_err = client.get_control_status()
    health, _ = client.get_health()

    if err:
        st.error(err)
        return
    render_source_banner(latest)

    reading = latest.get("reading") or {}
    automation = (ctrl or {}).get("automation", {})
    requested = (ctrl or {}).get("requested", {})
    comps = (health or {}).get("components", {})
    ld_health = comps.get("ld2410c", {})
    dht_health = comps.get("dht22", {})

    occ = reading.get("occupancy")
    moving = reading.get("moving_target")
    stationary = reading.get("stationary_target")
    dist_cm = reading.get("detection_distance_cm")
    temp = reading.get("temperature")

    # Presence KPIs
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        occ_text = "Occupied" if occ else ("Unoccupied" if occ is not None else "N/A (Missing)")
        occ_col = "green" if occ else ("blue" if occ is not None else "red")
        metric_card(
            "Room Status",
            occ_text,
            f"Last presence: {fmt_timestamp(automation.get('last_presence_time'))}",
            accent=occ_col,
            badge_text="OCCUPIED" if occ else ("CLEAR" if occ is not None else "FAULT"),
            badge_color=occ_col,
        )
    with c2:
        mov_txt = "Detected" if moving else ("None" if moving is not None else "N/A")
        metric_card(
            "Moving Target (LD2410C)",
            mov_txt,
            "Macro movement channel",
            accent="blue" if moving else "blue",
            badge_text="ACTIVE" if moving else "IDLE",
            badge_color="green" if moving else "blue",
        )
    with c3:
        stat_txt = "Detected" if stationary else ("None" if stationary is not None else "N/A")
        metric_card(
            "Stationary Target (LD2410C)",
            stat_txt,
            "Micro-motion / sitting still detection",
            accent="green" if stationary else "blue",
            badge_text="SITTING STILL" if stationary else "IDLE",
            badge_color="green" if stationary else "blue",
        )
    with c4:
        dist_str = f"{dist_cm} cm" if dist_cm is not None and dist_cm > 0 else ("0 cm (No target)" if dist_cm == 0 else "N/A")
        metric_card(
            "Detection Distance",
            dist_str,
            f"LD2410C Sensor: {ld_health.get('status', 'UNKNOWN')}",
            accent="green" if ld_health.get("status") == "OK" else "red",
            badge_text=ld_health.get("status", "UNKNOWN"),
            badge_color="green" if ld_health.get("status") == "OK" else "red",
        )

    # Automation Status Row
    st.markdown('<div class="ww-section-title">⚙️ Deterministic Automation Status</div>', unsafe_allow_html=True)
    a1, a2, a3 = st.columns(3)
    with a1:
        led_mode = requested.get("led_mode", "auto").upper()
        metric_card(
            "Automatic Lighting Status",
            f"Mode: {led_mode}",
            (
                f"Active Brightness: {automation.get('auto_led_brightness', 80)}% | "
                f"Post-Delay Dim: {automation.get('dimmed_led_brightness', 0)}%"
            ),
            accent="blue" if led_mode == "AUTO" else "amber",
            badge_text="AUTO ACTIVE" if led_mode == "AUTO" else "MANUAL OVERRIDE",
            badge_color="green" if led_mode == "AUTO" else "amber",
        )
    with a2:
        fan_mode = requested.get("fan_mode", "auto").upper()
        t_low = automation.get("fan_temp_low_c", 25.0)
        t_high = automation.get("fan_temp_high_c", 33.0)
        metric_card(
            "Temperature-Based Fan Automation",
            f"Mode: {fan_mode}",
            f"Current Temp: {fmt_num(temp, '°C', 1)} | Ramp: {t_low:.1f}°C → {t_high:.1f}°C",
            accent="green" if fan_mode == "AUTO" else "amber",
            badge_text=f"DHT22: {dht_health.get('status', 'UNKNOWN')}",
            badge_color="green" if dht_health.get("status") == "OK" else "red",
        )
    with a3:
        metric_card(
            "Absence Hold Timer",
            f"{automation.get('absence_delay_sec', 30)} sec",
            "Maintains lighting during stationary presence; dims only after full absence delay.",
            accent="blue",
        )

    st.info(
        "**mmWave Stationary Hold Logic:** Unlike passive PIR sensors, the HLK-LD2410C 24GHz mmWave radar "
        "detects micro-movements (breathing/posture) while a person is sitting still. WattWise maintains LED "
        "lighting continuously during stationary detection and dims/turns off lighting only after the configured "
        "absence delay expires."
    )

    # Configurable Automation Parameters Form
    st.markdown('<div class="ww-section-title">🛠️ Configure Automation Parameters</div>', unsafe_allow_html=True)
    with st.form("automation_config_form"):
        fc1, fc2, fc3 = st.columns(3)
        with fc1:
            delay_val = st.number_input(
                "Absence Delay Before Dimming (seconds)",
                min_value=5,
                max_value=3600,
                value=int(automation.get("absence_delay_sec", 30)),
                step=5,
            )
            auto_b = st.slider(
                "Occupied LED Brightness (%)",
                min_value=10,
                max_value=100,
                value=int(automation.get("auto_led_brightness", 80)),
            )
        with fc2:
            dim_b = st.slider(
                "Post-Absence Dimmed Brightness (% — 0 = OFF)",
                min_value=0,
                max_value=50,
                value=int(automation.get("dimmed_led_brightness", 0)),
            )
            min_fan = st.slider(
                "Minimum Fan Start PWM (%)",
                min_value=10,
                max_value=80,
                value=int(automation.get("fan_min_speed_pct", 30)),
            )
        with fc3:
            t_low_in = st.number_input(
                "Fan Start Temperature (°C)",
                min_value=15.0,
                max_value=40.0,
                value=float(automation.get("fan_temp_low_c", 25.0)),
                step=0.5,
            )
            t_high_in = st.number_input(
                "Fan Max Speed Temperature (°C)",
                min_value=18.0,
                max_value=50.0,
                value=float(automation.get("fan_temp_high_c", 33.0)),
                step=0.5,
            )

        submitted = st.form_submit_button("Save Automation Settings", type="primary")
        if submitted:
            if t_high_in <= t_low_in:
                st.error("Fan Max Speed Temperature must be greater than Fan Start Temperature.")
            else:
                res, u_err = client.post_control(
                    {
                        "source": "user",
                        "absence_delay_sec": int(delay_val),
                        "auto_led_brightness": int(auto_b),
                        "dimmed_led_brightness": int(dim_b),
                        "fan_temp_low_c": float(t_low_in),
                        "fan_temp_high_c": float(t_high_in),
                        "fan_min_speed_pct": int(min_fan),
                    }
                )
                if u_err:
                    st.error(u_err)
                else:
                    st.success("Automation parameters updated and persisted to SQLite.")
                    st.rerun()
