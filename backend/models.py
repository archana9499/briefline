from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Evidence(Strict):
    segment: int
    quote: str

class Requirement(Strict):
    id: str
    title: str
    description: str
    category: Literal["Functional", "Non-functional"]
    priority: str | None
    evidence: list[Evidence]
    status: Literal["Confirmed", "Needs Clarification", "Unresolved"]
    approved: bool

class Question(Strict):
    id: str
    question: str
    reason: str
    requirement: str | None
    priority: Literal["High", "Medium", "Low"]
    status: Literal["Open", "Answered", "Dismissed"]
    evidence: list[Evidence]
    guideline_topic: str | None = None

class Analysis(Strict):
    summary: str
    objectives: list[str]
    requirements: list[Requirement]
    rules: list[str]
    constraints: list[str]
    dependencies: list[str]
    assumptions: list[str]
    acceptance: list[str]
    missing: list[str]
    contradictions: list[str]
    questions: list[Question]

class Section(Strict):
    key: str = Field(max_length=40)
    title: str = Field(max_length=120)
    text: str = Field(max_length=12000)

class Review(Strict):
    analysis: Analysis
    sections: list[Section] = Field(max_length=28)

EMPTY = Analysis(summary="", **{key: [] for key in Analysis.model_fields if key != "summary"}).model_dump()
INDUSTRIES = ["Manufacturing", "IT", "Retail", "Healthcare", "Finance", "Logistics", "Other"]
DEFAULT_SECTIONS = [
    ("summary", "Executive summary"), ("objectives", "Business objectives"),
    ("stakeholders", "Stakeholders"), ("scope", "Project scope"),
    ("functional", "Functional requirements"), ("nonfunctional", "Non-functional requirements"),
    ("rules", "Business rules"), ("constraints", "Constraints and dependencies"),
    ("assumptions", "Assumptions"), ("acceptance", "Acceptance criteria"),
    ("questions", "Outstanding questions"), ("traceability", "Requirement traceability"),
]
