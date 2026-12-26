from __future__ import annotations

import base64
import math
from types import SimpleNamespace
from typing import Any

import pytest

from cad2d_ir.importers import dwf as dwf_importer
from cad2d_ir.importers.dwf import dwf_drawing_to_ir
from cad2d_ir.schema import validate_ir


def _point(x: float, y: float) -> SimpleNamespace:
    return SimpleNamespace(x=x, y=y)


def _style(*, fill: bool = False, layer: str = "walls") -> SimpleNamespace:
    return SimpleNamespace(
        layer=layer,
        layer_name=layer,
        layer_number=4,
        color=(12, 34, 56, 255),
        color_index=None,
        stroke_color=(12, 34, 56, 255),
        fill_color=(120, 80, 40, 200) if fill else None,
        line_pattern=None,
        stroke_dash_array=(),
        line_weight_logical=20,
        nominal_stroke_width=0.25,
        fill=fill,
        fill_pattern=None,
        font_name="Arial",
        font_canonical_name="Arial",
        font_bold=False,
        font_italic=False,
        font_underlined=False,
        font_height=2.5,
        font_rotation_degrees=10.0,
        visible=True,
        viewport=None,
        opacity=1.0,
    )


def _entity(kind: str, index: int, **values: Any) -> SimpleNamespace:
    defaults = {
        "kind": kind,
        "points": (),
        "center": None,
        "x_axis": None,
        "y_axis": None,
        "start_angle_degrees": None,
        "end_angle_degrees": None,
        "closed": False,
        "text": None,
        "bounds": None,
        "colored_points": (),
        "contours": (),
        "image": None,
        "path": (),
        "style": _style(),
        "source": SimpleNamespace(
            offset=index * 10,
            length=10,
            opcode=kind,
            decoded_offset=None,
            decoded_length=None,
            compression_depth=0,
        ),
        "resource_href": "sheet/main.w2d",
        "resource_role": "2d streaming graphics",
        "is_markup": False,
        "section_index": 0,
        "stream_index": 0,
        "entity_index": index,
        "clips": (),
        "opacity_masks": (),
        "compositing_groups": (),
        "glyph_outline": None,
    }
    defaults.update(values)
    return SimpleNamespace(**defaults)


def _sheet(
    entities: tuple[Any, ...],
    *,
    markup: tuple[Any, ...] = (),
    units: str = "mm",
    name: str = "Fixture Sheet",
) -> SimpleNamespace:
    return SimpleNamespace(
        name=name,
        title=name,
        plot_order=1,
        units=units,
        paper_bounds=(0.0, 0.0, 297.0, 210.0),
        content_bounds=(0.0, 0.0, 100.0, 100.0),
        section_index=0,
        entities=entities,
        markup_entities=markup,
    )


def test_dwf_native_geometry_markup_and_diagnostics_map_to_ir() -> None:
    line = _entity("LINE", 1, points=(_point(0, 0), _point(10, 5)))
    circle = _entity(
        "CIRCLE",
        2,
        center=_point(20, 20),
        x_axis=_point(5, 0),
        y_axis=_point(0, 5),
        closed=True,
    )
    bezier = _entity(
        "POLYBEZIER",
        3,
        points=(
            _point(0, 0),
            _point(1, 2),
            _point(3, 2),
            _point(4, 0),
        ),
    )
    polygon = _entity(
        "POLYGON",
        4,
        points=(_point(0, 0), _point(5, 0), _point(5, 5)),
        closed=True,
        style=_style(fill=True),
    )
    text = _entity(
        "TEXT",
        5,
        points=(_point(2, 3),),
        text="fixture",
        bounds=(_point(2, 3), _point(8, 3), _point(8, 5), _point(2, 5)),
    )
    image = _entity(
        "IMAGE",
        6,
        image=SimpleNamespace(
            format="PNG",
            identifier=9,
            columns=2,
            rows=3,
            min=_point(0, 0),
            max=_point(2, 3),
            color_map=(),
            data=b"png",
        ),
    )
    cubic = SimpleNamespace(
        kind="cubic_bezier",
        end=_point(5, 0),
        control1=_point(1, 2),
        control2=_point(4, 2),
    )
    path = _entity(
        "PATH",
        7,
        is_markup=True,
        path=(
            SimpleNamespace(
                start=_point(0, 0),
                segments=(cubic,),
                closed=False,
                filled=False,
            ),
        ),
    )
    upstream_diagnostic = SimpleNamespace(
        code="W2D_RECOVERED",
        severity="warning",
        message="Recovered a source record",
        action="reported",
        section="Fixture Sheet",
        resource="sheet/main.w2d",
        offset=42,
        details={"reason": "fixture"},
    )
    drawing = SimpleNamespace(
        sheets=(_sheet((line, circle, bezier, polygon, text, image), markup=(path,)),),
        diagnostics=(upstream_diagnostic,),
    )

    result = dwf_drawing_to_ir(
        drawing,
        source_name="fixture.dwf",
        source_sha256="b" * 64,
        source_kind="dwf_package",
        source_version="06.00",
        parser_version="0.0.1",
    )
    document = result.document

    assert document["source"]["format"] == "dwf"
    assert document["source"]["version"] == "06.00"
    assert document["header"]["units"] == "mm"
    assert document["header"]["bbox"] == {
        "min": [0.0, 0.0],
        "max": [100.0, 100.0],
    }
    assert [entity["kind"] for entity in document["entities"]] == [
        "LINE",
        "CIRCLE",
        "SPLINE",
        "HATCH",
        "TEXT",
        "LWPOLYLINE",
    ]
    assert document["entities"][2]["degree"] == 3
    assert document["entities"][3]["color"] == "#785028C8"
    assert document["entities"][-1]["metadata"]["dwf"]["is_markup"] is True
    assert result.statistics["source_markup_entities"] == 1
    assert result.statistics["skipped_entity_counts"] == {"IMAGE": 1}
    assert {diagnostic.code for diagnostic in result.diagnostics} == {
        "DWF_CURVE_APPROXIMATED",
        "DWF_DRAWING_WARNING",
        "DWF_UNSUPPORTED_ENTITY",
    }
    unsupported = next(
        diagnostic
        for diagnostic in result.diagnostics
        if diagnostic.code == "DWF_UNSUPPORTED_ENTITY"
    )
    assert unsupported.details is not None
    assert unsupported.details["sources"][0]["resource_href"] == "sheet/main.w2d"
    assert unsupported.details["sources"][0]["image"]["format"] == "PNG"
    assert unsupported.details["sources"][0]["image"]["data_size"] == 3
    validate_ir(document, strict_jsonschema=True)


