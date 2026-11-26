# Implementation Guide: Mark 2 Compact Controller Slice & Prerequisite Fixes

> **Workspace:** `/Users/shurley/Documents/AgentNexus/mark2test`  
> **Status:** Specification and implementation guide only. Zero code edits performed in this session.  
> **Goal:** Resolve remaining architectural gaps (R06 omissions, R07 request admission, Gap 1 weak verification/auto-alignment) and deliver a robust, non-duplicative `mark2 run` / `mark2 continue` compact daily workflow.

---

## 1. Architectural Overview & Dependency Map

The Mark 2 compact daily coding workflow provides a single entry point for small (`XS`/`S`), low-uncertainty tasks with zero unnecessary orchestration overhead, while enforcing strict safety invariants:
- **No duplicate engines:** Reuses existing `Store`, `Authority`, `VerificationRunner`, `orchestration.run_serial`, and `acceptance._accept`.
- **Proportional routing:** Single implementer for routine fixes; mandatory independent review for high-risk changes (auth, concurrency, security, schema migrations).
- **Substantiated acceptance:** Real runtime observations and separately authored intent alignment, preventing weak compilation or exit-code checks from fabricating false completion.

```mermaid
flowchart TD
    UserReq["User Request / Repo"] --> ControllerRun["mark2 run / controller.run"]
    ControllerRun --> RiskCheck{"Risk Floor Check<br/>(detect_risk)"}
    RiskCheck -->|High Risk| HighRoute["Enforce Risk: high<br/>Require Reviewer"]
    RiskCheck -->|Low Risk| LowRoute["Risk: low<br/>Direct Compact"]
    
    LowRoute --> VerifyInput{"Explicit Verification<br/>Provided?"}
    HighRoute --> VerifyInput
    
    VerifyInput -->|No / Smoke Only| NeedsVerify["Return NEEDS_VERIFICATION<br/>(Preserve Task State: READY)"]
    VerifyInput -->|Valid Oracles| CompactPlan["Generate Compact Plan<br/>(make_compact_plan)"]
    
    CompactPlan --> Auth["Authorize Plan<br/>(Authority)"]
    Auth --> WireAdmission{"R07 Wire Envelope<br/>Preflight"}
    WireAdmission -->|Oversized| RejectOver["Reject 0 Invocations<br/>OVERSIZED_PROMPT"]
    WireAdmission -->|Fits Limits| Dispatch["Dispatch Implementer<br/>(R06 Semantic Context)"]
    
    Dispatch --> ChecksRun["Execute Verification<br/>(VerificationRunner)"]
    ChecksRun --> ReviewGate{"Review Required?"}
    ReviewGate -->|Yes| CodeReview["Dispatch Reviewer<br/>(Preserve Diff + Decisions)"]
    ReviewGate -->|No| AlignmentGate["Evaluate Alignment v2"]
    CodeReview --> AlignmentGate
    
    AlignmentGate -->|Substantiated Pass| Accept["Mark Task ACCEPTED"]
    AlignmentGate -->|Blocked / Pending| WaitAlign["Return AWAITING_ALIGNMENT"]
```

---

## 2. Issue 1: R06 Semantic Prompt Omissions & Frozen Decision Resolution

### 2.1 Root Cause Analysis
In `mark2test/src/mark2/prompt_rendering.py`:
1. **Decision Omissions (`render_semantic_context`):** When constructing `frozen_decision`, the code only captures `decision_ref`, `invariants`, and `allowed_local_choices`. It completely omits the chosen option (`choice`) and its rationale (`rationale`).
2. **Reviewer Deduplication Blind Spot (`deduplicate_model_input`):** Reviewer deduplication removes the original top-level `frozen_decision` from `input` (`clean_input.pop("frozen_decision", None)`), expecting the reviewer to read it from `rendered_context`. Because `rendered_context` omitted `choice` and `rationale`, the reviewer has zero access to the actual design choice.
3. **Exclusions Stripped Silently:** `deduplicate_model_input` strips `exclusions` from both top-level and nested `protected` dictionaries, but `exclusions` is never captured in `render_semantic_context`. As a result, explicit negative task boundaries vanish from the prompt envelope.
4. **Silent Error Swallowing on Essential Decisions:** If a plan contains `decision_ref` but the decision artifact is corrupt or missing, `render_semantic_context` wraps the resolution in a `try...except Exception: pass` block and defaults to empty invariants instead of halting preflight.

### 2.2 Exact Fix Specification

