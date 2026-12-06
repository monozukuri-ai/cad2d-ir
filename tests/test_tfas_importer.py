from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import pytest

from cad2d_ir import convert_file_to_ir, detect_source_format, validate_ir
from cad2d_ir.cli import main
from cad2d_ir.importers import (
    ImporterError,
    ImportOptions,
    MissingOptionalDependencyError,
)
from cad2d_ir.importers.tfas import (
    DEFAULT_PARSE_LIMITS,
    convert_tfas_file_to_ir,
    tfas_document_to_ir,
)

# A drawing built for these tests: four sheets (two displayed sheets of the
# model, a hidden one and a sheet of a print layout) at 1:50 on A3.
FIXTURE = Path(__file__).parent / "data" / "tfas" / "sheets.tfs"
FIXTURE_SHA256 = "0050519575fbe5fb3ccf93ff3ad7e96368eca53e8dc0327d9359de76785fae3a"


# ---------------------------------------------------------------------------
# Drawings built in the shape eztfas returns, without the parser

STYLE = {
    "layer_name": None,
    "layer_displayed": None,
    "color_index": None,
    "color_rgb": None,
    "line_type_kind": None,
    "line_type_code": None,
    "line_type_name": None,
    "line_width_mm": None,
}
_NUMBER = iter(range(1, 1_000_000))


def _make(kind: str, values: dict[str, Any]) -> Any:
    instance = type(kind, (), {})()
    for name, value in values.items():
        setattr(instance, name, value)
    return instance


def shape(kind: str, *, styled: bool = True, **fields: Any) -> Any:
    """A shape of the class ``kind`` with the attributes eztfas gives it.

    ``styled=False`` leaves out the attributes an eztfas before 0.1.0a3 lacks.
    """
    values: dict[str, Any] = {
        "hidden": False,
        "source": (7, next(_NUMBER)),
        "figure": 1,
        "figure_type": 0x600,
        "owner_type": 0x502,
        "depth": 2,
        "flags": 0,
    }
    if styled:
        values.update(STYLE)
    values.update(fields)
    return _make(kind, values)


def line(start=(0.0, 0.0), end=(100.0, 0.0), **fields: Any) -> Any:
    return shape("Line", start=start, end=end, **fields)


def text(value: str, **fields: Any) -> Any:
    values = {
        "text": value,
        "insert": (10.0, 20.0),
        "rotation_degrees": 0.0,
        "height": 300.0,
        "width": 300.0,
        "paper_sized": False,
        "anchor": 1,
        "font": None,
    }
    values.update(fields)
    return shape("Text", **values)


def sheet(name: str, shapes: list[Any] | None = None, **fields: Any) -> Any:
    items = list(shapes or [])
    values = {
        "name": name,
        "in_model": True,
        "displayed": True,
        "editable": True,
        "current": False,
        "scale_denominator": None,
        "spatial_shapes": 0,
        "unread_shapes": 0,
        "shapes": lambda: items,
    }
    values.update(fields)
    return _make("Sheet", values)


def drawing(sheets: list[Any], **fields: Any) -> Any:
    values = {
        "scale_denominator": 50.0,
        "paper": ((0.0, 0.0), (21000.0, 14850.0)),
        "saved_discipline": None,
        "sheets": sheets,
        "raw": _make("RawScan", {"header_build": 3001, "storage_layout": "compact32"}),
        "unread_sheet_blocks": [],
    }
    values.update(fields)
    return _make("Document", values)


def convert(document: Any, **options: Any) -> Any:
    result = tfas_document_to_ir(document, options=ImportOptions(**options))
    validate_ir(result.document)
    return result


def one(shapes: list[Any], **options: Any) -> list[dict[str, Any]]:
    return convert(drawing([sheet("S", shapes)]), **options).document["entities"]


def codes(result: Any) -> list[str]:
    return [diagnostic.code for diagnostic in result.diagnostics]


def diagnostic(result: Any, code: str) -> Any:
    (found,) = [item for item in result.diagnostics if item.code == code]
    return found


# ---------------------------------------------------------------------------
# The drawing as a whole