def test_dwf_text_with_mtext_formatting_is_emitted_as_mtext() -> None:
    plain = _entity(
        "TEXT",
        1,
        points=(_point(2, 3),),
        text="plain label",
    )
    formatted_text = r"{\LLIVING ROOM\P\H0.6667x;\lHRWD FLOOR}"
    formatted = _entity(
        "TEXT",
        2,
        points=(_point(4, 5),),
        text=formatted_text,
    )
    drawing = SimpleNamespace(
        sheets=(_sheet((plain, formatted)),),
        diagnostics=(),
    )

    result = dwf_drawing_to_ir(drawing)

    assert [entity["kind"] for entity in result.document["entities"]] == [
        "TEXT",
        "MTEXT",
    ]
    mtext = result.document["entities"][1]
    assert mtext["text"] == formatted_text
    assert mtext["source"]["kind"] == "TEXT"
    assert mtext["metadata"]["dwf"]["mtext_formatting_detected"] is True
    validate_ir(result.document, strict_jsonschema=True)


def test_dwfx_dip_units_use_custom_ir_scale() -> None:
    line = _entity("LINE", 1, points=(_point(0, 0), _point(96, 96)))
    line.clips = (object(),)
    line.compositing_groups = (object(), object())
    drawing = SimpleNamespace(
        sheets=(_sheet((line,), units="dip", name="FixedPage"),),
        diagnostics=(),
    )

    result = dwf_drawing_to_ir(
        drawing,
        source_kind="dwfx",
        parser_version="0.0.1",
    )

    assert result.document["header"]["units"] == "custom"
    assert result.document["header"]["unit_scale_to_mm"] == pytest.approx(25.4 / 96.0)
    assert result.document["entities"][0]["p2"] == [96.0, 96.0]
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "DWF_APPEARANCE_EFFECTS_FLATTENED"
    ]
    assert result.diagnostics[0].details == {"clips": 1, "compositing_groups": 2}


def test_dwf_mixed_sheet_units_are_preserved_and_diagnosed() -> None:
    first = _entity("LINE", 1, points=(_point(0, 0), _point(1, 0)))
    second = _entity(
        "LINE",
        2,
        points=(_point(0, 0), _point(1, 0)),
        section_index=1,
    )
    drawing = SimpleNamespace(
        sheets=(
            _sheet((first,), units="mm", name="Metric"),
            _sheet((second,), units="in", name="Imperial"),
        ),
        diagnostics=(),
    )

    result = dwf_drawing_to_ir(drawing)

    assert result.document["header"]["units"] == "unknown"
    assert "bbox" not in result.document["header"]
    assert {diagnostic.code for diagnostic in result.diagnostics} == {
        "DWF_MIXED_SHEET_UNITS",
        "DWF_MULTISHEET_FLATTENED",
    }


def test_dwf_summary_leaves_out_entities_whose_conversion_failed() -> None:
    from cad2d_ir.importers.base import ImportOptions

    def picture(index: int) -> SimpleNamespace:
        # Not a picture this importer can keep: skipped as unsupported.
        return _entity(
            "IMAGE",
            index,
            image=SimpleNamespace(
                format="PNG",
                identifier=index,
                columns=2,
                rows=3,
                min=_point(0, 0),
                max=_point(2, 3),
                color_map=(),
                data=b"png",
            ),
        )

    broken_line = _entity("LINE", 1, points=(_point(0, 0),))
    broken_picture = _entity("IMAGE", 2, image=None)
    drawing = SimpleNamespace(
        sheets=(_sheet((broken_line, broken_picture, picture(3), picture(4))),),
        diagnostics=(),
    )

    result = dwf_drawing_to_ir(drawing, options=ImportOptions(strict=False))

    failed = [
        diagnostic.source_kind
        for diagnostic in result.diagnostics
        if diagnostic.code == "DWF_ENTITY_CONVERSION_FAILED"
    ]
    assert sorted(failed) == ["IMAGE", "LINE"]
    # Each failed entity has its own diagnostic. The summary counts the two
    # unsupported pictures only, and its sample sources are those two.
    (summary,) = [
        diagnostic
        for diagnostic in result.diagnostics
        if diagnostic.code == "DWF_UNSUPPORTED_ENTITY"
    ]
    assert summary.source_kind == "IMAGE"
    assert summary.details["count"] == 2
    assert [source["entity_index"] for source in summary.details["sources"]] == [3, 4]
    assert "sources_truncated" not in summary.details
    # The statistics still hold every entity that was not converted.
    assert result.statistics["skipped_entity_counts"] == {"IMAGE": 3, "LINE": 1}


