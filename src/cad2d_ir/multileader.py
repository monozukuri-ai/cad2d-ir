"""Multileaders (DXF/DWG ``MULTILEADER``) as IR geometry.

A ``MULTILEADER`` is a note with its leaders: one or more leader lines that
end in an arrowhead, a short landing in front of the label, and the label, a
text or a block. A CAD program draws all of that from one entity.

The IR has no entity for it. The importers draw it instead:

- each leader line as an open ``LWPOLYLINE`` from the arrowhead to the landing;
- the default arrowhead as a solid ``HATCH`` triangle, an arrowhead block as an
  ``INSERT``;
- the landing (dogleg) as a ``LINE``;
- a text label as an ``MTEXT`` at its stored place, a block label as an
  ``INSERT`` with the texts of its attributes;
- the line under the text and the frame around it, for the labels that have
  them.

Every part keeps the source of the multileader and says what it is in
``metadata.<format>.multileader.part``.

The entity stores where the text begins, not how wide it is: the width
depends on the font. The line under a text and the frame around it are
therefore as long as the text is estimated to be, and such a part carries
``"estimated": true``.

``explode_multileader`` takes the entity in the form ``ezdwg`` gives it
(``Entity.dxf`` of a ``MULTILEADER``, which follows the DXF group codes);
``dxf_multileader_row`` builds the same form from the pairs of a DXF record.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from cad2d_ir.mtext import LINE_PITCH, mtext_lines, mtext_plain

__all__ = [
    "MultiLeaderLookup",
    "MultiLeaderParts",
    "attach_multileader_attributes",
    "dxf_multileader_row",
    "estimated_text_width",
    "explode_multileader",
]

Point = list[float]

# Content of the label (DXF group 172).
_CONTENT_BLOCK = 1
_CONTENT_TEXT = 2
_CONTENT_TOLERANCE = 3
# Leader line type (DXF group 170).
_LINE_NONE = 0
_LINE_SPLINE = 2
# Where a leader meets the text (DXF groups 174 and 175 of the context): these
# continue the landing as a line under the bottom line, under the top line, or
# under every line.
_UNDERLINED = frozenset({5, 6, 8})
_ATTACH = {1: "top_left", 2: "top_center", 3: "top_right"}
# The default arrowhead is one arrow size long and a third of that wide.
_ARROW_HALF_WIDTH = 1.0 / 6.0
# A leader line shorter than this many arrow sizes has no arrowhead.
_ARROW_MIN_LINE = 2.0
# The arrowheads of AutoCAD (the DIMBLK names, without the leading
# underscore). A leader line stops one arrow size before the tip, where the
# block begins, except for the ones the line runs through to the tip.
_ARROW_BLOCKS = frozenset(
    {
        "ARCHTICK",
        "BOXBLANK",
        "BOXFILLED",
        "CLOSED",
        "CLOSEDBLANK",
        "DATUMBLANK",
        "DATUMFILLED",
        "DOT",
        "DOTBLANK",
        "DOTSMALL",
        "INTEGRAL",
        "NONE",
        "OBLIQUE",
        "OPEN",
        "OPEN30",
        "OPEN90",
        "ORIGIN",
        "ORIGIN2",
        "SMALL",
    }
)
_ARROW_BLOCKS_AT_TIP = frozenset(
    {"ARCHTICK", "DOTSMALL", "INTEGRAL", "NONE", "OBLIQUE", "SMALL"}
)

# Advance of a character as a multiple of the text height, for a text whose
# font is not at hand. Capitals are wider than digits and than the average
# lower case letter; a full-width character takes about one and a quarter
# heights.
_ADVANCE_UPPER = 0.85
_ADVANCE_LOWER = 0.62
_ADVANCE_DIGIT = 0.65
_ADVANCE_SPACE = 0.45
_ADVANCE_PUNCTUATION = 0.6
_ADVANCE_HALF_WIDTH_KANA = 0.65
_ADVANCE_OTHER = 1.0
_ADVANCE_WIDE = 1.27


@dataclass(slots=True)
class MultiLeaderLookup:
    """What a multileader refers to by handle, as the importer knows it.

    Each function takes a handle and returns the name the IR uses, or ``None``
    when the importer does not know the object. ``text_width_factor`` returns
    the width factor of a text style, which an ``MTEXT`` of that style is
    drawn with.
    """

    text_style: Callable[[int], str | None] = lambda handle: None
    block_name: Callable[[int], str | None] = lambda handle: None
    linetype: Callable[[int], str | None] = lambda handle: None
    text_width_factor: Callable[[int], float | None] = lambda handle: None


@dataclass(slots=True)
class MultiLeaderParts:
    """What one multileader is drawn as.

    ``entities`` is empty when the multileader is not drawn; ``unsupported``
    then says why. ``label`` is the ``INSERT`` of a block label (it is one of
    ``entities``) and ``attributes`` the values that block shows: the importer
    hands both to ``attach_multileader_attributes`` once it knows the
    attribute definitions of the block.
    """

    entities: list[dict[str, Any]] = field(default_factory=list)
    unsupported: str | None = None
    label: dict[str, Any] | None = None
    attributes: list[dict[str, Any]] = field(default_factory=list)
    # Lines under a text and frames whose length is estimated.
    estimated: int = 0
    # A background fill behind the text is not drawn.
    background_mask: bool = False
    # A spline leader is drawn through its points with straight segments.
    spline: bool = False
    # An arrowhead block the importer does not know: the leader has no arrowhead.
    unresolved_arrow: bool = False
    # A point outside of the XY plane was projected.
    projected: bool = False


def estimated_text_width(text: str, height: float) -> float:
    """Width of one line of text when its font is not at hand."""
    advance = 0.0
    for character in text:
        code = ord(character)
        if "A" <= character <= "Z":
            advance += _ADVANCE_UPPER
        elif "a" <= character <= "z":
            advance += _ADVANCE_LOWER
        elif "0" <= character <= "9":
            advance += _ADVANCE_DIGIT
        elif character == " ":
            advance += _ADVANCE_SPACE
        elif code < 0x80:
            advance += _ADVANCE_PUNCTUATION
        elif 0xFF61 <= code <= 0xFF9F:
            advance += _ADVANCE_HALF_WIDTH_KANA
        elif code >= 0x2E80:
            advance += _ADVANCE_WIDE
        else:
            advance += _ADVANCE_OTHER
    return advance * height


def explode_multileader(
    row: Mapping[str, Any],
    *,
    common: Mapping[str, Any],
    lookup: MultiLeaderLookup,
    metadata_key: str,
    plain_text: bool = False,
) -> MultiLeaderParts:
    """Leader lines, arrowheads, landing and label of one multileader.

    ``row`` is the entity as ``ezdwg`` gives it. ``common`` holds the fields
    every produced entity shares (``id``, ``layer``, ``source``, ...); the ids
    get a suffix. ``metadata_key`` names the section of ``metadata`` the parts
    are described in (``dwg`` or ``dxf``). With ``plain_text`` the ``MTEXT``
    gets its text without the inline codes and keeps the stored text in
    ``raw_text`` of that section, which is how the DWG importer stores an
    ``MTEXT``.

    A multileader that cannot be drawn gives no entity: a tolerance label, a
    block label whose block is not known, and numbers that are not finite.
    A row that lacks a field raises ``KeyError`` or ``TypeError``.
    """
    try:
        parts = _explode(row, common, lookup, metadata_key, plain_text)
    except _NotFinite:
        return MultiLeaderParts(unsupported="numbers that are not finite")
    if not _all_finite(parts.entities):
        # Each stored number is finite, but a product of them is not.
        return MultiLeaderParts(unsupported="numbers that are not finite")
    return parts


def _explode(
    row: Mapping[str, Any],
    common: Mapping[str, Any],
    lookup: MultiLeaderLookup,
    metadata_key: str,
    plain_text: bool,
) -> MultiLeaderParts:
    parts = MultiLeaderParts()
    context = _mapping(row["context"])
    content_type = int(row["content_type"])
    if content_type == _CONTENT_TOLERANCE:
        parts.unsupported = "tolerance label"
        return parts

    builder = _Builder(common, metadata_key, parts)
    leader_style = _leader_style(row, common, lookup)
    line_type = int(row["leader_line_type"])
    arrow_size = abs(_number(context["arrow_size"]))
    gap = abs(_number(context["landing_gap"]))
    dogleg_enabled = bool(row["dogleg_enabled"])

    text = context.get("text")
    block = context.get("block")
    text_direction: Point | None = None
    if content_type == _CONTENT_TEXT and text is not None:
        text = _mapping(text)
        text_direction = _unit(_point(text["direction"], parts)) or [1.0, 0.0]
    elif content_type == _CONTENT_BLOCK and block is not None:
        block = _mapping(block)
        if lookup.block_name(int(block["block_handle"])) is None:
            parts.unsupported = "block label without a known block"
            return parts

    # The ends of the landings, by the side of the text their leader is on.
    underline_ends: dict[bool, Point] = {}
    for leader_index, leader in enumerate(context["leaders"], start=1):
        leader = _mapping(leader)
        last = _point(leader["last_point"], parts)
        vector = _unit(_point(leader["dogleg_vector"], parts))
        length = abs(_number(leader["dogleg_length"]))
        vertical = leader.get("attachment_direction") == 1
        has_dogleg = bool(leader["has_dogleg"]) and vector is not None and length > 0.0
        end = last
        if has_dogleg and not vertical:
            assert vector is not None
            end = [last[0] + vector[0] * length, last[1] + vector[1] * length]
        # Without a horizontal landing the leader line runs straight to where
        # the landing would end.
        target = last if dogleg_enabled else end

        if line_type != _LINE_NONE:
            for line_index, line in enumerate(_mapping_items(leader["lines"]), start=1):
                points = [_point(value, parts) for value in line["points"]]
                if bool(leader["has_last_point"]):
                    points.append(list(target))
                points = _without_repeats(points)
                if len(points) < 2:
                    continue
                suffix = f"L{leader_index}_{line_index}"
                start = _arrowhead(
                    builder,
                    suffix,
                    points,
                    arrow_size,
                    int(row["arrow_handle"]),
                    lookup,
                    leader_style,
                )
                points[0] = start
                fields: dict[str, Any] = {
                    "kind": "LWPOLYLINE",
                    "vertices": points,
                    "closed": False,
                }
                if line_type == _LINE_SPLINE and len(points) > 2:
                    parts.spline = True
                    fields["approximation"] = {
                        "method": "polyline",
                        "source_kind": "MULTILEADER_SPLINE",
                        "segments": len(points) - 1,
                    }
                builder.emit(suffix, "leader_line", fields, leader_style, lines=True)
            if dogleg_enabled and end is not last and not _same(last, end):
                builder.emit(
                    f"D{leader_index}",
                    "landing",
                    {"kind": "LINE", "p1": list(last), "p2": list(end)},
                    leader_style,
                    lines=True,
                )

        if text_direction is not None and vector is not None and not vertical:
            side = vector[0] * text_direction[0] + vector[1] * text_direction[1]
            attachment = int(
                context["left_attachment"]
                if side > 0.0
                else context["right_attachment"]
            )
            if attachment in _UNDERLINED and side != 0.0:
                underline_ends.setdefault(side > 0.0, end)

    if content_type == _CONTENT_TEXT and text is not None:
        assert text_direction is not None
        _text_label(
            builder,
            row,
            context,
            text,
            text_direction,
            gap,
            underline_ends,
            lookup,
            leader_style,
            plain_text,
        )
    elif content_type == _CONTENT_BLOCK and block is not None:
        _block_label(builder, row, block, lookup)

    if parts.unsupported is not None:
        parts.entities.clear()
        parts.label = None
        parts.attributes.clear()
    return parts


def attach_multileader_attributes(
    insert: dict[str, Any],
    attributes: Sequence[Mapping[str, Any]],
    definition: Callable[[int], Mapping[str, Any] | None],
) -> int:
    """Give the ``INSERT`` of a block label the texts of its attributes.

    ``attributes`` are the values the multileader stores (``definition_handle``
    and ``text``). ``definition`` returns the attribute definition of the block
    by its handle, as the text of a ``TEXT`` entity in the coordinates of the
    block (``tag``, ``insert``, ``height`` and what else a text has), or
    ``None`` when the importer does not know it. A value shows where its
    definition is, moved with the block.

    Returns how many values got a text.
    """
    origin = insert["insert"]
    angle = math.radians(float(insert.get("rotation", 0.0)))
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    scale = insert.get("scale", 1.0)
    if isinstance(scale, (int, float)):
        scale_x = scale_y = float(scale)
    else:
        scale_x, scale_y = float(scale[0]), float(scale[1])
    attached = 0
    for attribute in attributes:
        source = definition(int(attribute["definition_handle"]))
        if source is None:
            continue
        local = source["insert"]
        x, y = float(local[0]) * scale_x, float(local[1]) * scale_y
        placed: dict[str, Any] = {
            key: value
            for key, value in source.items()
            if key not in {"insert", "height", "rotation", "text", "tag"}
        }
        tag = str(source.get("tag") or "")
        value = str(attribute.get("text", ""))
        placed.update(
            {
                "tag": tag,
                "text": value,
                "insert": [
                    origin[0] + x * cos_a - y * sin_a,
                    origin[1] + x * sin_a + y * cos_a,
                ],
                "height": float(source["height"]) * abs(scale_y),
                "rotation": float(source.get("rotation", 0.0))
                + float(insert.get("rotation", 0.0)),
            }
        )
        if abs(scale_y) > 0.0 and not math.isclose(abs(scale_x), abs(scale_y)):
            placed["width_factor"] = float(source.get("width_factor", 1.0)) * abs(
                scale_x / scale_y
            )
        placed.setdefault("layer", insert.get("layer"))
        insert.setdefault("attribute_texts", []).append(placed)
        if tag:
            insert.setdefault("attributes", {})[tag] = value
        attached += 1
    return attached


class _Builder:
    def __init__(
        self, common: Mapping[str, Any], metadata_key: str, parts: MultiLeaderParts
    ) -> None:
        self.common = common
        self.metadata_key = metadata_key
        self.parts = parts
        self.base_id = str(common.get("id", "MULTILEADER"))

    def emit(
        self,
        suffix: str,
        part: str,
        fields: dict[str, Any],
        style: Mapping[str, Any],
        *,
        lines: bool = False,
        estimated: bool = False,
    ) -> dict[str, Any]:
        """Add one part. ``style`` gives its color, and for ``lines`` its
        linetype and lineweight too; what it leaves out is BYLAYER."""
        entity = _copy_common(self.common)
        entity["id"] = f"{self.base_id}_{suffix}"[:64]
        entity.pop("color", None)
        if "color" in style:
            entity["color"] = style["color"]
        if lines:
            entity.pop("lineweight_mm", None)
            for key in ("linetype", "lineweight_mm"):
                if key in style:
                    entity[key] = style[key]
        entity.update(fields)
        description: dict[str, Any] = {"part": part}
        if estimated:
            description["estimated"] = True
            self.parts.estimated += 1
        entity.setdefault("metadata", {}).setdefault(self.metadata_key, {})[
            "multileader"
        ] = description
        self.parts.entities.append(entity)
        return entity

    def section(self, entity: dict[str, Any]) -> dict[str, Any]:
        return entity["metadata"][self.metadata_key]


def _arrowhead(
    builder: _Builder,
    suffix: str,
    points: list[Point],
    size: float,
    arrow_handle: int,
    lookup: MultiLeaderLookup,
    style: Mapping[str, Any],
) -> Point:
    """Draw the arrowhead of one leader line; return where the line begins."""
    tip, following = points[0], points[1]
    length = math.hypot(following[0] - tip[0], following[1] - tip[1])
    if size <= 0.0 or length < _ARROW_MIN_LINE * size:
        return tip
    ux, uy = (following[0] - tip[0]) / length, (following[1] - tip[1]) / length
    base = [tip[0] + ux * size, tip[1] + uy * size]
    if arrow_handle == 0:
        half = size * _ARROW_HALF_WIDTH
        builder.emit(
            f"{suffix}A",
            "arrowhead",
            {
                "kind": "HATCH",
                "solid": True,
                "pattern": "SOLID",
                "loops": [
                    {
                        "vertices": [
                            [base[0] - uy * half, base[1] + ux * half],
                            list(tip),
                            [base[0] + uy * half, base[1] - ux * half],
                        ],
                        "is_outer": True,
                    }
                ],
            },
            style,
        )
        return base
    name = lookup.block_name(arrow_handle)
    if name is None:
        builder.parts.unresolved_arrow = True
        return tip
    # The tip of an arrowhead block is its origin and it points along +X.
    rotation = math.degrees(math.atan2(-uy, -ux))
    builder.emit(
        f"{suffix}A",
        "arrowhead",
        {
            "kind": "INSERT",
            "block": name,
            "insert": list(tip),
            "rotation": 0.0 if abs(rotation) < 1e-12 else rotation,
            "scale": size,
        },
        style,
    )
    key = name.upper().lstrip("_")
    if key in _ARROW_BLOCKS and key not in _ARROW_BLOCKS_AT_TIP:
        return base
    return tip


def _text_label(
    builder: _Builder,
    row: Mapping[str, Any],
    context: Mapping[str, Any],
    text: Mapping[str, Any],
    direction: Point,
    gap: float,
    underline_ends: Mapping[bool, Point],
    lookup: MultiLeaderLookup,
    leader_style: Mapping[str, Any],
    plain_text: bool,
) -> None:
    parts = builder.parts
    height = _number(context["text_height"])
    stored = str(text["text"])
    location = _point(text["location"], parts)
    boundary_width = max(0.0, _number(text["width"]))
    if bool(text.get("background_on")):
        parts.background_mask = True
    if height <= 0.0:
        parts.unsupported = "text label without a height"
        return

    style_factor = lookup.text_width_factor(int(text["style_handle"]))
    if style_factor is None or not math.isfinite(style_factor) or style_factor <= 0.0:
        style_factor = 1.0
    lines = [
        line
        for line in mtext_lines(stored, width_factor=style_factor, height=height)
        if line.text.strip()
    ]
    width = max(
        (
            estimated_text_width(line.text.strip(), height * line.height_factor)
            * line.width_factor
            for line in lines
        ),
        default=0.0,
    )
    rows = len(lines)
    if boundary_width > 0.0 and width > boundary_width:
        # The text is wrapped at the width of its boundary.
        rows = sum(
            max(
                1,
                math.ceil(
                    estimated_text_width(line.text.strip(), height * line.height_factor)
                    * line.width_factor
                    / boundary_width
                ),
            )
            for line in lines
        )
        width = boundary_width

    if underline_ends and lines:
        if len(underline_ends) == 2:
            # Leaders on both sides: the line runs from one landing to the other.
            builder.emit(
                "U",
                "underline",
                {
                    "kind": "LINE",
                    "p1": list(underline_ends[True]),
                    "p2": list(underline_ends[False]),
                },
                leader_style,
                lines=True,
            )
        else:
            ((to_the_right, start),) = underline_ends.items()
            reach = (width + 2.0 * gap) * (1.0 if to_the_right else -1.0)
            builder.emit(
                "U",
                "underline",
                {
                    "kind": "LINE",
                    "p1": list(start),
                    "p2": [
                        start[0] + direction[0] * reach,
                        start[1] + direction[1] * reach,
                    ],
                },
                leader_style,
                lines=True,
                estimated=True,
            )

    attach = _ATTACH.get(int(text["attachment"]), "top_left")
    rotation = math.degrees(math.atan2(direction[1], direction[0]))
    if lines:
        fields: dict[str, Any] = {
            "kind": "MTEXT",
            "insert": location,
            "height": height,
            "rotation": 0.0 if abs(rotation) < 1e-12 else rotation,
            "text": mtext_plain(stored) if plain_text else stored,
            "attach": attach,
            "width": boundary_width,
        }
        style_name = lookup.text_style(int(text["style_handle"]))
        if style_name is not None:
            fields["style"] = style_name
        entity = builder.emit(
            "T", "text", fields, _color_style(text.get("color"), builder.common)
        )
        if plain_text:
            builder.section(entity)["raw_text"] = stored

    if bool(row["text_frame"]) and lines:
        box_height = height * (
            lines[0].height_factor
            + LINE_PITCH * sum(line.height_factor for line in lines[1:])
        )
        if rows > len(lines):
            box_height += LINE_PITCH * height * (rows - len(lines))
        left = {"top_left": 0.0, "top_center": -width / 2.0, "top_right": -width}[
            attach
        ]
        normal = [-direction[1], direction[0]]

        def corner(along: float, across: float) -> Point:
            return [
                location[0] + direction[0] * along + normal[0] * across,
                location[1] + direction[1] * along + normal[1] * across,
            ]

        builder.emit(
            "F",
            "text_frame",
            {
                "kind": "LWPOLYLINE",
                "vertices": [
                    corner(left - gap, gap),
                    corner(left + width + gap, gap),
                    corner(left + width + gap, -box_height - gap),
                    corner(left - gap, -box_height - gap),
                ],
                "closed": True,
            },
            leader_style,
            lines=True,
            estimated=True,
        )


def _block_label(
    builder: _Builder,
    row: Mapping[str, Any],
    block: Mapping[str, Any],
    lookup: MultiLeaderLookup,
) -> None:
    parts = builder.parts
    name = lookup.block_name(int(block["block_handle"]))
    assert name is not None
    scale = block["scale"]
    scale_x, scale_y = _number(scale[0]), _number(scale[1])
    if scale_x == 0.0 or scale_y == 0.0:
        parts.unsupported = "block label with a zero scale"
        return
    rotation = math.degrees(_number(block["rotation"]))
    fields: dict[str, Any] = {
        "kind": "INSERT",
        "block": name,
        "insert": _point(block["location"], parts),
        "rotation": 0.0 if abs(rotation) < 1e-12 else rotation,
    }
    if not (math.isclose(scale_x, 1.0) and math.isclose(scale_y, 1.0)):
        fields["scale"] = (
            scale_x if math.isclose(scale_x, scale_y) else [scale_x, scale_y]
        )
    parts.label = builder.emit(
        "B", "block", fields, _color_style(block.get("color"), builder.common)
    )
    parts.attributes = [dict(_mapping(value)) for value in row.get("attributes") or []]


def _leader_style(
    row: Mapping[str, Any], common: Mapping[str, Any], lookup: MultiLeaderLookup
) -> dict[str, Any]:
    """Color, linetype and lineweight of the leader lines.

    BYBLOCK takes what the multileader itself has, BYLAYER what its layer has.
    """
    style = _color_style(row.get("leader_color"), common)
    linetype = lookup.linetype(int(row["leader_linetype_handle"]))
    if linetype is not None and linetype.upper() != "BYBLOCK":
        style["linetype"] = linetype
    lineweight = int(row["leader_lineweight"])
    if lineweight >= 0:
        style["lineweight_mm"] = round(lineweight / 100.0, 6)
    elif lineweight == -2 and "lineweight_mm" in common:
        style["lineweight_mm"] = common["lineweight_mm"]
    return style


def _color_style(value: Any, common: Mapping[str, Any]) -> dict[str, Any]:
    """The IR color of a multileader color ``(color index, 32-bit value)``.

    The value says how the color is given in its highest byte: ``C0`` BYLAYER,
    ``C1`` BYBLOCK, ``C2`` red, green and blue in the lower bytes, ``C3`` a
    color index in the lowest byte. R2000 stores the index alone and the value
    is 0.
    """
    index, raw = 256, 0
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        if len(value) >= 2:
            index, raw = int(value[0]), int(value[1]) & 0xFFFFFFFF
    method = raw >> 24
    if raw == 0:
        if index == 0:
            method = 0xC1
        elif 1 <= index <= 255:
            return {"color": index}
        else:
            method = 0xC0
    if method == 0xC2:
        return {"color": f"#{raw & 0xFFFFFF:06X}"}
    if method == 0xC3 and 1 <= raw & 0xFF <= 255:
        return {"color": raw & 0xFF}
    if method == 0xC1 and "color" in common:
        return {"color": common["color"]}
    return {}


def _mapping(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError("multileader data must be a mapping")
    return value


def _mapping_items(values: Any) -> list[Mapping[str, Any]]:
    return [_mapping(value) for value in values]


def _number(value: Any) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise _NotFinite
    return number


def _point(value: Any, parts: MultiLeaderParts) -> Point:
    x, y = _number(value[0]), _number(value[1])
    if len(value) >= 3 and abs(_number(value[2])) > 1e-12:
        parts.projected = True
    return [x, y]


def _unit(vector: Point) -> Point | None:
    length = math.hypot(vector[0], vector[1])
    if length <= 1e-12:
        return None
    return [vector[0] / length, vector[1] / length]


def _same(first: Point, second: Point) -> bool:
    return math.isclose(first[0], second[0], abs_tol=1e-9) and math.isclose(
        first[1], second[1], abs_tol=1e-9
    )


def _without_repeats(points: list[Point]) -> list[Point]:
    kept: list[Point] = []
    for point in points:
        if not kept or not _same(kept[-1], point):
            kept.append(point)
    return kept


def _copy_common(common: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of the shared fields whose nested objects are not shared."""
    result: dict[str, Any] = {}
    for key, value in common.items():
        if isinstance(value, dict):
            result[key] = _copy_common(value)
        elif isinstance(value, list):
            result[key] = list(value)
        else:
            result[key] = value
    return result


