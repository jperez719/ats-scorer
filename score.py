import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from pydantic import ValidationError
from anthropic import transform_schema

from models import Assessment, ScoreResult
from parse import extract_text

load_dotenv()  # reads ANTHROPIC_API_KEY from .env
client = anthropic.Anthropic()

SYSTEM = """You are an experienced recruiter and ATS reviewer.
Assess the resume against the job description as a checklist.

1. List every qualification. Items under required qualifications are
   kind=required; items under nice to have are kind=nice_to_have.
2. Mark each one, using only the resume as evidence:
   - met: clear evidence in the resume
   - partial: closely related experience, or listed as a skill with no evidence of use
   - not_met: no evidence
3. When a requirement offers alternatives ("X or Y", "or similar"),
   it is met if the resume shows any of them, including similar tools.
4. Put only REQUIRED items that are not met in `missing`.
5. Soft skills and ways of working (Agile, communication, collaboration,
   passion, fast-paced environments) are kind=nice_to_have. If the resume
   lacks the keyword, mention it in `suggestions` instead.
6. Mark dealbreaker=true only for hard eligibility gates (see the field
   description). Everything else is dealbreaker=false.

Only use facts present in the resume. Never invent experience.
Report your result using the report_score tool."""

TOOL = {
    "name": "report_score",
    "description": "Report the resume assessment",
    "strict": True,
    "input_schema": transform_schema(Assessment),
}


def score(resume: str, job: str, retries: int = 1) -> ScoreResult:
    last_error = None
    for attempt in range(retries + 1):
        response = client.messages.create(
            model="claude-sonnet-5",
            max_tokens=8000,  # thinking counts toward this cap
            system=SYSTEM,
            tools=[TOOL],
            tool_choice={"type": "tool", "name": "report_score"},
            messages=[{
                "role": "user",
                "content": f"<resume>\n{resume}\n</resume>\n\n<job>\n{job}\n</job>",
            }],
        )
        print("tokens in/out:", response.usage.input_tokens, response.usage.output_tokens)

        block = next((b for b in response.content if b.type == "tool_use"), None)
        if block is None:
            last_error = f"no tool_use block (stop_reason={response.stop_reason})"
            print(f"attempt {attempt + 1}: {last_error}")
            continue
        try:
            return to_result(Assessment.model_validate(block.input))
        except ValidationError as e:
            last_error = e
            print(f"attempt {attempt + 1}: output failed validation:\n{e}")
    raise RuntimeError(f"No valid result after {retries + 1} attempts: {last_error}")


POINTS = {"met": 1.0, "partial": 0.5, "not_met": 0.0}
GATE_CAP = 69  # a failed gate means "not strong" until you resolve it


def to_result(a: Assessment) -> ScoreResult:
    skills = [r for r in a.requirements if r.kind == "required" and not r.dealbreaker]
    gates = [r for r in a.requirements if r.kind == "required" and r.dealbreaker]
    if not skills:
        raise ValueError("model found no required qualifications")
    points = sum(POINTS[r.status] for r in skills)
    score = round(100 * points / len(skills))
    if any(g.status == "not_met" for g in gates):
        score = min(score, GATE_CAP)
    return ScoreResult(**a.model_dump(), score=score)


def print_report(result: ScoreResult) -> None:
    print(f"\nMatch score: {result.score}/100\n")
    print(result.reasoning, "\n")
    sections = [
        ("Matched", result.matched),
        ("Missing", result.missing),
        ("Suggestions", result.suggestions),
    ]
    for title, items in sections:
        print(f"{title}:")
        for item in items:
            print(f"  - {item}")
        print()


def save_result(result: ScoreResult, resume_path: str, job_path: str) -> Path:
    out_dir = Path("output")
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"{Path(resume_path).stem}__{Path(job_path).stem}.json"
    path.write_text(result.model_dump_json(indent=2))
    return path


if __name__ == "__main__":
    resume_path, job_path = sys.argv[1], sys.argv[2]
    result = score(extract_text(resume_path), extract_text(job_path))
    print_report(result)
    print("saved to", save_result(result, resume_path, job_path))
