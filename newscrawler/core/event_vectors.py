"""SYS-259 (#549, ADR-036 decision 6): the entity timeline's event vectors, versioned day files and not FAISS.

`EVENT_VEC/<yyyymmdd>.npz` holds the day's article ids (int64) and their vectors (float16, unit length) for the
encoder ADR-036 R2 chose (multilingual-e5-large over "title. lead", "query: " prefix); `EVENT_VEC/encoder.json` names the
encoder and the revision they were built with. Reading or writing with another encoder raises
`EncoderMismatchError` and touches nothing, because two revisions are two vector spaces and every atom cut is
calibrated on one (SYS-61's rule for the FAISS stores). A day file is written to a temp file and renamed (SYS-56's
rule), so a killed write leaves the old day or no day, never a partial one. No run lock or generation check: these
files are not an index, and the nightly job is their only writer.
"""
import json
import os
from datetime import date, datetime
from typing import Callable, Dict, List, Sequence, Tuple

import numpy as np

ENCODER_MODEL = "intfloat/multilingual-e5-large"
TEXT_PREFIX = "query: "         # ADR-036 R2: e5_large beat the instruct arm and the stored MiniLM
MAX_SEQ_LENGTH = 256
ENCODER_FILE = "encoder.json"
_DAY_FORMAT = "%Y%m%d"


class EncoderMismatchError(RuntimeError):
    """The directory's vectors were built with another encoder or revision than the one asked for."""


def day_name(day: date) -> str:
    return day.strftime(_DAY_FORMAT) + ".npz"


def list_days(directory: str) -> List[date]:
    if not os.path.isdir(directory):
        return []
    return sorted(datetime.strptime(f[:-4], _DAY_FORMAT).date() for f in os.listdir(directory)
                  if f.endswith(".npz") and len(f) == 12)


def _recorded(directory: str):
    path = os.path.join(directory, ENCODER_FILE)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _check(directory: str, encoder: Dict) -> bool:
    """True when the directory has no encoder.json yet; raises on another encoder."""
    recorded = _recorded(directory)
    if recorded is None:
        return True
    if recorded != encoder:
        raise EncoderMismatchError(
            f"{directory} was built with {recorded}, not {encoder}: another revision is another vector space. "
            "Rebuild the day files for the new encoder, or point the cache back at the recorded revision.")
    return False


def _atomic_write(path: str, write: Callable) -> None:
    tmp = path + ".tmp"
    try:
        with open(tmp, "wb") as f:
            write(f)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def write_day(directory: str, day: date, ids: Sequence[int], vectors: Sequence[Sequence[float]], encoder: Dict) -> None:
    """Replace the day's file with `ids` and `vectors`. Raises EncoderMismatchError, writing nothing, when the
    directory holds another encoder's vectors."""
    first = _check(directory, encoder)
    ids = np.asarray(ids, dtype=np.int64)
    vectors = np.asarray(vectors, dtype=np.float16)
    if len(ids) != len(vectors):
        raise ValueError(f"{len(ids)} ids but {len(vectors)} vectors")
    os.makedirs(directory, exist_ok=True)
    if first:
        _atomic_write(os.path.join(directory, ENCODER_FILE),
                      lambda f: f.write(json.dumps(encoder, sort_keys=True).encode("utf-8")))
    _atomic_write(os.path.join(directory, day_name(day)), lambda f: np.savez(f, ids=ids, vectors=vectors))


def read_day(directory: str, day: date, encoder: Dict) -> Tuple[np.ndarray, np.ndarray]:
    """(ids, vectors as float32) of the day. A directory with no encoder.json is refused: its day files say nothing
    of the space they are in."""
    if _recorded(directory) is None:
        raise EncoderMismatchError(f"{directory} has no {ENCODER_FILE}: its vectors are of an unknown encoder")
    _check(directory, encoder)
    with np.load(os.path.join(directory, day_name(day))) as data:
        return data["ids"].astype(np.int64), data["vectors"].astype(np.float32)


def load_encoder() -> Tuple[Dict, Callable[[Sequence[str]], np.ndarray]]:
    """(the encoder's identity as encoder.json records it, embed(texts) -> unit-length float32 rows). The revision is
    the cached snapshot's (SYS-61); an encoder that is not cached has none to record and is refused."""
    from sentence_transformers import SentenceTransformer
    from newscrawler.core.utils.hf_cache import cached_revision, resolve_model
    model = SentenceTransformer(resolve_model(ENCODER_MODEL), device="cpu")
    model.max_seq_length = MAX_SEQ_LENGTH
    revision = cached_revision(ENCODER_MODEL)
    if revision is None:
        raise EncoderMismatchError(f"{ENCODER_MODEL} has no cached revision to record in {ENCODER_FILE}")

    def embed(texts: Sequence[str]) -> np.ndarray:
        return np.asarray(model.encode([TEXT_PREFIX + t for t in texts], batch_size=16, normalize_embeddings=True,
                                       show_progress_bar=False), dtype=np.float32)
    return ({"model": ENCODER_MODEL, "revision": revision, "prefix": TEXT_PREFIX,
             "max_seq_length": MAX_SEQ_LENGTH}, embed)
