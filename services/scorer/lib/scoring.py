"""
Scoring logic for resume-to-JD matching.

Loads a job description from DynamoDB, matches candidate skills
against required/preferred lists, computes a weighted score,
and returns a full result dict ready for persistence.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# DynamoDB helpers
# ---------------------------------------------------------------------------

_dynamodb = boto3.resource("dynamodb")
# jd_id → (loaded_at, JD record). Entries expire after JD_CACHE_TTL seconds so
# editing the JD in DynamoDB takes effect on running tasks — no redeploy needed.
_jd_cache: dict[str, tuple[float, dict]] = {}
JD_CACHE_TTL = int(os.environ.get("JD_CACHE_TTL_SECONDS", "30"))


def load_job_description(table_name: str, jd_id: str = "default") -> dict:
    """Fetch a job description from DynamoDB, with a short in-process cache.

    Returns a dict with at least:
        required_skills  : list[str]
        preferred_skills : list[str]
        weights          : dict  (keys: required, preferred — both ints summing to 100)

    Falls back to sensible defaults if the item is missing.
    """
    cached = _jd_cache.get(jd_id)
    if cached and time.monotonic() - cached[0] < JD_CACHE_TTL:
        return cached[1]

    table = _dynamodb.Table(table_name)
    try:
        resp = table.get_item(Key={"jd_id": jd_id})
    except ClientError:
        logger.exception("Failed to read JD '%s' from %s", jd_id, table_name)
        return _default_jd()

    item = resp.get("Item")
    if item is None:
        logger.warning("JD '%s' not found in %s — using defaults", jd_id, table_name)
        return _default_jd()

    jd = {
        "jd_id": jd_id,
        "required_skills": _as_str_list(item.get("required_skills", [])),
        "preferred_skills": _as_str_list(item.get("preferred_skills", [])),
        "weights": {
            "required": int(item.get("weights", {}).get("required", 70)),
            "preferred": int(item.get("weights", {}).get("preferred", 30)),
        },
    }
    _jd_cache[jd_id] = (time.monotonic(), jd)
    return jd


def _default_jd() -> dict:
    """Fallback JD when the DynamoDB item is missing."""
    return {
        "jd_id": "default",
        "required_skills": ["python", "aws", "docker"],
        "preferred_skills": ["terraform", "ci/cd", "kubernetes"],
        "weights": {"required": 70, "preferred": 30},
    }


def _as_str_list(val: Any) -> list[str]:
    """Coerce a DynamoDB value to a plain list of strings."""
    if isinstance(val, set):
        return sorted(val)
    if isinstance(val, list):
        return [str(v) for v in val]
    return []


# ---------------------------------------------------------------------------
# Skill matching (case-insensitive)
# ---------------------------------------------------------------------------

def match_skills(
    candidate_skills: list[str],
    required: list[str],
) -> tuple[list[str], list[str]]:
    """Compare candidate skills against a target list.

    Returns (matched, missing) — both in original-case from *required*.
    """
    candidate_lower = {s.lower().strip() for s in candidate_skills}
    matched = [s for s in required if s.lower().strip() in candidate_lower]
    missing = [s for s in required if s.lower().strip() not in candidate_lower]
    return matched, missing


# ---------------------------------------------------------------------------
# Score calculation
# ---------------------------------------------------------------------------

def calculate_score(
    matched_required: list[str],
    total_required: list[str],
    matched_preferred: list[str],
    total_preferred: list[str],
    weights: dict,
) -> float:
    """Weighted score formula.

    score = (matched_req / total_req) × req_weight
          + (matched_pref / total_pref) × pref_weight

    Returns a float rounded to 2 decimals (0–100 scale).
    """
    req_ratio = len(matched_required) / len(total_required) if total_required else 0.0
    pref_ratio = len(matched_preferred) / len(total_preferred) if total_preferred else 0.0

    req_weight = weights.get("required", 70)
    pref_weight = weights.get("preferred", 30)

    score = req_ratio * req_weight + pref_ratio * pref_weight
    return round(score, 2)


def get_recommendation(score: float) -> str:
    """Map numeric score to a human-readable recommendation."""
    if score >= 70:
        return "Strong Match"
    if score >= 40:
        return "Potential Match"
    return "Weak Match"


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def score_resume(parsed_data: dict, job_description: dict) -> dict:
    """Score a single parsed resume against a job description.

    Parameters
    ----------
    parsed_data : dict
        Output of the Parser service.  Expected keys:
        resume_id, candidate_name, email, phone, skills
    job_description : dict
        From load_job_description().

    Returns
    -------
    dict  ready for DynamoDB put_item.
    """
    candidate_skills: list[str] = parsed_data.get("skills", [])
    required = job_description["required_skills"]
    preferred = job_description["preferred_skills"]
    weights = job_description["weights"]

    matched_req, missing_req = match_skills(candidate_skills, required)
    matched_pref, missing_pref = match_skills(candidate_skills, preferred)

    score = calculate_score(matched_req, required, matched_pref, preferred, weights)
    recommendation = get_recommendation(score)

    return {
        "resume_id": parsed_data["resume_id"],
        "candidate_name": parsed_data.get("candidate_name", "Unknown"),
        "email": parsed_data.get("email", ""),
        "phone": parsed_data.get("phone", ""),
        "score": score,
        "matched_required": matched_req,
        "matched_preferred": matched_pref,
        "missing_required": missing_req,
        "missing_preferred": missing_pref,
        "recommendation": recommendation,
        "jd_id": job_description.get("jd_id", "default"),
    }