#### File: `src/mark2/resources/schemas/rendered-context.v1.json`
Update the `frozen_decision` property to explicitly allow `choice` and `rationale`, and add `exclusions` to the root properties and `component_hashes`:
```json
"exclusions": {
  "type": "array",
  "items": { "type": "string", "maxLength": 4000 }
},
"frozen_decision": {
  "type": ["object", "null"],
  "properties": {
    "decision_ref": { "type": ["string", "null"] },
    "choice": { "type": ["string", "null"] },
    "rationale": { "type": ["string", "null"] },
    "invariants": { "type": "array", "items": { "type": "string" } },
    "allowed_local_choices": { "type": "array", "items": { "type": "string" } }
  },
  "additionalProperties": true
}
```
Add `"exclusions"` to `required` array and `component_hashes` schema.

#### File: `src/mark2/prompt_rendering.py`
1. **Preserve Decision Choice & Rationale in `render_semantic_context`:**
   ```python
   if plan and "decision_ref" in plan:
       if store:
           from .decisions import frozen_decision as get_frozen_decision
           # Do NOT swallow exceptions silently for essential decisions
           try:
               decision = get_frozen_decision(store, plan)
           except Exception as err:
               raise Mark2Error("INVALID_FROZEN_DECISION", f"Failed resolving essential frozen decision: {err}")
       if decision:
           frozen_decision = {
               "decision_ref": plan.get("decision_ref"),
               "choice": decision.get("choice"),
               "rationale": decision.get("rationale"),
               "invariants": sorted(decision.get("invariants", [])),
               "allowed_local_choices": sorted(decision.get("allowed_local_choices", [])),
           }
   ```
2. **Extract and Render Canonical Exclusions:**
   Extract exclusions from `body.get("exclusions")` or `input_packet.get("exclusions")` or `input_packet["protected"].get("exclusions")`. Ensure `exclusions` is included in the rendered context and its hash is bound:
   ```python
   component_hashes["exclusions"] = digest(sorted(exclusions))
   ```
3. **Verify Projections:**
   Run `python scripts/check_projections.py` and update manifests so runtime resource hashes match.

---

## 3. Issue 2: R07 Exact Wire Envelope Admission & Preflight Sizing

### 3.1 Root Cause Analysis
- Currently, token budgeting relies on `context_tokens` heuristic estimators.
- Wire payloads include provider-specific JSON wrappers, role prompt templates, tools schemas, tool call receipts, and output buffer reservations.
- If a request marginally exceeds token or context limits, it is sent to the provider and fails with an API error or is truncated mid-flight.

### 3.2 Exact Fix Specification

#### File: `src/mark2/providers/base.py`
Add the abstract wire envelope calculation contract:
```python
class WireEnvelopeMeasurement:
    def __init__(self, prompt_bytes: int, transport_bytes: int, estimated_input_tokens: int, output_reserve: int, total_budget: int):
        self.prompt_bytes = prompt_bytes
        self.transport_bytes = transport_bytes
        self.estimated_input_tokens = estimated_input_tokens
        self.output_reserve = output_reserve
        self.total_budget = total_budget

    @property
    def is_oversized(self) -> bool:
        return (self.estimated_input_tokens + self.output_reserve) > self.total_budget
```

#### File: `src/mark2/providers/codex_subscription.py`
Implement `calculate_wire_envelope(request: Invocation) -> WireEnvelopeMeasurement`:
1. Serialize the exact payload using `serialize_codex_prompt(request)`.
2. Compute UTF-8 byte lengths of role instructions, tools schemas, serialized input packet, and receipts.
3. Compute exact token estimates using the provider tokenizer/estimator.
4. Add the requested `max_output_tokens` reserve.
5. In `CodexSubscriptionProvider.invoke()`, call `calculate_wire_envelope` before any network or local CLI process launch. If `measurement.is_oversized`, immediately raise `Mark2Error("OVERSIZED_PROMPT", ...)` with component diagnostic byte counts. Provider invocation count must be **0**.

#### Reviewer Growth Forecasting
Before dispatching the first worker, estimate the final reviewer request size:
$$\text{Estimated Reviewer Size} = \text{Base Prompt} + \text{Planned Writes Blast Radius} \times 1.5 + \text{Receipt Overhead}$$
Label this calculation explicitly as an estimate (`forecast_only=True`). Perform exact wire envelope admission when the actual review packet is compiled.

---

## 4. Issue 3: Gap 1 — False Acceptance, Weak Oracles & Intent Alignment

### 4.1 Root Cause Analysis
1. **Trivial Default Checks:** In `controller.py:80–108`, `make_compact_plan` synthesizes default checks using `py_compile` or `print('OK')` with only `stderr_absent` ("Traceback"). A worker modifying a file with completely invalid logic still passes this check, yielding false acceptance.
2. **Manufactured Alignment:** `controller.py:249–269` generates a synthetic `alignment/v1` record with `verdict: "PASS"` when `auto_align=True`, effectively self-certifying without human or independent verification.
3. **Simulation Conflation:** `controller.py:325–342` treats `SIMULATED` and `ACCEPTED` identically, setting `completion_state.accepted = True` even when execution was completely mocked.

