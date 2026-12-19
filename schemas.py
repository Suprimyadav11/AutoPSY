"""Pydantic request schemas."""
from __future__ import annotations

from pydantic import BaseModel, Field


class CaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    incident_date: str | None = None
    status: str = "In Progress"
    created_by: str | None = None


class CaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    incident_date: str | None = None
    status: str | None = None


class DemoCaseCreate(BaseModel):
    name: str | None = None


class QueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)


class ReportRequest(BaseModel):
    sections: list[str] | None = None
    query_ids: list[str] | None = None


class ContradictionUpdate(BaseModel):
    status: str = Field(pattern="^(Open|Under Review|Closed)$")


class ReverifyResponse(BaseModel):
    match: bool
    expected: str
    actual: str
    message: str
