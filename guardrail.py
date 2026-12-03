"""Guardrails for resume rewrites.

Two layers:
1. new_facts: a free, fast word check (numbers, tool names, job vocabulary).
2. honesty_check: an LLM judge for claims made in ordinary words.
"""
import re

from pydantic import BaseModel

TOKEN = r"[A-Za-z][A-Za-z0-9.+#]*"

STOPWORDS = {"that", "the", "a", "an", "and", "or", "of", "to", "in", "on", "for",
             "with", "by", "from", "as", "at", "it", "its", "is", "are", "this",
             "which", "who", "into", "across", "while", "their", "them"}


def tokens(text: str) -> list[str]:
    return [t.rstrip(".") for t in re.findall(TOKEN, text)]


def norm(t: str) -> str:
    t = t.lower()
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]  # "postmortems" -> "postmortem", "SLOs" -> "slo"
    return t


def new_facts(original: str, rewrite: str, resume: str, job: str,
              use_job_words: bool = False) -> list[str]:
    """Layer 1: flag new numbers, and terms that are capitalized or come from
    the job posting but appear nowhere in the résumé."""
    problems = []
    old_numbers = set(re.findall(r"\d+(?:\.\d+)?", original))
    for n in re.findall(r"\d+(?:\.\d+)?", rewrite):
        if n not in old_numbers:
            problems.append(f"number '{n}' not in the original bullet")
    resume_words = {norm(t) for t in tokens(resume)}
    job_words = {norm(t) for t in tokens(job)}
    for i, t in enumerate(tokens(rewrite)):
        low = norm(t)
        if low in resume_words or low in STOPWORDS:
            continue
        has_caps = any(c.isupper() for c in (t[1:] if i == 0 else t))
        if has_caps or (use_job_words and low in job_words):
            problems.append(f"term '{t}' not in the resume")
    return sorted(set(problems))


class HonestyCheck(BaseModel):
    unsupported_claims: list[str]


HONESTY_SYSTEM = """You check resume edits for honesty.
Compare a rewritten resume bullet with the original bullet and the full resume.
List every claim in the rewrite that neither supports: new skills, tools,
practices, responsibilities, scope, seniority (for example "led" instead of
"helped"), or results. Rewording the same fact is fine; return an empty list.
Report using the report_check tool."""


def honesty_check(original: str, rewrite: str, resume: str) -> list[str]:
    """Layer 2: one model call. Imported lazily so unit tests need no API."""
    from score import call_tool

    result = call_tool(
        HONESTY_SYSTEM,
        f"<resume>\n{resume}\n</resume>\n\n<original>\n{original}\n</original>"
        f"\n\n<rewrite>\n{rewrite}\n</rewrite>",
        "report_check", HonestyCheck)
    return result.unsupported_claims