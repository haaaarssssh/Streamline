"""Pydantic schema for an incoming record. Licence fields are optional on purpose: a missing licence is a
policy decision for the licence gate, not a malformed record.
"""
from typing import Any

from pydantic import BaseModel, Field


class TestCase(BaseModel):
    __test__ = False
    input: list[Any]
    expected: Any


class RawRecord(BaseModel):
    instruction: str = Field(min_length=1)
    solution: str = Field(min_length=1)
    function_name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    tests: list[TestCase] = Field(min_length=1)
    source: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    license_id: str | None = None
    permitted_usage: list[str] | None = None