def test_sheets_of_the_model_become_layers() -> None:
    result = convert(
        drawing(
            [
                sheet("建築", [line()]),
                sheet("衛生", [line()], current=True),
                sheet("予備", [line()], displayed=False),
                sheet("印刷", [line()], in_model=False),
                sheet("", [line()], scale_denominator=30),
                sheet("建築", [line()]),
                sheet("不明", [line()], in_model=None, displayed=None),
            ],
            saved_discipline="衛生",
        )
    )
    document = result.document
    layers = document["tables"]["layers"]
    assert list(layers) == ["建築", "衛生", "予備", "Sheet5", "建築 (2)", "不明"]
    assert [layer["visible"] for layer in layers.values()] == [
        True,
        True,
        False,
        True,
        True,
        True,
    ]
    assert layers["衛生"] == {
        "color": 7,
        "linetype": "CONTINUOUS",
        "visible": True,
        "metadata": {"tfas": {"sheet": 1}},
    }
    # The sheet of the print layout is not converted.
    assert [entity["layer"] for entity in document["entities"]] == list(layers)
    header = document["header"]
    assert (header["units"], header["linetype_scale"]) == ("mm", 50.0)
    metadata = header["metadata"]["tfas"]
    assert metadata["paper_scale"] == 50.0
    assert metadata["paper"] == {
        "width_mm": 420.0,
        "height_mm": 297.0,
        "extent": [0.0, 0.0, 21000.0, 14850.0],
    }
    assert metadata["discipline"] == "衛生"
    assert metadata["sheets"][3] == {
        "name": "印刷",
        "layout": "print",
        "displayed": True,
        "editable": True,
        "current": False,
    }
    assert metadata["sheets"][4]["scale"] == 30.0
    assert metadata["sheets"][6] == {
        "name": "不明",
        "layout": "unknown",
        "editable": True,
        "current": False,
        "layer": "不明",
    }
    assert document["source"] == {
        "format": "tfas",
        "version": "3001",
        "metadata": {
            "tfas": {
                "parser": "eztfas",
                "parser_version": None,
                "storage_layout": "compact32",
                "complete": True,
            }
        },
    }
    summary = diagnostic(result, "TFAS_SHEETS_AS_LAYERS")
    assert summary.details["sheets"] == 6 and summary.details["hidden_sheets"] == 1
    assert "1:50" in summary.message and "420 × 297 mm" in summary.message
    skipped = diagnostic(result, "TFAS_LAYOUT_SHEETS_SKIPPED")
    assert skipped.severity == "warning"
    assert skipped.details == {"count": 1, "sheets": ["印刷"]}
    assert diagnostic(result, "TFAS_SHEET_LAYOUT_UNKNOWN").details == {"count": 1}
    assert result.statistics["model_sheets"] == 6
    assert result.statistics["skipped_layout_sheets"] == 1


def test_drawing_without_scale_and_paper() -> None:
    result = convert(
        drawing([sheet("S", [line()])], scale_denominator=None, paper=None)
    )
    header = result.document["header"]
    assert "linetype_scale" not in header
    assert set(header["metadata"]["tfas"]) == {"sheets"}
    assert "1:1" in diagnostic(result, "TFAS_SHEETS_AS_LAYERS").message
    for scale in (0.0, float("nan"), -5.0):
        header = convert(
            drawing([sheet("S")], scale_denominator=scale, paper=((0, 0), (0, 5)))
        ).document["header"]
        assert "linetype_scale" not in header
        assert "paper" not in header["metadata"]["tfas"]


def test_what_eztfas_could_not_read_is_reported() -> None:
    result = convert(
        drawing(
            [sheet("S", [line()], unread_shapes=3, spatial_shapes=2)],
            unread_sheet_blocks=[41],
        )
    )
    partial = diagnostic(result, "TFAS_PARTIAL_READ")
    assert partial.severity == "warning"
    assert partial.details == {"unread_sheets": 1, "unread_shapes": 3}
    assert diagnostic(result, "TFAS_3D_GEOMETRY_SKIPPED").details == {"count": 2}
    assert result.statistics["read_complete"] is False
    assert result.document["source"]["metadata"]["tfas"]["complete"] is False
    complete = convert(drawing([sheet("S", [line()])]))
    assert "TFAS_PARTIAL_READ" not in codes(complete)
    assert complete.statistics["read_complete"] is True


# ---------------------------------------------------------------------------
# Shapes


