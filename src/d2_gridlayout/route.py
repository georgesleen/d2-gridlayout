"""Hand routes: rewrite chosen connection paths in a rendered D2 SVG."""

from __future__ import annotations

import base64
import html
import re
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Mapping, Sequence

END_GAP = 4
"""Gap D2 leaves between a line end and its shape, in px."""
CORNER = 10
"""Corner radius of a routed line, in px."""
LABEL_RISE = 12
"""Height of a label's baseline above its line, in px."""
PORT_MARGIN = 8
"""Smallest distance from a straight line to the end of a block's side, in px."""
PORT_GAP = 16
"""Smallest distance between two straight lines on one side of a block, in px."""
TITLE_INSET = 16
"""Distance from a background box's left border to its title, in px."""


class Side(Enum):
    """A side of a block where a route leaves or arrives."""

    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"

    @property
    def horizontal(self) -> bool:
        """True when a line through this side runs left or right."""
        return self in (Side.LEFT, Side.RIGHT)


@dataclass(frozen=True)
class RouteSpec:
    """How to route one edge: the side it leaves from, the side it enters, and the gap.

    `gap` is the length, in px, of the last leg into a side that is not
    parallel to the first leg. `offset` moves the line along the entry side,
    in px, so that two lines between the same blocks stay apart. `center`
    starts an L at the middle of the exit side instead, and `gap` is then unused.
    """

    exit: Side
    enter: Side
    gap: int = 40
    offset: int = 0
    center: bool = False
    split: int | None = None


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h


Point = tuple[float, float]


def _edge_point(r: Rect, side: Side, along: float) -> Point:
    """The point on `side` of `r`, END_GAP outside it, at coordinate `along` on that side."""
    if side is Side.LEFT:
        return (r.x - END_GAP, along)
    if side is Side.RIGHT:
        return (r.right + END_GAP, along)
    if side is Side.TOP:
        return (along, r.y - END_GAP)
    return (along, r.bottom + END_GAP)


def _span(r: Rect, side: Side) -> tuple[float, float]:
    return (r.y, r.bottom) if side.horizontal else (r.x, r.right)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _overlap(src: Rect, dst: Rect, spec: RouteSpec) -> tuple[float, float] | None:
    """The range of positions where a straight line joins the two sides, or None."""
    s_lo, s_hi = _span(src, spec.exit)
    d_lo, d_hi = _span(dst, spec.enter)
    m = min(PORT_MARGIN, (s_hi - s_lo) / 2, (d_hi - d_lo) / 2)
    lo, hi = max(s_lo, d_lo) + m, min(s_hi, d_hi) - m
    return (lo, hi) if lo <= hi else None


