"""Local, quantized MiniLM inference. No network or remote Python model code."""

import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ort.disable_telemetry_events()


class Encoder:
    def __init__(self, kind):
        root = Path(os.getenv("MODEL_DIR", "models")) / kind
        self.tok = Tokenizer.from_file(str(root / "tokenizer.json"))
        self.tok.enable_truncation(max_length=256 if kind == "embed" else 448)
        self.tok.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.model = ort.InferenceSession(
            str(root / "model_quint8_avx2.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    def run(self, inputs):
        encoded = self.tok.encode_batch(inputs)
        feed = {
            key: np.array([getattr(e, attr) for e in encoded], dtype=np.int64)
            for key, attr in [
                ("input_ids", "ids"),
                ("token_type_ids", "type_ids"),
                ("attention_mask", "attention_mask"),
            ]
        }
        return self.model.run(None, feed)[0], feed["attention_mask"]


@lru_cache
def encoder(kind):
    return Encoder(kind)


def embed(texts):
    out = []
    for i in range(0, len(texts), 12):
        hidden, mask = encoder("embed").run(texts[i : i + 12])
        pooled = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        out.extend(
            (pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)).tolist()
        )
    return out


def rank(query, passages):
    if not passages:
        return []
    logits, _ = encoder("rank").run([(query, p) for p in passages])
    return logits.reshape(-1).tolist()


def count(text):
    return sum(encoder("embed").tok.encode(text, add_special_tokens=False).attention_mask)
