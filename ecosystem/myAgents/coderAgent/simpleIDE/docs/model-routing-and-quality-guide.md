# Building a lower-token, higher-quality coding agent with simpleIDE

**Implementation guide for Claude Code, Codex and Google Antigravity · 4 December 2026**

Build a small local dispatcher that can answer three questions before a model starts work. Can this particular model finish this kind of task to the required standard? Can this account afford the whole attempt, including verification, before either quota resets? Would the handoff save enough to justify making another agent read the problem? Give Claude Code and Codex the same dispatcher. Keep a direct, single-agent path as a first-class choice. On a small fix that path may be the best thing simpleIDE can do.

Start from upgrade revision `1fc240d`. First make each finished task produce a verifiable outcome and an honest usage record. Next add an offline routing decision, then qualify Hydrogen as the first cross-host worker. Turn on automatic routing **by task class** only after a paired comparison with your ordinary coding agent shows better work with fewer tokens. All new commands, policy values and interfaces below are proposed unless marked **available now**. Example budgets and scores are illustrative.

**Jump to** [code and checkout](#1-choose-the-right-code-to-change) · [success measures](#2-define-what-counts-as-a-win) · [accounts and quotas](#3-discover-the-three-hosts-and-their-billing-paths) · [lookup table and algorithm](#4-give-claude-and-codex-the-same-decision-at-the-same-point) · [launcher and ledger](#5-implement-the-launch-and-accounting-boundary) · [context and verification](#6-reduce-the-work-that-every-model-has-to-do) · [paired evaluation](#7-prove-the-main-goal-against-coding-without-simpleide) · [patch sequence](#8-implement-in-independently-reversible-patches)

## 1. Choose the right code to change

| Location inspected | What is there | How to use it |
|---|---|---|
| `AgentNexus`, branch `simpleide`, `095484b` | Published-in-this-checkout CLI, SQLite project ledger, installer, static role mappings, checks, worktrees, compact review packs. Runtime implementation lives in `simpleIDE/core/sx.py`. | Keep it as the historical reference. Its `.simpleide/` is an installation/data location. Make product edits under `simpleIDE/`. |
| `AgentNexus-sx-upgrade`, `codex/simpleide-hook-budget`, `1fc240d` | Direct descendant, nine commits ahead. Public `sx.py` loads `sx_runtime.py`. The installed Antigravity `/sx` entry, explicit binding recovery, Claude return correlation, stage obligations, visible verification, session usage import, and bytecode-aware launcher already exist. The worktree also contains unrelated edits. | Branch from the **commit** in a fresh worktree. Keep this runtime split. Reuse the existing shortcut, ledger and test fixtures. |
| `AgentNexus-evidence` | Dated qualification artifacts, an offline rehearsal, a supervised CSV exercise and a nine-pair pilot template. The template has arm assignments but no task results. | Use old failures as regression fixtures. Collect new observations to compare quality and tokens. |

The existing Ceci review found ten tasks, eight assistant-attributed acceptances, zero separate user verdicts, and zero task-level usage receipts. Two records repeated one estimated Claude session cost of about $96.16. Dividing that figure across ten tasks would manufacture training labels. One Claude qualification snapshot also reports **99% cached input on its main session**. The drafts’ “zero cached tokens” diagnosis needs to be tied to a specific host, counter and session. Both findings materially change the first patch. [Field review](../../docs/plans/2026-12-02-simpleide-field-review-and-antigravity-upgrade.md) · [Claude usage fixture](evidence/live-2026-11-claude/usage.txt) · [Comparison protocol](comparison.md) · [Pilot worksheet](../../../AgentNexus-evidence/2026-11-24/nexus-compact-2026-11-24/pilot-pairs.tsv)

**Available now.** Run the following once from the AgentNexus repository when starting implementation. Choose a fresh destination and branch name on a repeat run. The disposable install lets you inspect exactly what a user gets. The commands use Python 3.12 explicitly because `python3` on the inspected shell resolved to 3.9.

```sh
git rev-list --left-right --count 095484b...1fc240d
# Expected for these revisions: 0  9
git worktree add -b codex/simpleide-routing-pilot ../AgentNexus-routing-pilot 1fc240d
cd ../AgentNexus-routing-pilot
python3.12 -m unittest discover -s simpleIDE/tests -v
trial_root=$(mktemp -d)
trial_project="$trial_root/project with spaces"
git init -q "$trial_project"
export SIMPLEIDE_HOME="$trial_root/simpleide-home"
python3.12 simpleIDE/install.py --target "$trial_project" --tools claude,codex,antigravity --dry-run
python3.12 simpleIDE/install.py --target "$trial_project" --tools claude,codex,antigravity
(cd "$trial_project" && python3.12 .simpleide/sx.py doctor --budgets)
```

### Files and ownership on the upgrade revision

| Existing entry | Concrete change |
|---|---|
| `simpleIDE/core/rule.md`, `skill/simpleide/SKILL.md`, `skill/simpleide/references/models.md` (last two inside `simpleIDE/`) | Replace the unconditional MEDIUM worker/reviewer habit with a decision at the task boundary. Put the explanation, host recipes and examples in the on-demand reference. Keep one short routing instruction in the rule. |
| `simpleIDE/core/models.json`, `simpleIDE/install.py` | Keep the existing per-host **native role** mapping and support for `--models`. Add a separate, versioned **runtime route policy**. A Claude agent declaration cannot launch a Google model by spelling its name in the Claude role. |
| `simpleIDE/core/sx_runtime.py` | Extend `main()` with `route` and `quota`; add `ctx` only when justified. Call small sibling modules lazily from these branches. Leave `core/sx.py` as the installed public entry. Use `selected_task`, `store_root`, `identity`, `active_plan`, `task_artifact`, `checkpoint`, `record_usage`, `check_cmd` and `pack_cmd` at their existing boundaries. |
| `simpleIDE/skill/sx/scripts/sx_run.py`, `simpleIDE/skill/sx/SKILL.md` | Add explicit passthrough entries in the shortcut parser if exposing the new commands there. Test invocation from nested directories and paths with spaces. The primary Claude/Codex integration can call the rendered `{SX}` directly without depending on the Antigravity shortcut. |
| `simpleIDE/install.py` asset loop, installer manifest, ignore rules and `harness_digest()` | Install all sibling modules and packaged policy defaults from canonical source. Track hashes and consumers, preserve user overrides, and remove only owned files on uninstall. Exercise file-by-path imports as well as script invocation. Keep mutable meters, cache files and run receipts outside managed assets and candidate fingerprints. Otherwise an updated meter can invalidate a green check. |
| `simpleIDE/core/preflight.py`, `simpleIDE/agents/sx-*.md`, `simpleIDE/skill/simpleide/references/brief-template.md` | Reuse the control-input checks and real role contracts. Extend the brief with route ID, requested output and evidence required. Preserve the worker’s existing `STATUS:` return convention. |
| `simpleIDE/tests/` | Extend `test_antigravity_sx.py`, `test_worker_returns.py`, `test_session_usage.py`, `test_visible_verification.py` and installer coverage where behavior changes. New deterministic routing and adapter cases belong in focused test modules. |

The proposed feature lives in the simpleIDE distribution. The Daily Coder model tiers, enterprise supervisor and bridge are a separate execution path. A simpleIDE router selects work it launches itself. An explicit Nexus mission continues through the existing bridge and its policy gateway. [Upgrade runtime](../../../AgentNexus-sx-upgrade/simpleIDE/core/sx_runtime.py) · [Upgrade installer](../../../AgentNexus-sx-upgrade/simpleIDE/install.py) · [Upgrade shortcut](../../../AgentNexus-sx-upgrade/simpleIDE/skill/sx/scripts/sx_run.py)

## 2. Define what counts as a win

Use **user-accepted output per assigned task** as the primary quality endpoint. At assignment, record a fixed starting commit, an unedited request, observable criteria, a time cutoff and who can judge each criterion. When a task concerns behavior, one criterion must exercise the path the user actually uses. For visual or hardware work, keep the screenshot, interaction or bench observation separate from a green unit test. An assistant closure is a prediction about quality until the designated reader or operator judges the result.

| Measure | Definition to implement | Why it changes the decision |
|---|---|---|
| Accepted by cutoff | Accepted assigned tasks / all assigned tasks. Also record first-pass acceptance before repair, reopened defects and unmet criteria. | Captures the damage from a cheap worker that needs supervision or silently narrows the task. |
| Logical model tokens | Sum whole-lineage input plus output under the adapter’s documented counting convention. Include parent, child, retries, reviews and failed attempts. Report cached input and reasoning as components with explicit inclusion semantics. | This is the user’s token objective. Prefix reuse can reduce billing without reducing logical tokens. |
| Tokens per accepted deliverable | Sum tokens across **all** assigned attempts in an arm / number of accepted tasks. Also report tokens per assignment and paired differences. With no accepts the ratio is undefined. | A failed cheap attempt still consumed capacity. A policy cannot win by abandoning difficult tasks. |
| Resource use | Actual extra dollars, actual provider credits, modeled token-price equivalent and change in each subscription window are separate columns. Record estimated versus observed, coverage, currency and provider. | A paid subscription’s included call can cost zero extra dollars and still use scarce weekly capacity. Different vendors’ credits have different units. |
| Friction | Wall time to acceptance, operator minutes, prompts for clarification, manual recoveries and time to resume. Record the longest tasks as well as the median. | A modest token saving may cost an afternoon of operator time. |

If an input total already includes cache reads, subtract the reads **once** when deriving uncached input. A provider that reports fresh input, cache creation and cache reads separately needs those disjoint components added for logical input. Never add reasoning twice when the host includes it in output. If only a tool-output length is available, record bytes or an estimate with its method. Keep total tokens unknown until worker and parent coverage are established.

## 3. Discover the three hosts and their billing paths

The installed binaries reported **Claude Code 2.1.337**, **Codex CLI 0.171.0-alpha.13.2**, and **Antigravity CLI 1.5.21**. Treat this as a dated capability snapshot. The simpleIDE tests have fixtures from older hosts. Store discovery time, CLI build, account alias, launch surface, supported effort levels and parser version with every inventory. Distinguish *listed*, *allowed under this account*, *successfully served*, and *qualified for this task class*.

| Host | Discovery and meter | First candidates to qualify |
|---|---|---|
| Claude Code | `claude --version`, `claude auth status --json`, interactive `/model` and `/usage`. In an opted-in status-line integration, read `rate_limits.five_hour.used_percentage`, `rate_limits.seven_day.used_percentage` and their `resets_at` values when present. Preserve any existing status-line command. A status probe should emit only approved fields, never the raw auth record. | Haiku for bounded extraction and straightforward edits, Sonnet for general implementation and review, Opus for ambiguous design or a difficult migration when entitled. Resolve aliases against the account and capture the observed model per call where available. Pro/Max commonly have both windows. Verified Ultra can lack the five-hour window. Documented model-specific limits may also apply. [Claude models](https://code.claude.com/docs/en/model-config) · [Status-line fields](https://code.claude.com/docs/en/statusline) · [Plan limits and API-key precedence](https://support.claude.com/en/articles/11145838-use-claude-code-with-your-pro-max-or-ultra-plan) |
| Codex | `codex --version`, `codex debug models` for the CLI catalog. Filter visible slugs and supported efforts. `--bundled` is useful for offline diagnostics. For the signed-in profile use a local `codex app-server` client, initialize it, then request `account/rateLimits/read`. Read actual `limitId`, window durations, percent used and reset timestamps. Prefer `rateLimitsByLimitId` when populated; support older `rateLimits`. | The inspected catalog listed `gpt-6-luna`, `gpt-6.1-terra`, `gpt-6.2-sol`, and `gpt-6.2-astra`. Start with Luna or Terra for bounded work, Sol for general implementation and difficult verification, Astra for a qualified hard reasoning case. Preserve speed tier as a separate setting. The applicable pool can vary by model or plan. [Codex App Server](https://developers.openai.com/codex/app-server/) · [Codex pricing and credit units](https://developers.openai.com/codex/pricing/) |
| Antigravity | On **this build**, plain `agy models` emitted four tab-separated ID/display-name rows. `agy models --output-format json` returned an unsupported-flag error. Capture exit status and parse the installed format. The settings page exposes baseline quota, and the CLI `/credits` panel exposes credits. Use timestamped manual readings if a supported machine-readable meter is unavailable. | The local selector returned `gemini-4-hydrogen-low`, `-medium`, `-high`, and `-xhigh` variants of that model. Use the whole returned ID. Start with Medium for bounded implementation and Low for extraction. Google lists Neon, Carbon and native Orchestrator on eligible plans; none appeared in this listing. Paid Pro and Ultra can have short and weekly limits. Free/Plus baseline refreshes weekly. [Google models](https://antigravity.google/docs/models) · [Plan and overage settings](https://antigravity.google/docs/plans) · [CLI credits](https://antigravity.google/docs/cli/credits) |

**Metadata-only Codex probe.** Send these newline-delimited messages to the local app server over stdio. Wait for response 1 before the initialized notification and request 2. Match responses by ID and ignore unrelated notifications. Bound the read time and stop the child once the snapshot is collected. No conversation or model turn is needed. The December inspection successfully returned a 300-minute window, a 10,080-minute window, and a separate credit balance. Live balances belong in local state. The local Claude auth probe reported first-party Claude Pro. Google model discovery established Hydrogen availability; it supplied no numerical Google quota or credit balance.

```jsonl
{"id":1,"method":"initialize","params":{"clientInfo":{"name":"simpleide","title":"simpleIDE","version":"1"}}}
{"method":"initialized"}
{"id":2,"method":"account/rateLimits/read","params":{}}
```

**How to price a candidate.** Prefer actual extra-spend receipts where available. For advance estimates store effective date, surface, speed, region/tier if applicable, and rate source. Illustrative published Standard Codex rates on 4 December were 2.5 / 0.25 / 12.5 credits per million fresh input / cached input / output tokens for Luna, 25 / 1.25 / 125 for Terra, 50 / 2.5 / 250 for Sol, and 200 / 10 / 1,000 for Astra. At Sol’s rates a trace with 10,000 fresh input, 40,000 cached input and 2,000 output equates to **1.10 Codex credits** under that billing schedule. That calculation cannot predict what percentage of a Plus weekly window the trace consumes. [OpenAI Docs credit schedule](https://developers.openai.com/codex/pricing/)

For a separate API comparison, Google listed Hydrogen at $1.50 per million standard paid input tokens and $7.50 per million output tokens including thinking. Anthropic listed Sonnet 5.5 at $2/$10 and Opus 5.5 at $4/$20 for base input/output with separate cache rates. Those are reference prices for the API surface. On an included plan, rank Hydrogen using its own measured acceptance, output length, retries and Google pool headroom. A long Hydrogen answer or a second model rewriting its patch can erase its apparent advantage. [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing)

### Answering “are we good on credits?”

Build `sx quota status` around an answer the parent can act on. For each eligible model, show account alias, billing path, each applicable window’s remaining percentage and reset time, credit balance and unit, overage setting, observation age, outstanding local reservations and a verdict for **this task**. Store timestamps in UTC, render local time with timezone, and allow the operator to supply a dated reading without sharing screenshots or transcripts.

1. Identify the authenticated **billing account and surface** before looking up a pool. Native Claude, a Claude model inside Google, and Codex each have their own entitlement rules. Multiple models can share a pool. Bind the snapshot to the same executable, profile and account used for launch. Use a local opaque account alias in the database.
2. Distinguish `observed`, `unknown`, `stale`, and `not_applicable` for every window. A missing short window requires evidence that the plan lacks it. A missing weekly meter on a plan known to have one is unknown. A reset time in the past calls for a refresh. A read that times out is unknown.
3. Start with an **included-only** policy and zero automatic top-ups. On Claude verify subscription authentication, the effective child environment and the account’s usage-credits setting. Anthropic documents that an API key can select metered billing. On Codex verify ChatGPT authentication and actual credit settings for that profile. A Codex *rate-limit reset credit* is a different object from a spendable balance. On Antigravity verify personal-plan mode and that Use AI Credits is off for the CLI; Google also documents Never for app overages. Treat enterprise PAYG separately. [Codex authentication](https://developers.openai.com/codex/auth/) · [Claude usage credits](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans) · [Google CLI credits](https://antigravity.google/docs/cli/credits)
4. A balance of zero with working included capacity can still produce `eligible_included`. A positive balance with paid fallback possible cannot establish `included_only`. If effective auth, provider-side no-overage protection or a required meter cannot be established, produce `needs_refresh` or `manual_only` and consider another qualified host. A local estimate or a process timeout cannot guarantee a provider-side spending cap.
5. Offer paid use as a separate **explicit operator policy**, scoped by provider, account, model, unit, per-task limit, period cap and expiry. Require an enforceable provider-side ceiling for unattended hard-dollar promises. Retain the included-only path when paid use is disabled. The dispatcher never buys, redeems or changes billing settings as part of choosing a route.

Example status, using **fictional** readings: `Codex / personal · 5h 17% left, weekly 49% left · 0 purchased credits · reserve 10pp · p90 job 9pp short / 3pp weekly → wait or use another qualified pool`. The short window would fall to 8 percentage points, below the 10-point reserve. The weekly window and credit balance are not the binding constraints. A small 2-point task might still fit.

## 4. Give Claude and Codex the same decision at the same point

The parent asks simpleIDE once at the beginning of an independently verifiable piece of work. A running parent cannot retroactively choose the model that read the user’s first message. It **can** keep the work, hand one brief to a different host, or recommend starting the next task with another model. Later, a local launcher can make that choice before the first prompt. This distinction determines where the token savings can occur.

**Proposed CLI contract**, with `SX` denoting the installed `python3.12 .simpleide/sx.py`. Use flags or small validated JSON files. Never use shell interpolation to build the provider command.

| Operation | Inputs | Output and side effects |
|---|---|---|
| `SX quota refresh --host codex` / `SX quota import --file <reading.json>` | Account alias, supported metadata reader or manual reading with timestamp, duration/reset, overage state and provenance. | Validates ranges, units and account, then saves a snapshot. An unrecognized input format returns an error. `quota status` displays cached readings and can be used offline. |
| `SX route explain --task export --parent claude --request-file <features.json>` | Bound task, plan and candidate digest, host and session, worker role, features and expected evidence. | Returns JSON with recommended action, model, effort, reason, rejected alternatives, input estimates, remaining capacity and policy digest. Reads local state only. An unbound task returns a recovery instruction. |
| `SX route run --task export --decision-file <decision.json>` | Accepted decision, unchanged request/plan/candidate, fresh snapshots, validated transfer policy. | Revalidate admission and reserve once. If action is `stay`, return control to the current parent. If `worker`, invoke one qualified adapter in the designated worktree. If `wait`, print which reading or reset can change the decision. |
| `SX route status --task export` / `SX route reconcile --attempt <id>` | Attempt plus provider event/dispatch reference when available. | Show intended, started, observed, verified, interrupted or unresolved states. Reconcile the existing attempt. An ambiguous previous launch cannot cause a second launch. |

Make a decision ID a digest of canonical JSON containing task/store identity, input features, candidate, policy, inventory and meter snapshot IDs. `explain` can return that digest without writing. Save the JSON envelope returned by `explain` in the parent’s task artifact directory and pass its path to `run`. Recompute the digest, load authoritative local inputs and rerun eligibility before accepting the supplied decision. An envelope is a record of an earlier calculation and grants no permission. Write the verified decision and attempt ID into the ledger only on admission. A change to the repo, account, launch surface, price policy or quota observation requires re-evaluation. Redact account identifiers from the brief passed to a model.

### Features to collect without paying a model to classify every task

| Feature | How to determine it | How it affects routing |
|---|---|---|
| Work and output | Parent selects from `locate`, `explain`, `test`, `bounded_patch`, `debug`, `design`, `review`. Capture expected artifact, acceptable output size and whether a patch is actually wanted. | A file location can come from `rg` with no model. Asking for a design review or a public schema migration raises the reasoning floor. |
| Input and expected output | Count the brief, requested snippets, tool schemas and mandatory evidence. Prefer the host tokenizer if already available, otherwise estimate using a per-host calibrated bytes/token ratio and record uncertainty. Reserve space for tool responses, reasoning where applicable, and the final artifact. | Reject candidates whose **usable** context or maximum output cannot fit the task with margin. Split a separable change at an interface. A giant log with one failing test usually wants filtering first. |
| Scope and risk | Record named files/subsystems, public contract, persisted state, migration, dependency reach, irreversibility and strength of the oracle. Initial file-count bands can be one, two to five, and more than five. | Scope informs difficulty. A one-line change to a persisted key is higher risk than a mechanical ten-file rename. Unknown scope calls for bounded discovery before dispatch. |
| Reasoning need | Low for deterministic transforms with examples; medium for selecting among known implementations; high for poorly localized failures, concurrency, invariants or cross-stage effects. Record prior distinct failed hypotheses. | Pick the lowest **qualified effort** for that task class. Escalate on diagnostic evidence. The same name for an effort level can mean different compute on each provider. |
| Warmth and handoff | Is the current session already holding the relevant source and decisions? Estimate the new worker’s cold reads, return, parent review and integration. Log session continuity and observed cache counters separately. | Prefer staying when the expected saving is smaller than the overhead or the uncertainty. A long-running parent can still be worth keeping for its established context. |
| Oracle and permissions | Record target command, independent witness, eligible provider allowlist and tool capabilities. The execution profile has to honor the existing checkout’s permissions. | Weak or inherently human judgments need a human verdict. More model effort cannot convert an unobserved physical outcome into a pass. |

### Seed lookup table

These rows give **candidate order for a supervised pilot**. They make no measured ranking claim. The decision engine must consider staying, local tools and account availability on every row. “Qualified” means an installed-version adapter can run within policy and the task-class quality gate has passed. Vendor citations establish availability or pricing; only your own paired traces determine the best row.

| Task and expected output | First choice to try | Alternative when quota, quality or scope changes | Evidence that ends the task |
|---|---|---|---|
| Find a declaration, caller or test | Exact `rg` / existing catalog, current parent interprets top hits | Hydrogen Low, Luna Low, or Haiku for a bounded search whose results need interpretation | Path, line, current definition and relevant caller |
| Explain a function or edit a short document | Warm parent, low effort if selectable without disruptive restart | Hydrogen Medium or Terra when cold and the brief is self-contained | Output addresses requested audience, checked against source |
| Draft tests for a well-defined pure function | Hydrogen Medium in an owned test file | Haiku or Terra; increase effort only if boundary cases are missed | Test fails on the pre-fix candidate or a designated negative control, passes on fixed candidate |
| Localized bug with a failing reproducer | Warm Sonnet/Sol, or qualified Hydrogen Medium when the reproducer and ownership are explicit | Terra/Sol medium or Sonnet medium on a cold start; escalate once after classifying a failed witness | Reproducer goes from red to green, neighboring behavior stays green |
| Cross-file feature with clear contracts | Sol or Sonnet medium to decompose only if needed; one bounded implementer | Hydrogen can implement a self-contained slice. Parent retains interface decisions. Use another worker only for independently owned work. | End-to-end behavior, boundary contracts and integration checks |
| Uncertain diagnosis, concurrency or storage migration | Strong parent, Sol/Sonnet high, or qualified Opus/Astra for a bounded design decision | Cheaper model can gather logs or list callers. Reserve higher effort for reasoning over the reduced evidence. | Reproduction, failure/rollback cases, protected data and independent review |
| Visual/game/device output | Parent turns observed criterion into an executable or human witness | Hydrogen for replay or UI fixture; stronger reviewer if evidence conflicts. Human observation if the criterion calls for it. | Same production settings, actual visible interaction or named physical observation |

An efficient local policy file can be JSON so the distribution keeps working with the Python standard library on 3.10. Keep model selectors and provider-native roles in different fields. This **example fragment** belongs in a new `simpleIDE/core/route-policy.json`; the account-specific enrollment belongs outside the repo.

```json
{
  "version": 1,
  "mode": "shadow",
  "billing": "included_only",
  "reserve_percentage_points": 10,
  "snapshot_ttl_seconds": 300,
  "max_worker_depth": 1,
  "routes": {
    "bounded_patch": {
      "oracle": "reproducer_and_regression",
      "candidates": [
        {"action": "stay"},
        {"host": "antigravity", "selector": "gemini-4-hydrogen-medium", "effort": "medium"},
        {"host": "codex", "selector": "gpt-6.2-sol", "effort": "medium"},
        {"host": "claude", "selector": "sonnet", "effort": "medium"}
      ]
    }
  }
}
```

### Selection algorithm

1. **Resolve the work.** A deterministic operation that meets the output contract wins immediately. For other work build a `stay` option and one option per applicable table row. Annotate `stay` with the parent’s real provider/model, the next turn’s limits, and only its *future* cost. Already consumed tokens are sunk. A parent whose billing path cannot be measured can still receive offline advice; label automatic admission unavailable.
2. **Filter eligibility.** Require an eligible account, allowed data destination, supported selector/effort, permitted tools, adequate context/output capacity, and an appropriate oracle. Use qualified rows for automatic decisions. Keep unqualified rows visible in shadow mode and evaluate them under a bounded attended pilot. Missing quality data is **unknown**, not a pass probability of 1.
3. **Check quota twice.** For each applicable window, calculate `usable_pp = 100 − used_pp − outstanding_unreflected_pp − reserve_pp`. Require `p90_job_pp ≤ usable_pp`. Estimate per-window burn from observed before/after deltas on isolated comparable jobs, tagged by host/model/effort/surface. Discard pairs that span a reset or include unattributable concurrent traffic for model calibration. Treat rounded deltas as intervals. At cold start use an explicitly conservative pilot allowance or request an attended sample. For a nearly exhausted weekly window, optionally reserve `forecast_background_pp_per_hour × hours_to_reset`, capped at the available headroom. Refresh immediately before launch. A snapshot alone cannot control unrelated apps on the same account.
4. **Rank eligible paths.** Start with lexicographic order: meet the quality floor; stay within the permitted extra-spend ceiling; minimize expected *whole-path logical tokens per accepted result*; prefer more quota headroom then shorter latency as tie-breakers. Define a near-tie from the prediction error on prior jobs. Until calibrated, prefer staying on a tie. For an explicitly funded paid policy, minimize expected extra dollars per accepted result among options that meet both quality and token targets, with the per-task and period caps still enforced. An operator who prioritizes preserving a particular weekly pool can elevate that preference explicitly. Avoid adding dollars, percentages and tokens together without a declared conversion.
5. **Estimate the whole path.** Let `T1` be first attempt, cold handoff, integration and verification tokens combined. If the policy allows exactly one escalation, let `p1` be first-attempt acceptance, `T2` the incremental tokens after failure, and `p2` acceptance on that fallback **conditional on failure**. Then `E[T] = T1 + (1−p1)×T2`, `P[accept] = p1 + (1−p1)×p2`, and `score = E[T]/P[accept]` when the denominator is positive. For a direct path with no fallback, `score = T1/p1`. Include the fallback in the quota/spend envelope before promising completion or label it a separate admission. Use held-out outcomes per class and surface to fit these estimates. Sparse rows inherit a labeled prior for ranking in shadow mode only.
6. **Explain and reserve.** Persist the inputs, chosen option, rejected options and reason codes such as `WEEKLY_RESERVE`, `COLD_HANDOFF`, `NO_ORACLE` or `UNVERIFIED_BILLING`. If every route is ineligible, return the earliest relevant reset or exact missing meter. Recompute after that observation changes.

**Worked comparison using invented values.** Suppose a warm Sol parent has a 0.90 chance of acceptance at 13,000 further tokens, with no fallback planned. Its score is **14,444 tokens per accepted result**. A Hydrogen worker needs 3,000 tokens of cold context, 4,000 for the work and 1,000 for return and verification. Suppose it passes 0.75 of these tasks; one higher-tier recovery costs another 10,000 tokens and passes 0.90 of the failures. Its score is `10,500 / 0.975 = 10,769`. Hydrogen is the better candidate if both paths pass the quality and quota filters. On a tiny fix needing only 2,000 parent tokens at 0.95 acceptance the parent scores 2,105; the same handoff loses before it edits anything. If the parent lacks the capacity for the promised recovery, that two-step Hydrogen path is ineligible even if Google has room.

### A runnable offline test for the selector

Run the following with Python 3.10 or later. It exercises the narrow part most likely to be implemented incorrectly: a necessary weekly reserve can reject the otherwise cheapest candidate, and a cheap candidate still pays for its failures. Inputs are synthetic, prevalidated and independently measured in percentage points for each pool. In the production resolver, billing, capability, context, data-transfer and quality qualification happen before this function. Represent a missing required window by refusing to construct the candidate. Each `burn` below represents the whole promised path, including any recovery in that pool.

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    remaining: float
    held: float
    reserve: float
    burn: float


@dataclass(frozen=True)
class Path:
    name: str
    first_tokens: int
    first_pass: float
    retry_tokens: int
    retry_pass: float
    windows: tuple[Window, ...]

    def score(self):
        failed_first = 1 - self.first_pass
        accepted = self.first_pass + failed_first * self.retry_pass
        if not accepted:
            return float("inf")
        return (self.first_tokens + failed_first * self.retry_tokens) / accepted


def choose(candidates):
    admitted = []
    for route in candidates:
        if not route.windows:
            continue
        if any(w.burn > w.remaining - w.held - w.reserve for w in route.windows):
            continue
        if route.score() < float("inf"):
            admitted.append(route)
    if not admitted:
        return "wait"
    # Candidates arrive with "stay" first, so an exact tie retains the parent.
    return min(admitted, key=lambda route: route.score()).name


room = Window(remaining=45, held=2, reserve=10, burn=8)
weekly_tight = Window(remaining=16, held=2, reserve=10, burn=5)
parent = Path("stay", 13_000, 0.90, 0, 0, (room,))
hydrogen = Path("hydrogen", 8_000, 0.75, 10_000, 0.90, (room, room))
limited = Path("hydrogen", 8_000, 0.75, 10_000, 0.90, (room, weekly_tight))
tiny = Path("stay", 2_000, 0.95, 0, 0, (room,))

assert round(hydrogen.score()) == 10_769
assert choose([parent, hydrogen]) == "hydrogen"
assert choose([parent, limited]) == "stay"
assert choose([tiny, hydrogen]) == "stay"
assert choose([limited]) == "wait"
```

**Escalation changes the evidence.** A missing file, malformed brief, unavailable tool or auth failure needs a repaired input or a fresh eligible route. A failed semantic witness with the right files and constraints may justify higher effort. An absent shipping oracle needs a witness. A quota rejection needs a new pool or reset. Resume the exact session only when supported, the account and worktree match, and the cached context is still relevant. Use the existing two-repair ceiling as a maximum and end earlier when another attempt has no new evidence.

## 5. Implement the launch and accounting boundary

**Proposed files.** Put pure eligibility, scoring and policy validation in `simpleIDE/core/routing.py`. Put the three command builders and result parsers in `simpleIDE/core/route_hosts.py`. Add a separate `quota_store.py` when shared pool reservations are introduced. Use standard-library `subprocess`, `json`, `sqlite3`, `decimal` and UTC timestamps. Pass validated state into the pure selector so unit tests never need a logged-in account. Keep imports and host discovery off the frequent hook path.

| Adapter | Candidate invocation shape after admission | What to qualify on this host |
|---|---|---|
| Codex | `codex exec --json -m <id> -c 'model_reasoning_effort="medium"' -C <worktree> -`, send brief on stdin. Use a qualified sandbox/approval profile appropriate to the role. | Match session/turn identity and completion/failure events; map usage from a sanitized fixture. Catalog selection proves a request. Only a host observation can prove which model served it. Test unavailable model, missing usage and interrupted stream. [Codex models](https://developers.openai.com/codex/models) · [App Server](https://developers.openai.com/codex/app-server/) |
| Claude Code | `claude -p --model <id-or-qualified-alias> --effort medium --output-format json`, brief via stdin and worktree as process cwd. | Validate effective auth, allowed tools and permission mode. Disable or account for fallback models where supported. Parse result status and model-specific usage on the tested build; a CLI-reported USD equivalent can be an estimate on a subscription. Retain cache creation and reads separately. [Claude model configuration](https://code.claude.com/docs/en/model-config) · [Claude costs](https://code.claude.com/docs/en/costs) |
| Antigravity | Build argv as `["agy","-p",brief,"--model","gemini-4-hydrogen-medium","--output-format","json", ...qualified_profile_flags]`, cwd set to the isolated worktree. A brief with sensitive content should use a qualified stdin format or refer to a permitted local brief file rather than put its contents on a process command line. | Test the effort encoded in the listed selector. Avoid sending a conflicting effort flag. Validate the JSON result, conversation identity, finish status, observed model if present and counter semantics. Qualify a read-only profile separately from the bounded edit path. Native agent tiers `flash/pro/inherit` and a top-level Hydrogen CLI selector are different interfaces. [Antigravity CLI](https://antigravity.google/docs/cli/reference) · [Headless protocol](https://antigravity.google/docs/cli/headless) |

These are argv shapes for the proposed adapter, not sufficient billing or permission configurations by themselves. Pin the effective least-privileged native profile for the role; never infer access from a role description. Test a refused out-of-scope operation in a disposable project and verify that the worktree stays intact. If a host cannot enforce a read-only reviewer or a spending promise in headless mode, restrict that route to a qualified surface or an attended run. The current simpleIDE upgrade describes Antigravity as parent-only/manual for **native hooks**. A separately launched CLI child has its own lifecycle and requires its own qualification.

For the **read-only commissioning fixture**, start with Codex global `-a never` before `exec` and `--sandbox read-only` on the exec subcommand. Claude advertises `--permission-mode plan --permission-prompts none` in print mode; restrict its enabled tools to the intended read tools and verify observed denials. Antigravity advertises `--mode plan --sandbox`; qualify that combination with a disposable fixture and a file-integrity check. A mode named “plan” is only a candidate until that check passes. For read-write qualification, use an isolated checkout, an explicit approved write scope and an independent verifier. Never inherit a more permissive parent session merely to make a child succeed.

### Both directions of delegation

* **Claude parent → Hydrogen worker.** Claude binds the task and creates a worktree for the owned piece. `route explain` sees a narrow reproducer, compatible Google account and sufficient Google headroom. The local launcher passes the worker only the brief, paths and command. Hydrogen returns a candidate commit/diff reference, check result and open questions. Claude inspects the diff, integrates the candidate and reruns the production-path witness. The parent retains ownership of the user’s request.
* **Codex parent → Claude or Hydrogen.** Codex uses exactly the same interface. If its five-hour headroom is tight, a heavy implementation can go to an eligible Claude or Hydrogen worker while Codex reserves enough for integration. If Codex cannot afford a final review turn, use a separately qualified parent handoff/checkpoint or wait. A child’s available quota alone cannot finish an exhausted parent’s workflow.
* **Current host stays.** A warm parent with the failing line already visible can return `stay / change and run one test`. Record the pilot assignment and final usage without launching an extra classifier, worker or reviewer. For a run started outside simpleIDE, mark earlier parent usage unattributed unless a before/after turn boundary is available.

### Idempotency and concurrent accounts

Keep task facts and usage in the existing project ledger behind `store_root(root)`. Put quota snapshots and launch reservations in **one account-scoped local database shared by the three dispatchers across projects**; a separate database in each worktree would let two parents spend the same final allowance. A proposed default location is beside `shared.db` under `SIMPLEIDE_HOME`, with an explicit common path when projects intentionally use different homes. Partition by account, billing surface, pool and window epoch. Use a separate disposable quota DB for isolated tests.

| Proposed table or record | Identity and minimum data | Invariant |
|---|---|---|
| `route_decision` in project store | Unique decision ID, store/task, plan digest, candidate digest, arm, parent/session, policy and inventory digests, feature JSON, selected and rejected options, timestamp. | Historical decisions remain explainable after policy changes. |
| `route_attempt` in project store | Unique attempt ID, decision, logical piece, attempt number, host, requested selector and effort, observed model/effort nullable, provider session/turn and worktree reference, state and verification reference. | Unique decision/piece/attempt number. Multiple attempts contribute to one assigned task. Capture requested and observed values separately. |
| `quota_observation` in shared quota DB | Provider, account alias, pool, window kind/duration and reset epoch, observed time, used percentage, credit metric/unit, fallback state, source and freshness. Represent missing values explicitly. | Append observations. Collapse duplicates by source event identity. Never infer a weekly meter from a five-hour average. |
| `route_reservation` and window lines in shared quota DB | Unique attempt ID; child state, heartbeat, admission snapshot, process/session or vendor request ID; one estimated debit per applicable pool/window plus optional spend cap. | Acquire all required window lines together with `BEGIN IMMEDIATE`, compare against latest observations and open reservations, commit before spawn. Unique attempt ID prevents reserve-twice on retry. |
| Existing `usage_receipt` / `session_usage_receipt` | Source + measurement scope + receipt ID + metric; precise amount/unit, temporality, coverage and evidence. | Route tables point to these records. Never create a second authoritative token counter. |

**Crash protocol.** Write the project intent first. Reserve in the account DB with the same attempt ID; on restart, reconcile those two idempotent records before any launch. Persist a `launching` state before spawning. If the parent dies between spawn and writing the child identity, mark the attempt uncertain, reconcile with durable child output/session evidence, and hold its reservation. Expiry means *investigate*. A timeout does not prove the provider stopped generating. On an observed terminal result, import receipts once, then reconcile the reservation with a sufficiently fresh provider snapshot. Do not subtract both an observed debit and the same pending hold. Where the meter’s reporting delay or external use makes absorption ambiguous, keep a conservative hold with a visible reason. Limit concurrency to one on an uncalibrated account. A machine-local DB coordinates only launchers sharing that DB; other devices still require headroom and fresh provider readings.

**Process contract.** Launch argv lists with `shell=False`, an explicit worktree cwd, a sanitized provider-specific environment and a qualified native permission profile. Preserve only what that binary requires for its approved subscription login and operation. Check provider overrides, endpoints, profiles and plugins as well as key variables; deleting one environment variable does not establish billing identity. Bound wall time and output, drain stdout/stderr concurrently, cancel the process group on timeout and retain enough structured evidence to reconcile ambiguous completion. Keep raw transcripts out of routine exports. A worker cannot change its own route policy, expand its file scope, or recursively dispatch a swarm. Retry a provider outage only after reconciling the first attempt and checking the latest capacity.

**Record usage through the existing entry.** The example below is a synthetic *one-turn* receipt, appropriate for an offline fixture in a disposable bound task. Re-importing the same evidence should leave the total unchanged. A cumulative session counter needs `epoch`, `sequence` and a known baseline before it is totaled; use the session importer when attribution to one task is unavailable. The upgrade’s `summarize_usage` already handles corrections and included children.

```json
{"source":"codex-fixture","scope":"turn-demo","receipt":"terminal-1","metric":"logical_output_tokens","unit":"tokens","amount":"140","temporality":"delta","overlap":"independent","evidence":"fixtures/turn-demo.json#usage"}
```

```sh
# Available now, on 1fc240d, inside a disposable installed project with task export
python3.12 .simpleide/sx.py task usage export --receipt - < fixture-receipt.json
python3.12 .simpleide/sx.py stats --task export
python3.12 .simpleide/sx.py stats --sessions --import-receipts session-export.json --dry-run
```

For the project schema, inspect the `connect` fast path, v1→v2 explicit migration, `backup_store`, and the upgrade’s optional lineage/session tables before adding columns. Prefer additive project-only tables behind an explicit feature migration; ensure an already-current project takes the new path. Protect catalog and shared-memory roles. Rehearse a v2 database containing closed tasks, a retry, and existing usage receipts. Compare task exports before/after, run `PRAGMA integrity_check`, and restore the backup with the matching runtime in a disposable copy. Changing a receipt’s interpretation requires a parser/metric version. [Recovery procedure](../../../AgentNexus-sx-upgrade/simpleIDE/docs/migrations-and-recovery.md)

## 6. Reduce the work that every model has to do

### Keep the stable prompt short

1. Inspect the **installed** rule block, agent descriptions and skills with `SX doctor --budgets`. The upgrade checks the 2,500-byte rule, 3,072-byte simpleide skill, 400-character descriptions and estimated 1,000-token idle footprint per host. Its default hook time budget is 100 ms. A byte-based budget is a regression guard; collect actual provider tokens separately. A multi-host install times a selected hook host, so run separate disposable host installations to qualify each path.
2. Put long instructions in the on-demand reference. Keep stable system/rule text, tool definitions and ordering unchanged during a session where the host permits. Append the current goal, plan digest, changed paths and latest test error as a small suffix. Rewriting earlier messages, attaching the entire catalog or generating dynamic tool definitions can destroy prefix reuse.
3. Use `SX task checkpoint <slug>` on the upgrade for interruption recovery. Build a compact worker brief from the task artifact, still-open criteria and checkpoint. Include the original request reference, worktree, candidate, ownership, one witness and the requested return fields. Cap **additional context** in the pilot at, for example, 800 estimated tokens for a small handoff. If the required criteria do not fit, send a reference and make the worker open it. Do not silently truncate the requirement. Existing briefs already prescribe a 10–25 line format. [Brief template](../../../AgentNexus-sx-upgrade/simpleIDE/skill/simpleide/references/brief-template.md)
4. On resume or host-supported compaction, test whether the next model-visible input contains the right request/plan reference, current candidate, open obligation and evidence rule. Inject the anchor once only when missing or stale. If a host cannot show model-visible evidence, offer an explicit resume command and record coverage as unknown. One preserved Claude fixture already observed its anchor surviving compaction. [Claude qualification](evidence/live-2026-11-claude/report.md)
5. For a failing tool, return the command, exit status, first actionable error, relevant path and durable log reference. Let the parent request additional lines on demand. For a passing check, a concise result plus artifact reference suffices. Preserve access to the full log for inspection. Count later re-reads and follow-up calls. Repeated trimming can increase cost by triggering another search or invalidating a cache.

**Cache diagnostic before changing any prompts.** For the same host, account, model, effort and tool configuration, capture repeated comparable turns with a shared prefix. Compare first and subsequent calls, distinguishing unknown fields from observed zero, and annotate warm/cold and elapsed time. Confirm the adapter correctly parses the host’s counters against a known fixture. Then vary one thing, such as moving a changing timestamp out of the prefix. Compare logical tokens, cache reads and writes, actual or modeled charge, task acceptance, and turns. The *Token Reduction Is Not Cost Reduction* preprint reports a compression condition with 38.4% fewer delivered tool-output tokens and 6.8% higher billed cost in its setting. Yang and colleagues found that supplying retrieved code up front reduced search while raising costs under a discounted prefix-cache scenario. These findings justify measuring the complete run before adopting compression. [Weinberger and Hozez](https://arxiv.org/abs/2607.12161) · [Yang et al.](https://arxiv.org/abs/2611.22238)

### Add SQLite code lookup only where search misses

**Available now.** `SX mem search` already uses SQLite FTS5 with weighted BM25 across titles, bodies and tags, with a LIKE fallback. `SX mem catalog` narrows by task or tag. `simpleIDE/tools/document_catalog.py` imports Markdown/Word documents as sections with source hashes and preserves originals. Neither is a live index of the current source tree. Start with `rg -n` for identifiers, `rg --files` for paths, and the existing memory commands for prior decisions. A single correctly targeted file read is often optimal. [Source search](../../../AgentNexus-sx-upgrade/simpleIDE/core/sx_runtime.py) · [Document catalog](../tools/document_catalog.py)

**Trigger for building `SX ctx`.** Record queries that required multiple searches, the relevant paths the human reviewer says were missed, and the consequence of the miss. Three repeated, attributable localization failures are a reasonable trigger for an experiment. Use the same pre-change requests to compare the index with grep. LocAgent provides evidence for graph-guided localization on its benchmark; its file-localization result does not establish fewer tokens or better patches in simpleIDE. [LocAgent, ACL 2025](https://aclanthology.org/2025.acl-long.426/)

| Step | Implementation and acceptance test |
|---|---|
| 1. Build an expendable, worktree-specific cache | Put `ctx.db` in an ignored cache directory keyed by canonical checkout path and repo identity. Include the working-tree content hash per file. Two worktrees can share a commit and contain different uncommitted code. Keep derived files out of candidate fingerprints and the shared memory database. Deleting the cache should only require a rebuild. |
| 2. Index bounded facts | Begin with tracked source paths, Python’s built-in `ast` for symbol/signature, qualified name, imports and line ranges; use simple path/text chunks for unsupported languages. Include relevant dirty/untracked source only through an explicit allowlist. Skip ignored/generated/vendor files, binaries, secrets, symlinks escaping the project and huge files. Broaden language support only after recording missed tasks. |
| 3. Maintain correct rows | Suggested schema: `file(id,path UNIQUE,content_hash,language)`, `symbol(id,file_id,qualified_name,kind,start_line,end_line)`, `edge(src_symbol,target_name,kind,confidence)`, `chunk(id,file_id,start_line,end_line,body)`, `chunk_fts` over path, symbol and text. Use foreign keys and a single transaction per replacement. Update FTS rows in the same transaction. Delete old rows on rename, deletion and parser failure; mark parse coverage partial for unsupported syntax. Validate the current content hash before returning a line span. |
| 4. Rank explainably | Match exact identifier or path first. Rank lexical candidates with lower SQLite `bm25()` scores first. Optionally add one-hop import/test neighbors. Avoid adding negative BM25 scores directly to positive graph weights. Merge ranked lists using `sum(weight/(60+rank))` with rank starting at 1. Tie-break on normalized path and start line. Suppress duplicates and repeated chunks from one file. [SQLite FTS5](https://www.sqlite.org/fts5.html) |
| 5. Return pointers first | Proposed `SX ctx find <query> --limit 5` returns path, symbol, lines, hash, why it matched and a short excerpt. `SX ctx open <id> --max-tokens 400` opens the section on demand, validates freshness and reports any truncation. If FTS5 is unavailable, try deterministic exact/lexical lookup. Keep `rg` available on every host. No new always-loaded MCP schema is required. |
| 6. Test whether to retain it | Compare grep-only vs index-assisted on independent tasks with the same model and effort. Score recall@5, first relevant file, tokens to first correct edit, total logical tokens, cache traffic, turns, accepted result and p95 lookup latency. Redact post-fix filenames from requests and index the *pre-fix* tree. Accepted-diff paths are a useful proxy; a necessary read-only dependency or test may never appear in the diff. Label those separately. |

Add co-change history, richer language parsers or embeddings only after a corpus of misses shows which question the first implementation cannot answer. Keep active tasks, candidate-local source and generally reusable lessons in separate scopes. Rank old lessons with evidence, provenance and relevance to the current code. Opening an irrelevant hit should not promote it automatically.

### Put quality checks where a cheaper model can use them

| Failure seen in practice | What the task’s acceptance should require | Negative control |
|---|---|---|
| A test passes against old game settings | Run the actual shipping entry with the same settings and witness. Record candidate, setup, input hash and result. | A witness that passes the old simulation and fails shipping must produce a failed criterion. |
| A visual feature is missing even though game logic passes | Capture or exercise the exact user interaction. The parent or operator judges the visible result on the requested device/viewport. | Remove the connecting line while retaining solver success. The visual criterion must fail. |
| Firmware compiles but a physical display is blank | Record actual board revision, firmware digest, setup, observer and physical observation. A replay can validate the reporting code. | Missing device, old reading and conflicting setup each remain unknown or failed as appropriate. |
| A worker “finished” by changing tests or relaxing the spec | Freeze request/criteria and verification inputs. Run the acceptance witness in an independently controlled checkout against the exact candidate. Keep newly authored developer tests separate from the protected acceptance witness. | A worker rewrites the fixture, changes the verifier, or replaces a user criterion. The changed evidence cannot satisfy the original criterion. |

Use the upgrade’s `task obligation`, `task evidence`, `task verdict` and `task checkpoint` where applicable. Run fast affected checks after an edit; run full relevant acceptance once a candidate is ready and after integration if the candidate changes. Include the diff and failed witness in a review pack. A fresh model reviewer is most valuable on high-impact changes, disputed evidence or a significant residual risk. Track confirmed findings that changed the delivered patch, reviewer tokens and inappropriate rejections. This gives you a way to remove a routine review that never pays for itself.

**Assume, Ask and Oversight from the drafts.** Treat these as interaction preferences layered onto existing native permissions. A separate `interaction` field avoids colliding with simpleIDE’s existing `--mode undecided|checks_required|evidence_only`, which governs acceptance. Start with ordinary reversible assumptions recorded alongside the plan. Ask a short question when two plausible interpretations change the acceptance test, external effects or compatibility. In Oversight, show the proposed scope, spend and evidence before effects that require operator involvement. If an approval cannot be enforced in the selected headless path, keep the step attended. Test a denied action and a real pause on each host before advertising enforcement. The proposal for a universal hook, fixed-size sessions and a new global mode switch is not a prerequisite for routing.

## 7. Prove the main goal against coding without simpleIDE

**Use two comparisons.** In the first, the baseline is how you actually code today: one direct Claude Code or Codex session, your normal model, effort, legitimate tools and working practices, with simpleIDE-specific rules, hooks, roles, memories and injections absent. The candidate starts with the same task and can use the proposed simpleIDE policy, including Hydrogen. This measures whether *using simpleIDE is better*. In the second, hold host, model, effort and prompt constant, then toggle simpleIDE context/retrieval/routing components one at a time. This explains **why** a difference occurred. A parent-only versus delegation-enabled worksheet answers a narrower question than the first comparison.

1. **Before assigning.** Pick nine prospective tasks as the existing pilot proposes, three per size. Include a small work item where staying wins, a testable local bug, an ambiguous feature, and a visible-output case. Freeze task text, starting revision, environment, criteria, holdout witness, allowed tools, independent verdict method and cutoff. Choose thresholds before seeing outcomes. Reserve enough included quota to run both arms and perform verification.
2. **Isolate both arms.** Start from disposable clones or worktrees at the same SHA. Match tool versions, legitimate repo instructions, permitted access, dependency caches and hardware. Give the baseline a profile without locally **or globally** injected simpleIDE assets. Check ancestor instructions and host-global skills. When simpleIDE’s managed block is already tracked, construct baseline and candidate fixture inputs from the same underlying project with that one treatment difference documented. Preserve normal user instructions in both arms. Isolate simpleIDE stores and observations. Do not give one arm the other’s patch, verdict, brief or memory.
3. **Pair and randomize.** Give both arms the same task and deadline. Randomize first arm within each size and balance order across the pilot. Record warm/cold state and provider versions. Avoid simultaneous runs on the same account if before/after quota movement is an endpoint. Interleaved background use means a provider meter delta may be unattributable even when turn tokens are known. Preserve the scheduled assignment if a route declines; count the outcome at cutoff.
4. **Judge observable outputs.** Blind the reviewer to the arm where possible, label candidates X/Y in randomized order, and have them score each criterion against the same frozen oracle. For a tie in pass/fail, predeclare a 0–2 rubric for completeness, correctness on edge cases and maintainability; require examples for each deduction. Record whether they would ship the change and any necessary rework. An assistant-generated summary cannot award its own user verdict.
5. **Count the entire episode.** Include triage, plan, controller, handoff, failed tests, retries, comparison reads, review and parent integration in the treatment totals. Attribute common evaluation-only judging separately and identically to both arms. Include refused, timed-out and abandoned runs in quality denominators. Store provider-reported tokens with a coverage flag per run. Report best/worst plausible sensitivity for missing data when bounded; otherwise mark the token comparison inconclusive.
6. **Read the pilot as a pilot.** Report paired counts (both accepted, baseline only, simpleIDE only, neither), total accepted, logical input/output, window deltas where attributable, credits, latency and operator time. Expand to at least 30 paired tasks across the actual target mix as a first decision batch; size further batches from variance and the smallest worthwhile improvement. Thirty tasks alone cannot establish a small quality gain or a rare regression. Bootstrap **whole task pairs** for token ratios and quality-score differences; use paired binary outcomes for acceptance. Report class-specific uncertainty and all rejected options. Many attempts on one game stage still count as one lineage.
7. **Decide per class.** An example starting target is at least **15% fewer whole-lineage logical tokens per accepted task**, plus a positive blinded quality difference on the primary quality measure you preregistered; require acceptance rate to meet its declared floor and no critical escaped defects. To claim superiority, require the uncertainty intervals to support the declared improvement, or label the result directional. If acceptance is already at ceiling, preregister a more discriminating quality endpoint such as first-pass acceptance, residual defects or blinded rubric *before* the next batch. Token savings at tied quality may justify an optional economy setting, but do not claim the user’s two-part goal was met. A failed class returns to the direct host policy.

Suggested assignment columns, in addition to the existing pilot’s fields:

```text
pair_id, task_class, frozen_request_hash, repo_sha, criteria_hash, arm, order,
profile_digest, policy_digest, provider_cli, model_requested, model_observed,
effort, route_action, handoffs, first_pass, accepted_by_cutoff, verdict_actor,
quality_score, escaped_defects, logical_input, cache_read, cache_write,
logical_output, reasoning_subset, usage_coverage, extra_usd, provider_credits,
quota_before_ref, quota_after_ref, elapsed_s, operator_minutes, evidence_ref
```

**Research that informs the experiment.** Undermind surfaced the controlled Claude Code token-reduction study and Yang et al.’s prefix-cache experiments. Parashar et al. studied routing stateful agents and measured the cost of changing models mid-trajectory. The practical inference is to measure cold handoffs separately and keep a warm-session control. These are research results on specific configurations, not observations of your accounts. Pendar’s initial searches did not confidently resolve the two draft arXiv citations; it ran out of credits before the DOI recheck. Both author records were independently confirmed directly on arXiv. [Token Reduction Is Not Cost Reduction](https://arxiv.org/abs/2607.12161) · [Context Has a Price](https://arxiv.org/abs/2611.22238) · [Whose turn is it?](https://arxiv.org/abs/2610.19292)

## 8. Implement in independently reversible patches

| Patch | Exact deliverable | Completion test |
|---|---|---|
| **1. Usage and outcome coverage** | Add adapter-normalization fixtures and an export view for one assigned task. Reuse `record_usage`, session imports, obligations and verdicts. Expose caller, observed model, coverage, retries, user verdict and unknowns. Capture a direct-host control using the same measurement convention. | Duplicate cumulative receipt, included child, independent child, missing child and explicit zero all produce the expected totals and coverage. One accepted and one failed assignment are readable without a transcript. |
| **2. Read-only provider inventory and quotas** | Implement `quota refresh/import/status`. Start with Codex RPC, Claude status-line/manual import and Antigravity manual quota/credits plus plain-text model discovery. Persist source and age. Include spend-path identity. | Feed both fixtures and an installed metadata probe. Simulate stale, absent, not-applicable, reset, weekly exhausted, unknown overage, API-key billing, empty Google catalog and malformed provider JSON. No model is invoked. |
| **3. Pure lookup and shadow routing** | Add policy JSON, resolver, eligibility reasons, deterministic `route explain` and a route export. Add a short Claude/Codex skill instruction to call it once per work boundary. Default to shadow. | Identical inputs yield identical choices. A tiny warm fix stays; an eligible bounded cold job can select Hydrogen; an ambiguous migration selects a qualified strong option; no eligible pool yields a visible reason. Shadow mode launches zero workers. |
| **4. One actual handoff** | Implement `route run` with shared reservations for a single qualified Hydrogen selector. Start read-only, then qualify one bounded write in an isolated worktree. Use the existing worktree and check paths. Add Claude and Codex child adapters through the same contract after the first works. | Drive a disposable task from Claude and from Codex; capture a child handle, attributable usage or explicit unknown, candidate evidence, parent integration and terminal state. A denied permission, timeout, quota exhaustion or uncertain launch produces a truthful recoverable state. |
| **5. Reduce context under measurement** | Make direct work eligible on MEDIUM, compact successful tools/briefs, verify resume anchor, and add `ctx` only on demonstrated misses. Keep each change individually selectable. | Installed rule/hook budgets hold. Show same-model paired results and whether extra tool calls or cache misses offset the nominal savings. A removed criterion or stale indexed line fails the regression. |
| **6. Promote specific rows** | Use the paired experiment to enable automatic routing only for qualified host/model/effort/task-class combinations. Attach decision date, sample size, coverage and uncertainty. Refresh after a material provider change. | An operator can reproduce the result from the frozen policy and run records, turn one row off, or set all routes to `shadow` or `off` without losing task history. |

### First implementation session

Start with **Patch 1** on the clean branch. Open `test_session_usage.py`, `test_delivery_ledger.py`, `record_usage`, `summarize_usage`, `task_status` and `stats_cmd`. Create a fixture for one parent turn plus a child whose output is already included and a second fixture with the child missing. Assert the expected total for the first and incomplete coverage for the second. Exercise the installed `SX stats` path. Add only the missing view/coverage semantics needed to make those tests pass. Finish with a sample report showing which tokens can be attributed and who accepted the deliverable. This patch gives the later router trustworthy training and evaluation data even if no cross-host dispatch ships.

Example prompts for the **subsequent operator-driven pilot**, once Patch 4 is available:

> In Claude Code, use simpleIDE to fix the failing CSV quoting case. The candidate must preserve column order and pass the saved quoted-comma and embedded-newline witnesses. Use included allowances only. Before dispatch, show the cheapest eligible route and its complete expected work, including your review. Keep the change yourself if handing it off costs more.

> In Codex, use the same policy for a persisted SQLite schema change. Capture the old-store fixture, identify the rollback condition and keep the verifier outside the worker’s ownership. A Hydrogen worker may locate callers or draft a fixture. Choose the implementation and review model from the verified task-class rows.

### Qualification and rollback

* **Unit fixtures.** Reject stale/wrong-account snapshots, unavailable models, missing effort, contradictory output limits and a plan exposing only a weekly meter mislabeled as five-hour. At a limit boundary, a job that fits exactly should yield the policy’s declared inclusive result. Verify required reserves remain after the worker **and** parent finish.
* **Fault injection.** Run two concurrent parents against one account and just enough headroom for one worker. Admit one. Deliver a duplicated terminal event and an out-of-order start, then interrupt between reservation and spawn and after spawn but before persistence. Confirm no duplicate launch or release and that unresolved attempts remain visible.
* **Installed behavior.** Test local and global disposable installs, a project with spaces, partial host uninstall, user-edited policy preservation, missing adapter, second session recovery, and a completely offline host. A new module must be present beside the installed runtime on all supported paths. Measure each hook-enabled host separately.
* **Existing suite.** The clean upgrade revision passed **169 tests** under Python 3.12 during preparation of this guide. A fresh three-host install also passed `doctor --budgets`, with estimated idle footprints of 840 tokens for Claude, 874 for Codex, and 903 for Antigravity. These figures describe sized installation assets. The charged prefix is measured separately. Those results cover the existing baseline. Run the full suite again on the candidate and through the repository’s CI matrix (Ubuntu 3.11/3.12, macOS 3.10). Keep live provider qualification separate from mock/regression results. [CI workflow](../../.github/workflows/agentnexus.yml)
* **Release.** Start with one operator, one account profile per host and one bounded task class. Let `route_mode=shadow` emit decisions and observed outcomes without spending on comparison workers. Enable attended launches, then automatic launches only for classes that pass the promotion gate. A material CLI, schema, plan or model change downgrades the affected row to shadow until requalified.
* **Rollback.** Disable new launches, let observed children finish or explicitly reconcile interruption, and keep receipts. Use direct host work while reviewing quota and usage state. Revert the installer-managed code using the tested manifest/backup procedure. If a database migration must be rolled back, quiesce writers, export newer evidence and restore a consistent snapshot and matching runtime together. Leave the other worktree and historical evidence intact.

The release decision is simple to read from one row per task class: **how many independent tasks you tried, how many you would ship, how many total tokens they consumed, how much paid or scarce capacity they used, and how those numbers compare with opening Claude Code or Codex directly**. Keep only the routing and context steps that earn their place on that comparison.