def test_hidden_shapes_and_points_are_left_out() -> None:
    result = convert(
        drawing(
            [
                sheet(
                    "S",
                    [
                        line(),
                        line(hidden=True),
                        shape("Point", position=(1.0, 2.0)),
                        shape("Circle", center=(0.0, 0.0), radius=5.0, hidden=True),
                    ],
                )
            ]
        )
    )
    assert [entity["kind"] for entity in result.document["entities"]] == ["LINE"]
    assert diagnostic(result, "TFAS_HIDDEN_SHAPES_SKIPPED").details == {"count": 2}
    assert diagnostic(result, "TFAS_POINTS_SKIPPED").details == {"count": 1}
    assert result.statistics["source_shapes"] == 4
    assert result.statistics["hidden_shapes"] == 2
    assert result.statistics["skipped_points"] == 1
    assert result.statistics["skipped_entities"] == 0


def test_geometry_of_each_kind() -> None:
    entities = one(
        [
            line((1.0, 2.0), (3.0, 4.0)),
            shape(
                "Arc",
                center=(10.0, 10.0),
                radius=5.0,
                start=(10.0, 5.0),
                end=(15.0, 10.0),
            ),
            shape("Circle", center=(1.5, -2.5), radius=7.0),
            shape(
                "Polyline",
                points=[(0.0, 0.0), (4.0, 0.0), (4.0, 3.0)],
                closed=True,
                fill=None,
            ),
        ]
    )
    assert [entity["kind"] for entity in entities] == [
        "LINE",
        "ARC",
        "CIRCLE",
        "LWPOLYLINE",
    ]
    assert (entities[0]["p1"], entities[0]["p2"]) == ([1.0, 2.0], [3.0, 4.0])
    arc = entities[1]
    # Counter-clockwise from the start point to the end point.
    assert (arc["start_angle"], arc["end_angle"], arc["ccw"]) == (270.0, 0.0, True)
    assert (arc["center"], arc["radius"]) == ([10.0, 10.0], 5.0)
    assert (entities[2]["center"], entities[2]["radius"]) == ([1.5, -2.5], 7.0)
    assert entities[3]["vertices"] == [[0.0, 0.0], [4.0, 0.0], [4.0, 3.0]]
    assert entities[3]["closed"] is True
    assert [entity["id"] for entity in entities] == [
        f"TFAS_E{number:08d}" for number in range(1, 5)
    ]


def ellipse(**fields: Any) -> Any:
    values = {
        "center": (100.0, 50.0),
        "radii": (40.0, 20.0),
        "rotation_degrees": 0.0,
        "start": None,
        "end": None,
    }
    values.update(fields)
    return shape("Ellipse", **values)


def point_on(entity: dict[str, Any], parameter: float) -> tuple[float, float]:
    cx, cy = entity["center"]
    ax, ay = entity["major_axis"]
    bx, by = -ay * entity["ratio"], ax * entity["ratio"]
    return (
        cx + ax * math.cos(parameter) + bx * math.sin(parameter),
        cy + ay * math.cos(parameter) + by * math.sin(parameter),
    )


def test_ellipses_keep_the_longer_axis_first() -> None:
    full, upright, rotated, arc, upright_arc = one(
        [
            ellipse(),
            ellipse(radii=(20.0, 40.0)),
            ellipse(rotation_degrees=30.0),
            # The upper half, counter-clockwise from the right end to the left.
            ellipse(start=(140.0, 50.0), end=(60.0, 50.0)),
            # A quarter of an ellipse which stands on its short axis: from its
            # top, counter-clockwise, to its left end.
            ellipse(radii=(20.0, 40.0), start=(100.0, 90.0), end=(80.0, 50.0)),
        ]
    )
    assert (full["major_axis"], full["ratio"]) == ([40.0, 0.0], 0.5)
    assert (full["start_param"], full["end_param"]) == (0.0, 2.0 * math.pi)
    assert upright["major_axis"] == pytest.approx([0.0, 40.0])
    assert upright["ratio"] == 0.5
    assert rotated["major_axis"] == pytest.approx(
        [40.0 * math.cos(math.radians(30.0)), 20.0]
    )
    assert (arc["start_param"], arc["end_param"]) == pytest.approx((0.0, math.pi))
    assert point_on(arc, arc["start_param"]) == pytest.approx((140.0, 50.0))
    assert point_on(arc, arc["end_param"]) == pytest.approx((60.0, 50.0))
    assert point_on(arc, math.pi / 2.0) == pytest.approx((100.0, 70.0))
    assert point_on(upright_arc, upright_arc["start_param"]) == pytest.approx(
        (100.0, 90.0)
    )
    assert point_on(upright_arc, upright_arc["end_param"]) == pytest.approx(
        (80.0, 50.0)
    )
    assert upright_arc["end_param"] - upright_arc["start_param"] == pytest.approx(
        math.pi / 2.0
    )


