"""Frozen design, acyclic coherent tasks, exact checks, and criterion coverage."""
from __future__ import annotations

import re

from .contracts import plan_hash, validate
from .errors import require
from .resources import resource_hash
from .project import EXCLUDED
from .util import relative
from .verification import qualifying_observation_indexes


def validate_plan(plan):
    validate(plan)
    require(plan["schema"] in {"change-plan/v2","change-plan/v3"},"CONTRACT_VERSION","Unsupported exact plan version")
    require(plan["resource_hash"] == resource_hash(), "RESOURCE_STALE", "Plan uses another resource version")
    require(not plan["unresolved_decisions"], "DESIGN_UNRESOLVED", "Resolve consequential design decisions before execution")
    require(plan["scope"] and plan["criteria"] and plan["tasks"], "PLAN_EMPTY", "Change plan needs scope, criteria, and work")
    for path in plan["scope"]:
        relative(path)
        require(path.split("/")[0] not in {".git", ".mark2"}, "PROTECTED_PATH", "Plan cannot own runtime/Git state")
        require(not any(part in EXCLUDED for part in path.split("/")), "SNAPSHOT_SCOPE", "Owned paths must be included by the snapshot policy")
    require(set(plan["required_writes"]) <= set(plan["scope"]), "PLAN_SCOPE", "Required writes exceed approved scope")
    tasks = {task["id"]: task for task in plan["tasks"]}
    checks = {item["id"]: item for item in plan["checks"]}
    criteria = {item["id"]: item for item in plan["criteria"]}
    methods = {item["id"]: item for item in plan["methods"]}
    for label, items, mapping in (("tasks", plan["tasks"], tasks), ("checks", plan["checks"], checks),
                                  ("criteria", plan["criteria"], criteria), ("methods", plan["methods"], methods)):
        require(len(items) == len(mapping), "PLAN_DUPLICATE", "Duplicate " + label + " identity")
    require(set(criteria) == {m["criterion_id"] for m in methods.values()}, "CRITERION_COVERAGE", "Every criterion needs an approved applicable method")
    for method in methods.values():
        require(method["snapshot_ref"] == plan["base_snapshot"] and not method["result_receipt_refs"], "METHOD_STALE", "Planning methods bind the base snapshot; results are separate immutable receipts")
        require(set(method["required_inputs"]) <= set(plan["scope"]) | {p for c in checks.values() for p in c["required_inputs"]}, "METHOD_INPUT", "Method input is not included by any check")
    require(set(methods) == {ref for c in checks.values() for ref in c["method_refs"]}, "METHOD_COVERAGE", "Checks must cover all and only approved methods")
    if plan["required_writes"]:
        covered = {methods[mid]["criterion_id"] for c in checks.values()
                   if qualifying_observation_indexes(c) for mid in c["method_refs"]}
        require(covered == set(criteria), "VERIFICATION_REQUIRED",
                "Each criterion needs observable verification",
                missing_criteria=sorted(set(criteria) - covered))
    for check in checks.values():
        require(check["argv"][0] and all("\x00" not in argument for argument in check["argv"]), "COMMAND_INVALID", "Executable must be nonempty and arguments cannot contain NUL")
        require(check["method_refs"] and check["expectations"], "METHOD_APPLICABILITY", "Every check needs method bindings and observable expectations")
        if check["cwd"] != ".":
            relative(check["cwd"])
        for path in check["required_inputs"]:
            relative(path)
        for expectation in check["expectations"]:
            if expectation["kind"] in {"file_equals", "file_sha256", "file_absent"}:
                require(expectation["path"] is not None, "EXPECTATION_INVALID", "File expectation requires a path")
                relative(expectation["path"])
            else:
                require(expectation["path"] is None, "EXPECTATION_INVALID", "Stream/test expectation must not name a file")
            if expectation["kind"] in {"file_equals", "file_sha256"}:
                require(expectation["path"] in check["required_inputs"], "METHOD_INPUT", "Check omits required input for file observation")
            if expectation["kind"] == "file_absent":
                require(expectation["path"] in plan["scope"], "PLAN_SCOPE", "File absent expectation path must be in plan scope")
                require(expectation["path"] not in check["required_inputs"], "METHOD_INPUT", "File absent expectation must not be in required inputs")
            if expectation["kind"] == "file_sha256":
                require(bool(re.fullmatch(r"sha256:[a-f0-9]{64}", expectation["value"])), "EXPECTATION_INVALID", "File sha256 expectation must be lowercase sha256 hex digest")
            if expectation["kind"] == "test_count_min":
                require(expectation["value"].isdigit() and 0 < int(expectation["value"]) <= 1000000, "EXPECTATION_INVALID", "Test count must be a positive integer")
        for ref in check["method_refs"]:
            require(set(methods[ref]["required_inputs"]) <= set(check["required_inputs"]), "METHOD_INPUT", "Check omits a method's required input")
        require(check["environment"]["kind"] != "docker" or (check["environment"]["image"] and "@sha256:" in check["environment"]["image"]), "IMAGE_PIN", "Docker verification requires a digest-pinned image")
        require(check["environment"]["kind"] != "local" or check["environment"]["image"] is None, "IMAGE_PIN", "Local checks must not claim a container image")
    owners = {}
    for task in tasks.values():
        require(task["ownership"] and set(task["ownership"]) <= set(plan["scope"]), "PLAN_SCOPE", "Task ownership is empty or exceeds scope")
        require(set(task["dependencies"]) <= set(tasks) and task["id"] not in task["dependencies"], "PLAN_DEPENDENCY", "Unknown or self dependency")
        require(set(task["checks"]) <= set(checks), "PLAN_CHECK", "Task names an unknown check")
        for path in task["ownership"]:
            require(path not in owners, "OWNERSHIP_CONFLICT", "One task owner per path; combine or replan shared-file work")
            if task["role"] == "test_author":
                require("test" in path.lower(), "ROLE_SCOPE", "Test author ownership must be test paths")
            if task["role"] == "documenter":
                require(path.endswith((".md", ".rst", ".txt")), "ROLE_SCOPE", "Documenter ownership must be technical documentation")
            owners[path] = task["id"]
    require(set(owners) == set(plan["scope"]), "PLAN_SCOPE", "Every scoped path needs an owner")
    ordered, pending = [], set(tasks)
    while pending:
        ready = sorted(t for t in pending if set(tasks[t]["dependencies"]) <= set(ordered))
        require(ready, "PLAN_CYCLE", "Task dependency graph has a cycle")
        ordered.extend(ready)
        pending.difference_update(ready)
    return {"plan_hash": plan_hash(plan), "order": ordered, "required_independent_review": plan["risk"] == "high" or plan["size"] in {"M", "L", "XL"}}


