"""Run inside the statistical container: same-configuration KGW controls."""

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path


def detect(path):
    payload = json.dumps(
        {"file": base64.b64encode(path.read_bytes()).decode(), "name": path.name}
    ).encode()
    request = urllib.request.Request(
        "http://127.0.0.1:8765/detect",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=240) as response:
        result = json.load(response)
    detector = next(item for item in result["detections"] if item["detector"] == "markllm")
    if not detector.get("available"):
        raise RuntimeError(detector.get("error", "MarkLLM did not execute"))
    return {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), **detector}


with tempfile.TemporaryDirectory(prefix="kgw-controls-") as directory:
    positive = Path(directory) / "positive.txt"
    negative = Path(directory) / "negative.txt"
    subprocess.run(
        [
            sys.executable, "/app/scripts/detect_text_watermark.py", "watermark", "-",
            "--scheme", "kgw", "--device", "cpu", "--model", os.environ["MARKLLM_MODEL"],
            "--seed", "42", "--max-new-tokens", "200", "--min-length", "160",
            "-o", str(positive), "-o2", str(negative), "--json",
        ],
        input="A research team is building a system to search documents. The system works by",
        text=True, check=True, capture_output=True, timeout=300,
    )
    report = {"positive_control": detect(positive), "negative_control": detect(negative)}
    report["passed"] = (
        report["positive_control"]["is_watermarked"] is True
        and report["negative_control"]["is_watermarked"] is False
    )
    print(json.dumps(report), flush=True)
    if not report["passed"]:
        raise SystemExit(1)
