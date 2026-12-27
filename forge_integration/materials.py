"""Nominal material properties used by the Forge reference client.

Values are typical room-temperature textbook values for orientation only.
They are NOT design allowables: always verify against the governing
material specification and the applicable design code before use. Yield
values are supplied only where they follow from the grade designation.
"""

from __future__ import annotations

# property -> (value, unit, note)
MATERIALS: dict[str, dict[str, tuple[float, str, str]]] = {
    "steel_s355": {
        "youngs_modulus": (200.0, "GPa", "typical"),
        "density": (7850.0, "kg/m^3", "typical"),
        "yield_strength": (355.0, "MPa", "grade designation S355"),
    },
    "aluminium_6082": {
        "youngs_modulus": (70.0, "GPa", "typical"),
        "density": (2700.0, "kg/m^3", "typical"),
    },
    "copper_c11000": {
        "youngs_modulus": (117.0, "GPa", "typical"),
        "density": (8960.0, "kg/m^3", "typical"),
    },
}

MATERIAL_SOURCE = (
    "forge-integration/materials-nominal: typical room-temperature "
    "textbook values — verify against governing specification before design use"
)
