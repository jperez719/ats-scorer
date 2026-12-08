import hashlib
import sys
from pathlib import Path

import anthropic
from anthropic import transform_schema
from dotenv import load_dotenv
from pydantic import ValidationError

from models import (Assessment, JobRequirement, Judgments, RequirementCheck,
                    RequirementList, ScoreResult)
from parse import extract_text

load_dotenv()
client = anthropic.Anthropic()
MODEL = "claude-sonnet-5"
CACHE_DIR = Path("cache/requirements")

EXTRACT_SYSTEM = """You extract qualifications from a job description.

1. List every qualification, one per item, in the posting's own words.
   Do not merge separate items or split one item into several.
2. Items the posting presents as required, minimum or "must have" are
   kind=required. Items presented as preferred, bonus or nice to have are
   kind=nice_to_have.
3. Soft skills and ways of working (Agile, communication, collaboration,
   passion, fast-paced environments) are kind=nice_to_have.
4. Mark dealbreaker=true only for hard eligibility gates (see the field
   description). Everything else is dealbreaker=false.
Report the list using the report_requirements tool."""

JUDGE_SYSTEM = """You are an experienced recruiter and ATS reviewer.
Judge the resume against the numbered list of job requirements.
Return exactly one judgment per requirement, using its number.

For each requirement, first quote the strongest supporting resume text
in `evidence`, then choose its status:
- met: a work-experience bullet shows the candidate doing it, at the
  level asked. Words like "strong", "deep", "expert" or "leading"
  need evidence of that depth or ownership, not just use.
- partial: listed only in a skills section, done at a lower level than
  asked (took part rather than led), or a closely related skill.
- not_met: nothing in the resume supports it.
For years-of-experience requirements, count only roles where the work
clearly matches; related roles make it partial.
When a requirement offers alternatives or examples ("X or Y", "or similar",
"such as", "e.g.", "like"), it is met if the resume shows any of them or a
tool that serves the same purpose.

Put only REQUIRED items that are not met in `missing`. If the resume lacks
a keyword the posting uses, mention it in `suggestions`.
Only use facts present in the resume. Never invent experience.
Report your result using the report_judgments tool."""


def call_tool(system, user, tool_name, model_cls, check=None, retries=1):
    """Force one tool call, validate it, and retry once if it is unusable."""
    tool = {
        "name": tool_name,
        "description": f"Report the {tool_name.removeprefix('report_')}",
        "strict": True,
        "input_schema": transform_schema(model_cls),
    }
    last_error = None
    for attempt in range(retries + 1):
        response = client.messages.create(
            model=MODEL,
            max_tokens=8000,
            system=system,
            tools=[tool],
            tool_choice={"type": "tool", "name": tool_name},
            messages=[{"role": "user", "content": user}],
        )
        print(f"{tool_name} tokens in/out:",
              response.usage.input_tokens, response.usage.output_tokens, file=sys.stderr)
        block = next((b for b in response.content if b.type == "tool_use"), None)
        if block is None:
            last_error = f"no tool_use block (stop_reason={response.stop_reason})"
        else:
            try:
                result = model_cls.model_validate(block.input)
                last_error = check(result) if check else None
                if last_error is None:
                    return result
            except ValidationError as e:
                last_error = e
        print(f"attempt {attempt + 1}: {last_error}", file=sys.stderr)
    raise RuntimeError(f"No valid result after {retries + 1} attempts: {last_error}")


def extract_requirements(job: str) -> list[JobRequirement]:
    """Step 1: runs once per job posting, then is read from the cache."""
    key = hashlib.sha256((EXTRACT_SYSTEM + job).encode()).hexdigest()[:16]
    path = CACHE_DIR / f"{key}.json"
    if path.exists():
        return RequirementList.model_validate_json(path.read_text()).requirements

    def check(r: RequirementList):
        if not any(q.kind == "required" and not q.dealbreaker for q in r.requirements):
            return "no required qualifications found"

    result = call_tool(EXTRACT_SYSTEM, f"<job>\n{job}\n</job>",
                       "report_requirements", RequirementList, check)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2))
    return result.requirements


def judge(resume: str, reqs: list[JobRequirement]) -> Judgments:
    """Step 2: runs for every resume, always against the same list."""
    numbered = "\n".join(f"{i}. [{q.kind}] {q.requirement}"
                         for i, q in enumerate(reqs, 1))

    def check(r: Judgments):
        got = sorted(j.number for j in r.judgments)
        if got != list(range(1, len(reqs) + 1)):
            return f"expected judgments 1-{len(reqs)}, got {got}"

    return call_tool(
        JUDGE_SYSTEM,
        f"<resume>\n{resume}\n</resume>\n\n<requirements>\n{numbered}\n</requirements>",
        "report_judgments", Judgments, check)


POINTS = {"met": 1.0, "partial": 0.5, "not_met": 0.0}
GATE_CAP = 69


def to_result(a: Assessment) -> ScoreResult:
    skills = [r for r in a.requirements if r.kind == "required" and not r.dealbreaker]
    gates = [r for r in a.requirements if r.kind == "required" and r.dealbreaker]
    points = sum(POINTS[r.status] for r in skills)
    score = round(100 * points / len(skills))
    if any(g.status == "not_met" for g in gates):
        score = min(score, GATE_CAP)
    return ScoreResult(**a.model_dump(), score=score)


def score(resume: str, job: str) -> ScoreResult:
    reqs = extract_requirements(job)
    judged = judge(resume, reqs)
    by_number = {j.number: j for j in judged.judgments}
    checks = [
        RequirementCheck(**q.model_dump(),
                         evidence=by_number[i].evidence, status=by_number[i].status)
        for i, q in enumerate(reqs, 1)
    ]
    return to_result(Assessment(requirements=checks, matched=judged.matched,
                                missing=judged.missing, suggestions=judged.suggestions,
                                reasoning=judged.reasoning))


def print_report(result: ScoreResult) -> None:
    print(f"\nMatch score: {result.score}/100\n")
    print(result.reasoning, "\n")
    for title, items in [("Matched", result.matched), ("Missing", result.missing),
                         ("Suggestions", result.suggestions)]:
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