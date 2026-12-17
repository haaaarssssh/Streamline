"""Ek incoming record ka Pydantic schema. License fields jaan-boojh kar optional hain: license ka
na hona malformed record nahi hai, woh license gate ka policy decision hai.
"""
from typing import Any

from pydantic import BaseModel, Field


class TestCase(BaseModel):
    __test__ = False  # pytest ise test class na samjhe
    input: list[Any]
    expected: Any


class RawRecord(BaseModel):
    instruction: str = Field(min_length=1)
    solution: str = Field(min_length=1)
    # Sirf simple function name allowed (letters, numbers, underscore)
    function_name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
    tests: list[TestCase] = Field(min_length=1)
    source: str = Field(min_length=1)
    owner: str = Field(min_length=1)
    license_id: str | None = None
    permitted_usage: list[str] | None = None
