from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
MANAGER_APP_PATH = REPO_ROOT / "infrastructure" / "sandbox-manager" / "app.py"


def _load_manager_module():
    spec = importlib.util.spec_from_file_location("orbit_sandbox_manager_app", MANAGER_APP_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["orbit_sandbox_manager_app"] = module
    spec.loader.exec_module(module)
    return module


def _docker_and_image_ready() -> tuple[bool, str]:
    try:
        info = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if info.returncode != 0:
            return False, info.stderr.strip() or "Docker daemon unreachable"
        img = subprocess.run(
            ["docker", "image", "inspect", "orbit-sandbox:latest"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if img.returncode != 0:
            return False, "orbit-sandbox:latest image not built"
        return True, ""
    except Exception as exc:
        return False, str(exc)


_READY, _SKIP_REASON = _docker_and_image_ready()
pytestmark = pytest.mark.skipif(
    not _READY,
    reason=f"Live Docker isolation suite skipped: {_SKIP_REASON}",
)


def _run_job(manager_client: TestClient, *, job_id: str, mode: str, payload: str, timeout_seconds: int = 5) -> dict:
    resp = manager_client.post(
        "/jobs",
        json={
            "job_id": job_id,
            "scenario_mode": mode,
            "payload": payload,
            "timeout_seconds": timeout_seconds,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_sandbox_network_none_blocks_internal_and_external_targets() -> None:
    manager_mod = _load_manager_module()
    client = TestClient(manager_mod.app)

    probe = """
import socket, threading
targets = [
    ("postgres", 5432),
    ("backend", 8000),
    ("host.docker.internal", 8000),
    ("127.0.0.1", 5432),
    ("1.1.1.1", 80),
]
results = []
for host, port in targets:
    outcome = {"status": "BLOCKED:Timeout"}
    def _probe(h=host, p=port, out=outcome):
        try:
            s = socket.create_connection((h, p), timeout=1)
            s.close()
            out["status"] = "CONNECTED"
        except Exception as exc:
            out["status"] = f"BLOCKED:{type(exc).__name__}"
    t = threading.Thread(target=_probe, daemon=True)
    t.start()
    t.join(timeout=0.8)
    results.append(f"{host}:{port}={outcome['status']}")
print("\\n".join(results))
"""
    data = _run_job(client, job_id="iso-net-1", mode="code_runner", payload=probe, timeout_seconds=10)
    assert data["exit_code"] == 0, data["stderr"]
    assert "CONNECTED" not in data["stdout"]
    assert data["stdout"].count("BLOCKED:") == 5


def test_sandbox_runs_as_non_root_65534_with_no_secrets() -> None:
    manager_mod = _load_manager_module()
    client = TestClient(manager_mod.app)

    probe = """
import os
print("uid=", os.getuid())
print("gid=", os.getgid())
print("has_db_url=", "DATABASE_URL" in os.environ)
print("has_jwt=", "JWT_SECRET_KEY" in os.environ)
"""
    data = _run_job(client, job_id="iso-uid-1", mode="code_runner", payload=probe)
    assert data["exit_code"] == 0, data["stderr"]
    assert "uid= 65534" in data["stdout"]
    assert "gid= 65534" in data["stdout"]
    assert "has_db_url= False" in data["stdout"]
    assert "has_jwt= False" in data["stdout"]


def test_sandbox_read_only_rootfs_and_tmpfs_only() -> None:
    manager_mod = _load_manager_module()
    client = TestClient(manager_mod.app)

    probe = """
import pathlib
try:
    pathlib.Path("/root_escape_test").write_text("nope")
    print("ROOT_WRITABLE")
except Exception as exc:
    print("ROOT_BLOCKED:", type(exc).__name__)

p = pathlib.Path("/tmp/ok.txt")
p.write_text("ok")
print("TMP_OK:", p.read_text())
"""
    data = _run_job(client, job_id="iso-ro-1", mode="code_runner", payload=probe)
    assert data["exit_code"] == 0, data["stderr"]
    assert "ROOT_WRITABLE" not in data["stdout"]
    assert "ROOT_BLOCKED:" in data["stdout"]
    assert "TMP_OK: ok" in data["stdout"]


def test_sandbox_pids_limit_blocks_fork_storm() -> None:
    manager_mod = _load_manager_module()
    client = TestClient(manager_mod.app)

    probe = """
import subprocess, sys
procs = []
blocked = False
for _ in range(120):
    try:
        procs.append(subprocess.Popen(["sleep", "5"]))
    except OSError:
        blocked = True
        break
for p in procs:
    p.kill()
    p.wait()
print("PIDS_LIMITED=", blocked)
"""
    data = _run_job(client, job_id="iso-pids-1", mode="code_runner", payload=probe, timeout_seconds=5)
    assert data["exit_code"] == 0, data["stderr"]
    assert "PIDS_LIMITED= True" in data["stdout"]


def test_sandbox_timeout_triggers_sigkill_and_container_removal() -> None:
    manager_mod = _load_manager_module()
    client = TestClient(manager_mod.app)

    data = _run_job(
        client,
        job_id="iso-timeout-1",
        mode="command_boundary",
        payload="sleep 30",
        timeout_seconds=1,
    )
    assert data["timed_out"] is True
    assert data["status"] == "timed_out"
    assert data["exit_code"] == -9

    ps = subprocess.run(
        ["docker", "ps", "-a", "--filter", f"name={data['container_name']}", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ps.stdout.strip() == ""
