"""Multileaders (MULTILEADER) drawn as their leader lines, arrowheads and label.

The rows are made up: they have the form ``ezdwg`` gives a ``MULTILEADER`` in,
with round numbers.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from cad2d_ir.multileader import (
    MultiLeaderLookup,
    attach_multileader_attributes,
    dxf_multileader_row,
    estimated_text_width,
    explode_multileader,
)

BY_LAYER = 0xC0000000
BY_BLOCK = 0xC1000000
COMMON: dict[str, Any] = {
    "id": "M1",
    "layer": "NOTES",
    "linetype": "DASHED",
    "color": 3,
    "lineweight_mm": 0.5,
    "source": {"format": "dwg", "id": "0x7B8", "kind": "MULTILEADER"},
    "metadata": {"dwg": {"handle": "0x7B8"}},
}
BLOCKS = {0x50: "_Open30", 0x51: "_DotSmall", 0x52: "TICK", 0x60: "BALLOON"}
LOOKUP = MultiLeaderLookup(
    text_style=lambda handle: {0x11: "NOTES"}.get(handle),
    block_name=BLOCKS.get,
    linetype=lambda handle: {0x14: "BYBLOCK", 0x15: "CENTER"}.get(handle),
)


def _leader(
    tip: tuple[float, float] = (0.0, 0.0),
    last: tuple[float, float] = (30.0, 40.0),
    *,
    vector: tuple[float, float] = (1.0, 0.0),
    length: float = 8.0,
    attachment_direction: int | None = 0,
    extra_tips: tuple[tuple[float, float], ...] = (),
) -> dict[str, Any]:
    return {
        "has_last_point": True,
        "has_dogleg": True,
        "last_point": (*last, 0.0),
        "dogleg_vector": (*vector, 0.0),
        "index": 0,
        "dogleg_length": length,
        "attachment_direction": attachment_direction,
        "lines": [
            {"index": index, "points": [(*point, 0.0)]}
            for index, point in enumerate((tip, *extra_tips))
        ],
    }


def _text(
    text: str = "NOTE",
    location: tuple[float, float] = (40.0, 42.0),
    *,
    attachment: int = 1,
    direction: tuple[float, float] = (1.0, 0.0),
    width: float = 0.0,
    color: tuple[int, int] = (0, BY_LAYER),
    background_on: bool = False,
) -> dict[str, Any]:
    return {
        "text": text,
        "normal": (0.0, 0.0, 1.0),
        "style_handle": 0x11,
        "location": (*location, 0.0),
        "direction": (*direction, 0.0),
        "rotation": math.atan2(direction[1], direction[0]),
        "width": width,
        "color": color,
        "attachment": attachment,
        "drawing_direction": 5,
        "background_color": (0, BY_LAYER),
        "background_scale": 0.0,
        "background_on": background_on,
    }


def _row(
    *,
    leaders: list[dict[str, Any]] | None = None,
    text: dict[str, Any] | None = None,
    block: dict[str, Any] | None = None,
    content_type: int | None = None,
    left: int = 1,
    right: int = 1,
    **overrides: Any,
) -> dict[str, Any]:
    if content_type is None:
        content_type = 2 if text is not None else 1 if block is not None else 0
    row: dict[str, Any] = {
        "class_version": 2,
        "style_handle": 0xD8,
        "content_type": content_type,
        "override_flags": 0,
        "leader_line_type": 1,
        "leader_color": (0, BY_BLOCK),
        "leader_linetype_handle": 0x14,
        "leader_lineweight": -2,
        "landing_enabled": True,
        "dogleg_enabled": True,
        "dogleg_length": 8.0,
        "arrow_handle": 0,
        "arrow_size": 4.0,
        "text_style_handle": 0x11,
        "left_attachment": left,
        "right_attachment": right,
        "text_frame": False,
        "block_handle": 0,
        "block_connection": 0,
        "attributes": [],
        "context": {
            "scale": 1.0,
            "content_base": (38.0, 40.0, 0.0),
            "text_height": 4.0,
            "arrow_size": 4.0,
            "landing_gap": 2.0,
            "left_attachment": left,
            "right_attachment": right,
            "text_alignment": 0,
            "attachment_type": 0,
            "plane_origin": (0.0, 0.0, 0.0),
            "plane_x_axis": (1.0, 0.0, 0.0),
            "plane_y_axis": (0.0, 1.0, 0.0),
            "plane_normal_reversed": False,
            "leaders": [_leader()] if leaders is None else leaders,
            "text": text,
            "block": block,
        },
    }
    row.update(overrides)
    return row


def _explode(row: dict[str, Any], **keywords: Any):
    return explode_multileader(
        row,
        common=COMMON,
        lookup=keywords.pop("lookup", LOOKUP),
        metadata_key="dwg",
        **keywords,
    )


def _parts(parts) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for entity in parts.entities:
        result.setdefault(entity["metadata"]["dwg"]["multileader"]["part"], []).append(
            entity
        )
    return result


def test_text_multileader_is_its_line_arrowhead_landing_and_text() -> None:
    parts = _explode(_row(text=_text()))
    by_part = _parts(parts)

    assert sorted(by_part) == ["arrowhead", "landing", "leader_line", "text"]
    # The leader runs along (3, 4, 5): the arrowhead is 4 long and 4/3 wide,
    # and the line begins where the arrowhead ends.
    (arrow,) = by_part["arrowhead"]
    assert arrow["kind"] == "HATCH" and arrow["solid"] is True
    base_left, tip, base_right = arrow["loops"][0]["vertices"]
    assert tip == [0.0, 0.0]
    assert base_left == pytest.approx([2.4 - 0.8 * (2 / 3), 3.2 + 0.6 * (2 / 3)])
    assert base_right == pytest.approx([2.4 + 0.8 * (2 / 3), 3.2 - 0.6 * (2 / 3)])
    (line,) = by_part["leader_line"]
    assert line["kind"] == "LWPOLYLINE" and line["closed"] is False
    assert line["vertices"] == [pytest.approx([2.4, 3.2]), [30.0, 40.0]]
    (landing,) = by_part["landing"]
    assert (landing["kind"], landing["p1"], landing["p2"]) == (
        "LINE",
        [30.0, 40.0],
        [38.0, 40.0],
    )
    (text,) = by_part["text"]
    assert text["kind"] == "MTEXT"
    assert (text["insert"], text["height"], text["attach"]) == (
        [40.0, 42.0],
        4.0,
        "top_left",
    )
    assert (text["text"], text["style"], text["rotation"], text["width"]) == (
        "NOTE",
        "NOTES",
        0.0,
        0.0,
    )

    # Every part is the multileader: same source, an id of its own.
    assert {entity["source"]["id"] for entity in parts.entities} == {"0x7B8"}
    assert len({entity["id"] for entity in parts.entities}) == 4
    assert all(
        entity["metadata"]["dwg"]["handle"] == "0x7B8" for entity in parts.entities
    )
    assert (parts.unsupported, parts.estimated, parts.projected) == (None, 0, False)


def test_leader_parts_take_the_color_and_line_properties_of_the_leader() -> None:
    # BYBLOCK: what the multileader itself has.
    by_part = _parts(_explode(_row(text=_text())))
    line, arrow, text = (
        by_part["leader_line"][0],
        by_part["arrowhead"][0],
        by_part["text"][0],
    )
    assert (line["color"], line["linetype"], line["lineweight_mm"]) == (
        3,
        "DASHED",
        0.5,
    )
    assert arrow["color"] == 3
    # The text is BYLAYER: it has no color of its own.
    assert "color" not in text

    by_part = _parts(
        _explode(
            _row(
                text=_text(color=(0, 0xC2FF8000)),
                leader_color=(0, 0xC3000005),
                leader_linetype_handle=0x15,
                leader_lineweight=25,
            )
        )
    )
    line = by_part["leader_line"][0]
    assert (line["color"], line["linetype"], line["lineweight_mm"]) == (
        5,
        "CENTER",
        0.25,
    )
    assert by_part["text"][0]["color"] == "#FF8000"

    # R2000 stores a color index only: 0 is BYBLOCK, 256 BYLAYER.
    by_part = _parts(
        _explode(
            _row(text=_text(color=(256, 0)), leader_color=(1, 0), leader_lineweight=-1)
        )
    )
    line = by_part["leader_line"][0]
    assert line["color"] == 1 and "lineweight_mm" not in line
    assert "color" not in by_part["text"][0]


def test_without_a_landing_the_line_runs_to_where_the_landing_would_end() -> None:
    by_part = _parts(_explode(_row(text=_text(), dogleg_enabled=False)))

    assert "landing" not in by_part
    assert by_part["leader_line"][0]["vertices"][-1] == [38.0, 40.0]


def test_a_leader_that_meets_the_text_from_above_or_below_has_no_landing() -> None:
    by_part = _parts(
        _explode(_row(leaders=[_leader(attachment_direction=1)], text=_text()))
    )

    assert "landing" not in by_part
    assert by_part["leader_line"][0]["vertices"][-1] == [30.0, 40.0]


def test_every_leader_line_has_its_arrowhead_and_one_landing() -> None:
    row = _row(leaders=[_leader(extra_tips=((0.0, 80.0),))], text=_text())
    by_part = _parts(_explode(row))

    assert len(by_part["leader_line"]) == len(by_part["arrowhead"]) == 2
    assert len(by_part["landing"]) == 1
    assert [arrow["loops"][0]["vertices"][1] for arrow in by_part["arrowhead"]] == [
        [0.0, 0.0],
        [0.0, 80.0],
    ]


def test_a_short_leader_line_has_no_arrowhead() -> None:
    # 5 long with an arrowhead of 4: less than two arrow sizes.
    by_part = _parts(_explode(_row(leaders=[_leader(last=(3.0, 4.0))], text=_text())))

    assert "arrowhead" not in by_part
    assert by_part["leader_line"][0]["vertices"][0] == [0.0, 0.0]


def test_arrowhead_blocks_are_references_at_the_tip() -> None:
    by_part = _parts(_explode(_row(text=_text(), arrow_handle=0x50)))
    (arrow,) = by_part["arrowhead"]
    assert (arrow["kind"], arrow["block"], arrow["insert"], arrow["scale"]) == (
        "INSERT",
        "_Open30",
        [0.0, 0.0],
        4.0,
    )
    # The block points along +X from the line to the tip.
    assert arrow["rotation"] == pytest.approx(math.degrees(math.atan2(-4.0, -3.0)))
    # An arrowhead of AutoCAD begins one arrow size before the tip ...
    assert by_part["leader_line"][0]["vertices"][0] == pytest.approx([2.4, 3.2])

    # ... except the ones the line runs through, and a block of the drawing.
    for handle in (0x51, 0x52):
        by_part = _parts(_explode(_row(text=_text(), arrow_handle=handle)))
        assert by_part["arrowhead"][0]["block"] == BLOCKS[handle]
        assert by_part["leader_line"][0]["vertices"][0] == [0.0, 0.0]

    # A block the importer does not know: the leader has no arrowhead.
    parts = _explode(_row(text=_text(), arrow_handle=0x99))
    assert "arrowhead" not in _parts(parts) and parts.unresolved_arrow is True


def test_a_text_on_the_side_that_asks_for_it_is_underlined() -> None:
    # The leader comes from the left: the left attachment says how it meets
    # the text. 6 is "under the top line".
    parts = _explode(_row(text=_text("ABC"), left=6, right=1))
    (underline,) = _parts(parts)["underline"]
    width = estimated_text_width("ABC", 4.0)
    assert underline["p1"] == [38.0, 40.0]
    assert underline["p2"] == pytest.approx([38.0 + width + 2 * 2.0, 40.0])
    assert underline["metadata"]["dwg"]["multileader"] == {
        "part": "underline",
        "estimated": True,
    }
    assert parts.estimated == 1

    # The other side asks for it: no line.
    assert "underline" not in _parts(_explode(_row(text=_text("ABC"), left=1, right=6)))

    # A leader from the right, with the text to its left.
    row = _row(
        leaders=[_leader(tip=(100.0, 0.0), last=(70.0, 40.0), vector=(-1.0, 0.0))],
        text=_text("ABC", (60.0, 42.0), attachment=3),
        left=1,
        right=6,
    )
    (underline,) = _parts(_explode(row))["underline"]
    assert underline["p1"] == [62.0, 40.0]
    assert underline["p2"] == pytest.approx([62.0 - width - 4.0, 40.0])


def test_between_two_leaders_the_line_under_the_text_is_not_estimated() -> None:
    row = _row(
        leaders=[
            _leader(),
            _leader(tip=(120.0, 0.0), last=(90.0, 40.0), vector=(-1.0, 0.0)),
        ],
        text=_text("ABC"),
        left=6,
        right=6,
    )
    parts = _explode(row)

    (underline,) = _parts(parts)["underline"]
    assert (underline["p1"], underline["p2"]) == ([38.0, 40.0], [82.0, 40.0])
    assert parts.estimated == 0


def test_text_frame_is_the_estimated_box_of_the_text_with_the_gap_around() -> None:
    parts = _explode(_row(text=_text("ABC\\PDE"), text_frame=True))

    (frame,) = _parts(parts)["text_frame"]
    width = estimated_text_width("ABC", 4.0)
    height = 4.0 + 1.6 * 4.0
    assert frame["kind"] == "LWPOLYLINE" and frame["closed"] is True
    assert frame["vertices"] == [
        pytest.approx([38.0, 44.0]),
        pytest.approx([40.0 + width + 2.0, 44.0]),
        pytest.approx([40.0 + width + 2.0, 42.0 - height - 2.0]),
        pytest.approx([38.0, 42.0 - height - 2.0]),
    ]
    assert parts.estimated == 1


def test_text_of_a_turned_multileader_keeps_its_direction_and_side() -> None:
    direction = (0.0, 1.0)
    row = _row(
        leaders=[_leader(vector=direction)],
        text=_text("ABC", (28.0, 50.0), direction=direction, attachment=2),
        left=6,
    )
    by_part = _parts(_explode(row))

    assert by_part["text"][0]["rotation"] == pytest.approx(90.0)
    assert by_part["text"][0]["attach"] == "top_center"
    assert by_part["landing"][0]["p2"] == pytest.approx([30.0, 48.0])
    underline = by_part["underline"][0]
    assert underline["p1"] == pytest.approx([30.0, 48.0])
    assert underline["p2"][0] == pytest.approx(30.0) and underline["p2"][1] > 48.0


def test_dwg_form_keeps_the_stored_text_beside_the_plain_one() -> None:
    stored = "{\\fArial|b0|i0;TOP}\\PBOTTOM"
    (text,) = _parts(_explode(_row(text=_text(stored)), plain_text=True))["text"]
    assert text["text"] == "TOP\nBOTTOM"
    assert text["metadata"]["dwg"]["raw_text"] == stored

    (text,) = _parts(_explode(_row(text=_text(stored))))["text"]
    assert text["text"] == stored
    assert "raw_text" not in text["metadata"]["dwg"]


def test_what_is_not_drawn_is_told() -> None:
    parts = _explode(_row(text=_text(background_on=True)))
    assert parts.background_mask is True and parts.entities

    spline = _row(text=_text(), leader_line_type=2)
    spline["context"]["leaders"][0]["lines"][0]["points"].append((10.0, 30.0, 0.0))
    parts = _explode(spline)
    (line,) = _parts(parts)["leader_line"]
    assert parts.spline is True
    assert line["approximation"]["source_kind"] == "MULTILEADER_SPLINE"

    # A leader without lines: the label alone.
    by_part = _parts(_explode(_row(text=_text(), leader_line_type=0)))
    assert sorted(by_part) == ["text"]

    # A point off the XY plane is projected.
    lifted = _row(text=_text())
    lifted["context"]["leaders"][0]["last_point"] = (30.0, 40.0, 5.0)
    assert _explode(lifted).projected is True


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"content_type": 3}, "tolerance label"),
        ({"arrow_handle": 0, "bad": "last"}, "numbers that are not finite"),
        ({"bad": "height"}, "numbers that are not finite"),
        ({"zero_height": True}, "text label without a height"),
    ],
)
def test_a_multileader_that_cannot_be_drawn_gives_no_entity(
    change: dict[str, Any], reason: str
) -> None:
    row = _row(text=_text())
    if change.get("bad") == "last":
        row["context"]["leaders"][0]["last_point"] = (math.nan, 40.0, 0.0)
    elif change.get("bad") == "height":
        row["context"]["text_height"] = math.inf
    elif change.get("zero_height"):
        row["context"]["text_height"] = 0.0
    else:
        row.update(change)

    parts = _explode(row)

    assert parts.entities == [] and parts.label is None
    assert parts.unsupported == reason


def test_finite_numbers_whose_product_is_not_finite_give_no_entity() -> None:
    # The frame is as wide as the estimate of the text: a height near the
    # largest float makes that product infinite.
    row = _row(text=_text("A LONG NOTE"), text_frame=True)
    row["context"]["text_height"] = 1e308

    parts = _explode(row)

    assert parts.entities == [] and parts.label is None
    assert parts.unsupported == "numbers that are not finite"


def test_a_row_that_lacks_a_field_is_an_error() -> None:
    row = _row(text=_text())
    del row["context"]["leaders"][0]["last_point"]
    with pytest.raises(KeyError):
        _explode(row)


def _block(**overrides: Any) -> dict[str, Any]:
    block = {
        "block_handle": 0x60,
        "normal": (0.0, 0.0, 1.0),
        "location": (50.0, 40.0, 0.0),
        "scale": (2.0, 2.0, 2.0),
        "rotation": math.pi / 2,
        "color": (0, BY_BLOCK),
        "matrix": [],
    }
    block.update(overrides)
    return block


def test_block_label_is_a_reference_with_the_texts_of_its_attributes() -> None:
    row = _row(
        block=_block(),
        attributes=[
            {"definition_handle": 0x70, "index": 0, "width": 0.0, "text": "12"},
            {"definition_handle": 0x71, "index": 1, "width": 0.0, "text": "lost"},
        ],
    )
    parts = _explode(row)

    label = _parts(parts)["block"][0]
    assert parts.label is label
    assert (label["kind"], label["block"], label["insert"]) == (
        "INSERT",
        "BALLOON",
        [50.0, 40.0],
    )
    assert label["rotation"] == pytest.approx(90.0) and label["scale"] == 2.0
    assert label["color"] == 3
    assert [value["text"] for value in parts.attributes] == ["12", "lost"]

    definitions = {
        0x70: {
            "tag": "NUMBER",
            "insert": [1.0, 0.5],
            "height": 2.5,
            "rotation": 0.0,
            "text": "0",
            "halign": "center",
            "valign": "middle",
            "style": "NOTES",
        }
    }
    attached = attach_multileader_attributes(label, parts.attributes, definitions.get)

    assert attached == 1
    (text,) = label["attribute_texts"]
    # The definition is at (1, 0.5) in the block: twice as large, turned by
    # 90 degrees, at (50, 40).
    assert text["insert"] == pytest.approx([50.0 - 1.0, 40.0 + 2.0])
    assert (text["tag"], text["text"], text["height"]) == ("NUMBER", "12", 5.0)
    assert text["rotation"] == pytest.approx(90.0)
    assert (text["halign"], text["valign"], text["style"]) == (
        "center",
        "middle",
        "NOTES",
    )
    assert label["attributes"] == {"NUMBER": "12"}


def test_block_label_without_a_known_block_is_not_drawn() -> None:
    parts = _explode(_row(block=_block(block_handle=0x99)))

    assert parts.entities == []
    assert parts.unsupported == "block label without a known block"


def test_estimated_text_width_tells_wide_characters_from_narrow_ones() -> None:
    assert estimated_text_width("", 4.0) == 0.0
    assert estimated_text_width("AB", 2.0) == pytest.approx(2 * 0.85 * 2.0)
    assert estimated_text_width("図面", 2.0) > estimated_text_width("AB", 2.0)
    assert estimated_text_width("12", 2.0) < estimated_text_width("AB", 2.0)


# -- DXF ----------------------------------------------------------------------


def _dxf_record(
    *,
    attachment_direction: int | None = 0,
    with_block: bool = False,
) -> list[tuple[int, str]]:
    """A MULTILEADER record as the pairs of a DXF file, with made-up values."""
    pairs: list[tuple[int, str]] = [
        (5, "7B8"),
        (330, "1F"),
        (100, "AcDbEntity"),
        (8, "NOTES"),
        (100, "AcDbMLeader"),
        (270, "2"),
        (300, "CONTEXT_DATA{"),
        (40, "1.0"),
        (10, "38.0"),
        (20, "40.0"),
        (30, "0.0"),
        (41, "4.0"),
        (140, "4.0"),
        (145, "2.0"),
        (174, "6"),
        (175, "1"),
        (176, "0"),
        (177, "0"),
    ]
    if with_block:
        pairs += [
            (290, "0"),
            (296, "1"),
            (341, "60"),
            (14, "0.0"),
            (24, "0.0"),
            (34, "1.0"),
            (15, "50.0"),
            (25, "40.0"),
            (35, "0.0"),
            (16, "2.0"),
            (26, "2.0"),
            (36, "2.0"),
            (46, str(math.pi / 2)),
            (93, "-1056964608"),
            *((47, "0.0") for _ in range(16)),
        ]
    else:
        pairs += [
            (290, "1"),
            (304, "ABC"),
            (11, "0.0"),
            (21, "0.0"),
            (31, "1.0"),
            (340, "11"),
            (12, "40.0"),
            (22, "42.0"),
            (32, "0.0"),
            (13, "1.0"),
            (23, "0.0"),
            (33, "0.0"),
            (42, "0.0"),
            (43, "0.0"),
            (44, "0.0"),
            (45, "1.0"),
            (170, "1"),
            (90, "-1073741824"),
            (171, "1"),
            (172, "5"),
            (91, "-1073741824"),
            (141, "0.0"),
            (92, "0"),
            (291, "1"),
            (292, "0"),
            (296, "0"),
        ]
    pairs += [
        (110, "0.0"),
        (120, "0.0"),
        (130, "0.0"),
        (111, "1.0"),
        (121, "0.0"),
        (131, "0.0"),
        (112, "0.0"),
        (122, "1.0"),
        (132, "0.0"),
        (297, "0"),
        (302, "LEADER{"),
        (290, "1"),
        (291, "1"),
        (10, "30.0"),
        (20, "40.0"),
        (30, "0.0"),
        (11, "1.0"),
        (21, "0.0"),
        (31, "0.0"),
        (90, "0"),
        (40, "8.0"),
        (304, "LEADER_LINE{"),
        (10, "0.0"),
        (20, "0.0"),
        (30, "0.0"),
        (10, "10.0"),
        (20, "30.0"),
        (30, "0.0"),
        (91, "0"),
        (305, "}"),
        (304, "LEADER_LINE{"),
        (10, "0.0"),
        (20, "80.0"),
        (30, "0.0"),
        (91, "1"),
        (305, "}"),
    ]
    if attachment_direction is not None:
        pairs.append((271, str(attachment_direction)))
    pairs += [
        (303, "}"),
        (272, "9"),
        (273, "9"),
        (301, "}"),
        (340, "D8"),
        (90, "279552"),
        (170, "1"),
        (91, "-1023410171"),
        (341, "15"),
        (171, "25"),
        (290, "1"),
        (291, "1"),
        (41, "8.0"),
        (342, "50"),
        (42, "4.0"),
        (172, "1" if with_block else "2"),
        (343, "11"),
        (173, "6"),
        (95, "1"),
        (174, "1"),
        (175, "0"),
        (92, "-1056964608"),
        (292, "1"),
        (93, "-1056964608"),
        (10, "1.0"),
        (20, "1.0"),
        (30, "1.0"),
        (43, "0.0"),
        (176, "0"),
        (293, "0"),
    ]
    if with_block:
        pairs += [
            (344, "60"),
            (330, "70"),
            (177, "0"),
            (44, "0.0"),
            (302, "12"),
            (330, "71"),
            (177, "1"),
            (44, "1.5"),
            (302, "B"),
        ]
    pairs += [(294, "0"), (178, "0"), (179, "1"), (45, "1.0"), (271, "0")]
    return pairs


def test_dxf_record_reads_into_the_form_of_ezdwg() -> None:
    row = dxf_multileader_row(_dxf_record())

    assert (row["class_version"], row["style_handle"], row["content_type"]) == (
        2,
        0xD8,
        2,
    )
    assert (row["leader_line_type"], row["leader_color"]) == (1, (0, 0xC3000005))
    assert (row["leader_linetype_handle"], row["leader_lineweight"]) == (0x15, 25)
    assert (row["landing_enabled"], row["dogleg_enabled"], row["dogleg_length"]) == (
        True,
        True,
        8.0,
    )
    assert (row["arrow_handle"], row["arrow_size"], row["text_frame"]) == (
        0x50,
        4.0,
        True,
    )
    assert (row["left_attachment"], row["right_attachment"]) == (6, 1)
    assert row["attributes"] == []

    context = row["context"]
    assert (context["scale"], context["content_base"]) == (1.0, (38.0, 40.0, 0.0))
    assert (context["text_height"], context["arrow_size"], context["landing_gap"]) == (
        4.0,
        4.0,
        2.0,
    )
    assert (context["left_attachment"], context["right_attachment"]) == (6, 1)
    assert context["plane_x_axis"] == (1.0, 0.0, 0.0)
    assert context["block"] is None
    text = context["text"]
    assert (text["text"], text["style_handle"], text["location"]) == (
        "ABC",
        0x11,
        (40.0, 42.0, 0.0),
    )
    assert (text["direction"], text["attachment"], text["background_on"]) == (
        (1.0, 0.0, 0.0),
        1,
        True,
    )
    assert text["color"] == (0, BY_LAYER)

    (leader,) = context["leaders"]
    assert (leader["has_last_point"], leader["has_dogleg"]) == (True, True)
    assert (leader["last_point"], leader["dogleg_vector"], leader["dogleg_length"]) == (
        (30.0, 40.0, 0.0),
        (1.0, 0.0, 0.0),
        8.0,
    )
    assert leader["attachment_direction"] == 0
    assert leader["lines"] == [
        {"index": 0, "points": [(0.0, 0.0, 0.0), (10.0, 30.0, 0.0)]},
        {"index": 1, "points": [(0.0, 80.0, 0.0)]},
    ]


def test_dxf_record_of_an_older_version_has_no_attachment_direction() -> None:
    row = dxf_multileader_row(_dxf_record(attachment_direction=None))

    assert row["context"]["leaders"][0]["attachment_direction"] is None


def test_dxf_record_with_a_block_label_and_its_attribute_values() -> None:
    row = dxf_multileader_row(_dxf_record(with_block=True))

    assert (row["content_type"], row["block_handle"]) == (1, 0x60)
    assert row["attributes"] == [
        {"definition_handle": 0x70, "index": 0, "width": 0.0, "text": "12"},
        {"definition_handle": 0x71, "index": 1, "width": 1.5, "text": "B"},
    ]
    block = row["context"]["block"]
    assert row["context"]["text"] is None
    assert (block["block_handle"], block["location"], block["scale"]) == (
        0x60,
        (50.0, 40.0, 0.0),
        (2.0, 2.0, 2.0),
    )
    assert block["rotation"] == pytest.approx(math.pi / 2)
    assert (block["color"], len(block["matrix"])) == ((0, BY_BLOCK), 16)


@pytest.mark.parametrize("cut", ["context", "leader", "line"])
def test_dxf_record_with_an_unclosed_group_is_an_error(cut: str) -> None:
    pairs = _dxf_record()
    if cut == "context":
        pairs = [pair for pair in pairs if pair[0] != 300]
    elif cut == "leader":
        pairs = [pair for pair in pairs if pair != (303, "}")]
    else:
        pairs = [pair for pair in pairs if pair != (305, "}")]

    with pytest.raises(ValueError):
        dxf_multileader_row(pairs)


# -- the DXF reader -----------------------------------------------------------

_DXF_TABLES: list[tuple[int, Any]] = [
    (0, "TABLE"),
    (2, "LTYPE"),
    (0, "LTYPE"),
    (5, "15"),
    (2, "CENTER"),
    (70, 0),
    (3, "Center"),
    (72, 65),
    (73, 0),
    (40, 0.0),
    (0, "ENDTAB"),
    (0, "TABLE"),
    (2, "STYLE"),
    (0, "STYLE"),
    (5, "11"),
    (2, "NOTES"),
    (70, 0),
    (40, 0),
    (41, 1.0),
    (3, "txt"),
    (0, "ENDTAB"),
    (0, "TABLE"),
    (2, "BLOCK_RECORD"),
    (0, "BLOCK_RECORD"),
    (5, "50"),
    (2, "_Open30"),
    (0, "BLOCK_RECORD"),
    (5, "60"),
    (2, "BALLOON"),
    (0, "ENDTAB"),
]
_DXF_BLOCKS: list[tuple[int, Any]] = [
    (0, "BLOCK"),
    (8, "0"),
    (2, "_Open30"),
    (70, 0),
    (10, 0),
    (20, 0),
    (30, 0),
    (0, "LINE"),
    (5, "B1"),
    (8, "0"),
    (10, -1),
    (20, 0.3),
    (11, 0),
    (21, 0),
    (0, "ENDBLK"),
    (8, "0"),
    # The base point is not the origin.
    (0, "BLOCK"),
    (8, "0"),
    (2, "BALLOON"),
    (70, 2),
    (10, 1),
    (20, 1),
    (30, 0),
    (0, "CIRCLE"),
    (5, "B2"),
    (8, "0"),
    (10, 1),
    (20, 1),
    (40, 2),
    (0, "ATTDEF"),
    (5, "70"),
    (100, "AcDbEntity"),
    (8, "0"),
    (100, "AcDbText"),
    (10, 2),
    (20, 1.5),
    (30, 0),
    (40, 2.5),
    (1, "0"),
    (100, "AcDbAttributeDefinition"),
    (3, "Number"),
    (2, "NUMBER"),
    (70, 0),
    (0, "ENDBLK"),
    (8, "0"),
]


def _dxf_text(
    records: list[list[tuple[int, Any]]],
    *,
    tables: list[tuple[int, Any]] | None = None,
    blocks: list[tuple[int, Any]] | None = None,
) -> str:
    pairs: list[tuple[int, Any]] = [
        (0, "SECTION"),
        (2, "TABLES"),
        *(_DXF_TABLES if tables is None else tables),
        (0, "ENDSEC"),
        (0, "SECTION"),
        (2, "BLOCKS"),
        *(_DXF_BLOCKS if blocks is None else blocks),
        (0, "ENDSEC"),
        (0, "SECTION"),
        (2, "ENTITIES"),
    ]
    for record in records:
        pairs += record
    pairs += [(0, "ENDSEC"), (0, "EOF")]
    return "\n".join(f"{code}\n{value}" for code, value in pairs) + "\n"


def _read_dxf(text: str):
    from cad2d_ir.codecs.dxf import dxf_to_ir
    from cad2d_ir.schema import validate_ir

    diagnostics: list[Any] = []
    warnings: list[str] = []
    document = dxf_to_ir(text, diagnostics=diagnostics, warnings=warnings)
    validate_ir(document, strict_jsonschema=True)
    return document, diagnostics, warnings


def _dxf_parts(document: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for entity in document["entities"]:
        part = entity["metadata"]["dxf"]["multileader"]["part"]
        result.setdefault(part, []).append(entity)
    return result


def test_dxf_multileader_is_drawn_as_its_parts() -> None:
    document, diagnostics, warnings = _read_dxf(
        _dxf_text([[(0, "MULTILEADER"), *_dxf_record()]])
    )

    by_part = _dxf_parts(document)
    assert {part: len(entities) for part, entities in by_part.items()} == {
        "arrowhead": 2,
        "leader_line": 2,
        "landing": 1,
        "underline": 1,
        "text": 1,
        "text_frame": 1,
    }
    for entity in document["entities"]:
        assert entity["source"] == {"format": "dxf", "id": "7B8", "kind": "MULTILEADER"}
        assert entity["layer"] == "NOTES"
    assert len({entity["id"] for entity in document["entities"]}) == 8
    # What the record names by handle: the arrowhead block, the linetype of the
    # leader and the style of the text.
    assert [arrow["block"] for arrow in by_part["arrowhead"]] == ["_Open30", "_Open30"]
    first = by_part["leader_line"][0]
    assert (first["color"], first["linetype"], first["lineweight_mm"]) == (
        5,
        "CENTER",
        0.25,
    )
    assert first["vertices"][1:] == [[10.0, 30.0], [30.0, 40.0]]
    (text,) = by_part["text"]
    assert (text["kind"], text["text"], text["style"]) == ("MTEXT", "ABC", "NOTES")
    assert (text["insert"], text["height"]) == ([40.0, 42.0], 4.0)

    (drawn,) = [d for d in diagnostics if d.code == "DXF_MULTILEADER_AS_LINES"]
    assert (drawn.severity, drawn.action, drawn.source_kind) == (
        "info",
        "exploded",
        "MULTILEADER",
    )
    assert drawn.details == {"count": 1, "background_masks": 1, "estimated_extents": 2}
    assert not [d for d in diagnostics if d.code == "DXF_UNSUPPORTED_ENTITY"]
    assert warnings == []


def test_dxf_block_label_shows_the_attribute_values_where_the_block_defines_them() -> (
    None
):
    document, diagnostics, _warnings = _read_dxf(
        _dxf_text([[(0, "MLEADER"), *_dxf_record(with_block=True)]])
    )

    (label,) = _dxf_parts(document)["block"]
    assert (label["kind"], label["block"], label["insert"]) == (
        "INSERT",
        "BALLOON",
        [50.0, 40.0],
    )
    assert label["source"]["kind"] == "MULTILEADER"
    (value,) = label["attribute_texts"]
    # The definition is at (2, 1.5) in a block whose base point is (1, 1): the
    # reference is twice as large and turned by 90 degrees.
    assert value["insert"] == pytest.approx([50.0 - 1.0, 40.0 + 2.0])
    assert (value["tag"], value["text"], value["height"]) == ("NUMBER", "12", 5.0)
    assert label["attributes"] == {"NUMBER": "12"}
    (drawn,) = [d for d in diagnostics if d.code == "DXF_MULTILEADER_AS_LINES"]
    # The second value names a definition the block does not have.
    assert drawn.details == {"count": 1, "attributes_without_definition": 1}


def test_dxf_multileader_does_not_refer_to_a_block_the_file_lacks() -> None:
    no_blocks: list[tuple[int, Any]] = []
    document, diagnostics, _warnings = _read_dxf(
        _dxf_text(
            [
                [(0, "MULTILEADER"), *_dxf_record()],
                [(0, "MULTILEADER"), (5, "7B9"), *_dxf_record(with_block=True)[1:]],
            ],
            blocks=no_blocks,
        )
    )

    by_part = _dxf_parts(document)
    # The first one is drawn without its arrowheads.
    assert "arrowhead" not in by_part and "block" not in by_part
    assert {entity["source"]["id"] for entity in document["entities"]} == {"7B8"}
    (drawn,) = [d for d in diagnostics if d.code == "DXF_MULTILEADER_AS_LINES"]
    assert drawn.details["count"] == 1 and drawn.details["unknown_arrowheads"] == 1
    # The second one has a label that cannot be drawn: it is left out.
    (skipped,) = [d for d in diagnostics if d.code == "DXF_UNSUPPORTED_ENTITY"]
    assert (skipped.source_kind, skipped.details, skipped.action) == (
        "MULTILEADER",
        {"count": 1},
        "skipped",
    )


def test_dxf_multileader_with_a_broken_record_is_a_failed_entity() -> None:
    record = [pair for pair in _dxf_record() if pair != (303, "}")]
    document, diagnostics, _warnings = _read_dxf(
        _dxf_text([[(0, "MULTILEADER"), *record]])
    )

    assert document["entities"] == []
    (failed,) = [d for d in diagnostics if d.code == "DXF_ENTITY_CONVERSION_FAILED"]
    assert (failed.source_id, failed.source_kind, failed.action) == (
        "7B8",
        "MULTILEADER",
        "skipped",
    )
    assert not [d for d in diagnostics if d.code == "DXF_UNSUPPORTED_ENTITY"]


# -- the DWG importer ---------------------------------------------------------


class _DwgEntity:
    def __init__(self, dxftype: str, handle: int, dxf: dict[str, Any]) -> None:
        self.dxftype = dxftype
        self.handle = handle
        self.dxf = dxf


class _DwgQuery:
    def __init__(self, entities: list[_DwgEntity]) -> None:
        self._entities = entities

    def query(self) -> list[_DwgEntity]:
        return self._entities


class _DwgDocument:
    version = "AC1032"

    def __init__(
        self,
        entities: list[_DwgEntity],
        placements: dict[int, tuple[int, int | None]] | None = None,
    ) -> None:
        self._entities = entities
        self._placements = placements or {}

    def entities(self) -> _DwgQuery:
        return _DwgQuery(self._entities)

    def entity_placement(self, handle: int) -> tuple[int, int | None] | None:
        return self._placements.get(handle, (2, None))


def _dwg_common(**overrides: Any) -> dict[str, Any]:
    return {
        "layer_handle": 0x10,
        "owner_handle": None,
        "resolved_color_index": 3,
        "resolved_true_color": None,
        **overrides,
    }


def _dwg_multileader(handle: int, row: dict[str, Any]) -> _DwgEntity:
    return _DwgEntity("MULTILEADER", handle, {**row, **_dwg_common()})


def _dwg_line(handle: int, **common: Any) -> _DwgEntity:
    return _DwgEntity(
        "LINE",
        handle,
        {"start": (0.0, 0.0, 0.0), "end": (1.0, 0.0, 0.0), **_dwg_common(**common)},
    )


def _convert_dwg(document: _DwgDocument, **keywords: Any):
    from cad2d_ir.importers.dwg import dwg_document_to_ir
    from cad2d_ir.schema import validate_ir

    result = dwg_document_to_ir(
        document,
        layer_names_by_handle={0x10: "NOTES"},
        block_names_by_handle={
            0x50: "_Open30",
            0x60: "BALLOON",
            **keywords.pop("blocks", {}),
        },
        linetypes_by_handle={0x15: ("CENTER", "Center", [12.0, -3.0, 3.0, -3.0])},
        text_styles_by_handle={0x11: ("NOTES", {"font": "txt.shx"})},
        **keywords,
    )
    validate_ir(result.document, strict_jsonschema=True)
    return result


def _codes(result, code: str) -> list[Any]:
    return [diagnostic for diagnostic in result.diagnostics if diagnostic.code == code]


def test_dwg_multileader_is_drawn_as_its_parts() -> None:
    stored = "{\\fArial|b0|i0;TOP}\\PBOTTOM"
    document = _DwgDocument(
        [
            _dwg_line(1),
            # The definition of the arrowhead block.
            _dwg_line(2, owner_handle=0x50),
            _dwg_multileader(
                0x7B8,
                _row(
                    text=_text(stored, background_on=True),
                    arrow_handle=0x50,
                    leader_linetype_handle=0x15,
                    leader_lineweight=25,
                    left=6,
                ),
            ),
            _dwg_multileader(0x7B9, _row(text=_text("B"))),
        ],
        placements={2: (0, 0x50)},
    )

    result = _convert_dwg(document)

    parts = [
        e for e in result.document["entities"] if e["source"]["kind"] == "MULTILEADER"
    ]
    first = [e for e in parts if e["source"]["id"] == "0x7B8"]
    assert [e["metadata"]["dwg"]["multileader"]["part"] for e in first] == [
        "arrowhead",
        "leader_line",
        "landing",
        "underline",
        "text",
    ]
    arrow, line, _landing, underline, text = first
    assert (arrow["kind"], arrow["block"]) == ("INSERT", "_Open30")
    # The block of the arrowhead stays a block of the drawing.
    assert "_Open30" in result.document["tables"]["blocks"]
    assert (line["layer"], line["color"], line["linetype"], line["lineweight_mm"]) == (
        "NOTES",
        3,
        "CENTER",
        0.25,
    )
    assert underline["metadata"]["dwg"]["multileader"]["estimated"] is True
    # A text of the IR is plain; what the file stores is kept beside it.
    assert (text["kind"], text["text"], text["style"]) == (
        "MTEXT",
        "TOP\nBOTTOM",
        "NOTES",
    )
    assert text["metadata"]["dwg"]["raw_text"] == stored
    assert len({entity["id"] for entity in result.document["entities"]}) == len(
        result.document["entities"]
    )

    (drawn,) = _codes(result, "DWG_MULTILEADER_AS_LINES")
    assert (drawn.severity, drawn.action, drawn.source_kind, drawn.source_id) == (
        "info",
        "exploded",
        "MULTILEADER",
        None,
    )
    assert drawn.details == {"count": 2, "background_masks": 1, "estimated_extents": 1}
    assert result.statistics["exploded_multileaders"] == 2
    assert result.statistics["skipped_entity_counts"] == {}
    assert not _codes(result, "DWG_UNSUPPORTED_ENTITY")


def test_dwg_block_label_shows_the_attribute_values_where_the_block_defines_them() -> (
    None
):
    definition = _DwgEntity(
        "ATTDEF",
        0x70,
        {
            "tag": "NUMBER",
            "text": "0",
            "prompt": "Number",
            "insert": (1.0, 0.5, 0.0),
            "height": 2.5,
            "rotation": 0.0,
            **_dwg_common(owner_handle=0x60),
        },
    )
    document = _DwgDocument(
        [
            definition,
            _dwg_multileader(
                0x7B8,
                _row(
                    block=_block(),
                    attributes=[
                        {
                            "definition_handle": 0x70,
                            "index": 0,
                            "width": 0.0,
                            "text": "12",
                        }
                    ],
                ),
            ),
        ],
        placements={0x70: (0, 0x60)},
    )

    result = _convert_dwg(document)

    (label,) = [
        e
        for e in result.document["entities"]
        if e["metadata"]["dwg"]["multileader"]["part"] == "block"
    ]
    assert (label["block"], label["insert"]) == ("BALLOON", [50.0, 40.0])
    (value,) = label["attribute_texts"]
    assert value["insert"] == pytest.approx([49.0, 42.0])
    assert (value["tag"], value["text"], value["height"]) == ("NUMBER", "12", 5.0)
    assert "BALLOON" in result.document["tables"]["blocks"]


def test_dwg_multileader_that_cannot_be_drawn_is_counted_apart_from_a_failed_one() -> (
    None
):
    from cad2d_ir.importers import ImportOptions
    from cad2d_ir.importers.base import ImporterError

    broken = _row(text=_text())
    del broken["context"]["leaders"][0]["last_point"]
    document = _DwgDocument(
        [
            _dwg_line(1),
            _dwg_multileader(0x7B8, _row(text=_text())),
            # A tolerance label: read, and not drawn.
            _dwg_multileader(0x7B9, _row(content_type=3)),
            _dwg_multileader(0x7BA, _row(content_type=3)),
            # A row without a field it needs.
            _dwg_multileader(0x7BB, broken),
        ]
    )

    # A malformed entity stops a strict conversion, as one of any other kind.
    with pytest.raises(ImporterError, match="MULTILEADER at 0x7BB"):
        _convert_dwg(document)
    result = _convert_dwg(document, options=ImportOptions(strict=False))

    assert {
        e["source"]["id"]
        for e in result.document["entities"]
        if e["source"]["kind"] == "MULTILEADER"
    } == {"0x7B8"}
    (failed,) = _codes(result, "DWG_ENTITY_CONVERSION_FAILED")
    assert (failed.source_id, failed.source_kind) == ("0x7BB", "MULTILEADER")
    # The summary counts the two that have no diagnostic of their own.
    (unsupported,) = _codes(result, "DWG_UNSUPPORTED_ENTITY")
    assert (unsupported.source_kind, unsupported.details, unsupported.action) == (
        "MULTILEADER",
        {"count": 2},
        "skipped",
    )
    assert result.statistics["skipped_entity_counts"] == {"MULTILEADER": 3}
    assert _codes(result, "DWG_MULTILEADER_AS_LINES")[0].details == {"count": 1}


def test_dwg_entities_the_reader_does_not_hand_over_are_counted() -> None:
    document = _DwgDocument(
        [
            _dwg_line(1),
            _dwg_line(2),
            _DwgEntity("WIPEOUT", 3, _dwg_common()),
            _DwgEntity(
                "DIMENSION",
                4,
                {
                    "dimtype": "ALIGNED",
                    "defpoint": (0.0, 0.0, 0.0),
                    "defpoint2": (0.0, 0.0, 0.0),
                    "defpoint3": (10.0, 0.0, 0.0),
                    "text_midpoint": (5.0, 1.0, 0.0),
                    "text": "10",
                    "actual_measurement": 10.0,
                    **_dwg_common(),
                },
            ),
        ]
    )

    result = _convert_dwg(
        document,
        entity_type_counts={
            # Two of the five lines of the file are not among the entities.
            "LINE": 5,
            "WIPEOUT": 1,
            # The file has one object type for each kind of dimension.
            "DIM_ALIGNED": 1,
            "DIM_LINEAR": 2,
            # Types the reader does not hand over at all.
            "ACAD_TABLE": 4,
            "aec.wall<1>": 7,
            # They belong to another entity.
            "BLOCK": 3,
            "ENDBLK": 3,
            "VERTEX_2D": 40,
            "SEQEND": 5,
            # It puts nothing on a drawing.
            "LIGHT": 2,
        },
    )

    assert sorted(
        (d.source_kind, d.details["count"])
        for d in _codes(result, "DWG_UNSUPPORTED_ENTITY")
    ) == [("ACAD_TABLE", 4), ("AEC_WALL_1_", 7), ("WIPEOUT", 1)]
    not_read = _codes(result, "DWG_ENTITY_NOT_READ")
    assert sorted((d.source_kind, d.details["count"]) for d in not_read) == [
        ("DIMENSION", 2),
        ("LINE", 3),
    ]
    assert all((d.severity, d.action) == ("warning", "skipped") for d in not_read)
    (ignored,) = _codes(result, "DWG_NONGRAPHIC_ENTITY_IGNORED")
    assert ignored.details == {"count": 2, "kinds": {"LIGHT": 2}}
    assert result.statistics["skipped_entity_counts"] == {
        "ACAD_TABLE": 4,
        "AEC_WALL_1_": 7,
        "DIMENSION": 2,
        "LINE": 3,
        "WIPEOUT": 1,
    }
    assert result.statistics["skipped_entities"] == 17


def test_dwg_application_entities_with_an_empty_picture_are_not_counted_as_left_out() -> (
    None
):
    asked: list[list[str]] = []

    def empty_pictures(type_names: Any) -> dict[str, int]:
        asked.append(list(type_names))
        # Five of the seven anchors and every tag store a picture with nothing in it.
        return {"AEC_ANCHOR": 5, "AEC_TAG": 3, "PDFUNDERLAY": 1}

    result = _convert_dwg(
        _DwgDocument([_dwg_line(1)]),
        entity_type_counts={
            "LINE": 1,
            "AEC_ANCHOR": 7,
            "AEC_TAG": 3,
            "AEC_WALL": 2,
            # The program draws these itself: their picture is not asked for.
            "PDFUNDERLAY": 1,
            "ACAD_TABLE": 1,
        },
        empty_proxy_graphic_counts=empty_pictures,
    )

    assert asked == [["AEC_ANCHOR", "AEC_TAG", "AEC_WALL"]]
    assert sorted(
        (d.source_kind, d.details["count"])
        for d in _codes(result, "DWG_UNSUPPORTED_ENTITY")
    ) == [("ACAD_TABLE", 1), ("AEC_ANCHOR", 2), ("AEC_WALL", 2), ("PDFUNDERLAY", 1)]
    (unshown,) = _codes(result, "DWG_EMPTY_PROXY_GRAPHIC_IGNORED")
    assert (unshown.severity, unshown.action, unshown.source_kind) == (
        "info",
        None,
        None,
    )
    assert unshown.details == {"count": 8, "kinds": 2}
    assert result.statistics["skipped_entities"] == 6


def test_dwg_file_reader_counts_the_empty_pictures_of_the_asked_types() -> None:
    from cad2d_ir.importers.dwg import _count_dwg_empty_proxy_graphics

    class _Raw:
        @staticmethod
        def list_object_headers_with_type(path: str) -> list[tuple[Any, ...]]:
            return [
                (1, 0, 10, 19, "LINE", "E"),
                (2, 0, 10, 500, "AEC_ANCHOR", "E"),
                (3, 0, 10, 500, "AEC_ANCHOR", "E"),
                (4, 0, 10, 500, "AEC_ANCHOR", "E"),
                (5, 0, 10, 501, "AEC_WALL", "E"),
                # An object of the same name is no entity.
                (6, 0, 10, 502, "AEC_ANCHOR", "O"),
            ]

        @staticmethod
        def decode_entity_proxy_graphics(
            path: str, handles: list[int]
        ) -> list[tuple[int, bytes | None]]:
            pictures = {2: bytes(8), 3: bytes(120), 4: None, 5: bytes(8)}
            # A handle whose record does not read has no row.
            return [(handle, pictures[handle]) for handle in handles if handle != 5]

    assert _count_dwg_empty_proxy_graphics(
        _Raw, "x.dwg", ["AEC_ANCHOR", "AEC_WALL"]
    ) == {"AEC_ANCHOR": 1}
    # An ezdwg that does not read proxy graphics tells nothing.
    assert _count_dwg_empty_proxy_graphics(object(), "x.dwg", ["AEC_ANCHOR"]) == {}


def test_dwg_records_that_put_nothing_on_a_drawing_are_not_counted_as_left_out() -> (
    None
):
    document = _DwgDocument(
        [
            _dwg_line(1),
            _DwgEntity("LIGHT", 2, _dwg_common()),
            _DwgEntity("LONG_TRANSACTION", 3, _dwg_common()),
            # A viewport is the window of a sheet: in model space and in a
            # block it shows nothing.
            _DwgEntity("VIEWPORT", 4, _dwg_common()),
            _DwgEntity("VIEWPORT", 5, _dwg_common(owner_handle=0x50)),
            # Where this one is, is not known: it stays an unsupported entity.
            _DwgEntity("VIEWPORT", 6, _dwg_common(owner_handle=0x99)),
        ],
        placements={5: (0, 0x50), 6: (0, 0x99)},
    )

    result = _convert_dwg(document)

    (ignored,) = _codes(result, "DWG_NONGRAPHIC_ENTITY_IGNORED")
    assert (ignored.severity, ignored.action, ignored.source_kind) == (
        "info",
        None,
        None,
    )
    assert ignored.details == {
        "count": 4,
        "kinds": {"LIGHT": 1, "LONG_TRANSACTION": 1, "VIEWPORT": 2},
    }
    assert result.statistics["skipped_entity_counts"] == {"VIEWPORT": 1}


# -- tables of a DWG ----------------------------------------------------------


def _dwg_table(handle: int, block_handle: int, **dxf: Any) -> _DwgEntity:
    return _DwgEntity(
        "ACAD_TABLE",
        handle,
        {
            "insert": (100.0, 50.0, 0.0),
            "xscale": 1.0,
            "yscale": 1.0,
            "zscale": 1.0,
            "rotation": 0.0,
            "extrusion": (0.0, 0.0, 1.0),
            "block_handle": block_handle,
            "layer_handle": 0x10,
            **dxf,
        },
    )


def test_dwg_table_is_the_reference_to_the_block_that_holds_what_it_draws() -> None:
    document = _DwgDocument(
        [_dwg_line(1), _dwg_line(2, owner_handle=0x70)],
        placements={2: (0, 0x70)},
    )

    result = _convert_dwg(
        document,
        blocks={0x70: "*T1"},
        table_references=[
            _dwg_table(0x528, 0x70, rotation=90.0, xscale=2.0, yscale=2.0),
            # Its block is not in the drawing.
            _dwg_table(0x529, 0x99),
            # It does not lie in the XY plane.
            _dwg_table(0x52A, 0x70, extrusion=(0.0, 0.0, -1.0)),
        ],
        # The file holds a fourth table the reader gave no placement of.
        entity_type_counts={"LINE": 2, "ACAD_TABLE": 4},
    )

    (table,) = [
        e for e in result.document["entities"] if e["source"]["kind"] == "ACAD_TABLE"
    ]
    assert (table["kind"], table["block"], table["insert"]) == (
        "INSERT",
        "*T1",
        [100.0, 50.0],
    )
    assert (table["rotation"], table["scale"], table["layer"]) == (90.0, 2.0, "NOTES")
    assert table["source"]["id"] == "0x528"
    assert len(result.document["tables"]["blocks"]["*T1"]["entities"]) == 1
    (drawn,) = _codes(result, "DWG_TABLE_AS_BLOCK")
    assert (drawn.severity, drawn.action, drawn.source_kind, drawn.details) == (
        "info",
        "converted",
        "ACAD_TABLE",
        {"count": 1},
    )
    (unsupported,) = _codes(result, "DWG_UNSUPPORTED_ENTITY")
    assert (unsupported.source_kind, unsupported.details) == (
        "ACAD_TABLE",
        {"count": 3},
    )
    assert result.statistics["table_references"] == 1


def test_dwg_table_whose_placement_is_not_a_finite_number_is_not_drawn() -> None:
    document = _DwgDocument(
        [_dwg_line(1), _dwg_line(2, owner_handle=0x70)],
        placements={2: (0, 0x70)},
    )

    result = _convert_dwg(
        document,
        blocks={0x70: "*T1"},
        table_references=[
            _dwg_table(0x528, 0x70, insert=(math.nan, 50.0, 0.0)),
            _dwg_table(0x529, 0x70, rotation=math.inf),
            _dwg_table(0x52A, 0x70, xscale=-math.inf),
        ],
        entity_type_counts={"LINE": 2, "ACAD_TABLE": 3},
    )

    assert not [
        e for e in result.document["entities"] if e["source"]["kind"] == "ACAD_TABLE"
    ]
    assert _codes(result, "DWG_TABLE_AS_BLOCK") == []
    (unsupported,) = _codes(result, "DWG_UNSUPPORTED_ENTITY")
    assert (unsupported.source_kind, unsupported.details) == (
        "ACAD_TABLE",
        {"count": 3},
    )


def test_dwg_file_reader_gives_tables_as_references_to_their_blocks() -> None:
    from cad2d_ir.importers.dwg import _read_dwg_table_references

    class _Raw:
        @staticmethod
        def decode_table_placements(path: str) -> list[tuple[Any, ...]]:
            return [
                (
                    0x528,
                    (100.0, 50.0, 0.0),
                    (2.0, 2.0, 2.0),
                    math.pi / 2,
                    (0.0, 0.0, 1.0),
                    0x70,
                ),
                # A row that does not read is left out.
                (0x529, (1.0,), (1.0, 1.0, 1.0), 0.0, (0.0, 0.0, 1.0), 0x71),
            ]

        @staticmethod
        def decode_entity_linetypes(path: str) -> list[tuple[Any, ...]]:
            return [(0x528, 0x10, 0, None, 1.0)]

        @staticmethod
        def decode_entity_lineweights(path: str) -> list[tuple[Any, ...]]:
            return [(0x528, -1, True)]

    (table,) = _read_dwg_table_references(_Raw, "x.dwg")

    assert (table.dxftype, table.handle) == ("ACAD_TABLE", 0x528)
    assert table.dxf["insert"] == (100.0, 50.0, 0.0)
    assert (table.dxf["xscale"], table.dxf["yscale"]) == (2.0, 2.0)
    assert table.dxf["rotation"] == pytest.approx(90.0)
    assert (table.dxf["block_handle"], table.dxf["layer_handle"]) == (0x70, 0x10)
    assert (table.dxf["lineweight"], table.dxf["invisible"]) == (-1, True)
    # An ezdwg that does not give the placements of tables gives none.
    assert _read_dwg_table_references(object(), "x.dwg") == []
