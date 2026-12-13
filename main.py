"""Touch-friendly Kivy port of grafy_stanic_edited.pyw.

CHMI JSON is parsed directly. This keeps the original UTC -> Europe/Prague
logic while avoiding pandas, which is an unnecessarily difficult Android
native dependency for the operations this app needs.
"""
from __future__ import annotations

import io
import json
import math
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from functools import partial
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.backends.backend_agg import FigureCanvasAgg

from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.spinner import Spinner
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelItem
from kivy.uix.textinput import TextInput
from kivy.uix.scrollview import ScrollView

BASE_URL = "https://opendata.chmi.cz/meteorology/climate/now/data/"
META_URL = "https://opendata.chmi.cz/meteorology/climate/now/metadata/meta1-{date}.json"
LOCAL_TZ = ZoneInfo("Europe/Prague")
ELEMENTS = ["T", "TPM", "Fmax", "Fprum", "H", "SSV10M", "D", "P", "SRA10M", "SCEa", "SCE"]
ELEMENT_NAMES = {
    "T": "Teplota (°C)", "TPM": "Teplota přízemní (°C)",
    "Fprum": "Vítr průměrný (m/s)", "Fmax": "Vítr nárazy (m/s)",
    "SRA10M": "Srážky 10 min (mm)", "H": "Vlhkost (%)",
    "SSV10M": "Sluneční svit (s)", "P": "Tlak (hPa)",
    "SCEa": "Sněhová pokrývka (cm)", "SCE": "Sněhová pokrývka (cm)",
}
REGION_MEASUREMENTS = {
    "Teplota": "T", "T přízemní": "TPM", "Vítr průměrný": "Fprum",
    "Vítr nárazy": "Fmax", "Srážky": "SRA10M", "Vlhkost": "H",
}
REGIONS = {
    "JM": {
        "full": ["Tišnov, Hájek", "Protivanov", "Ivanovice na Hané", "Brno, Žabovřesky", "Troubsko", "Brno, Tuřany", "Nemochovice", "Ždánice", "Pohořelice", "Kobylí", "Kuchařovice", "Brod nad Dyjí", "Radějov", "Dyjákovice", "Lednice"],
        "precip_only": ["Olešnice", "Obora", "Podivice", "Bukovinka", "Džbánice", "Střelice", "Šatov"],
    },
    "VY": {
        "full": ["Svratouch", "Nedvězí", "Havlíčkův Brod", "Libice nad Doubravou", "Přibyslav, Hřiště", "Bystřice nad Pernštejnem", "Herálec", "Vatín", "Košetice", "Nový Rychnov", "Hubenov", "Jihlava, Hruškové Dvory", "Velké Meziříčí", "Černovice", "Počátky", "Sedlec", "Dukovany", "Moravské Budějovice"],
        "precip_only": ["Habry", "Krucemburk", "Kadov", "Žďár nad Sázavou", "Nové Město na Moravě", "Humpolec", "Štoky", "Radostín", "Pacov", "Vysoké Studnice", "Kamenice nad Lipou, Vodná", "Třešť", "Brtnice", "Nová Ves", "Jemnice", "Náměšť nad Oslavou"],
    },
    "ZL": {
        "full": ["Rožnov pod Radhoštěm", "Valašské Meziříčí", "Horní Bečva", "Velké Karlovice", "Bystřice pod Hostýnem", "Kateřinice, Ojičná", "Vsetín", "Hošťálková, Maruška", "Hošťálková", "Holešov", "Kroměříž", "Valašská Senice", "Zlín", "Vizovice", "Luhačovice, Kladná-Žilín", "Bojkovice", "Štítná nad Vláří", "Staré Město", "Strání", "Žítková", "Kašava, pod Rablinů", "Držková", "Nový Hrozenkov, Kohútka", "Velké Karlovice, Benešky", "Horní Bečva, Kudlačena"],
        "precip_only": ["Valašská Bystřice", "Huslenky, Kychová", "Horní Lhota", "Vlkoš", "Staré Hutě", "Hluk"],
    },
}
COLORS = {"T": "red", "TPM": "#9636b6", "Fmax": "#967b60", "Fprum": "green", "H": "#09f8f8", "SSV10M": "gold", "D": "black", "P": "black", "SRA10M": "blue", "SCEa": "#3eab8e", "SCE": "#3eab8e"}
_CACHE: dict[str, tuple[float, object]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL = 300


def _json_url(url: str):
    now = datetime.now().timestamp()
    with _CACHE_LOCK:
        cached = _CACHE.get(url)
        if cached and now - cached[0] < _CACHE_TTL:
            return cached[1]
    req = Request(url, headers={"User-Agent": "Grafy-stanic-CHMU/1.0"})
    with urlopen(req, timeout=15) as response:
        value = json.loads(response.read().decode("utf-8"))
    with _CACHE_LOCK:
        _CACHE[url] = (now, value)
        if len(_CACHE) > 400:
            expired = [key for key, (saved, _) in _CACHE.items() if now - saved >= _CACHE_TTL]
            for key in expired:
                _CACHE.pop(key, None)
            while len(_CACHE) > 400:
                _CACHE.pop(next(iter(_CACHE)))
    return value


def _station_metadata(payload):
    rows = payload["data"]["data"]["values"]
    return {f"{r[2]} ({r[1]})": {"wsi": r[0], "elevation": _number(r[5])} for r in rows}


def _number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _records_for_url(wsi: str, day: str, elements=None):
    payload = _json_url(f"{BASE_URL}10m-{wsi}-{day}.json")
    table = payload["data"]["data"]
    headers = table["header"].split(",")
    wanted = set(elements or ELEMENTS)
    records = []
    for row in table["values"]:
        item = dict(zip(headers, row))
        element = item.get("ELEMENT")
        value = _number(item.get("VAL"))
        if element not in wanted or value is None:
            continue
        try:
            dt = datetime.fromisoformat(str(item["DT"]).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            records.append((dt.astimezone(LOCAL_TZ), element, value))
        except (ValueError, TypeError, KeyError):
            continue
    return records


def _fetch_days(wsi: str, days: list[str], elements=None):
    records = []
    with ThreadPoolExecutor(max_workers=min(3, len(days) or 1)) as pool:
        jobs = [pool.submit(_records_for_url, wsi, day, elements) for day in days]
        for job in as_completed(jobs):
            try:
                records.extend(job.result())
            except Exception:
                # Missing daily files are expected at the edges of the feed.
                continue
    records.sort(key=lambda item: item[0])
    return records


def _days_for_last_three_local_dates():
    today = datetime.now(LOCAL_TZ).date()
    return [(today - timedelta(days=i)).strftime("%Y%m%d") for i in (2, 1, 0)]


def _style_time_axis(ax, start, end):
    ax.set_xlim(start, end)
    cursor = start.replace(minute=0, second=0, microsecond=0)
    cursor -= timedelta(hours=cursor.hour % 4)
    while cursor <= end:
        ax.axvline(cursor, color="lightblue", linestyle="--", linewidth=.5, zorder=0)
        cursor += timedelta(hours=4)
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0, 4, 8, 12, 16, 20], tz=LOCAL_TZ))
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, pos: mdates.num2date(x, tz=LOCAL_TZ).strftime("%H:%M\n%d.%m.%Y") if mdates.num2date(x, tz=LOCAL_TZ).hour == 0 else mdates.num2date(x, tz=LOCAL_TZ).strftime("%H:%M")))
    ax.tick_params(axis="x", labelsize=8, pad=5)