def _hatch_loops_of(points: tuple[tuple[float, float], ...]) -> list[list[list[float]]]:
    entity = _entity(
        "POLYTRIANGLE",
        1,
        points=tuple(_point(x, y) for x, y in points),
        style=_style(fill=True),
    )
    drawing = SimpleNamespace(sheets=(_sheet((entity,)),), diagnostics=())
    hatch = dwf_drawing_to_ir(drawing).document["entities"][0]
    assert all(loop["is_outer"] for loop in hatch["loops"])
    return [loop["vertices"] for loop in hatch["loops"]]


def test_dwf_strip_of_a_convex_quad_is_one_polygon() -> None:
    # 2 枚の三角形の共有辺は四角形の対角線。継ぎ目が出ず、メモリも半分になる
    assert _hatch_loops_of(((0, 0), (2, 0), (0, 2), (2, 2))) == [
        [[0.0, 0.0], [0.0, 2.0], [2.0, 2.0], [2.0, 0.0]],
    ]


def test_dwf_quad_far_from_the_origin_is_still_one_polygon() -> None:
    far = 136364096.0
    assert _hatch_loops_of(((far, 0), (far + 2, 0), (far, 2), (far + 2, 2))) == [
        [[far, 0.0], [far, 2.0], [far + 2, 2.0], [far + 2, 0.0]],
    ]


@pytest.mark.parametrize(
    "points",
    [
        ((0, 0), (4, 0), (0, 4), (1, 1)),  # 折り返す(2 枚目が 1 枚目の内側)
        ((0, 0), (4, 0), (4, 4), (1, 1)),  # へこんだ四角形は JWW のソリッドに向かない
        ((0, 0), (4, 0), (2, 0), (3, 0)),  # 面積 0
        ((0, 0), (4, 0), (0, 4), (0, 4)),  # 2 枚目が潰れている
    ],
)
def test_dwf_other_quads_keep_their_triangles(
    points: tuple[tuple[float, float], ...],
) -> None:
    assert _hatch_loops_of(points) == [
        [[float(x), float(y)] for x, y in points[:3]],
        [[float(x), float(y)] for x, y in points[1:]],
    ]


def _ellipse_entity(
    kind: str,
    x_axis: tuple[float, float],
    y_axis: tuple[float, float],
    start: float,
    end: float,
) -> dict[str, Any]:
    entity = _entity(
        kind,
        1,
        center=_point(100, 200),
        x_axis=_point(*x_axis),
        y_axis=_point(*y_axis),
        start_angle_degrees=start,
        end_angle_degrees=end,
    )
    drawing = SimpleNamespace(sheets=(_sheet((entity,)),), diagnostics=())
    result = dwf_drawing_to_ir(drawing)
    assert result.statistics["skipped_entities"] == 0
    return result.document["entities"][0]


def test_dwf_arc_through_zero_degrees_is_the_short_way_round() -> None:
    # W2D の角度は開始から終了へ反時計回り。315°→45° は 0° をまたぐ 90° の弧
    arc = _ellipse_entity("ARC", (10, 0), (0, 10), 315.0, 45.0)
    assert arc["ccw"] is True
    assert (arc["start_angle"], arc["end_angle"]) == pytest.approx((-45.0, 45.0))

    ellipse = _ellipse_entity("ELLIPSE", (10, 0), (0, 5), 315.0, 45.0)
    assert ellipse["ccw"] is True


def test_dwf_sheared_arc_through_zero_degrees_samples_the_short_way_round() -> None:
    arc = _ellipse_entity("ARC", (10, 0), (5, 10), 315.0, 45.0)
    assert arc["kind"] == "LWPOLYLINE"
    # x = 100 + 10 cos θ + 5 sin θ は θ が ±45° の範囲では 103.5 以上
    assert min(x for x, _ in arc["vertices"]) >= 103.5


def test_dwf_mirrored_arc_stays_clockwise() -> None:
    arc = _ellipse_entity("ARC", (10, 0), (0, -10), 0.0, 90.0)
    assert arc["ccw"] is False


@pytest.mark.parametrize(
    "x_axis, y_axis, start, end, p1, p2",
    [
        # 短軸が 0: x = cos θ の範囲が線になる
        ((10, 0), (0, 0), 315.0, 45.0, (107.0710678, 200.0), (110.0, 200.0)),
        ((10, 0), (0, 0), 225.0, 315.0, (92.9289322, 200.0), (107.0710678, 200.0)),
        ((10, 0), (0, 0), 90.0, 270.0, (90.0, 200.0), (100.0, 200.0)),
        ((10, 0), (0, 0), 0.0, 360.0, (90.0, 200.0), (110.0, 200.0)),
        # 長軸が 0: y = sin θ の範囲が線になる
        ((0, 0), (0, 10), 0.0, 90.0, (100.0, 200.0), (100.0, 210.0)),
        ((0, 0), (0, 10), 180.0, 360.0, (100.0, 190.0), (100.0, 200.0)),
    ],
)
def test_dwf_flat_ellipse_is_the_line_its_arc_sweeps(
    x_axis: tuple[float, float],
    y_axis: tuple[float, float],
    start: float,
    end: float,
    p1: tuple[float, float],
    p2: tuple[float, float],
) -> None:
    line = _ellipse_entity("ELLIPSE", x_axis, y_axis, start, end)
    assert line["kind"] == "LINE"
    assert line["p1"] == pytest.approx(list(p1))
    assert line["p2"] == pytest.approx(list(p2))


