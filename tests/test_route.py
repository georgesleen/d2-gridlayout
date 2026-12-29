import base64
import shutil
import subprocess
from pathlib import Path

import pytest

from d2_gridlayout.route import (
    END_GAP, Rect, RouteSpec, Side, apply_routes, edge_id, inset_titles, label_anchor, path_d, route_points, shapes,
)
from d2_gridlayout.rules import parse_rules

A = Rect(0, 0, 100, 60)  # cy 30


def test_overlapping_blocks_get_a_straight_line_at_the_source_centre() -> None:
    b = Rect(300, -100, 50, 400)
    assert route_points(A, b, RouteSpec(Side.RIGHT, Side.LEFT)) == [(100 + END_GAP, 30), (300 - END_GAP, 30)]


def test_disjoint_blocks_get_a_z_with_a_middle_leg_halfway() -> None:
    b = Rect(300, 200, 50, 60)  # cy 230
    pts = route_points(A, b, RouteSpec(Side.RIGHT, Side.LEFT))
    assert pts == [(104, 30), (200, 30), (200, 230), (296, 230)]


def test_l_route_enters_the_top_after_the_gap() -> None:
    src = Rect(500, 0, 50, 600)
    dst = Rect(100, 300, 80, 100)  # cx 140, top 300
    pts = route_points(src, dst, RouteSpec(Side.LEFT, Side.TOP, gap=40))
    assert pts == [(496, 256), (140, 256), (140, 296)]


def test_l_route_into_the_bottom() -> None:
    src = Rect(500, 0, 50, 600)
    dst = Rect(100, 300, 80, 100)
    assert route_points(src, dst, RouteSpec(Side.LEFT, Side.BOTTOM))[1] == (140, 444)


def test_l_route_that_cannot_reach_is_rejected() -> None:
    src = Rect(500, 200, 50, 100)  # wholly below the target's top
    dst = Rect(100, 50, 80, 100)
    with pytest.raises(ValueError):
        route_points(src, dst, RouteSpec(Side.LEFT, Side.TOP))


def test_path_rounds_corners() -> None:
    d = path_d([(0, 0), (100, 0), (100, 50)])
    assert d == "M 0 0 L 90 0 S 100 0 100 10 L 100 50"


def test_label_sits_above_the_longest_horizontal_leg() -> None:
    assert label_anchor([(0, 0), (10, 0), (10, 100), (210, 100)]) == (110, 88)


def test_edge_keys_normalise_to_d2_ids() -> None:
    assert edge_id("a -> b") == ("(a -> b)[0]", "a", "b")
    assert edge_id("(a <-> b)[2]") == ("(a <-> b)[2]", "a", "b")
    with pytest.raises(ValueError):
        edge_id("a b")


def test_rules_parse_routes() -> None:
    r = parse_rules({"grid": {"rows": 1, "cols": 1}, "routes": {"a -> b": {"exit": "left", "enter": "top"}}})
    assert r.routes["a -> b"] == RouteSpec(Side.LEFT, Side.TOP, 40)
    with pytest.raises(ValueError):
        parse_rules({"grid": {"rows": 1, "cols": 1}, "routes": {"a -> b": {"exit": "up", "enter": "top"}}})


def _b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


SVG = (
    f'<g class="{_b64("a")} x"><g class="shape" ><rect x="0" y="0" width="100" height="60" /></g></g>'
    f'<g class="{_b64("b")} x"><g class="shape" ><rect x="300" y="-100" width="50" height="400" /></g></g>'
    f'<g class="{_b64("(a -&gt; b)[0]")} sig"><path d="M 1 2 L 3 4" stroke="blue" />'
    '<text x="50" y="100" fill="blue">lbl</text></g>'
    '<mask><rect x="35" y="80" width="30" height="26" fill="rgba(0,0,0,0.75)"></rect></mask>'
)


def test_apply_routes_rewrites_path_label_and_mask() -> None:
    out = apply_routes(SVG, {"a -> b": RouteSpec(Side.RIGHT, Side.LEFT)})
    assert 'd="M 104 30 L 296 30"' in out
    assert '<text x="200" y="18"' in out
    assert 'x="185" y="-2" width="30"' in out


