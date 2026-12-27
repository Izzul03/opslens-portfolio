# Architecture and trust boundaries

> Local-only, synthetic incident triage. No production connections or remediation.

```mermaid
flowchart LR
    U[English UI] -->|Bounded question + selected scenario| A[FastAPI local boundary]
    A --> O[Deterministic orchestrator]
    O --> G[Safety and scope gate]
    G --> T[Read-only telemetry tools]
    T --> M[SHA-pinned synthetic metrics, logs and deployments]
    T --> IF[IsolationForest fitted on separate normal data]
    G --> R[Hybrid retrieval]
    RB[Original source-linked runbooks] --> C[Heading chunks, source lines, SHA]
    C --> R
    B[BGE 384-dim ONNX] --> R
    TF[TF-IDF and RRF] --> R
    R --> L{Optional local Qwen}
    L -->|Validated evidence ID + one typed tool| D[Scoped supplemental dispatcher]
    D --> M
    L -->|Off / invalid / busy| P[Deterministic rendering]
    D --> P
    T --> P
    R --> P
    P --> V[Citation ID/hash validation]
    V --> U
    V --> E[In-memory sanitized audit event]
```

The browser has no direct model, telemetry, database or credential access. Requests accept only a fixed synthetic scenario ID, an English question and an explicit mode. The orchestrator owns scenario scope. Four standard tools are deterministic: metrics summary, recent logs, deployments and runbook search. The optional local model sees a bounded question plus retrieved, authored runbook excerpts. It emits a JSON-schema-constrained evidence alias and one diagnostic name. Its selected tool is validated against a fixed four-value allowlist; it cannot supply paths, shell commands, URLs, service IDs, or any other arguments. The dispatcher executes read-only calculations on the current synthetic fixture. Output facts are rendered by deterministic code, independently citation-checked. There is no autonomous remediation.

The local Qwen selection is real model inference, not a claim that it generated free-text factual narration. If inference is unavailable, malformed, busy, or exceeds timeout, the app labels the answer a deterministic fallback. A valid selection is not necessarily the best one; the notification development example selected latency rather than queue drilldown.

The telemetry hash and runbook file pins are local integrity checks, not digital signatures of outside truth. They prevent unnoticed changes under normal use but are not an adversarial protection against an actor who can rewrite both code and digest. The app does not support user file uploads. If model or fixture integrity fails, startup returns an unavailable engine rather than fabricated results. If the selected review window is incomplete, the assistant explains that gap, not a healthy or diagnosed state.
