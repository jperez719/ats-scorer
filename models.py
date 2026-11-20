from typing import Literal
from pydantic import BaseModel, Field

Status = Literal["met", "partial", "not_met"]
Kind = Literal["required", "nice_to_have"]


# --- Step 1: what the model extracts from a job posting (cached per job) ---
class JobRequirement(BaseModel):
    requirement: str = Field(description="One qualification from the job description")
    kind: Kind
    dealbreaker: bool = Field(
        description="True only for hard eligibility gates: location, work authorization, "
                    "security clearance, required license or certification, or a degree "
                    "requirement with no 'or equivalent experience' clause"
    )


class RequirementList(BaseModel):
    requirements: list[JobRequirement]


# --- Step 2: what the model returns when judging a resume against that list ---
class Judgment(BaseModel):
    number: int = Field(description="The requirement's number from the list")
    evidence: str = Field(description="The strongest supporting resume text, quoted, or 'none'")
    status: Status


class Judgments(BaseModel):
    judgments: list[Judgment]
    matched: list[str] = Field(description="Qualifications the resume clearly shows")
    missing: list[str] = Field(description="REQUIRED qualifications not met")
    suggestions: list[str] = Field(description="Specific edits to the resume")
    reasoning: str = Field(description="Two or three sentences explaining the fit")


# --- Combined result (same shape as before, so eval.py and the scripts still work) ---
class RequirementCheck(BaseModel):
    requirement: str
    kind: Kind
    dealbreaker: bool
    evidence: str
    status: Status


class Assessment(BaseModel):
    requirements: list[RequirementCheck]
    matched: list[str]
    missing: list[str]
    suggestions: list[str]
    reasoning: str


class ScoreResult(Assessment):
    score: int = Field(ge=0, le=100)