def test_fills_are_painted_behind_the_lines_of_every_sheet() -> None:
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    result = convert(
        drawing(
            [
                sheet("A", [line()]),
                sheet(
                    "B",
                    [
                        line(),
                        shape(
                            "Polyline",
                            points=square,
                            closed=True,
                            fill=(128, 255, 0),
                            hidden=True,
                        ),
                        shape(
                            "Polyline",
                            points=square,
                            closed=True,
                            fill=(255, 255, 255),
                        ),
                    ],
                ),
            ]
        ),
        entity_provenance=False,
    )
    entities = result.document["entities"]
    assert [(entity["kind"], entity["layer"]) for entity in entities] == [
        ("HATCH", "B"),
        ("HATCH", "B"),
        ("LINE", "A"),
        ("LINE", "B"),
        ("LWPOLYLINE", "B"),
    ]
    hatch = entities[0]
    assert (hatch["color"], hatch["solid"]) == ("#80FF00", True)
    assert hatch["loops"] == [
        {"vertices": [list(point) for point in square], "is_outer": True}
    ]
    # The mark of a paint fill stays without provenance.
    assert hatch["metadata"] == {"tfas": {"fill": True}}
    assert "source" not in hatch
    assert entities[1]["color"] == "#FFFFFF"
    assert "metadata" not in entities[2] and "source" not in entities[2]
    # The outline of the first polygon is stored as not drawn.
    assert result.statistics["hidden_shapes"] == 1
    assert result.statistics["converted_entity_counts"] == {
        "HATCH": 2,
        "LINE": 2,
        "LWPOLYLINE": 1,
    }


def test_text_cells_sizes_on_paper_and_alignment() -> None:
    entities = one(
        [
            text("ABCあいう"),
            text("ABCあいう", height=3.0, width=3.0, paper_sized=True),
            text("ABCあいう", width=150.0, anchor=2, rotation_degrees=90.0),
            text("ABC", anchor=3),
            text("ABC", anchor=4),
            text("ABC", anchor=5, font="ＭＳ ゴシック"),
            text("ABC", anchor=8, font="@ＭＳ 明朝"),
            text("ABC", width=0.0),
        ]
    )
    assert [entity["height"] for entity in entities] == [300.0, 150.0] + [300.0] * 6
    assert [(entity["halign"], entity["valign"]) for entity in entities] == [
        ("left", "bottom"),
        ("left", "bottom"),
        ("center", "bottom"),
        ("right", "bottom"),
        ("center", "middle"),
        ("left", "top"),
        # A code which is not identified.
        ("left", "bottom"),
        ("left", "bottom"),
    ]
    assert [entity.get("width_factor") for entity in entities] == [
        None,
        None,
        0.5,
        None,
        None,
        None,
        None,
        None,
    ]
    assert (entities[2]["rotation"], entities[2]["insert"]) == (90.0, [10.0, 20.0])
    assert [entity.get("style") for entity in entities[4:7]] == [
        None,
        "ＭＳ ゴシック",
        "ＭＳ 明朝",
    ]
    assert entities[1]["metadata"]["tfas"]["cell"] == [3.0, 3.0]
    assert entities[1]["metadata"]["tfas"]["paper_sized"] is True
    assert entities[6]["metadata"]["tfas"]["anchor"] == 8


def test_text_styles_and_unknown_alignment_are_reported() -> None:
    result = convert(
        drawing(
            [
                sheet(
                    "S",
                    [
                        text("A", anchor=8, font="ＭＳ ゴシック"),
                        text("B", anchor=8),
                        text("C", anchor=33),
                        text("   "),
                    ],
                )
            ]
        )
    )
    assert result.document["tables"]["text_styles"] == {
        "ＭＳ ゴシック": {"font": "ＭＳ ゴシック"}
    }
    anchors = diagnostic(result, "TFAS_TEXT_ANCHOR_UNKNOWN")
    assert anchors.details == {"count": 3, "codes": {"8": 2, "33": 1}}
    assert result.statistics["skipped_entity_counts"] == {"TEXT": 1}
    assert len(result.document["entities"]) == 3


