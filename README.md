# OpsLens AI - public evidence-only portfolio
Interactive synthetic incident workspace. Five authored case fixtures, metric timeline, event log, 8 runbooks with 16 verified cited chunks, live BGE semantic retrieval + TF-IDF fusion, IsolationForest anomaly flags and deterministic evidence answers. No live systems, customer data, credentials, remote actions or paid model API. English only. Qwen's historical local pilot remains recorded, but Qwen is not included here.

See [public deployment instructions](PUBLIC_DEPLOY.md). No anonymous user activity history is retained. Do not send sensitive information in demo questions. Historical local pilot 15/16 remains an honest small synthetic evaluation, not a public deployment benchmark.

Model: BAAI/bge-small-en-v1.5 (MIT), Qdrant quantized ONNX mirror; exact revision/checksums from models.lock.json and downloaded only at build time. Source files in this publishable package are original portfolio materials. The local original remains unchanged.

## Run and test
Install pinned Python 3.12 dependencies, then `python -m scripts.prepare_models embedding` and `python -m pytest -q -p no:cacheprovider tests/test_public.py`. Run locally `python -m uvicorn app.main:app --host 127.0.0.1 --port 8137 --no-access-log`. Public host must be exact configured hostname; Docker/Render instructions in PUBLIC_DEPLOY.md.
