"""Интерфейс Tkinter, графики и окно результатов."""

from itertools import groupby
from math import ceil, floor, log10
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from equipment import Device
from model import Band, Climate, SCENARIOS, Settings
from results import export_experiments, export_history
from simulation import Mode, Simulation


BG = "#edf2f6"
WHITE = "#ffffff"
TEXT = "#182b3e"
MUTED = "#4c6278"
LINE = "#d6e1ea"
TEAL = "#08766b"
TEAL_LIGHT = "#e2f4ee"
VIOLET = "#6445a4"
ALERT = "#9a421b"
ALERT_LIGHT = "#fff0e3"
FONT = "Segoe UI" if sys.platform == "win32" else "TkDefaultFont"
SPEEDS = {"0,5×": 0.5, "1×": 1, "2×": 2, "5×": 5, "10×": 10, "20×": 20}


def font(size=13, bold=False):
    return FONT, -size, "bold" if bold else "normal"


def number(value, precision=1):
    return f"{value:.{precision}f}".rstrip("0").rstrip(".").replace(".", ",")


def duration(minutes):
    hours, rest = divmod(minutes, 60)
    return f"{hours} ч {rest:02d} мин" if hours else f"{rest} мин"


def label(parent, text="", *, size=13, bold=False, fg=TEXT, bg=WHITE, **kwargs):
    return tk.Label(parent, text=text, font=font(size, bold), fg=fg, bg=bg, **kwargs)


def panel(parent):
    return tk.Frame(parent, bg=WHITE, highlightbackground=LINE, highlightthickness=1)


def button(parent, text, command, *, primary=False, padx=12):
    widget = tk.Button(
        parent, text=text, command=command, font=font(13, True), relief="flat", bd=0,
        padx=padx, pady=4, highlightthickness=1, highlightcolor=TEAL,
        cursor="hand2", disabledforeground="#677d90",
    )
    button_style(widget, primary)
    return widget


def button_style(widget, selected):
    widget.configure(
        bg=TEAL if selected else "#eaf0f5", fg=WHITE if selected else TEXT,
        activebackground="#06665d" if selected else "#dae6ef",
        activeforeground=WHITE if selected else TEXT,
        highlightbackground=WHITE,
    )


class Trend(tk.Canvas):
    def __init__(self, parent, key, title, color):
        super().__init__(parent, bg=WHITE, highlightthickness=0, height=120)
        self.key = key
        self.title = title
        self.color = color
        self.series = None
        self.bind("<Configure>", lambda _event: self.draw())

    def update_series(self, history, settings):
        self.series = history, settings
        self.draw()

    def draw(self):
        width, height = self.winfo_width(), self.winfo_height()
        if self.series is None or width < 110 or height < 70:
            return
        self.delete("all")
        history, settings = self.series
        last = history[-1].minute
        end = max(30, last + 2)
        start = max(0, end - 120)
        samples = history[start:]
        current_band = getattr(settings, self.key)
        values = [getattr(sample.climate, self.key) for sample in samples]
        bands = [getattr(sample.settings, self.key) for sample in samples]
        low = min(min(values), current_band.low, *(band.low for band in bands))
        high = max(max(values), current_band.high, *(band.high for band in bands))
        raw_step = max((high - low) / 3, 0.1)
        magnitude = 10 ** floor(log10(raw_step))
        step = next(size * magnitude for size in (1, 2, 2.5, 5, 10) if size * magnitude >= raw_step)
        low = floor((low - step * 0.25) / step) * step
        high = ceil((high + step * 0.25) / step) * step
        if self.key == "humidity":
            low, high = max(0, low), min(100, high)

        left, right, top, bottom = 47, width - 19, 25, height - 23

        def x(minute):
            return left + (minute - start) * (right - left) / (end - start)

        def y(value):
            return bottom - (value - low) * (bottom - top) / (high - low)

        def shade(band, first, final):
            self.create_rectangle(x(first), y(band.high), x(final), y(band.low), fill=TEAL_LIGHT, width=0)

        self.create_text(5, 2, anchor="nw", text=self.title, fill=self.color, font=font(13, True))
        intervals = samples[1:]
        for band, group in groupby(intervals, key=lambda sample: getattr(sample.settings, self.key)):
            group_samples = list(group)
            shade(band, group_samples[0].minute - 1, group_samples[-1].minute)
        shade(current_band, last, end)

        for index in range(ceil(low / step - 1e-9), floor(high / step + 1e-9) + 1):
            value = index * step
            self.create_line(left, y(value), right, y(value), fill=LINE)
            self.create_text(left - 8, y(value), anchor="e", text=number(value, 2), fill=MUTED, font=font(11))

        time_step = 5 if end <= 30 else 10 if end <= 60 else 30
        for minute in range(ceil(start / time_step) * time_step, end + 1, time_step):
            self.create_line(x(minute), top, x(minute), bottom, fill=LINE)
            self.create_text(x(minute), bottom + 5, anchor="n", text=str(minute), fill=MUTED, font=font(11))
        self.create_line(left, top, left, bottom, right, bottom, fill="#a9becf")

        points = [(x(sample.minute), y(value)) for sample, value in zip(samples, values)]
        if len(points) > 1:
            coordinates = [coordinate for point in points for coordinate in point]
            self.create_line(*coordinates, fill=self.color, width=2)
        px, py = points[-1]
        self.create_oval(px - 3, py - 3, px + 3, py + 3, fill=self.color, outline=WHITE)


