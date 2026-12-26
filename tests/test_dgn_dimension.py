"""DGN dimension elements (type 33) drawn from their stored definition.

Every value here is made up. The definitions mirror ``ezdgn.DimensionDefinition``
(ezdgn 0.4); the last tests read made-up records through ``ezdgn`` itself.
"""

from __future__ import annotations

import struct
from collections import Counter
from types import SimpleNamespace
from typing import Any

import pytest

from cad2d_ir.importers.dgn import dgn_drawing_to_ir
from cad2d_ir.importers.dgn_dimension import _all_finite, build_dimension_picture
from cad2d_ir.importers.dgn_v8 import dgn_v8_document_to_ir
from cad2d_ir.schema import validate_ir

ARROW = 1
DOT = 4
# Sizes in units of resolution.
TEXT_WIDTH = 200.0
TEXT_HEIGHT = 240.0
WITNESS_OFFSET = 120.0
WITNESS_EXTENSION = 180.0
TEXT_LIFT = 60.0
MINIMUM_LEADER = 360.0
ARROW_WIDTH = 300.0
ARROW_HEIGHT = 100.0
MASTER_PER_UOR = 0.01


def _point(
    x: float, y: float, *, offset: float = 0.0, flags: int = 0, z: float = 0.0
) -> Any:
    return SimpleNamespace(
        uor=(float(x), float(y), float(z)),
        offset_uor=float(offset),
        flags=flags,
        text_count=sum(1 for bit in (0x0800, 0x0100) if flags & bit),
    )


def _definition(dimension_type: int, points: list[Any], **values: Any) -> Any:
    """A definition with the attributes of ``ezdgn.DimensionDefinition``."""
    strings = tuple(values.pop("strings", ()))
    counts = [point.text_count for point in points]
    point_texts: Any = None
    if sum(counts) == len(strings):
        texts, position = [], 0
        for count in counts:
            texts.append(strings[position : position + count])
            position += count
        point_texts = tuple(texts)
    fields: dict[str, Any] = {
        "version": 6,
        "dimension_type": dimension_type,
        "scale": 1.0,
        "font_id": 1,
        "primary_accuracy": 0x82,
        "primary_decimals": 2,
        "keeps_trailing_zeros": True,
        "text_width_uor": TEXT_WIDTH,
        "text_height_uor": TEXT_HEIGHT,
        "witness_offset_uor": WITNESS_OFFSET,
        "witness_extension_uor": WITNESS_EXTENSION,
        "text_lift_uor": TEXT_LIFT,
        "minimum_leader_uor": MINIMUM_LEADER,
        "terminator_width_uor": ARROW_WIDTH,
        "terminator_height_uor": ARROW_HEIGHT,
        "rotation": (1.0, 0.0, 0.0, 1.0),
        "style_words": (0x0008, 0x0010, 0x0048, 0x00C0),
        "is_quaternion": False,
        "base_direction": (1.0, 0.0),
        "witness_direction": (0.0, 1.0),
        "left_terminator": ARROW,
        "right_terminator": ARROW,
        "leader_terminator": None,
        "left_witness": True,
        "right_witness": True,
        "points": tuple(points),
        "options": (),
        "strings": strings,
        "trailing_bytes": 0,
        "point_texts": point_texts,
    }
    fields.update(values)
    return SimpleNamespace(**fields)


def _picture(
    definition: Any, range_uor: tuple[float, float, float, float] | None
) -> Any:
    return build_dimension_picture(
        definition,
        master_per_uor=MASTER_PER_UOR,
        range_uor=range_uor,
        decode=lambda raw: raw.decode("ascii"),
    )


def _leader(**values: Any) -> Any:
    return _definition(
        53,
        [_point(1200, 1200), _point(3600, 3000), _point(6000, 3000)],
        left_terminator=0,
        **values,
    )


LEADER_RANGE = (1200.0, 1200.0, 6000.0, 3000.0)


def _linear(**values: Any) -> Any:
    points = values.pop("points", None) or [
        _point(1200, 4800, offset=900.0),
        _point(4800, 4800),
    ]
    return _definition(1, points, **values)


LINEAR_RANGE = (1200.0, 4800.0, 4800.0, 6120.0)


def _rounded(points: Any) -> list[tuple[float, float]]:
    return [(round(x, 6), round(y, 6)) for x, y in points]


# ---------------------------------------------------------------------------
# leader (type 53)


