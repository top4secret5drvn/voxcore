# Stable IDs are shared by saves and the wire protocol. Zero means deletion.
MATERIALS = {
    0: None,
    1: ("Пол", [0.40, 0.50, 0.56]),
    2: ("Сталь", [0.65, 0.72, 0.75]),
    3: ("Стекло*", [0.18, 0.71, 0.76]),
    4: ("Обшивка", [0.78, 0.37, 0.22]),
    5: ("Маяк*", [0.94, 0.79, 0.27]),
}


def palette():
    return [dict(id=i, name=m[0], color=m[1]) for i, m in MATERIALS.items() if m]
