"""SQLite database initialization, persistence, and query helpers for WattWise."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from backend import config
from backend.config import (
    DEFAULT_ABSENCE_DELAY_SEC,
    DEFAULT_AUTO_LED_BRIGHTNESS,
    DEFAULT_DIMMED_LED_BRIGHTNESS,
    DEFAULT_FAN_MIN_SPEED_PCT,
    DEFAULT_FAN_TEMP_HIGH_C,
    DEFAULT_FAN_TEMP_LOW_C,
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Create a configured SQLite connection with row dictionary access."""
    resolved = db_path or config.DB_PATH
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session(db_path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a SQLite connection and committing/closing cleanly."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> None:
    """Create all WattWise SQLite tables and default rows if missing."""
    with db_session(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                device_id TEXT NOT NULL DEFAULT 'esp32_01',
                data_source TEXT NOT NULL DEFAULT 'hardware',
                led_voltage REAL,
                led_current REAL,
                led_power REAL,
                led_energy_wh REAL,
                fan_voltage REAL,
                fan_current REAL,
                fan_power REAL,
                fan_energy_wh REAL,
                led_on INTEGER,
                led_brightness INTEGER,
                fan_on INTEGER,
                fan_speed_cmd INTEGER,
                temperature REAL,
                humidity REAL,
                occupancy INTEGER,
                moving_target INTEGER,
                stationary_target INTEGER,
                detection_distance_cm INTEGER,
                led_mode TEXT NOT NULL DEFAULT 'auto',
                fan_mode TEXT NOT NULL DEFAULT 'auto',
                control_mode TEXT NOT NULL DEFAULT 'LED:auto|FAN:auto',
                sensor_status TEXT NOT NULL DEFAULT '{}',
                wifi_rssi INTEGER,
                experiment_tag TEXT,
                ground_truth_anomaly INTEGER
            );

            CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings(timestamp);
            CREATE INDEX IF NOT EXISTS idx_readings_source_ts ON readings(data_source, timestamp);

            CREATE TABLE IF NOT EXISTS control_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                led_requested_on INTEGER NOT NULL DEFAULT 0,
                led_requested_brightness INTEGER NOT NULL DEFAULT 80,
                led_mode TEXT NOT NULL DEFAULT 'auto',
                fan_requested_on INTEGER NOT NULL DEFAULT 0,
                fan_requested_speed INTEGER NOT NULL DEFAULT 50,
                fan_mode TEXT NOT NULL DEFAULT 'auto',
                led_confirmed_on INTEGER,
                led_confirmed_brightness INTEGER,
                fan_confirmed_on INTEGER,
                fan_confirmed_speed INTEGER,
                confirmed_at TEXT,
                absence_delay_sec INTEGER NOT NULL DEFAULT 30,
                auto_led_brightness INTEGER NOT NULL DEFAULT 80,
                dimmed_led_brightness INTEGER NOT NULL DEFAULT 0,
                fan_temp_low_c REAL NOT NULL DEFAULT 25.0,
                fan_temp_high_c REAL NOT NULL DEFAULT 33.0,
                fan_min_speed_pct INTEGER NOT NULL DEFAULT 30,
                last_presence_time TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS control_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                source TEXT NOT NULL,
                appliance TEXT NOT NULL,
                action TEXT NOT NULL,
                requested_on INTEGER,
                requested_value INTEGER,
                mode TEXT,
                confirmed_on INTEGER,
                confirmed_value INTEGER,
                notes TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_control_events_ts ON control_events(timestamp);

            CREATE TABLE IF NOT EXISTS ai_predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                reading_id INTEGER,
                data_source TEXT NOT NULL DEFAULT 'hardware',
                predicted_led_power REAL,
                actual_led_power REAL,
                led_error REAL,
                predicted_fan_power REAL,
                actual_fan_power REAL,
                fan_error REAL,
                anomaly_score REAL,
                is_anomaly INTEGER NOT NULL DEFAULT 0,
                affected_appliance TEXT,
                model_version TEXT,
                FOREIGN KEY (reading_id) REFERENCES readings(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_ai_pred_ts ON ai_predictions(timestamp);

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                reading_id INTEGER,
                data_source TEXT NOT NULL DEFAULT 'hardware',
                alert_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                appliance TEXT,
                anomaly_score REAL,
                title TEXT NOT NULL,
                reason TEXT NOT NULL,
                acknowledged INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (reading_id) REFERENCES readings(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(timestamp);

            CREATE TABLE IF NOT EXISTS experimental_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                experiment_name TEXT NOT NULL,
                mode_type TEXT NOT NULL,
                data_source TEXT NOT NULL DEFAULT 'hardware',
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                duration_hours REAL NOT NULL,
                led_energy_wh REAL NOT NULL,
                fan_energy_wh REAL NOT NULL,
                total_energy_wh REAL NOT NULL,
                occupied_ratio REAL,
                avg_temp_c REAL,
                notes TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sensor_health (
                sensor_name TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                last_successful_reading TEXT,
                last_seen_at TEXT,
                last_error TEXT,
                data_source TEXT
            );
            """
        )

        # Ensure singleton control_state row exists
        row = conn.execute("SELECT id FROM control_state WHERE id = 1").fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO control_state (
                    id, led_requested_on, led_requested_brightness, led_mode,
                    fan_requested_on, fan_requested_speed, fan_mode,
                    absence_delay_sec, auto_led_brightness, dimmed_led_brightness,
                    fan_temp_low_c, fan_temp_high_c, fan_min_speed_pct, updated_at
                ) VALUES (1, 0, ?, 'auto', 0, 50, 'auto', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    DEFAULT_AUTO_LED_BRIGHTNESS,
                    DEFAULT_ABSENCE_DELAY_SEC,
                    DEFAULT_AUTO_LED_BRIGHTNESS,
                    DEFAULT_DIMMED_LED_BRIGHTNESS,
                    DEFAULT_FAN_TEMP_LOW_C,
                    DEFAULT_FAN_TEMP_HIGH_C,
                    DEFAULT_FAN_MIN_SPEED_PCT,
                    utc_now_iso(),
                ),
            )

        # Seed sensor_health rows if absent
        sensors = ["esp32", "ina219_led", "ina219_fan", "ld2410c", "dht22", "wifi"]
        for sensor in sensors:
            conn.execute(
                """
                INSERT OR IGNORE INTO sensor_health (sensor_name, status, last_error)
                VALUES (?, 'DISCONNECTED', 'No readings received yet')
                """,
                (sensor,),
            )


def get_control_state(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Fetch the persistent control_state row as a dictionary."""
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM control_state WHERE id = 1").fetchone()
        return dict(row) if row else {}


def log_control_event(
    conn: sqlite3.Connection,
    timestamp: str,
    source: str,
    appliance: str,
    action: str,
    requested_on: Optional[bool] = None,
    requested_value: Optional[int] = None,
    mode: Optional[str] = None,
    confirmed_on: Optional[bool] = None,
    confirmed_value: Optional[int] = None,
    notes: str = "",
) -> None:
    """Append an entry into control_events."""
    conn.execute(
        """
        INSERT INTO control_events (
            timestamp, source, appliance, action,
            requested_on, requested_value, mode,
            confirmed_on, confirmed_value, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            timestamp,
            source,
            appliance,
            action,
            int(requested_on) if requested_on is not None else None,
            requested_value,
            mode,
            int(confirmed_on) if confirmed_on is not None else None,
            confirmed_value,
            notes,
        ),
    )


def get_latest_reading(
    db_path: Optional[Path] = None,
    data_source: Optional[str] = None,
    device_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return the latest reading row, optionally filtered by source and device."""
    with db_session(db_path) as conn:
        clauses: List[str] = []
        params: List[Any] = []
        if data_source:
            clauses.append("data_source = ?")
            params.append(data_source)
        if device_id:
            clauses.append("device_id = ?")
            params.append(device_id)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        row = conn.execute(
            f"SELECT * FROM readings {where_sql} ORDER BY timestamp DESC, id DESC LIMIT 1",
            params,
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["sensor_status"] = json.loads(d.get("sensor_status") or "{}")
        return d


def get_readings_range(
    db_path: Optional[Path] = None,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    data_source: Optional[str] = None,
    limit: int = 5000,
) -> List[Dict[str, Any]]:
    """Fetch historical readings ordered chronologically."""
    clauses: List[str] = []
    params: List[Any] = []
    if start_time:
        clauses.append("timestamp >= ?")
        params.append(start_time)
    if end_time:
        clauses.append("timestamp <= ?")
        params.append(end_time)
    if data_source and data_source != "all":
        clauses.append("data_source = ?")
        params.append(data_source)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT * FROM (
            SELECT * FROM readings
            {where_sql}
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
        ) sub
        ORDER BY timestamp ASC, id ASC
    """
    params.append(limit)
    with db_session(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        results: List[Dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["sensor_status"] = json.loads(d.get("sensor_status") or "{}")
            except json.JSONDecodeError:
                d["sensor_status"] = {}
            results.append(d)
        return results
