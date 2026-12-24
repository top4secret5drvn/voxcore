"""Ideal mixtures. Amounts in mol, volume in m³, energy in J."""

from math import isfinite

R = 8.314462618
ROOM = 293.15
GASES = {}


def register(key, name, symbol, grams, cp, color, **extra):
    if key in GASES or not 0 < grams < 1e5 or not R < cp < 1e5:
        raise ValueError(key)
    GASES[key] = dict(
        id=key,
        name=name,
        symbol=symbol,
        mass=grams / 1000,
        cp=cp,
        cv=cp - R,
        color=color,
        extra=extra,
    )


register("O2", "Кислород", "O₂", 31.998, 29.38, "#58adff")
register("N2", "Азот", "N₂", 28.014, 29.12, "#b99dff")
register("CO2", "Углекислый газ", "CO₂", 44.01, 37.13, "#ed9670")
register("H2", "Водород", "H₂", 2.016, 28.84, "#ff83dc")
register("He", "Гелий", "He", 4.0026, 20.786, "#fada64")
register("Ar", "Аргон", "Ar", 39.948, 20.786, "#64ebc2")
register("H2O", "Водяной пар", "H₂O", 18.015, 33.59, "#76eaff")
register("CH4", "Метан", "CH₄", 16.043, 35.69, "#99ee68")


class Mixture:
    def __init__(self, moles=None, temperature=ROOM, volume=1.0, energy=None):
        self.moles = dict(moles or {})
        if not all(k in GASES and 0 <= n < 1e80 for k, n in self.moles.items()):
            raise ValueError("Неизвестный газ или неверное количество")
        self.volume = volume
        self.energy = self.capacity * temperature if energy is None else energy
        if not (
            0 < volume < 1e12
            and 0 <= self.energy < 1e100
            and (self.total or not self.energy)
            and isfinite(self.pressure)
        ):
            raise ValueError("Недопустимое состояние смеси")

    @classmethod
    def fill(cls, fractions, pressure=101325, temperature=ROOM, volume=1.0):
        if not (
            0 < temperature < 1e12
            and 0 <= pressure < 1e60
            and fractions
            and all(0 <= x <= 1e30 for x in fractions.values())
            and sum(fractions.values()) > 0
        ):
            raise ValueError("Недопустимые параметры заполнения")
        scale = pressure * volume / (R * temperature * sum(fractions.values()))
        return cls({k: v * scale for k, v in fractions.items()}, temperature, volume)

    @property
    def total(self):
        return sum(self.moles.values())

    @property
    def capacity(self):
        return sum(n * GASES[k]["cv"] for k, n in self.moles.items())

    @property
    def temperature(self):
        c = self.capacity
        return self.energy / c if c else 0.0

    @property
    def pressure(self):
        return self.total * R * self.temperature / self.volume

    @property
    def mass(self):
        return sum(n * GASES[k]["mass"] for k, n in self.moles.items())

    @property
    def fractions(self):
        total = self.total
        return {k: n / total for k, n in self.moles.items()} if total else {}

    @property
    def partial(self):
        return {k: x * self.pressure for k, x in self.fractions.items()}

    @property
    def density(self):
        return self.mass / self.volume

    @property
    def molar_mass(self):
        return self.mass / self.total if self.total else 0

    def add(self, packet):
        for k, n in packet.moles.items():
            self.moles[k] = self.moles.get(k, 0) + n
        self.energy += packet.energy

    def take(self, amount, gas=None):
        if not 0 <= amount < 1e80:
            raise ValueError(amount)
        n = self.total if gas is None else self.moles.get(gas, 0)
        if not n:
            return Mixture()
        f = min(1.0, amount / n)
        part = {k: v * f for k, v in self.moles.items() if gas is None or k == gas}
        out = Mixture(part, self.temperature)
        out.energy = self.energy * f if gas is None else min(self.energy, out.energy)
        for k, v in part.items():
            self.moles[k] -= v
            if not self.moles[k]:
                del self.moles[k]
        if not self.total:
            out.energy = self.energy
        self.energy -= out.energy
        return out
