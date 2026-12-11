import threading


class RequestMetrics:
    """Thread-safe in-process HTTP telemetry for Prometheus /metrics & Admin console."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests_total = 0
        self.errors_5xx_total = 0
        self.duration_ms_sum = 0.0

    def observe(self, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self.requests_total += 1
            if status_code >= 500:
                self.errors_5xx_total += 1
            self.duration_ms_sum += duration_ms

    def snapshot(self) -> tuple[int, int, float, float]:
        with self._lock:
            total = self.requests_total
            err_5xx = self.errors_5xx_total
            error_rate = round((err_5xx / total) * 100, 2) if total > 0 else 0.0
            avg_ms = round(self.duration_ms_sum / total, 2) if total > 0 else 0.0
            return total, err_5xx, error_rate, avg_ms


metrics_store = RequestMetrics()
