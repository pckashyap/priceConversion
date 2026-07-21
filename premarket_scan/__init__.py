"""Premarket sector-momentum scanner.

Pipeline flow:  News/Theme -> Sector Strength -> Leading Stocks -> Entry Setup
"""
from .pipeline import Pipeline, PipelineResult

__all__ = ["Pipeline", "PipelineResult"]
__version__ = "0.1.0"
