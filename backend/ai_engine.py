"""Scikit-learn AI engine for WattWise: Random Forest Regression & Isolation Forest.

Models are persisted via Joblib. No fabricated accuracy metrics or fake predictions
are ever returned; when models are untrained or unevaluated, explicit status is reported.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.metrics import (
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from backend.config import MODELS_DIR


class WattWiseAIEngine:
    """Manages training, Joblib persistence, evaluation, and inference for WattWise AI."""

    def __init__(self, models_dir: Path = MODELS_DIR) -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)

        self.rf_led_path = self.models_dir / "rf_led_power.joblib"
        self.rf_fan_path = self.models_dir / "rf_fan_power.joblib"
        self.iso_path = self.models_dir / "isolation_forest.joblib"
        self.scaler_path = self.models_dir / "anomaly_scaler.joblib"
        self.meta_path = self.models_dir / "model_metadata.joblib"

        self.rf_led: Optional[RandomForestRegressor] = None
        self.rf_fan: Optional[RandomForestRegressor] = None
        self.iso_forest: Optional[IsolationForest] = None
        self.scaler: Optional[StandardScaler] = None
        self.metadata: Dict[str, Any] = self._default_metadata()

        self.load_models()

    @staticmethod
    def _default_metadata() -> Dict[str, Any]:
        return {
            "status": "not_trained",
            "model_version": None,
            "trained_at": None,
            "data_source": None,
            "training_records": 0,
            "test_records": 0,
            "led_mae": None,
            "led_rmse": None,
            "fan_mae": None,
            "fan_rmse": None,
            "anomaly_evaluated": False,
            "eval_records": 0,
            "anomaly_precision": None,
            "anomaly_recall": None,
            "anomaly_f1": None,
            "contamination": None,
            "feature_columns_led": [
                "led_brightness",
                "led_on",
                "occupancy",
                "temperature",
                "humidity",
                "hour_of_day",
            ],
            "feature_columns_fan": [
                "fan_speed_cmd",
                "fan_on",
                "temperature",
                "humidity",
                "occupancy",
                "hour_of_day",
            ],
        }

    def load_models(self) -> bool:
        """Load persisted Joblib models and metadata if all artifacts exist."""
        paths = [
            self.rf_led_path,
            self.rf_fan_path,
            self.iso_path,
            self.scaler_path,
            self.meta_path,
        ]
        if all(p.exists() for p in paths):
            try:
                self.rf_led = joblib.load(self.rf_led_path)
                self.rf_fan = joblib.load(self.rf_fan_path)
                self.iso_forest = joblib.load(self.iso_path)
                self.scaler = joblib.load(self.scaler_path)
                self.metadata = joblib.load(self.meta_path)
                return True
            except Exception:
                self.rf_led = None
                self.rf_fan = None
                self.iso_forest = None
                self.scaler = None
                self.metadata = self._default_metadata()
                return False
        self.metadata = self._default_metadata()
        return False

    @property
    def is_trained(self) -> bool:
        return (
            self.rf_led is not None
            and self.rf_fan is not None
            and self.iso_forest is not None
            and self.scaler is not None
            and self.metadata.get("status") == "trained"
        )

    @staticmethod
    def _extract_hour(ts: str) -> int:
        try:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            return dt.hour
        except ValueError:
            return 12

    def _prepare_dataframe(self, rows: List[Dict[str, Any]]) -> pd.DataFrame:
        df = pd.DataFrame(rows)
        if df.empty:
            return df

        df["hour_of_day"] = df["timestamp"].apply(self._extract_hour)
        numeric_cols = [
            "led_power",
            "fan_power",
            "led_brightness",
            "led_on",
            "fan_speed_cmd",
            "fan_on",
            "temperature",
            "humidity",
            "occupancy",
        ]
        for col in numeric_cols:
            if col not in df.columns:
                df[col] = np.nan
            df[col] = pd.to_numeric(df[col], errors="coerce")

        # Require essential non-null values for valid ML rows (never coerce missing sensor data to 0)
        required = [
            "led_power",
            "fan_power",
            "led_brightness",
            "led_on",
            "fan_speed_cmd",
            "fan_on",
            "temperature",
            "humidity",
            "occupancy",
        ]
        df = df.dropna(subset=required).copy()
        return df

    def train(
        self,
        conn: sqlite3.Connection,
        data_source: str = "all",
        contamination: float = 0.05,
        min_records: int = 30,
    ) -> Dict[str, Any]:
        """Train Random Forest Regressors & Isolation Forest on stored SQLite readings."""
        if data_source in ("hardware", "demo"):
            raw_rows = conn.execute(
                "SELECT * FROM readings WHERE data_source = ? ORDER BY timestamp ASC",
                (data_source,),
            ).fetchall()
        else:
            raw_rows = conn.execute(
                "SELECT * FROM readings ORDER BY timestamp ASC"
            ).fetchall()

        df = self._prepare_dataframe([dict(r) for r in raw_rows])
        if len(df) < min_records:
            return {
                "success": False,
                "status": "not_trained",
                "message": (
                    f"Insufficient complete records for training: found {len(df)} valid records, "
                    f"need at least {min_records}."
                ),
                "available_records": int(len(df)),
            }

        # Filter out known anomalies when training baseline regression models if labeled
        if "ground_truth_anomaly" in df.columns:
            normal_df = df[df["ground_truth_anomaly"].isna() | (df["ground_truth_anomaly"] == 0)]
            if len(normal_df) >= min_records:
                reg_df = normal_df
            else:
                reg_df = df
        else:
            reg_df = df

        led_features = self.metadata["feature_columns_led"]
        fan_features = self.metadata["feature_columns_fan"]

        X_led = reg_df[led_features].values
        y_led = reg_df["led_power"].values
        X_fan = reg_df[fan_features].values
        y_fan = reg_df["fan_power"].values

        (
            X_led_train,
            X_led_test,
            y_led_train,
            y_led_test,
            X_fan_train,
            X_fan_test,
            y_fan_train,
            y_fan_test,
        ) = train_test_split(
            X_led, y_led, X_fan, y_fan, test_size=0.2, random_state=42
        )

        rf_led = RandomForestRegressor(
            n_estimators=120, max_depth=10, random_state=42, n_jobs=-1
        )
        rf_led.fit(X_led_train, y_led_train)
        pred_led_test = rf_led.predict(X_led_test)
        led_mae = float(mean_absolute_error(y_led_test, pred_led_test))
        led_rmse = float(np.sqrt(mean_squared_error(y_led_test, pred_led_test)))

        rf_fan = RandomForestRegressor(
            n_estimators=120, max_depth=10, random_state=42, n_jobs=-1
        )
        rf_fan.fit(X_fan_train, y_fan_train)
        pred_fan_test = rf_fan.predict(X_fan_test)
        fan_mae = float(mean_absolute_error(y_fan_test, pred_fan_test))
        fan_rmse = float(np.sqrt(mean_squared_error(y_fan_test, pred_fan_test)))

        # Compute residual features on full regression df for Isolation Forest
        df_iso = df.copy()
        df_iso["pred_led"] = rf_led.predict(df_iso[led_features].values)
        df_iso["pred_fan"] = rf_fan.predict(df_iso[fan_features].values)
        df_iso["led_residual"] = df_iso["led_power"] - df_iso["pred_led"]
        df_iso["fan_residual"] = df_iso["fan_power"] - df_iso["pred_fan"]

        iso_cols = [
            "led_power",
            "fan_power",
            "led_brightness",
            "fan_speed_cmd",
            "temperature",
            "occupancy",
            "led_residual",
            "fan_residual",
        ]

        # Fit Isolation Forest on non-labeled or normal-heavy readings
        fit_iso_df = reg_df.copy()
        fit_iso_df["pred_led"] = rf_led.predict(fit_iso_df[led_features].values)
        fit_iso_df["pred_fan"] = rf_fan.predict(fit_iso_df[fan_features].values)
        fit_iso_df["led_residual"] = fit_iso_df["led_power"] - fit_iso_df["pred_led"]
        fit_iso_df["fan_residual"] = fit_iso_df["fan_power"] - fit_iso_df["pred_fan"]

        scaler = StandardScaler()
        X_iso_scaled = scaler.fit_transform(fit_iso_df[iso_cols].values)

        iso_forest = IsolationForest(
            n_estimators=150,
            contamination=contamination,
            random_state=42,
        )
        iso_forest.fit(X_iso_scaled)

        # Evaluate Precision, Recall, F1 ONLY if real ground_truth_anomaly labels exist
        anomaly_evaluated = False
        eval_count = 0
        precision_val: Optional[float] = None
        recall_val: Optional[float] = None
        f1_val: Optional[float] = None

        if "ground_truth_anomaly" in df_iso.columns:
            labeled = df_iso[df_iso["ground_truth_anomaly"].notna()].copy()
            if len(labeled) >= 5 and labeled["ground_truth_anomaly"].nunique() >= 2:
                X_eval_scaled = scaler.transform(labeled[iso_cols].values)
                raw_preds = iso_forest.predict(X_eval_scaled)
                y_pred = np.where(raw_preds == -1, 1, 0)
                y_true = labeled["ground_truth_anomaly"].astype(int).values
                precision_val = round(float(precision_score(y_true, y_pred, zero_division=0)), 4)
                recall_val = round(float(recall_score(y_true, y_pred, zero_division=0)), 4)
                f1_val = round(float(f1_score(y_true, y_pred, zero_division=0)), 4)
                anomaly_evaluated = True
                eval_count = int(len(labeled))

        model_version = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")
        metadata = {
            "status": "trained",
            "model_version": model_version,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "data_source": data_source,
            "training_records": int(len(X_led_train)),
            "test_records": int(len(X_led_test)),
            "total_records_used": int(len(reg_df)),
            "led_mae": round(led_mae, 4),
            "led_rmse": round(led_rmse, 4),
            "fan_mae": round(fan_mae, 4),
            "fan_rmse": round(fan_rmse, 4),
            "anomaly_evaluated": anomaly_evaluated,
            "eval_records": eval_count,
            "anomaly_precision": precision_val,
            "anomaly_recall": recall_val,
            "anomaly_f1": f1_val,
            "contamination": contamination,
            "feature_columns_led": led_features,
            "feature_columns_fan": fan_features,
            "iso_columns": iso_cols,
        }

        joblib.dump(rf_led, self.rf_led_path)
        joblib.dump(rf_fan, self.rf_fan_path)
        joblib.dump(iso_forest, self.iso_path)
        joblib.dump(scaler, self.scaler_path)
        joblib.dump(metadata, self.meta_path)

        self.rf_led = rf_led
        self.rf_fan = rf_fan
        self.iso_forest = iso_forest
        self.scaler = scaler
        self.metadata = metadata

        return {"success": True, **metadata}

    def backfill_recent_predictions(
        self, conn: sqlite3.Connection, data_source: str = "all", limit: int = 100
    ) -> int:
        """Run inference on recent historical readings so prediction history is populated immediately after training."""
        if not self.is_trained:
            return 0
        if data_source in ("hardware", "demo"):
            rows = conn.execute(
                """
                SELECT * FROM readings WHERE data_source = ?
                ORDER BY timestamp DESC, id DESC LIMIT ?
                """,
                (data_source, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM readings ORDER BY timestamp DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()

        inserted = 0
        for row in reversed(rows):
            d = dict(row)
            existing = conn.execute(
                "SELECT id FROM ai_predictions WHERE reading_id = ? AND model_version = ?",
                (d["id"], self.metadata.get("model_version")),
            ).fetchone()
            if existing:
                continue
            res = self.predict_and_detect(d)
            if res is None:
                continue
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
                    d["timestamp"],
                    d["id"],
                    d["data_source"],
                    res["predicted_led_power"],
                    res["actual_led_power"],
                    res["led_error"],
                    res["predicted_fan_power"],
                    res["actual_fan_power"],
                    res["fan_error"],
                    res["anomaly_score"],
                    int(res["is_anomaly"]),
                    res["affected_appliance"],
                    res["model_version"],
                ),
            )
            if res["is_anomaly"]:
                conn.execute(
                    """
                    INSERT INTO alerts (
                        timestamp, reading_id, data_source, alert_type, severity,
                        appliance, anomaly_score, title, reason, acknowledged
                    ) VALUES (?, ?, ?, 'ai_anomaly', 'critical', ?, ?, ?, ?, 0)
                    """,
                    (
                        d["timestamp"],
                        d["id"],
                        d["data_source"],
                        res["affected_appliance"],
                        res["anomaly_score"],
                        f"Power Anomaly Detected ({res['affected_appliance']})",
                        res["reason"] or "Unusual power consumption pattern detected",
                    ),
                )
            inserted += 1
        return inserted

    def predict_and_detect(
        self, reading: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Run RF power prediction and Isolation Forest anomaly scoring on one reading."""
        if not self.is_trained:
            return None

        required = [
            "led_power",
            "fan_power",
            "led_brightness",
            "led_on",
            "fan_speed_cmd",
            "fan_on",
            "temperature",
            "humidity",
            "occupancy",
        ]
        if any(reading.get(k) is None for k in required):
            return None

        hour = self._extract_hour(reading.get("timestamp", ""))

        X_led = np.array(
            [
                [
                    float(reading["led_brightness"]),
                    float(int(bool(reading["led_on"]))),
                    float(int(bool(reading["occupancy"]))),
                    float(reading["temperature"]),
                    float(reading["humidity"]),
                    float(hour),
                ]
            ]
        )
        X_fan = np.array(
            [
                [
                    float(reading["fan_speed_cmd"]),
                    float(int(bool(reading["fan_on"]))),
                    float(reading["temperature"]),
                    float(reading["humidity"]),
                    float(reading["occupancy"]),
                    float(hour),
                ]
            ]
        )

        pred_led = max(0.0, float(self.rf_led.predict(X_led)[0]))
        pred_fan = max(0.0, float(self.rf_fan.predict(X_fan)[0]))
        actual_led = float(reading["led_power"])
        actual_fan = float(reading["fan_power"])
        led_err = actual_led - pred_led
        fan_err = actual_fan - pred_fan

        X_iso = np.array(
            [
                [
                    actual_led,
                    actual_fan,
                    float(reading["led_brightness"]),
                    float(reading["fan_speed_cmd"]),
                    float(reading["temperature"]),
                    float(int(bool(reading["occupancy"]))),
                    led_err,
                    fan_err,
                ]
            ]
        )
        X_iso_scaled = self.scaler.transform(X_iso)
        raw_pred = int(self.iso_forest.predict(X_iso_scaled)[0])
        # decision_function: higher is normal, negative is anomalous; invert so higher = more anomalous
        decision = float(self.iso_forest.decision_function(X_iso_scaled)[0])
        anomaly_score = round(-decision, 4)
        is_anomaly = raw_pred == -1

        affected_appliance: Optional[str] = None
        reason: Optional[str] = None

        if is_anomaly:
            affected, reason = self._diagnose_anomaly(
                actual_led=actual_led,
                pred_led=pred_led,
                led_err=led_err,
                led_on=bool(reading["led_on"]),
                led_brightness=int(reading["led_brightness"]),
                actual_fan=actual_fan,
                pred_fan=pred_fan,
                fan_err=fan_err,
                fan_on=bool(reading["fan_on"]),
                fan_speed=int(reading["fan_speed_cmd"]),
                temp=float(reading["temperature"]),
            )
            affected_appliance = affected

        return {
            "predicted_led_power": round(pred_led, 3),
            "actual_led_power": round(actual_led, 3),
            "led_error": round(led_err, 3),
            "predicted_fan_power": round(pred_fan, 3),
            "actual_fan_power": round(actual_fan, 3),
            "fan_error": round(fan_err, 3),
            "anomaly_score": anomaly_score,
            "is_anomaly": is_anomaly,
            "affected_appliance": affected_appliance,
            "reason": reason,
            "model_version": self.metadata.get("model_version"),
        }

    @staticmethod
    def _diagnose_anomaly(
        actual_led: float,
        pred_led: float,
        led_err: float,
        led_on: bool,
        led_brightness: int,
        actual_fan: float,
        pred_fan: float,
        fan_err: float,
        fan_on: bool,
        fan_speed: int,
        temp: float,
    ) -> Tuple[str, str]:
        led_abs = abs(led_err)
        fan_abs = abs(fan_err)

        reasons: List[str] = []
        affected_parts: List[str] = []

        if led_abs >= 0.8 and led_abs >= fan_abs * 0.5:
            affected_parts.append("LED Strip")
            if not led_on and actual_led > 0.5:
                reasons.append(
                    f"LED drawing {actual_led:.2f}W despite OFF command (possible MOSFET leakage)"
                )
            elif led_err > 0:
                reasons.append(
                    f"LED power {actual_led:.2f}W exceeds expected {pred_led:.2f}W at {led_brightness}% brightness (+{led_err:.2f}W)"
                )
            else:
                reasons.append(
                    f"LED power {actual_led:.2f}W below expected {pred_led:.2f}W at {led_brightness}% brightness ({led_err:.2f}W)"
                )

        if fan_abs >= 0.6 and fan_abs >= led_abs * 0.5:
            affected_parts.append("PWM Fan")
            if not fan_on and actual_fan > 0.4:
                reasons.append(
                    f"Fan drawing {actual_fan:.2f}W while commanded OFF"
                )
            elif fan_err > 0:
                reasons.append(
                    f"Fan power {actual_fan:.2f}W exceeds expected {pred_fan:.2f}W at {fan_speed}% PWM (possible rotor drag/obstruction)"
                )
            else:
                reasons.append(
                    f"Fan power {actual_fan:.2f}W below expected {pred_fan:.2f}W at {fan_speed}% PWM"
                )

        if not affected_parts:
            affected_parts.append("System Load")
            reasons.append(
                f"Unusual combined operating point (LED {actual_led:.2f}W, Fan {actual_fan:.2f}W, Temp {temp:.1f}°C)"
            )

        return ", ".join(affected_parts), "; ".join(reasons)

    def get_recommendations(self, conn: sqlite3.Connection, data_source: str = "all") -> List[Dict[str, str]]:
        """Generate grounded AI recommendations based strictly on measured DB records."""
        recs: List[Dict[str, str]] = []

        if not self.is_trained:
            count_row = conn.execute("SELECT COUNT(*) AS c FROM readings").fetchone()
            total_rows = int(count_row["c"]) if count_row else 0
            recs.append(
                {
                    "category": "Model Training",
                    "priority": "info",
                    "title": "AI Models Not Yet Trained",
                    "detail": (
                        f"Currently {total_rows} telemetry records are stored in SQLite. "
                        "Collect at least 30 complete readings (via ESP32 or Demo Mode) and click "
                        "'Train AI Models' to enable Random Forest power predictions and Isolation Forest anomaly detection."
                    ),
                }
            )
            return recs

        where_clause = ""
        params: Tuple[Any, ...] = ()
        if data_source in ("hardware", "demo"):
            where_clause = "WHERE data_source = ?"
            params = (data_source,)

        # Check recent unoccupied power waste
        unocc_row = conn.execute(
            f"""
            SELECT COUNT(*) AS cnt,
                   AVG(COALESCE(led_power, 0) + COALESCE(fan_power, 0)) AS avg_w
            FROM readings
            {where_clause + ' AND ' if where_clause else 'WHERE '}
            occupancy = 0 AND (led_power > 0.5 OR fan_power > 0.5)
            """,
            params,
        ).fetchone()
        if unocc_row and unocc_row["cnt"] and int(unocc_row["cnt"]) >= 5:
            recs.append(
                {
                    "category": "Occupancy Optimization",
                    "priority": "warning",
                    "title": "Active Loads Detected During Unoccupied Periods",
                    "detail": (
                        f"{int(unocc_row['cnt'])} readings showed loads drawing an average of "
                        f"{float(unocc_row['avg_w']):.2f} W while the room was unoccupied. "
                        "Verify manual overrides or shorten the absence delay on the Occupancy & Automation page."
                    ),
                }
            )

        # Check recent anomaly alerts
        anom_rows = conn.execute(
            f"""
            SELECT appliance, COUNT(*) AS cnt
            FROM alerts
            {where_clause + ' AND ' if where_clause else 'WHERE '}
            alert_type = 'ai_anomaly' AND acknowledged = 0
            GROUP BY appliance
            ORDER BY cnt DESC
            """,
            params,
        ).fetchall()
        for ar in anom_rows:
            app_name = ar["appliance"] or "Appliance"
            recs.append(
                {
                    "category": "Anomaly Investigation",
                    "priority": "critical",
                    "title": f"Unresolved Anomaly Pattern on {app_name}",
                    "detail": (
                        f"Isolation Forest flagged {int(ar['cnt'])} unacknowledged anomalous reading(s) "
                        f"involving {app_name}. Inspect wiring, shunt connections, and mechanical load."
                    ),
                }
            )

        # Check positive regression tracking accuracy
        pred_row = conn.execute(
            f"""
            SELECT AVG(ABS(led_error)) AS avg_led_err, AVG(ABS(fan_error)) AS avg_fan_err, COUNT(*) AS n
            FROM ai_predictions
            {where_clause}
            """,
            params,
        ).fetchone()
        if pred_row and pred_row["n"] and int(pred_row["n"]) > 0:
            recs.append(
                {
                    "category": "Model Performance",
                    "priority": "success",
                    "title": "Live Prediction Tracking Active",
                    "detail": (
                        f"Across {int(pred_row['n'])} live inference samples, mean absolute prediction "
                        f"deviation is {float(pred_row['avg_led_err']):.3f} W (LED) and "
                        f"{float(pred_row['avg_fan_err']):.3f} W (Fan)."
                    ),
                }
            )

        if not self.metadata.get("anomaly_evaluated"):
            recs.append(
                {
                    "category": "Evaluation Readiness",
                    "priority": "info",
                    "title": "Label Fault Test Samples for Precision/Recall/F1",
                    "detail": (
                        "Isolation Forest is trained and scoring live anomalies, but Precision, Recall, "
                        "and F1-score require labeled ground-truth test samples (normal vs fault) before "
                        "evaluation metrics can be reported."
                    ),
                }
            )

        return recs