class _NotFinite(ValueError):
    """A number of the multileader is infinite or not a number."""


def _all_finite(value: Any) -> bool:
    """Whether every float in a nest of dicts and lists is a finite number."""

    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, Mapping):
        return all(_all_finite(item) for item in value.values())
    if isinstance(value, list | tuple):
        return all(_all_finite(item) for item in value)
    return True


# -- DXF ----------------------------------------------------------------------

DXFPair = tuple[int, str]


def dxf_multileader_row(pairs: Sequence[DXFPair]) -> dict[str, Any]:
    """The pairs of a DXF ``MULTILEADER`` record in the form ``ezdwg`` gives.

    Handles are numbers and colors ``(0, 32-bit value)``. A record that lacks
    its context data raises ``ValueError``.
    """
    start = next(
        (
            index
            for index, (code, value) in enumerate(pairs)
            if code == 300 and value.strip().upper().startswith("CONTEXT_DATA")
        ),
        None,
    )
    if start is None:
        raise ValueError("MULTILEADER without context data")
    end = _closing(pairs, start, 301)
    class_version = next(
        (int(_integer(value)) for code, value in pairs[:start] if code == 270), None
    )
    context = _dxf_context(pairs[start + 1 : end])
    tail = pairs[end + 1 :]

    def first(code: int, default: str = "0") -> str:
        return next((value for key, value in tail if key == code), default)

    attributes: list[dict[str, Any]] = []
    index = 0
    while index < len(tail):
        code, value = tail[index]
        # 330 is the attribute definition, then its index, its width and its text.
        if code == 330 and any(key == 302 for key, _ in tail[index + 1 : index + 4]):
            entry = {
                "definition_handle": _handle(value),
                "index": 0,
                "width": 0.0,
                "text": "",
            }
            index += 1
            while index < len(tail) and tail[index][0] in (177, 44, 302):
                key, item = tail[index]
                if key == 177:
                    entry["index"] = _integer(item)
                elif key == 44:
                    entry["width"] = _float(item)
                else:
                    entry["text"] = item
                    index += 1
                    break
                index += 1
            attributes.append(entry)
            continue
        index += 1

    return {
        "class_version": class_version,
        "style_handle": _handle(first(340)),
        "content_type": _integer(first(172)),
        "override_flags": _integer(first(90)),
        "leader_line_type": _integer(first(170, "1")),
        "leader_color": _dxf_color(first(91, "-1056964608")),
        "leader_linetype_handle": _handle(first(341)),
        "leader_lineweight": _integer(first(171, "-2")),
        "landing_enabled": bool(_integer(first(290, "1"))),
        "dogleg_enabled": bool(_integer(first(291, "1"))),
        "dogleg_length": _float(first(41)),
        "arrow_handle": _handle(first(342)),
        "arrow_size": _float(first(42)),
        "text_style_handle": _handle(first(343)),
        "left_attachment": _integer(first(173)),
        "right_attachment": _integer(first(95)),
        "text_frame": bool(_integer(first(292))),
        "block_handle": _handle(first(344)),
        "block_connection": _integer(first(176)),
        "attributes": attributes,
        "context": context,
    }


