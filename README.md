
## Live Device Dashboard

**Public URL:** https://wattwise-showcase.vercel.app

Connect a WattWise FastAPI backend and ESP32 to view live hardware readings. Configure the backend URL and the device ID on the page. The hosted HTTPS dashboard requires a backend that is publicly reachable over HTTPS; a local HTTP backend can be used from a dashboard served over local HTTP.

---

# WattWise â€” Smart IoT Energy Monitoring & AI Management Dashboard

WattWise is an IoT-based smart energy monitoring and adaptive automation prototype built for **ESP32 DevKit V1** over **Wi-Fi (HTTP/JSON)**, powered by a **Python FastAPI** backend, **SQLite** persistent storage, **Scikit-learn** machine learning (persisted via **Joblib**), **Pandas** analytics, **Plotly** visualizations, and a dark-themed **Streamlit** dashboard.

---

## 1. Hardware Architecture

| Component | Role | Interface / Pins (ESP32 DevKit V1) |
|---|---|---|
| **ESP32 DevKit V1** | Main Wi-Fi microcontroller | HTTP/JSON over Wi-Fi |
| **INA219 #1** | 12V LED Strip Voltage, Current, Power | I2C (`SDA=21, SCL=22`), Address `0x40` |
| **INA219 #2** | 12V PWM Fan Voltage, Current, Power | I2C (`SDA=21, SCL=22`), Address `0x41` (`A0=VCC`) |
| **HLK-LD2410C** | 24GHz mmWave Human Presence (moving & stationary) | UART2 (`RX=16, TX=17` @ 256000 baud) |
| **DHT22 / AM2302** | Ambient Temperature & Humidity | Digital `GPIO 4` (with 10kÎ© pull-up) |
| **12V LED Strip + MOSFET Driver** | Lighting load | PWM `GPIO 25` (5 kHz) |
| **12V 4-Wire PWM Fan** | Cooling load | PWM `GPIO 26` (25 kHz) |

---

## 2. Project Structure

```text
wattwise_dashboard/
â”œâ”€â”€ backend/
â”‚   â”œâ”€â”€ __init__.py
â”‚   â”œâ”€â”€ config.py            # Paths, LAN IP detection, thresholds, validation bounds
â”‚   â”œâ”€â”€ database.py          # SQLite schema & persistent query helpers
â”‚   â”œâ”€â”€ schemas.py           # Strict Pydantic validation for ESP32 & control payloads
â”‚   â”œâ”€â”€ automation.py        # Deterministic occupancy & temperature automation (separate from AI)
â”‚   â”œâ”€â”€ ai_engine.py         # Random Forest Regression + Isolation Forest + Joblib persistence
â”‚   â”œâ”€â”€ analytics.py         # Pandas hourly/daily/weekly aggregations & experimental savings
â”‚   â”œâ”€â”€ demo_generator.py    # Clearly labeled Demo Mode simulator & seeder
â”‚   â””â”€â”€ main.py              # FastAPI server & all REST API endpoints
â”œâ”€â”€ frontend/
â”‚   â”œâ”€â”€ __init__.py
â”‚   â”œâ”€â”€ api_client.py        # FastAPI HTTP client with offline/error handling
â”‚   â”œâ”€â”€ styles.py            # Dark navy CSS theme, KPI cards, safe missing-value formatting
â”‚   â”œâ”€â”€ charts.py            # Interactive dark-navy Plotly figures
â”‚   â”œâ”€â”€ report_export.py     # CSV, PNG charts, and multi-page PDF report generator
â”‚   â”œâ”€â”€ app.py               # Main Streamlit multipage app + live auto-refresh
â”‚   â””â”€â”€ pages_ui/
â”‚       â”œâ”€â”€ p1_overview.py
â”‚       â”œâ”€â”€ p2_live_monitoring.py
â”‚       â”œâ”€â”€ p3_occupancy_automation.py
â”‚       â”œâ”€â”€ p4_appliance_control.py
â”‚       â”œâ”€â”€ p5_ai_intelligence.py
â”‚       â”œâ”€â”€ p6_energy_analytics.py
â”‚       â”œâ”€â”€ p7_reports.py
â”‚       â””â”€â”€ p8_system_health.py
â”œâ”€â”€ esp32_firmware/
â”‚   â””â”€â”€ wattwise_esp32/
â”‚       â”œâ”€â”€ config.h         # Wi-Fi credentials, Laptop LAN IP, pin mapping
â”‚       â””â”€â”€ wattwise_esp32.ino
â”œâ”€â”€ data/                    # Persistent SQLite database (wattwise.db)
â”œâ”€â”€ models/                  # Saved Joblib ML models & metadata
â”œâ”€â”€ tests/
â”‚   â””â”€â”€ test_wattwise.py     # Automated backend, AI, database, and export test suite
â”œâ”€â”€ .streamlit/config.toml
â”œâ”€â”€ requirements.txt
â””â”€â”€ README.md
```

