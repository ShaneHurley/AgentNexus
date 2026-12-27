def compress(note, section):
    """Baseline returning raw source lines (preserving missing-symbol notices)."""
    ans = str(note.get("answer") or "")
    if ans.endswith("(not found in section)"):
        return ans
    return section["body"]