def route_points(
    src: Rect,
    dst: Rect,
    spec: RouteSpec,
    *,
    exit_along: float | None = None,
    enter_along: float | None = None,
) -> list[Point]:
    """The corner points of an orthogonal route from `src` to `dst`.

    The same side on both blocks gives a U whose far leg is `spec.gap` beyond
    the outer of the two sides. Parallel sides give a straight line where the blocks overlap, through the
    source centre, else the destination centre, else the overlap middle; else a Z
    with its middle leg halfway between them. Perpendicular sides give an L
    whose last leg is `spec.gap` long, or longer when the source does not
    reach that far.

    `exit_along` and `enter_along`, when given, override the default port
    positions along the exit and entry sides (used to evenly distribute
    multiple edges sharing a side).

    Raises:
        ValueError: when the sides cannot be joined by an L that enters the
            chosen side from outside.
    """
    if spec.exit == spec.enter:
        a_along = (exit_along if exit_along is not None else sum(_span(src, spec.exit)) / 2) + spec.offset
        b_along = enter_along if enter_along is not None else sum(_span(dst, spec.enter)) / 2
        a = _edge_point(src, spec.exit, a_along)
        b = _edge_point(dst, spec.enter, b_along)
        if spec.exit.horizontal:
            x = (max if spec.exit == Side.RIGHT else min)(a[0], b[0])
            x += spec.gap if spec.exit == Side.RIGHT else -spec.gap
            return [a, (x, a[1]), (x, b[1]), b]
        y = (max if spec.exit == Side.BOTTOM else min)(a[1], b[1])
        y += spec.gap if spec.exit == Side.BOTTOM else -spec.gap
        return [a, (a[0], y), (b[0], y), b]
    if spec.exit.horizontal == spec.enter.horizontal:
        s_lo, s_hi = _span(src, spec.exit)
        d_lo, d_hi = _span(dst, spec.enter)
        s_mid = exit_along if exit_along is not None else (s_lo + s_hi) / 2
        d_mid = enter_along if enter_along is not None else (d_lo + d_hi) / 2
        overlap = _overlap(src, dst, spec)
        if overlap is not None:
            lo, hi = overlap
            if exit_along is not None and enter_along is not None and abs(exit_along - enter_along) > 0.5:
                along_straight: float | None = None
            elif exit_along is not None and lo <= exit_along <= hi:
                along_straight = exit_along
            elif enter_along is not None and lo <= enter_along <= hi:
                along_straight = enter_along
            elif exit_along is None and enter_along is None:
                if lo <= s_mid <= hi:
                    along_straight = s_mid
                elif lo <= d_mid <= hi:
                    along_straight = d_mid
                else:
                    along_straight = (lo + hi) / 2
            else:
                along_straight = None
            if along_straight is not None:
                along = along_straight + spec.offset
                return [_edge_point(src, spec.exit, along), _edge_point(dst, spec.enter, along)]
        a = _edge_point(src, spec.exit, s_mid)
        b = _edge_point(dst, spec.enter, d_mid + spec.offset)
        if spec.exit.horizontal:
            if spec.split is not None:
                mx = a[0] + (spec.split if spec.exit == Side.RIGHT else -spec.split)
            else:
                mx = (a[0] + b[0]) / 2
            return [a, (mx, a[1]), (mx, b[1]), b]
        if spec.split is not None:
            my = a[1] + (spec.split if spec.exit == Side.BOTTOM else -spec.split)
        else:
            my = (a[1] + b[1]) / 2
        return [a, (a[0], my), (b[0], my), b]

    # Perpendicular: first leg leaves src along the exit axis, last leg enters dst.
    d_lo, d_hi = _span(dst, spec.enter)
    s_lo, s_hi = _span(src, spec.exit)
    d_target = enter_along if enter_along is not None else (d_lo + d_hi) / 2
    end = _edge_point(dst, spec.enter, d_target + spec.offset)
    toward = {Side.TOP: -1, Side.BOTTOM: 1, Side.LEFT: -1, Side.RIGHT: 1}[spec.enter]
    s_mid = (s_lo + s_hi) / 2
    if spec.exit.horizontal:  # enter is top or bottom
        if spec.center:
            y = s_mid
        elif exit_along is not None and (exit_along - end[1]) * toward > 0:
            y = exit_along
        else:
            y = _clamp(end[1] + toward * spec.gap, s_lo + PORT_MARGIN, s_hi - PORT_MARGIN)
        if (y - end[1]) * toward <= 0:
            raise ValueError("source does not reach past the entry side")
        start = _edge_point(src, spec.exit, y)
        return [start, (end[0], y), end]
    if spec.center:
        x = s_mid
    elif exit_along is not None and (exit_along - end[0]) * toward > 0:
        x = exit_along
    else:
        x = _clamp(end[0] + toward * spec.gap, s_lo + PORT_MARGIN, s_hi - PORT_MARGIN)
    if (x - end[0]) * toward <= 0:
        raise ValueError("source does not reach past the entry side")
    start = _edge_point(src, spec.exit, x)
    return [start, (x, end[1]), end]


def _fmt(v: float) -> str:
    return f"{v:.0f}" if v == int(v) else f"{v:.1f}"


def path_d(points: list[Point], radius: float = CORNER) -> str:
    """An SVG path through `points` with rounded corners, in D2's style."""
    out = [f"M {_fmt(points[0][0])} {_fmt(points[0][1])}"]
    for prev, corner, nxt in zip(points, points[1:], points[2:]):
        r_in = min(radius, _dist(prev, corner) / 2)
        r_out = min(radius, _dist(corner, nxt) / 2)
        a = _toward(corner, prev, r_in)
        b = _toward(corner, nxt, r_out)
        out.append(f"L {_fmt(a[0])} {_fmt(a[1])} S {_fmt(corner[0])} {_fmt(corner[1])} {_fmt(b[0])} {_fmt(b[1])}")
    out.append(f"L {_fmt(points[-1][0])} {_fmt(points[-1][1])}")
    return " ".join(out)


def _dist(a: Point, b: Point) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _toward(origin: Point, target: Point, d: float) -> Point:
    dx, dy = target[0] - origin[0], target[1] - origin[1]
    n = abs(dx) + abs(dy)
    return (origin[0] + dx / n * d, origin[1] + dy / n * d) if n else origin


def _has_horizontal_leg(points: list[Point]) -> bool:
    return any(a[1] == b[1] for a, b in zip(points, points[1:]))