def _individual_figure(station_name, info, records):
    data: dict[str, dict[datetime, float]] = {}
    for dt, element, value in records:
        data.setdefault(element, {})[dt] = value
    all_times = sorted({dt for series in data.values() for dt in series})
    if not all_times:
        raise ValueError("Pro tuto stanici nejsou dostupná data.")
    end = all_times[-1]
    start = max(all_times[0], end - timedelta(hours=48))
    fig, base = plt.subplots(figsize=(11, 6), dpi=130)
    base.set_yticks([])
    base.spines["left"].set_visible(False)
    axes: dict[str, object] = {"temp": base}

    def twin(key, offset):
        axis = base.twinx()
        axis.spines["right"].set_position(("outward", offset))
        axis.patch.set_visible(False)
        axes[key] = axis
        return axis

    temps = []
    for code in ("T", "TPM"):
        if data.get(code):
            temps.extend(data[code].values())
    if temps:
        a = twin("temperature", 0)
        for code in ("T", "TPM"):
            if data.get(code):
                points = sorted(data[code].items())
                a.plot([x for x, _ in points], [y for _, y in points], color=COLORS[code], linewidth=1.2)
        lo, hi = min(temps), max(temps)
        pad = 10
        a.set_ylim(lo - pad, hi + pad)
        a.tick_params(axis="y", colors="red", labelsize=8)
        for y in range(math.floor(a.get_ylim()[0] / 5) * 5, math.ceil(a.get_ylim()[1] / 5) * 5 + 1, 5):
            a.axhline(y, color="lightblue", linestyle="--", linewidth=.5, zorder=0)
        fig.text(.755, .95, "°C", color="red")
    if data.get("Fmax") or data.get("Fprum"):
        a = twin("wind", 30)
        for code in ("Fmax", "Fprum"):
            if data.get(code):
                points = sorted(data[code].items())
                a.plot([x for x, _ in points], [y for _, y in points], color=COLORS[code], linewidth=1)
        top = max(data.get("Fmax", {}).values()) if data.get("Fmax") else 15
        a.set_ylim(0, max(4, top * 1.2))
        a.tick_params(axis="y", colors="green", labelsize=8)
        fig.text(.77, .95, "m/s", color="green")
    for code, offset, ylim, unit in (("H", 60, (0, 100), "%"), ("SSV10M", 90, (0, 601), "s"), ("D", 120, (0, 360), "°"), ("SRA10M", 150, None, "mm"), ("P", 180, None, "hPa"), ("SCEa", 210, None, "cm"), ("SCE", 210, None, "cm")):
        if not data.get(code):
            continue
        a = twin(code, offset)
        pts = sorted(data[code].items())
        if code in ("D", "SCEa", "SCE"):
            a.scatter([x for x, _ in pts], [y for _, y in pts], color=COLORS[code], s=18 if code != "D" else 3, marker="D" if code != "D" else "o")
        else:
            a.plot([x for x, _ in pts], [y for _, y in pts], color=COLORS[code], linewidth=1)
        vals = [y for _, y in pts]
        if code == "H": a.set_ylim(0, 100)
        elif code == "SSV10M": a.set_ylim(0, 601)
        elif code == "D": a.set_ylim(0, 360)
        elif code in ("Fmax", "Fprum"): a.set_ylim(0, max(4, max(vals) * 1.2))
        elif code == "SRA10M":
            a.set_ylim(0, max(4, max(vals) * 1.2))
            daily: dict[object, float] = {}
            for dt, val in pts: daily[dt.date()] = daily.get(dt.date(), 0.0) + val
            for day, total in daily.items():
                xpos = end if day == end.date() else datetime.combine(day, datetime.max.time(), tzinfo=LOCAL_TZ)
                if start <= xpos <= end and total:
                    a.text(xpos, a.get_ylim()[1] * .99, f"{total:.1f}", color="blue", fontsize=7, ha="right", va="top")
        else:
            lo, hi = min(vals), max(vals)
            a.set_ylim(lo - 10, hi + 10) if hi != lo else a.set_ylim(lo - 10, hi + 10)
        a.tick_params(axis="y", colors=COLORS[code], labelsize=8)
        fig.text(.77 + min(offset, 210) / 210 * .16, .95, unit, color=COLORS[code])
    pressure = data.get("P_hm")
    if not pressure and data.get("P") and data.get("T") and info.get("elevation") is not None:
        pressure = {}
        for dt, p in data["P"].items():
            t = data["T"].get(dt)
            if t is not None:
                h = info["elevation"]
                pressure[dt] = p * ((1 - (0.0065 * h) / (t + 273.15 + 0.0065 * h + 1)) ** -5.257)
    if pressure:
        a = twin("pressure", 180)
        points = sorted(pressure.items())
        a.plot([x for x, _ in points], [y for _, y in points], color="black", linewidth=1)
        a.set_ylim(min(y for _, y in points) - 10, max(y for _, y in points) + 10)
        a.tick_params(axis="y", colors="black", labelsize=8)
    _style_time_axis(axes.get("temperature", base), start, end)
    elevation = info.get("elevation")
    fig.suptitle(f"{station_name}, {elevation:.0f} m n. m." if elevation is not None else station_name, y=.98)
    fig.text(.5, .04, "Čas (Europe/Prague)", ha="center")
    fig.subplots_adjust(left=.05, right=.72, top=.91, bottom=.16)
    return fig, list(axes.values()), records


