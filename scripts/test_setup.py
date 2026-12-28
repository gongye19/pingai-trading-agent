"""Run the first-use setup against a disposable checkout, with no real secrets."""

import base64
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def setup(folder, *, success=True):
    result = subprocess.run(
        [sys.executable, "scripts/setup.py"],
        cwd=folder,
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) == success
    assert b"existing-value" not in result.stdout + result.stderr


with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    (folder / "scripts").mkdir()
    shutil.copy(root / "scripts/setup.py", folder / "scripts")
    shutil.copy(root / ".env.example", folder)
    target = folder / ".env"
    setup(folder)
    original = target.read_bytes()
    config = dict(
        line.split("=", 1)
        for line in target.read_text().splitlines()
        if line and not line.startswith("#")
    )
    assert len(base64.b64decode(config["PINGAI_AGENT_KEY"], validate=True)) == 32
    assert len(config["POSTGRES_PASSWORD"]) == 48
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    setup(folder)
    assert original == target.read_bytes()

    target.write_text(
        'export POSTGRES_PASSWORD = existing-value\nPINGAI_AGENT_KEY=""\n'
    )
    setup(folder)
    password, agent = target.read_text().splitlines()
    assert password == "export POSTGRES_PASSWORD = existing-value"
    assert len(base64.b64decode(agent.split("=", 1)[1], validate=True)) == 32

    target.write_text("POSTGRES_PASSWORD=a\nPOSTGRES_PASSWORD=b\n")
    before = target.read_bytes()
    setup(folder, success=False)
    assert before == target.read_bytes()
    target.unlink()
    target.symlink_to(folder / ".env.example")
    setup(folder, success=False)
