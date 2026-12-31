"""Run python -m app.modules.knowledge.embeddings from backend to cache the model."""

from functools import lru_cache
from itertools import batched

from app.modules.knowledge.models import EMBEDDING_DIMENSIONS


MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_ID = f"{MODEL_NAME}@{REVISION}:mean-pool-v1"


@lru_cache(maxsize=1)
def load_encoder():
    from sentence_transformers import SentenceTransformer

    encoder = SentenceTransformer(
        MODEL_NAME, revision=REVISION, local_files_only=True, trust_remote_code=False, device="cpu"
    )
    if encoder.get_embedding_dimension() != EMBEDDING_DIMENSIONS:
        raise ValueError("Unexpected embedding dimension")
    return encoder


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Pool all token segments of each chunk, including text beyond MiniLM's first 256 tokens."""
    if not texts:
        return []
    import numpy as np

    encoder = load_encoder()
    tokenizer = encoder.tokenizer
    capacity = encoder.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False)
    segments = []
    owners = []
    weights = []
    for index, content in enumerate(texts):
        tokens = tokenizer(content, add_special_tokens=False, truncation=False, verbose=False)
        ids = tokens["input_ids"]
        if not ids:
            raise ValueError("Chunk has no usable tokens")
        for part in batched(ids, capacity):
            segments.append(tokenizer.decode(list(part), clean_up_tokenization_spaces=False))
            owners.append(index)
            weights.append(len(part))

    vectors = encoder.encode(
        segments, batch_size=16, normalize_embeddings=True, show_progress_bar=False,
        convert_to_numpy=True,
    )
    pooled = np.zeros((len(texts), EMBEDDING_DIMENSIONS), dtype=np.float32)
    np.add.at(pooled, owners, vectors * np.asarray(weights, dtype=np.float32)[:, None])
    norms = np.linalg.norm(pooled, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError("Invalid embedding values")
    return (pooled / norms).tolist()


if __name__ == "__main__":
    from huggingface_hub import snapshot_download

    snapshot_download(
        MODEL_NAME,
        revision=REVISION,
        token=False,
        allow_patterns=[
            "1_Pooling/config.json", "config.json", "config_sentence_transformers.json",
            "model.safetensors", "modules.json", "sentence_bert_config.json",
            "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json", "vocab.txt",
        ],
    )
    print(f"Cached {MODEL_ID} ({len(embed_texts(['Local setup check'])[0])} dimensions)")