def label_anchor(points: list[Point], boxes: Iterable[Rect] = ()) -> Point:
    """Where a route's label goes: above the middle of its longest horizontal leg.

    The side borders of `boxes` cut the leg into parts, and the label goes to
    the longest part. A route with no horizontal leg gets its label starting to
    the right of its longest vertical leg (paired with `text-anchor: start` in
    `apply_routes`).
    """
    legs = list(zip(points, points[1:]))
    flat = [(a, b) for a, b in legs if a[1] == b[1]]
    a, b = max(flat or legs, key=lambda ab: _dist(*ab))
    if flat:
        y = a[1]
        left, right = sorted((a[0], b[0]))
        borders = {x for box in boxes if box.y <= y <= box.bottom for x in (box.x, box.right) if left < x < right}
        cuts = sorted({left, right} | borders)
        a, b = max((((x1, y), (x2, y)) for x1, x2 in zip(cuts, cuts[1:])), key=lambda ab: _dist(*ab))
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    return (mx, my - LABEL_RISE) if flat else (mx + LABEL_RISE, my)


_SHAPE = re.compile(
    r'<g class="(?P<id>[A-Za-z0-9+/=]+)[^"]*"><g class="shape"\s*><(?:rect|image)[^>]*?'
    r' x="(?P<x>[-\d.]+)" y="(?P<y>[-\d.]+)" width="(?P<w>[\d.]+)" height="(?P<h>[\d.]+)"'
)
_ELLIPSE = re.compile(
    r'<g class="(?P<id>[A-Za-z0-9+/=]+)[^"]*"><g class="shape"\s*><ellipse[^>]*?'
    r' rx="(?P<rx>[\d.]+)" ry="(?P<ry>[\d.]+)" cx="(?P<cx>[-\d.]+)" cy="(?P<cy>[-\d.]+)"'
)
_GROUP = re.compile(r'<g class="(?P<id>[A-Za-z0-9+/=]+)[^"]*">(?P<body>(?:(?!</g>).)*?<path d="[^"]*".*?)</g>', re.S)
_TEXT = re.compile(r'<text x="(?P<x>[-\d.]+)" y="(?P<y>[-\d.]+)"')
_SHARED_SHAFT = re.compile(r'<g class="[^"]*"><g [^>]*class="shared-shaft connection"[^>]*>(?:<path [^>]*/>)*</g></g>')
_HIDDEN_EDGE = re.compile(r'(<path [^>]*class="connection"[^>]*?) stroke-opacity="0"')
_CROSSING_GAP = re.compile(r'<g mask="url\(#[^)"]*-cg\d+\)">(?P<path><path [^>]*/>)</g>')


def _decode(b64: str) -> str | None:
    try:
        return html.unescape(base64.b64decode(b64).decode())
    except (ValueError, UnicodeDecodeError):
        return None


def shapes(svg: str) -> dict[str, Rect]:
    """The bounding rectangle of every rect, image, circle or oval shape in a D2 SVG, by D2 id."""
    out: dict[str, Rect] = {}
    for m in _SHAPE.finditer(svg):
        name = _decode(m["id"])
        if name is not None:
            out[name] = Rect(float(m["x"]), float(m["y"]), float(m["w"]), float(m["h"]))
    for m in _ELLIPSE.finditer(svg):
        name = _decode(m["id"])
        if name is not None:
            rx, ry = float(m["rx"]), float(m["ry"])
            out[name] = Rect(float(m["cx"]) - rx, float(m["cy"]) - ry, 2 * rx, 2 * ry)
    return out


def _separate_edges(svg: str) -> str:
    """Give every edge its own visible, unbroken path, as D2 draws it without shared shafts and crossing gaps."""
    svg = _HIDDEN_EDGE.sub(r"\1", _SHARED_SHAFT.sub("", svg))
    return _CROSSING_GAP.sub(lambda m: m["path"], svg)


_EDGE_KEY = re.compile(r"^\(?\s*(?P<src>\S+)\s+(?P<op><->|->|<-|--)\s+(?P<dst>[^)\s\[]+)\s*\)?(?:\[(?P<i>\d+)\])?$")


def edge_id(key: str) -> tuple[str, str, str]:
    """Normalise a route key such as `a -> b` or `a -> b[1]` to D2's id, source and target.

    Raises:
        ValueError: for a key that is not an edge.
    """
    m = _EDGE_KEY.match(key.strip())
    if m is None:
        raise ValueError(f"[routes] {key!r} is not an edge like 'a -> b' or 'a -> b[1]'")
    return f"({m['src']} {m['op']} {m['dst']})[{m['i'] or 0}]", m["src"], m["dst"]