def test_dwf_triangle_strips_and_vertex_colors_are_preserved() -> None:
    points = tuple(_point(x, y) for x, y in ((0, 0), (2, 0), (0, 2), (2, 2), (0, 4)))
    triangle_strip = _entity("POLYTRIANGLE", 1, points=points, style=_style(fill=True))
    colored_points = tuple(
        SimpleNamespace(point=_point(index, index % 2), color=color)
        for index, color in enumerate(
            ((255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255))
        )
    )
    gouraud = _entity("GOURAUD_POLYLINE", 2, colored_points=colored_points)
    drawing = SimpleNamespace(
        sheets=(_sheet((triangle_strip, gouraud)),), diagnostics=()
    )

    result = dwf_drawing_to_ir(drawing)

    hatch, polyline = result.document["entities"]
    assert [loop["vertices"] for loop in hatch["loops"]] == [
        [[0.0, 0.0], [2.0, 0.0], [0.0, 2.0]],
        [[2.0, 0.0], [0.0, 2.0], [2.0, 2.0]],
        [[0.0, 2.0], [2.0, 2.0], [0.0, 4.0]],
    ]
    assert polyline["metadata"]["dwf"]["colored_points"] == [
        {"point": [0.0, 0.0], "color": [255, 0, 0, 255]},
        {"point": [1.0, 1.0], "color": [0, 255, 0, 255]},
        {"point": [2.0, 0.0], "color": [0, 0, 255, 255]},
    ]
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "DWF_COLOR_GRADIENT_FLATTENED"
    ]
    validate_ir(result.document, strict_jsonschema=True)


def _figure(
    points: tuple[tuple[float, float], ...], *, closed: bool, filled: bool = True
) -> SimpleNamespace:
    """One figure of straight segments; ``filled`` is the XPS default (true)."""
    return SimpleNamespace(
        start=_point(*points[0]),
        segments=tuple(
            SimpleNamespace(kind="line", end=_point(x, y)) for x, y in points[1:]
        ),
        closed=closed,
        filled=filled,
    )


def _paint(*, stroke: bool, fill: bool, image: Any = None) -> SimpleNamespace:
    """The style of an XPS Path with a Stroke brush, a Fill brush, or both."""
    style = _style(fill=fill or image is not None)
    style.stroke_color = (12, 34, 56, 255) if stroke else None
    style.stroke_brush = None
    style.fill_color = (120, 80, 40, 200) if fill else None
    style.fill_image = image
    return style


def _path_result(*figures: SimpleNamespace, style: SimpleNamespace) -> Any:
    path = _entity("PATH", 1, path=figures, style=style)
    return dwf_drawing_to_ir(SimpleNamespace(sheets=(_sheet((path,)),), diagnostics=()))


_SQUARE = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))


def test_dwfx_closed_figure_of_a_path_without_fill_is_an_outline() -> None:
    # IsFilled defaults to true on every figure; without a Fill brush nothing is painted
    result = _path_result(
        _figure(_SQUARE, closed=True), style=_paint(stroke=True, fill=False)
    )

    (outline,) = result.document["entities"]
    assert outline["kind"] == "LWPOLYLINE"
    assert outline["closed"] is True
    assert outline["vertices"] == [list(point) for point in _SQUARE]
    assert outline["color"] == "#0C2238"
    assert result.diagnostics == []
    validate_ir(result.document, strict_jsonschema=True)


def test_dwfx_closed_figure_of_two_points_is_the_line_between_them() -> None:
    result = _path_result(
        _figure(((1.0, 2.0), (9.0, 2.0)), closed=True),
        style=_paint(stroke=True, fill=False),
    )

    (line,) = result.document["entities"]
    assert (line["kind"], line["closed"]) == ("LWPOLYLINE", False)
    assert line["vertices"] == [[1.0, 2.0], [9.0, 2.0]]
    assert result.statistics["skipped_entities"] == 0
    assert result.diagnostics == []


def test_dwfx_open_figure_of_a_path_without_stroke_is_an_area() -> None:
    # A fill closes every figure; IsClosed only says how an outline is drawn
    result = _path_result(
        _figure(_SQUARE, closed=False), style=_paint(stroke=False, fill=True)
    )

    (area,) = result.document["entities"]
    assert (area["kind"], area["solid"]) == ("HATCH", True)
    assert [loop["vertices"] for loop in area["loops"]] == [
        [list(point) for point in _SQUARE]
    ]
    assert area["color"] == "#785028C8"
    validate_ir(result.document, strict_jsonschema=True)


def test_dwfx_path_with_fill_and_stroke_keeps_its_area_and_open_outlines() -> None:
    result = _path_result(
        _figure(_SQUARE, closed=True),
        _figure(((20.0, 0.0), (30.0, 0.0), (30.0, 5.0)), closed=False),
        style=_paint(stroke=True, fill=True),
    )

    assert [entity["kind"] for entity in result.document["entities"]] == [
        "HATCH",
        "LWPOLYLINE",
    ]


@pytest.mark.parametrize(
    ("figures", "stroke", "fill"),
    [
        # a fill without area: XPS draws nothing where no area is included
        ((_figure(((1.0, 2.0), (9.0, 2.0)), closed=True),), False, True),
        ((_figure(((4.0, 4.0),), closed=True),), False, True),
        # neither brush
        ((_figure(_SQUARE, closed=True),), False, False),
    ],
)
def test_dwfx_path_that_paints_nothing_is_ignored_not_skipped(
    figures: tuple[SimpleNamespace, ...], stroke: bool, fill: bool
) -> None:
    result = _path_result(*figures, style=_paint(stroke=stroke, fill=fill))

    assert result.document["entities"] == []
    assert result.statistics["skipped_entities"] == 0
    assert result.statistics["unpainted_paths"] == 1
    (diagnostic,) = result.diagnostics
    assert (diagnostic.code, diagnostic.severity, diagnostic.action) == (
        "DWF_UNPAINTED_PATH_IGNORED",
        "info",
        None,
    )
    assert diagnostic.details == {"count": 1}


