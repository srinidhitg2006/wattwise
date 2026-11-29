"""Pandas-based energy analytics and experimental savings calculator for WattWise."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd


def compute_interval_energy(df: pd.DataFrame, max_gap_sec: float = 60.0) -> pd.DataFrame:
    """Compute per-sample Wh energy accurately from timestamps and measured power.

    Gaps larger than `max_gap_sec` (e.g. when ESP32 was powered off) are excluded
    rather than extrapolated so missing periods never fabricate energy.
    """
    if df.empty:
        return df

    work = df.copy()
    work["ts_dt"] = pd.to_datetime(work["timestamp"], utc=True, errors="coerce")
    work = work.dropna(subset=["ts_dt"]).sort_values("ts_dt").reset_index(drop=True)
    if work.empty:
        return work

    diffs = work["ts_dt"].diff().dt.total_seconds()
    # For the very first sample, estimate using median positive interval (default 2s, max 10s)
    valid_diffs = diffs[(diffs > 0) & (diffs <= max_gap_sec)]
    default_step = float(valid_diffs.median()) if not valid_diffs.empty else 2.0
    default_step = min(max(default_step, 0.5), 10.0)

    dt_sec = diffs.fillna(default_step).clip(lower=0.0)
    dt_sec = np.where(dt_sec > max_gap_sec, default_step, dt_sec)
    work["dt_hours"] = dt_sec / 3600.0

    # Preserve NaNs for missing sensor values — only integrate valid measurements
    led_p = pd.to_numeric(work["led_power"], errors="coerce")
    fan_p = pd.to_numeric(work["fan_power"], errors="coerce")
    work["led_step_wh"] = led_p * work["dt_hours"]
    work["fan_step_wh"] = fan_p * work["dt_hours"]
    work["total_power"] = led_p.fillna(0.0) + fan_p.fillna(0.0)
    # Mark total_power as NaN if BOTH sensors were missing
    both_missing = led_p.isna() & fan_p.isna()
    work.loc[both_missing, "total_power"] = np.nan
    work["total_step_wh"] = work["led_step_wh"].fillna(0.0) + work["fan_step_wh"].fillna(0.0)
    work.loc[both_missing, "total_step_wh"] = np.nan

    return work


def compute_analytics_summary(
    conn: sqlite3.Connection,
    data_source: str = "all",
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute hourly, daily, weekly, appliance, occupancy, and experimental savings."""
    clauses: List[str] = []
    params: List[Any] = []
    if data_source in ("hardware", "demo"):
        clauses.append("data_source = ?")
        params.append(data_source)
    if start_time:
        clauses.append("timestamp >= ?")
        params.append(start_time)
    if end_time:
        clauses.append("timestamp <= ?")
        params.append(end_time)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM readings {where_sql} ORDER BY timestamp ASC", params
    ).fetchall()

    raw_df = pd.DataFrame([dict(r) for r in rows])
    df = compute_interval_energy(raw_df)

    if df.empty:
        return {
            "has_data": False,
            "record_count": 0,
            "summary": {
                "total_energy_wh": 0.0,
                "led_energy_wh": 0.0,
                "fan_energy_wh": 0.0,
                "peak_power_w": None,
                "avg_power_w": None,
                "led_peak_w": None,
                "led_avg_w": None,
                "fan_peak_w": None,
                "fan_avg_w": None,
            },
            "hourly": [],
            "daily": [],
            "weekly": [],
            "occupancy_breakdown": {
                "occupied_energy_wh": 0.0,
                "unoccupied_energy_wh": 0.0,
                "occupied_avg_power_w": None,
                "unoccupied_avg_power_w": None,
                "occupied_records": 0,
                "unoccupied_records": 0,
            },
            "experiments": _compute_experiment_comparison(conn, data_source),
        }

    led_wh = float(df["led_step_wh"].sum(skipna=True))
    fan_wh = float(df["fan_step_wh"].sum(skipna=True))
    total_wh = float(df["total_step_wh"].sum(skipna=True))

    total_p = df["total_power"].dropna()
    led_p = pd.to_numeric(df["led_power"], errors="coerce").dropna()
    fan_p = pd.to_numeric(df["fan_power"], errors="coerce").dropna()

    summary = {
        "total_energy_wh": round(total_wh, 4),
        "led_energy_wh": round(led_wh, 4),
        "fan_energy_wh": round(fan_wh, 4),
        "peak_power_w": round(float(total_p.max()), 3) if not total_p.empty else None,
        "avg_power_w": round(float(total_p.mean()), 3) if not total_p.empty else None,
        "led_peak_w": round(float(led_p.max()), 3) if not led_p.empty else None,
        "led_avg_w": round(float(led_p.mean()), 3) if not led_p.empty else None,
        "fan_peak_w": round(float(fan_p.max()), 3) if not fan_p.empty else None,
        "fan_avg_w": round(float(fan_p.mean()), 3) if not fan_p.empty else None,
    }

    # Hourly aggregation
    df["hour_bucket"] = df["ts_dt"].dt.strftime("%Y-%m-%d %H:00")
    hourly_df = (
        df.groupby("hour_bucket", as_index=False)
        .agg(
            led_energy_wh=("led_step_wh", "sum"),
            fan_energy_wh=("fan_step_wh", "sum"),
            total_energy_wh=("total_step_wh", "sum"),
            avg_power_w=("total_power", "mean"),
            peak_power_w=("total_power", "max"),
        )
        .sort_values("hour_bucket")
    )
    hourly = [
        {
            "bucket": r["hour_bucket"],
            "led_energy_wh": round(float(r["led_energy_wh"]), 4),
            "fan_energy_wh": round(float(r["fan_energy_wh"]), 4),
            "total_energy_wh": round(float(r["total_energy_wh"]), 4),
            "avg_power_w": round(float(r["avg_power_w"]), 3)
            if pd.notna(r["avg_power_w"])
            else None,
            "peak_power_w": round(float(r["peak_power_w"]), 3)
            if pd.notna(r["peak_power_w"])
            else None,
        }
        for _, r in hourly_df.iterrows()
    ]

    # Daily aggregation
    df["day_bucket"] = df["ts_dt"].dt.strftime("%Y-%m-%d")
    daily_df = (
        df.groupby("day_bucket", as_index=False)
        .agg(
            led_energy_wh=("led_step_wh", "sum"),
            fan_energy_wh=("fan_step_wh", "sum"),
            total_energy_wh=("total_step_wh", "sum"),
            avg_power_w=("total_power", "mean"),
            peak_power_w=("total_power", "max"),
        )
        .sort_values("day_bucket")
    )
    daily = [
        {
            "bucket": r["day_bucket"],
            "led_energy_wh": round(float(r["led_energy_wh"]), 4),
            "fan_energy_wh": round(float(r["fan_energy_wh"]), 4),
            "total_energy_wh": round(float(r["total_energy_wh"]), 4),
            "avg_power_w": round(float(r["avg_power_w"]), 3)
            if pd.notna(r["avg_power_w"])
            else None,
            "peak_power_w": round(float(r["peak_power_w"]), 3)
            if pd.notna(r["peak_power_w"])
            else None,
        }
        for _, r in daily_df.iterrows()
    ]

    # Weekly aggregation (ISO week)
    iso = df["ts_dt"].dt.isocalendar()
    df["week_bucket"] = (
        iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
    )
    weekly_df = (
        df.groupby("week_bucket", as_index=False)
        .agg(
            led_energy_wh=("led_step_wh", "sum"),
            fan_energy_wh=("fan_step_wh", "sum"),
            total_energy_wh=("total_step_wh", "sum"),
            avg_power_w=("total_power", "mean"),
            peak_power_w=("total_power", "max"),
        )
        .sort_values("week_bucket")
    )
    weekly = [
        {
            "bucket": r["week_bucket"],
            "led_energy_wh": round(float(r["led_energy_wh"]), 4),
            "fan_energy_wh": round(float(r["fan_energy_wh"]), 4),
            "total_energy_wh": round(float(r["total_energy_wh"]), 4),
            "avg_power_w": round(float(r["avg_power_w"]), 3)
            if pd.notna(r["avg_power_w"])
            else None,
            "peak_power_w": round(float(r["peak_power_w"]), 3)
            if pd.notna(r["peak_power_w"])
            else None,
        }
        for _, r in weekly_df.iterrows()
    ]

    # Occupied vs Unoccupied consumption
    occ_series = pd.to_numeric(df["occupancy"], errors="coerce")
    occ_df = df[occ_series == 1]
    unocc_df = df[occ_series == 0]

    occ_breakdown = {
        "occupied_energy_wh": round(float(occ_df["total_step_wh"].sum(skipna=True)), 4),
        "unoccupied_energy_wh": round(float(unocc_df["total_step_wh"].sum(skipna=True)), 4),
        "occupied_avg_power_w": round(float(occ_df["total_power"].mean()), 3)
        if not occ_df["total_power"].dropna().empty
        else None,
        "unoccupied_avg_power_w": round(float(unocc_df["total_power"].mean()), 3)
        if not unocc_df["total_power"].dropna().empty
        else None,
        "occupied_records": int(len(occ_df)),
        "unoccupied_records": int(len(unocc_df)),
    }

    return {
        "has_data": True,
        "record_count": int(len(df)),
        "summary": summary,
        "hourly": hourly,
        "daily": daily,
        "weekly": weekly,
        "occupancy_breakdown": occ_breakdown,
        "experiments": _compute_experiment_comparison(conn, data_source),
    }


