# Elevated HTTP failures
## Symptoms and evidence
An increased server-error ratio should be checked against request volume, latency and status classes. A percentage can appear unstable at very low request counts. Identify whether failures are concentrated in one service, endpoint or dependency and verify time alignment.

## Read-only next checks
Compare error ratio and request count with the earlier healthy window. Review relevant status codes and trace IDs; distinguish application errors from dependency failures and client responses. Confirm volume and logging coverage before making an incident judgement.