def _regional_figure(region, element, series_by_station):
    valid = [(name, pts) for name, pts in series_by_station.items() if pts]
    all_times = [dt for _, pts in valid for dt, _ in pts]
    if not all_times:
        raise ValueError("Pro vybranou oblast a měření nejsou dostupná data.")
    all_values = []
    fig, ax = plt.subplots(figsize=(11, 6), dpi=130)
    ax.yaxis.tick_right()
    ax.yaxis.set_label_position("right")
    cmap = plt.get_cmap("tab20")
    extra = ["#ffd700", "#ff1493", "#00ffff", "#000000", "#ff8c00"]
    plotted = []
    for i, (name, points) in enumerate(valid):
        points = sorted(points)
        values = []
        if element == "SRA10M":
            totals: dict[object, float] = {}
            for dt, val in points:
                totals[dt.date()] = totals.get(dt.date(), 0.0) + val
                values.append((dt, totals[dt.date()]))
        else:
            values = points
        plotted.append((name, values))
        color = cmap.colors[i % len(cmap.colors)] if i < len(cmap.colors) else extra[(i - len(cmap.colors)) % len(extra)]
        ax.plot([x for x, _ in values], [y for _, y in values], label=name, color=color)
        all_values.extend(y for _, y in values)
    if element in ("SRA10M", "Fprum", "Fmax"):
        ax.set_ylim(0, max(1, max(all_values) * 1.1))
    if element in ("T", "TPM"): step = 5
    elif element in ("Fprum", "Fmax"): step = 2
    elif element == "SRA10M": step = 1
    elif element == "H": step = 10
    else: step = None
    if step:
        lo, hi = ax.get_ylim()
        for y in np.arange(math.floor(lo / step) * step, math.ceil(hi / step) * step + step, step):
            ax.axhline(y, color="lightblue", linestyle="--", linewidth=.5, zorder=0)
    end = max(all_times)
    start = end - timedelta(hours=48)
    _style_time_axis(ax, start, end)
    unit = {"T": "°C", "TPM": "°C", "Fprum": "m/s", "Fmax": "m/s", "SRA10M": "mm", "H": "%"}.get(element, "")
    annotation = ax.annotate("", xy=(0, 0), xytext=(12, 12), textcoords="offset points", bbox=dict(boxstyle="round", fc="white", ec="gray", alpha=.95), arrowprops=dict(arrowstyle="->"), zorder=100)
    annotation.set_visible(False)
    ax.set_title(f"{region} – {('Srážky kumulativní od půlnoci (mm)' if element == 'SRA10M' else ELEMENT_NAMES.get(element, element))}")
    ax.legend(fontsize=7, loc="upper left", ncol=3)
    fig.tight_layout()
    return fig, [ax], plotted, annotation, unit


