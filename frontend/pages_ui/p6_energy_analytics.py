"""Page 6: Energy Analytics — Hourly/Daily/Weekly breakdowns & measured experimental savings."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

from frontend.api_client import WattWiseAPIClient
from frontend.charts import (
    appliance_comparison_chart,
    baseline_vs_adaptive_chart,
    occupancy_consumption_chart,
    period_energy_bar_chart,
)
from frontend.styles import fmt_num, metric_card, render_source_banner


def render(client: WattWiseAPIClient, source_filter: str = "auto") -> None:
    st.markdown("## 📊 Energy Analytics & Experimental Validation")

    latest, _ = client.get_latest(source=source_filter)
    render_source_banner(latest)

    analytics, err = client.get_analytics(source=source_filter)
    if err:
        st.error(err)
        return

    if not analytics.get("has_data"):
        st.info("No stored telemetry available for analytics yet.")
        return

    summary = analytics.get("summary", {})
    occ = analytics.get("occupancy_breakdown", {})
    exp = analytics.get("experiments", {})

    # Top KPIs: Total, Peak, Average, Savings
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        metric_card(
            "Total Measured Energy",
            f"{summary.get('total_energy_wh', 0.0):.3f} Wh",
            f"LED: {summary.get('led_energy_wh', 0.0):.3f} Wh | Fan: {summary.get('fan_energy_wh', 0.0):.3f} Wh",
            accent="blue",
        )
    with c2:
        metric_card(
            "Peak Combined Power",
            fmt_num(summary.get("peak_power_w"), "W", 2),
            f"LED Peak: {fmt_num(summary.get('led_peak_w'), 'W', 2)} | Fan Peak: {fmt_num(summary.get('fan_peak_w'), 'W', 2)}",
            accent="blue",
        )
    with c3:
        metric_card(
            "Average Combined Power",
            fmt_num(summary.get("avg_power_w"), "W", 2),
            f"LED Avg: {fmt_num(summary.get('led_avg_w'), 'W', 2)} | Fan Avg: {fmt_num(summary.get('fan_avg_w'), 'W', 2)}",
            accent="green",
        )
    with c4:
        if exp.get("savings_available"):
            sav = exp.get("energy_saving_pct")
            metric_card(
                "Measured Energy Savings",
                f"{sav:.2f}%",
                f"Baseline {exp.get('baseline_avg_power_w')} W → Adaptive {exp.get('adaptive_avg_power_w')} W",
                accent="green" if sav >= 0 else "amber",
                badge_text="VALIDATED",
                badge_color="green",
            )
        else:
            metric_card(
                "Measured Energy Savings",
                "Awaiting Experiments",
                "Requires comparable Baseline & Adaptive runs",
                accent="amber",
                badge_text="NOT CLAIMED",
                badge_color="amber",
            )

    # Hourly / Daily / Weekly Tabs
    tab_h, tab_d, tab_w = st.tabs(["⏱️ Hourly Consumption", "📅 Daily Consumption", "📆 Weekly Consumption"])
    with tab_h:
        st.plotly_chart(
            period_energy_bar_chart(analytics.get("hourly", []), "Hourly Energy Consumption (Wh)", "Hour"),
            use_container_width=True,
        )
    with tab_d:
        st.plotly_chart(
            period_energy_bar_chart(analytics.get("daily", []), "Daily Energy Consumption (Wh)", "Date"),
            use_container_width=True,
        )
    with tab_w:
        st.plotly_chart(
            period_energy_bar_chart(analytics.get("weekly", []), "Weekly Energy Consumption (Wh)", "ISO Week"),
            use_container_width=True,
        )

    # Appliance-wise & Occupancy Breakdown
    g1, g2 = st.columns(2)
    with g1:
        st.plotly_chart(
            appliance_comparison_chart(
                float(summary.get("led_energy_wh") or 0.0),
                float(summary.get("fan_energy_wh") or 0.0),
            ),
            use_container_width=True,
        )
    with g2:
        st.plotly_chart(occupancy_consumption_chart(occ), use_container_width=True)

    # Baseline vs Adaptive Comparison
    st.markdown('<div class="ww-section-title">🔬 Baseline vs Adaptive Mode Comparison (Experimental Validation)</div>', unsafe_allow_html=True)
    b1, b2 = st.columns([1.2, 1])
    with b1:
        if exp.get("savings_available"):
            st.plotly_chart(baseline_vs_adaptive_chart(exp), use_container_width=True)
        else:
            st.info(exp.get("message", "No comparable baseline and adaptive experiments logged yet."))
    with b2:
        records = exp.get("records", [])
        if records:
            rdf = pd.DataFrame(records)[
                ["experiment_name", "mode_type", "data_source", "duration_hours", "total_energy_wh", "occupied_ratio"]
            ]
            st.dataframe(rdf, use_container_width=True, hide_index=True)
        else:
            st.caption("No experiment sessions recorded yet.")

    # Form to record an experiment from real stored SQLite timestamps
    with st.expander("➕ Log Comparable Baseline / Adaptive Experiment from Stored Readings"):
        now_utc = datetime.now(timezone.utc)
        with st.form("log_experiment_form"):
            ec1, ec2 = st.columns(2)
            with ec1:
                exp_name = st.text_input("Experiment Name", placeholder="e.g. Hardware Adaptive Run #1")
                mode_type = st.selectbox("Experiment Mode", options=["baseline", "adaptive"])
                data_src = st.selectbox("Data Source", options=["hardware", "demo"])
            with ec2:
                start_str = st.text_input(
                    "Start Time (ISO UTC)",
                    value=(now_utc - timedelta(minutes=30)).isoformat(),
                )
                end_str = st.text_input("End Time (ISO UTC)", value=now_utc.isoformat())
                notes = st.text_input("Experiment Notes", placeholder="Ambient temp, occupancy schedule...")

            if st.form_submit_button("Compute & Save Experiment Record", type="primary"):
                res, e_err = client.create_experiment(
                    {
                        "experiment_name": exp_name,
                        "mode_type": mode_type,
                        "data_source": data_src,
                        "start_time": start_str,
                        "end_time": end_str,
                        "notes": notes,
                    }
                )
                if e_err:
                    st.error(e_err)
                else:
                    st.success(
                        f"Saved experiment '{res['experiment_name']}' — "
                        f"Measured {res['total_energy_wh']:.4f} Wh over {res['duration_hours']:.3f} h."
                    )
                    st.rerun()
