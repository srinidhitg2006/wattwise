"""Central configuration for WattWise backend and hardware thresholds."""

from __future__ import annotations

import os
import socket
from pathlib import Path

BASE_DIR: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = BASE_DIR / "data"
MODELS_DIR: Path = BASE_DIR / "models"

DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH: Path = Path(os.getenv("WATTWISE_DB_PATH", str(DATA_DIR / "wattwise.db")))

API_HOST: str = os.getenv("WATTWISE_API_HOST", "0.0.0.0")
API_PORT: int = int(os.getenv("WATTWISE_API_PORT", "8000"))

# How long before an idle ESP32 / sensor is considered disconnected
ESP32_TIMEOUT_SEC: int = int(os.getenv("WATTWISE_ESP32_TIMEOUT_SEC", "15"))

# Default deterministic automation parameters
DEFAULT_ABSENCE_DELAY_SEC: int = 30
DEFAULT_AUTO_LED_BRIGHTNESS: int = 80
DEFAULT_DIMMED_LED_BRIGHTNESS: int = 0
DEFAULT_FAN_TEMP_LOW_C: float = 25.0
DEFAULT_FAN_TEMP_HIGH_C: float = 33.0
DEFAULT_FAN_MIN_SPEED_PCT: int = 30

# Physical sensor validation limits (reject impossible spikes/corrupted packets)
MAX_VOLTAGE_V: float = 30.0
MAX_CURRENT_A: float = 10.0
MAX_POWER_W: float = 300.0
MIN_TEMP_C: float = -40.0
MAX_TEMP_C: float = 85.0
MIN_HUMIDITY_PCT: float = 0.0
MAX_HUMIDITY_PCT: float = 100.0
MAX_DISTANCE_CM: int = 1000


def get_local_lan_ip() -> str:
    """Detect the laptop's primary LAN IPv4 address for ESP32 communication."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        return ip
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()
