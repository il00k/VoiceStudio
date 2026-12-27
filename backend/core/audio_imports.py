"""Compatibility hooks that must run before torchaudio/pyannote imports."""


def prepare_audio_imports():
    """Harden speechbrain's lazy imports and patch pyannote for torchaudio 2.9+."""
    from core.speechbrain_compat import install as harden_speechbrain

    harden_speechbrain()
    from importlib import metadata

    try:
        version = metadata.version("torchaudio").split("+", 1)[0].split(".")
        if tuple(map(int, version[:2])) < (2, 9):
            return
    except (metadata.PackageNotFoundError, ValueError):
        return
    from services.pyannote_audio_compat import ensure_pyannote_audio_compat

    ensure_pyannote_audio_compat()
