-- Schema 14: no table change. The upgrade step re-redacts text that earlier versions stored in
-- clear (privacy.scrub_stored), so older catalogs cannot carry it forward.
SELECT 1;
