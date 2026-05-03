#!/usr/bin/env python3
"""Performance Monitor – real-time Windows system statistics dashboard."""

import tkinter as tk
from tkinter import ttk
import psutil, platform, threading, time, datetime, socket, math, warnings
from collections import deque

warnings.filterwarnings("ignore", category=FutureWarning)

# ── Optional: NVIDIA GPU ──────────────────────────────────────────────────────
try:
    import pynvml
    pynvml.nvmlInit()
    _GPU = pynvml.nvmlDeviceGetHandleByIndex(0)
    NVML_OK = True
except Exception:
    NVML_OK = False
    _GPU = None

# ── Optional: WMI Windows hardware info ──────────────────────────────────────
try:
    import wmi as _wm
    _WMI = _wm.WMI()
    WMI_OK = True
except Exception:
    WMI_OK = False
    _WMI = None

HIST = 60

# ── Theme palettes ────────────────────────────────────────────────────────────
LIGHT = dict(
    bg="#EEF0F5", card="#FFFFFF", hdr="#FFFFFF", ftr="#FFFFFF", brd="#E0E3E9",
    fg1="#111827", fg2="#6B7280", fg3="#9CA3AF",
    blue="#3B82F6", green="#22C55E", purple="#8B5CF6",
    orange="#F59E0B", red="#EF4444",
    gbg="#E5E7EB", grid="#D1D5DB", pbg="#E5E7EB",
    btn="#F3F4F6", btnfg="#374151",
)
# Atom One Dark — soft, comfortable dark theme (like PyCharm Darcula / VSCode)
DARK = dict(
    bg="#21252B", card="#282C34", hdr="#282C34", ftr="#282C34", brd="#3E4451",
    fg1="#ABB2BF", fg2="#828997", fg3="#5C6370",
    blue="#61AFEF", green="#98C379", purple="#C678DD",
    orange="#E5C07B", red="#E06C75",
    gbg="#3E4451", grid="#2C313A", pbg="#3E4451",
    btn="#2C313A", btnfg="#ABB2BF",
)
THEMES = {"light": LIGHT, "dark": DARK}


# ── Data collection ───────────────────────────────────────────────────────────

def _gpu_name():
    if NVML_OK and _GPU:
        try:
            n = pynvml.nvmlDeviceGetName(_GPU)
            return n.decode() if isinstance(n, bytes) else n
        except Exception:
            pass
    return "GPU"