def test_text_of_several_lines() -> None:
    (entity,) = one(
        [text("給水\n立て{管}", height=4.0, width=3.0, paper_sized=True, anchor=2)]
    )
    assert entity["kind"] == "MTEXT"
    assert entity["text"] == "\\W0.75;給水\\P立て\\{管\\}"
    assert (entity["attach"], entity["height"]) == ("bottom_center", 200.0)
    assert "halign" not in entity


# ---------------------------------------------------------------------------
# Colours, line types, widths and Tfas layers


def test_colours() -> None:
    entities = one(
        [
            line(color_index=5),
            line(color_index=7),
            line(color_index=0),
            line(color_rgb=(200, 145, 0)),
            line(color_rgb=(0, 0, 0)),
            line(color_rgb=(128, 128, 128)),
            line(),
            line(color_index=300),
            text("A", color_index=3),
        ]
    )
    assert [entity.get("color") for entity in entities] == [
        5,
        7,
        7,
        "#C89100",
        # A black line is the colour which contrasts with the background.
        7,
        "#808080",
        None,
        None,
        3,
    ]


def test_line_types_are_named_after_their_dxf_look() -> None:
    result = convert(
        drawing(
            [
                sheet(
                    "S",
                    [
                        line(line_type_kind="basic", line_type_code=0),
                        line(line_type_kind="basic", line_type_code=1),
                        line(line_type_kind="basic", line_type_code=3),
                        line(line_type_kind="extended", line_type_code=97),
                        line(line_type_kind="extended", line_type_code=73),
                        line(line_type_kind="extended", line_type_code=5),
                        line(line_type_kind="custom", line_type_name="center"),
                        line(line_type_kind="custom", line_type_name="PHANTOM2(ISO)"),
                        line(line_type_kind="custom", line_type_name="Continuous"),
                        line(line_type_kind="custom", line_type_name=""),
                        line(),
                        # The line type of a text does not show.
                        text("A", line_type_kind="basic", line_type_code=1),
                    ],
                )
            ]
        )
    )
    entities = result.document["entities"]
    assert [entity.get("linetype") for entity in entities] == [
        None,
        "DASHED",
        "CENTER2",
        "HIDDEN2",
        "ZIGZAG",
        "TFAS_EXTENDED_5",
        "CENTER",
        "PHANTOM2(ISO)",
        None,
        None,
        None,
        None,
    ]
    linetypes = result.document["tables"]["linetypes"]
    assert list(linetypes) == [
        "CONTINUOUS",
        "CENTER",
        "CENTER2",
        "DASHED",
        "HIDDEN2",
        "PHANTOM2(ISO)",
        "TFAS_EXTENDED_5",
        "ZIGZAG",
    ]
    assert linetypes["CONTINUOUS"]["pattern_mm"] == []
    assert linetypes["DASHED"]["pattern_mm"] == [3.0, -1.0]
    assert linetypes["CENTER"]["pattern_mm"] == [40.0, -1.0, 2.5, -1.0]
    # Dashes are millimetres on paper: the drawing scale makes them drawing units.
    assert result.document["header"]["linetype_scale"] == 50.0
    for name in ("ZIGZAG", "TFAS_EXTENDED_5", "PHANTOM2(ISO)"):
        assert linetypes[name]["pattern_mm"] == []
    unknown = diagnostic(result, "TFAS_LINETYPE_PATTERN_UNKNOWN")
    assert unknown.details == {
        "count": 2,
        "linetypes": {"PHANTOM2(ISO)": 1, "TFAS_EXTENDED_5": 1},
    }


