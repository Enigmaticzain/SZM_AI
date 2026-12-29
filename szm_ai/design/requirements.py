"""Conservative clause grammar. Unknown clauses block a positive conclusion."""
from dataclasses import dataclass, field
import math
import re

from ..units import NUMBER_PATTERN, Quantity, canonical_quantity, dimension, normalize_expression
from .graph import Conflict, Missing

UNITS = {
    **dict.fromkeys("length width depth pitch_x pitch_y hole bolt changed_hole cap floor "
                    "bore pin clearance span offset min_diameter max_thickness".split(), "mm"),
    "target": "%", "density": "kg/m^3", "voltage": "V", "current": "A", "duration": "s",
    "load": "N", "speed": "rpm", "power": "W", "limit": "K", "weight_limit": "kg",
}
Q = rf"({NUMBER_PATTERN})\s*([A-Za-z%][A-Za-z0-9/^]*)"
L = rf"({NUMBER_PATTERN})\s*(mm|cm|m|in|ft|inches)?"
FAMILIES = {
    "plate": r"\bplate\b",
    "fit": r"\b(?:nominal fit|radial clearance|dimensional fit|(?:hole|bore) fit)\b",
    "dc": r"\bdc power and energy\b",
    "shaft": r"\bshaft (?:support )?reactions\b",
    "gear": r"\bgear train\b",
    "thermal": r"\bseries thermal resistance\b",
}


@dataclass
class Requirements:
    project_id: str | None
    revision: int | None
    family: str = ""
    objective: str = ""
    material: str | None = None
    origins: dict = field(default_factory=dict)
    known: dict[str, Quantity] = field(default_factory=dict)
    history: list = field(default_factory=list)
    assumptions: list = field(default_factory=list)
    limits: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    adjustable: set = field(default_factory=set)
    forbidden: set = field(default_factory=set)
    labels: dict = field(default_factory=dict)
    ranges: dict = field(default_factory=dict)
    uncertainty: list = field(default_factory=list)
    study: dict = field(default_factory=dict)
    original: dict = field(default_factory=dict)

    def require(self, *names):
        absent = [name for name in names if name not in self.known]
        if absent:
            raise Missing(*absent)

    def record(self):
        return dict(original=self.original, manufacturing=self.study, project_id=self.project_id, revision=self.revision, family=self.family,
                    objective=self.objective, material=self.material, labels=self.labels,
                    inputs={name: dict(value=q.value, unit=q.unit, **self.origins[name],
                                      dimension="count" if q.unit == "count" else dimension(q.unit))
                            for name, q in self.known.items()},
                    history=self.history, assumptions=self.assumptions, unknowns=self.missing,
                    fixed=sorted((self.known.keys() - self.adjustable) | self.forbidden),
                    adjustable=sorted(self.adjustable), ranges=self.ranges,
                    uncertainty=self.uncertainty or ["Nominal inputs. No tolerance distribution supplied."],
                    limits=self.limits)


def family(text):
    if ("±" in text or "+/-" in text or re.search(r"worst.case|tolerance", text, re.I)) and (
            re.search(r"\bclearance\b", text, re.I) and not re.search(r"\bplate\b", text, re.I)):
        return "fit"
    # A plate fit is a plate subproblem.
    for key, pattern in FAMILIES.items():
        if not re.search(pattern, text, re.I):
            continue
        if key == "plate" and not re.search(
                r"\b(?:holes?|mass|fit|diameter|pattern|fatigue|strength|stiffness|net volume|bolts?)\b",
                text, re.I):
            continue  # e.g. a pressure or conduction question mentioning a plate
        return key
    return None


