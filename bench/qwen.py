"""Pinned local generator snapshot. No remote code or credentials."""
from bench.cache import fetch

MODEL = "Qwen/Qwen3-4B-Instruct-2507"
REV = "cdbee75f17c01a7cc42f958dc650907174af0554"
FILES = ("config.json", "generation_config.json", "merges.txt", "tokenizer.json",
         "tokenizer_config.json", "vocab.json", "model.safetensors.index.json",
         *(f"model-{i:05d}-of-00003.safetensors" for i in (1, 2, 3)))


def download():
    return fetch(MODEL, REV, FILES)


if __name__ == "__main__":
    print(download())
