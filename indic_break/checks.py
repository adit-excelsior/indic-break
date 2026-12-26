from __future__ import annotations

import difflib
import io
import math
import re
import struct
import wave
from typing import Any

# Map native Indic Unicode digits to ASCII 0-9 so round-trip numeric checks
# remain fair when Saaras emits native script numerals.
_INDIC_DIGIT_GROUPS = [
    "०१२३४५६७८९",  # Devanagari (hi-IN)
    "০১২৩৪৫৬৭৮৯",  # Bengali (bn-IN)
    "౦౧౨౩౪౫౬౭౮౯",  # Telugu (te-IN)
    "௦௧௨௩௪௫௬௭௮௯",  # Tamil (ta-IN)
    "೦೧೨೩೪೫೬೭೮೯",  # Kannada (kn-IN)
]
_INDIC_DIGIT_TABLE = str.maketrans(
    "".join(_INDIC_DIGIT_GROUPS),
    "0123456789" * len(_INDIC_DIGIT_GROUPS),
)


def normalize_digits_and_commas(text: str) -> str:
    """Convert Indic numerals to ASCII and collapse Indian/Western digit commas."""
    translated = text.translate(_INDIC_DIGIT_TABLE)
    return re.sub(r"(?<=\d),(?=\d)", "", translated)


def _collapse_alnum(text: str) -> str:
    """Lowercase and remove non-alphanumeric separators for spacing-tolerant code checks."""
    return re.sub(r"[^a-z0-9.]+", "", normalize_digits_and_commas(text).lower())


def analyze_wav_audio(wav_bytes: bytes, expected_text: str) -> dict[str, Any]:
    """Inspect synthesized WAV bytes for duration, RMS level, and speaking-rate anomalies."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        sampwidth = wf.getsampwidth()
        nchannels = wf.getnchannels()
        raw = wf.readframes(frames)

    duration_sec = round(frames / float(rate), 3) if rate else 0.0
    rms_normalized = None
    silence_anomaly = False

    if sampwidth == 2 and raw:
        total_samples = len(raw) // 2
        samples = struct.unpack(f"<{total_samples}h", raw)
        mean_sq = sum(s * s for s in samples) / float(total_samples)
        rms = math.sqrt(mean_sq)
        rms_normalized = round(rms / 32768.0, 5)
        silence_anomaly = rms_normalized < 0.005

    char_count = max(len(expected_text.strip()), 1)
    chars_per_sec = round(char_count / duration_sec, 2) if duration_sec > 0 else 0.0

    # Typical natural Indian speech falls roughly between 6 and 24 chars/sec.
    rate_anomaly = None
    if duration_sec <= 0.35 or chars_per_sec > 30.0:
        rate_anomaly = "possible_truncation"
    elif chars_per_sec < 3.5:
        rate_anomaly = "possible_loop_or_dead_air"

    return {
        "duration_sec": duration_sec,
        "sample_rate": rate,
        "channels": nchannels,
        "rms_normalized": rms_normalized,
        "chars_per_sec": chars_per_sec,
        "silence_anomaly": silence_anomaly,
        "rate_anomaly": rate_anomaly,
    }


def run_deterministic_checks(
    expected: str,
    transcript: str,
    critical_tokens: list[str] | None = None,
) -> dict[str, Any]:
    """Verify exact survival of standalone numbers, alphanumeric codes, and critical tokens."""
    norm_expected = normalize_digits_and_commas(expected)
    norm_transcript = normalize_digits_and_commas(transcript)

    # Extract standalone numeric values without capturing digits embedded inside IFSC/PAN/GSTIN codes
    expected_numbers = re.findall(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])", norm_expected)
    transcript_numbers = re.findall(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])", norm_transcript)
    missing_numbers = [n for n in expected_numbers if n not in transcript_numbers]

    # Uppercase acronyms & alphanumeric codes (IFSC, GSTIN, PAN, UPI, 80C, FY26, etc.)
    expected_codes = re.findall(r"\b(?:[A-Z]{2,}[A-Z0-9]*|\d+[A-Z][A-Z0-9]*)\b", expected)
    transcript_upper = norm_transcript.upper()
    transcript_collapsed = _collapse_alnum(norm_transcript)

    missing_codes: list[str] = []
    spaced_code_matches: list[str] = []
    for code in expected_codes:
        if code in transcript_upper:
            continue
        if _collapse_alnum(code) in transcript_collapsed:
            spaced_code_matches.append(code)
        else:
            missing_codes.append(code)

    missing_critical_tokens: list[str] = []
    for token in critical_tokens or []:
        norm_tok = normalize_digits_and_commas(token)
        if norm_tok.lower() in norm_transcript.lower():
            continue
        if _collapse_alnum(norm_tok) in transcript_collapsed:
            continue
        missing_critical_tokens.append(token)

    char_similarity = round(
        difflib.SequenceMatcher(None, norm_expected.lower(), norm_transcript.lower()).ratio(),
        4,
    )

    all_ok = (
        not missing_numbers
        and not missing_codes
        and not missing_critical_tokens
    )

    return {
        "expected_numbers": expected_numbers,
        "missing_numbers": missing_numbers,
        "expected_codes": expected_codes,
        "spaced_code_matches": spaced_code_matches,
        "missing_codes": missing_codes,
        "missing_critical_tokens": missing_critical_tokens,
        "char_similarity": char_similarity,
        "all_critical_tokens_preserved": all_ok,
    }
