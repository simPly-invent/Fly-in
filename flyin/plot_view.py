"""Graphical visualization of the drone simulation with matplotlib.

The terminal view stays the project's main output; this module is an optional
graphical layer. It replays the :class:`TurnReport` log produced by the
simulator (it never touches the movement logic) and animates it:

* zones are drawn at their map coordinates, coloured by their ``color=``
  metadata, with a shape per zone type;
* connections are drawn as lines whose width grows with their capacity;
* each drone glides from its previous position to its new one, turn by turn.
  A drone crossing toward a restricted zone stops halfway on the connection
  during its transit turn.

matplotlib is imported here only, so the rest of the project runs without it.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.colors import to_rgba
from matplotlib.figure import Figure

from flyin.graph import Graph
from flyin.network import Zone, ZoneType
from flyin.simulator import Simulator, TurnReport

Point = Tuple[float, float]

_ZONE_SHAPES: Dict[ZoneType, str] = {
    ZoneType.NORMAL: "o",
    ZoneType.PRIORITY: "*",
    ZoneType.RESTRICTED: "D",
    ZoneType.BLOCKED: "X",
}

_FALLBACK_COLOR = "#9aa0a6"
_BACKGROUND = "#101418"
_EDGE_COLOR = "#3a4450"


def _safe_color(name: Optional[str]) -> str:
    """Return a matplotlib-compatible colour, or a neutral grey."""
    if name is None:
        return _FALLBACK_COLOR
    candidate = name.lower()
    try:
        to_rgba(candidate)
    except ValueError:
        return _FALLBACK_COLOR
    return candidate


def replay_positions(graph: Graph, nb_drones: int,
                     reports: List[TurnReport]) -> List[List[Point]]:
    """Rebuild every drone's position after each turn from the turn log.

    Returns one list of points per state (index 0 = before turn 1, then one
    state per turn). A move whose destination contains a dash is a transit on
    a connection (zone names cannot contain dashes): the drone is placed at
    the middle of that connection.
    """
    start = (float(graph.start.x), float(graph.start.y))
    current: List[Point] = [start] * nb_drones
    states: List[List[Point]] = [list(current)]
    for report in reports:
        for move in report.moves:
            index = int(move.drone_label[1:]) - 1
            if "-" in move.destination:
                name_a, name_b = move.destination.split("-", 1)
                zone_a = graph.get_zone(name_a)
                zone_b = graph.get_zone(name_b)
                current[index] = ((zone_a.x + zone_b.x) / 2,
                                  (zone_a.y + zone_b.y) / 2)
            else:
                zone = graph.get_zone(move.destination)
                current[index] = (float(zone.x), float(zone.y))
        states.append(list(current))
    return states


def _spread(points: List[Point], radius: float) -> List[Point]:
    """Fan out drones sharing the same spot on a small circle."""
    groups: Dict[Point, List[int]] = {}
    for index, point in enumerate(points):
        key = (round(point[0], 3), round(point[1], 3))
        groups.setdefault(key, []).append(index)
    result = list(points)
    for members in groups.values():
        if len(members) < 2:
            continue
        for rank, index in enumerate(members):
            angle = 2 * math.pi * rank / len(members)
            x, y = points[index]
            result[index] = (x + radius * math.cos(angle),
                             y + radius * math.sin(angle))
    return result


class PlotView:
    """Animated matplotlib rendering of a finished simulation."""

    def __init__(self, simulator: Simulator, reports: List[TurnReport],
                 frames_per_turn: int = 12, interval_ms: int = 40) -> None:
        self.simulator = simulator
        self.graph = simulator.graph
        self.reports = reports
        self.frames_per_turn = max(1, frames_per_turn)
        self.interval_ms = interval_ms
        self.states = replay_positions(
            self.graph, len(simulator.drones), reports
        )
        self._radius = self._drone_spread_radius()

    def _drone_spread_radius(self) -> float:
        """Pick a fan-out radius relative to the map's size."""
        xs = [zone.x for zone in self.graph.zones]
        ys = [zone.y for zone in self.graph.zones]
        span = max(max(xs) - min(xs), max(ys) - min(ys), 1)
        return span * 0.025

    def _draw_network(self, axes: Axes) -> None:
        """Draw the static part: connections, zones and their labels."""
        for connection in self.graph.connections:
            a, b = connection.zone_a, connection.zone_b
            axes.plot([a.x, b.x], [a.y, b.y], color=_EDGE_COLOR,
                      linewidth=1.2 + 1.3 * connection.max_link_capacity,
                      zorder=1, solid_capstyle="round")
        for zone in self.graph.zones:
            self._draw_zone(axes, zone)

    def _draw_zone(self, axes: Axes, zone: Zone) -> None:
        """Draw one zone with its shape, colour, label and capacity."""
        size = 260 if zone.is_terminal else 140
        shape = "s" if zone.is_terminal else _ZONE_SHAPES[zone.zone_type]
        axes.scatter([zone.x], [zone.y], s=size, marker=shape,
                     c=_safe_color(zone.color), edgecolors="white",
                     linewidths=1.5 if zone.is_terminal else 0.6, zorder=2)
        label = zone.name
        if zone.is_start:
            label = f"START {label}"
        elif zone.is_end:
            label = f"END {label}"
        elif zone.max_drones > 1:
            label += f" [{zone.max_drones}]"
        axes.annotate(label, (zone.x, zone.y), textcoords="offset points",
                      xytext=(0, 11), ha="center", fontsize=7,
                      color="#d0d6dc", zorder=4)

    def _legend(self, axes: Axes) -> None:
        """Add a legend explaining zone shapes."""
        entries = [
            ("s", "start / end"),
            ("o", "normal"),
            ("*", "priority"),
            ("D", "restricted (2 turns)"),
            ("X", "blocked"),
        ]
        for shape, text in entries:
            axes.scatter([], [], marker=shape, c=_FALLBACK_COLOR,
                         edgecolors="white", label=text)
        legend = axes.legend(loc="upper left", fontsize=7, frameon=True,
                             facecolor=_BACKGROUND, edgecolor=_EDGE_COLOR,
                             labelcolor="#d0d6dc")
        legend.set_zorder(5)

    def _frame_points(self, frame: int) -> Tuple[int, List[Point]]:
        """Return (turn number, interpolated drone positions) for a frame."""
        last_turn = len(self.states) - 1
        turn = min(frame // self.frames_per_turn, last_turn)
        if turn == last_turn:
            return turn, self.states[turn]
        t = (frame % self.frames_per_turn) / self.frames_per_turn
        t = t * t * (3 - 2 * t)  # smoothstep easing
        before, after = self.states[turn], self.states[turn + 1]
        points = [
            (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
            for (x0, y0), (x1, y1) in zip(before, after)
        ]
        return turn, points

    def build(self) -> Tuple[Figure, FuncAnimation]:
        """Create the figure and its animation (not shown yet)."""
        fig, axes = plt.subplots(figsize=(10, 7))
        fig.patch.set_facecolor(_BACKGROUND)
        axes.set_facecolor(_BACKGROUND)
        axes.set_aspect("equal", adjustable="datalim")
        axes.axis("off")
        self._draw_network(axes)
        self._legend(axes)
        axes.margins(0.12)

        nb = len(self.simulator.drones)
        cmap = plt.get_cmap("turbo")
        colours = [cmap(0.1 + 0.8 * i / max(nb - 1, 1)) for i in range(nb)]
        start_points = _spread(self.states[0], self._radius)
        drones = axes.scatter([p[0] for p in start_points],
                              [p[1] for p in start_points], s=55,
                              c=colours, edgecolors="black",
                              linewidths=0.8, zorder=3)
        title = axes.set_title("", color="white", fontsize=11, loc="left")
        end = self.graph.end
        total_turns = len(self.reports)
        extra_frames = self.frames_per_turn * 2

        def update(frame: int) -> Tuple[Artist, ...]:
            turn, points = self._frame_points(frame)
            points = _spread(points, self._radius)
            drones.set_offsets(points)
            shown = min(turn + 1, total_turns)
            delivered = sum(
                1 for x, y in self.states[shown] if (x, y) == (end.x, end.y)
            )
            title.set_text(
                f"Fly-in  |  turn {shown}/{total_turns}"
                f"  |  delivered {delivered}/{nb}"
            )
            return drones, title

        frame_count = total_turns * self.frames_per_turn + extra_frames
        animation = FuncAnimation(fig, update, frames=frame_count,
                                  interval=self.interval_ms, blit=False,
                                  repeat=True, repeat_delay=1000)
        return fig, animation

    def show(self) -> None:
        """Open an interactive window with the animation."""
        _fig, _animation = self.build()
        plt.show()

    def save(self, path: str) -> None:
        """Export the animation as a GIF file."""
        fig, animation = self.build()
        fps = max(1, round(1000 / self.interval_ms))
        animation.save(path, writer=PillowWriter(fps=fps))
        plt.close(fig)