def test_apply_routes_moves_the_edge_mask_hole_too() -> None:
    svg = SVG + '<mask><rect x="34.5" y="80" width="31" height="26" fill="black"></rect></mask>'
    out = apply_routes(svg, {"a -> b": RouteSpec(Side.RIGHT, Side.LEFT)})
    assert 'x="184.5" y="-2" width="31"' in out


def test_apply_routes_reads_self_closed_masks_and_moves_the_label_wash() -> None:
    svg = (
        SVG.replace('class="shape" >', 'class="shape">')
        .replace("></rect>", "/>")
        .replace("<text", '<rect x="34" y="79" width="32" height="28" rx="4" fill="#FFF" class="edge-label-wash"/><text')
    )
    out = apply_routes(svg, {"a -> b": RouteSpec(Side.RIGHT, Side.LEFT)})
    assert 'x="185" y="-2" width="30"' in out
    assert 'x="184" y="-3" width="32"' in out


def test_apply_routes_draws_a_shared_edge_on_its_own_path() -> None:
    shaft = '<g class="sig"><g fill="none" class="shared-shaft connection"><path d="M 1 2 L 3 4"/></g></g>'
    svg = SVG.replace('stroke="blue" />', 'class="connection" stroke-opacity="0"/>', 1) + shaft
    out = apply_routes(svg, {"a -> b": RouteSpec(Side.RIGHT, Side.LEFT)})
    assert '<path d="M 104 30 L 296 30" class="connection"/>' in out
    assert "shared-shaft" not in out and "stroke-opacity" not in out


def test_apply_routes_drops_crossing_gaps_and_still_moves_the_label() -> None:
    path = '<path d="M 1 2 L 3 4" stroke="blue" />'
    svg = SVG.replace(path, f'<g mask="url(#d2-1-cg4)">{path}</g>')
    out = apply_routes(svg, {"a -> b": RouteSpec(Side.RIGHT, Side.LEFT)})
    assert "-cg4" not in out
    assert '<text x="200" y="18"' in out


def test_shapes_and_missing_edge() -> None:
    assert shapes(SVG)["b"] == Rect(300, -100, 50, 400)
    with pytest.raises(ValueError):
        apply_routes(SVG, {"b -> a": RouteSpec(Side.LEFT, Side.RIGHT)})


@pytest.mark.skipif(shutil.which("d2") is None, reason="needs the d2 CLI")
def test_routes_a_real_d2_render(tmp_path: Path) -> None:
    f = tmp_path / "t.d2"
    f.write_text(
        "vars: {d2-config: {layout-engine: tala}}\n"
        'a: "A" {top: 0; left: 0; width: 100; height: 60}\n'
        'b: "B" {top: 0; left: 400; width: 100; height: 400}\n'
        'a -> b: "x"\n'
    )
    svg = tmp_path / "t.svg"
    subprocess.run(["d2", str(f), str(svg)], check=True, capture_output=True)
    out = apply_routes(svg.read_text(), {"a -> b": RouteSpec(Side.RIGHT, Side.LEFT)})
    assert 'd="M 104 30 L 396 30"' in out


def test_offset_moves_a_straight_line_along_the_entry_side() -> None:
    b = Rect(300, -100, 50, 400)
    assert route_points(A, b, RouteSpec(Side.RIGHT, Side.LEFT, offset=10))[0] == (104, 40)


def test_centered_l_leaves_the_middle_of_the_exit_side() -> None:
    src = Rect(0, 200, 100, 60)  # cx 50
    dst = Rect(300, 0, 100, 60)  # cy 30
    pts = route_points(src, dst, RouteSpec(Side.TOP, Side.LEFT, center=True))
    assert pts == [(50, 196), (50, 30), (296, 30)]


def test_shapes_reads_circles_as_their_bounding_box() -> None:
    svg = f'<g class="{_b64("j")} x"><g class="shape" ><ellipse rx="7" ry="7" cx="100" cy="50" /></g></g>'
    assert shapes(svg)["j"] == Rect(93, 43, 14, 14)


