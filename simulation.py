"""Координация обратной связи и состояние текущего эксперимента."""

from collections import deque
from enum import Enum

from controller import Controller
from equipment import Device, Equipment
from model import SCENARIOS, Room, Sensors, Settings
from results import DeviceUse, Experiment, Normalization, Sample


class Mode(Enum):
    AUTO = "Автоматический"
    MANUAL = "Ручной"


class Simulation:
    def __init__(self, scenario=SCENARIOS[0], settings=None):
        self.settings = settings if settings is not None else Settings()
        self.mode = Mode.AUTO
        self.sensors = Sensors()
        self.controller = Controller()
        self.archived = []
        self.number = 1
        self._reset(scenario)

    def _reset(self, scenario):
        self.scenario = scenario
        self.room = Room(scenario.initial)
        self.equipment = Equipment()
        self.climate = self.sensors.read(self.room)
        self.minute = 0
        self.running = False
        self.started = False
        self.minutes_on = dict.fromkeys(Device, 0)
        self.switches = dict.fromkeys(Device, 0)
        self.normalization = None
        self.events = deque(maxlen=200)
        self.event_count = 0
        self.decision = ("Модель готова к запуску.",)
        self.history = [self._initial_sample()]
        self._record_normalization(log=False)
        self._log(f"Подготовлен сценарий «{self.scenario.name}».")

    def reset(self, scenario=None):
        if self.started or any(self.switches.values()):
            self.archived.append(self.summary())
            self.number += 1
        self._reset(scenario if scenario is not None else self.scenario)

    @property
    def energy_kwh(self):
        return sum(device.value.power_kw * self.minutes_on[device] for device in Device) / 60

    def _initial_sample(self):
        return Sample(0, self.scenario.initial, self.settings, self.mode.value, frozenset(), 0.0)

    def _log(self, message):
        self.events.append((self.minute, message))
        self.event_count += 1

    def _record_normalization(self, log=True):
        if self.normalization is None and self.settings.contains(self.climate):
            self.normalization = Normalization(self.minute, self.settings.temperature, self.settings.humidity)
            if log:
                self._log("Оба показателя впервые вошли в допустимые диапазоны.")

    def _set_devices(self, requested):
        previous = self.equipment.active
        blocked = self.equipment.set(requested, self.climate)
        active = self.equipment.active
        for changed, state in ((previous - active, "выкл."), (active - previous, "вкл.")):
            for device in Device:
                if device in changed:
                    self.switches[device] += 1
                    self._log(f"{device.label} · {state}")
        for device in Device:
            if device in blocked:
                self._log(f"Защитное отключение · {device.label.lower()}")
        return blocked

    def _control(self, manual_request=None):
        if self.mode is Mode.AUTO:
            requested, self.decision = self.controller.decide(self.climate, self.settings, self.equipment.active)
            self._set_devices(requested)
            return
        requested = self.equipment.active if manual_request is None else manual_request
        blocked = self._set_devices(requested)
        active = ", ".join(device.label.lower() for device in Device if device in self.equipment.active)
        self.decision = (f"Ручное управление · {active or 'оборудование выключено'}",)
        if blocked:
            self.decision += ("Сработало защитное ограничение.",)

    def configure(self, settings):
        if settings == self.settings:
            return
        self.settings = settings
        self._log("Применены параметры среды и допустимые диапазоны.")
        if not self.started:
            self.history[0] = self._initial_sample()
            self.normalization = None
        self._record_normalization(log=self.started)
        if self.started:
            self._control()

    def set_mode(self, mode):
        if mode is self.mode:
            return
        self.mode = mode
        self._log(f"{mode.value} режим.")
        self._set_devices(frozenset())
        if not self.started:
            self.history[0] = self._initial_sample()
        if self.started or self.mode is Mode.MANUAL:
            self._control()
        else:
            self.decision = ("Модель готова к запуску.",)

    def toggle(self, device):
        if self.mode is Mode.MANUAL:
            self._control(self.equipment.toggle_request(device))

    def start(self):
        if self.running:
            return
        self._log("Моделирование продолжено." if self.started else "Моделирование запущено.")
        if not self.started and self.normalization is not None:
            self._log("Начальные показания находятся в допустимых диапазонах.")
        self.started = True
        self.running = True
        self._control()

    def pause(self):
        if self.running:
            self.running = False
            self._log("Моделирование приостановлено.")

    def step(self):
        if not self.running:
            return
        active = self.equipment.active
        self.room.advance(self.settings.outside, tuple(device.value for device in active))
        for device in active:
            self.minutes_on[device] += 1
        self.minute += 1
        self.climate = self.sensors.read(self.room)
        self.history.append(Sample(
            self.minute, self.climate, self.settings, self.mode.value, active, self.energy_kwh
        ))
        self._record_normalization()
        self._control()

    def summary(self):
        return Experiment(
            self.number, self.scenario.name, self.scenario.initial, self.climate, self.minute, self.normalization,
            tuple(DeviceUse(device, self.minutes_on[device], self.switches[device]) for device in Device),
        )