def _dxf_context(pairs: Sequence[DXFPair]) -> dict[str, Any]:
    leaders: list[dict[str, Any]] = []
    head: list[DXFPair] = []
    index = 0
    while index < len(pairs):
        code, value = pairs[index]
        if code == 302 and value.strip().upper().startswith("LEADER"):
            end = _closing(pairs, index, 303)
            leaders.append(_dxf_leader(pairs[index + 1 : end]))
            index = end + 1
            continue
        head.append((code, value))
        index += 1

    def first(code: int, default: str = "0") -> str:
        return next((value for key, value in head if key == code), default)

    def point(code: int) -> tuple[float, float, float]:
        return (_float(first(code)), _float(first(code + 10)), _float(first(code + 20)))

    text: dict[str, Any] | None = None
    block: dict[str, Any] | None = None
    if _integer(first(290)):
        text = {
            "text": first(304, ""),
            "normal": point(11),
            "style_handle": _handle(first(340)),
            "location": point(12),
            "direction": point(13),
            "rotation": _float(first(42)),
            "width": _float(first(43)),
            "color": _dxf_color(first(90, "-1073741824")),
            "attachment": _integer(first(171, "1")),
            "drawing_direction": _integer(first(172, "5")),
            "background_color": _dxf_color(first(91, "-1073741824")),
            "background_scale": _float(first(141)),
            "background_on": bool(_integer(first(291))),
        }
    elif _integer(first(296)):
        block = {
            "block_handle": _handle(first(341)),
            "normal": point(14),
            "location": point(15),
            "scale": point(16),
            "rotation": _float(first(46)),
            "color": _dxf_color(first(93, "-1073741824")),
            "matrix": [_float(value) for code, value in head if code == 47],
        }
    return {
        "scale": _float(first(40, "1")),
        "content_base": point(10),
        "text_height": _float(first(41)),
        "arrow_size": _float(first(140)),
        "landing_gap": _float(first(145)),
        "left_attachment": _integer(first(174)),
        "right_attachment": _integer(first(175)),
        "text_alignment": _integer(first(176)),
        "attachment_type": _integer(first(177)),
        "plane_origin": point(110),
        "plane_x_axis": point(111),
        "plane_y_axis": point(112),
        "plane_normal_reversed": bool(_integer(first(297))),
        "leaders": leaders,
        "text": text,
        "block": block,
    }


