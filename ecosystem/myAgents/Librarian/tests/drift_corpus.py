"""Pure zero-dependency 100-case labelled claim-drift corpus generator for N10."""

from __future__ import annotations

from typing import Any, Callable

STALE_CATEGORIES = (
    "value_change_in_span",
    "unit_change_in_span",
    "date_change_in_span",
    "deleted_support_line",
    "contradiction_in_span",
)

NON_STALE_CATEGORIES = (
    "whitespace_outside_span",
    "unrelated_edit_outside_span",
    "locked_note_unchanged",
)

REQUIRED_CATEGORIES = STALE_CATEGORIES + NON_STALE_CATEGORIES

_VALUE_CHANGES = (
    ("Revenue", "12.4 million", "14.1 million", "Q2 revenue was 12.4 million."),
    ("Latency p95", "180", "245", "API p95 latency was 180 ms."),
    ("Active seats", "420", "395", "Active seats stood at 420."),
    ("Error rate", "0.4%", "1.2%", "Observed error rate was 0.4%."),
    ("Batch size", "64", "128", "Default batch size was 64."),
    ("Retry limit", "3", "5", "Worker retry limit was 3."),
    ("Cache hit ratio", "91.5%", "84.0%", "Cache hit ratio averaged 91.5%."),
    ("Headcount", "28", "31", "Core engineering headcount was 28."),
    ("Budget cap", "$50,000", "$62,500", "Quarterly budget cap was $50,000."),
    ("Throughput", "1,200", "950", "Peak throughput reached 1,200 req/s."),
)

_UNIT_CHANGES = (
    ("Timeout", "30 seconds", "30 minutes", "Request timeout was set to 30 seconds."),
    ("Disk quota", "500 GB", "500 MB", "Tenant disk quota was 500 GB."),
    ("Payload limit", "10 MB", "10 KB", "Max payload limit was 10 MB."),
    ("Distance", "5 km", "5 miles", "Site separation was 5 km."),
    ("Temperature", "20 C", "20 F", "Operating temperature was 20 C."),
    ("Weight", "12 kg", "12 lb", "Unit weight was 12 kg."),
    ("Sampling rate", "100 Hz", "100 kHz", "Sensor sampling rate was 100 Hz."),
    ("Bandwidth", "1 Gbps", "1 Mbps", "Uplink bandwidth was 1 Gbps."),
    ("Retention", "90 days", "90 hours", "Log retention was 90 days."),
    ("Voltage", "5 V", "5 mV", "Supply voltage was 5 V."),
)

_DATE_CHANGES = (
    ("Launch date", "2026-03-15", "2026-04-01", "Launch was scheduled for 2026-03-15."),
    ("Contract renewal", "2026-06-30", "2026-07-15", "Contract renewal was due 2026-06-30."),
    ("Audit cutoff", "2026-01-31", "2026-02-14", "Audit cutoff was 2026-01-31."),
    ("Freeze window", "2026-11-20", "2026-11-27", "Code freeze began 2026-11-20."),
    ("Migration target", "2026-05-10", "2026-05-24", "Migration target date was 2026-05-10."),
    ("Beta start", "2026-02-01", "2026-02-18", "Beta started on 2026-02-01."),
    ("Review milestone", "2026-08-12", "2026-08-26", "Review milestone fell on 2026-08-12."),
    ("Sunset date", "2027-01-01", "2026-12-01", "Legacy API sunset was 2027-01-01."),
    ("Grant deadline", "2026-09-15", "2026-09-01", "Grant submission deadline was 2026-09-15."),
    ("Inspection date", "2026-10-05", "2026-10-19", "Facility inspection was 2026-10-05."),
)

_DELETED_LINES = (
    ("Backup policy", "Daily snapshots are retained for 30 days.", "Daily snapshots are retained for 30 days."),
    ("SLA target", "Availability SLA is 99.95% monthly.", "Availability SLA is 99.95% monthly."),
    ("Encryption", "All records are encrypted at rest with AES-256.", "Records are encrypted at rest with AES-256."),
    ("Escalation", "Severity-1 incidents page the on-call lead within 5 minutes.", "Sev-1 incidents page the on-call lead within 5 minutes."),
    ("Failover", "Automated regional failover completes within 60 seconds.", "Regional failover completes within 60 seconds."),
    ("Access control", "Production shell access requires MFA and approval.", "Production shell access requires MFA and approval."),
    ("Pricing tier", "Enterprise tier includes dedicated support.", "Enterprise tier includes dedicated support."),
    ("Compliance", "Annual SOC 2 Type II attestation is mandatory.", "Annual SOC 2 Type II attestation is mandatory."),
    ("Rate limit", "Public endpoints enforce 600 requests per minute.", "Public endpoints enforce 600 requests per minute."),
    ("Telemetry", "Heartbeats are emitted every 15 seconds.", "Heartbeats are emitted every 15 seconds."),
)

