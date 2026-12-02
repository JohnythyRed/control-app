"""Metrics from Prometheus. Only fixed, named queries (no free PromQL from the outside)."""
import time

import httpx

from . import config

FS = 'fstype=~"ext4|xfs|btrfs"'

# name -> (title, unit, PromQL). Each query returns one or more series.
SERIES = {
    "cpu": ("CPU", "%", '100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[2m])))'),
    "ram": ("RAM", "%", "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)"),
    "disk": ("Disky", "%", f"100 * (1 - max by (mountpoint) (node_filesystem_avail_bytes{{{FS}}}) "
                            f"/ max by (mountpoint) (node_filesystem_size_bytes{{{FS}}}))"),
    "temp": ("Teplota CPU", "°C", 'max(node_hwmon_temp_celsius * on(chip) group_left(chip_name) '
                                  'node_hwmon_chip_names{chip_name="coretemp"})'),
    # Estimate from monitoring/prometheus/power.rules.yml: measured CPU + RAM, rest of the PC is a fixed estimate.
    "power": ("Příkon (odhad)", "W", "homelab:power_watts"),
    "cost": ("Elektřina – odhad za měsíc", "Kč", "homelab:electricity_czk_per_month"),
    "net": ("Síť", "Mb/s", '8 * sum(rate(node_network_receive_bytes_total{device!~"lo|veth.*|br-.*|docker.*"}[2m])'
                           ' + rate(node_network_transmit_bytes_total{device!~"lo|veth.*|br-.*|docker.*"}[2m])) / 1e6'),
}

RANGES = {"1h": 3600, "6h": 6 * 3600, "24h": 24 * 3600, "7d": 7 * 24 * 3600}

CONTAINER_MEM = 'sum by (name) (container_memory_working_set_bytes{name!=""})'
CONTAINER_CPU = '100 * sum by (name) (rate(container_cpu_usage_seconds_total{name!=""}[2m]))'


def _query(expr: str) -> list[dict]:
    r = httpx.get(f"{config.PROMETHEUS_URL}/api/v1/query", params={"query": expr}, timeout=15)
    r.raise_for_status()
    return r.json()["data"]["result"]


def _label(metric: dict) -> str:
    return metric.get("mountpoint") or metric.get("name") or ""


def overview() -> dict:
    out = {}
    for key, (title, unit, expr) in SERIES.items():
        try:
            res = _query(expr)
        except httpx.HTTPError:
            res = []
        out[key] = {
            "title": title,
            "unit": unit,
            "values": [{"label": _label(s["metric"]), "value": round(float(s["value"][1]), 1)} for s in res],
        }
    return out


MAX_SPAN = 31 * 24 * 3600  # Prometheus keeps 30 days


def series(key: str, range_key: str | None = None, start: float | None = None, end: float | None = None) -> dict:
    """Points for one chart: a preset range ("6h") or an own window (start / end as unix seconds)."""
    title, unit, expr = SERIES[key]
    now = time.time()
    if start is None:
        end = now
        start = end - RANGES[range_key or "6h"]
    else:
        end = min(end or now, now)
        start = max(start, end - MAX_SPAN)
        if start >= end:
            raise ValueError("start must be before end")
    span = end - start
    step = max(30, int(span // 160))  # about 160 points per chart
    r = httpx.get(f"{config.PROMETHEUS_URL}/api/v1/query_range",
                  params={"query": expr, "start": start, "end": end, "step": step}, timeout=20)
    r.raise_for_status()
    return {
        "key": key, "title": title, "unit": unit, "range": range_key, "start": int(start), "end": int(end),
        "step": step,
        "series": [
            {"label": _label(s["metric"]) or title,
             "points": [[int(t), round(float(v), 2)] for t, v in s["values"]]}
            for s in r.json()["data"]["result"]
        ],
    }


def per_container() -> dict[str, dict]:
    """Current RAM (bytes) and CPU (% of one core) per container name."""
    out: dict[str, dict] = {}
    try:
        for s in _query(CONTAINER_MEM):
            out.setdefault(s["metric"]["name"], {})["memory_bytes"] = int(float(s["value"][1]))
        for s in _query(CONTAINER_CPU):
            out.setdefault(s["metric"]["name"], {})["cpu_percent"] = round(float(s["value"][1]), 1)
    except httpx.HTTPError:
        pass
    return out