def test_a_leader_is_a_line_through_its_points_with_an_arrowhead_at_the_first() -> None:
    picture = _picture(_leader(), LEADER_RANGE)

    assert picture is not None
    assert picture.dim_kind == "GENERIC"
    assert picture.lines == [] and picture.circles == [] and picture.texts == []
    line, head = picture.polylines
    assert line == [(1200.0, 1200.0), (3600.0, 3000.0), (6000.0, 3000.0)]
    # The head lies back along the first segment (direction 0.8, 0.6): 300
    # long and 100 across.
    assert _rounded(head) == [(1410.0, 1420.0), (1200.0, 1200.0), (1470.0, 1340.0)]
    assert picture.location == (1200.0, 1200.0)


def test_a_leader_with_a_dot_has_a_circle_an_eighth_of_the_terminator_width() -> None:
    definition = _leader(leader_terminator=DOT)
    # The dot reaches 37.5 past the first point; a stored range is rounded
    # outward to whole units.
    picture = _picture(definition, (1162.0, 1162.0, 6000.0, 3000.0))

    assert picture is not None
    assert picture.circles == [((1200.0, 1200.0), 37.5)]
    assert len(picture.polylines) == 1
    # Without the room for the dot the picture does not occupy the range.
    assert _picture(definition, LEADER_RANGE) is None


def test_the_block_of_kind_14_decides_the_terminator_of_a_leader() -> None:
    # right_terminator says arrowhead; the block of a V8 leader says dot.
    with_block = _leader(leader_terminator=DOT, right_terminator=ARROW)
    assert _picture(with_block, (1162.0, 1162.0, 6000.0, 3000.0)) is not None
    stroke = _leader(right_terminator=2)
    assert _picture(stroke, LEADER_RANGE) is None


def test_a_leader_whose_picture_does_not_occupy_the_stored_range_is_not_drawn() -> None:
    assert _picture(_leader(), (1200.0, 1200.0, 6000.0, 3002.5)) is None
    assert _picture(_leader(), (1195.0, 1200.0, 6000.0, 3000.0)) is None
    # A range within one unit of the picture is the same range.
    assert _picture(_leader(), (1199.0, 1199.0, 6001.0, 3001.0)) is not None


def test_an_element_without_a_usable_range_is_not_drawn() -> None:
    assert _picture(_leader(), None) is None
    assert _picture(_leader(), (0.0, 0.0, 0.0, 0.0)) is None
    assert _picture(_leader(), (6000.0, 3000.0, 1200.0, 1200.0)) is None
    assert _picture(_leader(), (1200.0, 1200.0, float("nan"), 3000.0)) is None


def test_a_3d_leader_is_drawn_only_in_a_plane_parallel_to_xy() -> None:
    flat = _definition(
        53,
        [
            _point(1200, 1200, z=700),
            _point(3600, 3000, z=700),
            _point(6000, 3000, z=700),
        ],
        is_quaternion=True,
        rotation=(0.6, 0.0, 0.0, 0.8),
        base_direction=None,
        witness_direction=None,
    )
    assert _picture(flat, LEADER_RANGE) is not None
    tilted = _definition(
        53,
        list(flat.points),
        is_quaternion=True,
        rotation=(0.6, 0.8, 0.0, 0.0),
        base_direction=None,
        witness_direction=None,
    )
    assert _picture(tilted, LEADER_RANGE) is None
    rising = _definition(
        53,
        [_point(1200, 1200, z=0), _point(3600, 3000, z=700), _point(6000, 3000, z=700)],
        is_quaternion=True,
        rotation=(1.0, 0.0, 0.0, 0.0),
        base_direction=None,
        witness_direction=None,
    )
    assert _picture(rising, LEADER_RANGE) is None


# ---------------------------------------------------------------------------
# linear dimension (types 1 and 2)


def test_a_linear_dimension_is_laid_out_from_its_sizes() -> None:
    picture = _picture(_linear(), LINEAR_RANGE)

    assert picture is not None
    assert picture.dim_kind == "LINEAR"
    # Witness lines: from 120 past each point to 180 past the dimension line,
    # which lies 900 above the points. Then the dimension line.
    assert picture.lines == [
        ((1200.0, 4920.0), (1200.0, 5880.0)),
        ((4800.0, 4920.0), (4800.0, 5880.0)),
        ((1200.0, 5700.0), (4800.0, 5700.0)),
    ]
    # The text and two leaders fit between the witness lines: the arrowheads
    # point at the witness lines from inside.
    assert _rounded(picture.polylines[0]) == [
        (1500.0, 5750.0),
        (1200.0, 5700.0),
        (1500.0, 5650.0),
    ]
    assert _rounded(picture.polylines[1]) == [
        (4500.0, 5650.0),
        (4800.0, 5700.0),
        (4500.0, 5750.0),
    ]
    # The measured value: 3600 units, 0.01 master units each, two decimals.
    # It is centred on the line and lifted by 60.
    assert picture.texts == [("36.00", (3000.0, 5760.0), (1.0, 0.0), True)]
    assert picture.measured == ((1200.0, 4800.0), (4800.0, 4800.0))
    assert picture.rotation_degrees == 0.0
    assert picture.measurement_uor == 3600.0
    assert picture.location == (4800.0, 5700.0)
    assert picture.box() == LINEAR_RANGE


