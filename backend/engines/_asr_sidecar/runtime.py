"""Lazy faster-whisper model loading with device and precision fallback."""
import os
import sys

_model = None
_identity = None
_fallback_reason = _fallback_stage = None


def _ct_candidates(device):
    """Preserve explicit precision or use the established device fallback order."""
    override = os.environ.get("ASR_COMPUTE_TYPE")
    if override:
        return [override]
    return ["float16", "int8_float16", "int8"] if device == "cuda" else ["int8", "float32"]


def _is_ct_error(message):
    """Recognize precision failures that permit trying the next compute type."""
    low = message.lower()
    return "compute type" in low or "efficient float16" in low


def get_model(configuration=None):
    """Reuse the selected model or load it with verified device and CPU fallback."""
    global _model, _identity, _fallback_reason, _fallback_stage
    name = configuration["model"] if configuration is not None else (
        os.environ.get("ASR_MODEL_FW") or os.environ.get("ASR_MODEL_FASTER") or "large-v3")
    identity = (name,)
    if _model is not None and _identity == identity:
        return _model
    _model = None
    _fallback_reason = _fallback_stage = None
    from core.execstack import ensure_ctranslate2_loadable

    loadable, detail = ensure_ctranslate2_loadable()
    if not loadable:
        raise ImportError(f"CTranslate2 is unavailable to faster-whisper: {detail}")
    from faster_whisper import WhisperModel

    try:
        from core.device_caps import detect_host_caps
        device = "cuda" if detect_host_caps().family == "cuda" else "cpu"
    except Exception:
        print("asr-sidecar: device probe failed — using cpu", file=sys.stderr, flush=True)
        device = "cpu"
    candidates = None
    if device == "cuda":
        # The parent hides this engine when cuDNN 8 is missing, but an explicit
        # selection still reaches here, and CTranslate2 aborts natively on a
        # CUDA load without it (#1371, #4901). HIP builds report usable.
        from core.cudnn8 import ctranslate2_cudnn_status

        usable, detail = ctranslate2_cudnn_status()
        if not usable:
            print(f"asr-sidecar: {detail} Using cpu.", file=sys.stderr, flush=True)
            device = "cpu"
            candidates = ["int8", "float32"]  # a CUDA-only override cannot apply
            _fallback_reason = "cuDNN 8 is not available"
            _fallback_stage = "model_load"
    candidates = candidates or _ct_candidates(device)
    last_error = None
    for compute in candidates:
        try:
            _model = WhisperModel(name, device=device, compute_type=compute)
            _identity = identity
            return _model
        except (ValueError, RuntimeError) as error:
            last_error = error
            if _is_ct_error(str(error)):
                continue
            raise
    raise last_error


def execution_evidence():
    """Return the loaded native model's device, precision and fallback facts."""
    native = getattr(_model, "model", None)
    return {"device": getattr(native, "device", None),
            "compute_type": getattr(native, "compute_type", None),
            "fallback_reason": _fallback_reason, "fallback_stage": _fallback_stage}
