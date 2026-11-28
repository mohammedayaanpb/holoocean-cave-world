"""Run the existing cave route against a separately built official Windows editor project."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import holoocean


CAVE = Path(__file__).resolve().parents[1]
DEFAULT_EDITOR = Path("C:/Program Files/Epic Games/UE_5.3/Engine/Binaries/Win64/UnrealEditor.exe")


@contextmanager
def official_editor(repo, editor=DEFAULT_EDITOR, log_dir=None):
    """Use the chosen checkout's client, compiled module and cave maps in standalone game mode."""
    repo = Path(repo).resolve()
    editor = Path(editor).resolve()
    project = repo / "engine/Holodeck.uproject"
    if (Path(holoocean.__file__).resolve().parent != repo / "client/src/holoocean"
            or holoocean.__version__ != "2.4.0"):
        raise RuntimeError("Set PYTHONPATH to the official v2.4.0 checkout's client/src before starting Python.")
    for asset in (editor, project, repo / "engine/Binaries/Win64/UnrealEditor-Holodeck.dll",
                  repo / "engine/Content/CaveWorld/UuvCave.umap"):
        if not asset.is_file():
            raise FileNotFoundError(asset)
    original = json.loads((CAVE / "UuvCave-HoveringImagingSonar.json").read_text(encoding="utf-8"))
    popen = subprocess.Popen
    with TemporaryDirectory() as root:
        package = Path(root) / holoocean.__version__ / "worlds/CaveWorld"
        package.mkdir(parents=True)
        worlds = []
        # The package manager supplies the scenario, pre-start ticks and simulator bounds.
        for world in ("UuvCave", "UuvCaveHeadlights"):
            scenario = dict(original, world=world)
            (package / f"{world}-{scenario['name']}.json").write_text(json.dumps(scenario), encoding="utf-8")
            worlds.append(dict(name=world, pre_start_steps=5,
                               env_min=scenario["env_min"], env_max=scenario["env_max"]))
        config = dict(name="CaveWorld", version=holoocean.__version__, platform="Windows",
                      path=str(editor), worlds=worlds)
        (package / "config.json").write_text(json.dumps(config), encoding="utf-8")

        def launch(args, **kwargs):
            # Keep HoloOcean's usual UUID, clock, map and shared-memory handshake.
            if isinstance(args, list) and Path(args[0]) == editor:
                map_name = args[1]
                flags = [arg for arg in args[2:] if not arg.startswith("-LOG=")]
                if log_dir:
                    logs = Path(log_dir).resolve()
                    logs.mkdir(parents=True, exist_ok=True)
                    session = next(arg.split("=", 1)[1] for arg in flags if arg.startswith("--HolodeckUUID="))
                    flags.append(f"-abslog={logs / (map_name + '-' + session + '.log')}")
                args = [str(editor), str(project), f"/Game/CaveWorld/{map_name}", "-game",
                        "-unattended", "-nosound", "-NoSplash", "-nop4", *flags]
            return popen(args, **kwargs)

        with patch.dict(os.environ, {"HOLODECKPATH": root}), patch("subprocess.Popen", launch):
            yield


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--editor", type=Path, default=DEFAULT_EDITOR)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    with official_editor(args.checkout, args.editor, args.output_dir):
        sys.argv = ["verify_cave.py", "--output-dir", str(args.output_dir)]
        runpy.run_path(str(CAVE / "verify_cave.py"), run_name="__main__")
