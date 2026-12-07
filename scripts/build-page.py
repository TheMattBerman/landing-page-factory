#!/usr/bin/env python3
"""Repo-root convenience wrapper for skills/page-build/scripts/build-page.py."""
import os
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "skills/page-build/scripts/build-page.py"
os.execv(sys.executable, [sys.executable, str(TARGET), *sys.argv[1:]])
