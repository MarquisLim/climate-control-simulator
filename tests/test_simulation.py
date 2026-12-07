import csv
from pathlib import Path
import tempfile
import unittest

from controller import Controller
from equipment import Device, HUMIDITY_DEVICES, TEMPERATURE_DEVICES
from model import Band, Climate, SCENARIOS, Scenario, Settings
from results import export_experiments, export_history
from simulation import Mode, Simulation


class SimulationTests(unittest.TestCase):
    def test_all_scenarios_reach_normal_range_with_feedback(self):
        expected = (
            (), (Device.HEATER,), (Device.COOLER,), (Device.HUMIDIFIER,), (Device.DEHUMIDIFIER,),
            (Device.HEATER, Device.DEHUMIDIFIER),
        )
        expected_energy = (0, 0.225, 0.18, 0.009, 8 * 0.35 / 60, 0.225 + 8 * 0.35 / 60)
        for scenario, devices, energy in zip(SCENARIOS, expected, expected_energy):
            with self.subTest(scenario=scenario.name):
                sim = Simulation(scenario)
                self.assertEqual(sim.climate, scenario.initial)
                sim.start()
                self.assertEqual(sim.equipment.active, frozenset(devices))
                for _ in range(60):
                    sim.step()
                    self.assertEqual(sim.climate, Climate(sim.room.temperature, sim.room.humidity))
                    self.assertFalse(sim.equipment.active.issuperset(TEMPERATURE_DEVICES))
                    self.assertFalse(sim.equipment.active.issuperset(HUMIDITY_DEVICES))
                first = next(sample.minute for sample in sim.history if sim.settings.contains(sample.climate))
                self.assertEqual(sim.normalization.minute, first)
                self.assertEqual(first, 8 if devices else 0)
                self.assertTrue(sim.settings.contains(sim.summary().final))
                self.assertAlmostEqual(sim.summary().energy_kwh, energy)
                self.assertEqual(len(sim.history), 61)

    def test_hysteresis_uses_current_state_on_both_channels(self):
        decide = Controller().decide
        settings = Settings()
        low = {Device.HEATER, Device.HUMIDIFIER}
        high = {Device.COOLER, Device.DEHUMIDIFIER}
        self.assertEqual(decide(Climate(20, 40), settings, set())[0], set())
        self.assertEqual(decide(Climate(20, 40), settings, low)[0], low)
        self.assertEqual(decide(Climate(20.5, 42), settings, low)[0], set())
        self.assertEqual(decide(Climate(25, 60), settings, high)[0], high)
        self.assertEqual(decide(Climate(24.5, 58), settings, high)[0], set())
        narrow = Settings(temperature=Band(20, 20.3))
        self.assertEqual(decide(Climate(20.15, 50), narrow, low)[0], set())

    def test_manual_interlocks_pause_and_energy_per_interval(self):
        sim = Simulation(SCENARIOS[1])
        sim.toggle(Device.COOLER)
        self.assertEqual(sim.equipment.active, set())
        sim.start()
        sim.set_mode(Mode.MANUAL)
        self.assertEqual(sim.equipment.active, set())
        sim.toggle(Device.COOLER)
        sim.toggle(Device.HEATER)
        sim.toggle(Device.DEHUMIDIFIER)
        sim.toggle(Device.HUMIDIFIER)
        self.assertEqual(sim.equipment.active, {Device.HEATER, Device.HUMIDIFIER})
        sim.step()
        self.assertAlmostEqual(sim.climate.temperature, 12 + 0.012 * (18 - 12) + 1.05)
        self.assertAlmostEqual(sim.climate.humidity, 50 + 0.018 * (45 - 50) + 2.45)
        self.assertAlmostEqual(sim.energy_kwh, (1.5 + 0.06) / 60)
        self.assertEqual(sim.summary().switches, 8)
        sim.pause()
        sim.step()
        self.assertEqual(sim.minute, 1)
        self.assertEqual(sim.minutes_on[Device.HEATER], 1)
        self.assertEqual(sim.minutes_on[Device.COOLER], 0)
        sim.set_mode(Mode.AUTO)
        self.assertEqual(sim.equipment.active, {Device.HEATER})
        sim.start()
        sim.step()
        self.assertEqual(sim.minutes_on[Device.HEATER], 2)

    def test_protection_is_applied_to_command_and_after_reading(self):
        scenario = Scenario("Защитные пороги", Climate(49, 100))
        sim = Simulation(scenario, Settings(outside=Climate(65, 100)))
        sim.set_mode(Mode.MANUAL)
        sim.toggle(Device.HUMIDIFIER)
        self.assertNotIn(Device.HUMIDIFIER, sim.equipment.active)
        sim.toggle(Device.HEATER)
        sim.start()
        sim.step()
        self.assertGreaterEqual(sim.climate.temperature, 50)
        self.assertEqual(sim.climate.humidity, 100)
        self.assertNotIn(Device.HEATER, sim.equipment.active)
        self.assertEqual(sim.minutes_on[Device.HEATER], 1)
        self.assertEqual(sim.switches[Device.HEATER], 2)
        self.assertTrue(any("Защитное отключение" in message for _, message in sim.events))

    def test_new_ranges_preserve_previous_history_and_first_normalization(self):
        sim = Simulation(SCENARIOS[1])
        sim.start()
        sim.step()
        adjusted = Settings(temperature=Band(10, 25))
        sim.configure(adjusted)
        self.assertEqual(sim.normalization.minute, 1)
        self.assertEqual(sim.normalization.temperature, adjusted.temperature)
        self.assertEqual(sim.history[1].settings, Settings())
        sim.configure(Settings())
        self.assertEqual(sim.normalization.temperature, adjusted.temperature)
        self.assertEqual(sim.equipment.active, {Device.HEATER})

    def test_rejects_invalid_settings(self):
        for invalid in (
            {"temperature": Band(25, 20)}, {"humidity": Band(40, 40)}, {"humidity": Band(3, 50)},
            {"humidity": Band(40, float("nan"))}, {"outside": Climate(float("inf"), 50)},
            {"outside": Climate(20, 101)},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Settings(**invalid)

    def test_csv_history_and_archived_results(self):
        sim = Simulation(SCENARIOS[-1])
        sim.start()
        for _ in range(9):
            sim.step()
        result = sim.summary()
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "history.csv"
            results_path = Path(directory) / "experiments.csv"
            export_history(history_path, sim.number, sim.scenario.name, sim.history)
            sim.reset(SCENARIOS[2])
            export_experiments(results_path, [*sim.archived, sim.summary()])
            with history_path.open(encoding="utf-8-sig", newline="") as file:
                history = list(csv.DictReader(file, delimiter=";"))
            with results_path.open(encoding="utf-8-sig", newline="") as file:
                results = list(csv.DictReader(file, delimiter=";"))
        self.assertEqual(len(history), 10)
        self.assertEqual(history[0]["Температура, °C"], "12")
        self.assertEqual(history[0]["Обогреватель"], "0")
        self.assertEqual(history[1]["Обогреватель"], "1")
        self.assertEqual(history[1]["Осушитель"], "1")
        self.assertAlmostEqual(float(history[-1]["Накопленная энергия, кВт·ч"].replace(",", ".")),
                               result.energy_kwh, places=6)
        self.assertEqual(sim.archived, [result])
        self.assertEqual(results[0]["Первое достижение нормы, мин"], "8")
        self.assertEqual(results[0]["Обогреватель — работа, мин"], "8")
        self.assertEqual(results[0]["Переключения, всего"], str(result.switches))
        self.assertEqual(results[1]["Первое достижение нормы, мин"], "")
        self.assertEqual(sim.history[0].climate, SCENARIOS[2].initial)


if __name__ == "__main__":
    unittest.main()
