# Selective navigation and parser reuse

Repository maps are bounded navigation evidence. They do not grant reads, replace required inputs, summarize away protected intent or certify behavior. The authoritative inventory and gateway admission checks remain independent.

```sh
mark2 context --project PATH --query parser --path src/parser.py
mark2 context --project PATH --query parser --path src/parser.py --no-parser-cache
```

The history/context commands can prioritize normalized relative file/directory hints and query/path tokens. Selection ranks explicit paths, query matches, parent-directory neighbors and lexical fallback. Current policy restrictions are applied before ranking or cache lookup. Unsupported symlink identities and hardlinks are omitted rather than exposing their targets; counts and coverage remain explicit.

Maps disclose their source/selection identities, parser configuration, selected/omitted counts and preprocessing observations. Candidate inspection is bounded in addition to entry count and character limits. Symbol details can be omitted while retaining an identified navigation path. These omissions do not make missing required evidence acceptable.

## Worker context

Worker maps use only paths readable under the approved plan/grant and current policy. Unsupported or policy-denied granted inputs reject before inference. New owned files can remain absent until their approved creation; a map does not manufacture their contents.

Essential references, original intent, frozen decision, checks and scope are assembled and sized first. Optional navigation is added only within remaining context capacity, with an explicit `navigation_status` when omitted. Full compiled-context and actual route/output-reserve checks still apply. Operational cache metrics are excluded from model context, so cold/warm cache state cannot alter an otherwise identical compiled packet hash. Token estimates use UTF-8 byte counts and remain estimates.

## Cache identity and recovery

Python symbols are extracted with `ast.parse`/`ast.walk`, never by importing target code. Selected source bytes must match their observed hash before cached symbols can be associated with that identity. Oversized sources retain an explicit parser-bound status; malformed syntax, excessive nesting and unsupported encoding remain unparsed. Other languages currently receive path/identity navigation only.

Path-independent cache payloads bind the source-byte hash, versioned extraction configuration, Python AST version, decoding policy and extraction limits. A content-preserving rename reuses symbols under the new path envelope. Same-size edits with restored timestamps still select a new key. Parser-configuration changes invalidate reuse. Extractor changes must version that configuration.

Refreshable files live under ignored `.mark2/cache/parsed-symbols/`; a private metadata hash verifies each payload before use. Missing, corrupt, oversized, malformed, inconsistent or unsafe cache paths are misses. The runtime recomputes their bounded symbols. Cache storage failure preserves computed navigation. Clearing cache files is safe; subsequent maintenance reclaims orphan indexes. Maintenance bounds retained regular cache files to 2048 entries/16 MB and does not remove authority artifacts, plans or history.

`repository_map(..., use_cache=False)` provides a cache-disabled equivalence path. The CLI flag above controls context/history preparation. Model context never obtains a new native tool or a private-cache path permission from these helpers.

## Verified scope and limits

Tests compare cold, warm and disabled navigation exactly; count source parses; invalidate source/encoding/configuration changes; preserve rename identity; filter new denials; reject stale reads; recover corrupt caches; and retain essential context when navigation cannot fit. The installed-wheel fixture with 800 generated functions observed one cold source parse, zero warm parses and one disabled-cache parse. Its timing is recorded separately in validation-report.json. It is parser/navigation evidence, not a matched accepted-outcome or model-usage benchmark.

Fresh host context reuses one already-observed inventory instead of hashing it again solely for the map. Required byte hashing, operation/source/policy gates, verification snapshots and decisive reviewer evidence remain unchanged. Full inventory still rejects above 50000 files or 256000000 bytes; full-mode verification still materializes all permitted inventory inputs. [Authoritative selected inputs](quickstart.md#authoritative-selected-inputs) are a separate explicit admission mode exposed by paired `start --input-selection-file ... --input-selection-source ...` options and `expand-inputs`. Selected tasks observe only their exact declared coverage, subject to the same path/byte ceilings; unselected paths remain unobserved and gateway-inaccessible. Passing manifest validation does not prove semantic dependency closure. Broader large-repository qualification remains open work. Navigation `--path` hints never create task input authority or establish universal speed savings.
