# Checkout request timeouts
## Symptoms and evidence
Investigate sudden checkout latency, gateway timeouts, HTTP 504 responses and slow payment dependency calls. Compare p95 request duration and error rate with the prior healthy window. Correlate trace identifiers and dependency timing when available; identical timing is not proof of causation.

## Read-only next checks
Review checkout errors grouped by timeout signature and inspect the payment-adapter dependency health. Compare request rate, p95 and failed responses across time. Check whether a deployment or configuration change preceded the symptoms. Do not retry payment requests blindly; repeated payment actions can create duplicate charges.
