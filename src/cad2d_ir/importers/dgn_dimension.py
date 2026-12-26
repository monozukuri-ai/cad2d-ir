"""DGN dimension elements (type 33) as IR ``DIMENSION`` entities.

A DGN dimension element stores what a dimension is made from (its points, the
sizes of text, terminators and witness lines, the directions of the dimension
line and of the witness lines, option blocks and text strings) and no picture
of it. ``ezdgn`` (0.4 or later) returns those values; this module lays the
dimension out and puts the lines, terminators and text it arrives at into a
block that the ``DIMENSION`` names with ``definition.block``, in drawing
coordinates.

The picture is this reader's own, not one read from the file, so every
dimension drawn here is counted by ``DGN_DIMENSION_REBUILT``. Two things keep
it honest:

* only the layouts with evidence are drawn: a leader (type 53) and a linear
  dimension between consecutive points (types 1 and 2) of a 2D element, with
  arrowhead or dot terminators;
* a dimension is drawn only when the picture occupies the range the element
  stores for itself: exactly for a leader, within one and a half text heights
  for a linear dimension, whose text extent is an estimate. A dimension whose
  picture does not fit (text this reader does not know of, another layout) is
  not drawn.

What is not drawn stays counted by ``DGN_UNSUPPORTED_ENTITY`` under the kind
``DIMENSION``. Not applied, because nothing here could confirm them: unit
labels and sub-unit notation of a measured value, tolerances, prefixes and
suffixes, dual units, text frames, the fill of an arrowhead, and colour or
weight overrides of the text.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from cad2d_ir.importers.base import ImportDiagnostic

__all__ = [
    "DimensionPicture",
    "append_dimension_summary",
    "build_dimension_picture",
    "convert_v7_dimension",
    "convert_v8_dimension",
]

Point = tuple[float, float]
Box = tuple[float, float, float, float]

# The kind under which a dimension that is not drawn is counted, and the key of
# the dimensions drawn in the approximation counts of a conversion.
DIMENSION_KIND = "DIMENSION"
# A V8 element of type 36 reports the kind ``DIMENSION`` in ``ezdgn`` although it
# is a multi-line (the fixture of the GDAL DGNv8 driver writes one with
# ``OdDgMultiline`` and the driver reads it back as a line string).
MULTILINE_KIND = "MULTILINE"
_MULTILINE_ELEMENT_TYPE = 36

_LEADER_TYPE = 53
_LINEAR_TYPES = frozenset({1, 2})
_ARROW = 1
_DOT = 4
# A dot terminator is a circle whose diameter is a quarter of the terminator
# width.
_DOT_RADIUS_FACTOR = 1.0 / 8.0
# Stored ranges are whole units of resolution, rounded outward.
_RANGE_SLACK_UOR = 1.01
# How far the picture of a linear dimension may be from the stored range, in
# text heights: its text extent is an estimate.
_LINEAR_TOLERANCE_TEXT_HEIGHTS = 1.5
# Estimated advance of one character, in text widths: a font of the 0..255
# range fills its cell, a font above it (TrueType) is narrower.
_FONT_TABLE_LIMIT = 256
_NARROW_ADVANCE = 0.7
# The last character of a string in a font of the 0..255 range does not carry
# the gap to a next one.
_LAST_CHARACTER_GAP = 0.25
# The stored range covers a text from half a height below its base line to one
# and a half above it.
_TEXT_BOX_BELOW = 0.5
_TEXT_BOX_ABOVE = 1.5
_VIEW_BLOCK_KIND = 12
_VIEW_BLOCK_BYTES = 40
_EPSILON = 1.0e-9
_UNIT_TOLERANCE = 1.0e-6
_VALUE_MARK = "*"


@dataclass(slots=True)
class DimensionPicture:
    """What one dimension element is drawn with, in units of resolution."""

    dim_kind: str = "GENERIC"
    lines: list[tuple[Point, Point]] = field(default_factory=list)
    polylines: list[list[Point]] = field(default_factory=list)
    circles: list[tuple[Point, float]] = field(default_factory=list)
    # (text, anchor on the base line, direction, centred)
    texts: list[tuple[str, Point, Point, bool]] = field(default_factory=list)
    # Corners that count for the extent without being drawn: text boxes and
    # the measured points.
    extent_points: list[Point] = field(default_factory=list)
    # The points of the IR definition.
    location: Point = (0.0, 0.0)
    text_midpoint: Point | None = None
    measured: tuple[Point, Point] | None = None
    rotation_degrees: float | None = None
    measurement_uor: float | None = None

    def box(self) -> Box | None:
        xs: list[float] = []
        ys: list[float] = []
        for start, end in self.lines:
            xs += [start[0], end[0]]
            ys += [start[1], end[1]]
        for polyline in self.polylines:
            xs += [point[0] for point in polyline]
            ys += [point[1] for point in polyline]
        for center, radius in self.circles:
            xs += [center[0] - radius, center[0] + radius]
            ys += [center[1] - radius, center[1] + radius]
        for point in self.extent_points:
            xs.append(point[0])
            ys.append(point[1])
        if not xs:
            return None
        return (min(xs), min(ys), max(xs), max(ys))


def build_dimension_picture(
    definition: Any,
    *,
    master_per_uor: float | None,
    range_uor: Box | None,
    decode: Callable[[bytes], str],
) -> DimensionPicture | None:
    """Lay one dimension out, or return ``None`` when it cannot be drawn.

    ``definition`` is an ``ezdgn.DimensionDefinition``. ``master_per_uor`` is
    the unit scale of the design (``None`` without one) and gives the measured
    value its unit. ``range_uor`` is the range the element stores for itself
    as ``(low x, low y, high x, high y)``; a picture that does not occupy it
    is not returned, and neither is one of an element without a range.
    """

    if range_uor is None or not _usable_range(range_uor):
        return None
    dimension_type = int(definition.dimension_type)
    points = tuple(definition.points)
    if len(points) < 2:
        return None
    if dimension_type == _LEADER_TYPE:
        picture = _leader_picture(definition, points)
        tolerance = _RANGE_SLACK_UOR
    elif dimension_type in _LINEAR_TYPES:
        picture = _linear_picture(definition, points, master_per_uor, decode)
        tolerance = max(
            _RANGE_SLACK_UOR,
            _LINEAR_TOLERANCE_TEXT_HEIGHTS * abs(float(definition.text_height_uor)),
        )
    else:
        return None
    if picture is None:
        return None
    box = picture.box()
    if box is None or not all(math.isfinite(value) for value in box):
        return None
    if any(
        abs(drawn - stored) > tolerance
        for drawn, stored in zip(box, range_uor, strict=True)
    ):
        return None
    return picture


def _usable_range(range_uor: Box) -> bool:
    low_x, low_y, high_x, high_y = range_uor
    if not all(math.isfinite(value) for value in range_uor):
        return False
    # An element that was never given a range has an empty one at the origin.
    return high_x >= low_x and high_y >= low_y and (high_x > low_x or high_y > low_y)


# ---------------------------------------------------------------------------
# leader


def _leader_picture(definition: Any, points: Sequence[Any]) -> DimensionPicture | None:
    """Type 53: a line through the points and a terminator at the first one."""
    if bool(definition.is_quaternion) and not _lies_in_xy(definition, points):
        return None
    vertices = [_xy(point) for point in points]
    terminator = definition.leader_terminator
    if terminator is None:
        terminator = int(definition.right_terminator)
    if terminator not in (_ARROW, _DOT):
        return None
    picture = DimensionPicture(location=vertices[0])
    picture.polylines.append(vertices)
    if terminator == _DOT:
        picture.circles.append(
            (
                vertices[0],
                abs(float(definition.terminator_width_uor)) * _DOT_RADIUS_FACTOR,
            )
        )
    else:
        head = _arrowhead(
            vertices[0],
            _sub(vertices[1], vertices[0]),
            float(definition.terminator_width_uor),
            float(definition.terminator_height_uor),
        )
        if head is not None:
            picture.polylines.append(head)
    return picture


def _lies_in_xy(definition: Any, points: Sequence[Any]) -> bool:
    """Whether a 3D dimension is drawn in a plane parallel to XY.

    The stored quaternion is ``(w, x, y, z)``: a turn about Z alone has no
    ``x`` and no ``y``. The points must share their Z as well.
    """
    rotation = tuple(float(value) for value in definition.rotation)
    if abs(rotation[1]) > _UNIT_TOLERANCE or abs(rotation[2]) > _UNIT_TOLERANCE:
        return False
    heights = [float(point.uor[2]) for point in points]
    span = max(1.0, max(abs(value) for value in heights))
    return max(heights) - min(heights) <= _UNIT_TOLERANCE * span


# ---------------------------------------------------------------------------
# linear dimension


def _linear_picture(
    definition: Any,
    points: Sequence[Any],
    master_per_uor: float | None,
    decode: Callable[[bytes], str],
) -> DimensionPicture | None:
    """Types 1 and 2: the distance between consecutive points along the
    dimension line."""
    base = definition.base_direction
    witness = definition.witness_direction
    if base is None or witness is None or master_per_uor is None:
        return None
    u = (float(base[0]), float(base[1]))
    v = (float(witness[0]), float(witness[1]))
    if (
        abs(_norm(u) - 1.0) > _UNIT_TOLERANCE
        or abs(_norm(v) - 1.0) > _UNIT_TOLERANCE
        or abs(_dot(u, v)) > _UNIT_TOLERANCE
    ):
        return None
    left_terminator = int(definition.left_terminator)
    right_terminator = int(definition.right_terminator)
    if left_terminator not in (_ARROW, _DOT) or right_terminator not in (_ARROW, _DOT):
        return None
    scale = float(definition.scale)
    if not math.isfinite(scale) or scale <= 0.0 or master_per_uor <= 0.0:
        return None
    if int(definition.trailing_bytes):
        return None
    point_texts = definition.point_texts
    if point_texts is None or point_texts[0] or any(len(t) > 1 for t in point_texts):
        return None

    vertices = [_xy(point) for point in points]
    first = vertices[0]
    line_origin = _add(first, v, float(points[0].offset_uor))
    feet = [_add(line_origin, u, _dot(_sub(vertex, first), u)) for vertex in vertices]

    picture = DimensionPicture(location=feet[-1])
    left_witness = bool(definition.left_witness)
    right_witness = bool(definition.right_witness)
    if left_witness or right_witness:
        picture.extent_points += vertices
    witness_offset = float(definition.witness_offset_uor)
    witness_extension = float(definition.witness_extension_uor)
    for index, (vertex, foot) in enumerate(zip(vertices, feet, strict=True)):
        if not (left_witness if index == 0 else right_witness):
            continue
        gap = _dot(_sub(foot, vertex), v)
        if abs(gap) < _EPSILON:
            continue
        side = 1.0 if gap > 0.0 else -1.0
        end = _add(foot, v, side * witness_extension)
        if witness_offset < 0.0:
            # A negative offset: the line starts that far before the dimension
            # line, and never before the measured point.
            start = _add(foot, v, -side * min(-witness_offset, abs(gap)))
        elif abs(gap) > witness_offset:
            start = _add(vertex, v, side * witness_offset)
        else:
            start = foot
        picture.lines.append((start, end))

    text_direction = _text_direction(definition, u)
    up = (-text_direction[1], text_direction[0])
    text_height = float(definition.text_height_uor)
    text_width = float(definition.text_width_uor)
    lift = float(definition.text_lift_uor)
    leader = float(definition.minimum_leader_uor)
    arrow_width = float(definition.terminator_width_uor)
    arrow_height = float(definition.terminator_height_uor)
    wide_font = int(definition.font_id) < _FONT_TABLE_LIMIT

    for index in range(1, len(vertices)):
        start, end = feet[index - 1], feet[index]
        length = _norm(_sub(end, start))
        if length <= _EPSILON:
            return None
        axis = _unit(_sub(end, start))
        measured = _measured_text(definition, length * scale * master_per_uor)
        strings = point_texts[index]
        if strings:
            text = decode(bytes(strings[0]))
            if _VALUE_MARK in text:
                if measured is None:
                    return None
                text = text.replace(_VALUE_MARK, measured)
        elif measured is None:
            return None
        else:
            text = measured
        text = text.strip()
        if wide_font:
            width = max(0.0, len(text) - _LAST_CHARACTER_GAP) * text_width
        else:
            width = len(text) * text_width * _NARROW_ADVANCE

        # The terminators point inward while the text and two leaders fit
        # between the witness lines, and outward otherwise.
        outside = width + 2.0 * leader > length + _UNIT_TOLERANCE
        picture.lines.append((start, end))
        if outside:
            picture.lines.append((_add(start, axis, -leader), start))
            picture.lines.append((end, _add(end, axis, leader)))
        ends = (
            (start, left_terminator if index == 1 else right_terminator, 1.0),
            (end, right_terminator, -1.0),
        )
        for tip, terminator, inward in ends:
            if terminator == _DOT:
                picture.circles.append((tip, abs(arrow_width) * _DOT_RADIUS_FACTOR))
                continue
            direction = inward if not outside else -inward
            head = _arrowhead(
                tip,
                (axis[0] * direction, axis[1] * direction),
                arrow_width,
                arrow_height,
            )
            if head is not None:
                picture.polylines.append(head)

        if not text:
            continue
        offset = float(points[index].offset_uor)
        if offset:
            # The stored distance from the start of the segment to the start
            # of the text, along the reading direction.
            origin = start if _dot(_sub(end, start), text_direction) >= 0.0 else end
            left = _add(origin, text_direction, abs(offset))
            anchor = _add(left, up, lift)
            centred = False
        else:
            middle = _add(start, _sub(end, start), 0.5)
            left = _add(middle, text_direction, -width / 2.0)
            anchor = _add(middle, up, lift)
            centred = True
        picture.texts.append((text, anchor, text_direction, centred))
        low = _add(_add(left, up, lift), up, -_TEXT_BOX_BELOW * text_height)
        high = _add(_add(left, up, lift), up, _TEXT_BOX_ABOVE * text_height)
        picture.extent_points += [
            low,
            _add(low, text_direction, width),
            high,
            _add(high, text_direction, width),
        ]
        if picture.text_midpoint is None:
            picture.text_midpoint = _add(
                _add(left, text_direction, width / 2.0), up, lift + text_height / 2.0
            )

    if len(vertices) == 2:
        # One measured distance between two points: what an IR linear
        # dimension is.
        picture.dim_kind = "LINEAR"
        picture.measured = (vertices[0], vertices[1])
        picture.rotation_degrees = math.degrees(math.atan2(u[1], u[0]))
        picture.measurement_uor = _norm(_sub(feet[1], feet[0])) * scale
    return picture


# The first two of the four stored flag words say how a dimension writes its
# value. A measured value is written only for the combinations for which the
# displayed number is confirmed to be the measured length in master units:
#   0x0008, 0x0010  the public sample (ezdgn docs/v8/PROVENANCE.md), whose
#                   values are on its published screenshot
#   0x8121, 0x0000  found on files that are not redistributed, where the
#                   stored texts of such dimensions give their length in
#                   master units; no public evidence
# The bit of the first word that keeps trailing zeros is left out of the
# comparison. Another combination may ask for sub-units, unit labels or a
# notation this reader has no rule for, so its measured value is not written
# and the dimension is not drawn.
_VALUE_FORMATS = frozenset({(0x0008, 0x0010), (0x8121, 0x0000)})
_TRAILING_ZEROS_BIT = 0x0010


def _measured_text(definition: Any, value: float) -> str | None:
    """The measured value as the dimension writes it, or ``None`` for a
    format or an accuracy this reader has no rule for."""
    words = getattr(definition, "style_words", None)
    if words is None or len(words) < 2:
        return None
    if (int(words[0]) & ~_TRAILING_ZEROS_BIT, int(words[1])) not in _VALUE_FORMATS:
        return None
    decimals = definition.primary_decimals
    if decimals is None or not math.isfinite(value):
        return None
    text = f"{value:.{int(decimals)}f}"
    if decimals and not bool(definition.keeps_trailing_zeros):
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _text_direction(definition: Any, u: Point) -> Point:
    """The reading direction of the text: along the dimension line, turned so
    that it reads from the left, or upward on a vertical line.

    A V8 dimension stores the turn of the view it was placed in (option block
    12); left and right are those of that view.
    """
    view = _view_rotation(definition)
    seen = (
        u
        if view is None
        else (
            u[0] * view[0] + u[1] * view[1],
            u[0] * view[2] + u[1] * view[3],
        )
    )
    backward = seen[0] < -_EPSILON or (abs(seen[0]) <= _EPSILON and seen[1] < 0.0)
    return (-u[0], -u[1]) if backward else u


def _view_rotation(definition: Any) -> tuple[float, float, float, float] | None:
    for option in getattr(definition, "options", ()):
        data = bytes(option.data)
        if int(option.kind) == _VIEW_BLOCK_KIND and len(data) == _VIEW_BLOCK_BYTES:
            values = struct.unpack_from("<4d", data, 8)
            if all(math.isfinite(value) for value in values):
                return values
    return None


# ---------------------------------------------------------------------------
# geometry helpers


def _xy(point: Any) -> Point:
    return (float(point.uor[0]), float(point.uor[1]))


def _add(point: Point, direction: Point, factor: float = 1.0) -> Point:
    return (point[0] + direction[0] * factor, point[1] + direction[1] * factor)


def _sub(point: Point, other: Point) -> Point:
    return (point[0] - other[0], point[1] - other[1])


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _norm(a: Point) -> float:
    return math.hypot(a[0], a[1])


def _unit(a: Point) -> Point:
    length = _norm(a)
    return (a[0] / length, a[1] / length)


def _arrowhead(
    tip: Point, direction: Point, width: float, height: float
) -> list[Point] | None:
    """An open arrowhead: ``width`` long from ``tip`` along ``direction`` and
    ``height`` across, as its two strokes."""
    length = _norm(direction)
    if length <= _EPSILON or width <= 0.0 or height <= 0.0:
        return None
    along = (direction[0] / length, direction[1] / length)
    across = (-along[1], along[0])
    back = _add(tip, along, width)
    return [_add(back, across, height / 2.0), tip, _add(back, across, -height / 2.0)]


# ---------------------------------------------------------------------------
# IR


def convert_v7_dimension(
    source_entity: Any, common: dict[str, Any], context: Any
) -> list[dict[str, Any]]:
    """The IR entity of a V7 dimension element (``ezdgn.Dimension``)."""
    settings = context.drawing.design_settings
    scale = getattr(settings, "scale", None)
    origin = getattr(settings, "global_origin_master", None)
    if not scale or origin is None:
        # The importer falls back to units of resolution for such a design.
        scale, origin, master_per_uor = 1.0, (0.0, 0.0), None
    else:
        master_per_uor = float(scale)
    header = getattr(source_entity, "common_header", None)
    element_range = getattr(header, "range", None)
    range_uor: Box | None = None
    if element_range is not None:
        low, high = element_range.low_uor, element_range.high_uor
        range_uor = (float(low[0]), float(low[1]), float(high[0]), float(high[1]))
    encoding = str(getattr(context, "text_encoding", "latin-1") or "latin-1")
    return _convert(
        source_entity.definition,
        lambda: common,
        context,
        scale=float(scale),
        origin=(float(origin[0]), float(origin[1])),
        master_per_uor=master_per_uor,
        range_uor=range_uor,
        decode=lambda raw: _decode(raw, (encoding,)),
    )


def convert_v8_dimension(
    element: Any, context: Any, element_common: Callable[[Any, Any], dict[str, Any]]
) -> list[dict[str, Any]]:
    """The IR entity of a V8 element of the kind ``DIMENSION``.

    ``element_common`` makes the common fields of an entity; it is called for
    a dimension that is drawn only, as it gives the entity its id.
    """
    raw = getattr(element, "raw", None)
    if getattr(raw, "element_type", None) == _MULTILINE_ELEMENT_TYPE:
        context.skipped_counts[MULTILINE_KIND] += 1
        return []
    definition = getattr(element.data, "definition", None)
    if definition is None:
        context.skipped_counts[DIMENSION_KIND] += 1
        return []
    metadata = context.model.metadata
    scale = float(metadata.scale)
    global_origin = tuple(float(value) for value in metadata.global_origin_uor)
    low, high = element.common.range_uor
    return _convert(
        definition,
        lambda: element_common(element, context),
        context,
        scale=scale,
        origin=(global_origin[0] * scale, global_origin[1] * scale),
        master_per_uor=scale,
        range_uor=(float(low[0]), float(low[1]), float(high[0]), float(high[1])),
        decode=lambda raw: _decode(raw, ("utf-8", "cp1252")),
    )


def append_dimension_summary(context: Any) -> None:
    """One ``DGN_DIMENSION_REBUILT`` for the dimensions a conversion drew."""
    count = int(context.approximation_counts.get(DIMENSION_KIND, 0))
    if count <= 0:
        return
    context.diagnostics.append(
        ImportDiagnostic(
            code="DGN_DIMENSION_REBUILT",
            severity="warning",
            message=(
                f"Drew {count} DGN dimension(s) from their stored definition. "
                "The file holds no picture of a dimension: the layout is this "
                "reader's, and a measured value is written without unit labels "
                "or tolerances."
            ),
            source_kind=DIMENSION_KIND,
            action="approximated",
            details={"count": count},
        )
    )


def _decode(raw: bytes, encodings: Sequence[str]) -> str:
    for encoding in encodings:
        try:
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("latin-1")


def _convert(
    definition: Any,
    make_common: Callable[[], dict[str, Any]],
    context: Any,
    *,
    scale: float,
    origin: Point,
    master_per_uor: float | None,
    range_uor: Box | None,
    decode: Callable[[bytes], str],
) -> list[dict[str, Any]]:
    picture = build_dimension_picture(
        definition, master_per_uor=master_per_uor, range_uor=range_uor, decode=decode
    )
    text_height = abs(float(definition.text_height_uor)) * scale
    if picture is None or (picture.texts and text_height <= 0.0):
        context.skipped_counts[DIMENSION_KIND] += 1
        return []

    def place(point: Point) -> list[float]:
        return [point[0] * scale - origin[0], point[1] * scale - origin[1]]

    # The members and the definition are made first and checked as a whole.
    # A stored value far outside any drawing can overflow in the products
    # below, and a number that is not finite must not reach the document:
    # such a dimension is left out, as one that cannot be drawn.
    shapes: list[dict[str, Any]] = []
    for start, end in picture.lines:
        shapes.append({"kind": "LINE", "p1": place(start), "p2": place(end)})
    for polyline in picture.polylines:
        if len(polyline) == 2:
            shapes.append(
                {"kind": "LINE", "p1": place(polyline[0]), "p2": place(polyline[1])}
            )
        else:
            shapes.append(
                {
                    "kind": "LWPOLYLINE",
                    "vertices": [place(point) for point in polyline],
                    "closed": False,
                }
            )
    for center, radius in picture.circles:
        if radius * scale > 0.0:
            shapes.append(
                {"kind": "CIRCLE", "center": place(center), "radius": radius * scale}
            )
    text_width = abs(float(definition.text_width_uor)) * scale
    style_name = f"DGN_FONT_{int(definition.font_id)}"
    for text, anchor, direction, centred in picture.texts:
        fields: dict[str, Any] = {
            "kind": "TEXT",
            "insert": place(anchor),
            "height": text_height,
            "rotation": math.degrees(math.atan2(direction[1], direction[0])),
            "text": text,
            "style": style_name,
            "halign": "center" if centred else "left",
        }
        if text_width > 0.0:
            fields["width_factor"] = text_width / text_height
        shapes.append(fields)

    points: dict[str, Any] = {"location": place(picture.location)}
    points["text_midpoint"] = place(picture.text_midpoint or picture.location)
    if picture.measured is not None:
        points["p1"] = place(picture.measured[0])
        points["p2"] = place(picture.measured[1])
    details: dict[str, Any] = {
        "points": points,
        "text": " ".join(text for text, _, _, _ in picture.texts),
        "source_geometry": {
            "dimension_type": int(definition.dimension_type),
            "version": int(definition.version),
            "scale": float(definition.scale),
            "points": [place(_xy(point)) for point in definition.points],
            "primary_accuracy": int(definition.primary_accuracy),
            "option_kinds": [int(option.kind) for option in definition.options],
        },
    }
    if picture.rotation_degrees is not None:
        details["rotation"] = picture.rotation_degrees
    if picture.measurement_uor is not None and master_per_uor is not None:
        details["measurement"] = picture.measurement_uor * master_per_uor
    if not _all_finite(shapes) or not _all_finite(details):
        context.skipped_counts[DIMENSION_KIND] += 1
        return []

    common = make_common()
    members: list[dict[str, Any]] = []
    for shape in shapes:
        entity: dict[str, Any] = {"id": context.allocate_id(), "layer": common["layer"]}
        for key in ("linetype", "color"):
            if key in common:
                entity[key] = common[key]
        entity.update(shape)
        members.append(entity)
    if picture.texts:
        context.text_styles.setdefault(
            style_name, {"font": style_name, "height": text_height}
        )
    block_name = f"*DGN_D{common['source']['id']}"
    suffix = 2
    while block_name in context.blocks:
        block_name = f"*DGN_D{common['source']['id']}_{suffix}"
        suffix += 1
    context.blocks[block_name] = {
        "base_point": [0.0, 0.0],
        "entities": members,
        "metadata": {"dgn": {"dimension_picture": True}},
    }
    context.approximation_counts[DIMENSION_KIND] += 1
    return [
        {
            **common,
            "kind": "DIMENSION",
            "dim_kind": picture.dim_kind,
            "definition": {"block": block_name, **details},
        }
    ]


def _all_finite(value: Any) -> bool:
    """Whether every float in a nest of dicts and lists is a finite number."""

    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(_all_finite(item) for item in value.values())
    if isinstance(value, list | tuple):
        return all(_all_finite(item) for item in value)
    return True
