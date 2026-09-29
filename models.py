from pydantic import BaseModel, Field


class ScoreResult(BaseModel):
    score: int = Field(ge=0, le=100, description="Overall match, 0-100")
    matched: list[str] = Field(description="Qualifications the resume clearly shows")
    missing: list[str] = Field(description="Required skills or keywords not found")
    suggestions: list[str] = Field(description="Specific edits to the resume")
    reasoning: str = Field(description="Two or three sentences explaining the score")