@dataclass(frozen=True)
class _Port:
    """One end of a routed edge on a side of a block. `toward` is where on that side the line heads."""

    toward: float
    edge: str
    end: str

    @property
    def key(self) -> tuple[str, str]:
        return self.edge, self.end


def _spread(
    ports: Sequence[_Port], span: tuple[float, float], placed: Mapping[tuple[str, str], float]
) -> dict[tuple[str, str], float]:
    """Positions for all ports of one side: the placed ones stay, the others space evenly between them."""
    ordered = sorted(ports, key=lambda p: (placed.get(p.key, p.toward), p.edge))
    out: dict[tuple[str, str], float] = {}
    start = span[0]
    waiting: list[_Port] = []
    for port in [*ordered, None]:
        if port is not None and port.key not in placed:
            waiting.append(port)
            continue
        stop = span[1] if port is None else placed[port.key]
        for i, w in enumerate(waiting):
            out[w.key] = start + (stop - start) * (i + 1) / (len(waiting) + 1)
        waiting = []
        start = stop
        if port is not None:
            out[port.key] = stop
    return out


def _distribute_ports(
    wanted: Mapping[str, tuple[tuple[str, str, str], RouteSpec]],
    rects: Mapping[str, Rect],
) -> dict[tuple[str, str], float]:
    """Place the ports of the routed edges along the sides of their blocks.

    Two blocks that face each other get a straight line, set by the block with
    fewer lines on its side. The other ports of a side space evenly between the
    straight ones, in the order of their opposite blocks. Edges with an explicit
    `offset`, and ends with `center=True` on an exit, are left alone.
    """
    groups: dict[tuple[str, Side], list[_Port]] = {}
    straight: dict[str, tuple[float, float]] = {}
    for eid, ((_, src, dst), spec) in wanted.items():
        if src not in rects or dst not in rects or spec.offset != 0:
            continue
        facing = spec.exit != spec.enter and spec.exit.horizontal == spec.enter.horizontal
        overlap = _overlap(rects[src], rects[dst], spec) if facing and spec.split is None and not spec.center else None
        if overlap is not None:
            straight[eid] = overlap
        for own, own_side, other, other_side, end in (
            (src, spec.exit, dst, spec.enter, "exit"),
            (dst, spec.enter, src, spec.exit, "enter"),
        ):
            if end == "exit" and spec.center:
                continue
            horizontal = own_side.horizontal
            toward = rects[other].cy if horizontal else rects[other].cx
            if overlap is not None:
                toward = _clamp(rects[own].cy if horizontal else rects[own].cx, *_span(rects[other], other_side))
            groups.setdefault((own, own_side), []).append(_Port(toward, eid, end))

    def sides(eid: str) -> list[tuple[int, float, str, tuple[str, Side]]]:
        """Both ends of an edge, the one with the fewest lines on its side first."""
        (_, src, dst), spec = wanted[eid]
        ends = (("exit", (src, spec.exit)), ("enter", (dst, spec.enter)))
        found = []
        for end, side in ends:
            lo, hi = _span(rects[side[0]], side[1])
            found.append((len(groups[side]), hi - lo, end, side))
        return sorted(found, key=lambda f: f[:2])

    placed: dict[tuple[str, str], float] = {}
    for eid in sorted(straight, key=lambda e: (sides(e)[0][:2], e)):
        ends = sides(eid)
        _, _, end, side = ends[0]
        along = _clamp(_spread(groups[side], _span(rects[side[0]], side[1]), placed)[(eid, end)], *straight[eid])
        taken = [placed[p.key] for *_, s in ends for p in groups[s] if p.key in placed]
        if all(abs(along - t) >= PORT_GAP for t in taken):
            placed |= {(eid, "exit"): along, (eid, "enter"): along}

    slots = dict(placed)
    for (node, node_side), ports in groups.items():
        if len(ports) >= 2:
            slots |= _spread(ports, _span(rects[node], node_side), placed)
    return slots


