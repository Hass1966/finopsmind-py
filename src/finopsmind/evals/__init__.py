"""Model evaluation: compare candidate LLMs on the same facts before promoting one."""

from .compare import QUESTIONS, EvalResult, capture_facts, compare, evaluate_model

__all__ = ["QUESTIONS", "EvalResult", "capture_facts", "compare", "evaluate_model"]
