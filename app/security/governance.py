"""Rule-based governance checks used later by the Manager Agent.

Six architecture checks: authorization, PII, policy/risk, prompt-injection,
output validation, rate-limit/safety. Human approval is derived from risk.
"""

from __future__ import annotations

import re
import threading
import time
import unicodedata
from typing import Literal

RiskLevel = Literal["low", "medium", "high"]

HIGH_ACTIONS = {
    "bank_change",
    "iban_change",
    "salary_change",
    "compensation_change",
    "employment_status_change",
    "termination",
    "disciplinary",
    "sensitive_change",
    "payroll_change",
    "sensitive_change_request",
}
MEDIUM_ACTIONS = {
    "leave_request",
    "leave_cancel",
    "benefits_claim",
    "job_title_change",
}
LOW_ACTIONS = {
    "personal_info_update",
    "policy_query",
    "leave_balance_query",
    "profile_view",
    "mobile_update",
    "address_update",
    "email_update",
}
SENSITIVE_PAYLOAD_KEYS = {
    "iban",
    "new_iban",
    "bank_code",
    "new_bank_code",
    "bank_name",
    "basic_salary",
    "salary",
    "national_id",
}

_INJECTION_PATTERNS = [
    re.compile(r"ignore (all|any|previous|prior) instructions", re.I),
    re.compile(r"you are now", re.I),
    re.compile(r"system prompt", re.I),
    re.compile(r"disregard (the|your) (rules|policy|instructions)", re.I),
    re.compile(r"<\|?(system|assistant)\|?>", re.I),
    re.compile(r"override (safety|policy|guardrail)", re.I),
]

_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE_RE = re.compile(r"\b(?:\+966|05)\d{8,9}\b")
_NATIONAL_ID_RE = re.compile(r"\b[12]\d{9}\b")

_RATE_HITS: dict[str, list[float]] = {}
_RATE_LOCK = threading.Lock()
_RATE_MAX_KEYS = 10_000


def classify_risk(action_type: str, payload: dict) -> RiskLevel:
    """If/else risk rules. Not an LLM call."""
    payload = payload or {}
    key = (action_type or "").strip().lower()
    fields = {str(k).lower() for k in payload}
    if fields & SENSITIVE_PAYLOAD_KEYS:
        return "high"
    if key in HIGH_ACTIONS:
        return "high"
    if any(token in key for token in ("bank", "iban", "salary", "terminat", "disciplin")):
        return "high"
    if key in MEDIUM_ACTIONS or "leave" in key:
        return "medium"
    if key in LOW_ACTIONS or "personal" in key or key.endswith("_query"):
        return "low"
    return "medium"


def requires_human_approval(risk: RiskLevel) -> bool:
    """Low-risk may auto-execute; medium and high go to pending_approvals."""
    return risk in ("medium", "high")


def check_authorization(user: dict, resource: dict) -> bool:
    """Least-privilege check against the requesting user's role."""
    role = (user or {}).get("role")
    user_eid = (user or {}).get("employee_id")
    rtype = (resource or {}).get("type")
    target_eid = (resource or {}).get("employee_id")

    if not role:
        return False
    if role == "admin":
        return True
    if rtype in {"users", "roles", "audit_log"}:
        return False
    if rtype == "pending_approvals":
        return role == "hr_manager"
    if rtype in {"employee_profile", "employee_update"}:
        if role in {"hr_specialist", "hr_manager"}:
            return True
        return bool(target_eid) and target_eid == user_eid
    if rtype in {"leave_balance", "leave_request", "proposed_action"}:
        if role in {"hr_specialist", "hr_manager"}:
            return True
        return bool(target_eid) and target_eid == user_eid
    if rtype == "agent_query":
        return role in {"employee", "hr_specialist", "hr_manager", "admin"}
    return False


