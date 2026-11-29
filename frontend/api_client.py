"""HTTP API client connecting Streamlit to the WattWise FastAPI backend."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple

import requests

DEFAULT_API_URL = os.getenv("WATTWISE_API_URL", "http://127.0.0.1:8000")


class WattWiseAPIClient:
    """Thread-safe REST client with graceful timeout and disconnection handling."""

    def __init__(self, base_url: str = DEFAULT_API_URL, timeout: float = 4.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        url = f"{self.base_url}{path}"
        try:
            resp = requests.request(
                method=method,
                url=url,
                params=params,
                json=json_body,
                timeout=timeout or self.timeout,
            )
            if resp.status_code >= 400:
                try:
                    detail = resp.json().get("detail", resp.text)
                except Exception:
                    detail = resp.text
                return None, f"API Error ({resp.status_code}): {detail}"
            return resp.json(), None
        except requests.exceptions.ConnectionError:
            return None, (
                f"Cannot reach FastAPI backend at {self.base_url}. "
                "Start the backend server with: uvicorn backend.main:app --host 0.0.0.0 --port 8000"
            )
        except requests.exceptions.Timeout:
            return None, f"Backend request timed out ({url})."
        except Exception as exc:
            return None, f"Unexpected client error: {exc}"

    def get_latest(self, source: str = "auto") -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("GET", "/latest", params={"source": source})

    def get_history(
        self,
        period: str = "1h",
        source: str = "auto",
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        limit: int = 2000,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        params: Dict[str, Any] = {"period": period, "source": source, "limit": limit}
        if start_time:
            params["start_time"] = start_time
        if end_time:
            params["end_time"] = end_time
        return self._request("GET", "/history", params=params)

    def get_health(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("GET", "/health")

    def get_control_status(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("GET", "/control/status")

    def get_control_events(self, limit: int = 30) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("GET", "/control/events", params={"limit": limit})

    def post_control(self, payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("POST", "/control", json_body=payload)

    def get_ai_predictions(
        self, source: str = "all", limit: int = 200
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("GET", "/ai/predictions", params={"source": source, "limit": limit})

    def get_ai_alerts(
        self, source: str = "all", limit: int = 100
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("GET", "/ai/alerts", params={"source": source, "limit": limit})

    def train_ai(
        self, data_source: str = "all", contamination: float = 0.05, min_records: int = 30
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request(
            "POST",
            "/ai/train",
            json_body={
                "data_source": data_source,
                "contamination": contamination,
                "min_records": min_records,
            },
            timeout=30.0,
        )

    def ack_alert(self, alert_id: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("POST", "/ai/alerts/ack", json_body={"alert_id": alert_id})

    def get_analytics(
        self,
        source: str = "auto",
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        params: Dict[str, Any] = {"source": source}
        if start_time:
            params["start_time"] = start_time
        if end_time:
            params["end_time"] = end_time
        return self._request("GET", "/analytics", params=params)

    def get_experiments(self, source: str = "all") -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("GET", "/experiments", params={"source": source})

    def create_experiment(self, payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("POST", "/experiments", json_body=payload)

    def start_demo(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("POST", "/demo/start")

    def stop_demo(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("POST", "/demo/stop")

    def seed_demo(self, num_points: int = 120) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("POST", "/demo/seed", params={"num_points": num_points}, timeout=20.0)

    def trigger_demo_anomaly(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("POST", "/demo/anomaly")

    def get_network_info(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        return self._request("GET", "/network/info")