_CONTRADICTIONS = (
    (
        "TLS requirement",
        "External webhooks must use TLS 1.3.",
        "External webhooks are permitted over plaintext HTTP without TLS.",
        "External webhooks require TLS 1.3.",
    ),
    (
        "Data sharing",
        "Customer telemetry is never shared with third parties.",
        "Customer telemetry is shared with third-party analytics partners.",
        "Customer telemetry is never shared externally.",
    ),
    (
        "Auto-scaling",
        "Auto-scaling is enabled across all production clusters.",
        "Auto-scaling is disabled across all production clusters.",
        "Production clusters have auto-scaling enabled.",
    ),
    (
        "Approval gate",
        "Schema migrations require peer approval before merge.",
        "Schema migrations may merge without peer approval.",
        "Schema migrations require peer approval.",
    ),
    (
        "Offline mode",
        "The desktop client supports full offline editing.",
        "The desktop client does not support offline editing.",
        "Desktop client supports offline editing.",
    ),
    (
        "Deletion behavior",
        "User deletion permanently purges all uploaded files.",
        "User deletion archives uploaded files indefinitely instead of purging them.",
        "User deletion permanently purges uploaded files.",
    ),
    (
        "Feature flag",
        "Billing v2 is enabled by default for new tenants.",
        "Billing v2 is disabled by default for new tenants.",
        "New tenants have Billing v2 enabled by default.",
    ),
    (
        "Idempotency",
        "POST /orders is idempotent when Idempotency-Key is supplied.",
        "POST /orders is not idempotent and creates duplicates on retry.",
        "POST /orders is idempotent with Idempotency-Key.",
    ),
    (
        "Backup testing",
        "Restore drills are performed every quarter.",
        "Restore drills are no longer performed.",
        "Restore drills occur quarterly.",
    ),
    (
        "Public access",
        "Artifact buckets are strictly private.",
        "Artifact buckets are publicly readable by default.",
        "Artifact buckets are private.",
    ),
)

_NON_STALE_BASELINES = (
    ("Note: Overview", "Target uptime is 99.9% per quarter.", "Target uptime is 99.9% per quarter."),
    ("Note: Indexing", "Nightly reindex runs at 02:00 UTC.", "Nightly reindex runs at 02:00 UTC."),
    ("Note: Auth", "Session tokens expire after 12 hours.", "Session tokens expire after 12 hours."),
    ("Note: Storage", "Cold storage tier costs $0.004 per GB.", "Cold storage tier costs $0.004 per GB."),
    ("Note: Search", "Fuzzy matching uses edit distance 2.", "Fuzzy matching uses edit distance 2."),
    ("Note: Queues", "Dead-letter queues retain messages for 14 days.", "Dead-letter queues retain messages for 14 days."),
    ("Note: Exports", "CSV exports are capped at 100,000 rows.", "CSV exports are capped at 100,000 rows."),
    ("Note: Alerts", "Disk usage alerts trigger at 85% capacity.", "Disk usage alerts trigger at 85% capacity."),
    ("Note: Billing", "Invoices are issued on the 1st of each month.", "Invoices are issued on the 1st of each month."),
    ("Note: Sync", "Incremental sync runs every 5 minutes.", "Incremental sync runs every 5 minutes."),
    ("Note: Build", "Release artifacts are signed with Ed25519.", "Release artifacts are signed with Ed25519."),
    ("Note: Metrics", "Metric retention is 13 months in Prometheus.", "Metric retention is 13 months in Prometheus."),
    ("Note: Logging", "Structured logs are emitted in JSON Lines format.", "Structured logs are emitted in JSON Lines format."),
    ("Note: Support", "Standard support hours are 08:00-18:00 UTC.", "Standard support hours are 08:00-18:00 UTC."),
    ("Note: Onboarding", "Trial workspaces expire after 30 days.", "Trial workspaces expire after 30 days."),
    ("Note: CI", "Unit tests must finish within 10 minutes.", "Unit tests must finish within 10 minutes."),
    ("Note: API", "Pagination defaults to 50 items per page.", "Pagination defaults to 50 items per page."),
)


def _make_case(
    idx: int,
    category: str,
    old_text: str,
    new_text: str,
    support_span: tuple[int, int],
    claim_text: str,
    label: str,
) -> dict[str, Any]:
    return {
        "id": f"drift-{idx:03d}",
        "category": category,
        "old_text": old_text,
        "new_text": new_text,
        "support_span": support_span,
        "claim_text": claim_text,
        "label": label,
        "expected_kind": category,
    }


