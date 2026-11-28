"""Watch the packaged cave and its live imaging sonar until either window closes."""

import argparse
import itertools
import json
import logging
import queue
import threading
import time
from pathlib import Path
from tkinter import messagebox

import holoocean
import numpy as np

from sonar_window import SonarWindow


HERE = Path(__file__).resolve().parent
SCENARIO = "UuvCave-HoveringImagingSonar"
HEADLIGHTS_SCENARIO = "UuvCaveHeadlights-HoveringImagingSonar"


def drive(scenario, route, stop, paused, messages):
    tick_rate = scenario["ticks_per_sec"]
    try:
        with holoocean.make(scenario_cfg=scenario, show_viewport=True, frames_per_sec=tick_rate,
                            window_res=(540, 900)) as env:
            # The client can block on its sonar semaphore after Unreal exits.
            # The GUI independently watches the game process, including during a pause.
            messages.put(("game", env._world_process))
            deadline = time.monotonic()
            for checkpoint in itertools.cycle(route + route[-2:0:-1]):
                target = np.asarray(checkpoint["position_m"], dtype=float)
                command = np.array([*target, 0, 0, checkpoint["wall_yaw_deg"]], dtype=np.float32)
                settled = 0
                logging.info("Driving to %s", checkpoint["name"])
                while settled < 2 * tick_rate:
                    if stop.is_set():
                        return
                    if paused.is_set():
                        stop.wait(0.05)
                        deadline = time.monotonic()
                        continue
                    state = env.step(command)
                    position = state["PoseSensor"][:3, 3]
                    settled = settled + 1 if np.linalg.norm(position - target) < 0.23 else 0
                    if "ImagingSonar" in state:
                        messages.put(("frame", (state["ImagingSonar"].copy(), checkpoint["name"],
                                                float(-position[2]), float(state["t"]))))
                    # Sleep only for any time left after rendering and physics.
                    deadline = max(deadline + 1 / tick_rate, time.monotonic())
                    stop.wait(max(0.0, deadline - time.monotonic()))
    except Exception as exc:
        logging.exception("Cave viewer stopped")
        messages.put(("error", str(exc)))
    finally:
        messages.put(("done", None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headlights-only", action="store_true",
                        help="Light the cave with the AUV headlights alone")
    args = parser.parse_args()
    scenario = holoocean.packagemanager.get_scenario(HEADLIGHTS_SCENARIO if args.headlights_only else SCENARIO)
    sonar = next(s["configuration"] for s in scenario["agents"][0]["sensors"]
                 if s["sensor_type"] == "ImagingSonar")
    route = json.loads((HERE / "cave_route.json").read_text())["checkpoints"]
    stop = threading.Event()
    paused = threading.Event()
    messages = queue.SimpleQueue()
    window = SonarWindow(sonar, on_close=stop.set,
                         on_pause=lambda active: paused.set() if active else paused.clear())
    game = None

    def update():
        nonlocal game
        frame = None
        while not messages.empty():
            kind, payload = messages.get()
            if kind == "game":
                game = payload
            elif kind == "frame":
                frame = payload
            elif kind == "error":
                if not stop.is_set() and (game is None or game.poll() is None):
                    messagebox.showerror("Cave viewer", payload)
                window.close()
                return
            elif kind == "done":
                window.close()
                return
        if game is not None and game.poll() is not None:
            window.close()
            return
        if frame is not None:
            window.show_frame(*frame)
        window.after(80, update)

    worker = threading.Thread(target=drive, daemon=True,
                              args=(scenario, route, stop, paused, messages))
    worker.start()
    window.after(80, update)
    try:
        window.mainloop()
    finally:
        stop.set()
        worker.join(timeout=2)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    main()
