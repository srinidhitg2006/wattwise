"""Reusable interactive dark-navy Plotly chart builders for WattWise."""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

PLOT_BG = "#0D1629"
GRID_COLOR = "#1E2D4A"
FONT_COLOR = "#E2E8F0"
LED_COLOR = "#38BDF8"
FAN_COLOR = "#10B981"
TOTAL_COLOR = "#818CF8"
ANOMALY_COLOR = "#EF4444"
AMBER_COLOR = "#F59E0B"


def _apply_dark_layout(fig: go.Figure, title: str, height: int = 340) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=FONT_COLOR), x=0.01),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=PLOT_BG,
        font=dict(color=FONT_COLOR, family="Inter, sans-serif", size=12),
        height=height,
        margin=dict(l=45, r=20, t=45, b=40),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            bgcolor="rgba(0,0,0,0)",
        ),
        hovermode="x unified",
    )
    fig.update_xaxes(gridcolor=GRID_COLOR, zeroline=False)
    fig.update_yaxes(gridcolor=GRID_COLOR, zeroline=False)
    return fig


def live_power_chart(df: pd.DataFrame, title: str = "Live Power Consumption (W)") -> go.Figure:
    fig = go.Figure()
    if df.empty:
        return _apply_dark_layout(fig, title)

    ts = pd.to_datetime(df["timestamp"], utc=True, errors="coerce").dt.tz_convert(None)
    led_p = pd.to_numeric(df["led_power"], errors="coerce")
    fan_p = pd.to_numeric(df["fan_power"], errors="coerce")
    total_p = led_p.fillna(0) + fan_p.fillna(0)
    total_p[led_p.isna() & fan_p.isna()] = None

    fig.add_trace(
        go.Scatter(
            x=ts,
            y=total_p,
            name="Total Power (W)",
            mode="lines",
            line=dict(color=TOTAL_COLOR, width=2.4),
            fill="tozeroy",
            fillcolor="rgba(129, 140, 248, 0.12)",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=ts,
            y=led_p,
            name="LED Power (W)",
            mode="lines",
            line=dict(color=LED_COLOR, width=2.0),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=ts,
            y=fan_p,
            name="Fan Power (W)",
            mode="lines",
            line=dict(color=FAN_COLOR, width=2.0),
        )
    )
    fig.update_yaxes(title_text="Power (W)")
    return _apply_dark_layout(fig, title)


def appliance_comparison_chart(led_wh: float, fan_wh: float) -> go.Figure:
    fig = go.Figure(
        data=[
            go.Bar(
                x=["12V LED Strip", "12V PWM Fan"],
                y=[round(led_wh, 4), round(fan_wh, 4)],
                marker_color=[LED_COLOR, FAN_COLOR],
                text=[f"{led_wh:.3f} Wh", f"{fan_wh:.3f} Wh"],
                textposition="auto",
            )
        ]
    )
    fig.update_yaxes(title_text="Energy (Wh)")
    return _apply_dark_layout(fig, "Appliance-Wise Energy Comparison (Wh)")


def period_energy_bar_chart(
    buckets: List[Dict[str, Any]],
    title: str,
    x_label: str = "Time",
) -> go.Figure:
    fig = go.Figure()
    if not buckets:
        return _apply_dark_layout(fig, title)

    bdf = pd.DataFrame(buckets)
    fig.add_trace(
        go.Bar(
            x=bdf["bucket"],
            y=bdf["led_energy_wh"],
            name="LED Energy (Wh)",
            marker_color=LED_COLOR,
        )
    )
    fig.add_trace(
        go.Bar(
            x=bdf["bucket"],
            y=bdf["fan_energy_wh"],
            name="Fan Energy (Wh)",
            marker_color=FAN_COLOR,
        )
    )
    fig.update_layout(barmode="stack")
    fig.update_xaxes(title_text=x_label)
    fig.update_yaxes(title_text="Energy (Wh)")
    return _apply_dark_layout(fig, title)


def appliance_vip_chart(
    df: pd.DataFrame, appliance: str = "led"
) -> go.Figure:
    """Multi-axis Voltage, Current, and Power trend for LED or Fan."""
    label = "12V LED Strip" if appliance == "led" else "12V PWM Fan"
    color = LED_COLOR if appliance == "led" else FAN_COLOR

    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.07,
        subplot_titles=("Power (W)", "Current (A)", "Voltage (V)"),
    )
    if not df.empty:
        ts = pd.to_datetime(df["timestamp"], utc=True, errors="coerce").dt.tz_convert(None)
        p_col = f"{appliance}_power"
        i_col = f"{appliance}_current"
        v_col = f"{appliance}_voltage"

        fig.add_trace(
            go.Scatter(x=ts, y=pd.to_numeric(df[p_col], errors="coerce"), name="Power (W)", line=dict(color=color, width=2)),
            row=1, col=1,
        )
        fig.add_trace(
            go.Scatter(x=ts, y=pd.to_numeric(df[i_col], errors="coerce"), name="Current (A)", line=dict(color=AMBER_COLOR, width=1.8)),
            row=2, col=1,
        )
        fig.add_trace(
            go.Scatter(x=ts, y=pd.to_numeric(df[v_col], errors="coerce"), name="Voltage (V)", line=dict(color=TOTAL_COLOR, width=1.8)),
            row=3, col=1,
        )

    _apply_dark_layout(fig, f"{label} — Live Electrical Telemetry", height=460)
    return fig


