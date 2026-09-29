import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from pydantic import ValidationError

from models import ScoreResult
from parse import extract_text

load_dotenv()  # reads ANTHROPIC_API_KEY from .env
client = anthropic.Anthropic()

SYSTEM = """You are an experienced recruiter and ATS reviewer.
Compare the resume to the job description.
Give a match score from 0 to 100, the top 5 matching qualifications,
the top 5 missing keywords or skills, and 3 specific resume edits.
Only use facts present in the resume. Never invent experience.
Report your result using the report_score tool."""

TOOL = {
    "name": "report_score",
    "description": "Report the resume match result",
    "input_schema": ScoreResult.model_json_schema(),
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
            return ScoreResult.model_validate(block.input)
        except ValidationError as e:
            last_error = e
            print(f"attempt {attempt + 1}: output failed validation:\n{e}")
    raise RuntimeError(f"No valid result after {retries + 1} attempts: {last_error}")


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
