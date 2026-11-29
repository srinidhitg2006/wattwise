"""Pydantic schemas and strict validation for WattWise API payloads."""

from __future__ import annotations

import math
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.config import (
    MAX_CURRENT_A,
    MAX_DISTANCE_CM,
    MAX_HUMIDITY_PCT,
    MAX_POWER_W,
    MAX_TEMP_C,
    MAX_VOLTAGE_V,
    MIN_HUMIDITY_PCT,
    MIN_TEMP_C,
)


def _check_finite_range(
    value: Optional[float],
    min_val: float,
    max_val: float,
    field_name: str,
) -> Optional[float]:
    if value is None:
        return None
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{field_name} must be a finite number or null")
    if value < min_val or value > max_val:
        raise ValueError(
            f"{field_name}={value} out of physical bounds [{min_val}, {max_val}]"
        )
    return round(float(value), 4)


class SensorStatusPayload(BaseModel):
    """Per-sensor health flags reported by ESP32."""

    ina219_led: Literal["OK", "ERROR", "MISSING"] = "OK"
    ina219_fan: Literal["OK", "ERROR", "MISSING"] = "OK"
    ld2410c: Literal["OK", "ERROR", "MISSING"] = "OK"
    dht22: Literal["OK", "ERROR", "MISSING"] = "OK"


class ReadingIn(BaseModel):
    """Incoming telemetry JSON payload from ESP32 (or Demo simulator)."""

    device_id: str = Field(default="esp32_01", min_length=1, max_length=64)
    timestamp: Optional[str] = None
    data_source: Literal["hardware", "demo"] = "hardware"

    # INA219 LED sensor (None if sensor read failed -> never coerced to 0)
    led_voltage: Optional[float] = None
    led_current: Optional[float] = None
    led_power: Optional[float] = None
    led_energy_wh: Optional[float] = None

    # INA219 Fan sensor
    fan_voltage: Optional[float] = None
    fan_current: Optional[float] = None
    fan_power: Optional[float] = None
    fan_energy_wh: Optional[float] = None

    # Confirmed actual appliance states from ESP32
    led_on: Optional[bool] = None
    led_brightness: Optional[int] = Field(default=None, ge=0, le=100)
    fan_on: Optional[bool] = None
    fan_speed_cmd: Optional[int] = Field(default=None, ge=0, le=100)

    # DHT22 / AM2302
    temperature: Optional[float] = None
    humidity: Optional[float] = None

    # HLK-LD2410C 24GHz mmWave sensor
    occupancy: Optional[bool] = None
    moving_target: Optional[bool] = None
    stationary_target: Optional[bool] = None
    detection_distance_cm: Optional[int] = Field(default=None, ge=0, le=MAX_DISTANCE_CM)

    # Control mode & Wi-Fi telemetry
    led_mode: Optional[Literal["auto", "manual"]] = None
    fan_mode: Optional[Literal["auto", "manual"]] = None
    wifi_rssi: Optional[int] = Field(default=None, ge=-120, le=0)

    # Optional explicit sensor status map
    sensor_status: Optional[SensorStatusPayload] = None

    # Optional experiment tag & ground truth for evaluation runs
    experiment_tag: Optional[Literal["baseline", "adaptive"]] = None
    ground_truth_anomaly: Optional[int] = Field(default=None, ge=0, le=1)

    @field_validator("led_voltage", "fan_voltage")
    @classmethod
    def validate_voltage(cls, v: Optional[float], info: Any) -> Optional[float]:
        return _check_finite_range(v, 0.0, MAX_VOLTAGE_V, info.field_name)

    @field_validator("led_current", "fan_current")
    @classmethod
    def validate_current(cls, v: Optional[float], info: Any) -> Optional[float]:
        return _check_finite_range(v, 0.0, MAX_CURRENT_A, info.field_name)

    @field_validator("led_power", "fan_power")
    @classmethod
    def validate_power(cls, v: Optional[float], info: Any) -> Optional[float]:
        return _check_finite_range(v, 0.0, MAX_POWER_W, info.field_name)

    @field_validator("led_energy_wh", "fan_energy_wh")
    @classmethod
    def validate_energy(cls, v: Optional[float], info: Any) -> Optional[float]:
        return _check_finite_range(v, 0.0, 1e7, info.field_name)

    @field_validator("temperature")
    @classmethod
    def validate_temperature(cls, v: Optional[float]) -> Optional[float]:
        return _check_finite_range(v, MIN_TEMP_C, MAX_TEMP_C, "temperature")

    @field_validator("humidity")
    @classmethod
    def validate_humidity(cls, v: Optional[float]) -> Optional[float]:
        return _check_finite_range(v, MIN_HUMIDITY_PCT, MAX_HUMIDITY_PCT, "humidity")

    @model_validator(mode="after")
    def require_at_least_one_sensor_field(self) -> "ReadingIn":
        sensor_fields = (
            self.led_voltage,
            self.led_current,
            self.led_power,
            self.fan_voltage,
            self.fan_current,
            self.fan_power,
            self.temperature,
            self.humidity,
            self.occupancy,
        )
        if all(val is None for val in sensor_fields) and self.sensor_status is None:
            raise ValueError(
                "Telemetry payload must include at least one sensor measurement or sensor_status."
            )
        return self


class ControlUpdateIn(BaseModel):
    """Control command or automation configuration update from Streamlit dashboard."""

    source: Literal["user", "automation"] = "user"

    # LED controls
    led_on: Optional[bool] = None
    led_brightness: Optional[int] = Field(default=None, ge=0, le=100)
    led_mode: Optional[Literal["auto", "manual"]] = None

    # Fan controls
    fan_on: Optional[bool] = None
    fan_speed: Optional[int] = Field(default=None, ge=0, le=100)
    fan_mode: Optional[Literal["auto", "manual"]] = None

    # Automation parameters (Page 3)
    absence_delay_sec: Optional[int] = Field(default=None, ge=5, le=3600)
    auto_led_brightness: Optional[int] = Field(default=None, ge=0, le=100)
    dimmed_led_brightness: Optional[int] = Field(default=None, ge=0, le=100)
    fan_temp_low_c: Optional[float] = Field(default=None, ge=10.0, le=45.0)
    fan_temp_high_c: Optional[float] = Field(default=None, ge=15.0, le=55.0)
    fan_min_speed_pct: Optional[int] = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def validate_temp_range(self) -> "ControlUpdateIn":
        if (
            self.fan_temp_low_c is not None
            and self.fan_temp_high_c is not None
            and self.fan_temp_high_c <= self.fan_temp_low_c
        ):
            raise ValueError("fan_temp_high_c must be greater than fan_temp_low_c")
        return self


class ExperimentCreateIn(BaseModel):
    """Comparable experiment record for baseline vs adaptive energy-saving calculation."""

    experiment_name: str = Field(..., min_length=2, max_length=120)
    mode_type: Literal["baseline", "adaptive"]
    data_source: Literal["hardware", "demo"] = "hardware"
    start_time: str
    end_time: str
    notes: Optional[str] = Field(default="", max_length=500)


class AITrainRequestIn(BaseModel):
    """Parameters to train Scikit-learn models on stored SQLite data."""

    data_source: Literal["hardware", "demo", "all"] = "all"
    contamination: float = Field(default=0.05, gt=0.001, lt=0.5)
    min_records: int = Field(default=30, ge=15, le=10000)


class AlertAckIn(BaseModel):
    """Acknowledge an alert."""

    alert_id: int
