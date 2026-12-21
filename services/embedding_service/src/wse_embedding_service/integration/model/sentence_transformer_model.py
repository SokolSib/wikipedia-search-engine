"""``EmbeddingModel`` over sentence-transformers (all-MiniLM-L6-v2, 384, CPU).

Inference is synchronous and CPU-bound (torch), so ``encode`` runs it in a dedicated thread pool of
``server.inference_workers`` threads: the gRPC event loop keeps answering health checks while a vector is computed.
torch parallelizes one inference over the cores itself (``model.torch_threads``, 0 = torch default), so one worker is
the default. The model is loaded once per process (``load`` blocks: seconds) and reused: ``encode`` runs under
``torch.inference_mode`` in sentence-transformers.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Self

import torch
from sentence_transformers import SentenceTransformer
from transformers.utils import logging as transformers_logging

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ModelOptions:
    name: str
    revision: str
    device: str
    normalize: bool
    max_seq_length: int
    torch_threads: int
    inference_workers: int


class SentenceTransformerModel:
    def __init__(self, model: SentenceTransformer, options: ModelOptions) -> None:
        self._model = model
        self._options = options
        dims = model.get_embedding_dimension()
        if dims is None:
            raise ValueError(f"{options.name} does not report its embedding dimension")
        self._dims = dims
        self._executor = ThreadPoolExecutor(max_workers=options.inference_workers, thread_name_prefix="inference")

    @classmethod
    def load(cls, options: ModelOptions) -> Self:
        """Blocking: reads the model from the Hugging Face cache (downloads it unless ``HF_HUB_OFFLINE=1``)."""
        transformers_logging.disable_progress_bar()  # type: ignore[no-untyped-call]  # tqdm bars on stderr break the JSON log lines
        if options.torch_threads > 0:
            torch.set_num_threads(options.torch_threads)
        model = SentenceTransformer(options.name, device=options.device, revision=options.revision)
        model.max_seq_length = options.max_seq_length
        _log.info(
            "model loaded",
            extra={
                "model": options.name,
                "revision": options.revision,
                "device": str(model.device),
                "max_seq_length": model.max_seq_length,
                "torch_threads": torch.get_num_threads(),
            },
        )
        return cls(model, options)

    @property
    def name(self) -> str:
        return self._options.name

    @property
    def dims(self) -> int:
        return self._dims

    async def encode(self, text: str) -> Sequence[float]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, self._encode, text)

    def _encode(self, text: str) -> list[float]:
        vector = self._model.encode(
            text, normalize_embeddings=self._options.normalize, convert_to_numpy=True, show_progress_bar=False
        )
        return [float(value) for value in vector.tolist()]

    def close(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=True)
