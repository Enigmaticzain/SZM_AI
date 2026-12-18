"""SZM AI: a part-first engineering assistant core."""

from .assembly import SzmAI, assemble, default_parts
from .benchmark import run_benchmark
from .contracts import Calculation, EngineeringRequest, Evidence, Part, PartResult

__all__ = [
    "SzmAI",
    "assemble",
    "default_parts",
    "run_benchmark",
    "Calculation",
    "EngineeringRequest",
    "Evidence",
    "Part",
    "PartResult",
]