@pytest.mark.parametrize("stroke", [False, True])
def test_dwfx_fill_that_is_not_one_colour_is_not_painted_in_the_layer_colour(
    stroke: bool,
) -> None:
    # a pattern brush, or a gradient without stops: ``fill`` is set and there is
    # no fill colour
    style = _paint(stroke=stroke, fill=False)
    style.fill = True
    style.fill_brush = SimpleNamespace(kind="linear", gradient_stops=())
    result = _path_result(_figure(_SQUARE, closed=True), style=style)

    kinds = [entity["kind"] for entity in result.document["entities"]]
    if stroke:
        assert kinds == ["LWPOLYLINE"]  # its outline is still drawn
        assert result.statistics["skipped_entities"] == 0
    else:
        assert kinds == []
        assert result.statistics["skipped_entity_counts"] == {"PATH": 1}
        assert [diagnostic.code for diagnostic in result.diagnostics] == [
            "DWF_UNSUPPORTED_ENTITY"
        ]


def _gradient(
    *stops: tuple[float, tuple[int, ...] | None], opacity: float = 1.0, **where: Any
) -> Any:
    return SimpleNamespace(
        kind=where.pop("kind", "linear_gradient"),
        spread_method=where.pop("spread", "Pad"),
        opacity=opacity,
        gradient_stops=tuple(
            SimpleNamespace(offset=offset, color=color) for offset, color in stops
        ),
        **where,
    )


def _gradient_result(brush: Any, *, stroke: bool = False, points: Any = _SQUARE) -> Any:
    style = _paint(stroke=stroke, fill=False)
    style.fill = True
    style.fill_brush = brush
    return _path_result(_figure(points, closed=True), style=style)


_RED_TO_BLUE = ((0.0, (255, 0, 0, 255)), (1.0, (0, 0, 255, 255)))
_BLACK_TO_WHITE = ((0.0, (0, 0, 0, 255)), (1.0, (255, 255, 255, 255)))


@pytest.mark.parametrize(
    ("brush", "color"),
    [
        # two opaque stops: the colour half way
        (_gradient(*_RED_TO_BLUE), "#800080"),
        # a ramp that fades out keeps its colour and half its opacity
        (
            _gradient((0.0, (184, 202, 216, 255)), (1.0, (184, 202, 216, 0))),
            "#B8CAD880",
        ),
        # colours count by their opacity: the transparent end adds no blue
        (_gradient((0.0, (255, 0, 0, 255)), (1.0, (0, 0, 255, 0))), "#AA005580"),
        # the colour before the first and after the last stop is that stop's
        (_gradient((0.5, (0, 0, 0, 255)), (0.5, (255, 255, 255, 255))), "#808080"),
        (_gradient((1.0, (10, 20, 30, 255))), "#0A141E"),
        # the opacity of the brush
        (_gradient((0.0, (10, 20, 30, 255)), opacity=0.5), "#0A141E80"),
        # a stop without a readable colour is left out
        (_gradient((0.0, None), (1.0, (10, 20, 30, 255))), "#0A141E"),
    ],
)
def test_dwfx_gradient_that_does_not_say_where_it_lies_takes_the_mean_of_its_axis(
    brush: Any, color: str
) -> None:
    result = _gradient_result(brush)

    (area,) = result.document["entities"]
    assert (area["kind"], area["solid"]) == ("HATCH", True)
    assert area["color"] == color
    assert area["metadata"]["dwf"]["fill_gradient"]["kind"] == "linear_gradient"
    assert result.statistics["flattened_gradient_fills"] == 1
    assert result.statistics["skipped_entities"] == 0
    (diagnostic,) = result.diagnostics
    assert (diagnostic.code, diagnostic.severity, diagnostic.action) == (
        "DWF_GRADIENT_FILL_FLATTENED",
        "warning",
        "flattened",
    )
    assert (diagnostic.source_kind, diagnostic.details) == ("PATH", {"count": 1})
    validate_ir(result.document, strict_jsonschema=True)


_TRIANGLE = ((0.0, 0.0), (10.0, 0.0), (0.0, 10.0))
# an L whose fan of triangles, from its first point, leaves the figure
_CONCAVE = (
    (10.0, 0.0),
    (10.0, 5.0),
    (5.0, 5.0),
    (5.0, 10.0),
    (0.0, 10.0),
    (0.0, 0.0),
)


def _along_x(*stops: Any, start: float = 0.0, end: float = 10.0, **where: Any) -> Any:
    return _gradient(*stops, start_point=(start, 0.0), end_point=(end, 0.0), **where)


@pytest.mark.parametrize(
    ("brush", "points", "color"),
    [
        # a third of the way along the ramp: where the triangle's centre is
        (_along_x(*_RED_TO_BLUE), _TRIANGLE, "#AA0055"),
        # more of a triangle lies at its base, where the ramp is still opaque
        (
            _along_x((0.0, (184, 202, 216, 255)), (1.0, (184, 202, 216, 0))),
            _TRIANGLE,
            "#B8CAD8AA",
        ),
        # a gradient longer than the figure: only the part over the figure
        (_along_x(*_RED_TO_BLUE, start=-10.0, end=30.0), _SQUARE, "#9F0060"),
        # the mean over a concave figure is the ramp at its centre of area
        (_along_x(*_BLACK_TO_WHITE), _CONCAVE, "#6A6A6A"),
    ],
)
def test_dwfx_gradient_fill_is_painted_in_its_mean_colour_over_the_figure(
    brush: Any, points: Any, color: str
) -> None:
    (area,) = _gradient_result(brush, points=points).document["entities"]

    assert area["color"] == color


def test_dwfx_gradient_at_an_angle_is_taken_along_its_own_axis() -> None:
    brush = _gradient(*_BLACK_TO_WHITE, start_point=(0.0, 0.0), end_point=(10.0, 10.0))
    (area,) = _gradient_result(brush, points=_SQUARE).document["entities"]

    # half way: the mean over the square is the grey of its other diagonal
    assert _channels(area["color"]) == pytest.approx([127.5] * 3, abs=0.6)


