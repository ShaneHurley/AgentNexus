# Migrate a disposable catalog to 0.2.0

Keep a copy of the 0.1.0 archive and a verified catalog backup made with 0.1.0. Use a private application home and a disposable copy of the original source. The new application upgrades a v1 catalog when it first opens the workspace. It makes a verified v1 SQLite backup beside the catalog and applies schema 2 transactionally. The migration preserves document and revision IDs and maps each logical generation to its file manifest. Equal manifests are reused only when their complete ordered rows match. Historical reads use the original generation for authority and citations.

Prefer an isolated rebind for evaluation. Use the 0.2.0 restore check on the old backup. Then restore to an empty private application home with a matching root. Verify search, historical get, context and read-only preview. Keep the original catalog available for rollback. A failed upgrade rolls back its SQL transaction. For a later decision to revert, restore the verified 0.1.0 backup into another empty application home using 0.1.0.

Unscoped packets, execution plans and unfinished registration jobs expire during upgrade or restore. Existing completed receipts remain available. Start a fresh context packet or registration key where prompted. A legacy test observation requires a fresh recorded run to contribute current test coverage.
