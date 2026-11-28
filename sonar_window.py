"""Tk window for HoloOcean's forward-looking imaging sonar."""

import tkinter as tk

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.colors import LinearSegmentedColormap, PowerNorm
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator


class SonarWindow:
    """Use on the Tk main thread. A positive azimuth points to the vehicle's left."""

    def __init__(self, config, on_close, on_pause=None):
        self.shape = (int(config["RangeBins"]), int(config["AzimuthBins"]))
        near, far = float(config["RangeMin"]), float(config["RangeMax"])
        half_angle = float(config["Azimuth"]) / 2
        if min(self.shape) < 1 or not (0 <= near < far and 0 < half_angle <= 180):
            raise ValueError("Invalid imaging sonar dimensions, range, or azimuth")
        self.on_close = on_close
        self.on_pause = on_pause
        self.paused = False
        self.closed = False
        self.root = tk.Tk()
        self.root.title("HoloOcean | Cave imaging sonar")
        self.root.minsize(410, 350)
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width, height = min(610, screen_w - 56), min(510, screen_h - 96)
        self.root.geometry(f"{width}x{height}+{max(0, screen_w-width-26)}+52")
        bg, fg, muted = "#102028", "#e6eff1", "#a6bbc1"
        self.root.configure(bg=bg)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Escape>", lambda _: self.close())
        self.root.bind("<space>", self._toggle_pause)

        header = tk.Frame(self.root, bg=bg)
        header.pack(fill="x", padx=18, pady=(13, 2))
        self.target = tk.StringVar(value="Waiting for sonar")
        tk.Label(header, textvariable=self.target, font=("Segoe UI", 12, "bold"),
                 bg=bg, fg=fg, anchor="w").pack(side="left", fill="x", expand=True)
        self.pause_button = tk.Button(header, text="Pause", command=self._toggle_pause,
                                      bg=bg, fg=fg, activebackground="#233a43",
                                      activeforeground=fg, relief="flat", takefocus=False)
        self.pause_button.pack(side="right")
        self.telemetry = tk.StringVar()
        tk.Label(self.root, textvariable=self.telemetry, bg=bg, fg=muted,
                 font=("Segoe UI", 10), anchor="w").pack(fill="x", padx=19)

        figure = Figure(figsize=(6.1, 4.1), dpi=100, facecolor=bg)
        ax = figure.add_axes([0.08, 0.17, 0.84, 0.76], projection="polar")
        ax.set_theta_zero_location("N")
        ax.set_thetalim(-np.deg2rad(half_angle), np.deg2rad(half_angle))
        ax.set_thetagrids(np.linspace(-half_angle, half_angle, 5))
        ax.set_ylim(0, far)
        ticks = MaxNLocator(nbins=4, steps=[1, 2, 2.5, 5, 10]).tick_values(0, far)
        ticks = ticks[(ticks > 0) & (ticks <= far)]
        ax.set_yticks(ticks, [f"{t:g} m" for t in ticks])
        ax.set_facecolor("#071015")
        ax.tick_params(colors=muted, labelsize=8, pad=3)
        for spine in ax.spines.values():
            spine.set_color("#45606b")
        ranges = np.linspace(near, far, self.shape[0] + 1)
        angles = np.deg2rad(np.linspace(-half_angle, half_angle, self.shape[1] + 1))
        colors = LinearSegmentedColormap.from_list(
            "cave_echo", ["#071015", "#263e49", "#b78343", "#ffcc72", "#fff6dc"]
        )
        # Use one fixed display scale so a gain change cannot masquerade as vehicle motion.
        self.mesh = ax.pcolormesh(angles, ranges, np.zeros(self.shape), shading="flat",
                                  cmap=colors, norm=PowerNorm(0.40, vmin=0, vmax=1, clip=True))
        ax.grid(color="#7e969e", linewidth=0.5, alpha=0.35)
        cax = figure.add_axes([0.24, 0.105, 0.52, 0.02])
        bar = figure.colorbar(self.mesh, cax=cax, orientation="horizontal", ticks=[0, .1, .3, .6, 1])
        bar.ax.tick_params(colors=muted, labelsize=8, length=2)
        bar.outline.set_visible(False)
        bar.set_label("Echo intensity", color=muted, fontsize=8, labelpad=1)
        self.canvas = FigureCanvasTkAgg(figure, master=self.root)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.draw_idle()

    def show_frame(self, image, target, depth, elapsed):
        """Display a range-by-azimuth frame. Depth is positive down, in metres."""
        if self.closed or self.paused:
            return
        data = np.asarray(image)
        if data.shape != self.shape:
            raise ValueError(f"Expected a sonar image of shape {self.shape}, got {data.shape}")
        self.target.set(str(target))
        self.telemetry.set(f"Depth {depth:.1f} m    ·    Simulation time {elapsed:.1f} s")
        self.mesh.set_array(data.copy())
        self.canvas.draw_idle()

    def _toggle_pause(self, event=None):
        self.paused = not self.paused
        self.pause_button.configure(text="Resume" if self.paused else "Pause")
        if self.on_pause:
            self.on_pause(self.paused)
        return "break"

    def poll(self):
        if not self.closed:
            self.root.update()
        return not self.closed

    def after(self, ms, callback):
        if not self.closed:
            return self.root.after(ms, callback)

    def mainloop(self):
        self.root.mainloop()

    def close(self):
        if not self.closed:
            self.closed = True
            self.root.destroy()
            if self.on_close:
                self.on_close()
