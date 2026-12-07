#!/usr/bin/env python3
"""Repo-root convenience wrapper for skills/landing-page-factory-orchestrator/scripts/run-pipeline.py."""
import os
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "skills/landing-page-factory-orchestrator/scripts/run-pipeline.py"
os.execv(sys.executable, [sys.executable, str(TARGET), *sys.argv[1:]])
