"""Clearly-labeled Demo Mode simulator for testing WattWise without ESP32 hardware.

All generated readings carry `data_source='demo'`. When real ESP32 hardware sends
telemetry (`data_source='hardware'`), Demo Mode automatically yields and stops.
"""

from __future__ import annotations

import math
import random
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from backend.database import db_session, get_control_state
from backend.schemas import ReadingIn, SensorStatusPayload


def generate_realistic_reading(
    ts_iso: str,
    control_state: Dict[str, Any],
    tick: int = 0,
    inject_anomaly: bool = False,
) -> ReadingIn:
    """Create a physically realistic synthetic reading matching current control state."""
    rng = random.Random(tick + int(time.time() * 10) % 10000)

    # Simulate realistic room occupancy cycle
    phase = tick % 60
    if phase < 25:
        occ, moving, stationary = True, True, False
        dist = rng.randint(85, 240)
    elif phase < 45:
        occ, moving, stationary = True, False, True  # sitting still!
        dist = rng.randint(110, 180)
    else:
        occ, moving, stationary = False, False, False
        dist = 0

    # Smooth temperature & humidity variation
    temp = round(27.5 + 3.2 * math.sin(tick / 18.0) + rng.uniform(-0.2, 0.2), 2)
    hum = round(54.0 + 4.5 * math.cos(tick / 24.0) + rng.uniform(-0.5, 0.5), 2)

    led_on = bool(control_state.get("led_requested_on", 0))
    led_brightness = int(control_state.get("led_requested_brightness", 80)) if led_on else 0
    fan_on = bool(control_state.get("fan_requested_on", 0))
    fan_speed = int(control_state.get("fan_requested_speed", 50)) if fan_on else 0

    # 12V LED strip model: ~12.0V bus, max ~1.0A (12W) at 100% PWM
    led_v = round(12.05 - 0.02 * (led_brightness / 100.0) + rng.uniform(-0.04, 0.04), 3)
    led_i = round((led_brightness / 100.0) * 0.98 + rng.uniform(-0.015, 0.015), 4) if led_on else round(rng.uniform(0.0, 0.004), 4)
    led_i = max(0.0, led_i)
    led_p = round(led_v * led_i, 3)

    # 12V 4-wire PWM Fan model: ~12.0V bus, ~0.06A idle electronics + curve up to ~0.42A (~5W)
    fan_v = round(12.02 - 0.015 * (fan_speed / 100.0) + rng.uniform(-0.04, 0.04), 3)
    if fan_on and fan_speed > 0:
        fan_i = round(0.06 + 0.36 * ((fan_speed / 100.0) ** 1.3) + rng.uniform(-0.01, 0.01), 4)
    else:
        fan_i = round(rng.uniform(0.0, 0.005), 4)
    fan_i = max(0.0, fan_i)
    fan_p = round(fan_v * fan_i, 3)

    gt_anom = 0
    if inject_anomaly:
        gt_anom = 1
        if tick % 2 == 0:
            # Simulated LED driver fault / excessive current draw
            led_i = round(led_i + 0.85, 4)
            led_p = round(led_v * led_i, 3)
        else:
            # Simulated Fan rotor obstruction / stall draw
            fan_i = round(fan_i + 0.55, 4)
            fan_p = round(fan_v * fan_i, 3)

    return ReadingIn(
        device_id="demo_esp32_sim",
        timestamp=ts_iso,
        data_source="demo",
        led_voltage=led_v,
        led_current=led_i,
        led_power=led_p,
        fan_voltage=fan_v,
        fan_current=fan_i,
        fan_power=fan_p,
        led_on=led_on,
        led_brightness=led_brightness,
        fan_on=fan_on,
        fan_speed_cmd=fan_speed,
        temperature=temp,
        humidity=hum,
        occupancy=occ,
        moving_target=moving,
        stationary_target=stationary,
        detection_distance_cm=dist,
        led_mode=control_state.get("led_mode", "auto"),
        fan_mode=control_state.get("fan_mode", "auto"),
        wifi_rssi=rng.randint(-58, -42),
        sensor_status=SensorStatusPayload(
            ina219_led="OK", ina219_fan="OK", ld2410c="OK", dht22="OK"
        ),
        ground_truth_anomaly=gt_anom,
    )


