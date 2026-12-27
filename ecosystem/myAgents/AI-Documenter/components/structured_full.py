def compress(note, section):
    """Full uncompressed output from ai.propose (signature, docstring, body, conditions)."""
    return str(note.get("answer") or section["body"]).strip()
