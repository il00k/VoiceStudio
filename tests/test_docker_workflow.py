"""The Docker workflow builds and starts the image and never publishes it."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / ".github/workflows/docker.yml").read_text(encoding="utf-8")
WORKFLOW = yaml.safe_load(TEXT)


def test_nothing_is_pushed_and_no_registry_is_logged_into():
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert "packages" not in TEXT and "id-token" not in TEXT
    assert not re.search(r"\bsecrets\b", TEXT)
    assert "docker/login-action" not in TEXT and "docker push" not in TEXT
    builds = [step for job in WORKFLOW["jobs"].values() for step in job["steps"]
              if "docker/build-push-action" in step.get("uses", "")]
    assert builds and all(step["with"]["push"] is False for step in builds)


def test_the_cpu_flavor_is_built_and_started_on_loopback_only():
    build = next(step for job in WORKFLOW["jobs"].values() for step in job["steps"]
                 if "docker/build-push-action" in step.get("uses", ""))
    assert "BASE_IMAGE=cpu-base" in build["with"]["build-args"]
    assert "GPU_FLAVOR=cpu" in build["with"]["build-args"]
    published = re.findall(r"-p\s+(\S+)", TEXT)
    assert published and all(port.startswith("127.0.0.1:") for port in published)
    assert "/health" in TEXT


def test_the_dockerfile_offers_the_cpu_base_the_workflow_names():
    dockerfile = (ROOT / "deploy/Dockerfile").read_text(encoding="utf-8")
    assert "FROM ubuntu:24.04 AS cpu-base" in dockerfile
    assert "https://download.pytorch.org/whl/cpu" in dockerfile
