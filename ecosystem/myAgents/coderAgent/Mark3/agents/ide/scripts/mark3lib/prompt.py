"""Stable role prefixes (byte for byte), then the brief, then repair feedback. Changing state goes last."""
import hashlib, json
from pathlib import Path

ROLES_DIR = Path(__file__).resolve().parents[2] / "mark3" / "roles"


def prefix(role, roles_dir=ROLES_DIR):
    return (Path(roles_dir) / f"{role}.md").read_bytes().decode()


def prefix_sha256(role, roles_dir=ROLES_DIR):
    return hashlib.sha256(prefix(role, roles_dir).encode()).hexdigest()


def assemble(brief, feedback=None, round_no=0, roles_dir=ROLES_DIR):
    text = prefix(brief["role"], roles_dir).rstrip("\n") + "\n\nBRIEF\n" + json.dumps(brief, sort_keys=True, separators=(",", ":"))
    if feedback:
        text += f"\n\nFEEDBACK (repair round {round_no})\n" + feedback[-3000:]
    return text
