"""Условная модель помещения и виртуальные датчики."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Climate:
    temperature: float
    humidity: float


@dataclass(frozen=True)
class Band:
    low: float
    high: float

    def contains(self, value):
        return self.low <= value <= self.high


@dataclass(frozen=True)
class Settings:
    temperature: Band = Band(20.0, 25.0)
    humidity: Band = Band(40.0, 60.0)
    outside: Climate = Climate(18.0, 45.0)

    def __post_init__(self):
        self._validate_band(self.temperature, 5, 45, "Температура помещения")
        self._validate_band(self.humidity, 5, 95, "Влажность помещения")
        if not -50 <= self.outside.temperature <= 65:
            raise ValueError("Внешняя температура должна быть от −50 до 65 °C.")
        if not 0 <= self.outside.humidity <= 100:
            raise ValueError("Внешняя влажность должна быть от 0 до 100 %.")

    @staticmethod
    def _validate_band(band, minimum, maximum, label):
        endpoints = band.low, band.high
        if not all(isfinite(value) and minimum <= value <= maximum for value in endpoints):
            raise ValueError(f"{label}: границы должны быть от {minimum} до {maximum}.")
        if band.low >= band.high:
            raise ValueError(f"{label}: нижняя граница должна быть меньше верхней.")

    def contains(self, climate):
        return self.temperature.contains(climate.temperature) and self.humidity.contains(climate.humidity)


@dataclass(frozen=True)
class Scenario:
    name: str
    initial: Climate


SCENARIOS = (
    Scenario("Нормальные условия", Climate(23, 50)),
    Scenario("Холодное помещение", Climate(12, 50)),
    Scenario("Перегрев помещения", Climate(35, 50)),
    Scenario("Сухой воздух", Climate(23, 20)),
    Scenario("Повышенная влажность", Climate(23, 85)),
    Scenario("Комбинированное отклонение", Climate(12, 85)),
)

# Условные коэффициенты обмена со средой за модельную минуту.
THERMAL_EXCHANGE = 0.012
HUMIDITY_EXCHANGE = 0.018


class Room:
    def __init__(self, initial):
        self.temperature = initial.temperature
        self.humidity = initial.humidity

    def advance(self, outside, active_devices):
        """Выполнить один шаг Эйлера длительностью в одну минуту."""
        thermal_effect = sum(device.temperature_rate for device in active_devices)
        humidity_effect = sum(device.humidity_rate for device in active_devices)
        self.temperature += THERMAL_EXCHANGE * (outside.temperature - self.temperature) + thermal_effect
        humidity = self.humidity + HUMIDITY_EXCHANGE * (outside.humidity - self.humidity) + humidity_effect
        self.humidity = min(100.0, max(0.0, humidity))


class Sensors:
    """Термометр и гигрометр дают точные показания без имитации шума."""

    def read(self, room):
        return Climate(room.temperature, room.humidity)

