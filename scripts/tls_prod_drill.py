#!/usr/bin/env python3
"""Item 7 Prod-Like TLS Verification Drill:
Generates an ephemeral local self-signed TLS certificate under infra/tls/certs/ (gitignored),
boots the `prod-tls` Compose overlay (`config.settings.prod` behind HTTPS Nginx on :8443),
proves Set-Cookie flags (`Secure; HttpOnly; SameSite=Strict`) + HSTS + CSRF-protected refresh
over HTTPS, then restores the local dev compose stack cleanly.
"""

from __future__ import annotations

import json
import pathlib
import ssl
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
CERTS_DIR = ROOT / "infra" / "tls" / "certs"


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for raw in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    return proc


def ensure_self_signed_cert() -> None:
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    crt = CERTS_DIR / "tls.crt"
    key = CERTS_DIR / "tls.key"
    if crt.exists() and key.exists():
        return
    # Use ephemeral Alpine/OpenSSL container so host OpenSSL installation is not required.
    run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{CERTS_DIR.resolve()}:/certs",
            "alpine:3.20",
            "sh",
            "-c",
            (
                "apk add --no-cache openssl >/dev/null && "
                "openssl req -x509 -nodes -days 7 -newkey rsa:2048 "
                "-keyout /certs/tls.key -out /certs/tls.crt "
                "-subj '/CN=localhost/O=Apex ERP Local TLS' "
                "-addext 'subjectAltName=DNS:localhost,IP:127.0.0.1'"
            ),
        ]
    )


def main() -> int:
    env = load_env()
    admin_user = env.get("ERP_INITIAL_ADMIN_USERNAME", "admin")
    admin_pw = env.get("ERP_INITIAL_ADMIN_PASSWORD", "")
    if not admin_pw:
        print("Missing ERP_INITIAL_ADMIN_PASSWORD in .env", file=sys.stderr)
        return 2

    ensure_self_signed_cert()
    compose_cmd = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.prod-tls.yml", "--profile", "prod-tls"]

    try:
        print("[TLS Drill] Starting prod-like stack with TLS proxy on https://localhost:8443 ...")
        run([*compose_cmd, "up", "-d", "--build", "--wait", "db", "backend", "backend-replica", "frontend", "tls-proxy"])

        ctx = ssl.create_default_context(cafile=str(CERTS_DIR / "tls.crt"))
        ctx.check_hostname = True

        # 1. Verify /health and HSTS over HTTPS
        health_req = urllib.request.Request("https://localhost:8443/health")
        with urllib.request.urlopen(health_req, context=ctx, timeout=10) as resp:
            assert resp.status == 200
            hsts = resp.headers.get("Strict-Transport-Security", "")
            assert "max-age=31536000" in hsts, f"Missing HSTS header: {dict(resp.headers)}"

        # 2. Authenticate over HTTPS and inspect Set-Cookie attributes directly on wire
        login_req = urllib.request.Request(
            "https://localhost:8443/api/v1/accounts/auth/login/",
            data=json.dumps({"username": admin_user, "password": admin_pw}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(login_req, context=ctx, timeout=10) as resp:
            assert resp.status == 200
            set_cookies = resp.headers.get_all("Set-Cookie") or []
            refresh_cookie = next((c for c in set_cookies if c.startswith("erp_refresh_token=")), "")
            csrf_cookie = next((c for c in set_cookies if c.startswith("csrftoken=")), "")
            body = json.loads(resp.read().decode("utf-8"))

        lower_refresh = refresh_cookie.lower()
        assert refresh_cookie, f"Missing erp_refresh_token Set-Cookie header: {set_cookies}"
        assert "httponly" in lower_refresh, f"Refresh cookie missing HttpOnly: {refresh_cookie}"
        assert "secure" in lower_refresh, f"Refresh cookie missing Secure over HTTPS: {refresh_cookie}"
        assert "samesite=strict" in lower_refresh, f"Refresh cookie missing SameSite=Strict: {refresh_cookie}"

        # 3. Verify CSRF-protected refresh rotation over HTTPS succeeds with Secure cookies
        refresh_val = refresh_cookie.split(";", 1)[0]
        csrf_val = csrf_cookie.split(";", 1)[0]
        csrf_token = csrf_val.split("=", 1)[1] if "=" in csrf_val else body.get("csrf_token", "")
        ref_req = urllib.request.Request(
            "https://localhost:8443/api/v1/accounts/auth/refresh/",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "Cookie": f"{refresh_val}; {csrf_val}",
                "X-CSRFToken": csrf_token,
                "Referer": "https://localhost:8443/",
            },
            method="POST",
        )
        with urllib.request.urlopen(ref_req, context=ctx, timeout=10) as ref_resp:
            assert ref_resp.status == 200
            ref_cookies = ref_resp.headers.get_all("Set-Cookie") or []
            rotated_cookie = next((c for c in ref_cookies if c.startswith("erp_refresh_token=")), "")
            assert "secure" in rotated_cookie.lower() and "httponly" in rotated_cookie.lower()

        print(
            json.dumps(
                {
                    "tls_endpoint": "https://localhost:8443",
                    "django_settings": "config.settings.prod",
                    "hsts_header": hsts,
                    "refresh_cookie_attributes": [s.strip() for s in refresh_cookie.split(";")[1:]],
                    "https_csrf_refresh_rotation_status": 200,
                },
                indent=2,
            )
        )
        return 0
    finally:
        print("[TLS Drill] Restoring standard dev compose stack...")
        run(["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.prod-tls.yml", "--profile", "prod-tls", "down"], check=False)
        run(["docker", "compose", "up", "-d", "--wait"], check=False)


if __name__ == "__main__":
    raise SystemExit(main())
