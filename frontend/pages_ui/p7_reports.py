"""Page 7: Reports — Date-range energy summary, CSV & PDF export, and chart downloads."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

import pandas as pd
import streamlit as st

from frontend.api_client import WattWiseAPIClient
from frontend.report_export import (
    generate_matplotlib_charts_png,
    generate_pdf_report,
    readings_to_csv_bytes,
)
from frontend.styles import fmt_num, metric_card, render_source_banner


def render(client: WattWiseAPIClient, source_filter: str = "auto") -> None:
    st.markdown("## 📄 Energy Reports & Exports")

    latest, _ = client.get_latest(source=source_filter)
    render_source_banner(latest)

    today = datetime.now().date()
    d1, d2, d3 = st.columns([1, 1, 1])
    with d1:
        start_date = st.date_input("Start Date", value=today - timedelta(days=7))
    with d2:
        end_date = st.date_input("End Date", value=today)
    with d3:
        report_src = st.selectbox(
            "Report Data Source",
            options=["auto", "hardware", "demo"],
            index=0,
        )

    start_iso = datetime.combine(start_date, time.min).astimezone(timezone.utc).isoformat()
    end_iso = datetime.combine(end_date, time.max).astimezone(timezone.utc).isoformat()

    if start_date > end_date:
        st.error("Start Date cannot be after End Date.")
        return

    hist, h_err = client.get_history(
        period="custom",
        start_time=start_iso,
        end_time=end_iso,
        source=report_src,
        limit=15000,
    )
    analytics, a_err = client.get_analytics(
        source=report_src,
        start_time=start_iso,
        end_time=end_iso,
    )
    alerts_resp, _ = client.get_ai_alerts(
        source="all" if report_src == "auto" else report_src,
        limit=200,
    )

    if h_err or a_err:
        st.error(h_err or a_err)
        return

    readings = (hist or {}).get("readings", [])
    resolved_src = (hist or {}).get("data_source", report_src).upper()
    summary = (analytics or {}).get("summary", {})
    occ = (analytics or {}).get("occupancy_breakdown", {})
    exp = (analytics or {}).get("experiments", {})
    alerts = (alerts_resp or {}).get("all_alerts", [])

    # Report Summary Preview
    st.markdown(f'<div class="ww-section-title">📋 Report Summary ({start_date} to {end_date} | Source: {resolved_src})</div>', unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        metric_card("LED Energy", f"{summary.get('led_energy_wh', 0.0):.3f} Wh", f"Avg Power: {fmt_num(summary.get('led_avg_w'), 'W', 2)}", accent="blue")
    with c2:
        metric_card("Fan Energy", f"{summary.get('fan_energy_wh', 0.0):.3f} Wh", f"Avg Power: {fmt_num(summary.get('fan_avg_w'), 'W', 2)}", accent="green")
    with c3:
        metric_card("Total Energy", f"{summary.get('total_energy_wh', 0.0):.3f} Wh", f"Peak: {fmt_num(summary.get('peak_power_w'), 'W', 2)}", accent="blue")
    with c4:
        occ_cnt = int(occ.get("occupied_records", 0))
        unocc_cnt = int(occ.get("unoccupied_records", 0))
        tot_occ = occ_cnt + unocc_cnt
        occ_pct = f"{(occ_cnt / tot_occ) * 100:.1f}%" if tot_occ > 0 else "N/A"
        metric_card(
            "Occupancy Rate",
            occ_pct,
            f"Occupied: {occ_cnt} | Unoccupied: {unocc_cnt} samples",
            accent="green",
        )

    # Energy-saving comparison summary
    if exp.get("savings_available"):
        st.success(
            f"**Measured Energy-Saving Comparison:** Baseline Avg = {exp.get('baseline_avg_power_w')} W vs "
            f"Adaptive Avg = {exp.get('adaptive_avg_power_w')} W → **{exp.get('energy_saving_pct')}% Energy Saved**"
        )
    else:
        st.info("Energy-saving comparison: No comparable baseline & adaptive experiment runs recorded for this source yet.")

    # Export Buttons: CSV & PDF
    st.markdown('<div class="ww-section-title">⬇️ Export Report & Charts</div>', unsafe_allow_html=True)
    csv_bytes = readings_to_csv_bytes(readings)
    pdf_bytes = generate_pdf_report(
        start_date=str(start_date),
        end_date=str(end_date),
        data_source_label=resolved_src,
        readings=readings,
        analytics=analytics or {},
        alerts=alerts,
    )
    png_charts = generate_matplotlib_charts_png(readings, analytics or {})

    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            label="📥 Export Telemetry CSV",
            data=csv_bytes,
            file_name=f"wattwise_report_{start_date}_to_{end_date}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with dl2:
        st.download_button(
            label="📑 Export Engineering PDF Report",
            data=pdf_bytes,
            file_name=f"wattwise_report_{start_date}_to_{end_date}.pdf",
            mime="application/pdf",
            use_container_width=True,
            type="primary",
        )

    if png_charts:
        st.markdown("**Download Individual High-Resolution Charts (PNG):**")
        cols = st.columns(len(png_charts))
        for idx, (fname, img_bytes) in enumerate(png_charts.items()):
            with cols[idx]:
                st.download_button(
                    label=f"🖼️ {fname}",
                    data=img_bytes,
                    file_name=fname,
                    mime="image/png",
                    use_container_width=True,
                )

    # AI Anomaly History Table
    st.markdown('<div class="ww-section-title">🚨 AI Anomaly History</div>', unsafe_allow_html=True)
    ai_alerts = [a for a in alerts if a.get("alert_type") == "ai_anomaly"]
    if ai_alerts:
        adf = pd.DataFrame(ai_alerts)[["timestamp", "appliance", "anomaly_score", "reason", "acknowledged"]]
        st.dataframe(adf, use_container_width=True, hide_index=True)
    else:
        st.caption("No AI anomalies recorded.")
