"""Structured outlines the documents model must return."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Section(BaseModel):
    heading: Text
    paragraphs: list[str] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)


class ReportSpec(BaseModel):
    """A complete report."""

    title: Text
    subtitle: str = ""
    introduction: Text
    sections: list[Section] = Field(min_length=2, max_length=10)
    conclusion: Text


class Stat(BaseModel):
    value: str = Field(description="A short figure or word, such as 3x or 24/7")
    label: str = Field(description="What the value means")


class Slide(BaseModel):
    type: Literal["bullets", "stats", "conclusion"] = "bullets"
    title: Text
    bullets: list[str] = Field(default_factory=list)
    stats: list[Stat] = Field(default_factory=list)


class DeckSpec(BaseModel):
    """A complete presentation, without its title slide."""

    title: Text
    subtitle: str = ""
    slides: list[Slide] = Field(min_length=3, max_length=14)
