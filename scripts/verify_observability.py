#!/usr/bin/env python3
"""Verify Item 5 observability: trace IDs, custom metrics, Prometheus scrape/rules, and Grafana."""

from __future__ import annotations

import base64
import json
import pathlib
import subprocess
import time
import urllib.error
import urllib.request
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def main() -> int:
    env = load_env()
    trace = f"trace-slo-{uuid.uuid4().hex[:12]}"
    req = urllib.request.Request(
        "http://localhost:8080/api/v1/reporting/dashboard/",
        headers={"X-Trace-Id": trace},
    )
    try:
        urllib.request.urlopen(req, timeout=5)
        raise AssertionError("Expected 401 from unauthenticated protected endpoint")
    except urllib.error.HTTPError as exc:
        body = json.loads(exc.read().decode("utf-8"))
        assert exc.code == 401
        assert body["error"]["code"] == "not_authenticated"
        assert body["error"]["trace_id"] == trace
        assert exc.headers.get("X-Trace-Id") == trace

    logs = subprocess.run(
        ["docker", "compose", "logs", "--since", "2m", "backend", "backend-replica"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    matched = [ln for ln in logs.splitlines() if trace in ln]
    assert matched, f"Trace ID {trace} not found in container JSON logs"

    req_m = urllib.request.Request(
        "http://127.0.0.1:8000/metrics",
        headers={"Authorization": f"Bearer {env['METRICS_AUTH_TOKEN']}"},
    )
    metrics_txt = urllib.request.urlopen(req_m, timeout=5).read().decode("utf-8")
    for metric in (
        "erp_stock_operation_duration_seconds",
        "erp_stock_operations_total",
        "erp_negative_stock_balances",
        "erp_unbalanced_posted_journals",
    ):
        assert metric in metrics_txt, f"Missing metric {metric} on /metrics"

    # Wait briefly for Prometheus scrape cycle if newly started
    time.sleep(2)
    prom_targets = json.loads(
        urllib.request.urlopen("http://127.0.0.1:9090/api/v1/targets", timeout=5).read().decode("utf-8")
    )
    active_targets = [
        {"instance": t["labels"]["instance"], "health": t["health"]}
        for t in prom_targets["data"]["activeTargets"]
    ]
    assert len(active_targets) == 2 and all(t["health"] == "up" for t in active_targets), (
        f"Expected both replicas UP in Prometheus, got: {active_targets}"
    )

    prom_rules = json.loads(
        urllib.request.urlopen("http://127.0.0.1:9090/api/v1/rules", timeout=5).read().decode("utf-8")
    )
    rule_names = [r["name"] for g in prom_rules["data"]["groups"] for r in g["rules"]]
    assert len(rule_names) >= 7, f"Expected >=7 SLO alert rules, got {rule_names}"

    creds = base64.b64encode(
        f"{env['GRAFANA_ADMIN_USER']}:{env['GRAFANA_ADMIN_PASSWORD']}".encode("utf-8")
    ).decode("ascii")
    req_g = urllib.request.Request(
        "http://127.0.0.1:3000/api/dashboards/uid/erp-overview",
        headers={"Authorization": f"Basic {creds}"},
    )
    gdata = json.loads(urllib.request.urlopen(req_g, timeout=5).read().decode("utf-8"))
    panels = [p["title"] for p in gdata["dashboard"]["panels"]]
    assert len(panels) == 6, f"Expected 6 Grafana panels, got {panels}"

    print(
        json.dumps(
            {
                "trace_id_verified": trace,
                "matched_log_line": json.loads(matched[0].split("|", 1)[1].strip()),
                "prometheus_targets": active_targets,
                "prometheus_alert_rules": rule_names,
                "grafana_dashboard_title": gdata["dashboard"]["title"],
                "grafana_panels": panels,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
