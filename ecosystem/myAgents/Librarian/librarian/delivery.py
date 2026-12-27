"""Review and export an exact list of UTF-8 project files to a new local ZIP."""
from io import BytesIO
import os
from pathlib import Path
import tempfile
import zipfile

from . import config, privacy, store
from .common import Error, digest, fingerprint, require

def prepare(db, ws, project, files, output, audience, approve):
    from .briefs import _source, _permission
    grant = _permission(db, project, operation="export")
    dest = privacy.authorize_export(db, ws, project, output)
    require(dest.suffix.lower()==".zip" and not os.path.lexists(dest),
            "CONFLICT", "Choose a new ZIP path")
    require(1 <= len(files) <= 256 and len(set(map(config.comparison,files)))==len(files),
            "INVALID", "Use 1 to 256 different files")
    contents, manifest, size = {}, [], 0
    for path in sorted(files):
        rev, raw = _source(db, ws, project, path)
        size += len(raw)
        require(size <= 16*1024*1024 and b"\x00" not in raw, "INVALID","Expected a small text selection")
        try:
            text = raw.decode("utf-8")
        except UnicodeError:
            raise Error("INVALID", "Only UTF-8 text supported") from None
        _, findings = privacy.redact_text(text, db=db, project_id=project, policy=ws.policy)
        require(not findings and not privacy.redact_text(path,db=db,project_id=project,
                                                         policy=ws.policy)[1],
                "DENIED","Review sensitive material before export")
        contents[path]=raw
        manifest.append({"path":path,"bytes":len(raw),"sha256":digest(raw)})
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w") as bundle:
        for path, raw in contents.items():
            info = zipfile.ZipInfo(path, date_time=(2000, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.flag_bits |= 0x800
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED)
    data = stream.getvalue()
    review = {"audience":audience, "project":project, "output":str(dest),
              "files":manifest, "zip_sha256":digest(data)}
    binding = fingerprint([review,grant,store.current_policy_epoch(db)])
    if not approve:
        return {**review, "written":False,"approval":binding}
    require(approve==binding,"STALE","Review the updated selection")
    with tempfile.TemporaryDirectory(prefix=".nexus-export-",dir=dest.parent) as temp:
        archive = Path(temp)/"selection.zip"
        with archive.open("xb") as f:
            os.fchmod(f.fileno(),0o600)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        with zipfile.ZipFile(archive) as z:
            require(z.namelist()==list(contents) and all(z.read(k)==v for k,v in contents.items()),
                    "INVALID","Stored bytes do not match the selection")
        for path,raw in contents.items():
            require(_source(db,ws,project,path)[1]==raw,"STALE","Source changed")
        os.link(archive,dest)
    return {**review,"written":True}
