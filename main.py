"""Fly-in: drone routing CLI entry point.

Launches the interactive map menu and keeps looping until the user quits.

Usage:
    python main.py                  # interactive map menu
    python main.py --no-color       # plain (no ANSI)
    python main.py --spec-only      # spec-format lines only
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from flyin.menu import Menu
from flyin.parser import MapParseError, MapParser
from flyin.simulator import Simulator, TurnReport
from flyin.view import TerminalView

DEFAULT_MAPS_ROOT = Path(__file__).resolve().parent / "maps"


def _build_arg_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser for the CLI."""
    parser = argparse.ArgumentParser(
        prog="fly-in",
        description=(
            "Route a fleet of drones from start to end in fewest turns."
        ),
    )
    parser.add_argument(
        "--menu",
        action="store_true",
        help="browse maps interactively",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="disable ANSI colours in the output",
    )
    parser.add_argument(
        "--spec-only",
        action="store_true",
        help="print only the spec-mandated lines (one per turn)",
    )
    parser.add_argument(
        "--visual",
        action="store_true",
        help="open an animated matplotlib window after the simulation",
    )
    parser.add_argument(
        "--save-gif",
        metavar="PATH",
        default=None,
        help="export the matplotlib animation as a GIF file",
    )
    parser.add_argument(
        "map_file",
        nargs="?",
        default=None,
        help="map file to simulate directly (without --menu)",
    )
    return parser


def _visualize(simulator: Simulator, reports: List[TurnReport],
               show: bool, gif_path: Optional[str]) -> None:
    """Render the run with matplotlib (window and/or GIF export)."""
    try:
        from flyin.plot_view import PlotView
    except ImportError:
        print("matplotlib is not installed: run `make install`.",
              file=sys.stderr)
        return
    view = PlotView(simulator, reports)
    if gif_path is not None:
        view.save(gif_path)
        print(f"Animation saved to {gif_path}")
    if show:
        view.show()


def _simulate(map_file: str, use_colour: bool, spec_only: bool,
              show: bool = False, gif_path: Optional[str] = None) -> int:
    """Parse, simulate, and render a single map; return a process exit code.

    Returns 0 on success, 2 for parse/IO errors, and 3 if the simulation
    cannot complete (e.g. no path or deadlock).
    """
    try:
        graph = MapParser().parse_file(map_file)
    except (OSError, MapParseError) as exc:
        print(exc, file=sys.stderr)
        return 2
    simulator = Simulator(graph)
    try:
        paths = simulator.prepare()
        reports = simulator.run()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 3

    view = TerminalView(simulator, use_colour=use_colour)
    view.render_full(paths, reports, spec_only=spec_only)
    if show or gif_path is not None:
        _visualize(simulator, reports, show, gif_path)
    return 0


def _wait_for_enter() -> bool:
    """Pause until the user presses Enter. Returns False if the user aborts."""
    try:
        input("\nPress Enter to return to the menu (Ctrl+C to quit)... ")
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return True


def run(argv: Optional[List[str]] = None) -> int:
    """Run the interactive menu loop, simulating each chosen map until quit."""
    args = _build_arg_parser().parse_args(argv)
    menu_choice = args.menu
    use_colour = not args.no_color
    spec_only = args.spec_only

    if menu_choice:
        menu = Menu(Path(DEFAULT_MAPS_ROOT), use_colour=use_colour)
        while True:
            choice = menu.prompt()
            if choice is None:
                print("Bye.")
                return 0
            _simulate(str(choice), use_colour, spec_only,
                      args.visual, args.save_gif)
            if not _wait_for_enter():
                return 0
    else:
        if args.map_file is None:
            print("Give a map file, or use --menu.", file=sys.stderr)
            return 1
        map_path = Path(args.map_file)
        if map_path.is_dir():
            print("Use --menu to browse a directory.", file=sys.stderr)
            return 1
        _simulate(str(map_path), use_colour, spec_only,
                  args.visual, args.save_gif)
    return 0


def main() -> None:
    """CLI entry point: run the app and exit with its status code."""
    try:
        run()
    except Exception as e:
        print(f"\nError: {e}")
    finally:
        print("PROGRAM TERMINATED")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nError: {e}")
