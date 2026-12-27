CREATE TABLE IF NOT EXISTS interval_manifests (file_g INTEGER PRIMARY KEY REFERENCES generations(g));
DROP VIEW visible_members;
ALTER TABLE members RENAME TO legacy_members;
CREATE VIEW members AS
SELECT g,path,doc,rev,device,inode,mtime_ns,status,reason,parser,ctime_ns FROM legacy_members
UNION ALL
SELECT i.file_g,m.path,m.doc,m.rev,m.device,m.inode,m.mtime_ns,m.status,m.reason,m.parser,m.ctime_ns
FROM interval_manifests i JOIN member_intervals m ON m.from_g<=i.file_g AND (m.to_g IS NULL OR m.to_g>i.file_g)
WHERE NOT EXISTS (SELECT 1 FROM legacy_members l WHERE l.g=i.file_g AND l.path=m.path);
CREATE VIEW visible_members AS
SELECT f.g,m.path,m.doc,m.rev,m.device,m.inode,m.mtime_ns,m.status,m.reason,m.parser,m.ctime_ns
FROM generation_files f JOIN legacy_members m ON m.g=f.file_g
UNION ALL
SELECT f.g,m.path,m.doc,m.rev,m.device,m.inode,m.mtime_ns,m.status,m.reason,m.parser,m.ctime_ns
FROM generation_files f JOIN interval_manifests i ON i.file_g=f.file_g
JOIN member_intervals m ON m.from_g<=i.file_g AND (m.to_g IS NULL OR m.to_g>i.file_g)
WHERE NOT EXISTS (SELECT 1 FROM legacy_members l WHERE l.g=i.file_g AND l.path=m.path);