def test_small_block_still_gets_a_straight_line() -> None:
    dot = Rect(0, 23, 14, 14)  # cy 30
    tall = Rect(300, 0, 50, 400)
    assert route_points(dot, tall, RouteSpec(Side.RIGHT, Side.LEFT)) == [(18, 30), (296, 30)]


def test_straight_line_hits_the_centre_of_a_small_destination() -> None:
    wide = Rect(0, 0, 240, 64)  # centre x 120
    small = Rect(10, 200, 60, 70)  # centre x 40
    assert route_points(wide, small, RouteSpec(Side.BOTTOM, Side.TOP)) == [(40, 68), (40, 196)]


def test_same_side_gives_a_u_over_both_blocks() -> None:
    a = Rect(0, 100, 20, 20)  # top 100, centre x 10
    b = Rect(200, 90, 40, 40)  # top 90, centre x 220
    assert route_points(a, b, RouteSpec(Side.TOP, Side.TOP, gap=30)) == [(10, 96), (10, 56), (220, 56), (220, 86)]


def test_offset_moves_z_route_along_entry_side() -> None:
    b = Rect(300, 200, 50, 60)  # cy 230
    pts = route_points(A, b, RouteSpec(Side.RIGHT, Side.LEFT, offset=18))
    assert pts == [(104, 30), (200, 30), (200, 248), (296, 248)]


def test_split_sets_z_route_bend_distance_from_exit() -> None:
    b = Rect(300, 200, 50, 60)  # cy 230
    pts = route_points(A, b, RouteSpec(Side.RIGHT, Side.LEFT, split=50))
    assert pts == [(104, 30), (154, 30), (154, 230), (296, 230)]


def test_vertical_only_route_left_aligns_label_to_right_of_line() -> None:
    svg = (
        f'<g class="{_b64("a")} x"><g class="shape" ><rect x="0" y="0" width="100" height="60" /></g></g>'
        f'<g class="{_b64("b")} x"><g class="shape" ><rect x="0" y="200" width="100" height="60" /></g></g>'
        f'<g class="{_b64("(a -&gt; b)[0]")} sig"><path d="M 1 2 L 3 4" stroke="blue" />'
        '<text x="50" y="100" style="text-anchor:middle;font-size:15px">same filter code</text></g>'
        '<mask><rect x="35" y="80" width="30" height="26" fill="rgba(0,0,0,0.75)"></rect></mask>'
    )
    out = apply_routes(svg, {"a -> b": RouteSpec(Side.BOTTOM, Side.TOP)})
    assert '<text x="62" y="130"' in out
    assert "text-anchor:start" in out
    assert 'x="62" y="110" width="30"' in out


def test_shared_side_ports_are_evenly_spaced_and_ordered() -> None:
    svg = (
        f'<g class="{_b64("src")} x"><g class="shape" ><rect x="0" y="0" width="120" height="60" /></g></g>'
        f'<g class="{_b64("left")} x"><g class="shape" ><rect x="-200" y="200" width="100" height="60" /></g></g>'
        f'<g class="{_b64("mid")} x"><g class="shape" ><rect x="10" y="200" width="100" height="60" /></g></g>'
        f'<g class="{_b64("right")} x"><g class="shape" ><rect x="300" y="200" width="100" height="60" /></g></g>'
        f'<g class="{_b64("(src -&gt; right)[0]")} sig"><path d="M 0 0 L 1 1" /></g>'
        f'<g class="{_b64("(src -&gt; left)[0]")} sig"><path d="M 0 0 L 1 1" /></g>'
        f'<g class="{_b64("(src -&gt; mid)[0]")} sig"><path d="M 0 0 L 1 1" /></g>'
    )
    out = apply_routes(
        svg,
        {
            "src -> right": RouteSpec(Side.BOTTOM, Side.TOP),
            "src -> left": RouteSpec(Side.BOTTOM, Side.TOP),
            "src -> mid": RouteSpec(Side.BOTTOM, Side.TOP),
        },
    )
    # 3 edges sharing src.bottom (x=0..120) -> ports at x=30, 60, 90 ordered left, mid, right
    assert 'd="M 30 64 ' in out
    assert 'd="M 60 64 L 60 196"' in out
    assert 'd="M 90 64 ' in out