def parse(req, context, question):
    if req.family == "plate" and re.search(r"\b(strength|stiffness|fatigue)\b", context+" "+question, re.I):
        req.missing.extend(["loads and load history", "supports and boundary conditions",
                            "material properties and allowables", "validated structural analysis method"])
        raise ValueError("Strength, stiffness and fatigue cannot be certified with a geometric model.")
    if len(context) + len(question) > 4000:
        raise ValueError("Request exceeds design input limit")
    from .inventory import clause as manufacturing_clause, declare
    for source, text in (("context", context), ("question", question)):
        if req.family == "fit":
            text = re.sub(r"\s+and\s+(?=pin|shaft|bore|bolt|hole)", ";", text, flags=re.I)
        # Recognize a list only inside a labelled inventory. Preserve commas that
        # separate independent clauses and keep the original request in the record.
        def inventory_list(m):
            return re.sub(r",\s*(?=[+-.0-9])", " | ", m[0])
        text = re.sub(r"\bavailable (?:[^;!?\n.]|\.(?=\d))+", inventory_list, text, flags=re.I)
        # Preserve compound dimension labels when a drawing uses a line break.
        text = re.sub(r":\s*\n\s*(?=\d)", ": ", text)
        for raw in re.split(r"[,;\n!?]|\.(?!\d)", normalize_expression(text)):
            raw = raw.strip()
            if not raw:
                continue
            correction = bool(re.match(r"correction\s*:", raw, re.I))
            clause = re.sub(r"^correction\s*:\s*", "", raw, flags=re.I)
            if req.family == "plate" and (m := re.fullmatch(
                    rf"repeat with a {Q} mass[- ]reduction target", clause, re.I)):
                correction = True
                clause = "target " + " ".join(m.groups())
            kind = "confirmed"
            if re.match(r"^(?:estimate[d]?|assume[d]?)\s+", clause, re.I):
                kind = "estimate" if clause.lower().startswith("est") else "assumption"
                req.uncertainty.append(raw)
                clause = clause.split(maxsplit=1)[1]
            event = dict(source=source, text=raw, correction=correction, kind=kind)
            req.history.append(event)
            if manufacturing_clause(req, clause, correction):
                continue
            if req.family in ("fit", "dc") and (m := re.fullmatch(
                    rf"(bore|pin|shaft|voltage|current|duration)\s+{Q}\s*(?:±|\+/-)\s*{Q}", clause, re.I)):
                key = "pin" if m[1].lower() == "shaft" else m[1].lower()
                declare(req.study, "tolerances", key, "±"+m[4]+" "+m[5])
                clause = key+" "+m[2]+" "+m[3]
            if re.search(r"\bor\b|±|\+/-", clause, re.I):
                event["kind"] = "ambiguous"
                raise Missing("one nominal value for " + clause)

            def put(name, val, unit, expected=None):
                target = expected or UNITS[name]
                q = (Quantity(float(val), unit) if target == "count"
                     else canonical_quantity(val, unit, target))
                if not math.isfinite(q.value) or abs(q.value) > 1e12 or (q.value and abs(q.value) < 1e-12):
                    raise ValueError(f"{name} outside numeric domain")
                if name in req.known and req.known[name] != q and not correction:
                    raise Conflict(f"Conflicting values for {name}. Use an explicit correction.")
                req.known[name] = q
                req.origins[name] = dict(kind=kind, source=source, clause=len(req.history)-1,
                                         original=[val, unit], provenance={"confirmed": "user_supplied",
                                         "estimate": "estimated", "assumption": "assumed"}[kind])
                event.setdefault("parameters", []).append(name)

            def label(name, val):
                if name in req.labels and req.labels[name] != val and not correction:
                    raise Conflict(f"Conflicting {name}")
                req.labels[name] = val

            def match(pattern):
                return re.fullmatch(pattern, clause, re.I)

            if req.family == "plate":
                if req.labels.get("joint") and match(r"(only .*|everything fixed except .*|permit .*|keep material fixed|material (?:remains )?unchanged|do not change material)"):
                    raise Conflict("Conflicting change authorization")
                if match(r"(?:reference )?plate:?|a uniform plate with no additional features"):
                    continue
                if m := match(rf"(?:(alumini?um|steel) )?plate\s*:?\s*{L}\s*x\s*{L}\s*x\s*{Q}"):
                    mat, a, u, b, v, c, w = m.groups()
                    if mat:
                        label("material", mat.lower())
                        req.material = mat.lower()
                    put("length", a, u or w)
                    put("width", b, v or w)
                    put("depth", c, w)
                    continue
                if m := match(rf"(?:centered |centred |rectangular )?(?:hole )?(?:centers?|pattern)\s*:?\s*{L}\s*x\s*{Q}(?: rectangular pattern)?"):
                    a, u, b, v = m.groups()
                    put("pitch_x", a, u or v)
                    put("pitch_y", b, v)
                    continue
                if m := match(rf"(?:four|4) (?:existing )?(?:through[- ]holes?\s*:?\s*)?{Q}(?: (?:through[- ])?holes?| diameter(?: each)?)"):
                    put("hole", *m.groups())
                    continue
                if m := match(rf"(?:(?:four|4) )?(?:nominal )?{Q} (?:cylindrical )?bolts?(?: shanks?)?"):
                    put("bolt", *m.groups())
                    continue
                if m := match(rf"(?:reduce (?:plate )?mass by|mass reduction(?: target)?|target) (?:at least )?{Q}"):
                    put("target", *m.groups())
                    label("task", "reduce mass")
                    continue
                if m := match(rf"only (?:enlarge|increase) (?:the )?(?:four )?(?:existing )?holes?(?: to (?:at most )?{Q})?"):
                    if correction:
                        req.adjustable.clear()
                        req.forbidden.discard("hole")
                    req.adjustable.add("hole")
                    if m[1]:
                        put("cap", *m.groups())
                        if not re.search(r"\bat most\b", clause, re.I):
                            put("min_diameter", *m.groups())
                    continue
                if match(r"(?:everything fixed except hole diameter|only the four existing holes may increase in diameter|only increase (?:the )?common hole diameter)"):
                    if correction:
                        req.adjustable.clear()
                        req.forbidden.discard("hole")
                    req.adjustable.add("hole")
                    continue
                if match(r"(?:only change thickness|permit plate thickness changes(?: while retaining the original hole geometry and material)?|everything fixed except thickness)"):
                    if correction:
                        req.adjustable.clear()
                        req.forbidden.discard("depth")
                    req.adjustable.add("depth")
                    continue
                if match(r"do not (?:change|enlarge) (?:the )?holes|keep holes fixed|holes fixed"):
                    if correction:
                        req.adjustable.discard("hole")
                    req.forbidden.add("hole")
                    continue
                if match(r"do not change thickness|(?:the external dimensions and )?thickness (?:remain |is )?fixed"):
                    if correction:
                        req.adjustable.discard("depth")
                    req.forbidden.add("depth")
                    continue
                if match(r"(?:uniform unchanged plate material|material (?:remains )?unchanged|keep material fixed|do not change material)"):
                    req.forbidden.add("material")
                    continue
                if match("uniform plate with no additional features"):
                    continue
                if match("calculate mass in kg|net volume|check nominal fit"):
                    label("task", clause.lower())
                    continue
                if match("reduce mass"):
                    label("task", "reduce mass")
                    continue
                if m := match(rf"change one hole to {Q} while retaining (?:its )?{Q} bolt envelope"):
                    put("changed_hole", m[1], m[2])
                    put("bolt", m[3], m[4])
                    label("task", "check nominal fit")
                    continue
                fields = {"(?:nominal )?bolts?(?: envelope)?": "bolt", "change one hole to": "changed_hole",
                          "length": "length", "width": "width", "thickness": "depth",
                          "maximum (?:actual )?(?:permitted )?(?:hole )?diameter": "cap", "minimum (?:hole )?diameter": "min_diameter",
                          "minimum thickness": "floor", "maximum thickness": "max_thickness",
                          "density": "density", "minimum radial clearance": "clearance",
                          "maximum mass": "weight_limit"}
            elif req.family == "fit":
                if m := match(rf"does (?:a |an )?{Q} (?:hole|bore) fit (?:a |an )?{Q} (?:pin|bolt)"):
                    put("bore", m[1], m[2])
                    put("pin", m[3], m[4])
                    continue
                if match("worst[- ]case (?:diametral )?clearance"):
                    req.labels["worst_case"] = True
                    continue
                if match("(?:check )?(?:nominal|dimensional) fit|radial clearance"):
                    continue
                fields = {"bore|hole": "bore", "pin|bolt|shaft": "pin", "minimum radial clearance": "clearance"}
            elif req.family == "dc":
                if match("(?:calculate )?dc power and energy"):
                    continue
                fields = {"voltage": "voltage", "current": "current", "duration": "duration"}
            elif req.family == "shaft":
                if match("(?:calculate )?simply supported shaft (?:support )?reactions"):
                    label("support", "simply supported")
                    continue
                if m := match(rf"downward load {Q}(?: at {Q} from left)?"):
                    put("load", m[1], m[2])
                    if m[3]:
                        put("offset", m[3], m[4])
                    continue
                fields = {"span": "span"}
            elif req.family == "gear":
                if match("external gear train"):
                    label("mesh", "external")
                    continue
                if m := match(rf"input {Q}(?: (cw|ccw))?"):
                    put("speed", m[1], m[2])
                    if m[3]:
                        label("direction", m[3].upper())
                    continue
                fields = {}
            else:
                if match("series thermal resistance"):
                    continue
                fields = {"power": "power", "maximum rise": "limit"}
            if (req.family == "gear" and match("teeth .+")) or (
                    req.family == "thermal" and match("resistances .+")):
                gears = req.family == "gear"
                items = re.split(r"\s*(?:->|→)\s*" if gears else r"\s+\+\s+", clause.split(maxsplit=1)[1])
                if not 2 <= len(items) <= 16:
                    raise ValueError("Expected 2 to 16 stages")
                if correction:
                    for i in range(len(items), req.labels.get("count", 0)):
                        req.known.pop(("z" if gears else "r") + str(i))
                label("count", len(items))
                for i, item in enumerate(items):
                    if gears and re.fullmatch(r"\d+", item):
                        put(f"z{i}", item, "count", "count")
                    elif not gears and (m := re.fullmatch(Q, item)):
                        put(f"r{i}", *m.groups(), "K/W")
                    else:
                        raise ValueError("Invalid stage value")
                continue
            for pattern, key in fields.items():
                if m := match(rf"(?:{pattern})\s*(?:is |:|=)?\s*{Q}"):
                    put(key, *m.groups())
                    break
            else:
                event["kind"] = "unrecognized"
                raise ValueError(f"Unsupported requirement '{raw}'. No unparsed condition was waived.")
    if req.labels.get("worst_case") and not req.study.get("tolerances"):
        raise Missing("dimensional bounds")
    if req.family == "plate" and "changed_hole" in req.known:
        req.labels.setdefault("task", "check nominal fit")
    if req.adjustable & req.forbidden or (len(req.adjustable) > 1 and not req.labels.get("joint")):
        raise Conflict("A parameter is both fixed and adjustable or two exclusive changes were requested.")
