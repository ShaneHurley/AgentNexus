-- Schema 13: let exact symbol lookups start from the symbols table instead of scanning every
-- visible member, so a one-hit search no longer slows down in proportion to catalog size.
CREATE INDEX IF NOT EXISTS symbols_norm_rev ON symbols(normalized_symbol, rev);
CREATE INDEX IF NOT EXISTS symbols_lraw_rev ON symbols(lower(raw_symbol), rev);
CREATE INDEX IF NOT EXISTS member_intervals_rev ON member_intervals(rev, from_g);
