"""
Экранное время - приложение для Windows.
Считает время по программам и показывает статистику прямо в окне.
Только стандартная библиотека Python 3.8+ (tkinter входит в установку Python).
Запуск: python screentime.py   (или pythonw screentime.py без консоли)
"""
import ctypes
import json
import os
import calendar
import threading
import time
import tkinter as tk
from ctypes import wintypes
from datetime import date, timedelta
from tkinter import ttk

import sys
if getattr(sys, "frozen", False):   # запущено как .exe
    BASE = os.path.dirname(sys.executable)
else:
    BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
IDLE_LIMIT = 60   # секунд без ввода - время не считается
SAVE_EVERY = 30


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def active_app():
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = k.OpenProcess(0x1000, False, pid.value)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(520)
        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
    finally:
        k.CloseHandle(h)
    return None


def idle_seconds():
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0


def day_file(d):
    return os.path.join(DATA, f"{d.isoformat()}.json")


def load(d):
    try:
        with open(day_file(d), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(d, stats):
    os.makedirs(DATA, exist_ok=True)
    tmp = day_file(d) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    os.replace(tmp, day_file(d))


def fmt(sec):
    sec = int(sec)
    return f"{sec // 3600}ч {sec % 3600 // 60:02d}м"


MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль",
          "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"]
_cache = {}


def load_cached(d):
    """Прошедшие дни не меняются, поэтому читаем их с диска один раз."""
    if d not in _cache:
        _cache[d] = load(d)
    return _cache[d]


def first_day():
    try:
        names = [n[:-5] for n in os.listdir(DATA) if n.endswith(".json")]
        return min(date.fromisoformat(n) for n in names)
    except (OSError, ValueError):
        return date.today()


class Tracker(threading.Thread):
    """Фоновый поток: раз в секунду добавляет время активной программе."""

    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.today = date.today()
        self.stats = load(self.today)
        self.paused = False

    def run(self):
        last_save = time.time()
        while True:
            time.sleep(1)
            with self.lock:
                if date.today() != self.today:
                    save(self.today, self.stats)
                    _cache[self.today] = dict(self.stats)
                    self.today = date.today()
                    self.stats = load(self.today)
                if not self.paused and idle_seconds() < IDLE_LIMIT:
                    app = active_app()
                    if app:
                        self.stats[app] = self.stats.get(app, 0) + 1
                if time.time() - last_save >= SAVE_EVERY:
                    save(self.today, self.stats)
                    last_save = time.time()

    def snapshot(self, start, end):
        """Возвращает (время по программам, время по дням) за период."""
        with self.lock:
            apps, per_day = {}, {}
            d = start
            while d <= end:
                src = self.stats if d == self.today else load_cached(d)
                per_day[d] = sum(src.values())
                for a, s in src.items():
                    apps[a] = apps.get(a, 0) + s
                d += timedelta(days=1)
            return apps, per_day

    def flush(self):
        with self.lock:
            save(self.today, self.stats)


