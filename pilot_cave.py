"""Pilot the HoveringAUV in the headlights-only cave. Click the game window to steer."""

import math
from queue import SimpleQueue
from threading import Thread

import holoocean
import numpy as np
import pywintypes
import win32api
import win32con
import win32gui
import win32process


SCENARIO = "UuvCaveHeadlights-HoveringImagingSonar"
CONTROLS = "W/S forward/back | A/D strafe | Left/Right turn | E/Q up/down | Esc quit"


def pilot_scenario():
    scenario = holoocean.packagemanager.get_scenario(SCENARIO)
    agent = scenario["agents"][0]
    agent["rotation"] = [0, 0, 0]  # Face the descending passage from the upper station.
    agent["sensors"] = [s for s in agent["sensors"] if s["sensor_type"] == "PoseSensor"]
    return scenario


class Pilot:
    """Steer using short pose targets. Latch each stopped axis for station keeping."""

    def __init__(self, agent):
        self.target = np.array([*agent["location"], *agent["rotation"]], dtype=np.float32)
        self.was_translating = self.was_diving = self.was_turning = False

    def command(self, pose, forward=0, left=0, up=0, turn=0):
        position = pose[:3, 3]
        heading = math.atan2(pose[1, 0], pose[0, 0])
        translating = bool(forward or left)
        if translating or self.was_translating:
            # Work in the horizontal body frame. A one-metre lead also bounds
            # the demand against a wall, regardless of how long a key is held.
            c, s = math.cos(heading), math.sin(heading)
            length = max(1.0, math.hypot(forward, left))
            self.target[0] = position[0] + (c * forward - s * left) / length
            self.target[1] = position[1] + (s * forward + c * left) / length
        if up or self.was_diving:
            self.target[2] = position[2] + 0.6 * up
        if turn or self.was_turning:
            self.target[5] = (math.degrees(heading) + 30 * turn + 180) % 360 - 180
        self.was_translating, self.was_diving, self.was_turning = translating, bool(up), bool(turn)
        return self.target


def title_window(window):
    # WM_SETTEXT is synchronous. Unreal must keep receiving simulation ticks
    # from the pilot thread while its game thread processes the message.
    try:
        win32gui.SetWindowText(window, "HoloOcean AUV pilot | " + CONTROLS)
    except pywintypes.error as exc:
        if exc.winerror != 1400:  # The window closed while it was being named.
            raise


def pilot_loop(env, agent):
    game = env._world_process
    pilot = Pilot(agent)
    command = pilot.target
    titled_window = None
    was_focused = False
    while game.poll() is None:
        pose = env.step(command)["PoseSensor"]
        window = win32gui.GetForegroundWindow()
        if window and win32process.GetWindowThreadProcessId(window)[1] == game.pid:
            # The high bit tracks holds. Also accept brief taps between ticks,
            # discarding earlier transitions when returning from another app.
            mask = 0x8001 if was_focused else 0x8000
            def pressed(key):
                return bool(win32api.GetAsyncKeyState(key) & mask)

            if titled_window is None:
                Thread(target=title_window, args=(window,), daemon=True).start()
                titled_window = window
            if pressed(win32con.VK_ESCAPE):
                return
            command = pilot.command(
                pose,
                forward=pressed(ord("W")) - pressed(ord("S")),
                left=pressed(ord("A")) - pressed(ord("D")),
                up=pressed(ord("E")) - pressed(ord("Q")),
                turn=pressed(win32con.VK_LEFT) - pressed(win32con.VK_RIGHT),
            )
            was_focused = True
        else:
            command = pilot.command(pose)
            was_focused = False


def main():
    scenario = pilot_scenario()
    print("Click the cave window. " + CONTROLS, flush=True)
    with holoocean.make(scenario_cfg=scenario, show_viewport=True,
                        frames_per_sec=scenario["ticks_per_sec"]) as env:
        errors = SimpleQueue()

        def run():
            try:
                pilot_loop(env, scenario["agents"][0])
            except Exception as exc:
                errors.put(exc)

        # A simulator step can block after the window closes. Watch the game
        # process from the main thread so closing it promptly ends the pilot.
        worker = Thread(target=run, daemon=True)
        worker.start()
        while worker.is_alive() and env._world_process.poll() is None:
            worker.join(timeout=0.2)
        if not errors.empty() and env._world_process.poll() is None:
            raise errors.get()


if __name__ == "__main__":
    main()
