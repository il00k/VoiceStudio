"""CI must not pile up runs: superseded PR runs cancel, and bots never take a runner.

A contributor force-pushed ~65 PR branches at once (04:20 UTC) and 362 runs queued:
one CI run per push, plus a scam-guard run per review-bot comment.
"""
from __future__ import annotations

from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def test_ci_cancels_superseded_pr_runs_but_never_main_commits():
    concurrency = _load("ci.yml")["concurrency"]
    assert "pull_request.number" in concurrency["group"]
    assert concurrency["group"].endswith("github.sha }}"), "main pushes are keyed by commit"
    assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"


def test_docker_cancels_only_superseded_builds_of_the_same_ref():
    workflow = _load("docker.yml")
    assert set(workflow[True]) == {"pull_request", "push", "workflow_dispatch"}
    concurrency = workflow["concurrency"]
    assert concurrency["group"] == "docker-${{ github.ref }}"
    assert concurrency["cancel-in-progress"] is True


def test_scam_guard_skips_bots_but_still_checks_every_human():
    job = _load("scam-guard.yml")["jobs"]["guard"]
    condition = job["if"]
    assert "sender.type != 'Bot'" in condition
    for human_roles in ("OWNER", "MEMBER", "COLLABORATOR", "author_association"):
        assert human_roles not in condition, "members and collaborators stay checked"
    assert set(_load("scam-guard.yml")[True]) == {"issues", "issue_comment"}


def test_other_pr_workflows_already_cancel_superseded_runs():
    for name in ("security.yml", "commit-identity.yml"):
        assert _load(name)["concurrency"]["cancel-in-progress"], name


def test_platform_smokes_run_beside_the_python_tests_not_after_them():
    # Tests (Python) takes ~13 minutes; queued behind it, the ~8 minute macOS smoke
    # was the longest path of every run. Same gating as the Python tests instead.
    jobs = _load("ci.yml")["jobs"]
    smoke, python = jobs["smoke-matrix"], jobs["test-python"]
    assert smoke["needs"] == python["needs"] == "changes"
    assert smoke["if"] == python["if"]
    # The required check still waits for them.
    assert "smoke-matrix" in jobs["test"]["needs"]


def test_workflows_do_not_schedule_retired_macos_runners():
    # Parse first: historical comments are fine, scheduling an unavailable image is not.
    # macOS 14 is already in scheduled brownout and retires on November 2, 2026.
    retired = re.compile(r"\bmacos-(?:1[0-4])(?:-(?:large|xlarge))?\b")
    offenders = {}
    for path in (ROOT / ".github/workflows").glob("*.y*ml"):
        labels = retired.findall(yaml.safe_dump(_load(path.name)))
        if labels:
            offenders[path.name] = sorted(set(labels))
    assert not offenders, f"Use a maintained macOS runner: {offenders}"