def test_line_widths_and_values_left_to_the_layer() -> None:
    result = convert(
        drawing(
            [
                sheet(
                    "S",
                    [
                        line(line_width_mm=0.2, color_index=5),
                        line(line_width_mm=0.0),
                        line(line_width_mm=float("nan")),
                        line(line_type_kind="basic", line_type_code=0),
                        text("A"),
                    ],
                )
            ]
        )
    )
    entities = result.document["entities"]
    assert [entity.get("lineweight_mm") for entity in entities] == [
        0.2,
        None,
        None,
        None,
        None,
    ]
    defaulted = diagnostic(result, "TFAS_ATTRIBUTES_DEFAULTED")
    assert defaulted.severity == "info"
    # Four shapes without a colour; three lines without a line type.
    assert defaulted.details == {"color": 4, "linetype": 3}
    assert "TFAS_STYLES_UNAVAILABLE" not in codes(result)


def test_shapes_of_hidden_tfas_layers_go_to_hidden_layers() -> None:
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    result = convert(
        drawing(
            [
                sheet(
                    "衛生",
                    [
                        line(layer_name="給水", layer_displayed=True),
                        line(layer_name="補助", layer_displayed=False),
                        line(layer_name="補助", layer_displayed=False),
                        line(layer_name=None, layer_displayed=False),
                        # Not drawn at all: it needs no layer.
                        line(layer_name="下書き", layer_displayed=False, hidden=True),
                        shape(
                            "Polyline",
                            points=square,
                            closed=True,
                            fill=(1, 2, 3),
                            hidden=True,
                            layer_name="補助",
                            layer_displayed=False,
                        ),
                    ],
                ),
                sheet("空調", [line(layer_name="補助", layer_displayed=False)]),
                # A sheet which has the name of such a layer.
                sheet("空調 / 補助", [line()]),
            ]
        )
    )
    document = result.document
    layers = document["tables"]["layers"]
    assert list(layers) == [
        "衛生",
        "衛生 / 補助",
        "衛生 / -",
        "空調",
        "空調 / 補助",
        "空調 / 補助 (2)",
    ]
    assert [layer["visible"] for layer in layers.values()] == [
        True,
        False,
        False,
        True,
        False,
        True,
    ]
    assert layers["衛生 / 補助"]["metadata"] == {"tfas": {"sheet": 0, "layer": "補助"}}
    assert [(entity["kind"], entity["layer"]) for entity in document["entities"]] == [
        ("HATCH", "衛生 / 補助"),
        ("LINE", "衛生"),
        ("LINE", "衛生 / 補助"),
        ("LINE", "衛生 / 補助"),
        ("LINE", "衛生 / -"),
        ("LINE", "空調 / 補助"),
        ("LINE", "空調 / 補助 (2)"),
    ]
    assert document["entities"][2]["metadata"]["tfas"]["layer"] == "補助"
    hidden = diagnostic(result, "TFAS_HIDDEN_LAYERS")
    assert hidden.details == {
        "count": 5,
        "layers": ["空調 / 補助", "衛生 / -", "衛生 / 補助"],
    }
    assert result.statistics["hidden_layer_shapes"] == 5


def test_reader_without_styles_takes_the_defaults() -> None:
    result = convert(
        drawing(
            [
                sheet(
                    "S",
                    [line(styled=False), text("A", styled=False)],
                )
            ]
        )
    )
    first, second = result.document["entities"]
    for entity in (first, second):
        assert "color" not in entity and "linetype" not in entity
        assert "lineweight_mm" not in entity
        assert "layer" not in entity["metadata"]["tfas"]
    unavailable = diagnostic(result, "TFAS_STYLES_UNAVAILABLE")
    assert unavailable.severity == "warning"
    assert unavailable.details == {"count": 2}
    assert "TFAS_ATTRIBUTES_DEFAULTED" not in codes(result)
    assert "TFAS_HIDDEN_LAYERS" not in codes(result)


# ---------------------------------------------------------------------------
# Provenance and failures


def test_provenance_of_an_entity() -> None:
    (entity,) = one(
        [
            line(
                source=(12, 345),
                figure=77,
                figure_type=0x600,
                owner_type=0x502,
                depth=2,
                flags=0x2000,
                layer_name="給水",
            )
        ]
    )
    assert entity["source"] == {"format": "tfas", "id": "12:345", "kind": "LINE"}
    assert entity["metadata"] == {
        "tfas": {
            "figure": 77,
            "figure_type": 0x600,
            "owner_type": 0x502,
            "depth": 2,
            "flags": 0x2000,
            "layer": "給水",
        }
    }
    (plain,) = one([line(layer_name="給水")], entity_provenance=False)
    assert set(plain) == {"id", "layer", "kind", "p1", "p2"}