def _compute_experiment_comparison(
    conn: sqlite3.Connection, data_source: str = "all"
) -> Dict[str, Any]:
    """Compare measured baseline vs adaptive experiment records without fabrication."""
    if data_source in ("hardware", "demo"):
        rows = conn.execute(
            "SELECT * FROM experimental_records WHERE data_source = ? ORDER BY created_at DESC",
            (data_source,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM experimental_records ORDER BY created_at DESC"
        ).fetchall()

    records = [dict(r) for r in rows]
    baselines = [r for r in records if r["mode_type"] == "baseline" and r["duration_hours"] > 0]
    adaptives = [r for r in records if r["mode_type"] == "adaptive" and r["duration_hours"] > 0]

    if not baselines or not adaptives:
        return {
            "savings_available": False,
            "energy_saving_pct": None,
            "baseline_avg_power_w": None,
            "adaptive_avg_power_w": None,
            "baseline_total_wh": None,
            "adaptive_total_wh": None,
            "message": (
                "Comparable baseline and adaptive experiment records are required to compute "
                "validated energy savings. Log at least one 'baseline' and one 'adaptive' run."
            ),
            "records": records,
        }

    # Aggregate normalized Wh/hour (W) across comparable experiments
    base_total_wh = sum(float(r["total_energy_wh"]) for r in baselines)
    base_hours = sum(float(r["duration_hours"]) for r in baselines)
    adap_total_wh = sum(float(r["total_energy_wh"]) for r in adaptives)
    adap_hours = sum(float(r["duration_hours"]) for r in adaptives)

    base_avg_w = base_total_wh / base_hours if base_hours > 0 else 0.0
    adap_avg_w = adap_total_wh / adap_hours if adap_hours > 0 else 0.0

    saving_pct: Optional[float] = None
    if base_avg_w > 0:
        saving_pct = round(((base_avg_w - adap_avg_w) / base_avg_w) * 100.0, 2)

    return {
        "savings_available": saving_pct is not None,
        "energy_saving_pct": saving_pct,
        "baseline_avg_power_w": round(base_avg_w, 3),
        "adaptive_avg_power_w": round(adap_avg_w, 3),
        "baseline_total_wh": round(base_total_wh, 4),
        "adaptive_total_wh": round(adap_total_wh, 4),
        "baseline_hours": round(base_hours, 3),
        "adaptive_hours": round(adap_hours, 3),
        "records": records,
    }


def create_experiment_from_readings(
    conn: sqlite3.Connection,
    experiment_name: str,
    mode_type: str,
    data_source: str,
    start_time: str,
    end_time: str,
    notes: str = "",
) -> Dict[str, Any]:
    """Compute real measured energy from SQLite readings in [start_time, end_time] and store record."""
    rows = conn.execute(
        """
        SELECT * FROM readings
        WHERE data_source = ? AND timestamp >= ? AND timestamp <= ?
        ORDER BY timestamp ASC
        """,
        (data_source, start_time, end_time),
    ).fetchall()

    if len(rows) < 2:
        raise ValueError(
            "Need at least 2 readings in the selected time range and data source to log an experiment."
        )

    df = compute_interval_energy(pd.DataFrame([dict(r) for r in rows]))
    t_start = df["ts_dt"].iloc[0]
    t_end = df["ts_dt"].iloc[-1]
    duration_hours = max((t_end - t_start).total_seconds() / 3600.0, 1e-4)

    led_wh = float(df["led_step_wh"].sum(skipna=True))
    fan_wh = float(df["fan_step_wh"].sum(skipna=True))
    total_wh = float(df["total_step_wh"].sum(skipna=True))

    occ_vals = pd.to_numeric(df["occupancy"], errors="coerce").dropna()
    occ_ratio = float(occ_vals.mean()) if not occ_vals.empty else None

    temp_vals = pd.to_numeric(df["temperature"], errors="coerce").dropna()
    avg_temp = float(temp_vals.mean()) if not temp_vals.empty else None

    now_iso = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO experimental_records (
            experiment_name, mode_type, data_source, start_time, end_time,
            duration_hours, led_energy_wh, fan_energy_wh, total_energy_wh,
            occupied_ratio, avg_temp_c, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            experiment_name,
            mode_type,
            data_source,
            start_time,
            end_time,
            round(duration_hours, 4),
            round(led_wh, 4),
            round(fan_wh, 4),
            round(total_wh, 4),
            round(occ_ratio, 4) if occ_ratio is not None else None,
            round(avg_temp, 2) if avg_temp is not None else None,
            notes,
            now_iso,
        ),
    )
    return {
        "id": cur.lastrowid,
        "experiment_name": experiment_name,
        "mode_type": mode_type,
        "data_source": data_source,
        "duration_hours": round(duration_hours, 4),
        "led_energy_wh": round(led_wh, 4),
        "fan_energy_wh": round(fan_wh, 4),
        "total_energy_wh": round(total_wh, 4),
    }


def period_to_start_iso(period: str) -> Optional[str]:
    """Convert a UI period selector string into a UTC ISO start timestamp."""
    now = datetime.now(timezone.utc)
    mapping = {
        "15m": timedelta(minutes=15),
        "1h": timedelta(hours=1),
        "6h": timedelta(hours=6),
        "24h": timedelta(hours=24),
        "7d": timedelta(days=7),
        "30d": timedelta(days=30),
    }
    delta = mapping.get(period)
    if delta is None:
        return None
    return (now - delta).isoformat()
