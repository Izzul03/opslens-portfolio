# Notification worker backlog
## Symptoms and evidence
A growing notification queue, increasing job age, consumer errors or lower completion rate can indicate a delivery processing bottleneck. Distinguish incoming workload growth from reduced worker throughput. Review retry and provider-response patterns without sending new messages.

## Read-only next checks
Compare queue depth, oldest-message age, consumer completion rate and retry logs. Check which message types are failing and whether a provider throttle occurred. Review the worker release or configuration timeline. Escalate to the service owner; do not replay messages or purge the queue during diagnosis.