def test_the_terminators_go_outside_when_the_text_does_not_fit() -> None:
    definition = _linear(points=[_point(1200, 4800, offset=900.0), _point(1800, 4800)])
    # "6.00" is 750 wide: with two leaders of 360 it does not fit into 600.
    picture = _picture(definition, (840.0, 4800.0, 2160.0, 6120.0))

    assert picture is not None
    assert picture.lines[2:] == [
        ((1200.0, 5700.0), (1800.0, 5700.0)),
        ((840.0, 5700.0), (1200.0, 5700.0)),
        ((1800.0, 5700.0), (2160.0, 5700.0)),
    ]
    assert _rounded(picture.polylines[0])[0] == (900.0, 5650.0)
    assert _rounded(picture.polylines[1])[0] == (2100.0, 5750.0)
    assert picture.texts == [("6.00", (1500.0, 5760.0), (1.0, 0.0), True)]


def test_a_dot_terminator_is_a_circle_at_the_end_of_the_dimension_line() -> None:
    definition = _linear(left_terminator=DOT, right_terminator=DOT)
    picture = _picture(definition, LINEAR_RANGE)
    assert picture is not None
    assert picture.polylines == []
    assert picture.circles == [((1200.0, 5700.0), 37.5), ((4800.0, 5700.0), 37.5)]


def test_witness_lines_follow_their_flags() -> None:
    picture = _picture(_linear(left_witness=False), LINEAR_RANGE)
    assert picture is not None
    assert picture.lines == [
        ((4800.0, 4920.0), (4800.0, 5880.0)),
        ((1200.0, 5700.0), (4800.0, 5700.0)),
    ]
    # Without witness lines the measured points are not part of the picture.
    bare = _linear(left_witness=False, right_witness=False)
    assert _picture(bare, LINEAR_RANGE) is None
    assert _picture(bare, (1200.0, 5640.0, 4800.0, 6120.0)) is not None


def test_the_measured_value_follows_the_accuracy_and_the_scale() -> None:
    def text(**values: Any) -> str | None:
        picture = _picture(_linear(**values), LINEAR_RANGE)
        return None if picture is None else picture.texts[0][0]

    assert text() == "36.00"
    assert text(keeps_trailing_zeros=False) == "36"
    assert text(primary_decimals=0) == "36"
    assert text(primary_decimals=1, keeps_trailing_zeros=False, scale=0.25) == "9"
    assert text(primary_decimals=4, keeps_trailing_zeros=False, scale=1.0 / 3.0) == "12"
    assert text(primary_decimals=1, scale=0.125) == "4.5"
    # An accuracy code without a rule: the value cannot be written.
    assert text(primary_decimals=None) is None
    assert text(scale=0.0) is None


@pytest.mark.parametrize(
    ("words", "drawn"),
    [
        ((0x0008, 0x0010), True),
        # The bit that keeps trailing zeros is no part of the format.
        ((0x0018, 0x0010), True),
        ((0x8121, 0x0000), True),
        ((0x0008, 0x0000), False),
        ((0x0030, 0x0040), False),
        ((0xA019, 0x0190), False),
    ],
)
def test_a_measured_value_is_written_only_in_a_confirmed_format(
    words: tuple[int, int], drawn: bool
) -> None:
    style_words = (*words, 0x0048, 0x00C0)

    measured = _picture(_linear(style_words=style_words), LINEAR_RANGE)
    assert (measured is not None) is drawn

    # A stored text is what the dimension shows, whatever the format.
    points = [_point(1200, 4800, offset=900.0), _point(4800, 4800, flags=0x0800)]
    stored = _linear(points=points, strings=(b"36",), style_words=style_words)
    assert _picture(stored, LINEAR_RANGE) is not None

    # A stored text with the mark of the measured value needs that value.
    marked = _linear(points=points, strings=(b"*",), style_words=style_words)
    assert (_picture(marked, LINEAR_RANGE) is not None) is drawn


def test_a_stored_text_replaces_the_measured_value() -> None:
    def texts(string: bytes, **values: Any) -> Any:
        definition = _linear(
            points=[_point(1200, 4800, offset=900.0), _point(4800, 4800, flags=0x0800)],
            strings=(string,),
            **values,
        )
        picture = _picture(definition, LINEAR_RANGE)
        return None if picture is None else [text for text, *_ in picture.texts]

    assert texts(b"VARIES") == ["VARIES"]
    # An asterisk stands for the measured value.
    assert texts(b"* TYP") == ["36.00 TYP"]
    # ... which an accuracy code without a rule cannot give.
    assert texts(b"* TYP", primary_decimals=None) is None
    assert texts(b"VARIES", primary_decimals=None) == ["VARIES"]