### 4.2 Exact Fix Specification

#### File: `src/mark2/verification.py`
Implement bounded command and evidence classification:
1. `command_kind(argv: list[str]) -> str`:
   - Match Python basenames (`python3`, `python3.11`, etc.).
   - Allow only `-B`, `-I`, `-s`, `-S`, `-E`, `-u` flags before `-m`.
   - `-m py_compile` / `-m compileall` $\rightarrow$ `"syntax"`.
   - `-m pytest` / `-m unittest` or executable `pytest` $\rightarrow$ `"tests"`.
   - Everything else $\rightarrow$ `"other"`.
2. `qualifying_observation_indexes(check: dict) -> list[int]`:
   - If `command_kind(check["argv"]) == "syntax"`, return `[]` (syntax checks never qualify as criterion evidence).
   - Only `file_equals`, `file_sha256`, `file_absent`, or `test_count_min` (for recognized test runners) qualify.
   - `stdout_contains`, `stderr_absent`, and exit code 0 alone **never** qualify.
3. Add `file_sha256` observation handler in `observe()`:
   Compare file SHA-256 against expected `sha256:...` digest.

#### File: `src/mark2/resources/schemas/compact-verification.v1.json`
Create a dedicated schema for user-supplied verification bundles:
```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "schema": { "const": "compact-verification/v1" },
    "checks": { "type": "array", "minItems": 1 },
    "methods": { "type": "array", "minItems": 1 }
  },
  "required": ["schema", "checks", "methods"],
  "additionalProperties": false
}
```

#### File: `src/mark2/alignment.py` & `src/mark2/resources/schemas/alignment.v2.json`
1. Define `alignment/v2` schema:
   - Requires `packet_ref`, `original_request_hash`, `steering_version`, `verdict` (`PASS` | `PARTIAL` | `BLOCKED`).
   - Requires `criterion_results` mapping each criterion to passed qualifying observation indexes and substantive rationale.
2. Replace `create_alignment` in `controller.py`:
   - Deprecate automatic PASS.
   - If `--auto-align` is passed, generate a draft `alignment/v2` with `verdict: "BLOCKED"` and actionable inspection instructions, rather than marking it accepted.
3. In `_format_result`:
   - Return `completion_state.accepted = True` **only** if status is `ACCEPTED`.
   - Expose `completion_state.simulated = True` separately if status is `SIMULATED`.

---

## 5. Issue 4: Compact Controller (`run` and `continue`) Public Entry Points

### 5.1 Architecture & State Machine

```mermaid
stateDiagram-v2
    [*] --> Intake
    Intake --> NeedsVerification: Missing / Smoke Only Oracles
    Intake --> Ready: Valid Qualifying Oracles
    
    NeedsVerification --> [*]: Preserves Task ID (Exit early)
    
    Ready --> Authorizing
    Authorizing --> Executing: Single Implementer (XS/S)
    
    Executing --> Interrupted: Signal / Quota Wait / Timeout
    Interrupted --> Executing: mark2 continue (No dup writes)
    
    Executing --> Verification
    Verification --> CodeReview: High-Risk / Review Policy
    Verification --> AwaitingAlignment: Low-Risk / Checks Passed
    CodeReview --> AwaitingAlignment: Review Passed
    
    AwaitingAlignment --> Accepted: Alignment v2 Provided
    Accepted --> [*]
```

### 5.2 Required Implementation Details in `src/mark2/controller.py`

1. **`detect_risk(objective, criteria, paths)` Floor:**
   - Scan for risk keywords (`auth`, `password`, `token`, `secret`, `permission`, `migration`, `lock`, `concurrency`, `financial`, `billing`).
   - If detected, enforce `risk = "high"` regardless of whether the change is a single-line or single-file change.
   - Ensure high-risk tasks mandate independent review (`code_reviewer`).

2. **Public `run()` Contract:**
   ```python
   def run(
       project_dir: str | Path,
       request: str,
       *,
       paths: list[str] | None = None,
       verification: dict | Path | None = None,
       risk: str | None = None,
       provider: str = "codex_subscription",
       resume_policy: str = "durable",
   ) -> dict:
   ```
   - Validates intake and initializes task in `Store`.
   - If `verification` is omitted or does not provide qualifying criterion observations, immediately set stage to `NEEDS_VERIFICATION`, return task details, and halt before any authorization or inference.
   - If verified, build compact plan, authorize, run serial execution, run verification, invoke reviewer if high-risk, and return final execution bundle.