class ClimateApp:
    def __init__(self, root):
        self.root = root
        self.sim = Simulation()
        self.job = None
        self.analysis = None
        self.displayed_log = None
        self.root.title("Управление микроклиматом · Учебный симулятор")
        width = min(1400, root.winfo_screenwidth() - 40)
        height = min(800, root.winfo_screenheight() - 85)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(1040, 635)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self._configure_styles()

        self.layout = tk.Frame(root, bg=BG, padx=18, pady=9)
        self.layout.pack(fill="both", expand=True)
        self.layout.columnconfigure(0, weight=1)
        self.layout.rowconfigure(3, weight=1)
        self._build_heading()
        self._build_toolbar()
        self._build_metrics()
        self._build_body()
        self._build_footer()
        self._refresh()

    def _configure_styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TCombobox", padding=(7, 4), foreground=TEXT, arrowsize=15, bordercolor=LINE)
        style.map("TCombobox", fieldbackground=[("readonly", WHITE)], selectbackground=[("readonly", WHITE)],
                  selectforeground=[("readonly", TEXT)])
        style.configure("Vertical.TScrollbar", background="#e1eaf1", troughcolor=WHITE, bordercolor=WHITE)
        style.configure("Treeview", font=font(13), rowheight=29, background=WHITE, fieldbackground=WHITE,
                        foreground=TEXT, bordercolor=LINE)
        style.configure("Treeview.Heading", font=font(12, True), foreground=TEXT, background="#eaf0f5")
        self.root.option_add("*TCombobox*Listbox.font", font(13))

    def _build_heading(self):
        heading = tk.Frame(self.layout, bg=BG)
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        label(heading, "Управление микроклиматом", size=24, bold=True, bg=BG, pady=0).pack(anchor="w")
        label(heading, "Учебный симулятор помещения", size=12, fg=MUTED, bg=BG, pady=0).pack(anchor="w")
        self.status = label(heading, size=13, bold=True, padx=13, pady=6)
        self.status.place(relx=1, rely=0.5, anchor="e")

    def _build_toolbar(self):
        bar = panel(self.layout)
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 9))
        label(bar, "Сценарий", bold=True).pack(side="left", padx=(13, 8))
        self.scenario = ttk.Combobox(bar, state="readonly", width=31, font=font(),
                                     values=tuple(item.name for item in SCENARIOS))
        self.scenario.current(0)
        self.scenario.pack(side="left", pady=6)
        self.scenario.bind("<<ComboboxSelected>>", self._scenario_changed)

        speed = ttk.Combobox(bar, state="readonly", width=5, font=font(), values=tuple(SPEEDS))
        self.speed = speed
        speed.set("1×")
        speed.pack(side="right", padx=(7, 13))
        speed.bind("<<ComboboxSelected>>", self._speed_changed)
        label(bar, "Скорость", bold=True).pack(side="right", padx=(10, 0))
        self.reset_btn = button(bar, "Сбросить", self._reset)
        self.pause_btn = button(bar, "Приостановить", self._pause)
        self.start_btn = button(bar, "Запустить", self._start, primary=True, padx=15)
        for widget in (self.reset_btn, self.pause_btn, self.start_btn):
            widget.pack(side="right", padx=(6, 0))

    def _build_metrics(self):
        cards = tk.Frame(self.layout, bg=BG)
        cards.grid(row=2, column=0, sticky="ew", pady=(0, 9))
        self.metrics = {}
        for column, (key, title) in enumerate((
            ("temperature", "Температура"), ("humidity", "Влажность"), ("outside", "Внешняя среда"),
            ("duration", "Модельное время"), ("energy", "Энергопотребление"),
        )):
            cards.columnconfigure(column, weight=1, uniform="metric")
            card = panel(cards)
            card.grid(row=0, column=column, sticky="nsew", padx=(0, 8 if column < 4 else 0))
            label(card, title, size=12, bold=True, fg=MUTED, pady=0).pack(anchor="w", padx=12, pady=(4, 0))
            value = label(card, size=18 if key == "outside" else 23, bold=True, height=1, pady=0)
            value.pack(anchor="w", padx=12)
            detail = label(card, size=11, fg=MUTED, pady=0)
            detail.pack(anchor="w", padx=12, pady=(0, 4))
            self.metrics[key] = value, detail

    def _build_body(self):
        body = tk.Frame(self.layout, bg=BG)
        body.grid(row=3, column=0, sticky="nsew")
        body.columnconfigure(0, weight=3, minsize=550)
        body.columnconfigure(1, weight=2, minsize=400)
        body.rowconfigure(0, weight=1)

        self.left = left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        self._build_graphs(left)

        self.right = right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        self._build_settings(right)
        self._build_controller(right)
        self._build_log(body)
        self.log_side = None
        body.bind("<Configure>", self._place_log)

    def _build_graphs(self, parent):
        card = panel(parent)
        card.grid(row=0, column=0, sticky="nsew")
        card.columnconfigure(0, weight=1)
        card.rowconfigure((1, 2), weight=1, uniform="trend", minsize=78)
        heading = tk.Frame(card, bg=WHITE)
        heading.grid(row=0, column=0, sticky="ew", padx=13, pady=(8, 5))
        label(heading, "Динамика микроклимата", size=16, bold=True).pack(side="left")
        label(heading, "Допустимый диапазон", size=11, fg=TEAL, bg=TEAL_LIGHT, padx=5, pady=3).pack(side="right")
        self.trends = (
            Trend(card, "temperature", "Температура, °C", TEAL),
            Trend(card, "humidity", "Влажность, %", VIOLET),
        )
        for row, trend in enumerate(self.trends, 1):
            trend.grid(row=row, column=0, sticky="nsew", padx=10)
        label(card, "Модельное время, мин", size=11, fg=MUTED).grid(row=3, column=0, pady=(0, 5))

    def _build_log(self, parent):
        self.log_card = card = panel(parent)
        card.columnconfigure(0, weight=1)
        card.rowconfigure(1, weight=1)
        label(card, "Журнал событий", size=16, bold=True, pady=0).grid(
            row=0, column=0, sticky="w", padx=13, pady=(5, 1)
        )
        self.log = tk.Text(card, height=2, wrap="word", bg=WHITE, fg=TEXT, font=font(12),
                           relief="flat", padx=3, pady=2, state="disabled", highlightthickness=0)
        self.log.tag_configure("time", foreground=TEAL, font=font(12, True))
        self.log.grid(row=1, column=0, sticky="nsew", padx=(10, 0), pady=(0, 4))
        scroll = ttk.Scrollbar(card, orient="vertical", command=self.log.yview)
        scroll.grid(row=1, column=1, sticky="ns", padx=(1, 8), pady=(0, 4))
        self.log.configure(yscrollcommand=scroll.set)

    def _place_log(self, event):
        # На невысоком экране оставляем справа место для всех кнопок устройств.
        side = self.left if event.height < 435 else self.right
        if side is self.log_side:
            return
        self.log_side = side
        self.log_card.grid_forget()
        row, sticky = (1, "ew") if side is self.left else (2, "nsew")
        self.log_card.grid(in_=side, row=row, column=0, sticky=sticky, pady=(9, 0))

    def _build_settings(self, parent):
        card = panel(parent)
        card.grid(row=0, column=0, sticky="ew")
        card.columnconfigure(0, weight=1)
        label(card, "Параметры среды", size=16, bold=True, pady=0).grid(
            row=0, column=0, sticky="w", padx=13, pady=(6, 3)
        )
        form = tk.Frame(card, bg=WHITE)
        form.grid(row=1, column=0, sticky="ew", padx=13)
        form.columnconfigure(0, weight=1)
        self.fields = {}
        settings = self.sim.settings
        for row, (title, fields) in enumerate((
            ("Допустимая температура, °C", (("t_low", settings.temperature.low), ("t_high", settings.temperature.high))),
            ("Допустимая влажность, %", (("h_low", settings.humidity.low), ("h_high", settings.humidity.high))),
            ("Внешняя среда · °C / %", (("t_out", settings.outside.temperature), ("h_out", settings.outside.humidity))),
        )):
            label(form, title, size=12, pady=0).grid(row=row, column=0, sticky="w")
            for column, (key, value) in zip((1, 3), fields):
                field = tk.StringVar(value=number(value, 3))
                entry = tk.Entry(form, textvariable=field, width=7, justify="center", font=font(), bg="#f7fafc",
                                 fg=TEXT, insertbackground=TEXT, relief="flat", highlightthickness=1,
                                 highlightbackground=LINE, highlightcolor=TEAL)
                entry.grid(row=row, column=column, ipady=1, pady=1)
                entry.bind("<Return>", lambda _event: self._apply_settings())
                self.fields[key] = field
            label(form, "–" if row < 2 else "/", fg=MUTED, padx=5, pady=0).grid(row=row, column=2)

        actions = tk.Frame(card, bg=WHITE)
        actions.grid(row=2, column=0, sticky="ew", padx=13, pady=(2, 5))
        button(actions, "Применить", self._apply_settings).pack(side="right")
        self.settings_message = label(actions, size=11, fg=MUTED, justify="left", anchor="w", height=2, pady=0)
        self.settings_message.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.settings_message.bind("<Configure>", self._wrap_label)

    def _build_controller(self, parent):
        card = panel(parent)
        card.grid(row=1, column=0, sticky="nsew", pady=(9, 0))
        label(card, "Контроллер и оборудование", size=16, bold=True, pady=0).pack(
            anchor="w", padx=13, pady=(6, 4)
        )
        modes = tk.Frame(card, bg=WHITE)
        modes.pack(fill="x", padx=13)
        self.mode_buttons = {}
        for column, mode in enumerate(Mode):
            modes.columnconfigure(column, weight=1, uniform="mode")
            widget = button(modes, f"{mode.value} режим", lambda item=mode: self._set_mode(item), padx=6)
            widget.grid(row=0, column=column, sticky="ew", padx=(0, 5) if column == 0 else (5, 0))
            self.mode_buttons[mode] = widget

        self.decision = label(card, size=12, fg=MUTED, justify="left", anchor="w", height=2, pady=0)
        self.decision.pack(fill="x", padx=13, pady=2)
        self.decision.bind("<Configure>", self._wrap_label)

        equipment = tk.Frame(card, bg=WHITE)
        equipment.pack(fill="x", padx=13)
        equipment.columnconfigure((0, 1), weight=1, uniform="equipment")
        self.device_buttons = {}
        for index, device in enumerate(Device):
            row, column = divmod(index, 2)
            widget = button(equipment, "", lambda item=device: self._toggle(item), padx=7)
            widget.grid(row=row, column=column, sticky="ew", pady=(0, 2),
                        padx=(0, 5) if column == 0 else (5, 0))
            self.device_buttons[device] = widget
        self.normalization = label(card, size=12, bold=True, anchor="w", pady=0)
        self.normalization.pack(fill="x", padx=13, pady=(2, 5))

    def _build_footer(self):
        footer = tk.Frame(self.layout, bg=BG)
        footer.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        label(footer, "Актан Шуленов  ·  МИС-22н", size=12, fg=MUTED, bg=BG).pack(side="left")
        for title, action in (
            ("CSV результатов", self._export_results), ("CSV истории", self._export_history),
            ("Результаты экспериментов", self._show_analysis),
        ):
            button(footer, title, action, padx=10).pack(side="right", padx=(6, 0))

    @staticmethod
    def _wrap_label(event):
        event.widget.configure(wraplength=max(20, event.width - 4))

    def _apply_settings(self, show_feedback=True):
        try:
            values = {key: float(field.get().strip().replace(",", ".")) for key, field in self.fields.items()}
        except ValueError:
            self.settings_message.configure(text="Заполните все поля числами.", fg=ALERT)
            return False
        try:
            settings = Settings(Band(values["t_low"], values["t_high"]), Band(values["h_low"], values["h_high"]),
                                Climate(values["t_out"], values["h_out"]))
        except ValueError as error:
            self.settings_message.configure(text=str(error), fg=ALERT)
            return False
        self.sim.configure(settings)
        self.settings_message.configure(text="Параметры применены." if show_feedback else "", fg=TEAL)
        self._refresh()
        return True

    def _schedule(self):
        delay_ms = round(500 / SPEEDS[self.speed.get()])
        self.job = self.root.after(delay_ms, self._tick)

    def _cancel_tick(self):
        if self.job is not None:
            self.root.after_cancel(self.job)
            self.job = None

    def _tick(self):
        self.job = None
        if self.sim.running:
            self.sim.step()
            self._refresh()
            self._schedule()

    def _start(self):
        if self.sim.running or not self._apply_settings(show_feedback=False):
            return
        self.sim.start()
        self._refresh()
        self._schedule()

    def _pause(self):
        self._cancel_tick()
        self.sim.pause()
        self._refresh()

    def _reset(self, scenario=None):
        self._cancel_tick()
        self.sim.reset(scenario)
        self.displayed_log = None
        self.settings_message.configure(text="")
        self._refresh()

    def _scenario_changed(self, _event):
        self._reset(SCENARIOS[self.scenario.current()])

    def _speed_changed(self, _event):
        if self.sim.running:
            self._cancel_tick()
            self._schedule()

    def _set_mode(self, mode):
        self.sim.set_mode(mode)
        self._refresh()

    def _toggle(self, device):
        self.sim.toggle(device)
        self._refresh()

    def _refresh(self):
        sim = self.sim
        self.start_btn.configure(state="disabled" if sim.running else "normal")
        self.pause_btn.configure(state="normal" if sim.running else "disabled")
        if sim.running:
            self.status.configure(text="●  Моделирование идёт", fg=TEAL, bg=TEAL_LIGHT)
        elif sim.started:
            self.status.configure(text="Ⅱ  Приостановлено", fg=ALERT, bg=ALERT_LIGHT)
        else:
            self.status.configure(text="○  Готово к запуску", fg=MUTED, bg="#dfe9f1")

        self._refresh_metrics()
        for mode, widget in self.mode_buttons.items():
            button_style(widget, mode is sim.mode)
        for device, widget in self.device_buttons.items():
            active = device in sim.equipment.active
            color, background = (TEAL, TEAL_LIGHT) if active else (MUTED, "#eef3f7")
            manual = sim.mode is Mode.MANUAL
            widget.configure(
                text=f"{device.label} · {'вкл.' if active else 'выкл.'}", bg=background, fg=color,
                activebackground="#d5eadf" if active else "#dae6ef", activeforeground=TEXT,
                disabledforeground=color, state="normal" if manual else "disabled",
                cursor="hand2" if manual else "arrow",
            )
        self.decision.configure(text="\n".join(sim.decision))
        reached = sim.normalization
        self.normalization.configure(
            text=f"Первая нормализация · {duration(reached.minute)}" if reached else "Ожидание нормализации",
            fg=TEAL if reached else MUTED,
        )
        for trend in self.trends:
            trend.update_series(sim.history, sim.settings)
        self._refresh_log()
        if self.analysis is not None:
            self.analysis.refresh()

    def _refresh_metrics(self):
        sim = self.sim
        for key, suffix in (("temperature", "°C"), ("humidity", "%")):
            observed = getattr(sim.climate, key)
            band = getattr(sim.settings, key)
            caption = "В норме" if band.contains(observed) else "Ниже нормы" if observed < band.low else "Выше нормы"
            color = TEAL if band.contains(observed) else ALERT
            value, detail = self.metrics[key]
            value.configure(text=f"{number(observed)} {suffix}", fg=color)
            detail.configure(text=f"{caption} · {number(band.low, 3)}–{number(band.high, 3)}", fg=color)
        outside = sim.settings.outside
        for key, metric, caption in (
            ("outside", f"{number(outside.temperature)} °C / {number(outside.humidity)} %", "Температура и влажность"),
            ("duration", duration(sim.minute), f"Эксперимент № {sim.number}"),
            ("energy", f"{number(sim.energy_kwh, 3)} кВт·ч", "Накоплено за эксперимент"),
        ):
            self.metrics[key][0].configure(text=metric)
            self.metrics[key][1].configure(text=caption)

    def _refresh_log(self):
        count = self.sim.event_count
        if self.displayed_log == count:
            return
        first, last = self.log.yview()
        follow = last >= 0.99 or self.displayed_log is None
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        for index, (minute, message) in enumerate(self.sim.events):
            if index:
                self.log.insert("end", "\n")
            self.log.insert("end", f"{minute:>4} мин   ", "time")
            self.log.insert("end", message)
        self.log.configure(state="disabled")
        if follow:
            self.log.see("end")
        else:
            self.log.yview_moveto(first)
        self.displayed_log = count

    def _save_csv(self, title, filename, exporter, arguments):
        path = filedialog.asksaveasfilename(parent=self.root, title=title, initialfile=filename,
                                            defaultextension=".csv", filetypes=(("CSV", "*.csv"),))
        if path:
            try:
                exporter(path, *arguments())
            except (OSError, ValueError) as error:
                messagebox.showerror("Ошибка экспорта", f"Не удалось сохранить CSV.\n{error}", parent=self.root)
            else:
                messagebox.showinfo("Экспорт завершён", f"Файл сохранён.\n{path}", parent=self.root)

    def _export_history(self):
        sim = self.sim
        self._save_csv("Экспорт истории", f"history-{sim.number}.csv", export_history,
                       lambda: (sim.number, sim.scenario.name, sim.history))

    def _export_results(self):
        self._save_csv("Экспорт результатов", "experiments.csv", export_experiments,
                       lambda: ([*self.sim.archived, self.sim.summary()],))

    def _show_analysis(self):
        if self.analysis is None:
            self.analysis = AnalysisDialog(self)
        self.analysis.window.deiconify()
        self.analysis.window.lift()

    def _close(self):
        self._cancel_tick()
        self.root.destroy()


