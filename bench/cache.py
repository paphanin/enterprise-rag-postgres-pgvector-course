"""Download only allowlisted files from immutable, public model snapshots."""
import hashlib
import json
from pathlib import Path
import shutil
import urllib.request

CACHE = Path.home() / ".cache" / "rag-5090"
E5 = "intfloat/multilingual-e5-small"
REV = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
FILES = ("model.safetensors", "tokenizer.json", "config.json",
         "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model")


def verify(path, entry):
    if not path.is_file() or path.stat().st_size != entry["size"]:
        return False
    with path.open("rb") as f:
        if "lfs" in entry:
            return hashlib.file_digest(f, "sha256").hexdigest() == entry["lfs"]["sha256"]
        prefix = f"blob {entry['size']}\0".encode()
        return hashlib.sha1(prefix + f.read()).hexdigest() == entry["blobId"]


def fetch(model=E5, rev=REV, files=FILES):
    root = CACHE / rev
    root.mkdir(parents=True, exist_ok=True)
    lock = Path(__file__).with_name(rev + ".json")
    if not lock.exists():
        with urllib.request.urlopen(f"https://huggingface.co/api/models/{model}/revision/{rev}?blobs=true", timeout=60) as response:
            metadata = json.load(response)
        assert metadata["sha"] == rev
        entries = {e["rfilename"]: e for e in metadata["siblings"] if e["rfilename"] in files}
        lock.write_text(json.dumps(entries, indent=2, sort_keys=True) + "\n")
    entries = json.loads(lock.read_text())
    for name in files:
        entry = entries[name]
        path = root / name
        if not verify(path, entry):
            tmp = root / (name + ".part")
            print("Fetching", name, flush=True)
            with urllib.request.urlopen(f"https://huggingface.co/{model}/resolve/{rev}/{name}", timeout=120) as src, tmp.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if not verify(tmp, entry):
                raise ValueError("model file digest mismatch")
            tmp.replace(path)
    return root


if __name__ == "__main__":
    print(fetch())
