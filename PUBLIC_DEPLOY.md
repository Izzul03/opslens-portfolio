# OpsLens public evidence-only release
This separate copy keeps actual hybrid semantic retrieval, synthetic incident metrics, citations, runbooks, and evaluation artifact. Local Qwen is deliberately unavailable. No visitor audit persistence or outbound action. Existing original remains local only.

## Render
Free web service, Dockerfile, plan free, health `/api/health`, automatic `RENDER_EXTERNAL_HOSTNAME`, PORT=10000; set `OPSLENS_PUBLIC_HOST` only for an exact custom HTTPS hostname. Don't expose the original local instance. Platform must be able to install locked Linux wheels and fetch pinned public BGE asset. Render free sleeps after 15 minutes and shares 750 hours/month; 512 MB memory/0.1 CPU may not be enough and must be verified before claiming success. Docker has not been built on Mac.

The historical evaluation.json describes the original local engine, not a newly measured hosted evaluation. All data are authored synthetic. BGE asset downloaded at Docker build by pinned hash, MIT upstream; Qwen weights and subprocess excluded. No account/API key, paid model, or production data.

Original regression tests include private local-mode assumptions and are retained as historical references, not the public gate. Execute tests/test_public.py for public release.

## Local release gate, 27 December 2026
Pinned BGE model download and SHA verification passed. Dedicated public tests: 6/6 passed with real retrieval, citations, scope refusals, bounded input, exact public Host/Origin, and rate-limit failures. Peak test process RSS 354,484,224 bytes (338.06 MiB) on macOS; Linux/Render not measured. Ephemeral loopback-only Chrome smoke: 34 checks passed at 1440, 390 and 320px, 6 explicit asks, zero external requests and JS errors. The original local app and launch agent were not altered. No remote publication or hosting verification.
