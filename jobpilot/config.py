"""Loads config.yaml. JobPilot keeps everything in one home folder: the current one, or $JOBPILOT_HOME."""

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from . import JobPilotError

Platform = Literal["greenhouse", "lever", "ashby", "amazon", "manual"]
NEEDS_TOKEN = ("greenhouse", "lever", "ashby")


class ConfigError(JobPilotError):
    pass


class _Section(BaseModel):
    # forbid: a misspelled key should be an error, not silently ignored.
    # coerce: YAML reads an unquoted phone number as an int.
    model_config = ConfigDict(extra="forbid", coerce_numbers_to_str=True)


class Profile(_Section):
    name: str = ""
    email: str = ""
    phone: str = ""
    linkedin: str = ""
    github: str = ""
    years_of_experience: float | None = None
    target_roles: list[str] = []
    locations: list[str] = []
    open_to_remote: bool = True
    min_salary: dict[str, float] = {}


class Company(_Section):
    name: str
    platform: Platform = "manual"
    token: str | None = None
    website: str | None = None
    # Amazon only: what to search for. Default to the profile's target_roles and locations.
    queries: list[str] = []
    locations: list[str] = []

    @model_validator(mode="after")
    def _check_token(self):
        if self.platform in NEEDS_TOKEN and not self.token:
            raise ValueError(f"{self.name} needs a token. Run: jobpilot detect \"{self.name}\"")
        return self


class Config(_Section):
    profile: Profile = Profile()
    companies: list[Company] = []

    @model_validator(mode="after")
    def _finish(self):
        names = [c.name.lower() for c in self.companies]
        if repeated := {n for n in names if names.count(n) > 1}:
            raise ValueError(f"company listed twice: {', '.join(sorted(repeated))}")
        for c in self.companies:
            if c.platform == "amazon":
                c.queries = c.queries or self.profile.target_roles
                c.locations = c.locations or self.profile.locations
        return self


def home() -> Path:
    return Path(os.environ.get("JOBPILOT_HOME", ".")).resolve()


def load(path: Path) -> Config:
    if not path.exists():
        raise ConfigError(f"{path} not found. Copy config.example.yaml to config.yaml and fill it in.")
    try:
        return Config.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except yaml.YAMLError as e:
        raise ConfigError(f"{path.name} is not valid YAML: {e}") from e
    except ValidationError as e:
        problems = [f"  {'.'.join(map(str, x['loc'])) or 'file'}: {x['msg']}" for x in e.errors()]
        raise ConfigError(f"{path.name} has problems:\n" + "\n".join(problems)) from e