def test_a_stored_text_offset_places_the_text_from_the_start_of_the_segment() -> None:
    definition = _linear(
        points=[_point(1200, 4800, offset=900.0), _point(4800, 4800, offset=600.0)]
    )
    picture = _picture(definition, LINEAR_RANGE)
    assert picture is not None
    # 600 along the line from the first witness line, not centred.
    assert picture.texts == [("36.00", (1800.0, 5760.0), (1.0, 0.0), False)]


def test_a_chain_of_points_measures_each_distance() -> None:
    definition = _linear(
        points=[
            _point(1200, 4800, offset=900.0),
            _point(4800, 4800),
            _point(7200, 4800),
        ]
    )
    picture = _picture(definition, (1200.0, 4800.0, 7200.0, 6120.0))
    assert picture is not None
    assert [text for text, *_ in picture.texts] == ["36.00", "24.00"]
    assert len(picture.polylines) == 4
    # More than one distance is not an IR linear dimension.
    assert picture.dim_kind == "GENERIC"
    assert picture.measured is None


def test_the_text_of_a_dimension_reads_from_the_left_or_upward() -> None:
    # The dimension line runs to the left: the text still reads to the right.
    leftward = _linear(
        points=[_point(4800, 4800, offset=900.0), _point(1200, 4800)],
        base_direction=(-1.0, 0.0),
        witness_direction=(0.0, 1.0),
    )
    picture = _picture(leftward, LINEAR_RANGE)
    assert picture is not None
    assert picture.texts[0][2] == (1.0, 0.0)
    assert picture.texts[0][1] == (3000.0, 5760.0)

    # A vertical dimension line reads upward, with the text on its left.
    vertical = _linear(
        points=[_point(4800, 1200, offset=900.0), _point(4800, 4800)],
        base_direction=(0.0, 1.0),
        witness_direction=(-1.0, 0.0),
    )
    picture = _picture(vertical, (3480.0, 1200.0, 4800.0, 4800.0))
    assert picture is not None
    assert picture.texts[0][2] == (0.0, 1.0)
    assert picture.texts[0][1] == (3840.0, 3000.0)
    assert picture.rotation_degrees == 90.0


def test_the_view_a_v8_dimension_was_placed_in_decides_left_and_right() -> None:
    # Option block 12 stores the turn of the view: here a half turn, in which
    # a line that runs to the right is seen running to the left.
    block = bytes(8) + struct.pack("<4d", -1.0, 0.0, 0.0, -1.0) + bytes(0)
    assert len(block) == 40
    turned = _linear(options=(SimpleNamespace(kind=12, data=block),))
    picture = _picture(turned, (1200.0, 4800.0, 4800.0, 5880.0))
    assert picture is not None
    assert picture.texts[0][2] == (-1.0, 0.0)
    # The text hangs below the line in drawing coordinates.
    assert picture.texts[0][1] == (3000.0, 5640.0)


@pytest.mark.parametrize(
    "values",
    [
        {"left_terminator": 2},
        {"right_terminator": 0},
        {"trailing_bytes": 4},
        {"point_texts": None},
        {"base_direction": None},
        {"base_direction": (1.0, 0.0), "witness_direction": (0.6, 0.8)},
        {"base_direction": (2.0, 0.0)},
        {"scale": float("inf")},
    ],
)
def test_a_linear_dimension_outside_the_rules_is_not_drawn(
    values: dict[str, Any],
) -> None:
    assert _picture(_linear(**values), LINEAR_RANGE) is None


def test_a_linear_dimension_needs_the_unit_scale_of_the_design() -> None:
    picture = build_dimension_picture(
        _linear(),
        master_per_uor=None,
        range_uor=LINEAR_RANGE,
        decode=lambda raw: raw.decode("ascii"),
    )
    assert picture is None


def test_texts_on_the_first_point_or_two_on_one_point_are_not_drawn() -> None:
    first = _linear(
        points=[_point(1200, 4800, offset=900.0, flags=0x0800), _point(4800, 4800)],
        strings=(b"A",),
    )
    assert _picture(first, LINEAR_RANGE) is None
    two = _linear(
        points=[_point(1200, 4800, offset=900.0), _point(4800, 4800, flags=0x0900)],
        strings=(b"A", b"B"),
    )
    assert _picture(two, LINEAR_RANGE) is None