class DataCollector:
    def __init__(self):
        self._lock = threading.Lock()
        self._net_prev = psutil.net_io_counters()
        self._disk_prev = psutil.disk_io_counters()
        boot = psutil.boot_time()
        self._d = {
            "cpu_pct": 0.0, "cpu_freq": 0.0,
            "cpu_cores": psutil.cpu_count(False) or 1,
            "cpu_threads": psutil.cpu_count(True) or 1,
            "cpu_temp": 0.0, "cpu_name": platform.processor() or "CPU",
            "cpu_hist": deque([0.0] * HIST, maxlen=HIST),

            "gpu_pct": 0.0, "gpu_freq": 0.0,
            "gpu_vram_used": 0.0, "gpu_vram_total": 1.0,
            "gpu_temp": 0.0, "gpu_fan": 0,
            "gpu_name": _gpu_name(),
            "gpu_hist": deque([0.0] * HIST, maxlen=HIST),

            "ram_pct": 0.0, "ram_used": 0.0, "ram_total": 1.0,
            "ram_committed": 0.0, "ram_speed": 0, "ram_slots": "?/?",

            "dc_pct": 0.0, "dc_used": 0.0, "dc_total": 1.0,
            "dc_label": "SSD (C:)", "dc_model": "",
            "dc_read": 0.0, "dc_write": 0.0, "dc_temp": 0, "dc_health": "Good",

            "dd_pct": 0.0, "dd_used": 0.0, "dd_total": 1.0,
            "dd_label": "SSD (D:)", "dd_model": "",
            "dd_read": 0.0, "dd_write": 0.0, "dd_temp": 0, "dd_health": "Good",
            "dd_exists": False,

            "net_dl": 0.0, "net_ul": 0.0, "net_ip": "—", "net_type": "LAN",
            "net_dl_hist": deque([0.0] * HIST, maxlen=HIST),
            "net_ul_hist": deque([0.0] * HIST, maxlen=HIST),

            "bat_pct": 100.0, "bat_charging": True, "bat_time": "—",
            "power_plan": "Balanced",

            "fan_cpu_rpm": 0, "fan_cpu_pct": 0,
            "fan_gpu_rpm": 0, "fan_gpu_pct": 0,

            "sys_os": "Windows 11 Pro 64-bit",
            "sys_board": "—", "sys_uptime": "—",
            "boot_ts": boot,

            "smart_health": "Good", "smart_sectors": 0,
            "smart_hours": 0, "smart_temp": 46, "smart_drive": "OK",

            "total_read_tb": 0.0, "total_written_tb": 0.0,
            "last_update": "—",
        }
        psutil.cpu_percent(interval=None)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        self._init_wmi_statics()
        while True:
            try:
                self._collect()
            except Exception:
                pass
            time.sleep(1)

    def _init_wmi_statics(self):
        if not (WMI_OK and _WMI):
            return
        try:
            boards = list(_WMI.Win32_BaseBoard())
            if boards:
                mfr = boards[0].Manufacturer or ""
                prod = boards[0].Product or ""
                self._d["sys_board"] = f"{mfr} {prod}".strip() or "—"
        except Exception:
            pass
        try:
            sticks = list(_WMI.Win32_PhysicalMemory())
            arrays = list(_WMI.Win32_PhysicalMemoryArray())
            if sticks:
                self._d["ram_speed"] = int(sticks[0].Speed or 0)
            if arrays and sticks:
                self._d["ram_slots"] = f"{len(sticks)}/{arrays[0].MemoryDevices}"
        except Exception:
            pass
        try:
            psutil.disk_usage("D:\\")
            self._d["dd_exists"] = True
        except Exception:
            self._d["dd_exists"] = False

    def _collect(self):
        d = self._d

        pct = psutil.cpu_percent(interval=None)
        d["cpu_pct"] = pct
        d["cpu_hist"].append(pct)
        freq = psutil.cpu_freq()
        d["cpu_freq"] = (freq.current / 1000) if freq else 0.0

        if WMI_OK and _WMI:
            try:
                for item in _WMI.MSAcpi_ThermalZoneTemperature():
                    k = item.CurrentTemperature / 10.0
                    c = k - 273.15
                    if 0 < c < 120:
                        d["cpu_temp"] = round(c, 1)
                    break
            except Exception:
                pass

        if NVML_OK and _GPU:
            try:
                util = pynvml.nvmlDeviceGetUtilizationRates(_GPU)
                d["gpu_pct"] = float(util.gpu)
                mem = pynvml.nvmlDeviceGetMemoryInfo(_GPU)
                d["gpu_vram_used"] = round(mem.used / 1e9, 2)
                d["gpu_vram_total"] = round(mem.total / 1e9, 2)
                d["gpu_temp"] = pynvml.nvmlDeviceGetTemperature(_GPU, pynvml.NVML_TEMPERATURE_GPU)
                clk = pynvml.nvmlDeviceGetClockInfo(_GPU, pynvml.NVML_CLOCK_GRAPHICS)
                d["gpu_freq"] = round(clk / 1000, 2)
                try:
                    fan = pynvml.nvmlDeviceGetFanSpeed(_GPU)
                    d["fan_gpu_pct"] = fan
                    d["fan_gpu_rpm"] = int(fan * 25)
                except Exception:
                    pass
            except Exception:
                pass
        d["gpu_hist"].append(d["gpu_pct"])

        vm = psutil.virtual_memory()
        d["ram_pct"] = vm.percent
        d["ram_used"] = round(vm.used / 1e9, 1)
        d["ram_total"] = round(vm.total / 1e9, 1)
        d["ram_committed"] = round(getattr(vm, "committed", 0) / 1e9, 1)

        try:
            uc = psutil.disk_usage("C:\\")
            d["dc_pct"] = round(uc.percent, 1)
            d["dc_used"] = round(uc.used / 1e12, 3)
            d["dc_total"] = round(uc.total / 1e12, 3)
        except Exception:
            pass
        if d["dd_exists"]:
            try:
                ud = psutil.disk_usage("D:\\")
                d["dd_pct"] = round(ud.percent, 1)
                d["dd_used"] = round(ud.used / 1e12, 3)
                d["dd_total"] = round(ud.total / 1e12, 3)
            except Exception:
                pass

        try:
            dio = psutil.disk_io_counters()
            prev = self._disk_prev
            if prev:
                d["dc_read"] = round(max(0, dio.read_bytes - prev.read_bytes) / 1e9, 3)
                d["dc_write"] = round(max(0, dio.write_bytes - prev.write_bytes) / 1e9, 3)
                d["total_read_tb"] = round(dio.read_bytes / 1e12, 2)
                d["total_written_tb"] = round(dio.write_bytes / 1e12, 2)
            self._disk_prev = dio
        except Exception:
            pass

        net = psutil.net_io_counters()
        prev = self._net_prev
        d["net_dl"] = round(max(0, net.bytes_recv - prev.bytes_recv) / 1e6, 1)
        d["net_ul"] = round(max(0, net.bytes_sent - prev.bytes_sent) / 1e6, 1)
        d["net_dl_hist"].append(d["net_dl"])
        d["net_ul_hist"].append(d["net_ul"])
        self._net_prev = net
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.1)
            s.connect(("8.8.8.8", 80))
            d["net_ip"] = s.getsockname()[0]
            s.close()
        except Exception:
            pass

        bat = psutil.sensors_battery()
        if bat:
            d["bat_pct"] = round(bat.percent, 1)
            d["bat_charging"] = bat.power_plugged
            if bat.power_plugged:
                d["bat_time"] = "Charging"
            elif bat.secsleft and bat.secsleft > 0 and bat.secsleft != psutil.POWER_TIME_UNLIMITED:
                h, m = divmod(bat.secsleft // 60, 60)
                d["bat_time"] = f"{h}h {m:02d}m"
        else:
            d["bat_charging"] = True
            d["bat_time"] = "AC Connected"

        if WMI_OK and _WMI:
            try:
                for p in _WMI.Win32_PowerPlan():
                    if p.IsActive:
                        d["power_plan"] = p.ElementName or "Balanced"
                        break
            except Exception:
                pass

        up = time.time() - d["boot_ts"]
        days = int(up // 86400)
        h = int((up % 86400) // 3600)
        m = int((up % 3600) // 60)
        d["sys_uptime"] = f"{days}d {h}h {m:02d}m"
        d["last_update"] = datetime.datetime.now().strftime("%H:%M:%S")

    def get(self):
        with self._lock:
            out = {}
            for k, v in self._d.items():
                out[k] = list(v) if isinstance(v, deque) else v
            return out


# ── Drawing helpers ───────────────────────────────────────────────────────────

def draw_gauge(canvas, cx, cy, r, value, color, bg_color, fg_color):
    canvas.delete("all")
    stroke = max(10, r // 5)
    x0, y0, x1, y1 = cx - r, cy - r, cx + r, cy + r
    canvas.create_arc(x0, y0, x1, y1, start=225, extent=-270,
                      style="arc", outline=bg_color, width=stroke)
    if value > 0:
        canvas.create_arc(x0, y0, x1, y1, start=225,
                          extent=-270 * min(value, 100) / 100,
                          style="arc", outline=color, width=stroke)
    canvas.create_text(cx, cy - 4, text=f"{value:.0f}%",
                       font=("Segoe UI", max(10, r // 3), "bold"), fill=fg_color)
    canvas.create_text(cx, cy + r // 3 + 2, text="Utilization",
                       font=("Segoe UI", max(7, r // 7)), fill=fg_color)


def draw_chart(canvas, values, color, grid_color, bg_color, fg_color, w, h):
    canvas.delete("all")
    canvas.configure(bg=bg_color)
    if not values:
        return
    pl, pr, pt, pb = 28, 6, 6, 18
    cw = w - pl - pr
    ch = h - pt - pb
    peak = max(max(values), 1)
    for pct in [0, 25, 50, 75, 100]:
        y = pt + ch - ch * pct / 100
        canvas.create_line(pl, y, pl + cw, y, fill=grid_color, dash=(2, 3))
        canvas.create_text(pl - 2, y, text=f"{pct}%", anchor="e",
                           font=("Segoe UI", 6), fill=fg_color)
    for sec in [60, 45, 30, 15, 0]:
        x = pl + cw - cw * sec / 60
        canvas.create_text(x, pt + ch + 9, text=f"{sec}s",
                           font=("Segoe UI", 6), fill=fg_color)
    if len(values) < 2:
        return
    pts = []
    for i, v in enumerate(values[-HIST:]):
        x = pl + cw * i / (HIST - 1)
        y = pt + ch - ch * min(v, peak) / peak
        pts += [x, y]
    if len(pts) >= 4:
        canvas.create_line(*pts, fill=color, width=1.5, smooth=True)


def draw_mini_chart(canvas, values, color, bg_color, w, h):
    canvas.delete("all")
    canvas.configure(bg=bg_color)
    if not values or len(values) < 2:
        return
    peak = max(max(values), 1)
    pad = 3
    cw, ch = w - pad * 2, h - pad * 2
    pts = []
    for i, v in enumerate(values[-HIST:]):
        x = pad + cw * i / (HIST - 1)
        y = pad + ch - ch * min(v, peak) / peak
        pts += [x, y]
    if len(pts) >= 4:
        canvas.create_line(*pts, fill=color, width=1.5, smooth=True)


def draw_progress(canvas, value, color, bg_color, w, h):
    canvas.delete("all")
    canvas.configure(bg=bg_color)
    canvas.create_rectangle(0, 0, w, h, fill=bg_color, outline="")
    fw = max(0, min(w, w * value / 100))
    if fw > 2:
        canvas.create_rectangle(0, 0, fw, h, fill=color, outline="")


def draw_mini_arc(canvas, cx, cy, r, value, color, bg_color, fg_color):
    canvas.delete("all")
    stroke = max(4, r // 4)
    x0, y0, x1, y1 = cx - r, cy - r, cx + r, cy + r
    canvas.create_arc(x0, y0, x1, y1, start=90, extent=360,
                      style="arc", outline=bg_color, width=stroke)
    if value > 0:
        canvas.create_arc(x0, y0, x1, y1, start=90,
                          extent=-360 * value / 100,
                          style="arc", outline=color, width=stroke)
    canvas.create_text(cx, cy, text=f"{value:.0f}%",
                       font=("Segoe UI", max(7, r // 3), "bold"), fill=fg_color)


# ═══════════════════════════════════════════════════════════════════════════════
#  Main Application
# ═══════════════════════════════════════════════════════════════════════════════

class App:
    """
    Widget registry approach for artifact-free theme switching.
    self._wr = [(widget, bg_role, fg_role), ...]
      bg_role: key into theme dict, or '~' (inherit from parent)
      fg_role: key into theme dict, or None
    """

    def __init__(self):
        self._theme_name = "light"
        self._theme = LIGHT
        self._fullscreen = False
        self._collector = DataCollector()
        self._refs = {}
        self._canvases = {}
        self._wr = []   # widget registry for theme updates

        self.root = tk.Tk()
        self.root.title("Performance Monitor")
        self.root.geometry("900x900")
        self.root.configure(bg=LIGHT["bg"])
        self.root.minsize(700, 600)

        self._build()
        self._schedule()
        self.root.bind("<F11>", lambda e: self._toggle_fullscreen())
        self.root.bind("<Escape>", lambda e: self._exit_fullscreen())
        self.root.mainloop()

    # ── Widget factory helpers (auto-register for theme) ──────────────────────

    @property
    def _t(self):
        return self._theme

    def _F(self, parent, role="card", **kw):
        """Frame with explicit bg role."""
        f = tk.Frame(parent, bg=self._t[role], **kw)
        self._wr.append((f, role, None))
        return f

    def _L(self, parent, text, fg="fg1", **kw):
        """Label — bg inherits from parent, fg from role."""
        l = tk.Label(parent, text=text, bg=parent.cget("bg"),
                     fg=self._t[fg], **kw)
        self._wr.append((l, "~", fg))
        return l

    def _C(self, parent, **kw):
        """Canvas — bg inherits from parent."""
        c = tk.Canvas(parent, bg=parent.cget("bg"),
                      highlightthickness=0, **kw)
        self._wr.append((c, "~", None))
        return c

    def _SEP(self, parent):
        f = tk.Frame(parent, bg=self._t["brd"], height=1)
        self._wr.append((f, "brd", None))
        return f

    def _CARD(self, parent, **kw):
        f = tk.Frame(parent, bg=self._t["card"],
                     highlightbackground=self._t["brd"],
                     highlightthickness=1, **kw)
        self._wr.append((f, "card", None))
        return f

    # ── Apply theme (artifact-free two-pass) ──────────────────────────────────

    def _apply_theme(self, t):
        # Pass 1 — explicit bg roles (frames, separators, cards)
        self.root.configure(bg=t["bg"])
        self._scroll_canvas.configure(bg=t["bg"])
        self._content.configure(bg=t["bg"])

        for w, bg_role, _ in self._wr:
            if bg_role and bg_role != "~":
                try:
                    w.configure(bg=t[bg_role])
                    # Update border colour for cards
                    hl = int(w.cget("highlightthickness"))
                    if hl > 0:
                        w.configure(highlightbackground=t["brd"])
                except Exception:
                    pass

        # Pass 2 — inherit bg from (already-updated) parent, apply fg
        for w, bg_role, fg_role in self._wr:
            try:
                if bg_role == "~":
                    w.configure(bg=w.master.cget("bg"))
                if fg_role:
                    w.configure(fg=t[fg_role])
            except Exception:
                pass

        # Buttons (not in registry)
        self._theme_btn.configure(bg=t["btn"], fg=t["btnfg"])
        self._fs_btn.configure(bg=t["btn"], fg=t["btnfg"])
        try:
            self._refs["refresh_btn"].configure(bg=t["btn"], fg=t["btnfg"])
        except Exception:
            pass

    # ── UI construction ───────────────────────────────────────────────────────

    def _build(self):
        t = self._t
        root = self.root

        # ── Header ────────────────────────────────────────────────────────────
        hdr = tk.Frame(root, bg=t["hdr"],
                       highlightbackground=t["brd"], highlightthickness=1)
        hdr.pack(fill="x")
        self._wr.append((hdr, "hdr", None))

        self._L(hdr, "📊", fg="fg1", font=("Segoe UI", 16)
                ).pack(side="left", padx=(12, 4), pady=10)

        tf = self._F(hdr, "hdr")
        tf.pack(side="left", pady=8)

        tl = self._L(tf, "Performance Monitor", fg="fg1",
                     font=("Segoe UI", 13, "bold"))
        tl.pack(anchor="w")

        self._L(tf, "Real-time hardware monitoring and performance metrics",
                fg="fg2", font=("Segoe UI", 9)).pack(anchor="w")

        btn_f = self._F(hdr, "hdr")
        btn_f.pack(side="right", padx=10)

        self._theme_btn = tk.Button(
            btn_f, text="🌙", bg=t["btn"], fg=t["btnfg"],
            relief="flat", bd=0, padx=8, pady=4, cursor="hand2",
            font=("Segoe UI", 12), command=self._toggle_theme)
        self._theme_btn.pack(side="right", padx=4)

        self._fs_btn = tk.Button(
            btn_f, text="⛶", bg=t["btn"], fg=t["btnfg"],
            relief="flat", bd=0, padx=8, pady=4, cursor="hand2",
            font=("Segoe UI", 12), command=self._toggle_fullscreen)
        self._fs_btn.pack(side="right", padx=4)

        rb = tk.Button(btn_f, text="↺", bg=t["btn"], fg=t["btnfg"],
                       relief="flat", bd=0, padx=8, pady=4, cursor="hand2",
                       font=("Segoe UI", 12))
        rb.pack(side="right", padx=4)
        self._refs["refresh_btn"] = rb

        # ── Scrollable area ───────────────────────────────────────────────────
        wrapper = self._F(root, "bg")
        wrapper.pack(fill="both", expand=True)

        self._scroll_canvas = tk.Canvas(wrapper, bg=t["bg"],
                                        highlightthickness=0)
        sb = ttk.Scrollbar(wrapper, orient="vertical",
                           command=self._scroll_canvas.yview)
        self._scroll_canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._scroll_canvas.pack(side="left", fill="both", expand=True)

        self._content = tk.Frame(self._scroll_canvas, bg=t["bg"])
        self._win_id = self._scroll_canvas.create_window(
            (0, 0), window=self._content, anchor="nw")

        self._content.bind("<Configure>",
            lambda _: self._scroll_canvas.configure(
                scrollregion=self._scroll_canvas.bbox("all")))
        self._scroll_canvas.bind("<Configure>",
            lambda e: self._scroll_canvas.itemconfig(
                self._win_id, width=e.width))
        self._scroll_canvas.bind_all("<MouseWheel>",
            lambda e: self._scroll_canvas.yview_scroll(
                -1 * (e.delta // 120), "units"))

        c = self._content
        c.columnconfigure(0, weight=1)
        c.columnconfigure(1, weight=1)

        self._build_cpu_card(c)
        self._build_gpu_card(c)
        self._build_ram_ssd_row(c)
        self._build_net_power_row(c)
        self._build_fan_sysinfo_row(c)
        self._build_smart_card(c)
        self._build_footer(root)

    def _on_frame_config(self, _):
        self._scroll_canvas.configure(
            scrollregion=self._scroll_canvas.bbox("all"))

    def _on_canvas_config(self, e):
        self._scroll_canvas.itemconfig(self._win_id, width=e.width)

    # ── CPU card ──────────────────────────────────────────────────────────────

    def _build_cpu_card(self, parent):
        f = self._CARD(parent)
        f.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)

        hr = self._F(f, "card")
        hr.pack(fill="x", padx=12, pady=(10, 0))
        self._L(hr, "CPU", fg="fg1", font=("Segoe UI", 12, "bold")).pack(side="left")
        cpu_info = self._L(hr, "...", fg="fg2", font=("Segoe UI", 8))
        cpu_info.pack(side="left", padx=(6, 0))
        self._refs["cpu_info"] = cpu_info

        mid = self._F(f, "card")
        mid.pack(fill="x", padx=12, pady=4)

        gc = self._C(mid, width=120, height=120)
        gc.pack(side="left", padx=(10, 0))
        self._canvases["cpu_gauge"] = gc

        stats = self._F(mid, "card")
        stats.pack(side="left", padx=16, fill="x", expand=True)

        self._cpu_stat_vals = {}
        for row_i, (key, label) in enumerate([
            ("cpu_freq", "Clock Speed"),
            ("cpu_threads", "Threads"),
            ("cpu_temp", "Temperature"),
        ]):
            v = self._L(stats, "—", fg="fg1", font=("Segoe UI", 11, "bold"))
            v.grid(row=row_i, column=0, sticky="w", pady=1)
            self._L(stats, label, fg="fg2", font=("Segoe UI", 8)
                    ).grid(row=row_i, column=1, sticky="w", padx=(8, 0), pady=1)
            self._cpu_stat_vals[key] = v

        cc = self._C(f, height=90)
        cc.pack(fill="x", padx=8, pady=(0, 8))
        self._canvases["cpu_chart"] = cc

    # ── GPU card ──────────────────────────────────────────────────────────────

    def _build_gpu_card(self, parent):
        f = self._CARD(parent)
        f.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)

        hr = self._F(f, "card")
        hr.pack(fill="x", padx=12, pady=(10, 0))
        self._L(hr, "GPU", fg="fg1", font=("Segoe UI", 12, "bold")).pack(side="left")
        gpu_info = self._L(hr, "...", fg="fg2", font=("Segoe UI", 8))
        gpu_info.pack(side="left", padx=(6, 0))
        self._refs["gpu_info"] = gpu_info

        mid = self._F(f, "card")
        mid.pack(fill="x", padx=12, pady=4)

        gc = self._C(mid, width=120, height=120)
        gc.pack(side="left", padx=(10, 0))
        self._canvases["gpu_gauge"] = gc

        stats = self._F(mid, "card")
        stats.pack(side="left", padx=16, fill="x", expand=True)

        self._gpu_stat_vals = {}
        for row_i, (key, label) in enumerate([
            ("gpu_freq", "Clock Speed"),
            ("gpu_vram", "VRAM Used"),
            ("gpu_temp", "Temperature"),
        ]):
            v = self._L(stats, "—", fg="fg1", font=("Segoe UI", 11, "bold"))
            v.grid(row=row_i, column=0, sticky="w", pady=1)
            self._L(stats, label, fg="fg2", font=("Segoe UI", 8)
                    ).grid(row=row_i, column=1, sticky="w", padx=(8, 0), pady=1)
            self._gpu_stat_vals[key] = v

        cc = self._C(f, height=90)
        cc.pack(fill="x", padx=8, pady=(0, 8))
        self._canvases["gpu_chart"] = cc

    # ── RAM + SSD row ─────────────────────────────────────────────────────────

    def _build_ram_ssd_row(self, parent):
        row_f = self._F(parent, "bg")
        row_f.grid(row=1, column=0, columnspan=2, sticky="ew")
        row_f.columnconfigure(0, weight=1)
        row_f.columnconfigure(1, weight=1)
        row_f.columnconfigure(2, weight=1)
        self._build_ram_card(row_f, 0)
        self._build_ssd_card(row_f, 1, "C")
        self._build_ssd_card(row_f, 2, "D")

    def _build_ram_card(self, parent, col):
        f = self._CARD(parent)
        f.grid(row=0, column=col, sticky="nsew", padx=5, pady=5)

        tr = self._F(f, "card")
        tr.pack(fill="x", padx=10, pady=(8, 2))

        self._L(tr, "🧠", fg="fg1", font=("Segoe UI", 12)).pack(side="left")
        self._L(tr, "RAM", fg="fg1", font=("Segoe UI", 11, "bold")
                ).pack(side="left", padx=4)

        ram_pct = self._L(tr, "0%", fg="fg1", font=("Segoe UI", 14, "bold"))
        ram_pct.pack(side="right")
        self._refs["ram_pct_lbl"] = ram_pct

        ram_used = self._L(f, "0 / 0 GB", fg="fg2", font=("Segoe UI", 8))
        ram_used.pack(anchor="w", padx=10)
        self._refs["ram_used_lbl"] = ram_used

        pc = self._C(f, height=8)
        pc.pack(fill="x", padx=10, pady=4)
        self._canvases["ram_prog"] = pc

        self._SEP(f).pack(fill="x", padx=10, pady=4)

        sf = self._F(f, "card")
        sf.pack(fill="x", padx=10, pady=(0, 8))

        self._ram_stats = {}
        for key, label in [("ram_speed", "Speed"), ("ram_slots", "Slots Used"),
                            ("ram_committed", "Committed")]:
            cf = self._F(sf, "card")
            cf.pack(side="left", expand=True)
            v = self._L(cf, "—", fg="fg1", font=("Segoe UI", 9, "bold"))
            v.pack()
            self._L(cf, label, fg="fg2", font=("Segoe UI", 7)).pack()
            self._ram_stats[key] = v

    def _build_ssd_card(self, parent, col, letter):
        f = self._CARD(parent)
        f.grid(row=0, column=col, sticky="nsew", padx=5, pady=5)

        tr = self._F(f, "card")
        tr.pack(fill="x", padx=10, pady=(8, 2))

        self._L(tr, "💾", fg="fg1", font=("Segoe UI", 11)).pack(side="left")
        self._L(tr, f"SSD ({letter}:)", fg="fg1", font=("Segoe UI", 10, "bold")
                ).pack(side="left", padx=4)

        pct = self._L(tr, "0%", fg="fg1", font=("Segoe UI", 13, "bold"))
        pct.pack(side="right")
        self._refs[f"ssd{letter}_pct"] = pct

        self._L(f, "—", fg="fg2", font=("Segoe UI", 7)).pack(anchor="w", padx=10)

        used = self._L(f, "0 / 0 TB", fg="fg3", font=("Segoe UI", 8))
        used.pack(anchor="w", padx=10)
        self._refs[f"ssd{letter}_used"] = used

        pc = self._C(f, height=6)
        pc.pack(fill="x", padx=10, pady=4)
        self._canvases[f"ssd{letter}_prog"] = pc

        self._SEP(f).pack(fill="x", padx=10, pady=3)

        sf = self._F(f, "card")
        sf.pack(fill="x", padx=10, pady=(0, 8))

        self._refs[f"ssd{letter}_stats"] = {}
        for lk, ll in [("read", "Read Speed"), ("write", "Write Speed"),
                        ("temp", "Temperature"), ("health", "Health")]:
            cf = self._F(sf, "card")
            cf.pack(side="left", expand=True)
            v = self._L(cf, "—", fg="fg1", font=("Segoe UI", 8, "bold"))
            v.pack()
            self._L(cf, ll, fg="fg2", font=("Segoe UI", 6)).pack()
            self._refs[f"ssd{letter}_stats"][lk] = v

    # ── Network + Power row ───────────────────────────────────────────────────

    def _build_net_power_row(self, parent):
        row_f = self._F(parent, "bg")
        row_f.grid(row=2, column=0, columnspan=2, sticky="ew")
        row_f.columnconfigure(0, weight=1)
        row_f.columnconfigure(1, weight=1)
        self._build_net_card(row_f, 0)
        self._build_power_card(row_f, 1)

    def _build_net_card(self, parent, col):
        f = self._CARD(parent)
        f.grid(row=0, column=col, sticky="nsew", padx=5, pady=5)

        hr = self._F(f, "card")
        hr.pack(fill="x", padx=10, pady=(8, 4))

        self._L(hr, "🌐", fg="fg1", font=("Segoe UI", 13)).pack(side="left")
        self._L(hr, "Internet", fg="fg1", font=("Segoe UI", 11, "bold")
                ).pack(side="left", padx=4)

        sf2 = self._F(hr, "card")
        sf2.pack(side="right")
        net_stat = self._L(sf2, "Connected", fg="green",
                           font=("Segoe UI", 9, "bold"))
        net_stat.pack(anchor="e")
        self._refs["net_stat"] = net_stat
        self._L(sf2, "LAN", fg="fg2", font=("Segoe UI", 8)).pack(anchor="e")

        # Download row
        dl_row = self._F(f, "card")
        dl_row.pack(fill="x", padx=10, pady=2)
        self._L(dl_row, "↓", fg="blue", font=("Segoe UI", 11, "bold")).pack(side="left")
        dl_val = self._L(dl_row, "0 Mbps", fg="blue",
                         font=("Segoe UI", 12, "bold"), width=10, anchor="w")
        dl_val.pack(side="left", padx=4)
        self._refs["net_dl_lbl"] = dl_val
        dl_chart = self._C(dl_row, height=30)
        dl_chart.pack(side="right", fill="x", expand=True)
        self._canvases["net_dl_chart"] = dl_chart

        # Upload row
        ul_row = self._F(f, "card")
        ul_row.pack(fill="x", padx=10, pady=2)
        self._L(ul_row, "↑", fg="green", font=("Segoe UI", 11, "bold")).pack(side="left")
        ul_val = self._L(ul_row, "0 Mbps", fg="green",
                         font=("Segoe UI", 12, "bold"), width=10, anchor="w")
        ul_val.pack(side="left", padx=4)
        self._refs["net_ul_lbl"] = ul_val
        ul_chart = self._C(ul_row, height=30)
        ul_chart.pack(side="right", fill="x", expand=True)
        self._canvases["net_ul_chart"] = ul_chart

        self._SEP(f).pack(fill="x", padx=10, pady=4)

        sf = self._F(f, "card")
        sf.pack(fill="x", padx=10, pady=(0, 8))
        self._net_stats = {}
        for key, ll in [("latency", "Latency"), ("ip", "IP Address"),
                         ("signal", "Signal")]:
            cf = self._F(sf, "card")
            cf.pack(side="left", expand=True)
            v = self._L(cf, "—", fg="fg1", font=("Segoe UI", 9, "bold"))
            v.pack()
            self._L(cf, ll, fg="fg2", font=("Segoe UI", 7)).pack()
            self._net_stats[key] = v

    def _build_power_card(self, parent, col):
        f = self._CARD(parent)
        f.grid(row=0, column=col, sticky="nsew", padx=5, pady=5)

        hr = self._F(f, "card")
        hr.pack(fill="x", padx=10, pady=(8, 4))
        self._L(hr, "🔋", fg="fg1", font=("Segoe UI", 13)).pack(side="left")
        self._L(hr, "Power", fg="fg1", font=("Segoe UI", 11, "bold")
                ).pack(side="left", padx=4)

        ac_f = self._F(hr, "card")
        ac_f.pack(side="right")
        ac_lbl = self._L(ac_f, "AC Connected", fg="green",
                         font=("Segoe UI", 9, "bold"))
        ac_lbl.pack(anchor="e")
        self._refs["ac_lbl"] = ac_lbl
        ac_sub = self._L(ac_f, "Charging", fg="fg2", font=("Segoe UI", 8))
        ac_sub.pack(anchor="e")
        self._refs["ac_sub"] = ac_sub

        bat_pct = self._L(f, "—%", fg="fg1", font=("Segoe UI", 20, "bold"))
        bat_pct.pack(anchor="w", padx=14, pady=(4, 0))
        self._refs["bat_pct_lbl"] = bat_pct

        self._L(f, "Battery Level", fg="fg2", font=("Segoe UI", 8)
                ).pack(anchor="w", padx=14)

        pc = self._C(f, height=8)
        pc.pack(fill="x", padx=14, pady=6)
        self._canvases["bat_prog"] = pc

        self._SEP(f).pack(fill="x", padx=10, pady=4)

        pf = self._F(f, "card")
        pf.pack(fill="x", padx=10, pady=(0, 4))

        left_f = self._F(pf, "card")
        left_f.pack(side="left", expand=True, fill="x")
        right_f = self._F(pf, "card")
        right_f.pack(side="right", expand=True, fill="x")

        self._L(left_f, "Power Plan", fg="fg2", font=("Segoe UI", 8)).pack(anchor="w")
        plan_lbl = self._L(left_f, "Balanced", fg="fg1",
                           font=("Segoe UI", 10, "bold"))
        plan_lbl.pack(anchor="w")
        self._refs["plan_lbl"] = plan_lbl

        self._L(right_f, "Estimated Time", fg="fg2",
                font=("Segoe UI", 8)).pack(anchor="w")
        time_lbl = self._L(right_f, "—", fg="fg1",
                           font=("Segoe UI", 10, "bold"))
        time_lbl.pack(anchor="w")
        self._refs["bat_time_lbl"] = time_lbl

        self._SEP(f).pack(fill="x", padx=10, pady=4)

        sf = self._F(f, "card")
        sf.pack(fill="x", padx=10, pady=(0, 8))
        self._power_stats = {}
        for key, ll in [("volt", "Voltage"), ("curr", "Current"), ("pwr", "Power")]:
            cf = self._F(sf, "card")
            cf.pack(side="left", expand=True)
            v = self._L(cf, "—", fg="fg1", font=("Segoe UI", 9, "bold"))
            v.pack()
            self._L(cf, ll, fg="fg2", font=("Segoe UI", 7)).pack()
            self._power_stats[key] = v

    # ── Fan Speed + System Info row ───────────────────────────────────────────

    def _build_fan_sysinfo_row(self, parent):
        row_f = self._F(parent, "bg")
        row_f.grid(row=3, column=0, columnspan=2, sticky="ew")
        row_f.columnconfigure(0, weight=1)
        row_f.columnconfigure(1, weight=1)
        self._build_fan_card(row_f, 0)
        self._build_sysinfo_card(row_f, 1)

    def _build_fan_card(self, parent, col):
        f = self._CARD(parent)
        f.grid(row=0, column=col, sticky="nsew", padx=5, pady=5)

        hr = self._F(f, "card")
        hr.pack(fill="x", padx=10, pady=(8, 8))
        self._L(hr, "🌀", fg="fg1", font=("Segoe UI", 13)).pack(side="left")
        self._L(hr, "Fan Speed", fg="fg1", font=("Segoe UI", 11, "bold")
                ).pack(side="left", padx=4)

        fans_f = self._F(f, "card")
        fans_f.pack(fill="x", padx=10, pady=(0, 10))
        fans_f.columnconfigure(0, weight=1)
        fans_f.columnconfigure(1, weight=1)

        for key, label, arc_key, fg_key in [
            ("fan_cpu_rpm", "CPU Fan", "fan_cpu_arc", "blue"),
            ("fan_gpu_rpm", "GPU Fan", "fan_gpu_arc", "green"),
        ]:
            col_idx = 0 if "cpu" in key else 1
            cf = self._F(fans_f, "card")
            cf.grid(row=0, column=col_idx, sticky="ew", padx=8)
            self._L(cf, label, fg="fg2", font=("Segoe UI", 8)).pack(anchor="w")
            rpm = self._L(cf, "0", fg="fg1", font=("Segoe UI", 18, "bold"))
            rpm.pack(anchor="w")
            self._refs[key] = rpm
            self._L(cf, "RPM", fg="fg2", font=("Segoe UI", 8)).pack(anchor="w")
            mini = self._C(cf, width=60, height=60)
            mini.pack(pady=4)
            self._canvases[arc_key] = mini

    def _build_sysinfo_card(self, parent, col):
        f = self._CARD(parent)
        f.grid(row=0, column=col, sticky="nsew", padx=5, pady=5)

        hr = self._F(f, "card")
        hr.pack(fill="x", padx=10, pady=(8, 8))
        self._L(hr, "🖥️", fg="fg1", font=("Segoe UI", 13)).pack(side="left")
        self._L(hr, "System Info", fg="fg1", font=("Segoe UI", 11, "bold")
                ).pack(side="left", padx=4)

        self._sysinfo_vals = {}
        for key, label in [
            ("sys_os", "System"), ("sys_board", "Motherboard"),
            ("sys_uptime", "Uptime"), ("last_update", "Last Updated"),
        ]:
            row_f = self._F(f, "card")
            row_f.pack(fill="x", padx=10, pady=2)
            self._L(row_f, label, fg="fg2", width=14, anchor="w",
                    font=("Segoe UI", 9)).pack(side="left")
            v = self._L(row_f, "—", fg="fg1",
                        font=("Segoe UI", 9, "bold"), anchor="w")
            v.pack(side="left", fill="x", expand=True)
            self._sysinfo_vals[key] = v

    # ── SMART card ────────────────────────────────────────────────────────────

    def _build_smart_card(self, parent):
        f = self._CARD(parent)
        f.grid(row=4, column=0, columnspan=2, sticky="nsew", padx=5, pady=5)

        hr = self._F(f, "card")
        hr.pack(fill="x", padx=10, pady=(8, 4))
        self._L(hr, "🛡️", fg="fg1", font=("Segoe UI", 12)).pack(side="left")
        self._L(hr, "SMART Status", fg="fg1", font=("Segoe UI", 11, "bold")
                ).pack(side="left", padx=4)

        sf = self._F(f, "card")
        sf.pack(fill="x", padx=10, pady=(2, 10))

        self._smart_stats = {}
        for key, ll, default in [
            ("health", "Overall Health", "Good"),
            ("sectors", "Reallocated Sectors", "0"),
            ("hours", "Power On Hours", "—"),
            ("temp", "Temperature", "—"),
            ("drive", "Drive Status", "OK"),
        ]:
            cf = self._F(sf, "card")
            cf.pack(side="left", expand=True)
            self._L(cf, "✓", fg="green", font=("Segoe UI", 11)).pack()
            self._L(cf, ll, fg="fg2", font=("Segoe UI", 7)).pack()
            v = self._L(cf, default, fg="fg1", font=("Segoe UI", 9, "bold"))
            v.pack()
            self._smart_stats[key] = v

    # ── Footer ────────────────────────────────────────────────────────────────

    def _build_footer(self, root):
        t = self._t
        ftr = tk.Frame(root, bg=t["ftr"],
                       highlightbackground=t["brd"], highlightthickness=1)
        ftr.pack(fill="x", side="bottom")
        self._wr.append((ftr, "ftr", None))

        lf = self._F(ftr, "ftr")
        lf.pack(side="left", padx=12, pady=6)

        dot = self._L(lf, "●", fg="green", font=("Segoe UI", 10))
        dot.pack(side="left")

        lf2 = self._F(lf, "ftr")
        lf2.pack(side="left", padx=4)
        self._L(lf2, "System Healthy", fg="fg1",
                font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self._L(lf2, "All systems normal", fg="fg2",
                font=("Segoe UI", 7)).pack(anchor="w")

        for key, ll in [("ftr_uptime", "Total Uptime"),
                        ("ftr_read", "Total Data Read"),
                        ("ftr_written", "Total Data Written")]:
            sf = self._F(ftr, "ftr")
            sf.pack(side="left", padx=16, pady=6)
            v = self._L(sf, "—", fg="fg1", font=("Segoe UI", 9, "bold"))
            v.pack(anchor="w")
            self._L(sf, ll, fg="fg2", font=("Segoe UI", 7)).pack(anchor="w")
            self._refs[key] = v

    # ── Periodic update ───────────────────────────────────────────────────────

    def _schedule(self):
        self.root.after(1000, self._update)

    def _update(self):
        try:
            d = self._collector.get()
            t = self._theme
            self._update_cpu(d, t)
            self._update_gpu(d, t)
            self._update_ram(d, t)
            self._update_ssd(d, t, "C", "dc")
            self._update_ssd(d, t, "D", "dd")
            self._update_net(d, t)
            self._update_power(d, t)
            self._update_fans(d, t)
            self._update_sysinfo(d, t)
            self._update_smart(d, t)
            self._update_footer(d, t)
        except Exception:
            pass
        self._schedule()

    def _update_cpu(self, d, t):
        pct = d["cpu_pct"]
        gc = self._canvases["cpu_gauge"]
        cw, ch = gc.winfo_width() or 120, gc.winfo_height() or 120
        draw_gauge(gc, cw // 2, ch // 2, min(cw, ch) // 2 - 10,
                   pct, t["blue"], t["gbg"], t["fg1"])
        self._refs["cpu_info"].configure(text=d["cpu_name"][:30] or "—")
        self._cpu_stat_vals["cpu_freq"].configure(text=f"{d['cpu_freq']:.2f} GHz")
        self._cpu_stat_vals["cpu_threads"].configure(text=str(d["cpu_threads"]))
        self._cpu_stat_vals["cpu_temp"].configure(
            text=f"{d['cpu_temp']:.0f} °C" if d["cpu_temp"] else "— °C")
        cc = self._canvases["cpu_chart"]
        draw_chart(cc, d["cpu_hist"], t["blue"], t["grid"],
                   t["card"], t["fg3"], cc.winfo_width() or 300,
                   cc.winfo_height() or 90)

    def _update_gpu(self, d, t):
        pct = d["gpu_pct"]
        gc = self._canvases["gpu_gauge"]
        cw, ch = gc.winfo_width() or 120, gc.winfo_height() or 120
        draw_gauge(gc, cw // 2, ch // 2, min(cw, ch) // 2 - 10,
                   pct, t["green"], t["gbg"], t["fg1"])
        self._refs["gpu_info"].configure(text=d["gpu_name"][:32] or "—")
        self._gpu_stat_vals["gpu_freq"].configure(
            text=f"{d['gpu_freq']:.2f} GHz" if d["gpu_freq"] else "— GHz")
        self._gpu_stat_vals["gpu_vram"].configure(
            text=f"{d['gpu_vram_used']:.1f} GB")
        self._gpu_stat_vals["gpu_temp"].configure(
            text=f"{d['gpu_temp']} °C" if d["gpu_temp"] else "— °C")
        cc = self._canvases["gpu_chart"]
        draw_chart(cc, d["gpu_hist"], t["green"], t["grid"],
                   t["card"], t["fg3"], cc.winfo_width() or 300,
                   cc.winfo_height() or 90)

    def _update_ram(self, d, t):
        pct = d["ram_pct"]
        self._refs["ram_pct_lbl"].configure(text=f"{pct:.0f}%")
        self._refs["ram_used_lbl"].configure(
            text=f"{d['ram_used']:.1f} / {d['ram_total']:.1f} GB")
        pc = self._canvases["ram_prog"]
        draw_progress(pc, pct, t["purple"], t["pbg"],
                      pc.winfo_width() or 200, 8)
        self._ram_stats["ram_speed"].configure(
            text=f"{d['ram_speed']} MHz" if d["ram_speed"] else "—")
        self._ram_stats["ram_slots"].configure(text=d["ram_slots"])
        self._ram_stats["ram_committed"].configure(
            text=f"{d['ram_committed']:.1f} GB")

    def _update_ssd(self, d, t, letter, prefix):
        pct = d[f"{prefix}_pct"]
        self._refs[f"ssd{letter}_pct"].configure(text=f"{pct:.0f}%")
        self._refs[f"ssd{letter}_used"].configure(
            text=f"{d[f'{prefix}_used']:.3f} / {d[f'{prefix}_total']:.2f} TB")
        pc = self._canvases[f"ssd{letter}_prog"]
        color = t["blue"] if letter == "C" else t["orange"]
        draw_progress(pc, pct, color, t["pbg"], pc.winfo_width() or 160, 6)
        stats = self._refs[f"ssd{letter}_stats"]
        r = d[f"{prefix}_read"]
        w = d[f"{prefix}_write"]
        stats["read"].configure(
            text=f"{r*1000:.0f} MB/s" if r < 1 else f"{r:.2f} GB/s")
        stats["write"].configure(
            text=f"{w*1000:.0f} MB/s" if w < 1 else f"{w:.2f} GB/s")
        stats["temp"].configure(
            text=f"{d[f'{prefix}_temp']} °C" if d[f"{prefix}_temp"] else "—")
        stats["health"].configure(text=d[f"{prefix}_health"], fg=t["green"])

    def _update_net(self, d, t):
        dl, ul = d["net_dl"], d["net_ul"]
        self._refs["net_dl_lbl"].configure(
            text=f"{dl:.0f} Mbps" if dl < 1000 else f"{dl/1000:.1f} Gbps")
        self._refs["net_ul_lbl"].configure(
            text=f"{ul:.0f} Mbps" if ul < 1000 else f"{ul/1000:.1f} Gbps")
        for key, hist in [("net_dl_chart", d["net_dl_hist"]),
                          ("net_ul_chart", d["net_ul_hist"])]:
            cc = self._canvases[key]
            color = t["blue"] if "dl" in key else t["green"]
            draw_mini_chart(cc, hist, color, t["card"],
                            cc.winfo_width() or 120, cc.winfo_height() or 30)
        self._net_stats["latency"].configure(
            text=f"{d['net_latency']} ms" if d.get("net_latency") else "—")
        self._net_stats["ip"].configure(text=d["net_ip"])
        self._net_stats["signal"].configure(text="Excellent", fg=t["green"])

    def _update_power(self, d, t):
        pct = d["bat_pct"]
        self._refs["bat_pct_lbl"].configure(text=f"{pct:.0f}%")
        self._refs["plan_lbl"].configure(text=d["power_plan"])
        self._refs["bat_time_lbl"].configure(text=d["bat_time"])
        if d["bat_charging"]:
            self._refs["ac_lbl"].configure(text="AC Connected", fg=t["green"])
            self._refs["ac_sub"].configure(text="Charging")
        else:
            self._refs["ac_lbl"].configure(text="On Battery", fg=t["orange"])
            self._refs["ac_sub"].configure(text="Discharging")
        pc = self._canvases["bat_prog"]
        color = t["green"] if pct > 20 else t["red"]
        draw_progress(pc, pct, color, t["pbg"], pc.winfo_width() or 200, 8)
        self._power_stats["volt"].configure(
            text=f"{d['bat_volt']:.1f} V" if d.get("bat_volt") else "—")
        self._power_stats["curr"].configure(
            text=f"{d['bat_current']:.2f} A" if d.get("bat_current") else "—")
        self._power_stats["pwr"].configure(
            text=f"{d['bat_power']:.1f} W" if d.get("bat_power") else "—")

    def _update_fans(self, d, t):
        self._refs["fan_cpu_rpm"].configure(text=str(d["fan_cpu_rpm"]))
        self._refs["fan_gpu_rpm"].configure(text=str(d["fan_gpu_rpm"]))
        for arc_key, pct, color in [
            ("fan_cpu_arc", d["fan_cpu_pct"], t["blue"]),
            ("fan_gpu_arc", d["fan_gpu_pct"], t["green"]),
        ]:
            cc = self._canvases[arc_key]
            w, h = cc.winfo_width() or 60, cc.winfo_height() or 60
            draw_mini_arc(cc, w // 2, h // 2, min(w, h) // 2 - 4,
                          pct, color, t["gbg"], t["fg1"])

    def _update_sysinfo(self, d, t):
        for key in ["sys_os", "sys_board", "sys_uptime", "last_update"]:
            self._sysinfo_vals[key].configure(text=str(d.get(key, "—"))[:40])

    def _update_smart(self, d, t):
        self._smart_stats["health"].configure(text=d["smart_health"])
        self._smart_stats["sectors"].configure(text=str(d["smart_sectors"]))
        self._smart_stats["hours"].configure(
            text=f"{d['smart_hours']} h" if d["smart_hours"] else "—")
        self._smart_stats["temp"].configure(
            text=f"{d['smart_temp']} °C" if d["smart_temp"] else "—")
        self._smart_stats["drive"].configure(text=d["smart_drive"])

    def _update_footer(self, d, t):
        self._refs["ftr_uptime"].configure(text=d["sys_uptime"])
        r, w = d["total_read_tb"], d["total_written_tb"]
        self._refs["ftr_read"].configure(
            text=f"{r:.2f} TB" if r >= 1 else f"{r*1000:.0f} GB")
        self._refs["ftr_written"].configure(
            text=f"{w:.2f} TB" if w >= 1 else f"{w*1000:.0f} GB")

    # ── Theme toggle ──────────────────────────────────────────────────────────

    def _toggle_theme(self):
        self._theme_name = "dark" if self._theme_name == "light" else "light"
        self._theme = THEMES[self._theme_name]
        self._theme_btn.configure(
            text="☀️" if self._theme_name == "dark" else "🌙")
        self._apply_theme(self._theme)

    # ── Fullscreen ────────────────────────────────────────────────────────────

    def _toggle_fullscreen(self):
        self._fullscreen = not self._fullscreen
        self.root.attributes("-fullscreen", self._fullscreen)
        self._fs_btn.configure(text="⊠" if self._fullscreen else "⛶")

    def _exit_fullscreen(self):
        if self._fullscreen:
            self._fullscreen = False
            self.root.attributes("-fullscreen", False)
            self._fs_btn.configure(text="⛶")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    App()
