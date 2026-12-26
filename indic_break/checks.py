from __future__ import annotations

import difflib
import io
import math
import re
import struct
import wave
from decimal import Decimal, InvalidOperation
from typing import Any

# Map 9 native Indic Unicode numeral blocks to ASCII 0-9 (Devanagari covers hi-IN and mr-IN).
_INDIC_DIGIT_GROUPS = [
    "०१२३४५६७८९",  # Devanagari (hi-IN, mr-IN)
    "০১২৩৪৫৬৭৮৯",  # Bengali (bn-IN)
    "౦౧౨౩౪౫౬౭౮౯",  # Telugu (te-IN)
    "௦௧௨௩௪௫௬௭௮௯",  # Tamil (ta-IN)
    "೦೧೨೩೪೫೬೭೮೯",  # Kannada (kn-IN)
    "൦൧൨൩൪൫൬൭൮൯",  # Malayalam (ml-IN)
    "૦૧૨૩૪૫૬૭૮૯",  # Gujarati (gu-IN)
    "੦੧੨੩੪੫੬੭൮੯",  # Gurmukhi (pa-IN)
    "୦୧୨୩୪୫୬୭୮୯",  # Odia (od-IN)
]
_INDIC_DIGIT_TABLE = str.maketrans(
    "".join(_INDIC_DIGIT_GROUPS),
    "0123456789" * len(_INDIC_DIGIT_GROUPS),
)

_SPELLED_NUMBER_MARKERS = (
    "lakh", "lac", "crore", "thousand", "hundred", "point ",
    "लाख", "करोड़", "करोड", "हज़ार", "हजार", "दशमलव",
    "লক্ষ", "কোটি", "হাজার", "দশমিক",
    "లక్ష", "కోటి", "వేయి",
    "லட்சம்", "கோடி", "ஆயிரம்",
    "ಲಕ್ಷ", "ಕೋಟಿ", "ಸಾವಿರ",
    "ലക്ഷം", "കോടി", "ആയിരം",
    "कोटी",
    "લાખ", "કરોડ", "હજાર",
    "ਲੱਖ", "ਕਰੋੜ", "ਹਜ਼ਾਰ",
    "ଲକ୍ଷ", "କୋଟି", "ହଜାର",
)

_LITERAL_DECIMAL_RUPEE_PATTERNS = (
    re.compile(r"point\s+(?:five|two\s+five|seven\s+five|zero)\s+rupees?", re.I),
    re.compile(r"दशमलव\s+[^\s]+\s*(?:रुपये|रुपए)"),
    re.compile(r"दशांश\s+[^\s]+\s*(?:रुपये|रुपए|rupees?)", re.I),
    re.compile(r"দশমিক\s+[^\s]+\s*(?:টাকা|রুপ)"),
    re.compile(r"₹\s*\d[\d,]*\.5\b(?!\d)(?!\s*(?:crore|lakh|cr\b|%))", re.I),
    re.compile(r"\d[\d,]*\.5\s+(?:rupees?|টাকা|রুপ|रुपये|रुपए|రూపాయ|ரூபாய்|ರೂಪಾಯಿ|രൂപ|रुपये|રૂપિયા|ਰੁਪਏ|ଟଙ୍କା)", re.I),
)


def normalize_digits_and_commas(text: str) -> str:
    """Convert Indic numerals to ASCII and collapse Indian/Western digit commas."""
    translated = text.translate(_INDIC_DIGIT_TABLE)
    return re.sub(r"(?<=\d),(?=\d)", "", translated)


def canonical_number(token: str) -> str:
    """Normalize numeric strings via Decimal equality ('1.50' -> '1.5', '575000.00' -> '575000')."""
    clean = normalize_digits_and_commas(token).strip()
    try:
        dec = Decimal(clean)
        if dec == 0:
            return "0"
        text = format(dec.normalize(), "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text or "0"
    except InvalidOperation:
        return clean


def _collapse_alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "", normalize_digits_and_commas(text).lower())


def detect_paise_phrasing_quirk(expected: str, transcript: str) -> dict[str, Any]:
    """Flag literal '.50' currency readings ('point five rupees') vs natural 'fifty paise'."""
    has_currency_paise = bool(re.search(r"₹\s*[\d,]+\.\d{2}\b", normalize_digits_and_commas(expected)))
    if not has_currency_paise:
        return {"applicable": False, "detected": False, "reason": None}

    if re.search(r"(?:paise|paisa|पैसे|पयसे|পয়সা|పైసలు|பைசா|ಪೈಸೆ|പൈസ|પૈસા|ਪੈਸੇ|ପଇସା)", transcript, re.I):
        return {"applicable": True, "detected": False, "reason": "natural_paise_phrasing"}

    norm_tr = normalize_digits_and_commas(transcript)
    for pat in _LITERAL_DECIMAL_RUPEE_PATTERNS:
        m = pat.search(norm_tr)
        if m:
            return {
                "applicable": True,
                "detected": True,
                "reason": f"literal_decimal_currency:{m.group(0)}",
            }

    return {"applicable": True, "detected": False, "reason": None}


