# Brief (mark3.brief/1)

One JSON file per worker. Validate with `mark3 brief validate <file>`. Fields, all required except `map_ref`:
`schema` ("mark3.brief/1"), `task_id`, `brief_id` (`<task_id>.<name>`), `role` (scout|worker|reviewer|lead), `tier` (cheap|mid|smart),
`host` ("auto" or claude|codex|agy|cursor), `size` (SMALL|MEDIUM|LARGE), `goal_ref`, `FILES{read[],write[]}`, `DO`, `DO_NOT_TOUCH[]`,
`DONE_WHEN[]`, `STOP_IF[]`, `needs[]`, `budget{tokens,wall_minutes,repair_rounds}`, `return{schema:"mark3.result/1",max_words}`, `base_commit`.

Rules (each is enforced): 1 write paths are inside read paths and match no DO_NOT_TOUCH glob; 2 DONE_WHEN holds only `check:<id>` entries;
3 DO is one paragraph of at most 120 words; 4 budget.tokens <= SMALL 25000 / MEDIUM 120000 / LARGE 250000; 5 briefs that write the same file
name each other in `needs`; 6 `needs` has no cycle; 7 scout and reviewer have empty FILES.write.
