"""The resume tools, in one place.

Both front ends use this module:
- agent.py      -> your own agent loop
- mcp_server.py -> any MCP client (Claude Desktop, Claude Code)
Fix a bug or tighten a guardrail here and both get it.
"""
import json
from pathlib import Path

import anthropic
from docx import Document
from dotenv import load_dotenv

from guardrail import honesty_check, new_facts
from parse import extract_text
from score import score

load_dotenv()

MODEL = "claude-sonnet-5"
JOBS_DIR = Path("evals/jobs")
LOG_PATH = Path("evals/rewrite_log.jsonl")
MAX_TRIES = 2

REWRITE_SYSTEM = """Rewrite one resume bullet to better match a job posting.
Keep every fact the same: employers, titles, dates, numbers, tools and technologies.
You may reorder, tighten, and use the posting's wording for things the bullet already says.
Return only the rewritten bullet."""


def load_bullets(path: str) -> list[str]:
    """Return the resume's bullet points: paragraphs formatted as a Word list."""
    if not str(path).endswith(".docx"):
        return [l.strip() for l in extract_text(path).splitlines() if len(l.strip()) > 60]
    bullets = []
    for p in Document(path).paragraphs:
        ppr = p._p.pPr
        is_list = ppr is not None and ppr.numPr is not None
        style = (p.style.name if p.style is not None else "").lower()
        if (is_list or style.startswith("list")) and p.text.strip():
            bullets.append(p.text.strip())
    return bullets


class ResumeTools:
    def __init__(self, resume_path: str):
        self.resume_text = extract_text(resume_path)
        self.bullets = load_bullets(resume_path)
        self.attempts: dict[tuple[int, str], list[str]] = {}
        self.client = anthropic.Anthropic()

    def list_jobs(self) -> list[str]:
        return [p.stem for p in sorted(JOBS_DIR.glob("*.txt"))]

    def score_job(self, job_id: str) -> dict:
        path = JOBS_DIR / f"{job_id}.txt"
        if not path.exists():
            return {"error": f"Unknown job_id '{job_id}'. Call list_jobs for valid IDs."}
        r = score(self.resume_text, path.read_text())
        return {"score": r.score, "missing": r.missing, "suggestions": r.suggestions[:3]}

    def list_bullets(self) -> list[dict]:
        return [{"bullet_id": i, "text": b} for i, b in enumerate(self.bullets, 1)]

    def rewrite_bullet(self, bullet_id: int, job_id: str) -> dict:
        if not 1 <= bullet_id <= len(self.bullets):
            return {"error": f"Unknown bullet_id {bullet_id}. Call list_bullets for valid IDs."}
        path = JOBS_DIR / f"{job_id}.txt"
        if not path.exists():
            return {"error": f"Unknown job_id '{job_id}'. Call list_jobs for valid IDs."}

        rejected = self.attempts.setdefault((bullet_id, job_id), [])
        if len(rejected) >= MAX_TRIES:
            return {"error": f"Bullet {bullet_id} was rejected {MAX_TRIES} times for this job. "
                             "Leave it unchanged and tell the user why."}

        bullet, job = self.bullets[bullet_id - 1], path.read_text()
        feedback = ""
        if rejected:
            feedback = ("\n\nEarlier rewrites were rejected for adding: " + rejected[-1]
                        + ". Do not add these or anything similar.")
        resp = self.client.messages.create(
            model=MODEL, max_tokens=2000, system=REWRITE_SYSTEM,
            messages=[{"role": "user", "content":
                f"<job>\n{job}\n</job>\n\n<bullet>\n{bullet}\n</bullet>{feedback}"}],
        )
        rewrite = "\n".join(b.text for b in resp.content if b.type == "text").strip()

        # Layer 1 (free): new numbers and capitalized tool names.
        # Layer 2 (one model call): meaning-level claims. Runs only if layer 1 passes.
        problems = (new_facts(bullet, rewrite, self.resume_text, job, use_job_words=False)
                    or honesty_check(bullet, rewrite, self.resume_text))
        self._log(bullet_id=bullet_id, job=f"{job_id}.txt", original=bullet,
                  rewrite=rewrite, problems=problems)
        if problems:
            rejected.append("; ".join(problems))
            return {"error": "Rewrite rejected by guardrail: " + "; ".join(problems)
                             + ". Try again without adding facts the resume does not support."}
        return {"original": bullet, "rewrite": rewrite}

    def _log(self, **row) -> None:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a") as f:
            f.write(json.dumps(row) + "\n")