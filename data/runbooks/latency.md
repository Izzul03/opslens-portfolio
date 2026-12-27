# Latency degradation and saturation
## Symptoms and evidence
Latency percentiles describe the distribution of request durations. A rise in p95 can reveal slow requests even if an average looks normal. Compare traffic, resource utilization and queueing signals to identify possible contention without assigning causation prematurely.

## Read-only next checks
Inspect p95 and request volume together, check dependency duration and resource saturation, and correlate the earliest sustained change with structured events. If measured data conflicts, collect more observations instead of forcing a diagnosis.
