"""Create only the project-owned database and verify local embedding assets."""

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
image = (
    "pgvector/pgvector:pg17@sha256:"
    "5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061"
)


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
subprocess.run(
    ["uv", "run", "--locked", "python", "install_embeddings.py"], cwd=root, check=True
)
print("PostgreSQL, pgvector and local E5 ready")
