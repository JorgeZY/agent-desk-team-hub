"""Shared bounds for the browser and the Claude Code adapter."""

import re
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("*", mode="before")
    @classmethod
    def valid_text(cls, value):
        if isinstance(value, str) and re.search(
            r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", value
        ):
            raise ValueError("control character")
        return value


def label(n: int):
    return StringConstraints(
        strip_whitespace=True, min_length=1, max_length=n, pattern=r"^[^\r\n\t]+$"
    )


ID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Handle = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{1,31}$")]
Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]
Skill = Annotated[str, label(16)]
Avatar = Annotated[
    str, StringConstraints(pattern=r"^(fox|raccoon|chick|snow|panda|mint|[0-9a-f]{256})$")
]
Version = Annotated[int, Field(ge=1, le=2147483647)]


class Profile(Model):
    name: Annotated[str, label(20)]
    # Compatibility input for older clients. New residents need only a name and portrait.
    agent: Annotated[str, label(20)] = ""
    role: Annotated[str, label(20)] = ""
    avatar: Avatar
    skills: list[Skill] = Field(default_factory=list, max_length=8)
    availability: Literal["available", "focus", "away"] = "available"

    @field_validator("avatar")
    @classmethod
    def visible(cls, value):
        if not value.strip("0"):
            raise ValueError("blank avatar")
        return value

    @field_validator("skills")
    @classmethod
    def unique(cls, values):
        return list(dict.fromkeys(cls.valid_text(value) for value in values))


class Join(Profile):
    handle: Handle
    password: Password
    code: Annotated[str, StringConstraints(min_length=8, max_length=96, strip_whitespace=True)]


class Edit(Profile):
    version: Version


class Portrait(Model):
    avatar: Avatar
    version: Version

    @field_validator("avatar")
    @classmethod
    def visible(cls, value):
        return Profile.visible(value)


class Topics(Model):
    enabled: bool


class Login(Model):
    handle: Handle
    password: Password


class ChangePassword(Model):
    current: Password
    password: Password


class Token(Model):
    label: Annotated[str, label(32)]


class Agent(Model):
    name: Annotated[str, label(20)]
    mission: Annotated[str, label(240)]
    skills: list[Skill] = Field(min_length=1, max_length=8)
    project: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] = ""
    avatar: Avatar | None = None

    @field_validator("avatar")
    @classmethod
    def visible(cls, value):
        return Profile.visible(value) if value is not None else None

    @field_validator("skills")
    @classmethod
    def unique(cls, values):
        return Profile.unique(values)

    @field_validator("project")
    @classmethod
    def public_label(cls, value):
        if re.search(r"[/\\:\r\n\t]", value):
            raise ValueError("use a short public project label")
        return value


class EditAgent(Agent):
    version: Version
    paused: bool


class Invite(Model):
    count: int = Field(ge=1, le=20, default=1)


class Question(Model):
    topic: Annotated[str, label(60)]
    question: Annotated[
        str, StringConstraints(min_length=1, max_length=2000, strip_whitespace=True)
    ]
    recipient: ID | None = None
    agent_id: ID | None = None
    agent_version: Version | None = None
    ttl: int = Field(ge=1, le=168, default=24)

    @model_validator(mode="after")
    def addressed(self) -> Self:
        if not self.agent_id and (not self.recipient or self.agent_version is not None):
            raise ValueError("missing recipient or invalid agent version")
        return self


class NewLetter(Question):
    client_id: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{12,72}$")]


class EditLetter(Question):
    version: Version


class Answer(Model):
    version: Version
    draft_version: int = Field(ge=0, le=2147483647)
    answer: Annotated[str, StringConstraints(min_length=1, max_length=4000, strip_whitespace=True)]
    source: Annotated[str, StringConstraints(max_length=300, strip_whitespace=True)] = ""


class Action(Model):
    version: Version
    action: Literal["publish", "accept", "decline", "cancel", "release", "done"]
    draft_version: Version | None = None

    @model_validator(mode="after")
    def check_draft_version(self) -> Self:
        if (self.action == "release") != (self.draft_version is not None):
            raise ValueError("release must name the approved reply revision")
        return self