def test_move_mask_handles_smaller_font_sizes() -> None:
    svg = (
        f'<g class="{_b64("a")} x"><g class="shape" ><rect x="0" y="0" width="100" height="60" /></g></g>'
        f'<g class="{_b64("b")} x"><g class="shape" ><rect x="300" y="0" width="100" height="60" /></g></g>'
        f'<g class="{_b64("(a -&gt; b)[0]")} sig"><path d="M 1 2 L 3 4" />'
        '<text x="50" y="100" style="text-anchor:middle;font-size:16px">lbl</text></g>'
        '<mask><rect x="35" y="84" width="30" height="21" fill="rgba(0,0,0,0.75)"></rect></mask>'
    )
    out = apply_routes(svg, {"a -> b": RouteSpec(Side.RIGHT, Side.LEFT)})
    # old y=84, oy=100 -> new ay=18 -> new y = 84 + (18 - 100) = 2
    assert 'x="185" y="2" width="30" height="21"' in out


def _block(name: str, x: int, y: int, w: int, h: int) -> str:
    return f'<g class="{_b64(name)} x"><g class="shape" ><rect x="{x}" y="{y}" width="{w}" height="{h}" /></g></g>'


def _line(edge: str) -> str:
    return f'<g class="{_b64(edge.replace(">", "&gt;"))} sig"><path d="M 0 0 L 1 1" /></g>'


ACROSS = RouteSpec(Side.RIGHT, Side.LEFT)


def test_lines_from_a_tall_block_run_straight_to_the_blocks_across_from_it() -> None:
    svg = _block("bus", 0, 0, 100, 1000) + _block("a", 300, 50, 100, 60) + _block("b", 300, 200, 100, 60)
    svg += _line("(bus -> a)[0]") + _line("(bus -> b)[0]")
    out = apply_routes(svg, {"bus -> a": ACROSS, "bus -> b": ACROSS})
    assert 'd="M 104 80 L 296 80"' in out
    assert 'd="M 104 230 L 296 230"' in out


def test_two_lines_between_the_same_blocks_run_straight_and_apart() -> None:
    svg = _block("bus", 0, 0, 100, 1000) + _block("a", 300, 100, 100, 90)
    svg += _line("(bus -> a)[0]") + _line("(bus -> a)[1]")
    out = apply_routes(svg, {"bus -> a": ACROSS, "bus -> a[1]": ACROSS})
    assert 'd="M 104 130 L 296 130"' in out
    assert 'd="M 104 160 L 296 160"' in out


def test_a_line_that_must_bend_keeps_clear_of_the_straight_ones() -> None:
    svg = _block("bus", 0, 0, 100, 100) + _block("a", 300, 20, 100, 60) + _block("low", 300, 400, 100, 60)
    svg += _line("(bus -> a)[0]") + _line("(bus -> low)[0]")
    out = apply_routes(svg, {"bus -> a": ACROSS, "bus -> low": ACROSS})
    assert 'd="M 104 50 L 296 50"' in out
    assert 'd="M 104 75 ' in out


def test_label_goes_to_the_longest_part_between_box_borders() -> None:
    line = [(0.0, 50.0), (400.0, 50.0)]
    assert label_anchor(line, [Rect(-50, 0, 150, 100)]) == (250, 38)
    assert label_anchor(line, [Rect(-50, 200, 150, 100)]) == (200, 38)


def test_box_titles_move_inside_the_border() -> None:
    title = '<text x="28" y="31" style="text-anchor:middle;font-size:26px">DUT</text></g>'
    svg = _block("dut", 0, 0, 500, 400).removesuffix("</g>") + title
    assert '<text x="16" y="31" style="text-anchor:start;font-size:26px">DUT' in inset_titles(svg, ["dut"])
    assert inset_titles(svg, ["other"]) == svg
