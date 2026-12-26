from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class ResultCache:
    """Content-addressed local disk cache that avoids re-spending hackathon credits.

    The actual model identifier is hashed into the cache key and NEVER written
    to disk in plaintext, keeping local artifacts safe from leaking unreleased IDs.
    """

    def __init__(self, cache_root: Path) -> None:
        self.cache_root = cache_root
        self.cache_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def build_key(
        *,
        case_id: str,
        model_id: str,
        speaker: str,
        language_code: str,
        text: str,
        enable_preprocessing: bool,
        sample_rate: int,
        stt_mode: str,
    ) -> str:
        payload = json.dumps(
            {
                "case_id": case_id,
                "model_id": model_id,
                "speaker": speaker,
                "language_code": language_code,
                "text": text,
                "enable_preprocessing": enable_preprocessing,
                "sample_rate": sample_rate,
                "stt_mode": stt_mode,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
        return f"{case_id}_{digest}"

    def paths(self, target_label: str, key: str) -> tuple[Path, Path]:
        target_dir = self.cache_root / target_label
        target_dir.mkdir(parents=True, exist_ok=True)
        return target_dir / f"{key}.json", target_dir / f"{key}.wav"

    def get(self, target_label: str, key: str) -> dict[str, Any] | None:
        json_path, wav_path = self.paths(target_label, key)
        if json_path.exists() and wav_path.exists():
            return json.loads(json_path.read_text(encoding="utf-8"))
        return None

    def put(
        self,
        target_label: str,
        key: str,
        result: dict[str, Any],
        wav_bytes: bytes,
    ) -> tuple[Path, Path]:
        json_path, wav_path = self.paths(target_label, key)
        wav_path.write_bytes(wav_bytes)
        result_to_save = dict(result)
        result_to_save["audio_file"] = str(wav_path.as_posix())
        json_path.write_text(
            json.dumps(result_to_save, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return json_path, wav_path