def test_a_linear_dimension_may_miss_the_stored_range_by_its_text_estimate() -> None:
    # The extent of the text is an estimate: one and a half text heights (360).
    assert _picture(_linear(), (1200.0, 4800.0, 4800.0, 6400.0)) is not None
    assert _picture(_linear(), (1200.0, 4800.0, 4800.0, 6500.0)) is None
    assert _picture(_linear(), (700.0, 4800.0, 4800.0, 6120.0)) is None


def test_other_dimension_types_and_single_points_are_not_drawn() -> None:
    for dimension_type in (0, 3, 5, 6, 9, 52):
        definition = _definition(
            dimension_type, [_point(1200, 4800, offset=900.0), _point(4800, 4800)]
        )
        assert _picture(definition, LINEAR_RANGE) is None
    assert _picture(_definition(53, [_point(1200, 1200)]), LEADER_RANGE) is None


# ---------------------------------------------------------------------------
# V7 importer


def _v7_dimension(index: int, definition: Any, range_uor: Any) -> Any:
    low_x, low_y, high_x, high_y = range_uor
    return SimpleNamespace(
        kind="DIMENSION",
        record=SimpleNamespace(
            index=index, offset=index * 100, element_type=33, level=2, deleted=False
        ),
        level=2,
        style=SimpleNamespace(
            color_index=3,
            line_style=0,
            line_weight=2,
            rgb=(255, 0, 0),
            fill_color_index=None,
            fill_rgb=None,
        ),
        parent_index=None,
        association_ids=(),
        linkages=(),
        definition=definition,
        common_header=SimpleNamespace(
            range=SimpleNamespace(
                low_uor=(low_x, low_y, 0), high_uor=(high_x, high_y, 0)
            )
        ),
    )


class _V7Drawing:
    def __init__(self, *entities: Any) -> None:
        self.entities = entities
        self.all_entities = entities
        self.elements = entities
        self.unsupported_elements: tuple[Any, ...] = ()
        self.active_color_table_index = None
        self.design_settings = SimpleNamespace(
            master_unit_name="mm",
            sub_unit_name="um",
            uor_per_master=100,
            subunits_per_master=100,
            uor_per_subunit=1,
            scale=MASTER_PER_UOR,
            global_origin_master=(2.0, 3.0, 0.0),
        )
        self.raw_scan = SimpleNamespace(
            format=SimpleNamespace(kind="V7", dimension=2),
            records=tuple(range(len(entities))),
            termination="end_marker",
            trailing_bytes=0,
        )

    def children(self, entity: Any) -> tuple[Any, ...]:
        return ()


def test_v7_dimensions_become_ir_dimensions_with_a_block_for_their_picture() -> None:
    leader = _v7_dimension(1, _leader(), LEADER_RANGE)
    linear = _v7_dimension(2, _linear(), LINEAR_RANGE)
    # The picture of this one does not occupy its range: it stays skipped.
    off = _v7_dimension(3, _linear(), (1200.0, 4800.0, 4800.0, 9000.0))

    result = dgn_drawing_to_ir(_V7Drawing(leader, linear, off))
    document = result.document
    validate_ir(document)

    first, second = document["entities"]
    assert (first["kind"], first["dim_kind"]) == ("DIMENSION", "GENERIC")
    assert (second["kind"], second["dim_kind"]) == ("DIMENSION", "LINEAR")
    blocks = document["tables"]["blocks"]
    leader_block = blocks[first["definition"]["block"]]
    assert first["definition"]["block"].startswith("*DGN_D")
    assert leader_block["metadata"] == {"dgn": {"dimension_picture": True}}
    assert [member["kind"] for member in leader_block["entities"]] == [
        "LWPOLYLINE",
        "LWPOLYLINE",
    ]
    # Units of resolution times the unit scale, less the global origin.
    assert leader_block["entities"][0]["vertices"] == [
        [10.0, 9.0],
        [34.0, 27.0],
        [58.0, 27.0],
    ]
    assert first["definition"]["points"]["location"] == [10.0, 9.0]
    assert first["definition"]["text"] == ""

    definition = second["definition"]
    members = blocks[definition["block"]]["entities"]
    assert Counter(member["kind"] for member in members) == {
        "LINE": 3,
        "LWPOLYLINE": 2,
        "TEXT": 1,
    }
    assert definition["text"] == "36.00"
    assert definition["measurement"] == pytest.approx(36.0)
    assert definition["rotation"] == 0.0
    assert definition["points"]["p1"] == [10.0, 45.0]
    assert definition["points"]["p2"] == [46.0, 45.0]
    assert definition["points"]["location"] == pytest.approx([46.0, 54.0])
    assert definition["source_geometry"]["dimension_type"] == 1
    (text,) = [member for member in members if member["kind"] == "TEXT"]
    assert text["text"] == "36.00"
    assert text["insert"] == pytest.approx([28.0, 54.6])
    assert text["height"] == pytest.approx(2.4)
    assert text["width_factor"] == pytest.approx(200.0 / 240.0)
    assert (text["halign"], text["rotation"]) == ("center", 0.0)
    assert text["style"] == "DGN_FONT_1"
    assert "DGN_FONT_1" in document["tables"]["text_styles"]
    # The members share the layer of the dimension and have their own ids.
    ids = [member["id"] for block in blocks.values() for member in block["entities"]]
    assert len(set(ids)) == len(ids)
    assert {member["layer"] for member in members} == {second["layer"]}

    rebuilt = [d for d in result.diagnostics if d.code == "DGN_DIMENSION_REBUILT"]
    assert [(d.severity, d.action, d.source_kind, d.details) for d in rebuilt] == [
        ("warning", "approximated", "DIMENSION", {"count": 2})
    ]
    unsupported = [d for d in result.diagnostics if d.code == "DGN_UNSUPPORTED_ENTITY"]
    assert [(d.source_kind, d.details) for d in unsupported] == [
        ("DIMENSION", {"count": 1})
    ]
    assert result.statistics["skipped_entity_counts"] == {"DIMENSION": 1}
    assert result.statistics["approximated_entities"] == 2