def analyze_wav_audio(wav_bytes: bytes, expected_text: str) -> dict[str, Any]:
    """Inspect synthesized WAV bytes for duration, RMS energy, and speaking-rate anomalies."""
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


def _extract_standalone_numbers(norm_text: str) -> list[str]:
    return re.findall(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])", norm_text)


def run_deterministic_checks(
    expected: str,
    transcript: str,
    critical_tokens: list[str] | None = None,
) -> dict[str, Any]:
    """Verify exact/Decimal-equivalent numbers, alphanumeric codes, and spelled-out prose."""
    norm_expected = normalize_digits_and_commas(expected)
    norm_transcript = normalize_digits_and_commas(transcript)

    expected_numbers = _extract_standalone_numbers(norm_expected)
    transcript_numbers = _extract_standalone_numbers(norm_transcript)
    transcript_canon_set = {canonical_number(n) for n in transcript_numbers}

    missing_numbers: list[str] = []
    decimal_equiv_matches: list[str] = []
    for n in expected_numbers:
        cn = canonical_number(n)
        if n in transcript_numbers:
            continue
        if cn in transcript_canon_set:
            decimal_equiv_matches.append(f"{n}->{cn}")
        else:
            missing_numbers.append(n)

    lower_tr = norm_transcript.lower()
    has_spelled_markers = any(marker in lower_tr for marker in _SPELLED_NUMBER_MARKERS)
    spelled_out_deferred = bool(missing_numbers and has_spelled_markers)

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
    deferred_numeric_tokens: list[str] = []
    for token in critical_tokens or []:
        norm_tok = normalize_digits_and_commas(token)
        is_pure_num = bool(re.fullmatch(r"\d+(?:\.\d+)?", norm_tok))
        if is_pure_num:
            if canonical_number(norm_tok) in transcript_canon_set:
                continue
            if spelled_out_deferred:
                deferred_numeric_tokens.append(token)
                continue
            missing_critical_tokens.append(token)
        else:
            if norm_tok.lower() in lower_tr or _collapse_alnum(norm_tok) in transcript_collapsed:
                continue
            missing_critical_tokens.append(token)

    char_similarity = round(
        difflib.SequenceMatcher(None, norm_expected.lower(), norm_transcript.lower()).ratio(),
        4,
    )
    paise_quirk = detect_paise_phrasing_quirk(expected, transcript)

    hard_missing_numbers = [] if spelled_out_deferred else missing_numbers
    if not hard_missing_numbers and not missing_codes and not missing_critical_tokens:
        numeric_status = "spelled_out_deferred" if spelled_out_deferred else (
            "decimal_equiv" if decimal_equiv_matches else "exact"
        )
        all_ok = True
    else:
        numeric_status = "missing_tokens"
        all_ok = False

    return {
        "expected_numbers": expected_numbers,
        "missing_numbers": hard_missing_numbers,
        "raw_missing_numbers": missing_numbers,
        "decimal_equiv_matches": decimal_equiv_matches,
        "spelled_out_deferred": spelled_out_deferred,
        "deferred_numeric_tokens": deferred_numeric_tokens,
        "numeric_status": numeric_status,
        "expected_codes": expected_codes,
        "spaced_code_matches": spaced_code_matches,
        "missing_codes": missing_codes,
        "missing_critical_tokens": missing_critical_tokens,
        "char_similarity": char_similarity,
        "paise_quirk": paise_quirk,
        "all_critical_tokens_preserved": all_ok,
    }


def evaluate_pass_verdict(result: dict[str, Any]) -> tuple[bool, str]:
    """Compute final pass/fail verdict using unanchored Prism + deterministic hard checks."""
    det = result.get("deterministic_checks", {})
    prism = result.get("prism", {})
    audio = result.get("audio_metrics", {})

    audio_ok = not audio.get("silence_anomaly") and audio.get("rate_anomaly") is None
    if not audio_ok:
        return False, "audio_anomaly"

    det_ok = bool(det.get("all_critical_tokens_preserved", False))
    prism_acc = float(prism.get("is_accurate_prob", 0.0))
    prism_cat = str(prism.get("failure_category", "none"))

    if det_ok and prism_acc >= 0.60 and prism_cat == "none":
        if det.get("paise_quirk", {}).get("detected"):
            return True, "pass_with_paise_quirk"
        if det.get("spelled_out_deferred"):
            return True, "pass_spelled_out_verified"
        if det.get("decimal_equiv_matches"):
            return True, "pass_decimal_equiv"
        return True, "pass_exact"

    if det.get("missing_codes"):
        return False, "missing_code"
    if det.get("missing_numbers"):
        return False, "missing_number"
    return False, f"prism_{prism_cat}"
