"""Settings live in configs/*.yml. Code holds no numbers that describe the world, the engine or the study."""

from __future__ import annotations

import copy
from functools import cache

import yaml

from .paths import CONFIG


@cache
def _load(name: str) -> dict:
    return yaml.safe_load((CONFIG / f"{name}.yml").read_text(encoding="utf-8"))


def world() -> dict:
    return copy.deepcopy(_load("world"))


def actions() -> dict:
    return copy.deepcopy(_load("actions"))


def platform() -> dict:
    return copy.deepcopy(_load("platform"))


def lab() -> dict:
    return copy.deepcopy(_load("lab"))
