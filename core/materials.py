"""Stable save IDs. Physical values are illustrative, in SI units except MPa."""

RANGES = {
    "density": (0.001, 100000),
    "strength": (0, 1000000),
    "transparency": (0, 1),
    "gas_permeability": (0, 1),
    "thermal_conductivity": (0, 100000),
    "friction": (0, 10),
    "specific_heat": (1, 100000),
}
FACES = ("+x", "-x", "+y", "-y", "+z", "-z")


def material(name, color, texture, properties, **faces):
    if (
        len(properties) != len(RANGES)
        or len(color) != 3
        or not all(0 <= c <= 1 for c in color)
    ):
        raise ValueError(name)
    if not faces.keys() <= set(FACES) or not all(
        type(i) is int and 1 <= i <= 6 for i in [texture, *faces.values()]
    ):
        raise ValueError(name)
    values = dict(zip(RANGES, properties))
    for field, (low, high) in RANGES.items():
        if not low <= values[field] <= high:
            raise ValueError(field)
    return dict(name=name, color=color, texture=texture, faces=faces, **values)


# density, strength, transparency, gas permeability, conductivity, friction, specific heat
MATERIALS = {
    0: None,
    1: material(
        "Пол", [0.40, 0.50, 0.56], 1, [2400, 40, 0, 1e-16, 1.7, 0.75, 880], **{"+y": 6}
    ),
    2: material("Сталь", [0.65, 0.72, 0.75], 2, [7850, 350, 0, 0, 50, 0.6, 490]),
    3: material("Стекло", [0.18, 0.71, 0.76], 3, [2500, 70, 0.78, 0, 1, 0.4, 840]),
    4: material("Обшивка", [0.78, 0.37, 0.22], 4, [2700, 200, 0, 0, 205, 0.45, 900]),
    5: material("Маяк", [0.94, 0.79, 0.27], 5, [1900, 60, 0, 0, 2, 0.5, 800]),
}


def palette():
    return [dict(id=i, **m) for i, m in MATERIALS.items() if m]


# Effective pore fraction and allowable differential pressure (Pa).
for mid, mat in MATERIALS.items():
    if mat:
        mat.update(
            airtight=not mat["gas_permeability"],
            free_volume=0.08 if mat["gas_permeability"] else 0,
            pressure_limit={1: 300000, 2: 900000, 3: 180000, 4: 400000, 5: 250000}[mid],
        )
