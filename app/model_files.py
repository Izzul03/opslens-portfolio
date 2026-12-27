"""Pin public model artifacts by authoritative revision and file hashes."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_LOCK = ROOT / "models.lock.json"


def model_spec(kind: str) -> dict:
    if kind not in {"embedding", "llm"}:
        raise ValueError("Unknown model kind")
    return json.loads(MODEL_LOCK.read_text(encoding="utf-8"))[kind]


def valid_file(path: Path, spec: dict) -> bool:
    if path.is_symlink() or not path.is_file() or path.stat().st_size != spec["bytes"]:
        return False
    try:
        if "sha256" in spec:
            digest = hashlib.sha256()
            want = spec["sha256"]
        else:
            digest = hashlib.sha1(usedforsecurity=False)
            digest.update(f"blob {spec['bytes']}\0".encode())
            want = spec["git_blob_sha1"]
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(2**20), b""):
                digest.update(block)
        return digest.hexdigest() == want
    except OSError:
        return False


def verified_model_dir(kind: str) -> Path:
    """Reject missing, tampered or symlinked files; no network access."""
    spec = model_spec(kind)
    base = ROOT / "models" / spec["directory"]
    if base.is_symlink() or not base.is_dir():
        raise RuntimeError(f"{kind} model not prepared; see README")
    for item in spec["files"]:
        if not valid_file(base / item["name"], item):
            raise RuntimeError(f"{kind} model integrity failed: {item['name']}")
    return base
