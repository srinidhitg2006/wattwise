# WattWise Smart Energy Monitoring

WattWise is an ESP32-based energy-monitoring and appliance-automation prototype. It combines a FastAPI service, a Streamlit analytics dashboard, an optional static dashboard for Netlify, and firmware for ESP32 DevKit V1.

## Features

- Monitors LED and fan voltage, current, power, and energy, plus temperature, humidity, and occupancy.
- Provides occupancy- and temperature-based appliance automation and manual controls.
- Stores readings in SQLite and provides historical analytics, reports, and AI anomaly/forecast endpoints.
- Includes a browser Demo Mode with simulated sensor readings, charts, occupancy automation, temperature response, insights, and local-only LED/fan controls. Demo controls never send hardware commands.
- Separates the Netlify-hosted dashboard from the FastAPI backend and ESP32 service.

## Technology

- Backend: Python 3.10+, FastAPI, Uvicorn, SQLite, Pandas, scikit-learn
- Full local dashboard: Streamlit and Plotly
- Netlify dashboard: static HTML/CSS/JavaScript, built with Vite
- Firmware: Arduino framework for ESP32, INA219, DHT22, and LD2410C sensors

## Project layout

```text
backend/                 FastAPI API, database, automation, analytics, AI
frontend/                Streamlit dashboard and report generation
esp32_firmware/          ESP32 firmware and setup notes
web_showcase/            Static live/demo dashboard (Netlify build input)
tests/                   Backend tests
data/                    Local SQLite data (not for version control)
models/                  Local generated ML models (not for version control)
netlify.toml              Netlify build and SPA fallback
package.json              Vite scripts and dependency
requirements.txt          Python dependencies
```

## Local setup

### Python backend and full Streamlit dashboard

Create and activate a Python 3.10+ virtual environment, then install dependencies and start the API:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

In another terminal, launch the full dashboard:

```bash
streamlit run frontend/app.py
```

Open `http://localhost:8501`. The API is available at `http://localhost:8000`.

### Netlify dashboard and Demo Mode

Install the JavaScript dependencies and start the Vite development server:

```bash
npm install
Copy-Item .env.example .env
npm run dev
```

Open the local URL printed by Vite (normally `http://localhost:5173`). The example configuration starts in Demo Mode. The simulator runs entirely in the browser and does not require the backend or ESP32.

Configuration keys:

| Variable | Local example | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | FastAPI URL used when connecting in live mode |
| `VITE_WS_URL` | `ws://localhost:8000/ws/live` | WebSocket URL reserved for live streaming |
| `VITE_APP_MODE` | `demo` | Starts in Demo Mode; set to `production` to start in live/idle mode |
| `WATTWISE_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated browser origins allowed by FastAPI |

The current dashboard uses REST polling for live readings; the FastAPI service does not yet expose a WebSocket endpoint. `VITE_WS_URL` is configured for a future streaming integration.

## ESP32 hardware

1. Copy the placeholder values in `esp32_firmware/wattwise_esp32/config.h` to your own local configuration; set the Wi-Fi SSID, Wi-Fi password, and the computer's LAN IP. Do not commit real credentials.
2. Connect the ESP32 and backend host to the same Wi-Fi network. The ESP32 must use the host's LAN IP, not `localhost`.
3. Install the firmware's Arduino dependencies (Adafruit INA219, DHT sensor library, LD2410, and ArduinoJson), then flash `wattwise_esp32.ino`.
4. Open the dashboard's live mode and connect it to the publicly reachable backend URL. Live appliance controls stay disabled until a fresh ESP32 heartbeat is received.

See [esp32_firmware/README.md](esp32_firmware/README.md) for the sensor/pin summary.

## Tests

```bash
pytest tests/test_wattwise.py -v
```

## Netlify deployment

1. Push this repository to GitHub and import it in Netlify.
2. Set the build command to `npm run build` and the publish directory to `dist` (also defined in `netlify.toml`).
3. Set `VITE_API_BASE_URL` to the HTTPS URL of the separately hosted FastAPI backend.
4. Set `VITE_WS_URL` to the future WebSocket endpoint if/when one is deployed; live dashboard updates currently use REST polling.
5. Set `VITE_APP_MODE` to `production` for a live-first site or `demo` to start with the simulator. The Netlify configuration defaults to Demo Mode.
6. Deploy. The SPA fallback in `netlify.toml` serves the dashboard on direct navigation and refreshes.

Demo Mode is fully browser-local: its LED/fan controls never call the backend. In live mode, configure the backend URL and device ID in the dashboard. Browsers require an HTTPS backend when the site is served over HTTPS.

## Backend hosting (Render or Railway)

Deploy the Python service separately from Netlify. Use the repository root as the build context:

- Install command: `pip install -r requirements.txt`
- Start command: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
- Configure `WATTWISE_CORS_ORIGINS` as a comma-separated list containing the deployed Netlify site origin (and any local development origin needed).
- Configure `WATTWISE_DB_PATH` to a persistent volume path if readings must survive redeployments. SQLite storage on an ephemeral filesystem is not persistent.

The ESP32 sends telemetry to the backend host over Wi-Fi. Netlify hosts only the browser dashboard; it does not host the FastAPI service or ESP32 communication process.

## Repository

The intended GitHub repository name is `WattWise-Smart-Energy-Monitoring`. Keep local `.env` files, Wi-Fi credentials, SQLite databases, virtual environments, `node_modules`, build output, and generated model files out of commits.
