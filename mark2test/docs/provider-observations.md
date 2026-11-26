# Provider observations and continuation

The runtime stores sanitized account/usage observations separately from requested model identity. Account IDs are opaque project-scoped fingerprints. Raw email, token fields, arbitrary account payloads and protocol stderr are not stored. Actual workspace identity remains unavailable; model entitlement is not inferred from an account read.

`mark2 observe --project PATH --provider-config PROVIDER.json --route-file ROUTE.json` performs bounded metadata reads and returns an immutable observation reference. `--refresh-auth` requests the supported managed refresh. This command creates no model thread/turn, login/logout, paid fallback, reset-credit redemption or notification. Its subprocess uses a sterile working directory and does not override the authentication method, credential store, HOME or CODEX_HOME.

The supported account/read and account/rateLimits/read methods follow the [official app-server protocol](https://learn.chatgpt.com/docs/app-server). The exact installed CLI's generated schema also exposes backend `ordinaryUsageAllowed`; a missing value cannot become permission from low percentages or a passed reset. Generated schemas were inspected for `codex-cli 0.164.0-alpha.11.1`. Synthetic process tests establish bounded protocol handling; they do not certify the actual CLI's account behavior.

A route must declare its `quota_bucket_ids`. Default required coverage is primary, secondary and spend control for every selected bucket. A reviewed qualified route may provide an explicit `quota_requirements` map including primary and its other applicable rolling/control kinds. Null required fields remain unknown. Multi-bucket data takes precedence over the legacy single bucket; a missing required bucket is unknown. Individual limits discovered during execution remain required. An unrelated bucket is not silently treated as the selected model's allowance.

New real-provider dispatch captures fresh metadata before admission and binds the observation to executable/catalog/model/effort/route, account/billing context and task identity. Changing route ID or responsibility cannot bypass the task's account assessment. Failed reads retain newly observed limiting windows in durable private state without invalidating the saved checkpoint. Both normal and scope-pause resume refresh all saved responsibilities. Local-only and simulated tasks acquire no external-account prerequisite.

Known quota/auth blocks commit a dispatch stop before checkpoint artifact I/O. If checkpoint saving fails, the task remains stopped and a later explicit `checkpoint` command can recover it. `status` exposes binding keys, observation references and the last observed eligibility; it always labels the need for a fresh read. Completed durable provider responses remain locally reusable without another account or model request. Unknown remote acceptance retains its reservation and cannot be replayed through ordinary resume.

A changed known account/source requires current human reassessment:

```sh
mark2 reassess-provider --project PATH --task ID --binding-key KEY \
  --provider-config PROVIDER.json --route-file ROUTE.json \
  --source CURRENT_HUMAN_AUTHORITY_REFERENCE
```

One reassessment refreshes every saved responsibility, appends authorization and returns a new same-task checkpoint. It preserves scope, cash policy, remaining operations, deadline, old grants and prior evidence. It cannot settle unknown exposure or silently renew an exhausted allowance. `renew` remains the explicit allowance boundary. Missing initial auth can establish its first identity after supported sign-in when no code has been sent; a known identity is preserved across expiry until that same account returns or is explicitly reassessed.

## Qualification boundary

The extracted inference transport ignores user configuration; the metadata app-server currently inherits it. Authentication selectors can therefore differ. One packaged verified case records ChatGPT source equivalence for the exact installed `codex-cli 0.164.0-alpha.11.1` executable/catalog/config/source-context pin: metadata inherits user config and still reports ChatGPT; inference ignores user config and forces `chatgpt`; both use the same filtered environment. Unmatched pins remain unqualified, and both direct transport invocation and runtime dispatch reject real inference before an external request when this qualification is absent. Synthetic tests stub qualification or use non-matching pins; they make no live acceptance claim. `provider_live_certified` remains a separate accepted-task predicate.

The installed `app-server --print-startup-config` command was exercised as configuration validation only. It returned version/requirements structure and no authentication-selector fields. It did not close source equivalence by itself. Bounded `account/read` and `account/rateLimits/read` later confirmed ChatGPT/subscription on this pin. Credential-file inspection remains forbidden.
