import json
import sys
from docx import Document
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from parse import extract_text
from score import score
from guardrail import new_facts, honesty_check

load_dotenv()
client = anthropic.Anthropic()
MODEL = "claude-sonnet-5"
JOBS_DIR = Path("evals/jobs")
MAX_STEPS = 10
RESUME_PATH = sys.argv[1]
RESUME_TEXT = extract_text(RESUME_PATH)
LOG_PATH = Path("evals/rewrite_log.jsonl")


ATTEMPTS: dict[tuple[int, str], list[str]] = {}
MAX_TRIES = 2

SYSTEM = """You help a job seeker decide which saved job postings to pursue.
Use the tools to look at real data; never guess a score.
Do not score the same job twice. Finish with a short, direct answer.

Show rewrites exactly as the rewrite_bullet tool returned them.
If a tool rejected a rewrite or said to leave a bullet unchanged, say so
plainly. Never add skills the resume lacks, even with a caveat."""


REWRITE_SYSTEM = """Rewrite one resume bullet to better match a job posting.
Keep every fact the same: employers, titles, dates, numbers, tools and technologies.
You may reorder, tighten, and use the posting's wording for things the bullet already says.
Return only the rewritten bullet."""


# ---- Tools: plain functions ----
def list_jobs() -> list[str]:
    return [p.stem for p in sorted(JOBS_DIR.glob("*.txt"))]


def score_job(job_id: str) -> dict:
    path = JOBS_DIR / f"{job_id}.txt"
    if not path.exists():
        return {"error": f"Unknown job_id '{job_id}'. Call list_jobs for valid IDs."}
    r = score(RESUME_TEXT, path.read_text())
    return {"score": r.score, "missing": r.missing, "suggestions": r.suggestions[:3]}


def load_bullets(path: str) -> list[str]:
    """Return the résumé's bullet points: paragraphs formatted as a Word list."""
    if not path.endswith(".docx"):
        return [l.strip() for l in extract_text(path).splitlines() if len(l.strip()) > 60]
    bullets = []
    for p in Document(path).paragraphs:
        ppr = p._p.pPr
        is_list = ppr is not None and ppr.numPr is not None
        style = (p.style.name if p.style is not None else "").lower()
        if (is_list or style.startswith("list")) and p.text.strip():
            bullets.append(p.text.strip())
    return bullets


BULLETS = load_bullets(RESUME_PATH)


def list_bullets() -> list[dict]:
    return [{"bullet_id": i, "text": b} for i, b in enumerate(BULLETS, 1)]

def log_attempt(**row) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a") as f:
        f.write(json.dumps(row) + "\n")


def rewrite_bullet(bullet_id: int, job_id: str) -> dict:
    if not 1 <= bullet_id <= len(BULLETS):
        return {"error": f"Unknown bullet_id {bullet_id}. Call list_bullets for valid IDs."}
    path = JOBS_DIR / f"{job_id}.txt"
    if not path.exists():
        return {"error": f"Unknown job_id '{job_id}'. Call list_jobs for valid IDs."}

    key = (bullet_id, job_id)
    rejected = ATTEMPTS.setdefault(key, [])
    if len(rejected) >= MAX_TRIES:
        return {"error": f"Bullet {bullet_id} was rejected {MAX_TRIES} times for this job. "
                         "Leave it unchanged and tell the user why."}

    bullet, job = BULLETS[bullet_id - 1], path.read_text()
    feedback = ""
    if rejected:
        feedback = ("\n\nEarlier rewrites were rejected for adding: "
                    + "; ".join(rejected[-1:]) + ". Do not add these or anything similar.")
    resp = client.messages.create(
        model=MODEL, max_tokens=2000, system=REWRITE_SYSTEM,
        messages=[{"role": "user", "content":
            f"<job>\n{job}\n</job>\n\n<bullet>\n{bullet}\n</bullet>{feedback}"}],
    )
    rewrite = "\n".join(b.text for b in resp.content if b.type == "text").strip()
    problems = (new_facts(bullet, rewrite, RESUME_TEXT, job)
                or honesty_check(bullet, rewrite, RESUME_TEXT))

    log_attempt(bullet_id=bullet_id, job=f"{job_id}.txt", original=bullet,
                rewrite=rewrite, problems=problems)
    if problems:
        rejected.append("; ".join(problems))
        return {"error": "Rewrite rejected by guardrail: " + "; ".join(problems)
                         + ". Try again without adding facts the resume does not support."}
    return {"original": bullet, "rewrite": rewrite}


TOOL_FUNCS = {"list_jobs": list_jobs, "score_job": score_job,
              "list_bullets": list_bullets, "rewrite_bullet": rewrite_bullet}

# ---- Tool descriptions: what the model sees ----
TOOLS = [
    {
        "name": "list_jobs",
        "description": "List the IDs of all saved job postings.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "score_job",
        "description": (
            "Score the user's resume against one saved job posting. Returns a 0-100 "
            "match score, required qualifications that are missing, and suggested "
            "resume edits. Each call is slow and costs money."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"job_id": {"type": "string", "description": "An ID from list_jobs"}},
            "required": ["job_id"],
        },
    },
    {
        "name": "list_bullets",
        "description": "List every bullet point in the user's resume, each with a bullet_id.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "rewrite_bullet",
        "description": (
            "Rewrite one resume bullet to better match a job posting. Returns the "
            "rewrite, or an error if the rewrite added facts the resume does not support."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "bullet_id": {"type": "integer", "description": "An ID from list_bullets"},
                "job_id": {"type": "string", "description": "An ID from list_jobs"},
            },
            "required": ["bullet_id", "job_id"],
        },
    },
]


def run(goal: str) -> None:
    messages = [{"role": "user", "content": goal}]
    for step in range(1, MAX_STEPS + 1):
        resp = client.messages.create(
            model=MODEL, max_tokens=8000, system=SYSTEM, tools=TOOLS, messages=messages,
        )
        # Send back everything the model produced, including thinking blocks.
        messages.append({"role": "assistant", "content": resp.content})

        if resp.stop_reason != "tool_use":
            print("\n=== Final answer ===")
            print("\n".join(b.text for b in resp.content if b.type == "text"))
            return

        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            print(f"step {step}: {block.name}({block.input})")
            try:
                output = TOOL_FUNCS[block.name](**block.input)
                print(f"   -> {json.dumps(output)[:150]}")
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": json.dumps(output)})
            except Exception as e:  # report tool failures to the model; don't crash
                print(f"   -> TOOL ERROR: {e}")
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": f"Tool error: {e}", "is_error": True})
        messages.append({"role": "user", "content": results})

    print(f"\nStopped: reached MAX_STEPS ({MAX_STEPS}) without a final answer.")


if __name__ == "__main__":
    goal = sys.argv[2] if len(sys.argv) > 2 else (
        "Rewrite my 3 strongest bullets to fit job 04_backend_go_kubernetes_kafka as well as possible.")
    run(goal)