"""Docker quick starts must preserve the server-mode admin credential."""

import re
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "relative_path",
    ["docs/install/docker.md"],
)
def test_every_studio_docker_run_passes_the_admin_key(relative_path):
    text = (ROOT / relative_path).read_text(encoding="utf-8")
    commands = [
        block
        for block in re.findall(r"```bash\n(.*?)```", text, flags=re.DOTALL)
        if "docker run" in block
        and re.search(r"(?:omnivoice-studio|voicestudio):", block)
    ]

    assert commands
    for command in commands:
        assert '-e OMNIVOICE_API_KEY="$OMNIVOICE_API_KEY"' in command


@pytest.mark.parametrize(
    "relative_path",
    [
        "README.md",
        "docs/install/docker.md",
    ],
)
def test_docker_commands_use_the_mounted_data_directory(relative_path):
    """Keep saved work on the named volume when a container is replaced."""
    text = (ROOT / relative_path).read_text(encoding="utf-8")
    commands = [
        block
        for block in re.findall(r"```(?:bash|sh)\n(.*?)```", text, flags=re.DOTALL)
        if "docker run" in block and ":/app/omnivoice_data" in block
    ]
    assert commands
    for command in commands:
        assert "-e OMNIVOICE_DATA_DIR=/app/omnivoice_data" in command


def test_quadlet_uses_the_mounted_data_directory():
    """Podman must persist the same application data as Docker."""
    text = (ROOT / "docs/install/docker.md").read_text(encoding="utf-8")
    units = [block for block in re.findall(r"```ini\n(.*?)```", text, re.DOTALL)
             if "[Container]" in block]
    assert units
    for unit in units:
        destination = re.search(r"^Volume=[^:]+:(.+)$", unit, re.MULTILINE)
        data_dir = re.search(r"^Environment=OMNIVOICE_DATA_DIR=(.+)$", unit, re.MULTILINE)
        assert destination and data_dir
        assert data_dir[1] == destination[1]


def test_every_compose_studio_service_receives_the_admin_key():
    text = (ROOT / "deploy/docker-compose.yml").read_text(encoding="utf-8")
    studio_half = text.split("worker-gpu:", 1)[0]

    required_key = (
        "OMNIVOICE_API_KEY=${OMNIVOICE_API_KEY:?export a long random "
        "OMNIVOICE_API_KEY before starting a Studio profile}"
    )
    assert studio_half.count(required_key) == 3
    assert "OMNIVOICE_API_KEY=${OMNIVOICE_API_KEY:-}" not in studio_half


def test_server_mode_rejects_a_whitespace_admin_key(monkeypatch):
    from api.dependencies import validate_server_admin_key

    monkeypatch.setenv("OMNIVOICE_SERVER_MODE", "1")
    monkeypatch.setenv("OMNIVOICE_API_KEY", "   \t")

    with pytest.raises(RuntimeError, match="non-whitespace administrator key"):
        validate_server_admin_key()


def test_server_mode_allows_an_unset_or_nonblank_admin_key(monkeypatch):
    from api.dependencies import validate_server_admin_key

    monkeypatch.setenv("OMNIVOICE_SERVER_MODE", "1")
    monkeypatch.delenv("OMNIVOICE_API_KEY", raising=False)
    validate_server_admin_key()
    monkeypatch.setenv("OMNIVOICE_API_KEY", "real-secret")
    validate_server_admin_key()


def test_pin_recovery_distinguishes_server_sessions_from_browser_storage():
    text = (ROOT / "docs/install/docker.md").read_text(encoding="utf-8")
    section = text.split("### Recovering from a lost share PIN", 1)[1].split(
        "###", 1
    )[0]
    paragraph = " ".join(section.split())

    assert "server-side administrator sessions" in paragraph
    assert (
        "does not erase the administrator credential stored in the browser" in paragraph
    )
    assert "in-memory sharing state" in paragraph
    assert "sign in with the same `OMNIVOICE_API_KEY`" in paragraph
    assert "Restarting keeps the existing data volume" in paragraph
    assert "browser administrator sessions" not in paragraph
    assert "OMNIVOICE_TRUST_HOST_LOOPBACK=1" in paragraph
    assert "#trust-host-loopback" in paragraph
