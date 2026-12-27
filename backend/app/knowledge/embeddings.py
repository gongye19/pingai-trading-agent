"""Local multilingual E5. Never send memory contents to an embedding service."""

from functools import lru_cache
from threading import Lock

from app.database import ROOT

assets = ROOT / ".local/e5"
lock = Lock()


@lru_cache(maxsize=1)
def engine():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(assets / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return tokenizer, ort.InferenceSession(
        str(assets / "model_quantized.onnx"),
        options,
        providers=["CPUExecutionProvider"],
    )


def warm():
    """Load the model ahead of the first message; that load takes about 0.6 s."""
    if (assets / "model_quantized.onnx").exists():
        with lock:
            engine()


def embed(body: str, query=False):
    if not (assets / "model_quantized.onnx").exists():
        return None
    import numpy as np

    with lock:
        tokenizer, model = engine()
        item = tokenizer.encode(("query: " if query else "passage: ") + body)
        inputs = {
            "input_ids": item.ids,
            "attention_mask": item.attention_mask,
            "token_type_ids": item.type_ids,
        }
        values = model.run(
            None, {k: np.asarray([v], dtype=np.int64) for k, v in inputs.items()}
        )[0][0].mean(axis=0)
    return (values / np.linalg.norm(values)).tolist()