def test_shape_that_cannot_be_converted() -> None:
    shapes = [
        line(),
        line(start=(float("inf"), 0.0), source=(3, 9)),
        shape("Circle", center=(0.0, 0.0), radius=0.0),
        text("A", height=0.0),
        shape("Polyline", points=[(0.0, 0.0)], closed=False, fill=None),
        shape("Solid"),
        line(),
    ]
    result = convert(drawing([sheet("S", shapes)]), strict=False)
    assert [entity["kind"] for entity in result.document["entities"]] == ["LINE"] * 2
    failures = [
        item
        for item in result.diagnostics
        if item.code == "TFAS_ENTITY_CONVERSION_FAILED"
    ]
    assert [item.source_kind for item in failures] == [
        "LINE",
        "CIRCLE",
        "TEXT",
        "POLYLINE",
        "SOLID",
    ]
    assert failures[0].severity == "error" and failures[0].source_id == "3:9"
    assert "not finite" in failures[0].message
    assert result.statistics["skipped_entity_counts"] == {
        "CIRCLE": 1,
        "LINE": 1,
        "POLYLINE": 1,
        "SOLID": 1,
        "TEXT": 1,
    }
    with pytest.raises(
        ImporterError, match="Failed to convert Tfas LINE at record 3:9"
    ):
        convert(drawing([sheet("S", shapes)]), strict=True)


# ---------------------------------------------------------------------------
# Files


def styled_reader() -> bool:
    """Whether the installed eztfas reports colours, line types and layers."""
    import eztfas

    return hasattr(eztfas.Shape, "layer_displayed")


def test_fixture_is_the_file_these_tests_describe() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256


def test_file_converts_as_tfas_shows_it() -> None:
    pytest.importorskip("eztfas")
    result = convert_tfas_file_to_ir(FIXTURE)
    document = result.document
    validate_ir(document)
    assert document["source"]["name"] == "sheets.tfs"
    assert document["source"]["sha256"] == FIXTURE_SHA256
    assert document["source"]["version"] == "3001"
    metadata = document["header"]["metadata"]["tfas"]
    assert metadata["paper_scale"] == 50.0
    assert metadata["paper"]["extent"] == [0.0, 0.0, 21000.0, 14850.0]
    assert metadata["discipline"] == "衛生"
    assert [(item["name"], item["layout"]) for item in metadata["sheets"]] == [
        ("建築", "model"),
        ("衛生", "model"),
        ("予備", "model"),
        ("印刷", "print"),
    ]
    layers = document["tables"]["layers"]
    assert layers["予備"]["visible"] is False
    assert layers["建築"]["visible"] and layers["衛生"]["visible"]
    entities = document["entities"]
    # The fill first, then the sheets in the order of the file.
    assert entities[0]["kind"] == "HATCH" and entities[0]["color"] == "#80FF00"
    by_layer = {
        name: [entity["kind"] for entity in entities[1:] if entity["layer"] == name]
        for name in ("建築", "衛生", "予備")
    }
    assert by_layer["建築"] == ["LINE"] * 5 + ["TEXT"]
    assert by_layer["予備"] == ["LINE"]
    # The end of the pipe which continues, the outline of the fill and the
    # point are not drawn.
    assert by_layer["衛生"][:7] == [
        "LINE",
        "LINE",
        "LINE",
        "ARC",
        "CIRCLE",
        "ELLIPSE",
        "LWPOLYLINE",
    ]
    arc = next(entity for entity in entities if entity["kind"] == "ARC")
    assert (arc["start_angle"], arc["end_angle"]) == (270.0, 0.0)
    room, label, lines = (
        next(entity for entity in entities if entity["kind"] == "TEXT"),
        next(entity for entity in entities if entity.get("text") == "25A"),
        next(entity for entity in entities if entity["kind"] == "MTEXT"),
    )
    assert (room["text"], room["height"], room["halign"], room["valign"]) == (
        "事務室",
        300.0,
        "center",
        "middle",
    )
    # Three millimetres on paper at 1:50.
    assert label["height"] == 150.0
    assert lines["text"] == "\\W0.75;給水\\P立て管" and lines["rotation"] == 90.0
    assert result.statistics["skipped_layout_sheets"] == 1
    assert result.statistics["hidden_shapes"] == 2
    assert result.statistics["skipped_points"] == 1
    found = codes(result)
    for code in (
        "TFAS_SHEETS_AS_LAYERS",
        "TFAS_LAYOUT_SHEETS_SKIPPED",
        "TFAS_HIDDEN_SHAPES_SKIPPED",
        "TFAS_POINTS_SKIPPED",
        "TFAS_3D_GEOMETRY_SKIPPED",
    ):
        assert code in found
    assert "TFAS_PARTIAL_READ" not in found

    helper = next(entity for entity in entities if entity.get("radius") == 2500.0)
    pipe, center_line = (
        next(entity for entity in entities if entity.get("p1") == [3000.0, 3050.0]),
        next(entity for entity in entities if entity.get("p1") == [3000.0, 3000.0]),
    )
    diagonal = by_layer["建築"] and entities[5]
    if styled_reader():
        assert "TFAS_STYLES_UNAVAILABLE" not in found
        assert (pipe["color"], pipe["lineweight_mm"]) == (5, 0.2)
        assert "linetype" not in pipe
        assert (center_line["color"], center_line["linetype"]) == (1, "CENTER2")
        assert center_line["lineweight_mm"] == 0.1
        # The walls follow their layer; the reference line is drawn grey.
        assert entities[1]["color"] == 7
        assert (diagonal["color"], diagonal["linetype"]) == ("#808080", "CENTER2")
        assert document["tables"]["linetypes"]["CENTER2"]["pattern_mm"] == [
            10.0,
            -0.6,
            1.2,
            -0.6,
        ]
        # The circle is on a Tfas layer which was not displayed.
        assert helper["layer"] == "衛生 / 補助"
        assert layers["衛生 / 補助"]["visible"] is False
        assert pipe["metadata"]["tfas"]["layer"] == "給水"
        assert "TFAS_HIDDEN_LAYERS" in found
    else:
        assert "TFAS_STYLES_UNAVAILABLE" in found
        assert "color" not in pipe and "linetype" not in center_line
        assert helper["layer"] == "衛生"
        assert list(document["tables"]["linetypes"]) == ["CONTINUOUS"]


