# Scout map (mark3.scoutmap/1)

`entry_points[{id,file,line,symbol,why}]`, `touch_candidates[{file,confidence,evidence}]`, `callers[{symbol,command,count}]` (command is `rg -n --no-heading ...`, relative paths only),
`tests[{file,command}]`, `risk_flags` (persistence|security|migration|irreversible|public-interface|concurrency), `open_questions`, `not_checked`, `limits{files_opened,searches}`.
`mark3 map verify` re-runs every search and sweeps each symbol by word and as a quoted string; files it finds that the map missed are MISSED.
