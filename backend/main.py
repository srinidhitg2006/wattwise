"""WattWise FastAPI Backend Server.

Handles ESP32 Wi-Fi HTTP/JSON telemetry, data validation, SQLite persistence,
deterministic automation, Scikit-learn AI inference, analytics, and appliance control.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from backend.ai_engine import WattWiseAIEngine
from backend.analytics import (
    compute_analytics_summary,
    create_experiment_from_readings,
    period_to_start_iso,
)
from backend.automation import evaluate_automation
from backend.config import API_PORT, DB_PATH, ESP32_TIMEOUT_SEC, get_local_lan_ip
from backend.database import (
    db_session,
    get_control_state,
    get_latest_reading,
    get_readings_range,
    init_db,
    log_control_event,
    utc_now_iso,
)
from backend.demo_generator import DemoSimulatorRunner, seed_demo_dataset
from backend.schemas import (
    AITrainRequestIn,
    AlertAckIn,
    ControlUpdateIn,
    ExperimentCreateIn,
    ReadingIn,
)

ai_engine = WattWiseAIEngine()
demo_runner: Optional[DemoSimulatorRunner] = None


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _compute_cumulative_energy(
    conn: Any,
    data_source: str,
    ts_iso: str,
    led_power: Optional[float],
    fan_power: Optional[float],
    provided_led_wh: Optional[float],
    provided_fan_wh: Optional[float],
) -> tuple[Optional[float], Optional[float]]:
    """Persistently accumulate Wh energy in SQLite across ESP32 & laptop restarts."""
    prev = conn.execute(
        """
        SELECT timestamp, led_energy_wh, fan_energy_wh
        FROM readings
        WHERE data_source = ?
        ORDER BY timestamp DESC, id DESC
        LIMIT 1
        """,
        (data_source,),
    ).fetchone()

    prev_led_wh = float(prev["led_energy_wh"]) if prev and prev["led_energy_wh"] is not None else 0.0
    prev_fan_wh = float(prev["fan_energy_wh"]) if prev and prev["fan_energy_wh"] is not None else 0.0

    dt_hours = 2.0 / 3600.0
    if prev:
        t_prev = _parse_iso(prev["timestamp"])
        t_curr = _parse_iso(ts_iso)
        if t_prev and t_curr:
            diff_sec = max(0.0, (t_curr - t_prev).total_seconds())
            dt_hours = min(diff_sec, 60.0) / 3600.0

    if provided_led_wh is not None:
        led_wh = float(provided_led_wh)
    elif led_power is not None:
        led_wh = prev_led_wh + float(led_power) * dt_hours
    else:
        led_wh = prev["led_energy_wh"] if prev else None

    if provided_fan_wh is not None:
        fan_wh = float(provided_fan_wh)
    elif fan_power is not None:
        fan_wh = prev_fan_wh + float(fan_power) * dt_hours
    else:
        fan_wh = prev["fan_energy_wh"] if prev else None

    return (
        round(led_wh, 5) if led_wh is not None else None,
        round(fan_wh, 5) if fan_wh is not None else None,
    )


def _update_sensor_health(
    conn: Any,
    ts_iso: str,
    payload: ReadingIn,
    reading_id: int,
) -> Dict[str, str]:
    """Update per-sensor health table and emit alerts for missing/invalid sensors."""
    explicit = payload.sensor_status.model_dump() if payload.sensor_status else {}

    def _eval_sensor(
        name: str, is_valid: bool, err_msg: str
    ) -> str:
        exp_state = explicit.get(name)
        if exp_state in ("ERROR", "MISSING"):
            status = exp_state
            reason = f"{name.upper()} reported {exp_state} by ESP32"
        elif not is_valid:
            status = "MISSING"
            reason = err_msg
        else:
            status = "OK"
            reason = ""

        if status == "OK":
            conn.execute(
                """
                UPDATE sensor_health
                SET status = 'OK', last_successful_reading = ?, last_seen_at = ?,
                    last_error = NULL, data_source = ?
                WHERE sensor_name = ?
                """,
                (ts_iso, ts_iso, payload.data_source, name),
            )
        else:
            conn.execute(
                """
                UPDATE sensor_health
                SET status = ?, last_seen_at = ?, last_error = ?, data_source = ?
                WHERE sensor_name = ?
                """,
                (status, ts_iso, reason, payload.data_source, name),
            )
            # Avoid duplicate flood: only log sensor error alert if latest alert for this sensor is older than 60s
            recent = conn.execute(
                """
                SELECT timestamp FROM alerts
                WHERE alert_type = 'sensor_error' AND appliance = ?
                ORDER BY timestamp DESC, id DESC LIMIT 1
                """,
                (name,),
            ).fetchone()
            should_alert = True
            if recent:
                t_r = _parse_iso(recent["timestamp"])
                t_n = _parse_iso(ts_iso)
                if t_r and t_n and (t_n - t_r).total_seconds() < 60:
                    should_alert = False
            if should_alert:
                conn.execute(
                    """
                    INSERT INTO alerts (
                        timestamp, reading_id, data_source, alert_type, severity,
                        appliance, title, reason, acknowledged
                    ) VALUES (?, ?, ?, 'sensor_error', 'warning', ?, ?, ?, 0)
                    """,
                    (
                        ts_iso,
                        reading_id,
                        payload.data_source,
                        name,
                        f"Sensor Fault: {name.upper()}",
                        reason,
                    ),
                )
        return status

    led_ok = (
        payload.led_voltage is not None
        and payload.led_current is not None
        and payload.led_power is not None
    )
    fan_ok = (
        payload.fan_voltage is not None
        and payload.fan_current is not None
        and payload.fan_power is not None
    )
    ld_ok = payload.occupancy is not None
    dht_ok = payload.temperature is not None and payload.humidity is not None

    statuses = {
        "ina219_led": _eval_sensor("ina219_led", led_ok, "Missing INA219 LED voltage/current/power"),
        "ina219_fan": _eval_sensor("ina219_fan", fan_ok, "Missing INA219 Fan voltage/current/power"),
        "ld2410c": _eval_sensor("ld2410c", ld_ok, "Missing HLK-LD2410C presence data"),
        "dht22": _eval_sensor("dht22", dht_ok, "Missing DHT22 temperature/humidity data"),
    }

    # ESP32 & Wi-Fi status
    conn.execute(
        """
        UPDATE sensor_health
        SET status = 'OK', last_successful_reading = ?, last_seen_at = ?,
            last_error = NULL, data_source = ?
        WHERE sensor_name = 'esp32'
        """,
        (ts_iso, ts_iso, payload.data_source),
    )
    wifi_status = "OK" if payload.wifi_rssi is not None else "OK"
    conn.execute(
        """
        UPDATE sensor_health
        SET status = ?, last_successful_reading = ?, last_seen_at = ?,
            last_error = NULL, data_source = ?
        WHERE sensor_name = 'wifi'
        """,
        (wifi_status, ts_iso, ts_iso, payload.data_source),
    )
    return statuses


def ingest_reading(
    payload: ReadingIn,
    db_path: Optional[Path] = None,
    run_automation: bool = True,
    run_ai: bool = True,
) -> Dict[str, Any]:
    """Validate, persist, automate, and run AI inference on a telemetry reading."""
    global demo_runner
    if payload.data_source == "hardware" and demo_runner and demo_runner.running:
        demo_runner.stop()

    ts_iso = payload.timestamp or utc_now_iso()
    resolved_db = db_path or DB_PATH

    with db_session(resolved_db) as conn:
        state_before = dict(
            conn.execute("SELECT * FROM control_state WHERE id = 1").fetchone()
        )
        led_mode = payload.led_mode or state_before["led_mode"]
        fan_mode = payload.fan_mode or state_before["fan_mode"]
        control_mode_str = f"LED:{led_mode}|FAN:{fan_mode}"

        led_wh, fan_wh = _compute_cumulative_energy(
            conn=conn,
            data_source=payload.data_source,
            ts_iso=ts_iso,
            led_power=payload.led_power,
            fan_power=payload.fan_power,
            provided_led_wh=payload.led_energy_wh,
            provided_fan_wh=payload.fan_energy_wh,
        )

        # Update confirmed actual appliance state from ESP32 feedback
        if any(
            x is not None
            for x in (
                payload.led_on,
                payload.led_brightness,
                payload.fan_on,
                payload.fan_speed_cmd,
            )
        ):
            conn.execute(
                """
                UPDATE control_state
                SET led_confirmed_on = COALESCE(?, led_confirmed_on),
                    led_confirmed_brightness = COALESCE(?, led_confirmed_brightness),
                    fan_confirmed_on = COALESCE(?, fan_confirmed_on),
                    fan_confirmed_speed = COALESCE(?, fan_confirmed_speed),
                    confirmed_at = ?
                WHERE id = 1
                """,
                (
                    int(payload.led_on) if payload.led_on is not None else None,
                    payload.led_brightness,
                    int(payload.fan_on) if payload.fan_on is not None else None,
                    payload.fan_speed_cmd,
                    ts_iso,
                ),
            )

        status_json = json.dumps(
            payload.sensor_status.model_dump() if payload.sensor_status else {}
        )

        cur = conn.execute(
            """
            INSERT INTO readings (
                timestamp, device_id, data_source,
                led_voltage, led_current, led_power, led_energy_wh,
                fan_voltage, fan_current, fan_power, fan_energy_wh,
                led_on, led_brightness, fan_on, fan_speed_cmd,
                temperature, humidity,
                occupancy, moving_target, stationary_target, detection_distance_cm,
                led_mode, fan_mode, control_mode, sensor_status, wifi_rssi,
                experiment_tag, ground_truth_anomaly
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts_iso,
                payload.device_id,
                payload.data_source,
                payload.led_voltage,
                payload.led_current,
                payload.led_power,
                led_wh,
                payload.fan_voltage,
                payload.fan_current,
                payload.fan_power,
                fan_wh,
                int(payload.led_on) if payload.led_on is not None else None,
                payload.led_brightness,
                int(payload.fan_on) if payload.fan_on is not None else None,
                payload.fan_speed_cmd,
                payload.temperature,
                payload.humidity,
                int(payload.occupancy) if payload.occupancy is not None else None,
                int(payload.moving_target) if payload.moving_target is not None else None,
                int(payload.stationary_target) if payload.stationary_target is not None else None,
                payload.detection_distance_cm,
                led_mode,
                fan_mode,
                control_mode_str,
                status_json,
                payload.wifi_rssi,
                payload.experiment_tag,
                payload.ground_truth_anomaly,
            ),
        )
        reading_id = int(cur.lastrowid)

        sensor_statuses = _update_sensor_health(conn, ts_iso, payload, reading_id)
        conn.execute(
            "UPDATE readings SET sensor_status = ? WHERE id = ?",
            (json.dumps(sensor_statuses), reading_id),
        )

        # Deterministic automation (strictly separate from AI)
        auto_result: Dict[str, Any]
        if run_automation:
            auto_result = evaluate_automation(
                conn=conn,
                reading_ts=ts_iso,
                occupancy=payload.occupancy,
                moving_target=payload.moving_target,
                stationary_target=payload.stationary_target,
                temperature=payload.temperature,
            )
        else:
            auto_result = {
                "led_requested_on": bool(state_before["led_requested_on"]),
                "led_requested_brightness": int(state_before["led_requested_brightness"]),
                "led_mode": state_before["led_mode"],
                "fan_requested_on": bool(state_before["fan_requested_on"]),
                "fan_requested_speed": int(state_before["fan_requested_speed"]),
                "fan_mode": state_before["fan_mode"],
            }

        # AI inference (only if trained)
        ai_result: Optional[Dict[str, Any]] = None
        if run_ai and ai_engine.is_trained:
            ai_result = ai_engine.predict_and_detect(
                {
                    "timestamp": ts_iso,
                    "led_power": payload.led_power,
                    "fan_power": payload.fan_power,
                    "led_brightness": payload.led_brightness
                    if payload.led_brightness is not None
                    else (auto_result["led_requested_brightness"] if auto_result["led_requested_on"] else 0),
                    "led_on": payload.led_on
                    if payload.led_on is not None
                    else auto_result["led_requested_on"],
                    "fan_speed_cmd": payload.fan_speed_cmd
                    if payload.fan_speed_cmd is not None
                    else (auto_result["fan_requested_speed"] if auto_result["fan_requested_on"] else 0),
                    "fan_on": payload.fan_on
                    if payload.fan_on is not None
                    else auto_result["fan_requested_on"],
                    "temperature": payload.temperature,
                    "humidity": payload.humidity,
                    "occupancy": payload.occupancy,
                }
            )
            if ai_result is not None:
                conn.execute(
                    """
                    INSERT INTO ai_predictions (
                        timestamp, reading_id, data_source,
                        predicted_led_power, actual_led_power, led_error,
                        predicted_fan_power, actual_fan_power, fan_error,
                        anomaly_score, is_anomaly, affected_appliance, model_version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ts_iso,
                        reading_id,
                        payload.data_source,
                        ai_result["predicted_led_power"],
                        ai_result["actual_led_power"],
                        ai_result["led_error"],
                        ai_result["predicted_fan_power"],
                        ai_result["actual_fan_power"],
                        ai_result["fan_error"],
                        ai_result["anomaly_score"],
                        int(ai_result["is_anomaly"]),
                        ai_result["affected_appliance"],
                        ai_result["model_version"],
                    ),
                )
                if ai_result["is_anomaly"]:
                    conn.execute(
                        """
                        INSERT INTO alerts (
                            timestamp, reading_id, data_source, alert_type, severity,
                            appliance, anomaly_score, title, reason, acknowledged
                        ) VALUES (?, ?, ?, 'ai_anomaly', 'critical', ?, ?, ?, ?, 0)
                        """,
                        (
                            ts_iso,
                            reading_id,
                            payload.data_source,
                            ai_result["affected_appliance"],
                            ai_result["anomaly_score"],
                            f"Power Anomaly Detected ({ai_result['affected_appliance']})",
                            ai_result["reason"] or "Unusual power consumption pattern detected",
                        ),
                    )

    return {
        "status": "ok",
        "reading_id": reading_id,
        "timestamp": ts_iso,
        "commands": {
            "led_on": auto_result["led_requested_on"],
            "led_brightness": auto_result["led_requested_brightness"],
            "led_mode": auto_result["led_mode"],
            "fan_on": auto_result["fan_requested_on"],
            "fan_speed": auto_result["fan_requested_speed"],
            "fan_mode": auto_result["fan_mode"],
        },
        "ai": ai_result,
    }


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global demo_runner
    init_db(DB_PATH)
    ai_engine.load_models()
    demo_runner = DemoSimulatorRunner(ingest_callback=ingest_reading)
    yield
    if demo_runner and demo_runner.running:
        demo_runner.stop()


app = FastAPI(
    title="WattWise IoT Energy Management API",
    version="2.0.0",
    description="FastAPI backend for ESP32 energy monitoring, deterministic automation, and Scikit-learn AI.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _active_source(requested: str = "auto") -> str:
    """Resolve effective data source: real hardware always overrides demo when present."""
    if requested in ("hardware", "demo"):
        return requested
    hw = get_latest_reading(DB_PATH, data_source="hardware")
    if hw:
        t_hw = _parse_iso(hw["timestamp"])
        if demo_runner and demo_runner.running:
            # If hardware sent a reading recently, hardware takes over; otherwise demo is explicitly active
            if t_hw and (datetime.now(timezone.utc) - t_hw).total_seconds() <= ESP32_TIMEOUT_SEC:
                return "hardware"
            return "demo"
        return "hardware"
    return "demo"


# ---------------------------------------------------------------------------
# Required Core Endpoints
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def get_dashboard() -> FileResponse:
    """Serve the live dashboard from the same LAN origin as the API."""
    dashboard_path = Path(__file__).resolve().parents[1] / "web_showcase" / "index.html"
    return FileResponse(dashboard_path)


@app.post("/readings")
def post_readings(payload: ReadingIn) -> Dict[str, Any]:
    """Receive & validate JSON telemetry from ESP32 over Wi-Fi."""
    return ingest_reading(payload)


@app.get("/latest")
def get_latest(
    source: str = Query(default="auto"),
    device_id: Optional[str] = Query(default=None, min_length=1, max_length=64),
) -> Dict[str, Any]:
    """Return latest sensor reading, control state, connection status, and latest alerts."""
    resolved = _active_source(source)
    reading = get_latest_reading(DB_PATH, data_source=resolved, device_id=device_id)
    if reading is None and source == "auto":
        reading = get_latest_reading(DB_PATH, device_id=device_id)

    control = get_control_state(DB_PATH)
    hw_latest = get_latest_reading(
        DB_PATH, data_source="hardware", device_id=device_id
    )
    esp32_connected = False
    hw_age_sec: Optional[float] = None
    if hw_latest:
        t_hw = _parse_iso(hw_latest["timestamp"])
        if t_hw:
            hw_age_sec = max(0.0, (datetime.now(timezone.utc) - t_hw).total_seconds())
            esp32_connected = hw_age_sec <= ESP32_TIMEOUT_SEC

    with db_session(DB_PATH) as conn:
        alerts = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM alerts ORDER BY timestamp DESC, id DESC LIMIT 10"
            ).fetchall()
        ]
        totals = conn.execute(
            """
            SELECT COUNT(*) AS total_readings,
                   SUM(CASE WHEN data_source='hardware' THEN 1 ELSE 0 END) AS hw_readings,
                   SUM(CASE WHEN data_source='demo' THEN 1 ELSE 0 END) AS demo_readings
            FROM readings
            """
        ).fetchone()

    return {
        "active_source": resolved,
        "is_demo": bool(reading and reading.get("data_source") == "demo"),
        "demo_running": bool(demo_runner and demo_runner.running),
        "esp32_connected": esp32_connected,
        "hardware_last_seen_sec": round(hw_age_sec, 1) if hw_age_sec is not None else None,
        "reading": reading,
        "control": control,
        "latest_alerts": alerts,
        "counts": dict(totals) if totals else {},
    }


@app.get("/history")
def get_history(
    period: str = Query(default="1h"),
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    source: str = Query(default="auto"),
    limit: int = Query(default=2000, ge=1, le=20000),
) -> Dict[str, Any]:
    """Fetch historical readings for a given time period or custom date range."""
    resolved = _active_source(source) if source == "auto" else source
    effective_start = start_time or period_to_start_iso(period)
    rows = get_readings_range(
        DB_PATH,
        start_time=effective_start,
        end_time=end_time,
        data_source=resolved,
        limit=limit,
    )
    return {
        "data_source": resolved,
        "period": period,
        "count": len(rows),
        "readings": rows,
    }


@app.get("/health")
def get_health() -> Dict[str, Any]:
    """Return connection and data status for ESP32, all 4 sensors, Wi-Fi, FastAPI, SQLite, and AI."""
    now = datetime.now(timezone.utc)
    sqlite_ok = False
    reading_count = 0
    health_rows: Dict[str, Dict[str, Any]] = {}

    try:
        with db_session(DB_PATH) as conn:
            cnt = conn.execute("SELECT COUNT(*) AS c FROM readings").fetchone()
            reading_count = int(cnt["c"]) if cnt else 0
            sqlite_ok = True
            for r in conn.execute("SELECT * FROM sensor_health").fetchall():
                d = dict(r)
                health_rows[d["sensor_name"]] = d
    except Exception as exc:
        health_rows["sqlite_error"] = {"last_error": str(exc)}

    hw_latest = get_latest_reading(DB_PATH, data_source="hardware")
    hw_age: Optional[float] = None
    esp32_online = False
    if hw_latest:
        t_hw = _parse_iso(hw_latest["timestamp"])
        if t_hw:
            hw_age = round(max(0.0, (now - t_hw).total_seconds()), 1)
            esp32_online = hw_age <= ESP32_TIMEOUT_SEC

    def _component_status(name: str) -> Dict[str, Any]:
        row = health_rows.get(name, {})
        last_ok = row.get("last_successful_reading")
        last_seen = row.get("last_seen_at")
        status = row.get("status", "DISCONNECTED")
        err = row.get("last_error")
        src = row.get("data_source")

        # Mark stale if last_seen exceeds ESP32_TIMEOUT_SEC and demo isn't actively feeding
        if last_seen:
            t_seen = _parse_iso(last_seen)
            if t_seen and (now - t_seen).total_seconds() > ESP32_TIMEOUT_SEC:
                if status == "OK":
                    status = "DISCONNECTED"
                    err = f"No reading received in last {ESP32_TIMEOUT_SEC}s"
        return {
            "component": name,
            "status": status,
            "last_successful_reading": last_ok,
            "last_seen_at": last_seen,
            "data_source": src,
            "error": err,
        }

    ai_status = "TRAINED" if ai_engine.is_trained else "NOT_TRAINED"
    components = {
        "esp32": {
            **_component_status("esp32"),
            "hardware_connected": esp32_online,
            "hardware_age_sec": hw_age,
        },
        "ina219_led": _component_status("ina219_led"),
        "ina219_fan": _component_status("ina219_fan"),
        "ld2410c": _component_status("ld2410c"),
        "dht22": _component_status("dht22"),
        "wifi": {
            **_component_status("wifi"),
            "rssi_dbm": hw_latest.get("wifi_rssi") if hw_latest else None,
            "lan_ip": get_local_lan_ip(),
            "api_port": API_PORT,
        },
        "fastapi": {
            "component": "fastapi",
            "status": "OK",
            "last_successful_reading": now.isoformat(),
            "error": None,
        },
        "sqlite": {
            "component": "sqlite",
            "status": "OK" if sqlite_ok else "ERROR",
            "db_path": str(DB_PATH),
            "total_records": reading_count,
            "error": None if sqlite_ok else "SQLite connection failed",
        },
        "ai_model": {
            "component": "ai_model",
            "status": ai_status,
            "last_successful_reading": ai_engine.metadata.get("trained_at"),
            "model_version": ai_engine.metadata.get("model_version"),
            "training_records": ai_engine.metadata.get("training_records", 0),
            "error": None if ai_engine.is_trained else "Models not yet trained",
        },
    }

    return {
        "status": "healthy" if sqlite_ok else "degraded",
        "timestamp": now.isoformat(),
        "demo_running": bool(demo_runner and demo_runner.running),
        "components": components,
    }


@app.post("/control")
def post_control(cmd: ControlUpdateIn) -> Dict[str, Any]:
    """Update requested appliance states, manual/auto modes, and automation settings."""
    ts_iso = utc_now_iso()
    with db_session(DB_PATH) as conn:
        curr = dict(conn.execute("SELECT * FROM control_state WHERE id = 1").fetchone())

        led_mode = cmd.led_mode or curr["led_mode"]
        fan_mode = cmd.fan_mode or curr["fan_mode"]

        led_on = bool(curr["led_requested_on"]) if cmd.led_on is None else cmd.led_on
        led_brightness = (
            int(curr["led_requested_brightness"])
            if cmd.led_brightness is None
            else cmd.led_brightness
        )
        # If user adjusts LED slider or ON/OFF in manual request without specifying mode, respect requested values
        if cmd.led_on is False and cmd.led_brightness is None:
            led_brightness = 0
        elif cmd.led_on is True and led_brightness == 0 and cmd.led_brightness is None:
            led_brightness = int(curr["auto_led_brightness"]) or 80

        fan_on = bool(curr["fan_requested_on"]) if cmd.fan_on is None else cmd.fan_on
        fan_speed = (
            int(curr["fan_requested_speed"])
            if cmd.fan_speed is None
            else cmd.fan_speed
        )
        if cmd.fan_on is False and cmd.fan_speed is None:
            fan_speed = 0
        elif cmd.fan_on is True and fan_speed == 0 and cmd.fan_speed is None:
            fan_speed = int(curr["fan_min_speed_pct"]) or 40

        absence_delay = (
            cmd.absence_delay_sec
            if cmd.absence_delay_sec is not None
            else int(curr["absence_delay_sec"])
        )
        auto_led_b = (
            cmd.auto_led_brightness
            if cmd.auto_led_brightness is not None
            else int(curr["auto_led_brightness"])
        )
        dimmed_led_b = (
            cmd.dimmed_led_brightness
            if cmd.dimmed_led_brightness is not None
            else int(curr["dimmed_led_brightness"])
        )
        t_low = (
            cmd.fan_temp_low_c
            if cmd.fan_temp_low_c is not None
            else float(curr["fan_temp_low_c"])
        )
        t_high = (
            cmd.fan_temp_high_c
            if cmd.fan_temp_high_c is not None
            else float(curr["fan_temp_high_c"])
        )
        fan_min = (
            cmd.fan_min_speed_pct
            if cmd.fan_min_speed_pct is not None
            else int(curr["fan_min_speed_pct"])
        )
        if t_high <= t_low:
            raise HTTPException(
                status_code=422,
                detail="fan_temp_high_c must be greater than fan_temp_low_c",
            )

        conn.execute(
            """
            UPDATE control_state
            SET led_requested_on = ?, led_requested_brightness = ?, led_mode = ?,
                fan_requested_on = ?, fan_requested_speed = ?, fan_mode = ?,
                absence_delay_sec = ?, auto_led_brightness = ?, dimmed_led_brightness = ?,
                fan_temp_low_c = ?, fan_temp_high_c = ?, fan_min_speed_pct = ?,
                updated_at = ?
            WHERE id = 1
            """,
            (
                int(led_on),
                led_brightness,
                led_mode,
                int(fan_on),
                fan_speed,
                fan_mode,
                absence_delay,
                auto_led_b,
                dimmed_led_b,
                t_low,
                t_high,
                fan_min,
                ts_iso,
            ),
        )

        if any(x is not None for x in (cmd.led_on, cmd.led_brightness, cmd.led_mode)):
            log_control_event(
                conn=conn,
                timestamp=ts_iso,
                source=cmd.source,
                appliance="led",
                action="manual_override" if led_mode == "manual" else "set_auto",
                requested_on=led_on,
                requested_value=led_brightness,
                mode=led_mode,
                notes="Dashboard LED control update",
            )
        if any(x is not None for x in (cmd.fan_on, cmd.fan_speed, cmd.fan_mode)):
            log_control_event(
                conn=conn,
                timestamp=ts_iso,
                source=cmd.source,
                appliance="fan",
                action="manual_override" if fan_mode == "manual" else "set_auto",
                requested_on=fan_on,
                requested_value=fan_speed,
                mode=fan_mode,
                notes="Dashboard Fan control update",
            )
        if any(
            x is not None
            for x in (
                cmd.absence_delay_sec,
                cmd.auto_led_brightness,
                cmd.dimmed_led_brightness,
                cmd.fan_temp_low_c,
                cmd.fan_temp_high_c,
                cmd.fan_min_speed_pct,
            )
        ):
            log_control_event(
                conn=conn,
                timestamp=ts_iso,
                source=cmd.source,
                appliance="system",
                action="automation_config",
                notes=f"delay={absence_delay}s, auto_led={auto_led_b}%, temp=[{t_low},{t_high}]C",
            )

    return get_control_status()


@app.get("/control/status")
def get_control_status() -> Dict[str, Any]:
    """Return requested commands separately from confirmed actual ESP32 appliance states."""
    state = get_control_state(DB_PATH)
    return {
        "requested": {
            "led_on": bool(state.get("led_requested_on", 0)),
            "led_brightness": int(state.get("led_requested_brightness", 0)),
            "led_mode": state.get("led_mode", "auto"),
            "fan_on": bool(state.get("fan_requested_on", 0)),
            "fan_speed": int(state.get("fan_requested_speed", 0)),
            "fan_mode": state.get("fan_mode", "auto"),
        },
        "confirmed": {
            "led_on": bool(state["led_confirmed_on"])
            if state.get("led_confirmed_on") is not None
            else None,
            "led_brightness": state.get("led_confirmed_brightness"),
            "fan_on": bool(state["fan_confirmed_on"])
            if state.get("fan_confirmed_on") is not None
            else None,
            "fan_speed": state.get("fan_confirmed_speed"),
            "confirmed_at": state.get("confirmed_at"),
        },
        "automation": {
            "absence_delay_sec": int(state.get("absence_delay_sec", 30)),
            "auto_led_brightness": int(state.get("auto_led_brightness", 80)),
            "dimmed_led_brightness": int(state.get("dimmed_led_brightness", 0)),
            "fan_temp_low_c": float(state.get("fan_temp_low_c", 25.0)),
            "fan_temp_high_c": float(state.get("fan_temp_high_c", 33.0)),
            "fan_min_speed_pct": int(state.get("fan_min_speed_pct", 30)),
            "last_presence_time": state.get("last_presence_time"),
        },
        "updated_at": state.get("updated_at"),
    }


@app.get("/control/events")
def get_control_events(limit: int = Query(default=50, ge=1, le=500)) -> Dict[str, Any]:
    """Return recent control events log."""
    with db_session(DB_PATH) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM control_events ORDER BY timestamp DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        ]
    return {"events": rows}


@app.get("/ai/predictions")
def get_ai_predictions(
    source: str = Query(default="all"),
    limit: int = Query(default=200, ge=1, le=2000),
) -> Dict[str, Any]:
    """Return real RF regression metrics, training status, and prediction history."""
    with db_session(DB_PATH) as conn:
        if source in ("hardware", "demo"):
            rows = conn.execute(
                """
                SELECT * FROM ai_predictions
                WHERE data_source = ?
                ORDER BY timestamp DESC, id DESC LIMIT ?
                """,
                (source, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM ai_predictions ORDER BY timestamp DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        recs = ai_engine.get_recommendations(conn, data_source=source)
        available_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM readings"
            + (" WHERE data_source = ?" if source in ("hardware", "demo") else ""),
            (source,) if source in ("hardware", "demo") else (),
        ).fetchone()

    history = [dict(r) for r in reversed(rows)]
    return {
        "model_status": ai_engine.metadata.get("status", "not_trained"),
        "is_trained": ai_engine.is_trained,
        "metadata": ai_engine.metadata,
        "available_readings": int(available_cnt["c"]) if available_cnt else 0,
        "predictions": history,
        "recommendations": recs,
    }


@app.get("/ai/alerts")
def get_ai_alerts(
    source: str = Query(default="all"),
    limit: int = Query(default=100, ge=1, le=1000),
) -> Dict[str, Any]:
    """Return Isolation Forest status, evaluation metrics (if evaluated), and alerts."""
    with db_session(DB_PATH) as conn:
        if source in ("hardware", "demo"):
            rows = conn.execute(
                """
                SELECT * FROM alerts
                WHERE data_source = ?
                ORDER BY timestamp DESC, id DESC LIMIT ?
                """,
                (source, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM alerts ORDER BY timestamp DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()

    alerts = [dict(r) for r in rows]
    ai_alerts = [a for a in alerts if a["alert_type"] == "ai_anomaly"]

    return {
        "model_status": ai_engine.metadata.get("status", "not_trained"),
        "is_trained": ai_engine.is_trained,
        "anomaly_evaluated": ai_engine.metadata.get("anomaly_evaluated", False),
        "eval_records": ai_engine.metadata.get("eval_records", 0),
        "precision": ai_engine.metadata.get("anomaly_precision"),
        "recall": ai_engine.metadata.get("anomaly_recall"),
        "f1_score": ai_engine.metadata.get("anomaly_f1"),
        "ai_alerts": ai_alerts,
        "all_alerts": alerts,
    }


@app.post("/ai/train")
def post_ai_train(req: AITrainRequestIn) -> Dict[str, Any]:
    """Train Random Forest Regressors & Isolation Forest on stored SQLite data."""
    with db_session(DB_PATH) as conn:
        result = ai_engine.train(
            conn=conn,
            data_source=req.data_source,
            contamination=req.contamination,
            min_records=req.min_records,
        )
        if result.get("success"):
            backfilled = ai_engine.backfill_recent_predictions(
                conn=conn, data_source=req.data_source, limit=100
            )
            result["backfilled_predictions"] = backfilled
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("message", "Training failed"))
    return result


@app.post("/ai/alerts/ack")
def post_ack_alert(body: AlertAckIn) -> Dict[str, Any]:
    """Mark an alert as acknowledged."""
    with db_session(DB_PATH) as conn:
        conn.execute("UPDATE alerts SET acknowledged = 1 WHERE id = ?", (body.alert_id,))
    return {"status": "ok", "alert_id": body.alert_id}


@app.get("/analytics")
def get_analytics(
    source: str = Query(default="auto"),
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute hourly/daily/weekly/appliance/occupancy analytics & experimental savings."""
    resolved = _active_source(source) if source == "auto" else source
    with db_session(DB_PATH) as conn:
        return compute_analytics_summary(
            conn=conn,
            data_source=resolved,
            start_time=start_time,
            end_time=end_time,
        )


# ---------------------------------------------------------------------------
# Experimental Comparison & Demo Control Endpoints
# ---------------------------------------------------------------------------


@app.post("/experiments")
def post_experiment(req: ExperimentCreateIn) -> Dict[str, Any]:
    """Log a measured baseline or adaptive experiment from actual stored readings."""
    with db_session(DB_PATH) as conn:
        try:
            return create_experiment_from_readings(
                conn=conn,
                experiment_name=req.experiment_name,
                mode_type=req.mode_type,
                data_source=req.data_source,
                start_time=req.start_time,
                end_time=req.end_time,
                notes=req.notes or "",
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/experiments")
def get_experiments(source: str = Query(default="all")) -> Dict[str, Any]:
    """List recorded baseline and adaptive experiments."""
    with db_session(DB_PATH) as conn:
        if source in ("hardware", "demo"):
            rows = conn.execute(
                "SELECT * FROM experimental_records WHERE data_source = ? ORDER BY created_at DESC",
                (source,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM experimental_records ORDER BY created_at DESC"
            ).fetchall()
    return {"experiments": [dict(r) for r in rows]}


@app.post("/demo/start")
def post_demo_start() -> Dict[str, Any]:
    """Start live clearly-labeled Demo Simulator."""
    if demo_runner:
        demo_runner.start()
    return {"demo_running": True, "message": "Demo simulator started (clearly labeled [DEMO])."}


@app.post("/demo/stop")
def post_demo_stop() -> Dict[str, Any]:
    """Stop live Demo Simulator."""
    if demo_runner:
        demo_runner.stop()
    return {"demo_running": False, "message": "Demo simulator stopped."}


@app.post("/demo/seed")
def post_demo_seed(num_points: int = Query(default=120, ge=30, le=500)) -> Dict[str, Any]:
    """Populate clearly-labeled historical demo readings for testing."""
    result = seed_demo_dataset(
        ingest_callback=lambda r: ingest_reading(r, run_automation=False, run_ai=False),
        num_points=num_points,
        include_experiments=True,
    )
    return result


@app.post("/demo/anomaly")
def post_demo_anomaly() -> Dict[str, Any]:
    """Inject a single simulated anomaly in Demo Mode to test Isolation Forest detection."""
    state = get_control_state(DB_PATH)
    from backend.demo_generator import generate_realistic_reading

    reading = generate_realistic_reading(
        ts_iso=utc_now_iso(),
        control_state=state,
        tick=int(datetime.now(timezone.utc).timestamp()),
        inject_anomaly=True,
    )
    return ingest_reading(reading)


@app.get("/demo/status")
def get_demo_status() -> Dict[str, Any]:
    return {"demo_running": bool(demo_runner and demo_runner.running)}


@app.get("/network/info")
def get_network_info() -> Dict[str, Any]:
    """Return laptop's LAN IP and ESP32 endpoint URLs (never localhost)."""
    lan_ip = get_local_lan_ip()
    return {
        "lan_ip": lan_ip,
        "api_port": API_PORT,
        "esp32_post_url": f"http://{lan_ip}:{API_PORT}/readings",
        "esp32_control_url": f"http://{lan_ip}:{API_PORT}/control/status",
    }
