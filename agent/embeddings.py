"""한국어 게시글과 질문을 같은 E5 모델의 단위 벡터로 변환한다."""
from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL_DIR = Path(__file__).resolve().parent / ".models/e5-small/onnx"
CHUNK_TOKENS = 128
OVERLAP = 24
INDEX_VERSION = f"multilingual-e5-small:614241f:qint8:mean:v1:{CHUNK_TOKENS}:{OVERLAP}"


@lru_cache(maxsize=1)
def tokenizer():
    return Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))


@lru_cache(maxsize=1)
def model():
    return ort.InferenceSession(
        str(MODEL_DIR / "model_qint8_avx512_vnni.onnx"),
        providers=["CPUExecutionProvider"],
    )


def split_document(text):
    offsets = tokenizer().encode(text, add_special_tokens=False).offsets
    for start in range(0, len(offsets), CHUNK_TOKENS - OVERLAP):
        end = min(start + CHUNK_TOKENS, len(offsets))
        yield text[offsets[start][0]:offsets[end - 1][1]]
        if end == len(offsets):
            break


def embed(text, *, is_query=False):
    prefix = "query: " if is_query else "passage: "
    tokens = tokenizer().encode(prefix + text)
    if len(tokens.ids) > 512:
        raise ValueError("모델 입력은 512토큰까지입니다. 질문을 짧게 입력하세요.")
    ids = np.array([tokens.ids], dtype=np.int64)
    hidden, = model().run(None, {
        "input_ids": ids,
        "attention_mask": np.ones_like(ids),
        "token_type_ids": np.zeros_like(ids),
    })
    # 한 건씩 처리하므로 패딩 없이 실제 토큰들의 평균을 낸다.
    vector = hidden[0].mean(axis=0)
    return (vector / np.linalg.norm(vector)).astype("<f4")
