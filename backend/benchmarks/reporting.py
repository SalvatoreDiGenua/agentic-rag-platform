# I benchmark usano il rango osservato per confrontare campioni anche molto piccoli.
import subprocess
from collections.abc import Iterable
from math import ceil
from pathlib import Path


def nearest_rank(samples: Iterable[float], percentile: float = 0.95) -> float | None:
    values = sorted(samples)
    return values[max(0, ceil(percentile * len(values)) - 1)] if values else None


def git_revision() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()
