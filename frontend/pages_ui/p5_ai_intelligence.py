"""Page 5: AI Energy Intelligence — Random Forest Regression & Isolation Forest Anomaly Detection."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.api_client import WattWiseAPIClient
from frontend.charts import anomaly_score_chart, expected_vs_actual_chart
from frontend.styles import fmt_num, fmt_timestamp, metric_card, status_badge


def render(client: WattWiseAPIClient, source_filter: str = "auto") -> None:
    st.markdown("## 🧠 AI Energy Intelligence (Scikit-learn + Joblib)")

    ai_source = "all" if source_filter == "auto" else source_filter
    pred_data, p_err = client.get_ai_predictions(source=ai_source, limit=250)
    alert_data, a_err = client.get_ai_alerts(source=ai_source, limit=100)

    if p_err or a_err:
        st.error(p_err or a_err)
        return

    is_trained = bool(pred_data.get("is_trained"))
    meta = pred_data.get("metadata", {})
    available_rows = int(pred_data.get("available_readings", 0))
    preds = pred_data.get("predictions", [])
    recs = pred_data.get("recommendations", [])
    ai_alerts = (alert_data or {}).get("ai_alerts", [])

    # Model Training Status & Controls
    st.markdown('<div class="ww-section-title">🤖 Model Status & Training Control</div>', unsafe_allow_html=True)
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        metric_card(
            "Model Training Status",
            "Trained" if is_trained else "Not Trained",
            f"Version: {meta.get('model_version') or 'None'} | Joblib persisted",
            accent="green" if is_trained else "amber",
            badge_text="READY" if is_trained else "NOT TRAINED",
            badge_color="green" if is_trained else "amber",
        )
    with m2:
        metric_card(
            "Training Records",
            str(meta.get("training_records", 0)) if is_trained else "0",
            f"Stored readings in DB: {available_rows} (min 30 needed)",
            accent="blue",
        )
    with m3:
        if is_trained:
            led_mae = meta.get("led_mae")
            led_rmse = meta.get("led_rmse")
            fan_mae = meta.get("fan_mae")
            fan_rmse = meta.get("fan_rmse")
            metric_card(
                "RF Regression Metrics (Test Split)",
                f"LED MAE: {led_mae:.3f} W" if led_mae is not None else "N/A",
                (
                    f"LED RMSE: {led_rmse:.3f} W | Fan MAE: {fan_mae:.3f} W | Fan RMSE: {fan_rmse:.3f} W"
                ),
                accent="blue",
            )
        else:
            metric_card(
                "RF Regression Metrics",
                "Not Available",
                "Train models on real readings to compute MAE & RMSE",
                accent="amber",
            )
    with m4:
        if is_trained and alert_data.get("anomaly_evaluated"):
            prec = alert_data.get("precision")
            rec = alert_data.get("recall")
            f1 = alert_data.get("f1_score")
            metric_card(
                "Isolation Forest Evaluation",
                f"F1: {f1:.3f}",
                f"Precision: {prec:.3f} | Recall: {rec:.3f} ({alert_data.get('eval_records')} labeled)",
                accent="green",
                badge_text="EVALUATED",
                badge_color="green",
            )
        elif is_trained:
            metric_card(
                "Isolation Forest Evaluation",
                "Not Yet Evaluated",
                "Precision / Recall / F1 require labeled fault test records (never fabricated)",
                accent="amber",
                badge_text="UNLABELED",
                badge_color="amber",
            )
        else:
            metric_card(
                "Isolation Forest Evaluation",
                "Not Trained",
                "Train model first; Precision/Recall/F1 require labeled test data",
                accent="amber",
            )

    # Train button panel
    with st.expander("Train / Retrain Scikit-learn Models on Stored SQLite Data", expanded=not is_trained):
        tc1, tc2, tc3 = st.columns([1.2, 1, 1])
        with tc1:
            train_src = st.selectbox(
                "Training Data Source",
                options=["all", "hardware", "demo"],
                index=0,
                help="Select 'hardware' to train exclusively on real ESP32 measurements.",
            )
        with tc2:
            contamination = st.slider(
                "Isolation Forest Contamination",
                min_value=0.01,
                max_value=0.20,
                value=0.05,
                step=0.01,
            )
        with tc3:
            st.write("")
            st.write("")
            if st.button("🚀 Train AI Models Now", type="primary", use_container_width=True):
                with st.spinner("Training Random Forest Regressors & Isolation Forest..."):
                    res, t_err = client.train_ai(data_source=train_src, contamination=contamination)
                if t_err:
                    st.error(t_err)
                else:
                    st.success(
                        f"Models trained & saved via Joblib ({res.get('model_version')}). "
                        f"Backfilled {res.get('backfilled_predictions', 0)} predictions."
                    )
                    st.rerun()

    if not is_trained:
        st.warning(
            "AI models are currently **Not Trained**. No fabricated predictions or accuracy scores are shown. "
            "Collect at least 30 valid readings (from ESP32 or Demo Mode) and click **Train AI Models Now** above."
        )
    else:
        pred_df = pd.DataFrame(preds)
        if not pred_df.empty:
            latest_p = pred_df.iloc[-1]
            st.markdown('<div class="ww-section-title">📈 Latest Random Forest Power Prediction vs Actual</div>', unsafe_allow_html=True)
            pc1, pc2, pc3, pc4 = st.columns(4)
            with pc1:
                metric_card(
                    "Expected LED Power",
                    fmt_num(latest_p.get("predicted_led_power"), "W", 2),
                    f"Measured: {fmt_num(latest_p.get('actual_led_power'), 'W', 2)}",
                    accent="blue",
                )
            with pc2:
                metric_card(
                    "LED Prediction Error",
                    fmt_num(latest_p.get("led_error"), "W", 3),
                    "Actual − Expected",
                    accent="red" if abs(float(latest_p.get("led_error") or 0)) > 1.0 else "green",
                )
            with pc3:
                metric_card(
                    "Expected Fan Power",
                    fmt_num(latest_p.get("predicted_fan_power"), "W", 2),
                    f"Measured: {fmt_num(latest_p.get('actual_fan_power'), 'W', 2)}",
                    accent="green",
                )
            with pc4:
                metric_card(
                    "Fan Prediction Error",
                    fmt_num(latest_p.get("fan_error"), "W", 3),
                    "Actual − Expected",
                    accent="red" if abs(float(latest_p.get("fan_error") or 0)) > 0.8 else "green",
                )

            g1, g2 = st.columns(2)
            with g1:
                st.plotly_chart(expected_vs_actual_chart(pred_df, "led"), use_container_width=True)
            with g2:
                st.plotly_chart(expected_vs_actual_chart(pred_df, "fan"), use_container_width=True)

            st.plotly_chart(anomaly_score_chart(pred_df), use_container_width=True)

            with st.expander("Prediction History Table (Latest 50)"):
                cols = [
                    "timestamp",
                    "predicted_led_power",
                    "actual_led_power",
                    "led_error",
                    "predicted_fan_power",
                    "actual_fan_power",
                    "fan_error",
                    "anomaly_score",
                    "is_anomaly",
                    "affected_appliance",
                ]
                show_cols = [c for c in cols if c in pred_df.columns]
                st.dataframe(pred_df[show_cols].tail(50).iloc[::-1], use_container_width=True, hide_index=True)
        else:
            st.info("Models are trained. Waiting for new readings to populate live prediction history.")

    # Anomaly Alerts & Recommendations
    col_anom, col_rec = st.columns([1.2, 1])
    with col_anom:
        st.markdown('<div class="ww-section-title">🚨 Isolation Forest Anomaly Alerts</div>', unsafe_allow_html=True)
        if not ai_alerts:
            st.markdown(
                f"{status_badge('NO ANOMALIES', 'green')} No unusual power consumption patterns flagged.",
                unsafe_allow_html=True,
            )
        else:
            for al in ai_alerts[:12]:
                ack = bool(al.get("acknowledged"))
                badge = status_badge("ACKNOWLEDGED", "blue") if ack else status_badge("ANOMALY", "red")
                st.markdown(
                    f"""
                    <div class="ww-card ww-card-accent-{'blue' if ack else 'red'}" style="padding:10px 14px; margin-bottom:8px;">
                        <div style="display:flex; justify-content:space-between;">
                            <strong>{al.get('appliance') or 'System'} — Score: {al.get('anomaly_score', 'N/A')}</strong>
                            {badge}
                        </div>
                        <div class="ww-sub" style="margin-top:4px;">{al.get('reason', '')}</div>
                        <div class="ww-sub" style="font-size:0.74rem;">🕒 {fmt_timestamp(al.get('timestamp'))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if not ack:
                    if st.button(f"Acknowledge #{al['id']}", key=f"ack_{al['id']}"):
                        client.ack_alert(int(al["id"]))
                        st.rerun()

    with col_rec:
        st.markdown('<div class="ww-section-title">💡 AI Energy Recommendations</div>', unsafe_allow_html=True)
        for rec in recs:
            prio = rec.get("priority", "info")
            accent = "red" if prio == "critical" else ("amber" if prio == "warning" else ("green" if prio == "success" else "blue"))
            st.markdown(
                f"""
                <div class="ww-card ww-card-accent-{accent}" style="padding:12px 14px; margin-bottom:8px;">
                    <div style="display:flex; justify-content:space-between;">
                        <strong>{rec.get('title')}</strong>
                        {status_badge(rec.get('category', 'AI').upper(), accent)}
                    </div>
                    <div class="ww-sub" style="margin-top:6px;">{rec.get('detail')}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