class GraphImage(Image):
    """Matplotlib Agg raster with pinch zoom, drag pan and nearest-point tap."""
    def __init__(self, **kwargs):
        super().__init__(allow_stretch=True, keep_ratio=True, **kwargs)
        self.fig = None
        self.axes = []
        self.records = []
        self.regional = []
        self.annotation = None
        self.unit = ""
        self.touch_points = {}
        self.gesture_start = None
        self.original_limits = []
        self.zoomed = False

    def show_figure(self, fig, axes, records=None, regional=None, annotation=None, unit=""):
        self.fig, self.axes = fig, axes
        self.records = records or []
        self.regional = regional or []
        self.annotation, self.unit = annotation, unit
        self.original_limits = [(a.get_xlim(), a.get_ylim()) for a in axes]
        self.zoomed = False
        self._render()

    def _render(self):
        if self.fig is None: return
        canvas = FigureCanvasAgg(self.fig)
        canvas.draw()
        buffer = io.BytesIO()
        self.fig.savefig(buffer, format="png", dpi=105, facecolor="#f6f7fb")
        buffer.seek(0)
        self.texture = CoreImage(buffer, ext="png").texture
        self.canvas.ask_update()

    def reset_zoom(self):
        if not self.fig: return
        for axis, (xlim, ylim) in zip(self.axes, self.original_limits):
            axis.set_xlim(xlim); axis.set_ylim(ylim)
        self.zoomed = False
        self._render()

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos): return super().on_touch_down(touch)
        touch.grab(self)
        self.touch_points[touch.uid] = touch.pos
        if len(self.touch_points) == 1:
            self.gesture_start = touch.pos
        elif len(self.touch_points) == 2:
            pts = list(self.touch_points.values())
            self.pinch_dist = max(1, math.dist(pts[0], pts[1]))
            self.pinch_center = ((pts[0][0]+pts[1][0])/2, (pts[0][1]+pts[1][1])/2)
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self: return super().on_touch_move(touch)
        old = self.touch_points.get(touch.uid, touch.pos)
        self.touch_points[touch.uid] = touch.pos
        if not self.axes: return True
        axis = self.axes[0]
        if len(self.touch_points) >= 2:
            pts = list(self.touch_points.values())
            dist = max(1, math.dist(pts[0], pts[1]))
            factor = min(2.0, max(.5, self.pinch_dist / dist))
            self._zoom_at(self.pinch_center, factor)
            self.pinch_dist = dist
            self.pinch_center = ((pts[0][0]+pts[1][0])/2, (pts[0][1]+pts[1][1])/2)
        elif self.zoomed:
            dx = (touch.x-old[0]) / max(1, self.width)
            dy = (touch.y-old[1]) / max(1, self.height)
            for a in self.axes:
                ax0, ax1 = a.get_xlim(); ay0, ay1 = a.get_ylim()
                a.set_xlim(ax0 - dx*(ax1-ax0), ax1 - dx*(ax1-ax0))
                a.set_ylim(ay0 - dy*(ay1-ay0), ay1 - dy*(ay1-ay0))
            self._render()
        return True

    def on_touch_up(self, touch):
        if touch.grab_current is not self: return super().on_touch_up(touch)
        touch.ungrab(self)
        self.touch_points.pop(touch.uid, None)
        if len(self.touch_points) == 0 and self.gesture_start and math.dist(touch.pos, self.gesture_start) < dp(12):
            if self.regional: self._inspect(touch.pos)
            self.gesture_start = None
        return True

    def _zoom_at(self, center, factor):
        axis = self.axes[0]
        # Approximate axes coordinates from normalized graph coordinates.
        fx = min(1, max(0, (center[0]-self.x)/max(1, self.width)))
        fy = min(1, max(0, (center[1]-self.y)/max(1, self.height)))
        for a in self.axes:
            x0, x1 = a.get_xlim(); y0, y1 = a.get_ylim()
            cx, cy = x0+fx*(x1-x0), y0+fy*(y1-y0)
            a.set_xlim(cx-(cx-x0)/factor, cx+(x1-cx)/factor)
            a.set_ylim(cy-(cy-y0)/factor, cy+(y1-cy)/factor)
        self.zoomed = True
        self._render()

    def _inspect(self, pos):
        if not self.fig or not self.regional: return
        axis = self.axes[0]
        # Respect the plotted axes rectangle inside the rendered figure.
        px = (pos[0]-self.x)/max(1, self.width)*self.fig.get_figwidth()*self.fig.dpi
        py = (pos[1]-self.y)/max(1, self.height)*self.fig.get_figheight()*self.fig.dpi
        target = (px, py)
        best = None
        for name, pts in self.regional:
            finite = [(dt, val) for dt, val in pts if math.isfinite(val)]
            if not finite: continue
            display = axis.transData.transform([(mdates.date2num(dt), val) for dt, val in finite])
            distances = np.hypot(display[:, 0]-target[0], display[:, 1]-target[1])
            i = int(np.argmin(distances))
            if best is None or distances[i] < best[0]: best = (distances[i], finite[i], name)
        if best and best[0] < 35:
            _, (dt, value), name = best
            self.annotation.xy = (mdates.date2num(dt), value)
            self.annotation.set_text(f"{name}\n{dt:%d.%m.%Y %H:%M}\n{value:.1f} {self.unit}")
            self.annotation.set_visible(True)
        else:
            self.annotation.set_visible(False)
        self._render()


