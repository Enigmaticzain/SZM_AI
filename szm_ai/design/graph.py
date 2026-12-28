"""Goal-directed, unit-typed arithmetic DAG. Only trusted Python builds rules."""
from dataclasses import dataclass
from graphlib import TopologicalSorter, CycleError
from math import isfinite
from typing import Callable

from ..contracts import Calculation
from ..units import Quantity, dimension

MAX_NODES = 96


class Missing(ValueError):
    def __init__(self, *names):
        self.names = names
        super().__init__("Please specify " + ", ".join(names) + ".")


class Conflict(ValueError):
    pass


class Inconclusive(ValueError):
    pass


@dataclass(frozen=True)
class Rule:
    unit: str
    formula: str
    inputs: dict[str, str]
    calculate: Callable[..., float]


class Graph:
    """A graph belongs to a single model. Reusing it after set() is optional."""

    def __init__(self, inputs: dict[str, Quantity]):
        self.inputs = {}
        self.rules: dict[str, Rule] = {}
        self.trace: list[Calculation] = []
        self._cache = {}
        self.executed = []
        for name, quantity in inputs.items():
            self.set(name, quantity)

    def set(self, name: str, quantity: Quantity):
        if name in self.rules or not isfinite(quantity.value):
            raise ValueError(f"Invalid input {name}")
        if name in self.inputs and self.inputs[name].unit != quantity.unit:
            raise ValueError(f"Expected {self.inputs[name].unit} for {name}")
        self.inputs[name] = quantity
        self.trace = []
        self._limit()

    def _limit(self):
        if len(self.inputs) + len(self.rules) > MAX_NODES:
            raise ValueError("Calculation graph exceeds node limit")

    def add(self, name, unit, formula, dependencies, calculate):
        if name in self.inputs or name in self.rules:
            raise ValueError(f"Duplicate producer for {name}")
        inputs = dict(item.split(":") for item in dependencies.split())
        for symbol in (unit, *inputs.values()):
            if symbol != "count":
                dimension(symbol)
        self.rules[name] = Rule(unit, formula, inputs, calculate)
        self._limit()

    def run(self, *goals: str) -> dict[str, float]:
        """Select only ancestors, type-check edges and reject cycles before arithmetic."""
        pending, selected, missing = list(goals), {}, set()
        self.trace, self.executed = [], []
        while pending:
            key = pending.pop()
            if key in selected or key in self.inputs:
                continue
            if key not in self.rules:
                missing.add(key)
                continue
            deps = self.rules[key].inputs
            selected[key] = deps
            for dep, unit in deps.items():
                producer = self.inputs.get(dep) or self.rules.get(dep)
                if producer and producer.unit != unit:
                    raise ValueError(f"{key} requires {dep} in {unit}, got {producer.unit}")
                pending.append(dep)
        try:
            order = list(TopologicalSorter(selected).static_order())
        except CycleError as exc:
            raise ValueError("Circular calculation dependency") from exc
        if missing:
            raise Missing(*sorted(missing))

        values = {name: q.value for name, q in self.inputs.items()}
        for key in order:
            if key in values:
                continue
            rule = self.rules[key]
            args = {k: values[k] for k in rule.inputs}
            if key not in self._cache or self._cache[key].inputs != args:
                result = rule.calculate(*args.values())
                if not isfinite(result):
                    raise Inconclusive(f"Non-finite result for {key}")
                self._cache[key] = Calculation(key, rule.formula, result, rule.unit, args)
                self.executed.append(key)
            calc = self._cache[key]
            values[key] = calc.result
            self.trace.append(calc)
        return values
