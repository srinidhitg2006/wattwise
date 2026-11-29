"""Page 4: Appliance Control — Requested vs Confirmed State & Manual Override Priority."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.api_client import WattWiseAPIClient
from frontend.styles import fmt_timestamp, metric_card, render_source_banner, status_badge


def render(client: WattWiseAPIClient, source_filter: str = "auto") -> None:
    st.markdown("## 🎛️ Appliance Control & Manual Override")

    latest, err = client.get_latest(source=source_filter)
    ctrl, c_err = client.get_control_status()
    if err or c_err:
        st.error(err or c_err)
        return

    render_source_banner(latest)
    req = ctrl.get("requested", {})
    conf = ctrl.get("confirmed", {})

    st.info(
        "**Priority Rule:** Switching an appliance to **Manual Mode** immediately overrides automatic "
        "occupancy/temperature rules. **Requested Commands** (sent to ESP32) are displayed separately from "
        "**Confirmed Actual States** (reported back by ESP32 telemetry)."
    )

    # Side-by-side LED and Fan Control Panels
    led_col, fan_col = st.columns(2)

    with led_col:
        st.markdown('<div class="ww-section-title">💡 12V LED Strip Control</div>', unsafe_allow_html=True)
        led_mode_curr = req.get("led_mode", "auto")
        led_req_on = bool(req.get("led_on", False))
        led_req_b = int(req.get("led_brightness", 0))

        led_conf_on = conf.get("led_on")
        led_conf_b = conf.get("led_brightness")

        # Separate Display: Requested vs Confirmed
        sc1, sc2 = st.columns(2)
        with sc1:
            metric_card(
                "Requested Command",
                f"{'ON' if led_req_on else 'OFF'} ({led_req_b}%)",
                f"Mode: {led_mode_curr.upper()}",
                accent="blue",
                badge_text="REQUESTED",
                badge_color="blue",
            )
        with sc2:
            conf_txt = (
                f"{'ON' if led_conf_on else 'OFF'} ({led_conf_b}%)"
                if led_conf_on is not None
                else "Awaiting ESP32 Ack"
            )
            in_sync = (
                led_conf_on is not None
                and led_conf_on == led_req_on
                and led_conf_b == led_req_b
            )
            metric_card(
                "Confirmed Actual State",
                conf_txt,
                f"Confirmed at: {fmt_timestamp(conf.get('confirmed_at'))}",
                accent="green" if in_sync else "amber",
                badge_text="IN SYNC" if in_sync else "PENDING",
                badge_color="green" if in_sync else "amber",
            )

        with st.form("led_control_form"):
            new_led_mode = st.radio(
                "LED Control Mode",
                options=["auto", "manual"],
                index=0 if led_mode_curr == "auto" else 1,
                horizontal=True,
                format_func=lambda m: "Automatic (Occupancy)" if m == "auto" else "Manual Override",
            )
            new_led_on = st.toggle("LED Power ON/OFF (Manual)", value=led_req_on)
            new_led_b = st.slider("LED Brightness (0–100%)", min_value=0, max_value=100, value=led_req_b)
            apply_led = st.form_submit_button("Apply LED Command", type="primary")
            if apply_led:
                payload = {"source": "user", "led_mode": new_led_mode}
                if new_led_mode == "manual":
                    payload["led_on"] = bool(new_led_on)
                    payload["led_brightness"] = int(new_led_b) if new_led_on else 0
                _, p_err = client.post_control(payload)
                if p_err:
                    st.error(p_err)
                else:
                    st.success(f"LED command queued ({new_led_mode.upper()} mode).")
                    st.rerun()

    with fan_col:
        st.markdown('<div class="ww-section-title">🌀 12V PWM Fan Control</div>', unsafe_allow_html=True)
        fan_mode_curr = req.get("fan_mode", "auto")
        fan_req_on = bool(req.get("fan_on", False))
        fan_req_s = int(req.get("fan_speed", 0))

        fan_conf_on = conf.get("fan_on")
        fan_conf_s = conf.get("fan_speed")

        fc1, fc2 = st.columns(2)
        with fc1:
            metric_card(
                "Requested Command",
                f"{'ON' if fan_req_on else 'OFF'} ({fan_req_s}%)",
                f"Mode: {fan_mode_curr.upper()}",
                accent="blue",
                badge_text="REQUESTED",
                badge_color="blue",
            )
        with fc2:
            conf_ftxt = (
                f"{'ON' if fan_conf_on else 'OFF'} ({fan_conf_s}%)"
                if fan_conf_on is not None
                else "Awaiting ESP32 Ack"
            )
            f_sync = (
                fan_conf_on is not None
                and fan_conf_on == fan_req_on
                and fan_conf_s == fan_req_s
            )
            metric_card(
                "Confirmed Actual State",
                conf_ftxt,
                f"Confirmed at: {fmt_timestamp(conf.get('confirmed_at'))}",
                accent="green" if f_sync else "amber",
                badge_text="IN SYNC" if f_sync else "PENDING",
                badge_color="green" if f_sync else "amber",
            )

        with st.form("fan_control_form"):
            new_fan_mode = st.radio(
                "Fan Control Mode",
                options=["auto", "manual"],
                index=0 if fan_mode_curr == "auto" else 1,
                horizontal=True,
                format_func=lambda m: "Automatic (Temperature)" if m == "auto" else "Manual Override",
            )
            new_fan_on = st.toggle("Fan Power ON/OFF (Manual)", value=fan_req_on)
            new_fan_s = st.slider("Fan Speed PWM (0–100%)", min_value=0, max_value=100, value=fan_req_s)
            apply_fan = st.form_submit_button("Apply Fan Command", type="primary")
            if apply_fan:
                payload = {"source": "user", "fan_mode": new_fan_mode}
                if new_fan_mode == "manual":
                    payload["fan_on"] = bool(new_fan_on)
                    payload["fan_speed"] = int(new_fan_s) if new_fan_on else 0
                _, p_err = client.post_control(payload)
                if p_err:
                    st.error(p_err)
                else:
                    st.success(f"Fan command queued ({new_fan_mode.upper()} mode).")
                    st.rerun()

    # Control Event Audit Trail
    st.markdown('<div class="ww-section-title">📜 Recent Control Events Log</div>', unsafe_allow_html=True)
    ev_data, _ = client.get_control_events(limit=25)
    events = (ev_data or {}).get("events", [])
    if events:
        edf = pd.DataFrame(events)[
            ["timestamp", "source", "appliance", "action", "requested_on", "requested_value", "mode", "notes"]
        ]
        st.dataframe(edf, use_container_width=True, hide_index=True)
    else:
        st.caption("No control events logged yet.")
