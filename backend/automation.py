"""Deterministic rule-based automation engine for WattWise.

Kept strictly separate from AI/ML analysis as required.
Manual override always takes priority over automatic rules.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from backend.database import log_control_event


def _parse_iso(ts_str: Optional[str]) -> Optional[datetime]:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def evaluate_automation(
    conn: sqlite3.Connection,
    reading_ts: str,
    occupancy: Optional[bool],
    moving_target: Optional[bool],
    stationary_target: Optional[bool],
    temperature: Optional[float],
) -> Dict[str, Any]:
    """Evaluate deterministic lighting & fan automation rules and update control_state.

    - Lighting remains active when either moving OR stationary human presence is detected.
    - Lighting only dims/turns off after `absence_delay_sec` has elapsed with no presence.
    - Fan speed scales linearly between `fan_temp_low_c` and `fan_temp_high_c`.
    - Manual mode completely bypasses automation for that appliance.
    """
    row = conn.execute("SELECT * FROM control_state WHERE id = 1").fetchone()
    state = dict(row)

    now_dt = _parse_iso(reading_ts) or datetime.now(timezone.utc)
    presence_detected: Optional[bool] = None
    if occupancy is not None or moving_target is not None or stationary_target is not None:
        presence_detected = bool(occupancy) or bool(moving_target) or bool(stationary_target)

    last_presence_str: Optional[str] = state.get("last_presence_time")
    if presence_detected is True:
        last_presence_str = reading_ts
        conn.execute(
            "UPDATE control_state SET last_presence_time = ?, updated_at = ? WHERE id = 1",
            (last_presence_str, reading_ts),
        )

    last_presence_dt = _parse_iso(last_presence_str)
    absence_elapsed_sec: Optional[float] = None
    if last_presence_dt is not None:
        absence_elapsed_sec = max(0.0, (now_dt - last_presence_dt).total_seconds())

    new_led_on = bool(state["led_requested_on"])
    new_led_brightness = int(state["led_requested_brightness"])
    new_fan_on = bool(state["fan_requested_on"])
    new_fan_speed = int(state["fan_requested_speed"])

    led_reason = "Manual override active"
    fan_reason = "Manual override active"

    # --- 1. Deterministic Lighting Automation ---
    if state["led_mode"] == "auto":
        absence_delay = int(state["absence_delay_sec"])
        active_brightness = int(state["auto_led_brightness"])
        dim_brightness = int(state["dimmed_led_brightness"])

        if presence_detected is None:
            led_reason = "LD2410C data unavailable; holding last lighting state"
        elif presence_detected:
            new_led_on = active_brightness > 0
            new_led_brightness = active_brightness
            if stationary_target and not moving_target:
                led_reason = "Stationary occupant detected — maintaining full lighting"
            else:
                led_reason = "Human presence detected — maintaining lighting"
        else:
            if absence_elapsed_sec is not None and absence_elapsed_sec < absence_delay:
                new_led_on = active_brightness > 0
                new_led_brightness = active_brightness
                remaining = int(absence_delay - absence_elapsed_sec)
                led_reason = f"Absence grace period ({remaining}s remaining before dimming)"
            else:
                new_led_brightness = dim_brightness
                new_led_on = dim_brightness > 0
                led_reason = (
                    f"Unoccupied for >= {absence_delay}s — dimmed to {dim_brightness}%"
                    if dim_brightness > 0
                    else f"Unoccupied for >= {absence_delay}s — lights turned OFF"
                )

        if (
            new_led_on != bool(state["led_requested_on"])
            or new_led_brightness != int(state["led_requested_brightness"])
        ):
            conn.execute(
                """
                UPDATE control_state
                SET led_requested_on = ?, led_requested_brightness = ?, updated_at = ?
                WHERE id = 1
                """,
                (int(new_led_on), new_led_brightness, reading_ts),
            )
            log_control_event(
                conn=conn,
                timestamp=reading_ts,
                source="automation",
                appliance="led",
                action="auto_adjust",
                requested_on=new_led_on,
                requested_value=new_led_brightness,
                mode="auto",
                notes=led_reason,
            )

    # --- 2. Deterministic Temperature-Based Fan Automation ---
    if state["fan_mode"] == "auto":
        t_low = float(state["fan_temp_low_c"])
        t_high = float(state["fan_temp_high_c"])
        min_speed = int(state["fan_min_speed_pct"])

        if temperature is None:
            fan_reason = "DHT22 temperature unavailable; holding last fan state"
        elif temperature < t_low:
            new_fan_on = False
            new_fan_speed = 0
            fan_reason = f"Temp {temperature:.1f}°C < {t_low:.1f}°C threshold — fan OFF"
        elif temperature >= t_high:
            new_fan_on = True
            new_fan_speed = 100
            fan_reason = f"Temp {temperature:.1f}°C >= {t_high:.1f}°C — fan at 100%"
        else:
            ratio = (temperature - t_low) / max(0.1, (t_high - t_low))
            scaled = int(round(min_speed + ratio * (100 - min_speed)))
            new_fan_on = True
            new_fan_speed = max(min_speed, min(100, scaled))
            fan_reason = (
                f"Temp {temperature:.1f}°C in [{t_low:.1f}, {t_high:.1f}]°C — "
                f"fan PWM {new_fan_speed}%"
            )

        if (
            new_fan_on != bool(state["fan_requested_on"])
            or new_fan_speed != int(state["fan_requested_speed"])
        ):
            conn.execute(
                """
                UPDATE control_state
                SET fan_requested_on = ?, fan_requested_speed = ?, updated_at = ?
                WHERE id = 1
                """,
                (int(new_fan_on), new_fan_speed, reading_ts),
            )
            log_control_event(
                conn=conn,
                timestamp=reading_ts,
                source="automation",
                appliance="fan",
                action="auto_adjust",
                requested_on=new_fan_on,
                requested_value=new_fan_speed,
                mode="auto",
                notes=fan_reason,
            )

    return {
        "led_requested_on": new_led_on,
        "led_requested_brightness": new_led_brightness,
        "led_mode": state["led_mode"],
        "led_reason": led_reason,
        "fan_requested_on": new_fan_on,
        "fan_requested_speed": new_fan_speed,
        "fan_mode": state["fan_mode"],
        "fan_reason": fan_reason,
        "last_presence_time": last_presence_str,
        "absence_elapsed_sec": round(absence_elapsed_sec, 1)
        if absence_elapsed_sec is not None
        else None,
    }
