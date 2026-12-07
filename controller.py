"""Двухпозиционный контроллер с гистерезисом."""

from equipment import HUMIDITY_DEVICES, TEMPERATURE_DEVICES


def _regulate(value, band, pair, active, hysteresis):
    increase, decrease = pair
    margin = min(hysteresis, (band.high - band.low) / 3)
    if value < band.low:
        return increase, "ниже диапазона"
    if value > band.high:
        return decrease, "выше диапазона"
    if increase in active and value < band.low + margin:
        return increase, "до порога отключения"
    if decrease in active and value > band.high - margin:
        return decrease, "до порога отключения"
    return None, "в пределах нормы"


class Controller:
    def decide(self, climate, settings, active):
        # Номинальный запас при отключении: 0,5 °C и 2 процентных пункта.
        thermal, temperature_reason = _regulate(
            climate.temperature, settings.temperature, TEMPERATURE_DEVICES, active, 0.5
        )
        moisture, humidity_reason = _regulate(
            climate.humidity, settings.humidity, HUMIDITY_DEVICES, active, 2.0
        )
        reasons = (
            f"Температура {temperature_reason} · {thermal.label.lower() if thermal else 'ожидание'}",
            f"Влажность {humidity_reason} · {moisture.label.lower() if moisture else 'ожидание'}",
        )
        return {device for device in (thermal, moisture) if device is not None}, reasons