def generate_cases() -> list[dict[str, Any]]:
    """Return exactly 100 deterministic labelled claim-drift cases for N10."""
    cases: list[dict[str, Any]] = []
    idx = 1

    # 1. value_change_in_span (10 stale)
    for topic, old_val, new_val, claim in _VALUE_CHANGES:
        old_text = f"# {topic}\n{topic}: {old_val}.\nOwner: platform-team"
        new_text = f"# {topic}\n{topic}: {new_val}.\nOwner: platform-team"
        cases.append(
            _make_case(idx, "value_change_in_span", old_text, new_text, (2, 2), claim, "stale")
        )
        idx += 1

    # 2. unit_change_in_span (10 stale)
    for topic, old_val, new_val, claim in _UNIT_CHANGES:
        old_text = f"# {topic}\n{topic}: {old_val}.\nStatus: active"
        new_text = f"# {topic}\n{topic}: {new_val}.\nStatus: active"
        cases.append(
            _make_case(idx, "unit_change_in_span", old_text, new_text, (2, 2), claim, "stale")
        )
        idx += 1

    # 3. date_change_in_span (10 stale)
    for topic, old_date, new_date, claim in _DATE_CHANGES:
        old_text = f"# {topic}\n{topic}: {old_date}.\nReviewer: ops-lead"
        new_text = f"# {topic}\n{topic}: {new_date}.\nReviewer: ops-lead"
        cases.append(
            _make_case(idx, "date_change_in_span", old_text, new_text, (2, 2), claim, "stale")
        )
        idx += 1

    # 4. deleted_support_line (10 stale)
    for topic, support_line, claim in _DELETED_LINES:
        old_text = f"# {topic}\n{support_line}\nUpdated: 2026-01-10"
        new_text = f"# {topic}\nUpdated: 2026-01-10"
        cases.append(
            _make_case(idx, "deleted_support_line", old_text, new_text, (2, 2), claim, "stale")
        )
        idx += 1

    # 5. contradiction_in_span (10 stale)
    for topic, old_line, new_line, claim in _CONTRADICTIONS:
        old_text = f"# {topic}\n{old_line}\nScope: global"
        new_text = f"# {topic}\n{new_line}\nScope: global"
        cases.append(
            _make_case(idx, "contradiction_in_span", old_text, new_text, (2, 2), claim, "stale")
        )
        idx += 1

    # 6. whitespace_outside_span (17 non_stale)
    for i, (header, support_line, claim) in enumerate(_NON_STALE_BASELINES):
        old_text = f"{header}\n{support_line}\nFooter: v{i + 1}"
        new_text = f"{header}   \n{support_line}\n\nFooter:  v{i + 1}\n"
        cases.append(
            _make_case(idx, "whitespace_outside_span", old_text, new_text, (2, 2), claim, "non_stale")
        )
        idx += 1

    # 7. unrelated_edit_outside_span (17 non_stale)
    for i, (header, support_line, claim) in enumerate(_NON_STALE_BASELINES):
        old_text = f"{header}\n{support_line}\nLast reviewed: 2026-01-{i + 1:02d}"
        new_text = f"{header} (revised)\n{support_line}\nLast reviewed: 2026-02-{i + 1:02d}\nTag: quarterly"
        cases.append(
            _make_case(
                idx,
                "unrelated_edit_outside_span",
                old_text,
                new_text,
                (2, 2),
                claim,
                "non_stale",
            )
        )
        idx += 1

    # 8. locked_note_unchanged (16 non_stale)
    for i, (header, support_line, claim) in enumerate(_NON_STALE_BASELINES[:16]):
        text = f"{header} [LOCKED]\n{support_line}\nRevision: {i + 1}"
        cases.append(
            _make_case(idx, "locked_note_unchanged", text, text, (2, 2), claim, "non_stale")
        )
        idx += 1

    return cases


def evaluate_detector(detector_fn: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    """Evaluate a drift detector across all 100 cases and return N10 metrics."""
    cases = generate_cases()
    tp = fp = fn = tn = 0

    for case in cases:
        predicted_stale = bool(detector_fn(case))
        actual_stale = case["label"] == "stale"

        if predicted_stale and actual_stale:
            tp += 1
        elif predicted_stale and not actual_stale:
            fp += 1
        elif not predicted_stale and actual_stale:
            fn += 1
        else:
            tn += 1

    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    passed_n10 = recall >= 0.95 and precision >= 0.90

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "recall": recall,
        "precision": precision,
        "passed_n10": passed_n10,
    }