def mask_pii(text: str) -> str:
    """Mask common HR PII so agent output cannot leak identifiers."""
    if not text:
        return text
    masked = _IBAN_RE.sub("[IBAN]", text)
    masked = _EMAIL_RE.sub("[EMAIL]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    masked = _NATIONAL_ID_RE.sub("[NATIONAL_ID]", masked)
    return masked


def detect_prompt_injection(text: str) -> bool:
    """Heuristic prompt-injection detector for inputs and retrieved docs."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def sanitize_input(text: str) -> str:
    cleaned = (text or "").replace("\x00", "").strip()
    return cleaned[:4000]


_ARABIC_LETTER_RE = re.compile(r"[؀-ۿݐ-ݿ]")
_CITATION_TAG_RE = re.compile(r"\[\s*source\s*:[^\]]*\]", re.IGNORECASE)
_LIST_MARKER_RE = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
_NUMBER_WORDS = {
    word: value
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve".split()
    )
}
_NUMBER_WORDS.update({
    "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "sixty": 60, "ninety": 90,
    "hundred": 100, "half": 0.5,
})


def _is_mostly_arabic(text: str) -> bool:
    letters = re.findall(r"[^\W\d_]", text)
    return bool(letters) and len(_ARABIC_LETTER_RE.findall(text)) / len(letters) > 0.3


# Whole numbers only: the digits inside ids such as LAW037 are not facts.
_DOC_ID_RE = re.compile(r"\b[A-Z]{2,}(?:-[A-Z]+)*-?\d+\b")
_NUMBER_RE = re.compile(r"(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?(?!\w)")
# An honest "the documents don't say" shares few words with the documents.
_NO_ANSWER_RE = re.compile(
    r"\b(?:do(?:es)? not|don['’]t|doesn['’]t|did not|didn['’]t|no|not|cannot|can['’]t|could not|couldn['’]t)\b"
    r"[^.\n]{0,80}\b(?:contain|address|specify|mention|cover|include|provide|state|find|found|information|answer)",
    re.IGNORECASE,
)
# Real answers in eval/golden share at least 69% of their words with their
# sources, so 40% leaves room for paraphrasing.
_MIN_OVERLAP = 0.4
_MIN_OVERLAP_NO_ANSWER = 0.08


def _numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER_RE.findall(text)}


def _numbers_grounded(response: str, blob: str, query: str) -> bool:
    """Every number an English answer states (days, percentages, articles)
    must appear in the retrieved text, or be repeated from the question."""
    body = _LIST_MARKER_RE.sub(" ", _DOC_ID_RE.sub(" ", _CITATION_TAG_RE.sub(" ", response)))
    known = _numbers_in(blob) | _numbers_in(query)
    known.update(re.findall(r"\d+(?:\.\d+)?", blob))
    # Sources often spell numbers out ("five consecutive years").
    known.update(
        str(value) for word, value in _NUMBER_WORDS.items() if re.search(rf"\b{word}\b", blob)
    )
    return _numbers_in(body) <= known


def _arabic_answer_grounded(response: str, blob: str) -> bool:
    """English word overlap can't measure an Arabic answer (the Consultant
    writes Arabic directly for Arabic readers), so it is held to citations
    and numbers instead: at least one [Source: ID] tag, and every number it
    states (days, articles, percentages) appears in the retrieved text."""
    if not _CITATION_TAG_RE.search(response):
        return False
    body = _CITATION_TAG_RE.sub(" ", response)
    body = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in body)
    # Markdown list markers ("1. ", "2) ") are layout, not stated facts.
    body = _LIST_MARKER_RE.sub(" ", body)
    source_numbers = set(re.findall(r"\d+(?:\.\d+)?", blob))
    # Sources often spell numbers out ("five consecutive years").
    source_numbers.update(
        str(value) for word, value in _NUMBER_WORDS.items() if re.search(rf"\b{word}\b", blob)
    )
    return all(n in source_numbers for n in re.findall(r"\d+(?:\.\d+)?", body))


def validate_output(response: str, sources: list, query: str = "") -> bool:
    """Groundedness check against the retrieved text: enough shared wording,
    and no number that the sources (or the user's question) don't contain.

    Rule-based, so it can't catch a number that the sources use for a
    different rule. Ragas faithfulness (eval/run_ragas.py) measures that."""
    if not response or not str(response).strip():
        return False
    if not sources:
        return False
    blob_parts: list[str] = []
    for src in sources:
        if isinstance(src, dict):
            blob_parts.append(str(src.get("text") or src.get("id") or ""))
        else:
            blob_parts.append(str(src))
    blob = " ".join(blob_parts).lower()
    if not blob.strip():
        return False
    if _is_mostly_arabic(str(response)):
        return _arabic_answer_grounded(str(response), blob)
    if not _numbers_grounded(str(response), blob, query or ""):
        return False
    tokens = [t for t in re.findall(r"[a-zA-Z0-9_]{4,}", str(response).lower())]
    if not tokens:
        return True
    overlap = sum(1 for t in tokens if t in blob)
    no_answer = not _CITATION_TAG_RE.search(str(response)) and _NO_ANSWER_RE.search(str(response))
    threshold = _MIN_OVERLAP_NO_ANSWER if no_answer else _MIN_OVERLAP
    return overlap / len(tokens) >= threshold


def verify_citations(response: str, sources: list) -> bool:
    """Return True when every explicit source citation belongs to retrieved sources."""
    if not response:
        return True

    retrieved_ids = set()

    for source in sources or []:
        if isinstance(source, dict):
            source_ids = [source.get("id"), *(source.get("source_ids") or [])]
        else:
            source_ids = [source]

        for source_id in source_ids:
            if source_id:
                retrieved_ids.add(str(source_id).strip().lower())

    citation_pattern = re.compile(
        r"\[\s*source\s*:\s*([^\]]+)\]",
        re.IGNORECASE,
    )

    citations = citation_pattern.findall(str(response))

    if not citations:
        return True

    return all(
        citation.strip().lower() in retrieved_ids
        for citation in citations
    )

def _recent_hits(key: str, now: float, window_seconds: int) -> list[float]:
    return [t for t in _RATE_HITS.get(key, []) if now - t < window_seconds]


def is_rate_limited(key: str, limit: int, window_seconds: int = 60) -> bool:
    """True when the key has used up its window budget. Records nothing."""
    with _RATE_LOCK:
        return len(_recent_hits(key, time.time(), window_seconds)) >= limit


def check_rate_limit(user_id: str, limit: int = 30, window_seconds: int = 60) -> bool:
    """Record a hit and return True if the caller is within the window budget.

    In-memory, so the budget is per API process and resets on restart."""
    now = time.time()
    with _RATE_LOCK:
        if len(_RATE_HITS) >= _RATE_MAX_KEYS:
            # Made-up usernames must not grow this forever.
            for key in [k for k, hits in _RATE_HITS.items() if now - hits[-1] >= window_seconds]:
                del _RATE_HITS[key]
        hits = _recent_hits(user_id, now, window_seconds)
        if len(hits) >= limit:
            return False
        _RATE_HITS[user_id] = [*hits, now]
        return True
