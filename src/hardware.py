"""Hardware detection for choosing device/compute_type.

Deliberately does NOT depend on nvidia-smi being installed/on PATH - that's
used as a best-effort enrichment (GPU name/VRAM) only. The authoritative
CUDA-availability check goes through ctranslate2 itself, since that is the
library actually doing the inference and its opinion is what matters.
"""

from __future__ import annotations

import glob
import os
import subprocess
import sys
from pathlib import Path

from .models import HardwareInfo
from .utils import get_logger

# Compute types ordered from "best quality/fastest on GPU" to "most
# compatible/safest", used for automatic fallback selection.
_CUDA_PREFERENCE = ["float16", "int8_float16", "int8", "float32"]
_CPU_PREFERENCE = ["int8", "int8_float32", "float32"]


def _setup_cuda_dll_directory() -> None:
    """Ensure Windows finds NVIDIA CUDA / cuDNN DLLs installed in site-packages."""
    if sys.platform != "win32":
        return

    # Find site-packages directory
    try:
        import site
        site_dirs = site.getsitepackages()
    except Exception:
        site_dirs = []

    # Also search current python prefix / venv
    site_dirs.append(str(Path(sys.prefix) / "Lib" / "site-packages"))

    for sdir in site_dirs:
        pattern = os.path.join(sdir, "nvidia", "*", "bin")
        for match in glob.glob(pattern):
            if os.path.isdir(match):
                try:
                    os.add_dll_directory(match)
                except (AttributeError, OSError):
                    pass
                if match not in os.environ.get("PATH", ""):
                    os.environ["PATH"] = match + os.pathsep + os.environ.get("PATH", "")


# Run DLL registration on import
_setup_cuda_dll_directory()


def _detect_cpu_and_ram() -> tuple[int, float | None]:
    cpu_count = os.cpu_count() or 1
    ram_gb = None
    try:
        import psutil  # optional dependency

        ram_gb = round(psutil.virtual_memory().total / (1024**3), 1)
    except Exception:
        # Fall back to a /proc/meminfo read on Linux; silently skip elsewhere.
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        kb = int(line.split()[1])
                        ram_gb = round(kb / (1024**2), 1)
                        break
        except Exception:
            ram_gb = None
    return cpu_count, ram_gb


def _detect_gpu_name_and_vram() -> tuple[str | None, int | None]:
    """Best-effort GPU name/VRAM via nvidia-smi. Never raises."""
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=5,
        )
        if out.returncode == 0 and out.stdout.strip():
            first_line = out.stdout.strip().splitlines()[0]
            name, vram = [p.strip() for p in first_line.split(",")]
            return name, int(float(vram))
    except (FileNotFoundError, subprocess.TimeoutExpired, subprocess.SubprocessError, ValueError):
        pass
    return None, None


def detect_hardware() -> HardwareInfo:
    """Probe CUDA/CPU capabilities. Never raises - always returns something usable."""
    _setup_cuda_dll_directory()
    logger = get_logger()
    cpu_count, ram_gb = _detect_cpu_and_ram()

    cuda_device_count = 0
    supported_cuda: list[str] = []
    try:
        import ctranslate2

        cuda_device_count = ctranslate2.get_cuda_device_count()
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("CUDA device count probe failed: %s", exc)
        cuda_device_count = 0

    cuda_available = cuda_device_count > 0
    if cuda_available:
        try:
            import ctranslate2

            supported_cuda = sorted(ctranslate2.get_supported_compute_types("cuda"))
        except Exception as exc:
            logger.warning(
                "CUDA device reported but compute-type query failed (%s); "
                "treating CUDA as unavailable.",
                exc,
            )
            cuda_available = False

    supported_cpu: list[str] = []
    try:
        import ctranslate2

        supported_cpu = sorted(ctranslate2.get_supported_compute_types("cpu"))
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("CPU compute-type probe failed: %s", exc)

    gpu_name, gpu_vram_mb = (None, None)
    if cuda_available:
        gpu_name, gpu_vram_mb = _detect_gpu_name_and_vram()

    return HardwareInfo(
        cuda_available=cuda_available,
        cuda_device_count=cuda_device_count,
        gpu_name=gpu_name,
        gpu_vram_mb=gpu_vram_mb,
        cpu_count=cpu_count,
        ram_gb=ram_gb,
        supported_compute_types_cuda=supported_cuda,
        supported_compute_types_cpu=supported_cpu,
    )


def resolve_device_and_compute_type(
    requested_device: str,
    requested_compute_type: str,
    hardware: HardwareInfo,
) -> tuple[str, str]:
    """Turn ('auto'|'cuda'|'cpu', 'auto'|<type>) into a concrete, safe pair.

    Raises ValueError if the user explicitly requested cuda but no usable
    CUDA device is present - that's a real misconfiguration and should be
    reported clearly, not silently swapped to CPU. "auto" is the only mode
    allowed to fall back silently (that's the point of auto).
    """
    logger = get_logger()

    device = requested_device
    if device == "auto":
        device = "cuda" if hardware.cuda_available else "cpu"
    elif device == "cuda" and not hardware.cuda_available:
        raise ValueError(
            "device='cuda' was requested but no usable CUDA device was detected "
            "(cuda_device_count=0 or ctranslate2 could not query it). "
            "Install/verify NVIDIA drivers and CUDA, or use --device auto / --device cpu."
        )

    _setup_cuda_dll_directory()
    available_types = (
        hardware.supported_compute_types_cuda
        if device == "cuda"
        else hardware.supported_compute_types_cpu
    )
    if device == "cuda":
        # On 4GB VRAM or smaller GPUs, int8_float16 is drastically safer against OOM
        # while keeping the exact same transcription accuracy as float16.
        if hardware.gpu_vram_mb and hardware.gpu_vram_mb <= 4096:
            preference = ["int8_float16", "int8", "float16", "float32"]
        else:
            preference = _CUDA_PREFERENCE
    else:
        preference = _CPU_PREFERENCE

    compute_type = requested_compute_type
    if compute_type == "auto":
        compute_type = next(
            (t for t in preference if not available_types or t in available_types),
            preference[0],
        )
    elif available_types and compute_type not in available_types:
        fallback = next((t for t in preference if t in available_types), None)
        if fallback is None:
            raise ValueError(
                f"compute_type='{compute_type}' is not supported on this {device} "
                f"backend (supported: {sorted(available_types)})."
            )
        logger.warning(
            "compute_type='%s' not supported on %s (supported: %s); falling back to '%s'.",
            compute_type,
            device,
            sorted(available_types),
            fallback,
        )
        compute_type = fallback

    return device, compute_type
