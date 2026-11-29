"""Generate the optional WattWise source explorer without replacing the device dashboard."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "web_showcase"
OUT_FILE = OUT_DIR / "source-explorer.html"

INCLUDE_DIRS = ["backend", "frontend", "esp32_firmware", "tests", ".streamlit"]
INCLUDE_FILES = ["README.md", "requirements.txt"]
ALLOWED_EXTS = {".py", ".ino", ".h", ".md", ".txt", ".toml"}


def collect_project_files() -> list[dict[str, str]]:
    files: list[dict[str, str]] = []

    for rel_name in INCLUDE_FILES:
        p = ROOT / rel_name
        if p.is_file():
            files.append(
                {
                    "path": rel_name,
                    "ext": p.suffix.lstrip(".") or "txt",
                    "content": p.read_text(encoding="utf-8", errors="replace"),
                }
            )

    for folder in INCLUDE_DIRS:
        base = ROOT / folder
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix in ALLOWED_EXTS:
                rel = p.relative_to(ROOT).as_posix()
                files.append(
                    {
                        "path": rel,
                        "ext": p.suffix.lstrip(".") or "txt",
                        "content": p.read_text(encoding="utf-8", errors="replace"),
                    }
                )
    return files


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>WattWise — Smart IoT Energy &amp; AI Dashboard Codebase</title>
  <style>
    :root {
      --bg: #070d1a;
      --bg-elev: #0d1629;
      --card: #111c33;
      --border: #1e2d4a;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --blue: #38bdf8;
      --green: #10b981;
      --indigo: #818cf8;
      --amber: #f59e0b;
      --red: #ef4444;
      --mono: "JetBrains Mono", "Fira Code", Consolas, Monaco, monospace;
      --sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
      margin: 0;
      font-family: var(--sans);
      background: radial-gradient(circle at 15% 10%, #102042 0%, var(--bg) 45%);
      color: var(--text);
      line-height: 1.6;
    }
    a { color: var(--blue); text-decoration: none; }
    a:hover { text-decoration: underline; }

    /* Navbar */
    .navbar {
      position: sticky; top: 0; z-index: 50;
      backdrop-filter: blur(12px);
      background: rgba(7, 13, 26, 0.85);
      border-bottom: 1px solid var(--border);
    }
    .nav-inner {
      max-width: 1280px; margin: 0 auto; padding: 14px 24px;
      display: flex; align-items: center; justify-content: space-between; gap: 16px;
    }
    .brand {
      display: flex; align-items: center; gap: 10px;
      font-weight: 800; font-size: 1.2rem; letter-spacing: -0.02em;
    }
    .brand-badge {
      background: rgba(16, 185, 129, 0.14);
      border: 1px solid rgba(16, 185, 129, 0.35);
      color: #34d399; font-size: 0.72rem; padding: 2px 9px; border-radius: 999px;
      font-weight: 600;
    }
    .nav-links { display: flex; gap: 20px; align-items: center; flex-wrap: wrap; }
    .nav-links a { color: var(--muted); font-size: 0.9rem; font-weight: 500; }
    .nav-links a:hover { color: var(--text); text-decoration: none; }

    .btn {
      display: inline-flex; align-items: center; gap: 8px;
      padding: 9px 16px; border-radius: 9px; font-weight: 600; font-size: 0.88rem;
      cursor: pointer; border: 1px solid var(--border);
      background: var(--card); color: var(--text); transition: all 0.18s ease;
    }
    .btn:hover { border-color: var(--blue); transform: translateY(-1px); }
    .btn-primary {
      background: linear-gradient(135deg, #0284c7, #2563eb);
      border-color: transparent; color: #fff;
    }
    .btn-primary:hover { filter: brightness(1.1); }
    .btn-green {
      background: linear-gradient(135deg, #059669, #10b981);
      border-color: transparent; color: #fff;
    }

    .container { max-width: 1280px; margin: 0 auto; padding: 0 24px; }

    /* Hero */
    .hero { padding: 64px 0 42px; text-align: center; }
    .hero-pill {
      display: inline-block; padding: 6px 14px; border-radius: 999px;
      background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.35);
      color: var(--blue); font-size: 0.82rem; font-weight: 600; margin-bottom: 18px;
    }
    .hero h1 {
      font-size: clamp(2rem, 4.5vw, 3.3rem);
      line-height: 1.15; margin: 0 auto 16px; max-width: 840px; font-weight: 800;
      background: linear-gradient(90deg, #f8fafc 10%, #38bdf8 55%, #34d399 95%);
      -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    }
    .hero p {
      max-width: 720px; margin: 0 auto 28px; color: var(--muted); font-size: 1.05rem;
    }
    .hero-actions { display: flex; gap: 12px; justify-content: center; flex-wrap: wrap; }

    .stats-row {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
      gap: 14px; margin: 40px 0 20px;
    }
    .stat-card {
      background: var(--card); border: 1px solid var(--border); border-radius: 12px;
      padding: 16px; text-align: left;
    }
    .stat-card .k { font-size: 0.75rem; text-transform: uppercase; color: var(--muted); font-weight: 600; }
    .stat-card .v { font-size: 1.45rem; font-weight: 700; margin-top: 4px; color: var(--text); }
    .stat-card .s { font-size: 0.78rem; color: var(--blue); margin-top: 2px; }

    /* Sections */
    section { padding: 36px 0; }
    .sec-title {
      font-size: 1.5rem; font-weight: 700; margin: 0 0 8px;
      display: flex; align-items: center; gap: 10px;
    }
    .sec-sub { color: var(--muted); margin: 0 0 24px; font-size: 0.95rem; }

    .grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; }
    .grid-4 { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; }
    .card {
      background: var(--card); border: 1px solid var(--border); border-radius: 14px;
      padding: 20px;
    }
    .card h3 { margin: 0 0 8px; font-size: 1.02rem; color: var(--text); }
    .card p { margin: 0; font-size: 0.88rem; color: var(--muted); }
    .tag-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
    .tag {
      font-size: 0.74rem; padding: 3px 9px; border-radius: 6px;
      background: rgba(148, 163, 184, 0.12); color: #cbd5e1; border: 1px solid var(--border);
    }

    /* Code Explorer */
    .explorer {
      display: grid; grid-template-columns: 300px 1fr;
      background: var(--bg-elev); border: 1px solid var(--border); border-radius: 16px;
      overflow: hidden; min-height: 640px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
    }
    @media (max-width: 900px) {
      .explorer { grid-template-columns: 1fr; }
    }
    .tree-pane {
      background: #091122; border-right: 1px solid var(--border);
      display: flex; flex-direction: column;
    }
    .tree-header {
      padding: 14px; border-bottom: 1px solid var(--border);
    }
    .search-box {
      width: 100%; padding: 8px 12px; border-radius: 8px;
      background: var(--card); border: 1px solid var(--border);
      color: var(--text); font-size: 0.86rem; outline: none;
    }
    .search-box:focus { border-color: var(--blue); }
    .file-list {
      overflow-y: auto; max-height: 600px; padding: 8px;
    }
    .file-item {
      display: flex; justify-content: space-between; align-items: center;
      padding: 8px 10px; border-radius: 8px; cursor: pointer;
      font-size: 0.83rem; font-family: var(--mono); color: var(--muted);
      margin-bottom: 2px; transition: background 0.12s;
    }
    .file-item:hover { background: rgba(56, 189, 248, 0.08); color: var(--text); }
    .file-item.active {
      background: rgba(56, 189, 248, 0.16); color: var(--blue);
      border: 1px solid rgba(56, 189, 248, 0.35);
    }
    .file-ext {
      font-size: 0.68rem; padding: 1px 6px; border-radius: 4px;
      background: rgba(148, 163, 184, 0.14); color: #94a3b8;
    }

    .code-pane { display: flex; flex-direction: column; min-width: 0; }
    .code-toolbar {
      display: flex; justify-content: space-between; align-items: center; gap: 12px;
      padding: 12px 18px; background: #0c1528; border-bottom: 1px solid var(--border);
      flex-wrap: wrap;
    }
    .current-path {
      font-family: var(--mono); font-size: 0.88rem; color: var(--blue); font-weight: 600;
    }
    .code-meta { font-size: 0.78rem; color: var(--muted); margin-left: 10px; }
    .toolbar-actions { display: flex; gap: 8px; }
    .code-scroll {
      flex: 1; overflow: auto; max-height: 620px; padding: 16px 0;
      background: #080f1e; font-family: var(--mono); font-size: 0.83rem; line-height: 1.55;
    }
    .code-table { width: 100%; border-collapse: collapse; }
    .ln {
      user-select: none; text-align: right; padding: 0 14px 0 16px;
      color: #475569; width: 1%; white-space: nowrap; vertical-align: top;
    }
    .lc {
      padding: 0 18px 0 6px; white-space: pre; color: #e2e8f0;
    }
    .tok-kw { color: #c084fc; font-weight: 600; }
    .tok-str { color: #34d399; }
    .tok-cmt { color: #64748b; font-style: italic; }
    .tok-num { color: #fbbf24; }

    /* Table */
    table.spec {
      width: 100%; border-collapse: collapse; background: var(--card);
      border: 1px solid var(--border); border-radius: 12px; overflow: hidden;
    }
    table.spec th, table.spec td {
      text-align: left; padding: 12px 16px; border-bottom: 1px solid var(--border); font-size: 0.88rem;
    }
    table.spec th { background: #0c1528; color: var(--blue); font-weight: 600; }
    table.spec tr:last-child td { border-bottom: none; }
    code.inline {
      font-family: var(--mono); background: rgba(56, 189, 248, 0.12);
      color: #7dd3fc; padding: 2px 6px; border-radius: 5px; font-size: 0.82rem;
    }

    footer {
      border-top: 1px solid var(--border); padding: 28px 0; margin-top: 40px;
      text-align: center; color: var(--muted); font-size: 0.85rem;
    }
  </style>
</head>
<body>
  <header class="navbar">
    <div class="nav-inner">
      <div class="brand">
        <span>⚡ WattWise</span>
        <span class="brand-badge">Open Source IoT + AI</span>
      </div>
      <nav class="nav-links">
        <a href="#architecture">Architecture</a>
        <a href="#pages">8 Dashboard Pages</a>
        <a href="#codebase">Browse Code</a>
        <a href="#quickstart">Quick Start</a>
        <button class="btn btn-green" id="downloadZipBtn">⬇ Download Full Project (.zip)</button>
      </nav>
    </div>
  </header>

  <main class="container">
    <section class="hero">
      <div class="hero-pill">ESP32 DevKit V1 &bull; FastAPI &bull; SQLite &bull; Scikit-learn &bull; Streamlit</div>
      <h1>WattWise Smart IoT Energy Monitoring &amp; AI Management</h1>
      <p>
        An end-to-end smart energy prototype measuring individual 12V LED and PWM fan loads via dual INA219 sensors,
        detecting moving &amp; stationary human presence with 24GHz mmWave radar (HLK-LD2410C), running deterministic
        automation, and detecting electrical anomalies with Random Forest &amp; Isolation Forest.
      </p>
      <div class="hero-actions">
        <a class="btn btn-primary" href="#codebase">💻 Explore &amp; Copy Source Code</a>
        <button class="btn btn-green" id="downloadZipBtn2">📦 Download All Files (.zip)</button>
        <a class="btn" href="#quickstart">🚀 Run Locally Guide</a>
      </div>

      <div class="stats-row">
        <div class="stat-card">
          <div class="k">Total Source Files</div>
          <div class="v" id="statFiles">0</div>
          <div class="s">Modular Python + ESP32 C++</div>
        </div>
        <div class="stat-card">
          <div class="k">Dashboard Views</div>
          <div class="v">8 Pages</div>
          <div class="s">Dark-Navy Streamlit + Plotly</div>
        </div>
        <div class="stat-card">
          <div class="k">ML Approaches</div>
          <div class="v">2 Models</div>
          <div class="s">Random Forest + Isolation Forest</div>
        </div>
        <div class="stat-card">
          <div class="k">Transport</div>
          <div class="v">HTTP / JSON</div>
          <div class="s">ESP32 ↔ FastAPI over Wi-Fi LAN</div>
        </div>
      </div>
    </section>

    <section id="architecture">
      <h2 class="sec-title">🔌 Hardware &amp; Stack Architecture</h2>
      <p class="sec-sub">Built for engineering evaluation with strict separation between deterministic automation and AI analytics.</p>
      <table class="spec">
        <thead>
          <tr><th>Subsystem</th><th>Component / Technology</th><th>Role &amp; Interface</th></tr>
        </thead>
        <tbody>
          <tr><td>Microcontroller</td><td>ESP32 DevKit V1</td><td>Reads all sensors &amp; controls PWM actuators over Wi-Fi LAN HTTP/JSON</td></tr>
          <tr><td>Load Sensing</td><td>2× INA219 (`0x40` LED, `0x41` Fan)</td><td>Measures Voltage (V), Current (A), and Power (W) over I2C (`SDA=21, SCL=22`)</td></tr>
          <tr><td>Presence Radar</td><td>HLK-LD2410C (24GHz mmWave)</td><td>Detects moving &amp; stationary humans + distance via UART2 (`RX=16, TX=17`)</td></tr>
          <tr><td>Environment</td><td>DHT22 / AM2302</td><td>Measures room temperature &amp; humidity (`GPIO 4`) for fan speed control</td></tr>
          <tr><td>Actuators</td><td>12V LED Strip + 12V 4-Wire PWM Fan</td><td>MOSFET LED driver (`GPIO 25`, 5 kHz) &amp; Fan PWM (`GPIO 26`, 25 kHz)</td></tr>
          <tr><td>Backend &amp; Storage</td><td>Python FastAPI + SQLite + Pandas</td><td>Validates telemetry, persists history, computes energy &amp; analytics</td></tr>
          <tr><td>AI Engine</td><td>Scikit-learn + Joblib</td><td>Random Forest Regression (expected power) &amp; Isolation Forest (anomalies)</td></tr>
        </tbody>
      </table>
    </section>

    <section id="pages">
      <h2 class="sec-title">🖥️ 8-Page Streamlit Dashboard</h2>
      <p class="sec-sub">Every module is cleanly organized inside <code class="inline">frontend/pages_ui/</code>.</p>
      <div class="grid-4">
        <div class="card"><h3>1. Overview</h3><p>Live total/LED/fan power &amp; energy, room occupancy, temp/humidity, ESP32 status, and alerts.</p></div>
        <div class="card"><h3>2. Live Monitoring</h3><p>Real-time V/I/P/Wh telemetry, brightness &amp; fan speed commands, selectable time windows.</p></div>
        <div class="card"><h3>3. Occupancy &amp; Automation</h3><p>Moving vs stationary target hold, absence delay timer, brightness &amp; temp-fan rules.</p></div>
        <div class="card"><h3>4. Appliance Control</h3><p>Manual override priority with separate Requested Command vs Confirmed Actual State.</p></div>
        <div class="card"><h3>5. AI Energy Intelligence</h3><p>Random Forest expected vs actual power (MAE/RMSE) &amp; Isolation Forest anomaly alerts.</p></div>
        <div class="card"><h3>6. Energy Analytics</h3><p>Hourly/daily/weekly charts, occupied vs unoccupied split, experimental savings.</p></div>
        <div class="card"><h3>7. Reports</h3><p>Date-range energy summaries with CSV, multi-page PDF, and PNG chart exports.</p></div>
        <div class="card"><h3>8. System &amp; Sensor Health</h3><p>Live diagnostics &amp; last valid timestamps for ESP32, all 4 sensors, Wi-Fi, DB, and AI.</p></div>
      </div>
    </section>

    <section id="codebase">
      <h2 class="sec-title">💻 Interactive Source Code Explorer</h2>
      <p class="sec-sub">Click any file on the left to inspect syntax-highlighted code, copy it, or download it directly.</p>
      <div class="explorer">
        <div class="tree-pane">
          <div class="tree-header">
            <input type="text" id="fileSearch" class="search-box" placeholder="Filter files (e.g. main.py, .ino)..." />
          </div>
          <div class="file-list" id="fileList"></div>
        </div>
        <div class="code-pane">
          <div class="code-toolbar">
            <div>
              <span class="current-path" id="currentPath">Select a file</span>
              <span class="code-meta" id="codeMeta"></span>
            </div>
            <div class="toolbar-actions">
              <button class="btn" id="copyBtn">📋 Copy Code</button>
              <button class="btn btn-primary" id="downloadFileBtn">⬇ Download File</button>
            </div>
          </div>
          <div class="code-scroll">
            <table class="code-table" id="codeTable"></table>
          </div>
        </div>
      </div>
    </section>

    <section id="quickstart">
      <h2 class="sec-title">🚀 Local Execution &amp; ESP32 Setup</h2>
      <p class="sec-sub">Run the FastAPI server and Streamlit dashboard on your laptop, then point the ESP32 to your laptop's LAN IP.</p>
      <div class="grid-3">
        <div class="card">
          <h3>Step 1 — Install Dependencies</h3>
          <p><code class="inline">pip install -r requirements.txt</code></p>
          <div class="tag-row"><span class="tag">Python 3.10+</span><span class="tag">FastAPI</span><span class="tag">Streamlit</span></div>
        </div>
        <div class="card">
          <h3>Step 2 — Launch Backend &amp; UI</h3>
          <p>
            Terminal 1: <code class="inline">uvicorn backend.main:app --host 0.0.0.0 --port 8000</code><br/>
            Terminal 2: <code class="inline">streamlit run frontend/app.py</code>
          </p>
          <div class="tag-row"><span class="tag">Port 8000</span><span class="tag">Port 8501</span></div>
        </div>
        <div class="card">
          <h3>Step 3 — Flash ESP32</h3>
          <p>Set <code class="inline">WIFI_SSID</code>, <code class="inline">WIFI_PASSWORD</code>, and <code class="inline">SERVER_LAN_IP</code> in <code class="inline">esp32_firmware/wattwise_esp32/config.h</code> and flash.</p>
          <div class="tag-row"><span class="tag">No localhost on ESP32</span><span class="tag">Demo Mode Included</span></div>
        </div>
      </div>
    </section>
  </main>

  <footer>
    WattWise Smart IoT Energy Monitoring &amp; AI Management System &bull; Complete Open-Source Project Portal
  </footer>

  <script id="wattwise-files-json" type="application/json">__FILES_JSON__</script>
  <script>
    const FILES = JSON.parse(document.getElementById("wattwise-files-json").textContent);
    document.getElementById("statFiles").textContent = FILES.length;

    const fileListEl = document.getElementById("fileList");
    const searchEl = document.getElementById("fileSearch");
    const currentPathEl = document.getElementById("currentPath");
    const codeMetaEl = document.getElementById("codeMeta");
    const codeTableEl = document.getElementById("codeTable");
    const copyBtn = document.getElementById("copyBtn");
    const downloadFileBtn = document.getElementById("downloadFileBtn");

    let activeFile = FILES[0] || null;

    function escHtml(s) {
      return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }

    function highlightLine(line, ext) {
      if (ext === "py" || ext === "toml") {
        const re = /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|#.*$|\b(?:def|class|import|from|return|if|elif|else|for|while|with|as|try|except|finally|raise|async|await|True|False|None|and|or|not|in|is|yield)\b)/gm;
        let out = "";
        let last = 0;
        let m;
        while ((m = re.exec(line)) !== null) {
          out += escHtml(line.slice(last, m.index));
          const tok = m[0];
          if (tok.startsWith("#")) {
            out += `<span class="tok-cmt">${escHtml(tok)}</span>`;
          } else if (tok.startsWith('"') || tok.startsWith("'")) {
            out += `<span class="tok-str">${escHtml(tok)}</span>`;
          } else {
            out += `<span class="tok-kw">${escHtml(tok)}</span>`;
          }
          last = re.lastIndex;
        }
        out += escHtml(line.slice(last));
        return out;
      }
      if (ext === "ino" || ext === "h") {
        const re = /("(?:\\.|[^"\\])*"|\/\/.*$|#(?:include|define|ifndef|endif|if|else)\b|\b(?:void|int|float|bool|unsigned|long|String|return|if|else|for|while|true|false|nullptr)\b)/gm;
        let out = "";
        let last = 0;
        let m;
        while ((m = re.exec(line)) !== null) {
          out += escHtml(line.slice(last, m.index));
          const tok = m[0];
          if (tok.startsWith("//")) {
            out += `<span class="tok-cmt">${escHtml(tok)}</span>`;
          } else if (tok.startsWith('"')) {
            out += `<span class="tok-str">${escHtml(tok)}</span>`;
          } else {
            out += `<span class="tok-kw">${escHtml(tok)}</span>`;
          }
          last = re.lastIndex;
        }
        out += escHtml(line.slice(last));
        return out;
      }
      return escHtml(line);
    }

    function renderCode(file) {
      if (!file) return;
      activeFile = file;
      currentPathEl.textContent = file.path;
      const lines = file.content.split(/\r?\n/);
      codeMetaEl.textContent = `${lines.length} lines • ${(file.content.length / 1024).toFixed(1)} KB`;

      const rows = lines.map((ln, idx) =>
        `<tr><td class="ln">${idx + 1}</td><td class="lc">${highlightLine(ln, file.ext)}</td></tr>`
      ).join("");
      codeTableEl.innerHTML = rows;
      renderFileList(searchEl.value);
    }

    function renderFileList(filterText = "") {
      const q = filterText.trim().toLowerCase();
      const filtered = FILES.filter(f => f.path.toLowerCase().includes(q));
      fileListEl.innerHTML = filtered.map(f => {
        const isActive = activeFile && activeFile.path === f.path ? "active" : "";
        return `<div class="file-item ${isActive}" data-path="${escHtml(f.path)}">
          <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escHtml(f.path)}</span>
          <span class="file-ext">${escHtml(f.ext)}</span>
        </div>`;
      }).join("");

      fileListEl.querySelectorAll(".file-item").forEach(el => {
        el.addEventListener("click", () => {
          const target = FILES.find(x => x.path === el.getAttribute("data-path"));
          if (target) renderCode(target);
        });
      });
    }

    searchEl.addEventListener("input", () => renderFileList(searchEl.value));

    copyBtn.addEventListener("click", async () => {
      if (!activeFile) return;
      try {
        await navigator.clipboard.writeText(activeFile.content);
        copyBtn.textContent = "✅ Copied!";
        setTimeout(() => copyBtn.textContent = "📋 Copy Code", 1800);
      } catch {
        alert("Copy failed — use Download File instead.");
      }
    });

    downloadFileBtn.addEventListener("click", () => {
      if (!activeFile) return;
      const blob = new Blob([activeFile.content], { type: "text/plain;charset=utf-8" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = activeFile.path.split("/").pop();
      a.click();
      URL.revokeObjectURL(a.href);
    });

    // Minimal zero-dependency uncompressed ZIP builder (Store method 0) so visitors can download the whole project!
    function crc32(bytes) {
      let c = -1;
      for (let i = 0; i < bytes.length; i++) {
        c = (c >>> 8) ^ CRC_TABLE[(c ^ bytes[i]) & 0xff];
      }
      return (c ^ -1) >>> 0;
    }
    const CRC_TABLE = (() => {
      const t = new Uint32Array(256);
      for (let n = 0; n < 256; n++) {
        let c = n;
        for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
        t[n] = c;
      }
      return t;
    })();

    function downloadAllZip() {
      const enc = new TextEncoder();
      const parts = [];
      const central = [];
      let offset = 0;

      for (const f of FILES) {
        const nameBytes = enc.encode("wattwise_dashboard/" + f.path);
        const dataBytes = enc.encode(f.content);
        const crc = crc32(dataBytes);

        const lh = new ArrayBuffer(30);
        const lv = new DataView(lh);
        lv.setUint32(0, 0x04034b50, true);
        lv.setUint16(4, 20, true);
        lv.setUint16(8, 0, true); // store
        lv.setUint32(14, crc, true);
        lv.setUint32(18, dataBytes.length, true);
        lv.setUint32(22, dataBytes.length, true);
        lv.setUint16(26, nameBytes.length, true);

        const ch = new ArrayBuffer(46);
        const cv = new DataView(ch);
        cv.setUint32(0, 0x02014b50, true);
        cv.setUint16(4, 20, true);
        cv.setUint16(6, 20, true);
        cv.setUint32(16, crc, true);
        cv.setUint32(20, dataBytes.length, true);
        cv.setUint32(24, dataBytes.length, true);
        cv.setUint16(28, nameBytes.length, true);
        cv.setUint32(42, offset, true);

        parts.push(new Uint8Array(lh), nameBytes, dataBytes);
        central.push(new Uint8Array(ch), nameBytes);
        offset += 30 + nameBytes.length + dataBytes.length;
      }

      const centralSize = central.reduce((s, a) => s + a.length, 0);
      const eocd = new ArrayBuffer(22);
      const ev = new DataView(eocd);
      ev.setUint32(0, 0x06054b50, true);
      ev.setUint16(8, FILES.length, true);
      ev.setUint16(10, FILES.length, true);
      ev.setUint32(12, centralSize, true);
      ev.setUint32(16, offset, true);

      const blob = new Blob([...parts, ...central, new Uint8Array(eocd)], { type: "application/zip" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "wattwise_dashboard.zip";
      a.click();
      URL.revokeObjectURL(a.href);
    }

    document.getElementById("downloadZipBtn").addEventListener("click", downloadAllZip);
    document.getElementById("downloadZipBtn2").addEventListener("click", downloadAllZip);

    if (activeFile) renderCode(activeFile);
  </script>
</body>
</html>
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = collect_project_files()
    # Escape </script> sequences safely inside embedded JSON
    files_json = json.dumps(files, ensure_ascii=False).replace("</", "<\\/")
    html = HTML_TEMPLATE.replace("__FILES_JSON__", files_json)
    OUT_FILE.write_text(html, encoding="utf-8")
    print(f"Generated {OUT_FILE} with {len(files)} embedded source files ({len(html):,} bytes).")


if __name__ == "__main__":
    main()
