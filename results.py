"""Снимки моделирования, показатели экспериментов и экспорт в CSV."""

import csv
from dataclasses import dataclass

from equipment import Device
from model import Band, Climate, Settings


@dataclass(frozen=True)
class Sample:
    minute: int
    climate: Climate
    settings: Settings
    mode: str
    active: frozenset[Device]
    energy_kwh: float


@dataclass(frozen=True)
class Normalization:
    minute: int
    temperature: Band
    humidity: Band


@dataclass(frozen=True)
class DeviceUse:
    device: Device
    minutes: int
    switches: int

    @property
    def energy_kwh(self):
        return self.device.value.power_kw * self.minutes / 60


@dataclass(frozen=True)
class Experiment:
    number: int
    scenario: str
    initial: Climate
    final: Climate
    duration: int
    normalization: Normalization | None
    equipment: tuple[DeviceUse, ...]

    @property
    def energy_kwh(self):
        return sum(usage.energy_kwh for usage in self.equipment)

    @property
    def switches(self):
        return sum(usage.switches for usage in self.equipment)


def _decimal(value):
    return f"{value:.6f}".rstrip("0").rstrip(".").replace(".", ",")


def export_history(path, number, scenario, history):
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow((
            "Эксперимент", "Сценарий", "Время, мин", "Температура, °C", "Влажность, %",
            "Внешняя температура, °C", "Внешняя влажность, %", "Температура от, °C",
            "Температура до, °C", "Влажность от, %", "Влажность до, %", "Режим",
            *(device.label for device in Device), "Накопленная энергия, кВт·ч",
        ))
        for sample in history:
            settings = sample.settings
            writer.writerow((
                number, scenario, sample.minute,
                _decimal(sample.climate.temperature), _decimal(sample.climate.humidity),
                _decimal(settings.outside.temperature), _decimal(settings.outside.humidity),
                _decimal(settings.temperature.low), _decimal(settings.temperature.high),
                _decimal(settings.humidity.low), _decimal(settings.humidity.high), sample.mode,
                *(int(device in sample.active) for device in Device), _decimal(sample.energy_kwh),
            ))


def export_experiments(path, experiments):
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow((
            "Эксперимент", "Сценарий", "Начальная температура, °C", "Начальная влажность, %",
            "Конечная температура, °C", "Конечная влажность, %", "Длительность, мин",
            "Первое достижение нормы, мин", "Температура от при достижении, °C",
            "Температура до при достижении, °C", "Влажность от при достижении, %",
            "Влажность до при достижении, %", "Энергия, кВт·ч", "Переключения, всего",
            *(f"{device.label} — {metric}" for device in Device
              for metric in ("работа, мин", "энергия, кВт·ч", "переключения")),
        ))
        for experiment in experiments:
            reached = experiment.normalization
            normalization = (
                reached.minute, _decimal(reached.temperature.low), _decimal(reached.temperature.high),
                _decimal(reached.humidity.low), _decimal(reached.humidity.high),
            ) if reached is not None else ("", "", "", "", "")
            usage = (
                value for item in experiment.equipment
                for value in (item.minutes, _decimal(item.energy_kwh), item.switches)
            )
            writer.writerow((
                experiment.number, experiment.scenario,
                _decimal(experiment.initial.temperature), _decimal(experiment.initial.humidity),
                _decimal(experiment.final.temperature), _decimal(experiment.final.humidity),
                experiment.duration, *normalization, _decimal(experiment.energy_kwh),
                experiment.switches, *usage,
            ))
