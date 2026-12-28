"""Create .env from .env.example and generate missing local secrets.

Existing values are never replaced. Prints only variable names, never values.
"""

import base64
import os
import re
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
target = root / ".env"
generated = {
    "POSTGRES_PASSWORD": lambda: secrets.token_hex(24),
    "PINGAI_AGENT_KEY": lambda: base64.b64encode(secrets.token_bytes(32)).decode(),
}

if target.is_symlink():
    raise SystemExit(".env is a symlink. Replace it with a regular file first.")
text = (target if target.exists() else root / ".env.example").read_text()
filled = []
for name, make in generated.items():
    line = re.compile(rf"^{name}=[ \t]*$", re.M)
    if line.search(text):
        text = line.sub(f"{name}={make()}", text, count=1)
        filled.append(name)
    elif not re.search(rf"^{name}=\S", text, re.M):
        text = text.rstrip("\n") + f"\n{name}={make()}\n"
        filled.append(name)

fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(text)
target.chmod(0o600)
print(f"{target.name}: generated {', '.join(filled) or 'nothing new'}")
if not re.search(r"^LLM_API_KEY=\S", text, re.M):
    print("Add LLM_API_KEY to .env to enable AI chat, then run: make up")
