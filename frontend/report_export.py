"""CSV, high-DPI PNG chart, and multi-page PDF report generators for WattWise Page 7."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import pandas as pd


def readings_to_csv_bytes(readings: List[Dict[str, Any]]) -> bytes:
    """Convert telemetry reading records to UTF-8 CSV bytes."""
    if not readings:
        return b"timestamp,message\n,No readings in selected range\n"
    df = pd.DataFrame(readings)
    return df.to_csv(index=False).encode("utf-8")


def generate_matplotlib_charts_png(
    readings: List[Dict[str, Any]],
    analytics: Dict[str, Any],
) -> Dict[str, bytes]:
    """Generate downloadable PNG charts matching the dark navy engineering theme."""
    charts: Dict[str, bytes] = {}
    plt.rcParams.update(
        {
            "figure.facecolor": "#080F1E",
            "axes.facecolor": "#0D1629",
            "axes.edgecolor": "#1E2D4A",
            "axes.labelcolor": "#E2E8F0",
            "text.color": "#F1F5F9",
            "xtick.color": "#94A3B8",
            "ytick.color": "#94A3B8",
            "grid.color": "#1E2D4A",
        }
    )

    # 1. Power Trend PNG
    if readings:
        df = pd.DataFrame(readings)
        ts = pd.to_datetime(df["timestamp"], utc=True, errors="coerce").dt.tz_convert(None)
        led_p = pd.to_numeric(df["led_power"], errors="coerce")
        fan_p = pd.to_numeric(df["fan_power"], errors="coerce")

        fig, ax = plt.subplots(figsize=(9, 4.2), dpi=160)
        ax.plot(ts, led_p, label="LED Power (W)", color="#38BDF8", linewidth=1.8)
        ax.plot(ts, fan_p, label="Fan Power (W)", color="#10B981", linewidth=1.8)
        ax.set_title("WattWise Power Consumption Timeline", fontsize=13, fontweight="bold", pad=10)
        ax.set_ylabel("Power (W)")
        ax.grid(True, alpha=0.5)
        ax.legend(facecolor="#111C33", edgecolor="#1E2D4A")
        fig.autofmt_xdate()
        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight")
        plt.close(fig)
        charts["wattwise_power_trend.png"] = buf.getvalue()

    # 2. Appliance Comparison PNG
    summary = analytics.get("summary", {})
    led_wh = float(summary.get("led_energy_wh") or 0.0)
    fan_wh = float(summary.get("fan_energy_wh") or 0.0)
    fig, ax = plt.subplots(figsize=(6.5, 4.0), dpi=160)
    bars = ax.bar(
        ["12V LED Strip", "12V PWM Fan"],
        [led_wh, fan_wh],
        color=["#38BDF8", "#10B981"],
        width=0.5,
    )
    ax.set_title("Appliance-Wise Energy Consumption (Wh)", fontsize=13, fontweight="bold", pad=10)
    ax.set_ylabel("Energy (Wh)")
    ax.grid(True, axis="y", alpha=0.5)
    for bar in bars:
        h = bar.get_height()
        ax.annotate(
            f"{h:.3f} Wh",
            xy=(bar.get_x() + bar.get_width() / 2, h),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            fontsize=10,
            color="#F1F5F9",
        )
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    charts["wattwise_appliance_comparison.png"] = buf.getvalue()

    # 3. Daily Consumption PNG
    daily = analytics.get("daily", [])
    if daily:
        ddf = pd.DataFrame(daily)
        fig, ax = plt.subplots(figsize=(8.5, 4.0), dpi=160)
        ax.bar(ddf["bucket"], ddf["led_energy_wh"], label="LED (Wh)", color="#38BDF8")
        ax.bar(
            ddf["bucket"],
            ddf["fan_energy_wh"],
            bottom=ddf["led_energy_wh"],
            label="Fan (Wh)",
            color="#10B981",
        )
        ax.set_title("Daily Energy Consumption Breakdown (Wh)", fontsize=13, fontweight="bold", pad=10)
        ax.set_ylabel("Energy (Wh)")
        ax.grid(True, axis="y", alpha=0.5)
        ax.legend(facecolor="#111C33", edgecolor="#1E2D4A")
        plt.xticks(rotation=25, ha="right")
        buf = io.BytesIO()
        fig.savefig(buf, format="png", bbox_inches="tight")
        plt.close(fig)
        charts["wattwise_daily_consumption.png"] = buf.getvalue()

    return charts


def generate_pdf_report(
    start_date: str,
    end_date: str,
    data_source_label: str,
    readings: List[Dict[str, Any]],
    analytics: Dict[str, Any],
    alerts: List[Dict[str, Any]],
) -> bytes:
    """Create a multi-page engineering PDF report with tables and charts."""
    buf = io.BytesIO()
    summary = analytics.get("summary", {})
    occ = analytics.get("occupancy_breakdown", {})
    exp = analytics.get("experiments", {})

    plt.rcParams.update(
        {
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#F8FAFC",
            "axes.edgecolor": "#CBD5E1",
            "axes.labelcolor": "#0F172A",
            "text.color": "#0F172A",
            "xtick.color": "#334155",
            "ytick.color": "#334155",
            "grid.color": "#E2E8F0",
        }
    )

    with PdfPages(buf) as pdf:
        # Page 1: Executive Summary & Tables
        fig = plt.figure(figsize=(8.27, 11.69))  # A4 portrait
        ax = fig.add_axes([0.07, 0.05, 0.86, 0.90])
        ax.axis("off")

        y = 0.97
        ax.text(0.0, y, "WattWise IoT Energy Management Report", fontsize=20, fontweight="bold", color="#0F172A")
        y -= 0.035
        ax.text(
            0.0,
            y,
            f"Report Period: {start_date} to {end_date}   |   Source: {data_source_label}   |   Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            fontsize=9.5,
            color="#475569",
        )
        y -= 0.025
        ax.axhline(y=y, xmin=0, xmax=1, color="#3B82F6", linewidth=2)

        # Energy Summary
        y -= 0.045
        ax.text(0.0, y, "1. Energy Consumption Summary", fontsize=13, fontweight="bold", color="#1E3A8A")
        y -= 0.028
        total_wh = float(summary.get("total_energy_wh") or 0.0)
        led_wh = float(summary.get("led_energy_wh") or 0.0)
        fan_wh = float(summary.get("fan_energy_wh") or 0.0)
        peak_w = summary.get("peak_power_w")
        avg_w = summary.get("avg_power_w")

        summary_lines = [
            f"Total Records Evaluated: {analytics.get('record_count', 0)}",
            f"LED Strip Energy Consumed: {led_wh:.4f} Wh ({led_wh / 1000:.6f} kWh)",
            f"PWM Fan Energy Consumed:   {fan_wh:.4f} Wh ({fan_wh / 1000:.6f} kWh)",
            f"Total Energy Consumed:     {total_wh:.4f} Wh ({total_wh / 1000:.6f} kWh)",
            f"Peak Combined Power:       {f'{peak_w:.3f} W' if peak_w is not None else 'N/A'}",
            f"Average Combined Power:    {f'{avg_w:.3f} W' if avg_w is not None else 'N/A'}",
        ]
        for line in summary_lines:
            ax.text(0.02, y, f"• {line}", fontsize=10, color="#1E293B")
            y -= 0.024

        # Occupancy Stats
        y -= 0.025
        ax.text(0.0, y, "2. Occupancy Statistics", fontsize=13, fontweight="bold", color="#1E3A8A")
        y -= 0.028
        occ_cnt = int(occ.get("occupied_records", 0))
        unocc_cnt = int(occ.get("unoccupied_records", 0))
        tot_occ = occ_cnt + unocc_cnt
        occ_pct = f"{(occ_cnt / tot_occ) * 100:.1f}%" if tot_occ > 0 else "N/A"
        occ_lines = [
            f"Occupied Samples:   {occ_cnt} ({occ_pct}) — Energy: {occ.get('occupied_energy_wh', 0):.4f} Wh",
            f"Unoccupied Samples: {unocc_cnt} — Energy: {occ.get('unoccupied_energy_wh', 0):.4f} Wh",
            f"Occupied Avg Power: {occ.get('occupied_avg_power_w') if occ.get('occupied_avg_power_w') is not None else 'N/A'} W",
            f"Unoccupied Avg Power: {occ.get('unoccupied_avg_power_w') if occ.get('unoccupied_avg_power_w') is not None else 'N/A'} W",
        ]
        for line in occ_lines:
            ax.text(0.02, y, f"• {line}", fontsize=10, color="#1E293B")
            y -= 0.024

        # Experimental Savings
        y -= 0.025
        ax.text(0.0, y, "3. Baseline vs Adaptive Energy-Saving Comparison", fontsize=13, fontweight="bold", color="#1E3A8A")
        y -= 0.028
        if exp.get("savings_available"):
            exp_lines = [
                f"Baseline Average Power:  {exp.get('baseline_avg_power_w')} W ({exp.get('baseline_total_wh')} Wh across {exp.get('baseline_hours')} h)",
                f"Adaptive Average Power:  {exp.get('adaptive_avg_power_w')} W ({exp.get('adaptive_total_wh')} Wh across {exp.get('adaptive_hours')} h)",
                f"Measured Energy Saving:  {exp.get('energy_saving_pct')}%",
            ]
        else:
            exp_lines = [
                "No comparable baseline vs adaptive experimental runs logged for this data source yet.",
                "Savings percentage is omitted until real experimental validation is completed.",
            ]
        for line in exp_lines:
            ax.text(0.02, y, f"• {line}", fontsize=10, color="#1E293B")
            y -= 0.024

        # Anomaly History
        y -= 0.025
        ax.text(0.0, y, "4. AI Anomaly Alert History (Latest 10)", fontsize=13, fontweight="bold", color="#1E3A8A")
        y -= 0.028
        ai_alerts = [a for a in alerts if a.get("alert_type") == "ai_anomaly"][:10]
        if not ai_alerts:
            ax.text(0.02, y, "• No AI anomaly alerts recorded in the selected scope.", fontsize=10, color="#475569")
        else:
            for al in ai_alerts:
                ts_short = str(al.get("timestamp", ""))[:19].replace("T", " ")
                line = f"[{ts_short}] {al.get('appliance', 'N/A')} (score={al.get('anomaly_score', 'N/A')}): {al.get('reason', '')}"
                ax.text(0.02, y, f"• {line[:105]}", fontsize=8.8, color="#991B1B")
                y -= 0.022
                if y < 0.08:
                    break

        pdf.savefig(fig)
        plt.close(fig)

        # Page 2: Visual Charts
        if readings:
            df = pd.DataFrame(readings)
            ts = pd.to_datetime(df["timestamp"], utc=True, errors="coerce").dt.tz_convert(None)
            led_p = pd.to_numeric(df["led_power"], errors="coerce")
            fan_p = pd.to_numeric(df["fan_power"], errors="coerce")

            fig, axes = plt.subplots(2, 1, figsize=(8.27, 10.5))
            axes[0].plot(ts, led_p, label="LED Power (W)", color="#0284C7", linewidth=1.6)
            axes[0].plot(ts, fan_p, label="Fan Power (W)", color="#059669", linewidth=1.6)
            axes[0].set_title("Power Consumption Profile (W)", fontsize=12, fontweight="bold")
            axes[0].set_ylabel("Power (W)")
            axes[0].grid(True, alpha=0.6)
            axes[0].legend()
            axes[0].tick_params(axis="x", rotation=20)

            bars = axes[1].bar(["LED Strip", "PWM Fan"], [led_wh, fan_wh], color=["#0284C7", "#059669"], width=0.45)
            axes[1].set_title("Appliance Energy Consumption (Wh)", fontsize=12, fontweight="bold")
            axes[1].set_ylabel("Energy (Wh)")
            axes[1].grid(True, axis="y", alpha=0.6)
            for b in bars:
                axes[1].text(b.get_x() + b.get_width() / 2, b.get_height(), f"{b.get_height():.3f} Wh", ha="center", va="bottom")

            fig.tight_layout(pad=3.0)
            pdf.savefig(fig)
            plt.close(fig)

    return buf.getvalue()
