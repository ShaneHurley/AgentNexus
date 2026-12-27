"""Locate locally installed agents while supporting in-repository packages."""
from pathlib import Path

PACKAGE_HOMES = {
    "agents/coding/daily-coder-ecosystem": "coderAgent/Daily-Coder",
    "agents/research/research-forge": "Research-Forge",
    "mark2test": "coderAgent/Mark2",
    "simpleIDE": "coderAgent/simpleIDE",
    "sxMark2": "coderAgent/sxMark2",
    "agents/ide/mark3": "coderAgent/Mark3/agents/ide/mark3",
    "agents/ide/scripts/mark3lib": "coderAgent/Mark3/agents/ide/scripts/mark3lib",
}
PACKAGE_HOMES.update({
    f"agents/{domain}/browser": f"Browser-Agents/agents/{domain}/browser"
    for domain in ("coding", "research", "shared", "daily-task")
})


def package_path(root, relative):
    """Resolve known package paths without following external links in a package."""
    root = Path(root).resolve()
    relative = Path(relative)
    local = root / relative
    if relative.parts[:1] == ("agents",) and (root / "core/agents/ide/MANIFEST.yml").is_file():
        local = root / "core" / relative
    if (relative.is_absolute() or ".." in relative.parts or root.name != "AgentNexus"
            or not (root / ".ai-agents-layout").is_file()):
        return local
    for prefix, home in PACKAGE_HOMES.items():
        if not relative.is_relative_to(prefix):
            continue
        mount = root / prefix
        folder = root.parent / "myAgents" / home
        if mount.exists() and not mount.is_symlink():
            return local
        candidate = folder / relative.relative_to(prefix)
        if folder.is_dir() and candidate.resolve() == candidate:
            return candidate
    return local
