"""Install the pinned E5 model without reading database settings or credentials."""

import hashlib
import subprocess
from pathlib import Path

assets = Path(__file__).resolve().parent / ".local" / "e5"
assets.mkdir(parents=True, exist_ok=True)
base = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/"
for file, expected in {
    "onnx/model_quantized.onnx": (
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"
    ),
    "tokenizer.json": (
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"
    ),
}.items():
    path = assets / Path(file).name
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        tmp = path.with_suffix(".download")
        try:
            subprocess.run(
                [
                    "curl",
                    "-fLsS",
                    "--retry",
                    "2",
                    "--max-time",
                    "180",
                    "--proto",
                    "=https",
                    base + file,
                    "-o",
                    str(tmp),
                ],
                check=True,
            )
            if hashlib.sha256(tmp.read_bytes()).hexdigest() != expected:
                raise SystemExit("Model integrity check failed")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