def test_a_v7_design_without_a_unit_scale_draws_leaders_only() -> None:
    drawing = _V7Drawing(
        _v7_dimension(1, _leader(), LEADER_RANGE),
        _v7_dimension(2, _linear(), LINEAR_RANGE),
    )
    drawing.design_settings.scale = None
    drawing.design_settings.global_origin_master = None

    result = dgn_drawing_to_ir(drawing)

    (leader,) = result.document["entities"]
    block = result.document["tables"]["blocks"][leader["definition"]["block"]]
    # Coordinates stay units of resolution, as for the other elements.
    assert block["entities"][0]["vertices"][0] == [1200.0, 1200.0]
    assert result.statistics["skipped_entity_counts"] == {"DIMENSION": 1}


def test_a_dimension_whose_picture_would_hold_a_number_that_is_not_finite_is_left_out() -> (
    None
):
    drawing = _V7Drawing(_v7_dimension(1, _leader(), LEADER_RANGE))
    # A unit scale far outside any design: the placed coordinates overflow.
    drawing.design_settings.scale = 1e306

    result = dgn_drawing_to_ir(drawing)

    assert result.document["entities"] == []
    assert not any(
        name.startswith("*DGN_D")
        for name in result.document["tables"].get("blocks", {})
    )
    assert result.statistics["skipped_entity_counts"] == {"DIMENSION": 1}
    assert "DGN_DIMENSION_REBUILT" not in {d.code for d in result.diagnostics}


def test_a_number_that_is_not_finite_is_found_at_any_depth() -> None:
    assert _all_finite({"points": {"p1": [1.0, 2.0]}, "text": "nan", "count": 3})
    assert not _all_finite({"points": {"p1": [1.0, float("inf")]}})
    assert not _all_finite([{"width_factor": float("nan")}])
    assert not _all_finite({"measurement": float("-inf")})


# ---------------------------------------------------------------------------
# V8 importer


def _v8_element(
    kind: str,
    element_id: int,
    element_type: int,
    *,
    index: int,
    range_uor: Any = None,
    **data: Any,
) -> Any:
    values = {"kind": kind, "anchor": None, "vertices": (), "name": None}
    values.update(data)
    low_x, low_y, high_x, high_y = range_uor or (0.0, 0.0, 0.0, 0.0)
    return SimpleNamespace(
        index=index,
        raw=SimpleNamespace(
            element_type=element_type,
            role="graphical",
            stream_path="dgn^h/non-model",
            inflated_offset=element_id * 64,
            raw_bytes=b"",
        ),
        common=SimpleNamespace(
            level=2,
            element_id=element_id,
            model_id=1,
            graphic_group=0,
            properties=0,
            geometry_flags=0,
            line_style=1,
            line_weight=2,
            color_index=3,
            stored_dimension=2,
            dimension=2,
            range_uor=((low_x, low_y, 0.0), (high_x, high_y, 0.0)),
        ),
        data=SimpleNamespace(**values),
        parent_index=None,
        child_indices=(),
        linkages=(),
        auxiliary_records=(),
        kind=kind,
        level=2,
        is_invisible=False,
        is_deleted=False,
    )