class MainUI(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", spacing=dp(6), padding=dp(8), **kwargs)
        self.metadata = {}
        self.busy = False
        self._status("Stahuji seznam stanic…")
        self.tabs = TabbedPanel(do_default_tab=False, tab_width=dp(110), size_hint_y=.28)
        self.add_widget(self.tabs)
        self.station_tab = TabbedPanelItem(text="Stanice")
        self.region_tab = TabbedPanelItem(text="Kraje")
        self.tabs.add_widget(self.station_tab); self.tabs.add_widget(self.region_tab)
        self._build_station_tab(); self._build_region_tab()
        self.graph = GraphImage(size_hint_y=.67)
        self.add_widget(self.graph)
        self.reset_button = Button(text="Obnovit přiblížení", size_hint_y=None, height=dp(46))
        self.reset_button.bind(on_release=lambda *_: self.graph.reset_zoom())
        self.add_widget(self.reset_button)
        self.status = Label(text="Připraveno", size_hint_y=None, height=dp(30), halign="left", valign="middle")
        self.status.bind(size=lambda o, s: setattr(o, "text_size", s))
        self.add_widget(self.status)
        self.summary_scroll = None
        threading.Thread(target=self._load_metadata, daemon=True).start()

    def _build_station_tab(self):
        root = BoxLayout(orientation="vertical", spacing=dp(4), padding=dp(4))
        self.search = TextInput(hint_text="Hledat stanici…", multiline=False, size_hint_y=None, height=dp(44))
        self.search.bind(text=self._filter_stations)
        root.add_widget(self.search)
        self.station_picker = Spinner(text="Vyberte stanici", values=(), size_hint_y=None, height=dp(44))
        root.add_widget(self.station_picker)
        buttons = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(4))
        for label, query in (("Dukovany", "Dukovany"), ("Brno, Žabovřesky", "Brno, Žabovřesky")):
            b = Button(text=label); b.bind(on_release=partial(self._quick_station, query)); buttons.add_widget(b)
        root.add_widget(buttons)
        show = Button(text="Zobrazit", size_hint_y=None, height=dp(46)); show.bind(on_release=self._show_station)
        root.add_widget(show)
        self.station_tab.add_widget(root)

    def _build_region_tab(self):
        root = BoxLayout(orientation="vertical", spacing=dp(4), padding=dp(4))
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(4))
        self.region_picker = Spinner(text="JM", values=tuple(REGIONS))
        self.measure_picker = Spinner(text="Teplota", values=tuple(REGION_MEASUREMENTS))
        row.add_widget(self.region_picker); row.add_widget(self.measure_picker); root.add_widget(row)
        show = Button(text="Zobrazit", size_hint_y=None, height=dp(46)); show.bind(on_release=self._show_region)
        root.add_widget(show)
        self.region_tab.add_widget(root)

    def _status(self, message):
        if hasattr(self, "status"): Clock.schedule_once(lambda dt: setattr(self.status, "text", message))

    def _load_metadata(self):
        try:
            day = (datetime.now(LOCAL_TZ).date()-timedelta(days=1)).strftime("%Y%m%d")
            stations = _station_metadata(_json_url(META_URL.format(date=day)))
            Clock.schedule_once(lambda dt: self._metadata_ready(stations))
        except Exception as exc:
            self._status(f"Metadata stanic se nepodařilo načíst: {exc}")

    def _metadata_ready(self, stations):
        self.metadata = stations
        self._filter_stations(self.search, self.search.text)
        self._status(f"Načteno stanic: {len(stations)}")

    def _filter_stations(self, _widget, text):
        values = tuple(name for name in self.metadata if text.casefold() in name.casefold())[:120]
        if hasattr(self, "station_picker"): self.station_picker.values = values

    def _quick_station(self, name, *_):
        cleaned = [(s, s.split(" (")[0].casefold()) for s in self.metadata]
        match = next((s for s, clean in cleaned if clean == name.casefold()), None)
        if match is None:
            match = next((s for s, clean in cleaned if name.casefold() in clean), None)
        if match: self.station_picker.text = match
        else: self._status(f"Stanice {name} není v načtených metadatech.")

    def _start_job(self, work, done):
        if self.busy: return
        self.busy = True
        self._status("Načítám data…")
        def runner():
            try: result = work(); error = None
            except Exception as exc: result = None; error = str(exc)
            Clock.schedule_once(lambda dt: self._finish_job(done, result, error))
        threading.Thread(target=runner, daemon=True).start()

    def _finish_job(self, callback, result, error):
        self.busy = False
        if error: self._status(f"Chyba: {error}")
        else:
            try: callback(result); self._status("Data načtena")
            except Exception as exc: self._status(f"Graf nelze vykreslit: {exc}")

    def _show_station(self, *_):
        name = self.station_picker.text
        if name not in self.metadata:
            self._status("Nejprve vyberte stanici ze seznamu."); return
        info = self.metadata[name]
        days = _days_for_last_three_local_dates()
        self._start_job(lambda: (name, info, _fetch_days(info["wsi"], days)), self._draw_individual)

    def _draw_individual(self, result):
        name, info, records = result
        fig, axes, points = _individual_figure(name, info, records)
        self.graph.show_figure(fig, axes, records=points)
        self._clear_summary()

    def _show_region(self, *_):
        region = self.region_picker.text
        element = REGION_MEASUREMENTS[self.measure_picker.text]
        names = REGIONS[region]["full"] + (REGIONS[region]["precip_only"] if element == "SRA10M" else [])
        candidates = [(full, full.split(" (")[0].casefold(), info) for full, info in self.metadata.items()]
        jobs = []
        for partial_name in names:
            match = next(((full, info) for full, clean, info in candidates if clean == partial_name.casefold()), None)
            if match is None:
                match = next(((full, info) for full, clean, info in candidates if partial_name.casefold() in clean), None)
            if match: jobs.append((partial_name, match[1]))
            else: jobs.append((partial_name, None))
        days = _days_for_last_three_local_dates()
        def work():
            result = {}
            with ThreadPoolExecutor(max_workers=10) as pool:
                futures = {pool.submit(_fetch_days, info["wsi"], days, [element]): name for name, info in jobs if info and info.get("wsi")}
                for future in as_completed(futures):
                    name = futures[future]
                    try: result[name] = [(dt, val) for dt, code, val in future.result() if code == element]
                    except Exception: result[name] = []
            for name, info in jobs:
                result.setdefault(name, [])
            ordered_result = {name: result[name] for name, _ in jobs}
            return region, element, ordered_result
        self._start_job(work, self._draw_region)

    def _draw_region(self, result):
        region, element, raw = result
        fig, axes, valid, annotation, unit = _regional_figure(region, element, raw)
        self.graph.show_figure(fig, axes, regional=valid, annotation=annotation, unit=unit)
        if element == "SRA10M": self._show_precip_summary(raw)
        else: self._clear_summary()

    def _clear_summary(self):
        if self.summary_scroll and self.summary_scroll.parent:
            self.remove_widget(self.summary_scroll)
        self.summary_scroll = None
        if hasattr(self, "graph"):
            self.graph.size_hint_y = .67

    def _show_precip_summary(self, raw):
        self._clear_summary()
        now = datetime.now(LOCAL_TZ)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday_start = today_start - timedelta(days=1)
        all_times = [dt for points in raw.values() for dt, _ in points]
        if not all_times: return
        graph_end = max(all_times)
        wrap = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        wrap.bind(minimum_height=wrap.setter("height"))
        header = BoxLayout(size_hint_y=None, height=dp(28), spacing=dp(3))
        for caption, width in (("[b]Stanice[/b]", .60), ("[b]Dnes (mm)[/b]", .20), ("[b]Včera (mm)[/b]", .20)):
            cell = Label(text=caption, markup=True, size_hint_x=width, halign="left" if width == .60 else "center", valign="middle")
            cell.bind(size=lambda o, s: setattr(o, "text_size", s)); header.add_widget(cell)
        wrap.add_widget(header)
        for name, points in raw.items():
            yesterday = [v for dt, v in points if yesterday_start <= dt < today_start]
            today = [v for dt, v in points if today_start <= dt <= graph_end]
            a = f"{sum(today):.1f}" if today else "—"
            b = f"{sum(yesterday):.1f}" if yesterday else "—"
            row = BoxLayout(size_hint_y=None, height=dp(27), spacing=dp(3))
            cells = ((name, .60, "left"), (a, .20, "center"), (b, .20, "center"))
            for value, width, align in cells:
                cell = Label(text=value, size_hint_x=width, halign=align, valign="middle", shorten=(width == .60), shorten_from="right")
                cell.bind(size=lambda o, s: setattr(o, "text_size", s)); row.add_widget(cell)
            wrap.add_widget(row)
        scroll = ScrollView(size_hint_y=.20, do_scroll_x=False)
        scroll.add_widget(wrap)
        self.summary_scroll = scroll
        self.graph.size_hint_y = .47
        self.add_widget(scroll, index=2)


class GraphStationsApp(App):
    title = "Grafy stanic ČHMÚ"
    def build(self):
        self.root_ui = MainUI()
        return self.root_ui


if __name__ == "__main__":
    GraphStationsApp().run()
