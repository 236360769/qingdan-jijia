# -*- coding: utf-8 -*-
"""Locate engine files both from source and from a frozen desktop build."""
from __future__ import annotations

import sys
from pathlib import Path


def engine_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def parser_dir() -> Path:
    return engine_dir() / "vendor" / "parser"
