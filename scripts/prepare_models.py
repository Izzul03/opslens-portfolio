"""Explicit model preparation; default app startup never downloads a model."""
from __future__ import annotations
import argparse
import os
import urllib.request
from pathlib import Path
from app.model_files import ROOT, model_spec, valid_file, verified_model_dir

def prepare(kind: str) -> None:
    spec = model_spec(kind)
    directory = ROOT / "models" / spec["directory"]
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if directory.is_symlink():
        raise RuntimeError("Model directory must not be symlinked")
    for item in spec["files"]:
        path = directory / item["name"]
        if valid_file(path, item):
            print(f"Verified existing {kind}/{item['name']}", flush=True)
            continue
        url = f"https://huggingface.co/{spec['repository']}/resolve/{spec['revision']}/{item['name']}?download=true"
        part = path.with_name(path.name + ".partial")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "OpsLens-AI-portfolio/1.0"})
            print(f"Downloading {kind}/{item['name']} ({item['bytes']:,} bytes)", flush=True)
            with urllib.request.urlopen(req, timeout=90) as response, part.open("wb") as target:
                received = 0
                for chunk in iter(lambda: response.read(2**20), b""):
                    received += len(chunk)
                    if received > item["bytes"]:
                        raise RuntimeError("Remote length exceeded pinned size")
                    target.write(chunk)
                target.flush(); os.fsync(target.fileno())
            if not valid_file(part, item):
                raise RuntimeError(f"Artifact hash mismatch for {item['name']}")
            os.replace(part, path)
        finally:
            if part.exists():
                part.unlink()
    verified_model_dir(kind)
    print(f"{kind}: verified {spec['repository']}@{spec['revision']} ({spec['license']})", flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=("embedding", "llm"))
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if args.verify_only:
        print(verified_model_dir(args.kind))
    else:
        prepare(args.kind)
