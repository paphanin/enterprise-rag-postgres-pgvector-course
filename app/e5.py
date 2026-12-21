"""Optional real encoder. The default course never imports this module."""
import os
from time import perf_counter

import torch
from transformers import AutoModel, AutoTokenizer

from app.embeddings import E5_NAME, E5_REV


class E5:
    dimensions = 384
    name = E5_NAME

    def __init__(self, config):
        self.device = config.device
        torch.set_num_threads(config.threads)
        torch.set_num_interop_threads(1)
        torch.set_float32_matmul_precision("highest")
        torch.backends.cudnn.allow_tf32 = False
        if self.device == "cuda":
            if (torch.cuda.device_count() != 1 or
                    "RTX 5090" not in torch.cuda.get_device_name(0)):
                raise RuntimeError("Expose exactly one RTX 5090 using compose.cuda.yaml")
            if config.precision == "bf16" and not torch.cuda.is_bf16_supported():
                raise RuntimeError("GPU does not support BF16")
            if not (torch.ones(4, device="cuda") @ torch.ones(4, device="cuda")).item() == 4:
                raise RuntimeError("CUDA operation failed")
        self.dtype = torch.bfloat16 if config.precision == "bf16" else torch.float32
        path = os.path.join(os.getenv("MODEL_CACHE", "/models"), E5_REV)
        start = perf_counter()
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModel.from_pretrained(
            path, local_files_only=True, use_safetensors=True, dtype=self.dtype,
            attn_implementation="eager",
        ).to(self.device).eval()
        self.load_s = perf_counter() - start
        if any(p.device.type != self.device or p.dtype != self.dtype for p in self.model.parameters()):
            raise RuntimeError("Incorrect model placement")
        self.diagnostic = self.check()

    def check(self):
        if self.device == "cuda":
            start, end = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
            start.record()
        query = self.embed("How to reset a forgotten password?")
        good, other = self.passages(["Use the identity portal to reset a password.",
                                     "Submit your travel receipts for reimbursement."])
        timing = {}
        if self.device == "cuda":
            end.record()
            torch.cuda.synchronize()
            timing["cuda_diagnostic_interval_ms"] = start.elapsed_time(end)
        dot = lambda x: sum(a * b for a, b in zip(query, x))
        if dot(good) <= dot(other):
            raise ValueError("Known retrieval failed")
        return {"known_retrieval": True, "load_s": self.load_s, **timing}

    @torch.inference_mode()
    def encode(self, texts, prefix):
        if not 1 <= len(texts) <= 128:
            raise ValueError("Unsupported batch size")
        start = perf_counter()
        raw = self.tokenizer([prefix + t for t in texts], truncation=False, verbose=False)
        lengths = [len(ids) for ids in raw["input_ids"]]
        for i, length in enumerate(lengths):
            if length > 512:
                for column in raw.values():
                    column[i] = column[i][:511] + column[i][-1:]
        inputs = self.tokenizer.pad(raw, padding=True, return_tensors="pt", verbose=False)
        token_ms = (perf_counter() - start) * 1000
        inputs = inputs.to(self.device)
        if any(t.device.type != self.device for t in inputs.values()):
            raise RuntimeError("Incorrect tensor placement")
        hidden = self.model(**inputs).last_hidden_state.float()
        mask = inputs["attention_mask"].unsqueeze(-1)
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1)
        vectors = torch.nn.functional.normalize(pooled, dim=1).cpu()
        if vectors.shape != (len(texts), 384) or not torch.isfinite(vectors).all():
            raise ValueError("Invalid embedding")
        return vectors.tolist(), {"tokenizer": token_ms, "tokens": sum(min(512, n) for n in lengths),
                                  "truncations": sum(n > 512 for n in lengths)}

    def queries(self, texts):
        return self.encode(texts, "query: ")

    def embed(self, text):
        return self.queries([text])[0][0]

    def passages(self, texts):
        return self.encode(texts, "passage: ")[0]

    def memory(self):
        if self.device == "cpu":
            return {}
        return {"peak_allocated": torch.cuda.max_memory_allocated(),
                "peak_reserved": torch.cuda.max_memory_reserved()}