class _V8Model:
    def __init__(self, *entities: Any) -> None:
        self.entities = entities
        self.all_entities = entities
        self.elements = entities
        self.unknown_elements: tuple[Any, ...] = ()
        self.metadata = SimpleNamespace(
            index=0,
            storage_path="dgn^h/non-model",
            storage_index=0,
            model_number=0,
            model_id=1,
            index_model_id=1,
            name="Default",
            description="",
            dimension=2,
            type_and_flags=0,
            model_flags=0,
            uor_per_master=100.0,
            scale=MASTER_PER_UOR,
            global_origin_uor=(200.0, 300.0, 0.0),
            master_unit="mm",
            sub_unit="um",
            linkages=(),
            raw_header=b"",
        )

    def children(self, element: Any) -> tuple[Any, ...]:
        return ()

    def is_effectively_invisible(self, element: Any) -> bool:
        return bool(element.is_invisible)


def test_v8_dimensions_are_drawn_and_a_multi_line_is_counted_under_its_own_name() -> (
    None
):
    linear = _v8_element(
        "DIMENSION", 10, 33, index=0, range_uor=LINEAR_RANGE, definition=_linear()
    )
    hidden = _v8_element(
        "DIMENSION", 11, 33, index=1, range_uor=LEADER_RANGE, definition=_leader()
    )
    hidden.is_invisible = True
    # Type 36 reports the kind DIMENSION and has no definition.
    multi_line = _v8_element("DIMENSION", 12, 36, index=2)
    # A dimension of a layout without a rule (an angle).
    angle = _v8_element(
        "DIMENSION",
        13,
        33,
        index=3,
        range_uor=LINEAR_RANGE,
        definition=_definition(5, list(_linear().points)),
    )

    result = dgn_v8_document_to_ir(
        SimpleNamespace(models=(_V8Model(linear, hidden, multi_line, angle),))
    )
    document = result.document
    validate_ir(document)

    (dimension,) = document["entities"]
    assert (dimension["kind"], dimension["dim_kind"]) == ("DIMENSION", "LINEAR")
    members = document["tables"]["blocks"][dimension["definition"]["block"]]["entities"]
    (text,) = [member for member in members if member["kind"] == "TEXT"]
    # (3000, 5760) units, 0.01 master units each, less the origin (2, 3).
    assert text["insert"] == pytest.approx([28.0, 54.6])
    assert dimension["definition"]["measurement"] == pytest.approx(36.0)

    assert result.statistics["skipped_entity_counts"] == {
        "DIMENSION": 1,
        "MULTILINE": 1,
    }
    assert result.statistics["hidden_elements"] == 1
    codes = Counter(d.code for d in result.diagnostics)
    assert codes["DGN_DIMENSION_REBUILT"] == 1
    assert codes["DGN_HIDDEN_ELEMENTS_SKIPPED"] == 1
    (rebuilt,) = [d for d in result.diagnostics if d.code == "DGN_DIMENSION_REBUILT"]
    assert rebuilt.details == {"count": 1}


# ---------------------------------------------------------------------------
# through ezdgn: made-up V7 records

UOR_PER_FOOT = 120
ORIGIN_UOR = (-249_879_416, -669_487_710)  # the global origin of the bundled seed
ONE = 2**31 - 1


def _offset_u32(value: int) -> bytes:
    raw = (value & 0xFFFF_FFFF) ^ 0x8000_0000
    return bytes(
        ((raw >> 16) & 0xFF, (raw >> 24) & 0xFF, raw & 0xFF, (raw >> 8) & 0xFF)
    )