def _dxf_leader(pairs: Sequence[DXFPair]) -> dict[str, Any]:
    lines: list[dict[str, Any]] = []
    head: list[DXFPair] = []
    index = 0
    while index < len(pairs):
        code, value = pairs[index]
        if code == 304 and value.strip().upper().startswith("LEADER_LINE"):
            end = _closing(pairs, index, 305)
            body = pairs[index + 1 : end]
            xs = [_float(item) for key, item in body if key == 10]
            ys = [_float(item) for key, item in body if key == 20]
            zs = [_float(item) for key, item in body if key == 30]
            if not len(xs) == len(ys) == len(zs):
                raise ValueError("MULTILEADER leader line with an incomplete point")
            lines.append(
                {
                    "index": next(
                        (_integer(item) for key, item in body if key == 91), 0
                    ),
                    "points": list(zip(xs, ys, zs)),
                }
            )
            index = end + 1
            continue
        head.append((code, value))
        index += 1

    def first(code: int, default: str = "0") -> str:
        return next((value for key, value in head if key == code), default)

    attachment_direction = next(
        (_integer(value) for code, value in head if code == 271), None
    )
    return {
        "has_last_point": bool(_integer(first(290))),
        "has_dogleg": bool(_integer(first(291))),
        "last_point": (_float(first(10)), _float(first(20)), _float(first(30))),
        "dogleg_vector": (_float(first(11)), _float(first(21)), _float(first(31))),
        "index": _integer(first(90)),
        "dogleg_length": _float(first(40)),
        "attachment_direction": attachment_direction,
        "lines": lines,
    }


def _closing(pairs: Sequence[DXFPair], start: int, code: int) -> int:
    for index in range(start + 1, len(pairs)):
        if pairs[index][0] == code and pairs[index][1].strip() == "}":
            return index
    raise ValueError("MULTILEADER with an unclosed group")


def _float(value: str) -> float:
    return float(value.strip() or 0.0)


def _integer(value: str) -> int:
    return int(float(value.strip() or 0))


def _handle(value: str) -> int:
    text = value.strip()
    return int(text, 16) if text else 0


def _dxf_color(value: str) -> tuple[int, int]:
    return (0, _integer(value) & 0xFFFFFFFF)