def _channels(color: str) -> list[int]:
    return [int(color[index : index + 2], 16) for index in range(1, len(color), 2)]


def test_dwfx_gradient_whose_colour_and_opacity_both_change_is_averaged_finely() -> (
    None
):
    # red and opaque at the left, blue and transparent at the right: by their
    # opacity the red counts twice as much, and half the paint is there
    brush = _along_x((0.0, (255, 0, 0, 255)), (1.0, (0, 0, 255, 0)))
    (area,) = _gradient_result(brush).document["entities"]

    assert _channels(area["color"]) == pytest.approx([170, 0, 85, 128], abs=2)


def test_dwfx_radial_gradient_is_averaged_over_a_large_figure() -> None:
    # an ellipse that touches the sides of the rectangle it paints: black at
    # its centre, white on it and in the corners beyond it
    brush = _gradient(
        *_BLACK_TO_WHITE,
        kind="radial_gradient",
        center=(100.0, 50.0),
        gradient_origin=(100.0, 50.0),
        x_axis=(100.0, 0.0),
        y_axis=(0.0, 50.0),
    )
    rectangle = ((0.0, 0.0), (200.0, 0.0), (200.0, 100.0), (0.0, 100.0))
    (area,) = _gradient_result(brush, points=rectangle).document["entities"]

    # two thirds of white inside the ellipse (pi / 4 of the area), white outside
    expected = 255.0 * (math.pi / 4.0 * 2.0 / 3.0 + (1.0 - math.pi / 4.0))
    assert _channels(area["color"]) == pytest.approx([expected] * 3, abs=4)


def test_dwfx_gradient_fill_of_a_self_crossing_figure_stays_in_the_gradient() -> None:
    # a bow tie whose two lobes nearly cancel out when counted by their signed
    # area: the mean is taken over both lobes
    bow_tie = ((0.0, 0.0), (10.0, 10.0), (10.0, 0.0), (0.0, 9.9))
    brush = _along_x(*_BLACK_TO_WHITE)
    (area,) = _gradient_result(brush, points=bow_tie).document["entities"]

    grey = int(area["color"][1:3], 16)
    assert area["color"] == f"#{grey:02X}{grey:02X}{grey:02X}"
    assert 96 <= grey <= 160
    # lobes that cancel out exactly
    exact = ((0.0, 0.0), (10.0, 10.0), (10.0, 0.0), (0.0, 10.0))
    (area,) = _gradient_result(brush, points=exact).document["entities"]
    assert _channels(area["color"]) == pytest.approx([127.5] * 3, abs=0.6)


_BESIDE = ((12.0, 0.0), (16.0, 0.0), (16.0, 4.0), (12.0, 4.0))


@pytest.mark.parametrize(
    ("spread", "color"),
    [("Pad", "#0000FF"), ("Repeat", "#990066"), ("Reflect", "#660099")],
)
def test_dwfx_gradient_fill_beside_its_gradient_follows_the_spread_method(
    spread: str, color: str
) -> None:
    brush = _along_x(*_RED_TO_BLUE, spread=spread)
    (area,) = _gradient_result(brush, points=_BESIDE).document["entities"]

    assert area["color"] == color


def test_dwfx_radial_gradient_is_taken_from_its_origin_to_its_ellipse() -> None:
    brush = _gradient(
        *_BLACK_TO_WHITE,
        kind="radial_gradient",
        center=(0.0, 0.0),
        gradient_origin=(5.0, 0.0),
        x_axis=(10.0, 0.0),
        y_axis=(0.0, 20.0),
    )
    offset = dwf_importer._gradient_offset(brush)

    assert offset is not None
    assert offset(5.0, 0.0) == 0.0  # the origin
    assert offset(10.0, 0.0) == pytest.approx(1.0)  # on the ellipse
    assert offset(-10.0, 0.0) == pytest.approx(1.0)
    assert offset(0.0, 20.0) == pytest.approx(1.0)
    assert offset(7.5, 0.0) == pytest.approx(0.5)  # half way to it
    assert offset(-2.5, 0.0) == pytest.approx(0.5)
    assert offset(15.0, 0.0) == pytest.approx(2.0)  # beyond it

    # a small square half way between the origin and the ellipse
    square = ((7.0, -0.5), (8.0, -0.5), (8.0, 0.5), (7.0, 0.5))
    (area,) = _gradient_result(brush, points=square).document["entities"]
    grey = int(area["color"][1:3], 16)
    assert area["color"] == f"#{grey:02X}{grey:02X}{grey:02X}"
    assert grey == pytest.approx(128, abs=3)


@pytest.mark.parametrize(
    "where",
    [
        {"start_point": (3.0, 3.0), "end_point": (3.0, 3.0)},  # no length
        {"start_point": None, "end_point": (3.0, 3.0)},
        {
            "kind": "radial_gradient",
            "center": (0.0, 0.0),
            "gradient_origin": (30.0, 0.0),  # outside the ellipse
            "x_axis": (10.0, 0.0),
            "y_axis": (0.0, 10.0),
        },
        {
            "kind": "radial_gradient",
            "center": (0.0, 0.0),
            "gradient_origin": (0.0, 0.0),
            "x_axis": (10.0, 0.0),
            "y_axis": (20.0, 0.0),  # an ellipse without area
        },
    ],
)
def test_dwfx_gradient_with_unusable_geometry_takes_the_mean_of_its_axis(
    where: dict[str, Any],
) -> None:
    brush = _gradient(*_RED_TO_BLUE, **where)
    (area,) = _gradient_result(brush, points=_TRIANGLE).document["entities"]

    assert area["color"] == "#800080"


