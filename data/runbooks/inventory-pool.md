# Inventory database connection pressure
## Symptoms and evidence
When inventory requests slow down or return server errors, check database connection pool saturation, wait duration, queue depth and exhausted-connection errors. A surge in database wait time with steady traffic is a useful signal. Check lock contention separately from connection capacity.

## Read-only next checks
Compare pool utilization and connection acquisition time between healthy and affected windows. Group logs by pool timeout and confirm affected operation names. Review recent service releases and query latency before recommending pool changes; validate downstream database capacity, not just the application limit.