def apply_routes(svg: str, routes: Mapping[str, RouteSpec], boxes: Iterable[str] = ()) -> str:
    """Rewrite the paths, labels and label masks of the routed edges in a D2 SVG.

    `boxes` are the ids of the background boxes, whose borders the labels avoid.

    Raises:
        ValueError: when a routed edge or one of its blocks is not in the SVG.
    """
    if routes:
        svg = _separate_edges(svg)
    rects = shapes(svg)
    wanted = {edge_id(k)[0]: (edge_id(k), spec) for k, spec in routes.items()}
    ports = _distribute_ports(wanted, rects)
    walls = [rects[b] for b in boxes if b in rects]
    found: set[str] = set()
    mask_moves: list[tuple[Point, Point, bool]] = []

    def rewrite(m: re.Match[str]) -> str:
        name = _decode(m["id"])
        if name not in wanted:
            return m.group(0)
        (_, src, dst), spec = wanted[name]
        if src not in rects or dst not in rects:
            raise ValueError(f"[routes] {name}: block {src if src not in rects else dst} not found")
        found.add(name)
        pts = route_points(
            rects[src],
            rects[dst],
            spec,
            exit_along=ports.get((name, "exit")),
            enter_along=ports.get((name, "enter")),
        )
        body = re.sub(r'<path d="[^"]*"', f'<path d="{path_d(pts)}"', m["body"], count=1)
        t = _TEXT.search(body)
        if t is not None:
            ax, ay = label_anchor(pts, walls)
            old_x, old_y = float(t["x"]), float(t["y"])
            vertical = not _has_horizontal_leg(pts)
            body = body[: t.start()] + f'<text x="{_fmt(ax)}" y="{_fmt(ay)}"' + body[t.end():]
            if vertical:
                if "text-anchor:middle" in body:
                    body = body.replace("text-anchor:middle", "text-anchor:start", 1)
                else:
                    body = body.replace(
                        f'<text x="{_fmt(ax)}" y="{_fmt(ay)}"',
                        f'<text x="{_fmt(ax)}" y="{_fmt(ay)}" text-anchor="start"',
                        1,
                    )
            body = _move_rects(_LABEL_WASH, body, (old_x, old_y), (ax, ay), left_aligned=vertical)
            mask_moves.append(((old_x, old_y), (ax, ay), vertical))
        return m.group(0).replace(m["body"], body, 1)

    out = _GROUP.sub(rewrite, svg)
    missing = set(wanted) - found
    if missing:
        present = [n for n in (_decode(m["id"]) for m in _GROUP.finditer(svg)) if n and n.startswith("(")]
        raise ValueError(
            f"[routes] not in the SVG: {', '.join(sorted(missing))}. "
            f"D2 numbers <-> edges across both orders; edges present: {', '.join(present)}"
        )
    for old, new, vertical in mask_moves:
        out = _move_rects(_MASK_RECT, out, old, new, left_aligned=vertical)
    return out


def inset_titles(svg: str, boxes: Iterable[str]) -> str:
    """Left-align the title of each background box, TITLE_INSET inside its border."""
    names = set(boxes)

    def inset(m: re.Match[str]) -> str:
        if _decode(m["id"]) not in names:
            return m.group(0)
        x = float(m["x"]) + TITLE_INSET
        return f'{m["shape"]}<text x="{_fmt(x)}"{m["rest"]}text-anchor:start'

    return _BOX_TITLE.sub(inset, svg)


_BOX_TITLE = re.compile(
    r'(?P<shape><g class="(?P<id>[A-Za-z0-9+/=]+)[^"]*"><g class="shape"\s*><rect[^>]*? x="(?P<x>[-\d.]+)"[^>]*/></g>)'
    r'<text x="[-\d.]+"(?P<rest>[^>]*?)text-anchor:middle'
)
_RECT = r'<rect x="(?P<x>[-\d.]+)" y="(?P<y>[-\d.]+)" width="(?P<w>[\d.]+)" height="(?P<h>[\d.]+)" '
_MASK_RECT = re.compile(_RECT + r'fill="(?:rgba\(0,0,0,0.75\)|black)"\s*/?>')
_LABEL_WASH = re.compile(_RECT + r'[^>]*class="edge-label-wash[^>]*>')


def _move_rects(pattern: re.Pattern[str], svg: str, old: Point, new: Point, *, left_aligned: bool = False) -> str:
    """Move the matching rectangles under a label from its old text anchor to a new one.

    D2 cuts a hole per label in the diagram-wide mask, and can add one in the
    edge's own mask and a background patch behind the text.
    """
    (ox, oy), (nx, ny) = old, new
    out: list[str] = []
    last = 0
    for m in pattern.finditer(svg):
        x, y, w, h = float(m["x"]), float(m["y"]), float(m["w"]), float(m["h"])
        if abs(x + w / 2 - ox) <= 1.5 and y <= oy <= y + h + 2:
            new_x = nx if left_aligned else nx - w / 2
            new_y = y + (ny - oy)
            moved = m.group(0).replace(f'x="{m["x"]}"', f'x="{_fmt(new_x)}"', 1)
            moved = moved.replace(f'y="{m["y"]}"', f'y="{_fmt(new_y)}"', 1)
            out += [svg[last:m.start()], moved]
            last = m.end()
    return "".join(out) + svg[last:]