def _v7_record(element_type: int, body: bytes, low: Any, high: Any) -> bytes:
    size = 36 + len(body)
    header = bytearray(36)
    header[0] = 1
    header[1] = element_type
    header[2:4] = (size // 2 - 2).to_bytes(2, "little")
    for offset, value in (
        (4, low[0]),
        (8, low[1]),
        (12, 0),
        (16, high[0]),
        (20, high[1]),
        (24, 0),
    ):
        header[offset : offset + 4] = _offset_u32(value)
    header[30:32] = ((size - 32) // 2).to_bytes(2, "little")
    header[32:34] = (0x0200).to_bytes(2, "little")
    header[35] = 3
    return bytes(header) + body


def _at(dx: int, dy: int) -> tuple[int, int]:
    return (ORIGIN_UOR[0] + dx, ORIGIN_UOR[1] + dy)


def _v7_dimension_record(
    dimension_type: int, points: Any, low: Any, high: Any
) -> bytes:
    body = bytearray(100)
    body[0:8] = bytes.fromhex("8040000000000000")  # scale 1.0 as VAX D
    body[10] = 6
    body[11] = dimension_type
    body[13] = len(points)
    body[20:24] = struct.pack("<i", int(TEXT_WIDTH))
    body[24:28] = struct.pack("<i", int(TEXT_HEIGHT))
    body[28] = 1
    body[32] = 0x82
    sizes = (
        WITNESS_OFFSET,
        WITNESS_EXTENSION,
        TEXT_LIFT,
        0,
        MINIMUM_LEADER,
        ARROW_WIDTH,
        ARROW_HEIGHT,
        0,
        0,
    )
    body[36:72] = struct.pack("<9i", *(int(size) for size in sizes))
    # A format whose measured value is written, with trailing zeros kept.
    body[72:74] = (0x0018).to_bytes(2, "little")
    body[74:76] = (0x0010).to_bytes(2, "little")
    body[76:78] = ((ARROW << 6) | (ARROW << 3)).to_bytes(2, "little")
    body[78:80] = (0x00C0).to_bytes(2, "little")
    body[84:100] = struct.pack("<4i", ONE, 0, 0, ONE)
    for (x, y), offset, flags in points:
        body += struct.pack("<4i", x, y, 0, offset)
        body += (0xFFFF).to_bytes(2, "little") + flags.to_bytes(2, "little")
    return _v7_record(33, bytes(body), low, high)


def _made_up_design() -> bytes:
    ezdgn = pytest.importorskip("ezdgn")
    if not hasattr(ezdgn, "DimensionDefinition"):
        pytest.skip("ezdgn 0.4 or later reads dimension elements")
    document = ezdgn.new()
    document.modelspace().add_line((0.0, 0.0), (50.0, 0.0), dgnattribs={"level": 1})
    data = document.to_bytes()
    leader = _v7_dimension_record(
        53,
        [
            (_at(1200, 1200), 0, 0x0080),
            (_at(3600, 3000), 0, 0x0080),
            (_at(6000, 3000), 0, 0x0080),
        ],
        _at(1200, 1200),
        _at(6000, 3000),
    )
    linear = _v7_dimension_record(
        1,
        [(_at(1200, 4800), 900, 0x00A0), (_at(4800, 4800), 0, 0x00A0)],
        _at(1200, 4800),
        _at(4800, 6120),
    )
    # The same dimension with a range it does not occupy.
    off = _v7_dimension_record(
        1,
        [(_at(1200, 7200), 900, 0x00A0), (_at(4800, 7200), 0, 0x00A0)],
        _at(1200, 7200),
        _at(4800, 12000),
    )
    return data[:-2] + leader + linear + off + b"\xff\xff"


def test_made_up_v7_dimension_records_are_read_and_drawn() -> None:
    import ezdgn

    result = dgn_drawing_to_ir(ezdgn.read(_made_up_design()))
    document = result.document
    validate_ir(document)

    assert [entity["kind"] for entity in document["entities"]] == [
        "LINE",
        "DIMENSION",
        "DIMENSION",
    ]
    _line, leader, linear = document["entities"]
    blocks = document["tables"]["blocks"]
    # The bundled seed has 120 units of resolution to its master unit.
    leader_line = blocks[leader["definition"]["block"]]["entities"][0]
    expected = [[10.0, 10.0], [30.0, 25.0], [50.0, 25.0]]
    assert len(leader_line["vertices"]) == len(expected)
    for vertex, want in zip(leader_line["vertices"], expected, strict=True):
        assert vertex == pytest.approx(want)
    members = blocks[linear["definition"]["block"]]["entities"]
    (text,) = [member for member in members if member["kind"] == "TEXT"]
    assert text["text"] == "30.00"
    assert text["insert"] == pytest.approx([25.0, 48.0])
    assert text["height"] == pytest.approx(2.0)
    assert linear["definition"]["measurement"] == pytest.approx(30.0)
    lines = [member for member in members if member["kind"] == "LINE"]
    assert lines[2]["p1"] == pytest.approx([10.0, 47.5])
    assert lines[2]["p2"] == pytest.approx([40.0, 47.5])

    assert result.statistics["skipped_entity_counts"] == {"DIMENSION": 1}
    (rebuilt,) = [d for d in result.diagnostics if d.code == "DGN_DIMENSION_REBUILT"]
    assert rebuilt.details == {"count": 2}


def test_the_made_up_design_converts_through_the_file_entry_point(
    tmp_path: Any,
) -> None:
    from cad2d_ir.importers import registry

    path = tmp_path / "made-up.dgn"
    path.write_bytes(_made_up_design())
    result = registry.import_file(path)
    kinds = Counter(entity["kind"] for entity in result.document["entities"])
    assert kinds == {"LINE": 1, "DIMENSION": 2}
    assert result.document["source"]["format"] == "dgn"
    codes = Counter(diagnostic.code for diagnostic in result.diagnostics)
    assert codes["DGN_DIMENSION_REBUILT"] == 1