class DatePicker(tk.Toplevel):
    """Простой календарь для выбора даты."""

    def __init__(self, parent, current, on_pick):
        super().__init__(parent)
        self.title("Выберите дату")
        self.resizable(False, False)
        self.transient(parent)
        self.on_pick = on_pick
        self.year, self.month = current.year, current.month
        self.current = current
        head = ttk.Frame(self, padding=6)
        head.pack(fill="x")
        ttk.Button(head, text="<", width=3, command=lambda: self.shift(-1)).pack(side="left")
        self.title_lbl = ttk.Label(head, anchor="center", font=("Segoe UI", 10, "bold"))
        self.title_lbl.pack(side="left", expand=True, fill="x")
        ttk.Button(head, text=">", width=3, command=lambda: self.shift(1)).pack(side="right")
        self.grid_frame = ttk.Frame(self, padding=6)
        self.grid_frame.pack()
        self.draw()

    def shift(self, delta):
        m = self.month + delta
        self.year += (m - 1) // 12
        self.month = (m - 1) % 12 + 1
        self.draw()

    def draw(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.title_lbl.config(text=f"{MONTHS[self.month - 1]} {self.year}")
        for c, name in enumerate(["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]):
            ttk.Label(self.grid_frame, text=name, width=4, anchor="center").grid(row=0, column=c)
        for r, week in enumerate(calendar.Calendar(0).monthdayscalendar(self.year, self.month), 1):
            for c, day in enumerate(week):
                if day:
                    d = date(self.year, self.month, day)
                    ttk.Button(self.grid_frame, text=str(day), width=4,
                               command=lambda d=d: self.pick(d)).grid(row=r, column=c)

    def pick(self, d):
        self.on_pick(d)
        self.destroy()


class App(tk.Tk):
    PRESETS = ["Сегодня", "Вчера", "7 дней", "30 дней", "Этот месяц", "Всё время", "Свой период"]

    def __init__(self, tracker):
        super().__init__()
        self.tracker = tracker
        self.title("Экранное время")
        self.geometry("560x680")
        self.minsize(460, 480)
        self.start = self.end = date.today()

        top = ttk.Frame(self, padding=(10, 10, 10, 2))
        top.pack(fill="x")
        ttk.Label(top, text="Период:").pack(side="left")
        self.preset = tk.StringVar(value="Сегодня")
        box = ttk.Combobox(top, values=self.PRESETS, textvariable=self.preset,
                           state="readonly", width=14)
        box.pack(side="left", padx=6)
        box.bind("<<ComboboxSelected>>", lambda e: self.apply_preset())
        self.pause_btn = ttk.Button(top, text="Пауза", command=self.toggle_pause)
        self.pause_btn.pack(side="right")

        rng = ttk.Frame(self, padding=(10, 2))
        rng.pack(fill="x")
        ttk.Label(rng, text="С:").pack(side="left")
        self.start_btn = ttk.Button(rng, width=12, command=lambda: self.choose("start"))
        self.start_btn.pack(side="left", padx=4)
        ttk.Label(rng, text="По:").pack(side="left")
        self.end_btn = ttk.Button(rng, width=12, command=lambda: self.choose("end"))
        self.end_btn.pack(side="left", padx=4)

        self.total = ttk.Label(self, font=("Segoe UI", 20, "bold"), padding=(12, 4, 12, 0))
        self.total.pack(anchor="w")
        self.sub = ttk.Label(self, padding=(12, 0))
        self.sub.pack(anchor="w")

        lim = ttk.Frame(self, padding=(12, 6))
        lim.pack(fill="x")
        ttk.Label(lim, text="Лимит на день, часов (0 - выкл):").pack(side="left")
        self.limit = tk.DoubleVar(value=0)
        ttk.Spinbox(lim, from_=0, to=24, increment=0.5, width=5,
                    textvariable=self.limit).pack(side="left", padx=6)
        self.limit_lbl = ttk.Label(self, padding=(12, 0))
        self.limit_lbl.pack(anchor="w")

        ttk.Label(self, text="По дням", padding=(12, 6, 12, 0)).pack(anchor="w")
        self.days_canvas = tk.Canvas(self, height=110, highlightthickness=0, bg="white")
        self.days_canvas.pack(fill="x", padx=10, pady=(2, 6))
        ttk.Label(self, text="По программам", padding=(12, 0)).pack(anchor="w")
        self.canvas = tk.Canvas(self, highlightthickness=0, bg="white")
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(2, 10))

        self.warned = False
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.refresh()
        self.after(1000, self.tick)

    def apply_preset(self):
        t = date.today()
        p = self.preset.get()
        if p == "Сегодня":
            self.start = self.end = t
        elif p == "Вчера":
            self.start = self.end = t - timedelta(days=1)
        elif p == "7 дней":
            self.start, self.end = t - timedelta(days=6), t
        elif p == "30 дней":
            self.start, self.end = t - timedelta(days=29), t
        elif p == "Этот месяц":
            self.start, self.end = t.replace(day=1), t
        elif p == "Всё время":
            self.start, self.end = first_day(), t
        self.refresh()

    def choose(self, which):
        def on_pick(d):
            if which == "start":
                self.start = d
                if self.end < d:
                    self.end = d
            else:
                self.end = d
                if self.start > d:
                    self.start = d
            self.preset.set("Свой период")
            self.refresh()
        DatePicker(self, self.start if which == "start" else self.end, on_pick)

    def toggle_pause(self):
        self.tracker.paused = not self.tracker.paused
        self.pause_btn.config(text="Продолжить" if self.tracker.paused else "Пауза")

    def tick(self):
        self.refresh()
        self.after(1000, self.tick)

    def refresh(self):
        today = date.today()
        # пресеты "до сегодня" сдвигаются сами после полуночи
        if self.preset.get() in ("Сегодня", "7 дней", "30 дней", "Этот месяц") and self.end != today:
            self.apply_preset()
            return
        self.start_btn.config(text=self.start.strftime("%d.%m.%Y"))
        self.end_btn.config(text=self.end.strftime("%d.%m.%Y"))
        apps, per_day = self.tracker.snapshot(self.start, self.end)
        total = sum(apps.values())
        n = len(per_day)
        self.total.config(text=fmt(total))
        self.sub.config(text=f"Дней: {n}, в среднем за день: {fmt(total / n)}" if n > 1 else "")

        try:
            limit = float(self.limit.get()) * 3600
        except (tk.TclError, ValueError):
            limit = 0
        used = self.tracker.snapshot(today, today)[0]
        used = sum(used.values())
        if limit > 0:
            left = limit - used
            self.limit_lbl.config(
                text=f"Сегодня осталось: {fmt(left)}" if left > 0 else "Лимит на сегодня исчерпан!")
            if left <= 0 and not self.warned:
                self.warned = True
                self.bell()
        else:
            self.limit_lbl.config(text="")
            self.warned = False

        self.draw_days(per_day, limit)
        self.draw_apps(apps)

    def draw_days(self, per_day, limit):
        c = self.days_canvas
        c.delete("all")
        w, h = max(c.winfo_width(), 300), 110
        days = list(per_day.items())
        if len(days) > 62:   # слишком много столбиков - объединяем по неделям
            weeks = {}
            for d, s in days:
                key = d - timedelta(days=d.weekday())
                weeks[key] = weeks.get(key, 0) + s
            days = list(weeks.items())
        top = max([s for _, s in days] + [limit, 1])
        slot = (w - 20) / len(days)
        for i, (d, s) in enumerate(days):
            x = 10 + i * slot
            bh = (h - 30) * s / top
            color = "#d9534f" if limit and s > limit and len(days) == len(per_day) else "#4a7bd0"
            c.create_rectangle(x + 1, h - 18 - bh, x + max(slot - 1, 2), h - 18, fill=color, width=0)
            if slot >= 18 or i % max(int(18 / slot), 1) == 0:
                c.create_text(x + slot / 2, h - 8, text=str(d.day), font=("Segoe UI", 7))
        if limit and len(days) == len(per_day):
            y = h - 18 - (h - 30) * limit / top
            c.create_line(10, y, w - 10, y, fill="#d9534f", dash=(3, 3))

    def draw_apps(self, data):
        c = self.canvas
        c.delete("all")
        if not data:
            c.create_text(10, 10, anchor="nw", text="За этот период данных нет", fill="gray")
            return
        w = max(c.winfo_width(), 300)
        top_val = max(data.values())
        y = 8
        for app, s in sorted(data.items(), key=lambda x: -x[1])[:20]:
            c.create_text(4, y, anchor="nw", text=app.replace(".exe", ""), font=("Segoe UI", 10))
            c.create_text(w - 8, y, anchor="ne", text=fmt(s), font=("Segoe UI", 10))
            c.create_rectangle(4, y + 20, 4 + (w - 16) * s / top_val, y + 28, fill="#4a7bd0", width=0)
            y += 38

    def on_close(self):
        self.tracker.flush()
        self.destroy()


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("Программа работает только в Windows.")
    t = Tracker()
    t.start()
    App(t).mainloop()