class AnalysisDialog:
    def __init__(self, app):
        self.app = app
        self.window = tk.Toplevel(app.root, bg=BG)
        self.window.title("Результаты экспериментов")
        self.window.transient(app.root)
        self.window.minsize(635, 370)
        self.window.protocol("WM_DELETE_WINDOW", self._close)

        card = panel(self.window)
        card.pack(fill="both", expand=True, padx=12, pady=12)
        label(card, "Результаты экспериментов", size=20, bold=True).pack(anchor="w", padx=13, pady=(11, 6))
        self.choice = ttk.Combobox(card, state="readonly", font=font())
        self.choice.pack(fill="x", padx=13)
        self.choice.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        self.indicators = label(card, justify="left", anchor="w")
        self.indicators.pack(fill="x", padx=13, pady=8)

        columns = ("device", "minutes", "energy", "switches")
        self.table = ttk.Treeview(card, columns=columns, show="headings", height=4, selectmode="none")
        for column, title, width in zip(columns, ("Устройство", "Работа, мин", "Энергия, кВт·ч", "Переключения"),
                                         (160, 115, 135, 135)):
            self.table.heading(column, text=title, anchor="w")
            self.table.column(column, width=width, anchor="w")
        for device in Device:
            self.table.insert("", "end", iid=device.name)
        self.table.pack(fill="x", padx=13)
        actions = tk.Frame(card, bg=WHITE)
        actions.pack(fill="x", padx=13, pady=9)
        button(actions, "Закрыть", self._close).pack(side="right")
        button(actions, "CSV результатов", app._export_results).pack(side="right", padx=7)
        self.refresh()

    def refresh(self):
        sim = self.app.sim
        current = sim.summary()
        choices = (f"Текущий · № {current.number} · {current.scenario}", *(
            f"№ {item.number} · {item.scenario}" for item in sim.archived
        ))
        index = max(0, self.choice.current())
        if tuple(self.choice["values"]) != choices:
            self.choice.configure(values=choices)
            self.choice.current(index)
        result = sim.archived[index - 1] if index else current
        reached = result.normalization
        reached_text = duration(reached.minute) if reached else "не достигнута"
        self.indicators.configure(text=(
            f"Начало · {number(result.initial.temperature, 2)} °C / {number(result.initial.humidity, 2)} %\n"
            f"Конец · {number(result.final.temperature, 2)} °C / {number(result.final.humidity, 2)} %\n"
            f"Первая нормализация · {reached_text}     Длительность · {duration(result.duration)}\n"
            f"Энергия · {number(result.energy_kwh, 4)} кВт·ч     Переключения · {result.switches}"
        ))
        for usage in result.equipment:
            self.table.item(usage.device.name, values=(usage.device.label, usage.minutes,
                                                       number(usage.energy_kwh, 4), usage.switches))

    def _close(self):
        self.app.analysis = None
        self.window.destroy()
