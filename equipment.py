"""Характеристики исполнительных устройств и взаимные блокировки."""

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Specification:
    label: str
    power_kw: float
    temperature_rate: float = 0.0
    humidity_rate: float = 0.0


class Device(Enum):
    # Мощности (кВт) и скорости воздействия (°C/мин, п. п./мин) условны.
    HEATER = Specification("Обогреватель", 1.5, temperature_rate=1.05)
    COOLER = Specification("Кондиционер", 1.2, temperature_rate=-1.15)
    HUMIDIFIER = Specification("Увлажнитель", 0.06, humidity_rate=2.45)
    DEHUMIDIFIER = Specification("Осушитель", 0.35, humidity_rate=-2.9)

    @property
    def label(self):
        return self.value.label


TEMPERATURE_DEVICES = (Device.HEATER, Device.COOLER)
HUMIDITY_DEVICES = (Device.HUMIDIFIER, Device.DEHUMIDIFIER)


class Equipment:
    def __init__(self):
        self.active = frozenset()

    def set(self, requested, climate):
        """Применить межблокировки и отсечки по показаниям датчиков."""
        safe = set(requested)
        for pair in (TEMPERATURE_DEVICES, HUMIDITY_DEVICES):
            if safe.issuperset(pair):
                safe.difference_update(pair)
        # Отключаем оборудование, которое продолжило бы движение за защитный порог.
        blocked = set()
        if climate.temperature >= 50:
            blocked.add(Device.HEATER)
        if climate.temperature <= 0:
            blocked.add(Device.COOLER)
        if climate.humidity >= 100:
            blocked.add(Device.HUMIDIFIER)
        if climate.humidity <= 0:
            blocked.add(Device.DEHUMIDIFIER)
        self.active = frozenset(safe - blocked)
        return frozenset(safe & blocked)

    def toggle_request(self, device):
        if device in self.active:
            return self.active - {device}
        pair = TEMPERATURE_DEVICES if device in TEMPERATURE_DEVICES else HUMIDITY_DEVICES
        return self.active.difference(pair) | {device}