def review_required(plan, body=None):
    if body and body.get("candidate_evaluation_ref"):
        return True
    return plan.get("risk") == "high" or plan.get("size") in {"M", "L", "XL"}


def validate_probe(probe):
    from .probes import validate_probe as validate_experiment
    return validate_experiment(probe)


def granularity_advice(plan):
    """Suggest reviewable same-role chains; topology does not prove semantic coherence."""
    validation=validate_plan(plan)
    tasks={item['id']:item for item in plan['tasks']}
    children={key:[] for key in tasks}
    for item in tasks.values():
        for parent in item['dependencies']:children[parent].append(item['id'])
    edges={}
    for key,item in tasks.items():
        if item['checks'] or len(children[key])!=1 or len(item['dependencies'])>1:continue
        target=tasks[children[key][0]]
        if target['role']==item['role'] and target['dependencies']==[key] and len(children[target['id']])<=1:
            edges[key]=target['id']
    roots=[key for key in validation['order'] if key in edges and key not in edges.values()]
    proposals=[]
    for root in roots:
        chain=[root]
        while chain[-1] in edges:chain.append(edges[chain[-1]])
        proposals.append({'work_items':chain,'role':tasks[root]['role'],'ownership':[path for key in chain for path in tasks[key]['ownership']],
                          'handoffs_current':len(chain),'handoffs_if_combined':1,'expected_savings_seconds':None,
                          'reason':'Same-role linear ownership with no intermediate assigned check; review whether one coherent assignment suffices',
                          'authority':'Advisory only; semantic coherence and any replacement plan require review and a fresh exact authorization'})
    return {'plan_hash':validation['plan_hash'],'candidates':proposals,'measured_overhead':None,'automatic_ownership_change':False}


def coalesce_proposal(plan,work_items):
    """Return a new unsubmitted plan; never mutate approved runtime ownership."""
    import copy
    report=granularity_advice(plan)
    require(any(candidate['work_items']==work_items for candidate in report['candidates']),'GRANULARITY_BOUNDARY','Combine only a reviewed linear candidate without crossing check/role boundaries')
    proposal=copy.deepcopy(plan);head=work_items[0];selected=set(work_items)
    rows={item['id']:item for item in proposal['tasks']}
    combined={**rows[head],'objective':'; '.join(rows[key]['objective'] for key in work_items),
              'ownership':[path for key in work_items for path in rows[key]['ownership']],
              'checks':list(dict.fromkeys(check for key in work_items for check in rows[key]['checks']))}
    remaining=[]
    for item in proposal['tasks']:
        if item['id'] in selected:
            if item['id']==head:remaining.append(combined)
            continue
        item['dependencies']=list(dict.fromkeys(head if parent in selected else parent for parent in item['dependencies']))
        remaining.append(item)
    proposal['tasks']=remaining
    validation=validate_plan(proposal)
    return {'proposal':proposal,'original_plan_hash':report['plan_hash'],'proposed_plan_hash':validation['plan_hash'],
            'authority':'Unsubmitted proposal. Review semantic coherence and preserved work before a new exact plan authorization; existing authority is unchanged'}
