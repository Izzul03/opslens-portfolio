import hashlib
import io
import json
from app import model_files
from scripts import prepare_models


def test_prepare_on_clean_build_without_models_directory(tmp_path, monkeypatch):
    # Mimics the Docker COPY layout; no models/ folder exists yet.
    blob = b"synthetic build-test asset"
    spec = {"embedding": {"directory": "bge-small", "repository": "fixture/model",
                         "revision": "fixture", "license": "MIT", "files": [
                             {"name": "model_optimized.onnx", "bytes": len(blob),
                              "sha256": hashlib.sha256(blob).hexdigest()}]}}
    lock = tmp_path / "models.lock.json"
    lock.write_text(json.dumps(spec))
    monkeypatch.setattr(prepare_models, "ROOT", tmp_path)
    monkeypatch.setattr(model_files, "ROOT", tmp_path)
    monkeypatch.setattr(model_files, "MODEL_LOCK", lock)
    monkeypatch.setattr(prepare_models.urllib.request, "urlopen",
                        lambda request, timeout: io.BytesIO(blob))
    assert not (tmp_path / "models").exists()
    prepare_models.prepare("embedding")
    directory = model_files.verified_model_dir("embedding")
    assert (directory / "model_optimized.onnx").read_bytes() == blob
    assert not list(directory.glob("*.partial"))
