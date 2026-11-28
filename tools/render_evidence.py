"""Render the measured approach and retreat at the middle of the passage."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
import numpy as np

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--results", type=Path, default=root/"results")
parser.add_argument("--output", type=Path, default=root/"run-results"/"wall_echoes.png")
args = parser.parse_args()
results = args.results
report = json.loads((results / "acceptance.json").read_text())
assert report["passed"]
points = report["checkpoints"]
frames = np.load(results / "measurements.npz")["imaging_sonar"]
scenario = json.loads((root / "UuvCave-HoveringImagingSonar.json").read_text())
settings = next(s["configuration"] for s in scenario["agents"][0]["sensors"] if s["sensor_type"] == "ImagingSonar")
samples = {p["name"]: i for i, p in enumerate(points)}
phases = [("Middle passage", "Before approach"), ("Wall approach", "At the wall probe"),
          ("Return to middle", "After retreat")]
az = settings["Azimuth"] / 2
r0, r1 = settings["RangeMin"], settings["RangeMax"]
fig, axes = plt.subplots(1, 3, figsize=(10.7, 4.0), sharey=True)
fig.subplots_adjust(left=.065, right=.97, bottom=.27, top=.76, wspace=.10)
fig.text(.065,.94,"Wall echoes inside UuvCave",weight="bold",fontsize=17,va="top")
fig.text(.065,.84,"HoveringAUV imaging sonar  ·  measured frames at three positions",fontsize=10,color="#384953")
denom = np.max(frames)
for ax, (name, title) in zip(axes, phases):
    i = samples[name]
    p = points[i]
    strength = 10*np.log10(np.maximum(frames[i]/denom,1e-6))
    ax.imshow(strength, extent=(-az,az,r0,r1), origin="lower", cmap="inferno",
              aspect="auto",norm=Normalize(-32,0),interpolation="nearest")
    ax.plot(0,p["source_wall_m"],marker="o",markersize=8,markerfacecolor="none",
            markeredgewidth=1.2,markeredgecolor="#51e5ee",zorder=5)
    ax.plot(0,p["sonar_wall_m"],marker="+",color="white",markersize=6,zorder=6)
    ax.set_xlabel("Azimuth (°)")
    ax.set_title(f'{title}  ·  {p["sonar_wall_m"]:.2f} m',fontsize=10,loc="left")
axes[0].set_ylabel("Slant range (m)")
keys = [Line2D([],[],marker="o",markerfacecolor="none",markeredgecolor="#118b95",ls="none",label="Source mesh, on axis"),
        Line2D([],[],marker="+",color="#252333",ls="none",label="Measured central echo")]
fig.legend(handles=keys,loc="lower left",bbox_to_anchor=(.052,.014),frameon=False,ncol=2,fontsize=9)
fig.text(.97,.055,"Brighter pixels indicate stronger returns.",ha="right",fontsize=9,color="#384953")
args.output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(args.output,dpi=160,facecolor="white")