---

## 3. Setup & Installation

1. **Create/activate a Python 3.10+ environment and install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Find your Laptop's LAN IPv4 address (never use `localhost` on the ESP32):**
   - Windows: run `ipconfig` and look for `IPv4 Address` under your active Wi-Fi adapter (e.g., `192.168.1.105`).
   - Also automatically displayed on **Page 8: System & Sensor Health** and the sidebar once the backend starts.

3. **Allow Port `8000` in Windows Firewall (if prompted or blocked):**
   Ensure private-network inbound TCP traffic on port `8000` is allowed so the ESP32 can reach FastAPI over Wi-Fi.

---

## 4. Running the Application

Start the backend from `wattwise_dashboard/`:

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

For the simple live device monitor, open `http://localhost:8000` on the computer running the backend, or `http://<laptop-lan-ip>:8000` on another device on the same Wi-Fi network. The dashboard connects to this backend automatically. For the full analytics dashboard, start Streamlit separately:

```bash
streamlit run frontend/app.py
```
Then open `http://localhost:8501`.

---

## 5. Hardware Mode vs Demo Mode

### Actual Hardware-Connected Mode (ESP32)
1. Open `esp32_firmware/wattwise_esp32/config.h` in Arduino IDE.
2. Set `WIFI_SSID`, `WIFI_PASSWORD`, and `SERVER_LAN_IP` to your laptop's LAN IPv4 address (connect ESP32 and laptop to the same Wi-Fi network).
3. Install Arduino libraries: `Adafruit INA219`, `DHT sensor library`, `ld2410` (ncmreynolds), and `ArduinoJson`.
4. Flash `wattwise_esp32.ino` to the **ESP32 DevKit V1**.
5. As soon as real telemetry arrives at `POST /readings`, WattWise automatically switches to **LIVE HARDWARE MODE** and replaces any demo data.

### Demo Mode (Testing Without Hardware)
- Use the **Sidebar â†’ Demo Mode Controls** (`â–¶ Start Demo`, `ðŸ“¥ Seed History`, `âš ï¸ Inject Demo Anomaly`).
- All simulated telemetry and demo experiments are explicitly tagged `demo` and displayed with an amber **DEMO / SIMULATION DATA** banner.
- **No fabricated AI accuracy or energy savings:** AI models report `Not Trained` until trained on stored SQLite data, and energy savings report `Awaiting Experiments` until comparable baseline and adaptive experimental runs are logged.

---

## 6. FastAPI Endpoints

- `POST /readings` â€” Validate & store ESP32 telemetry JSON; run deterministic automation & AI inference.
- `GET /latest` â€” Latest telemetry, active mode, connection status, and recent alerts.
- `GET /history` â€” Historical readings by period (`15m`, `1h`, `6h`, `24h`, `7d`, `all`) or custom date range.
- `GET /health` â€” Health & last successful reading timestamp for ESP32, INA219 LED/Fan, LD2410C, DHT22, Wi-Fi, FastAPI, SQLite, and AI models.
- `POST /control` â€” Update appliance ON/OFF, brightness/speed, `auto`/`manual` modes, and automation settings.
- `GET /control/status` â€” Separate **requested** commands and **confirmed** actual ESP32 appliance states.
- `GET /ai/predictions` & `POST /ai/train` â€” Random Forest regression predictions, MAE/RMSE, and training trigger.
- `GET /ai/alerts` & `POST /ai/alerts/ack` â€” Isolation Forest anomaly alerts and evaluation metrics.
- `GET /analytics`, `POST /experiments`, `GET /experiments` â€” Pandas time-bucketed analytics and measured baseline vs adaptive savings.

---

## 7. Running Tests

```bash
pytest tests/test_wattwise.py -v
```