3. **Public `continue_task()` Contract:**
   ```python
   def continue_task(
       project_dir: str | Path,
       task_id: str,
       *,
       alignment: dict | None = None,
   ) -> dict:
   ```
   - Reads persisted task record directly from `Store` using `task_id`.
   - Re-attaches to existing work items; skips any work items already recorded as `COMPLETED`.
   - Never re-executes idempotent tool calls or duplicates file writes.
   - If task was stopped at `AWAITING_ALIGNMENT` and a valid `alignment/v2` record is provided, executes `accept()` and transitions task to `ACCEPTED`.

4. **Public Output Bundle:**
   Every controller response must return:
   ```python
   {
       "task_id": task_id,
       "stage": current_stage,
       "status": task_status,
       "diff": compute_task_diff(store, task_id),
       "checks": checks_summary,
       "completion_state": {
           "accepted": is_accepted,
           "simulated": is_simulated,
           "live_provider_certified": is_certified
       },
       "usage": {
           "known": aggregate_known_usage(store, task_id),
           "missing_components": list_unobserved_token_sources()
       },
       "next_action": actionable_next_step_guidance
   }
   ```

---

## 6. Offline Demonstration Test Suite (6 Scenarios)

The test suite must be implemented in `mark2test/tests/test_compact_controller_slice.py` using synthetic/mock providers and offline disposable repositories:

| Scenario | Objective | Key Assertions |
|---|---|---|
| **1. Small Source Fix** | Single-file mechanical fix (e.g. string update in `version.py`). | - Call trace: Exactly 1 implementer call, 0 planner calls, 0 reviewer calls.<br/>- Diffs match expected fix.<br/>- Verification passes. |
| **2. Behavior Bug & Regression** | Bug fix accompanied by a pytest case that previously failed. | - Baseline check fails on unmodified code.<br/>- Implementer modifies logic.<br/>- Verification runner executes pytest and observes passing test count. |
| **3. Small Two-File Change** | Coordinated change across two files (e.g. caller + callee). | - Plan allocates owned files across serial work items.<br/>- Each work item updates its assigned file.<br/>- Combined verification passes. |
| **4. Small High-Risk Change** | Single-line fix in an auth/token validation function. | - `detect_risk` forces `risk: high`.<br/>- Plan mandates `code_reviewer`.<br/>- Call trace contains independent reviewer dispatch; cheap path rejected. |
| **5. Interrupted Task Resumption** | Simulation interrupted after implementer completes before verification/closeout. | - Resume with `continue_task(task_id)`.<br/>- Zero duplicate implementer provider calls.<br/>- Resumes verification and reaches `AWAITING_ALIGNMENT`. |
| **6. Oversized Request Rejection** | Input context intentionally exceeding provider wire envelope limits. | - Preflight wire envelope calculation fails.<br/>- Raises `OVERSIZED_PROMPT` with component byte counts.<br/>- **0** provider invocations executed. |

---

## 7. Change Group Sequence & Review Gates

When ready to implement this slice, proceed in the following strict reviewable change groups:

1. **Change Group 1: R06 Semantic Context Completion**
   - Update `rendered-context.v1.json` schema and manifest.
   - Fix `prompt_rendering.py` (`frozen_decision` choice/rationale, `exclusions`).
   - Add failing regression tests in `test_prompt_rendering.py` and verify fix.
2. **Change Group 2: R07 Wire Envelope Sizing & Admission**
   - Implement `calculate_wire_envelope` on `CodexSubscriptionProvider`.
   - Add admission checks in `dispatch.py` and `review.py`.
   - Add negative tests in `tests/test_context_admission.py`.
3. **Change Group 3: Gap 1 Verification & Alignment v2 Hardening**
   - Update `verification.py` command/observation classifiers.
   - Implement `schemas/compact-verification.v1.json` and `alignment/v2`.
   - Refactor `acceptance.py` to require valid qualifying criterion evidence.
4. **Change Group 4: Compact Controller & Public Entry Points**
   - Implement `run()` and `continue_task()` in `src/mark2/controller.py`.
   - Expose CLI commands `mark2 run` and `mark2 continue`.
   - Wire risk floor detection and interruption recovery.
5. **Change Group 5: End-to-End Synthetic Demonstration Suite**
   - Implement the 6 required offline test fixtures.
   - Assert call traces to guarantee zero unnecessary specialist fan-out.
   - Verify full test suite passes with zero live inference.

---

## 8. Next Bounded Extension: Medium/Large Tasks & Route Evaluation

Following completion of the compact controller:
1. **Milestones & Dependency DAG:** Extend `controller.py` to parse multi-stage milestone DAGs with explicit file ownership boundaries, preventing conflicting parallel file writes.
2. **Targeted Read-Only Investigators:** Support spawning read-only investigator agents only for named factual blockers (`critical_unknowns`), returning structured evidence packets rather than open-ended conversations.
3. **Paired Route Cost Evaluation:** Create an automated evaluation harness comparing the compact direct route against decomposed/specialist routes on standardized benchmark tasks, tracking total tokens, latency, and verification reliability.
