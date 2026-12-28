"""Create .env from .env.example and generate missing local secrets.

Existing values are never replaced. Prints only variable names, never values.
"""

import base64
import os
import re
import secrets
import tempfile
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
    entries = list(
        re.finditer(rf"^[ \t]*(?:export[ \t]+)?{name}[ \t]*=(.*)$", text, re.MULTILINE)
    )
    if len(entries) > 1:
        raise SystemExit(f"Duplicate {name} in .env. Keep one value.")
    if entries:
        value = entries[0].group(1).strip()
        if value.startswith("#"):
            raise SystemExit(f"Move the comment for {name} to its own line.")
        if value not in ("", "''", '""'):
            continue
        start, end = entries[0].span(1)
        text = text[:start] + make() + text[end:]
    else:
        text = text.rstrip("\n") + f"\n{name}={make()}\n"
    filled.append(name)

# Never truncate the working credentials on a failed write.
if filled or not target.exists():
    with tempfile.NamedTemporaryFile(dir=root, prefix=".env.", delete=False) as f:
        temporary = Path(f.name)
        try:
            f.write(text.encode())
            f.close()
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
target.chmod(0o600)
print(f"{target.name}: generated {', '.join(filled) or 'nothing new'}")
if not re.search(r"^LLM_API_KEY=\S", text, re.MULTILINE):
    print("Add LLM_API_KEY to .env to enable AI chat, then run: make up")
