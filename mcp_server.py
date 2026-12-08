"""MCP server: exposes the resume tools to Claude Desktop, Claude Code, or any MCP client.

Run by the client, not by you. To test by hand, use the MCP Inspector (see the README steps).
"""
import os
import sys
from pathlib import Path

# MCP clients start this script from an unknown folder. Move to the project folder
# first, so relative paths (evals/jobs, cache/, .env) resolve, and imports work.
PROJECT_DIR = Path(__file__).resolve().parent
os.chdir(PROJECT_DIR)
sys.path.insert(0, str(PROJECT_DIR))

from mcp.server import MCPServer  # noqa: E402  (must come after chdir)

from resume_tools import ResumeTools  # noqa: E402

RESUME_PATH = os.environ.get("ATS_RESUME", "evals/resumes/real.docx")
tools = ResumeTools(RESUME_PATH)

mcp = MCPServer("ats-scorer")


@mcp.tool()
def list_jobs() -> list[str]:
    """List the IDs of all saved job postings."""
    return tools.list_jobs()


@mcp.tool()
def score_job(job_id: str) -> dict:
    """Score the user's resume against one saved job posting.

    Returns a 0-100 match score, required qualifications that are missing, and
    suggested resume edits. When the user asks which jobs fit best, score every
    job from list_jobs; job IDs alone are not enough to judge fit.
    job_id must be an ID from list_jobs.
    """
    return tools.score_job(job_id)


@mcp.tool()
def list_bullets() -> list[dict]:
    """List every bullet point in the user's resume, each with a bullet_id."""
    return tools.list_bullets()


@mcp.tool()
def rewrite_bullet(bullet_id: int, job_id: str) -> dict:
    """Rewrite one resume bullet to better match a job posting.

    Returns the rewrite, or an error if a guardrail found facts the resume does
    not support. Show accepted rewrites exactly as returned. If a rewrite is
    rejected, tell the user plainly; never write your own version instead.
    bullet_id comes from list_bullets; job_id comes from list_jobs.
    """
    return tools.rewrite_bullet(bullet_id, job_id)


if __name__ == "__main__":
    mcp.run()  # stdio transport: the client talks to this process over stdin/stdout