def expected_vs_actual_chart(
    pred_df: pd.DataFrame, appliance: str = "led"
) -> go.Figure:
    title = (
        "Random Forest: Expected vs Actual LED Power (W)"
        if appliance == "led"
        else "Random Forest: Expected vs Actual Fan Power (W)"
    )
    fig = go.Figure()
    if pred_df.empty:
        return _apply_dark_layout(fig, title)

    ts = pd.to_datetime(pred_df["timestamp"], utc=True, errors="coerce").dt.tz_convert(None)
    actual_col = f"actual_{appliance}_power"
    pred_col = f"predicted_{appliance}_power"

    fig.add_trace(
        go.Scatter(
            x=ts,
            y=pred_df[actual_col],
            name="Measured Power (W)",
            mode="lines+markers",
            line=dict(color=LED_COLOR if appliance == "led" else FAN_COLOR, width=2.2),
            marker=dict(size=4),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=ts,
            y=pred_df[pred_col],
            name="Expected (RF Predicted W)",
            mode="lines",
            line=dict(color=AMBER_COLOR, width=2.0, dash="dash"),
        )
    )
    fig.update_yaxes(title_text="Power (W)")
    return _apply_dark_layout(fig, title)


def anomaly_score_chart(pred_df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    title = "Isolation Forest: Anomaly Score Timeline"
    if pred_df.empty:
        return _apply_dark_layout(fig, title)

    ts = pd.to_datetime(pred_df["timestamp"], utc=True, errors="coerce").dt.tz_convert(None)
    normal = pred_df[pred_df["is_anomaly"] == 0]
    anom = pred_df[pred_df["is_anomaly"] == 1]

    fig.add_trace(
        go.Scatter(
            x=ts,
            y=pred_df["anomaly_score"],
            name="Anomaly Score",
            mode="lines",
            line=dict(color=TOTAL_COLOR, width=1.8),
        )
    )
    if not anom.empty:
        ts_anom = pd.to_datetime(anom["timestamp"], utc=True, errors="coerce").dt.tz_convert(None)
        fig.add_trace(
            go.Scatter(
                x=ts_anom,
                y=anom["anomaly_score"],
                name="Flagged Anomaly",
                mode="markers",
                marker=dict(color=ANOMALY_COLOR, size=10, symbol="diamond"),
            )
        )
    fig.add_hline(y=0.0, line_dash="dot", line_color=ANOMALY_COLOR, annotation_text="Decision Boundary (0.0)")
    fig.update_yaxes(title_text="Score (>0 = Anomalous)")
    return _apply_dark_layout(fig, title)


def occupancy_consumption_chart(occ_data: Dict[str, Any]) -> go.Figure:
    fig = go.Figure(
        data=[
            go.Bar(
                x=["Occupied", "Unoccupied"],
                y=[
                    occ_data.get("occupied_energy_wh", 0.0),
                    occ_data.get("unoccupied_energy_wh", 0.0),
                ],
                marker_color=[FAN_COLOR, AMBER_COLOR],
                text=[
                    f"{occ_data.get('occupied_energy_wh', 0.0):.3f} Wh",
                    f"{occ_data.get('unoccupied_energy_wh', 0.0):.3f} Wh",
                ],
                textposition="auto",
            )
        ]
    )
    fig.update_yaxes(title_text="Energy (Wh)")
    return _apply_dark_layout(fig, "Occupied vs Unoccupied Energy Consumption (Wh)")


def baseline_vs_adaptive_chart(exp_data: Dict[str, Any]) -> go.Figure:
    fig = go.Figure()
    title = "Baseline vs Adaptive Mode (Average Power W)"
    if not exp_data.get("savings_available"):
        return _apply_dark_layout(fig, title)

    base_w = exp_data.get("baseline_avg_power_w", 0.0)
    adap_w = exp_data.get("adaptive_avg_power_w", 0.0)
    fig.add_trace(
        go.Bar(
            x=["Baseline Mode", "Adaptive Mode"],
            y=[base_w, adap_w],
            marker_color=[AMBER_COLOR, FAN_COLOR],
            text=[f"{base_w:.2f} W", f"{adap_w:.2f} W"],
            textposition="auto",
        )
    )
    fig.update_yaxes(title_text="Average Power (W)")
    return _apply_dark_layout(fig, title)
