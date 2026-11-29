"""Comprehensive automated test suite for WattWise backend, AI, DB, and exports.

Runnable via `python -m unittest tests/test_wattwise.py -v` or `pytest`.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import backend.config as cfg
import backend.database as db_mod
import backend.main as main_mod
from backend.ai_engine import WattWiseAIEngine


def _sample_reading(
    ts: str,
    data_source: str = "hardware",
    occupancy: bool | None = True,
    moving: bool | None = False,
    stationary: bool | None = True,
    temp: float | None = 28.0,
    led_power: float | None = 9.6,
    fan_power: float | None = 2.5,
    led_on: bool = True,
    led_b: int = 80,
    fan_on: bool = True,
    fan_s: int = 50,
    gt_anom: int | None = None,
):
    return {
        "device_id": "esp32_test",
        "timestamp": ts,
        "data_source": data_source,
        "led_voltage": 12.0 if led_power is not None else None,
        "led_current": round(led_power / 12.0, 4) if led_power is not None else None,
        "led_power": led_power,
        "fan_voltage": 12.0 if fan_power is not None else None,
        "fan_current": round(fan_power / 12.0, 4) if fan_power is not None else None,
        "fan_power": fan_power,
        "led_on": led_on,
        "led_brightness": led_b,
        "fan_on": fan_on,
        "fan_speed_cmd": fan_s,
        "temperature": temp,
        "humidity": 55.0 if temp is not None else None,
        "occupancy": occupancy,
        "moving_target": moving,
        "stationary_target": stationary,
        "detection_distance_cm": 135 if occupancy else 0,
        "wifi_rssi": -52,
        "ground_truth_anomaly": gt_anom,
    }


class TestWattWiseSuite(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self._tmp.name)
        self.db_file = tmp_path / "test_wattwise.db"
        self.models_dir = tmp_path / "models"
        self.models_dir.mkdir(parents=True, exist_ok=True)

        self._patches = [
            patch.object(cfg, "DB_PATH", self.db_file),
            patch.object(main_mod, "DB_PATH", self.db_file),
            patch.object(main_mod, "ai_engine", WattWiseAIEngine(models_dir=self.models_dir)),
        ]
        for p in self._patches:
            p.start()

        db_mod.init_db(self.db_file)
        self._tc_cm = TestClient(main_mod.app)
        self.client = self._tc_cm.__enter__()

    def tearDown(self) -> None:
        self._tc_cm.__exit__(None, None, None)
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def test_validation_rejects_impossible_values_and_empty_payload(self):
        r_empty = self.client.post("/readings", json={"device_id": "esp32"})
        self.assertEqual(r_empty.status_code, 422)

        bad = _sample_reading(datetime.now(timezone.utc).isoformat())
        bad["led_voltage"] = -5.0
        r_neg = self.client.post("/readings", json=bad)
        self.assertEqual(r_neg.status_code, 422)

    def test_dashboard_and_device_filtered_hardware_readings(self):
        dashboard = self.client.get("/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("WattWise | Device monitor", dashboard.text)

        payload = _sample_reading(datetime.now(timezone.utc).isoformat())
        self.client.post("/readings", json=payload)

        matching = self.client.get(
            "/latest", params={"source": "hardware", "device_id": "esp32_test"}
        )
        self.assertEqual(matching.json()["reading"]["device_id"], "esp32_test")

        missing = self.client.get(
            "/latest", params={"source": "hardware", "device_id": "other_device"}
        )
        self.assertIsNone(missing.json()["reading"])

    def test_missing_sensor_not_treated_as_zero_and_health_reported(self):
        now = datetime.now(timezone.utc).isoformat()
        payload = _sample_reading(now, temp=None)
        payload["sensor_status"] = {
            "ina219_led": "OK",
            "ina219_fan": "OK",
            "ld2410c": "OK",
            "dht22": "ERROR",
        }
        resp = self.client.post("/readings", json=payload)
        self.assertEqual(resp.status_code, 200)

        latest = self.client.get("/latest").json()
        self.assertIsNone(latest["reading"]["temperature"])
        self.assertIsNone(latest["reading"]["humidity"])

        health = self.client.get("/health").json()
        self.assertEqual(health["components"]["dht22"]["status"], "ERROR")
        self.assertEqual(health["components"]["ina219_led"]["status"], "OK")
        self.assertEqual(health["components"]["sqlite"]["status"], "OK")

    def test_stationary_occupancy_holds_light_until_absence_delay(self):
        t0 = datetime.now(timezone.utc)
        self.client.post(
            "/control",
            json={
                "source": "user",
                "led_mode": "auto",
                "fan_mode": "auto",
                "absence_delay_sec": 10,
                "auto_led_brightness": 85,
                "dimmed_led_brightness": 0,
            },
        )

        # Stationary occupant -> LED remains ON at 85%
        r1 = self.client.post(
            "/readings",
            json=_sample_reading(t0.isoformat(), occupancy=True, moving=False, stationary=True),
        )
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()["commands"]["led_on"])
        self.assertEqual(r1.json()["commands"]["led_brightness"], 85)

        # 5s absent (< 10s delay) -> LED remains ON
        r2 = self.client.post(
            "/readings",
            json=_sample_reading(
                (t0 + timedelta(seconds=5)).isoformat(),
                occupancy=False,
                moving=False,
                stationary=False,
            ),
        )
        self.assertTrue(r2.json()["commands"]["led_on"])
        self.assertEqual(r2.json()["commands"]["led_brightness"], 85)

        # 12s absent (>= 10s delay) -> LED turns OFF
        r3 = self.client.post(
            "/readings",
            json=_sample_reading(
                (t0 + timedelta(seconds=12)).isoformat(),
                occupancy=False,
                moving=False,
                stationary=False,
            ),
        )
        self.assertFalse(r3.json()["commands"]["led_on"])
        self.assertEqual(r3.json()["commands"]["led_brightness"], 0)

    def test_manual_override_priority_and_confirmed_vs_requested_separation(self):
        now = datetime.now(timezone.utc).isoformat()
        self.client.post(
            "/control",
            json={"source": "user", "led_mode": "manual", "led_on": True, "led_brightness": 60},
        )
        resp = self.client.post(
            "/readings",
            json=_sample_reading(
                now, occupancy=False, moving=False, stationary=False, led_on=False, led_b=0
            ),
        )
        self.assertTrue(resp.json()["commands"]["led_on"])
        self.assertEqual(resp.json()["commands"]["led_brightness"], 60)

        ctrl = self.client.get("/control/status").json()
        self.assertTrue(ctrl["requested"]["led_on"])
        self.assertEqual(ctrl["requested"]["led_brightness"], 60)
        self.assertFalse(ctrl["confirmed"]["led_on"])
        self.assertEqual(ctrl["confirmed"]["led_brightness"], 0)

    def test_hardware_replaces_demo_automatically(self):
        t0 = datetime.now(timezone.utc)
        seed_resp = self.client.post("/demo/seed?num_points=40")
        self.assertEqual(seed_resp.status_code, 200)
        self.assertTrue(self.client.get("/latest").json()["is_demo"])

        self.client.post("/readings", json=_sample_reading(t0.isoformat(), data_source="hardware"))
        latest = self.client.get("/latest").json()
        self.assertFalse(latest["is_demo"])
        self.assertEqual(latest["active_source"], "hardware")
        self.assertTrue(latest["esp32_connected"])

    def test_ai_not_trained_initially_then_trains_and_evaluates_real_metrics(self):
        ai_before = self.client.get("/ai/predictions").json()
        self.assertFalse(ai_before["is_trained"])
        self.assertEqual(ai_before["model_status"], "not_trained")
        self.assertIsNone(ai_before["metadata"]["led_mae"])

        alerts_before = self.client.get("/ai/alerts").json()
        self.assertFalse(alerts_before["is_trained"])
        self.assertIsNone(alerts_before["precision"])

        self.client.post("/demo/seed?num_points=45")
        train_resp = self.client.post(
            "/ai/train",
            json={"data_source": "demo", "contamination": 0.08, "min_records": 30},
        )
        self.assertEqual(train_resp.status_code, 200)
        train_data = train_resp.json()
        self.assertEqual(train_data["status"], "trained")
        self.assertIsNotNone(train_data["led_mae"])
        self.assertIsNotNone(train_data["fan_rmse"])
        self.assertTrue(train_data["anomaly_evaluated"])
        self.assertIsNotNone(train_data["anomaly_f1"])

        anom_resp = self.client.post("/demo/anomaly")
        self.assertEqual(anom_resp.status_code, 200)
        self.assertIsNotNone(anom_resp.json()["ai"])

    def test_analytics_requires_experiments_for_savings_then_computes_real_savings(self):
        t0 = datetime.now(timezone.utc) - timedelta(minutes=20)
        a0 = self.client.get("/analytics").json()
        self.assertFalse(a0["experiments"]["savings_available"])
        self.assertIsNone(a0["experiments"]["energy_saving_pct"])

        for i in range(5):
            self.client.post(
                "/readings",
                json=_sample_reading(
                    (t0 + timedelta(seconds=i * 30)).isoformat(),
                    led_power=12.0,
                    fan_power=5.0,
                ),
            )
        t_mid = t0 + timedelta(minutes=10)
        for i in range(5):
            self.client.post(
                "/readings",
                json=_sample_reading(
                    (t_mid + timedelta(seconds=i * 30)).isoformat(),
                    led_power=6.0,
                    fan_power=2.5,
                ),
            )

        self.client.post(
            "/experiments",
            json={
                "experiment_name": "Baseline Run",
                "mode_type": "baseline",
                "data_source": "hardware",
                "start_time": t0.isoformat(),
                "end_time": (t0 + timedelta(minutes=5)).isoformat(),
            },
        )
        self.client.post(
            "/experiments",
            json={
                "experiment_name": "Adaptive Run",
                "mode_type": "adaptive",
                "data_source": "hardware",
                "start_time": t_mid.isoformat(),
                "end_time": (t_mid + timedelta(minutes=5)).isoformat(),
            },
        )

        a1 = self.client.get("/analytics?source=hardware").json()
        self.assertTrue(a1["experiments"]["savings_available"])
        self.assertAlmostEqual(a1["experiments"]["energy_saving_pct"], 50.0, delta=1.0)

    def test_report_exports_csv_png_pdf(self):
        from frontend.report_export import (
            generate_matplotlib_charts_png,
            generate_pdf_report,
            readings_to_csv_bytes,
        )

        self.client.post("/demo/seed?num_points=40")
        hist = self.client.get("/history?period=all&source=demo").json()
        analytics = self.client.get("/analytics?source=demo").json()
        alerts = self.client.get("/ai/alerts?source=demo").json()["all_alerts"]

        csv_bytes = readings_to_csv_bytes(hist["readings"])
        self.assertIn(b"led_power", csv_bytes)

        pngs = generate_matplotlib_charts_png(hist["readings"], analytics)
        self.assertGreaterEqual(len(pngs), 2)
        for data in pngs.values():
            self.assertEqual(data[:4], b"\x89PNG")

        pdf_bytes = generate_pdf_report(
            "2026-11-22", "2026-11-29", "DEMO", hist["readings"], analytics, alerts
        )
        self.assertEqual(pdf_bytes[:4], b"%PDF")


if __name__ == "__main__":
    unittest.main()
