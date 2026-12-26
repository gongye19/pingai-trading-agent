"""Create only the project-owned database and verify local embedding assets."""

import hashlib
import os
import secrets
import subprocess
import time
from pathlib import Path

if os.environ.get("DATABASE_URL"):
    raise SystemExit("Unset DATABASE_URL before provisioning the local database")
root = Path(__file__).resolve().parents[1] / "backend"
local = root / ".local"
local.mkdir(mode=0o700, exist_ok=True)
db = local / "postgres.env"
name = "pingai-postgres17"
image = "pgvector/pgvector:pg17@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061"


def docker(*args, check=True):
    return subprocess.run(
        ["docker", *args], check=check, capture_output=True, text=True
    )


if not db.exists():
    if docker("volume", "inspect", name, check=False).returncode == 0:
        raise SystemExit(
            "Existing volume: restore the corresponding postgres.env first"
        )
    key = secrets.token_urlsafe(32)
    with db.open("x") as f:
        db.chmod(0o600)
        f.write(f"DATABASE_URL=postgresql://postgres:{key}@127.0.0.1:55437/pingai\n")
if docker("container", "inspect", name, check=False).returncode:
    os.environ["POSTGRES_PASSWORD"] = (
        db.read_text().split("postgresql://postgres:")[1].split("@")[0]
    )
    docker(
        "run",
        "-d",
        "--name",
        name,
        "--restart",
        "unless-stopped",
        "-e",
        "POSTGRES_PASSWORD",
        "-e",
        "POSTGRES_DB=pingai",
        "-p",
        "127.0.0.1:55437:5432",
        "-v",
        name + ":/var/lib/postgresql/data",
        image,
    )
    del os.environ["POSTGRES_PASSWORD"]
else:
    docker("start", name)
for _ in range(60):
    if (
        docker(
            "exec",
            name,
            "pg_isready",
            "-h",
            "127.0.0.1",
            "-U",
            "postgres",
            "-d",
            "pingai",
            check=False,
        ).returncode
        == 0
    ):
        break
    time.sleep(0.5)
else:
    raise SystemExit("PostgreSQL did not start")
subprocess.run(
    ["uv", "run", "--locked", "python", "-m", "app.database"], cwd=root, check=True
)
assets = local / "e5"
assets.mkdir(exist_ok=True)
base = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/"
for file, expected in {
    "onnx/model_quantized.onnx": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
}.items():
    path = assets / Path(file).name
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        tmp = path.with_suffix(".download")
        subprocess.run(
            ["curl", "-fLsS", "--retry", "2", base + file, "-o", str(tmp)], check=True
        )
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != expected:
            raise SystemExit("Model integrity check failed")
        tmp.replace(path)
print("PostgreSQL, pgvector and local E5 ready")