def test_registry_and_api_read_the_file(tmp_path: Path) -> None:
    pytest.importorskip("eztfas")
    for suffix in (".tfs", ".tfx", ".tft", ".TFS"):
        assert detect_source_format(f"drawing{suffix}") == "tfas"
    result = convert_file_to_ir(FIXTURE, entity_provenance=False)
    assert result.statistics["source_format"] == "tfas"
    assert all("source" not in entity for entity in result.document["entities"])
    # A copy under a name without a suffix is read when the format is given.
    copy = tmp_path / "upload"
    copy.write_bytes(FIXTURE.read_bytes())
    named = convert_tfas_file_to_ir(copy, source_name="配管図.tfs")
    assert named.document["source"]["name"] == "配管図.tfs"
    assert convert_file_to_ir(copy, source_format="tfas").document["entities"]


def test_cli_imports_the_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("eztfas")
    output = tmp_path / "out.json"
    assert main(["import", str(FIXTURE), "--format", "tfas", "-o", str(output)]) == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["source"]["format"] == "tfas"
    assert "建築" in document["tables"]["layers"]


def test_read_limits_and_failures(tmp_path: Path) -> None:
    eztfas = pytest.importorskip("eztfas")
    assert DEFAULT_PARSE_LIMITS["max_records"] > eztfas.ParseLimits().max_records
    with pytest.raises(ImporterError, match="exceeds a read limit"):
        convert_tfas_file_to_ir(FIXTURE, limits=eztfas.ParseLimits(max_records=3))
    other = tmp_path / "other.tfs"
    other.write_bytes(b"not a drawing")
    with pytest.raises(ImporterError, match="Tfas file"):
        convert_tfas_file_to_ir(other)
    with pytest.raises(ImporterError, match="Failed to read Tfas file"):
        convert_tfas_file_to_ir(tmp_path / "missing.tfs")


def test_missing_dependency_names_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "eztfas", None)
    with pytest.raises(MissingOptionalDependencyError, match=r"cad2d-ir\[tfas\]"):
        convert_tfas_file_to_ir(FIXTURE)