def test_dwfx_gradient_keeps_itself_in_the_metadata() -> None:
    brush = _along_x((0.0, (255, 0, 0, 255)), (1.0, (0, 0, 255, 128)))
    (area,) = _gradient_result(brush).document["entities"]

    assert area["metadata"]["dwf"]["fill_gradient"] == {
        "kind": "linear_gradient",
        "spread_method": "Pad",
        "stops": [[0.0, [255, 0, 0, 255]], [1.0, [0, 0, 255, 128]]],
        "start_point": [0.0, 0.0],
        "end_point": [10.0, 0.0],
    }


def test_dwfx_gradient_fills_of_one_drawing_do_not_share_their_metadata() -> None:
    first = _along_x(*_RED_TO_BLUE)
    second = _along_x(*_BLACK_TO_WHITE)
    paths = []
    for index, brush in enumerate((first, second), start=1):
        style = _paint(stroke=False, fill=False)
        style.fill = True
        style.fill_brush = brush
        figure = _figure(_SQUARE, closed=True)
        paths.append(_entity("PATH", index, path=(figure,), style=style))
    result = dwf_drawing_to_ir(
        SimpleNamespace(sheets=(_sheet(tuple(paths)),), diagnostics=())
    )

    one, other = result.document["entities"]
    assert one["metadata"]["dwf"]["fill_gradient"]["stops"][1][1] == [0, 0, 255, 255]
    assert other["metadata"]["dwf"]["fill_gradient"]["stops"][1][1] == [
        255,
        255,
        255,
        255,
    ]
    assert result.statistics["flattened_gradient_fills"] == 2
    (diagnostic,) = result.diagnostics
    assert diagnostic.details == {"count": 2}


@pytest.mark.parametrize("stroke", [False, True])
def test_dwfx_gradient_of_transparent_stops_paints_nothing(stroke: bool) -> None:
    brush = _gradient((0.0, (255, 0, 0, 0)), (1.0, (0, 0, 255, 0)))
    result = _gradient_result(brush, stroke=stroke)

    kinds = [entity["kind"] for entity in result.document["entities"]]
    assert kinds == (["LWPOLYLINE"] if stroke else [])
    assert result.statistics["flattened_gradient_fills"] == 0
    assert result.statistics["skipped_entities"] == 0
    assert result.statistics["unpainted_paths"] == (0 if stroke else 1)


def test_dwfx_gradient_without_a_readable_colour_is_skipped() -> None:
    result = _gradient_result(_gradient((0.0, None), (1.0, None)))

    assert result.document["entities"] == []
    assert result.statistics["skipped_entity_counts"] == {"PATH": 1}
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "DWF_UNSUPPORTED_ENTITY"
    ]


def test_path_of_a_style_that_does_not_say_how_it_paints_converts_as_before() -> None:
    style = SimpleNamespace(layer="walls", color=(1, 2, 3, 255), visible=True)
    result = _path_result(
        _figure(_SQUARE, closed=True),
        _figure(((20.0, 0.0), (30.0, 0.0)), closed=False, filled=False),
        style=style,
    )

    assert [entity["kind"] for entity in result.document["entities"]] == [
        "HATCH",
        "LWPOLYLINE",
    ]


_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?"
    b"\x00\x05\xfe\x02\xfe\xdc\xccY\xe7\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _image_brush(
    transform: tuple[float, ...], *, size: tuple[float, float] = (40.0, 20.0)
) -> SimpleNamespace:
    return SimpleNamespace(
        data=_PNG,
        content_type="image/png",
        pixel_width=int(size[0]),
        pixel_height=int(size[1]),
        physical_size_dip=size,
        tile_mode="Tile",
        transform=transform,
        opacity=1.0,
    )


_PICTURE_BOX = ((10.0, 30.0), (30.0, 30.0), (30.0, 40.0), (10.0, 40.0))


def test_dwfx_rectangle_painted_with_one_tile_of_a_picture_is_an_image() -> None:
    # a 40 x 20 picture at half size: one tile is the 20 x 10 rectangle
    brush = _image_brush((0.5, 0.0, 0.0, -0.5, 10.0, 30.0))
    result = _path_result(
        _figure(_PICTURE_BOX, closed=True),
        style=_paint(stroke=False, fill=False, image=brush),
    )

    (image,) = result.document["entities"]
    assert image["kind"] == "IMAGE"
    assert (image["insert"], image["width"], image["height"]) == (
        [10.0, 30.0],
        20.0,
        10.0,
    )
    assert image["mime_type"] == "image/png"
    assert base64.b64decode(image["data"]) == _PNG
    assert image["metadata"]["dwf"]["image"]["fill_brush"] is True
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "DWF_IMAGE_EMBEDDED"
    ]
    validate_ir(result.document, strict_jsonschema=True)


@pytest.mark.parametrize(
    ("outline", "transform"),
    [
        # the picture repeats inside the path (a tile of a quarter of its size)
        (_PICTURE_BOX, (0.25, 0.0, 0.0, -0.25, 10.0, 30.0)),
        # rotated, mirrored and upside-down pictures
        (_PICTURE_BOX, (0.0, 0.5, -0.5, 0.0, 10.0, 30.0)),
        (_PICTURE_BOX, (-0.5, 0.0, 0.0, -0.5, 30.0, 30.0)),
        (_PICTURE_BOX, (0.5, 0.0, 0.0, 0.5, 10.0, 30.0)),
        # a path that is not an upright rectangle
        (((10.0, 30.0), (30.0, 30.0), (20.0, 40.0)), (0.5, 0.0, 0.0, -0.5, 10.0, 30.0)),
    ],
)
def test_dwfx_other_picture_fills_are_skipped_instead_of_painted_in_one_colour(
    outline: tuple[tuple[float, float], ...], transform: tuple[float, ...]
) -> None:
    result = _path_result(
        _figure(outline, closed=True),
        style=_paint(stroke=False, fill=False, image=_image_brush(transform)),
    )

    assert result.document["entities"] == []
    assert result.statistics["skipped_entity_counts"] == {"PATH": 1}
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "DWF_UNSUPPORTED_ENTITY"
    ]