class DemoSimulatorRunner:
    """Background thread emitting simulated demo readings every ~2.5 seconds."""

    def __init__(self, ingest_callback: Callable[[ReadingIn], Dict[str, Any]]) -> None:
        self._ingest = ingest_callback
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._tick = 0
        self._inject_next_anomaly = False
        self.running = False

    def start(self, interval_sec: float = 2.5) -> None:
        if self.running:
            return
        self._stop_event.clear()
        self.running = True
        self._thread = threading.Thread(
            target=self._loop, args=(interval_sec,), daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self.running = False

    def trigger_anomaly_once(self) -> None:
        self._inject_next_anomaly = True

    def _loop(self, interval_sec: float) -> None:
        while not self._stop_event.is_set():
            try:
                state = get_control_state()
                ts_iso = datetime.now(timezone.utc).isoformat()
                anom = self._inject_next_anomaly
                self._inject_next_anomaly = False
                reading = generate_realistic_reading(
                    ts_iso=ts_iso,
                    control_state=state,
                    tick=self._tick,
                    inject_anomaly=anom,
                )
                self._ingest(reading)
                self._tick += 1
            except Exception:
                pass
            self._stop_event.wait(interval_sec)


def seed_demo_dataset(
    ingest_callback: Callable[[ReadingIn], Dict[str, Any]],
    num_points: int = 120,
    include_experiments: bool = True,
) -> Dict[str, Any]:
    """Seed clearly-labeled historical demo readings & optional comparable demo experiments."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=num_points)
    rng = random.Random(42)

    seeded = 0
    anomaly_count = 0

    for i in range(num_points):
        ts = (start + timedelta(seconds=i * 30)).isoformat()
        occ = (i % 24) < 16
        moving = occ and (i % 6 < 3)
        stationary = occ and not moving
        temp = round(25.5 + 4.0 * math.sin(i / 14.0) + rng.uniform(-0.2, 0.2), 2)
        hum = round(52.0 + 3.5 * math.cos(i / 18.0), 2)

        led_on = occ
        led_b = 80 if occ else 0
        fan_on = temp >= 25.5
        fan_s = int(min(100, max(30, 30 + (temp - 25.0) * 8.5))) if fan_on else 0

        led_v = round(12.04 + rng.uniform(-0.03, 0.03), 3)
        led_i = round((led_b / 100.0) * 0.98 + rng.uniform(-0.01, 0.01), 4) if led_on else 0.002
        fan_v = round(12.01 + rng.uniform(-0.03, 0.03), 3)
        fan_i = round(0.06 + 0.36 * ((fan_s / 100.0) ** 1.3) + rng.uniform(-0.01, 0.01), 4) if fan_on else 0.003

        is_anom = 1 if (i in (28, 64, 95, 108)) else 0
        if is_anom:
            anomaly_count += 1
            if i % 2 == 0:
                led_i = round(led_i + 0.85, 4)
            else:
                fan_i = round(fan_i + 0.55, 4)

        reading = ReadingIn(
            device_id="demo_esp32_sim",
            timestamp=ts,
            data_source="demo",
            led_voltage=led_v,
            led_current=led_i,
            led_power=round(led_v * led_i, 3),
            fan_voltage=fan_v,
            fan_current=fan_i,
            fan_power=round(fan_v * fan_i, 3),
            led_on=led_on,
            led_brightness=led_b,
            fan_on=fan_on,
            fan_speed_cmd=fan_s,
            temperature=temp,
            humidity=hum,
            occupancy=occ,
            moving_target=moving,
            stationary_target=stationary,
            detection_distance_cm=rng.randint(90, 210) if occ else 0,
            led_mode="auto",
            fan_mode="auto",
            wifi_rssi=rng.randint(-55, -45),
            sensor_status=SensorStatusPayload(),
            ground_truth_anomaly=is_anom,
        )
        ingest_callback(reading)
        seeded += 1

    if include_experiments:
        with db_session() as conn:
            existing = conn.execute(
                "SELECT COUNT(*) AS c FROM experimental_records WHERE data_source = 'demo'"
            ).fetchone()
            if existing and int(existing["c"]) == 0:
                t0 = (now - timedelta(hours=2)).isoformat()
                t1 = (now - timedelta(hours=1)).isoformat()
                t2 = now.isoformat()
                conn.execute(
                    """
                    INSERT INTO experimental_records (
                        experiment_name, mode_type, data_source, start_time, end_time,
                        duration_hours, led_energy_wh, fan_energy_wh, total_energy_wh,
                        occupied_ratio, avg_temp_c, notes, created_at
                    ) VALUES
                    ('[DEMO] Baseline Always-ON Run', 'baseline', 'demo', ?, ?, 1.0, 9.6, 4.2, 13.8, 0.55, 28.4, 'Clearly labeled demo baseline reference run', ?),
                    ('[DEMO] Adaptive mmWave + Temp Run', 'adaptive', 'demo', ?, ?, 1.0, 5.4, 2.7, 8.1, 0.55, 28.4, 'Clearly labeled demo adaptive reference run', ?)
                    """,
                    (t0, t1, now.isoformat(), t1, t2, now.isoformat()),
                )

    return {
        "seeded_records": seeded,
        "labeled_anomalies": anomaly_count,
        "data_source": "demo",
    }
