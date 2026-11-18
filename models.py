from typing import Literal
from pydantic import BaseModel, Field


class RequirementCheck(BaseModel):
    requirement: str = Field(description="One qualification from the job description")
    kind: Literal["required", "nice_to_have"]
    status: Literal["met", "partial", "not_met"]
    evidence: str = Field(description="Resume text supporting the status, or 'none'")
    dealbreaker: bool = Field(
        description="True only for hard eligibility gates: location, work authorization, "
                    "security clearance, required license or certification, or a degree "
                    "requirement with no 'or equivalent experience' clause"
    )


class Assessment(BaseModel):
    """What the model returns. No score: code computes it."""
    requirements: list[RequirementCheck]
    matched: list[str] = Field(description="Qualifications the resume clearly shows")
    missing: list[str] = Field(description="REQUIRED qualifications not met")
    suggestions: list[str] = Field(description="Specific edits to the resume")
    reasoning: str = Field(description="Two or three sentences explaining the fit")


class ScoreResult(Assessment):
    """Assessment plus the score computed in Python."""
    score: int = Field(ge=0, le=100)