def test_dwfx_picture_fills_over_the_size_limits_are_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import cad2d_ir.importers.dwf as importer

    def box(x: float) -> tuple[tuple[float, float], ...]:
        return ((x, 30.0), (x + 20.0, 30.0), (x + 20.0, 40.0), (x, 40.0))

    def picture(x: float) -> SimpleNamespace:
        brush = _image_brush((0.5, 0.0, 0.0, -0.5, x, 30.0))
        return _entity(
            "PATH",
            int(x),
            path=(_figure(box(x), closed=True),),
            style=_paint(stroke=False, fill=False, image=brush),
        )

    drawing = SimpleNamespace(
        sheets=(_sheet((picture(10.0), picture(40.0), picture(70.0))),), diagnostics=()
    )

    # room for the bytes of two pictures
    monkeypatch.setattr(importer, "_MAX_FILL_IMAGE_BYTES", 2 * len(_PNG))
    result = dwf_drawing_to_ir(drawing)
    assert [entity["kind"] for entity in result.document["entities"]] == [
        "IMAGE",
        "IMAGE",
    ]
    assert result.statistics["skipped_entity_counts"] == {"PATH": 1}

    # a picture of more pixels than the limit (40 x 20 here)
    monkeypatch.setattr(importer, "_MAX_FILL_IMAGE_PIXELS", 799)
    result = dwf_drawing_to_ir(drawing)
    assert result.document["entities"] == []
    assert result.statistics["skipped_entity_counts"] == {"PATH": 3}


def test_dwf_polymarkers_become_point_entities() -> None:
    markers = _entity(
        "POLYMARKER", 1, points=tuple(_point(x, y) for x, y in ((1, 2), (3, 4), (5, 6)))
    )
    drawing = SimpleNamespace(sheets=(_sheet((markers,)),), diagnostics=())

    result = dwf_drawing_to_ir(drawing)

    entities = result.document["entities"]
    assert [entity["kind"] for entity in entities] == ["POINT"] * 3
    assert [entity["position"] for entity in entities] == [
        [1.0, 2.0],
        [3.0, 4.0],
        [5.0, 6.0],
    ]
    assert len({entity["id"] for entity in entities}) == 3
    assert result.statistics["converted_entities"] == 3
    validate_ir(result.document, strict_jsonschema=True)


def test_dwf_zero_radius_circle_becomes_point() -> None:
    dot = _entity(
        "CIRCLE",
        1,
        center=_point(4, 5),
        x_axis=_point(0, 0),
        y_axis=_point(0, 0),
        closed=True,
    )
    drawing = SimpleNamespace(sheets=(_sheet((dot,)),), diagnostics=())

    result = dwf_drawing_to_ir(drawing)

    (entity,) = result.document["entities"]
    assert entity["kind"] == "POINT" and entity["position"] == [4.0, 5.0]
    assert not [d for d in result.diagnostics if d.severity == "error"]
    validate_ir(result.document, strict_jsonschema=True)


def test_entity_provenance_can_be_omitted_for_render_only_imports() -> None:
    from cad2d_ir.importers.base import ImportOptions

    def drawing() -> SimpleNamespace:
        hidden = _style()
        hidden.visible = False
        return SimpleNamespace(
            sheets=(
                _sheet(
                    (
                        _entity("LINE", 1, points=(_point(0, 0), _point(10, 5))),
                        _entity(
                            "LINE", 2, points=(_point(0, 0), _point(3, 4)), style=hidden
                        ),
                        _entity(
                            "POLYGON",
                            3,
                            points=(_point(0, 0), _point(5, 0), _point(5, 5)),
                            closed=True,
                            style=_style(fill=True),
                        ),
                    )
                ),
            ),
            diagnostics=(),
        )

    full = dwf_drawing_to_ir(drawing(), source_name="fixture.dwf")
    slim = dwf_drawing_to_ir(
        drawing(),
        source_name="fixture.dwf",
        options=ImportOptions(entity_provenance=False),
    )
    validate_ir(slim.document, strict_jsonschema=True)
    assert slim.statistics == full.statistics
    assert slim.diagnostics == full.diagnostics
    assert slim.document["source"] == full.document["source"]
    assert slim.document["header"] == full.document["header"]
    assert len(slim.document["entities"]) == len(full.document["entities"]) == 3
    for lean, rich in zip(slim.document["entities"], full.document["entities"]):
        assert "source" not in lean, lean["kind"]
        assert rich["source"] == {
            "format": "dwf",
            "id": rich["source"]["id"],
            "kind": rich["source"]["kind"],
        }
        # The shared metadata.dwf stays (sheet / stream / style); geometry and styling are unchanged.
        assert lean == {k: v for k, v in rich.items() if k != "source"}, lean["kind"]
    # ``visible`` is written only when false (the schema default is true); the
    # key count keeps a LINE's dictionary in the smaller size class.
    line, hidden_line, polygon = full.document["entities"]
    assert (
        "visible" not in line
        and hidden_line["visible"] is False
        and "visible" not in polygon
    )
    assert set(line) == {
        "id",
        "layer",
        "linetype",
        "source",
        "metadata",
        "color",
        "lineweight_mm",
        "kind",
        "p1",
        "p2",
    }
    # One float object serves every entity with the same line weight
    assert (
        line["lineweight_mm"]
        is polygon["lineweight_mm"]
        is hidden_line["lineweight_mm"]
    )
