# Deployment correlation
## Symptoms and evidence
A change in version close to symptom onset can guide an investigation. Record deployment time, affected service and version, compare before/after metrics, and look for corroborating log signatures. A nearby deployment alone does not establish the root cause.

## Read-only next checks
Inspect the deployment event and compare error rate and latency before and after it. Confirm affected and unaffected services. If rollback is considered, ask the responsible human to review version compatibility, stateful changes and an approved rollback plan. Never perform a rollback or change production state from a triage assistant.
