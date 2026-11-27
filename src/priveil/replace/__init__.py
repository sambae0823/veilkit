"""Replacement: keyed fakes, consistent mapping and level application (owner: core)."""

from priveil.replace.levels import LEVELS, apply_level
from priveil.replace.mapping import Mapper

__all__ = ["LEVELS", "Mapper", "apply_level"]
