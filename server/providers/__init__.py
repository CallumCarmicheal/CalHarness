"""The programs that can run the models. See base.py."""

from .base import AT_USE, LOAD, LOG, SLOTS, THINKS, TIMINGS, LLMError, Provider, ThinkSplitter, classify_error, inside
from .lmstudio import LMStudio
from .standard import Standard
from .strata import Strata

KINDS: tuple[type[Provider], ...] = (
    LMStudio,
    Strata,
    Standard,
)  # In this order they are asked whether it is them. The last one always is.

__all__ = [
    "AT_USE",
    "KINDS",
    "LOAD",
    "LOG",
    "SLOTS",
    "THINKS",
    "TIMINGS",
    "LLMError",
    "LMStudio",
    "Provider",
    "Standard",
    "Strata",
    "ThinkSplitter",
    "classify_error",
    "inside",
]
