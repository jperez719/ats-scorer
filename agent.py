"""A hand-written agent loop over the resume tools.

Usage:
  python agent.py path/to/resume.docx "Which 2 saved jobs fit me best?"

The tools themselves live in resume_tools.py, shared with mcp_server.py.
This file only holds the agent's instructions, the tool descriptions the
model reads, and the loop.
"""
import json
import sys

import anthropic
from dotenv import load_dotenv

from resume_tools import ResumeTools

load_dotenv()
client = anthropic.Anthropic()
MODEL = "claude-sonnet-5"
MAX_STEPS = 10

SYSTEM = """You help a job seeker decide which saved job postings to pursue.
Use the tools to look at real data; never guess a score.
Do not score the same job twice. Finish with a short, direct answer.

Show rewrites exactly as the rewrite_bullet tool returned them.
If a tool rejected a rewrite or said to leave a bullet unchanged, say so
plainly. Never add skills the resume lacks, even with a caveat."""

if len(sys.argv) < 2:
    sys.exit('Usage: python agent.py path/to/resume.docx ["your goal"]')

tools = ResumeTools(sys.argv[1])

TOOL_FUNCS = {
    "list_jobs": tools.list_jobs,
    "score_job": tools.score_job,
    "list_bullets": tools.list_bullets,
    "rewrite_bullet": tools.rewrite_bullet,
}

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
        "Which 2 of my saved jobs am I the best fit for, and why? "
        "For the best one, list the 3 most important resume changes.")
    run(goal)