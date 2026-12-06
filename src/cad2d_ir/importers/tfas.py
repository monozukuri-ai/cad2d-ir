"""CADWe'll Tfas (TFS / TFX / TFT) to CAD 2D IR importer backed by :mod:`eztfas`.

A Tfas drawing is a stack of sheets. The sheets belong to layouts: the model,
and print layouts that show the model through windows. This adapter converts
the drawing of the model layout, as Tfas shows it:

* a sheet of the model layout becomes a layer named after the sheet. A sheet
  that was not displayed when the drawing was saved is a hidden layer
  (``TFAS_SHEETS_AS_LAYERS``). Sheets of print layouts are left out
  (``TFAS_LAYOUT_SHEETS_SKIPPED``);
* Tfas has layers of its own inside a sheet. The shapes of a Tfas layer that
  was not displayed when the drawing was saved go to a hidden layer named
  ``sheet / layer`` (``TFAS_HIDDEN_LAYERS``); the name of the Tfas layer of
  every shape is kept in ``metadata.tfas.layer``;
* the shapes of a sheet come from every nesting level of its figures (pipes,
  ducts, placed parts, dimensions), in the coordinates the file stores:
  millimetres on paper multiplied by the drawing scale. The drawing scale and
  the paper are in ``header.metadata.tfas``;
* a shape whose outline is stored as not drawn (construction geometry, another
  representation of a part, the end of a pipe that continues in the next part)
  is left out (``TFAS_HIDDEN_SHAPES_SKIPPED``), and so is a point, which marks
  a reference position of a figure (``TFAS_POINTS_SKIPPED``);
* the solid fill of a polygon becomes a solid ``HATCH``. Fills are listed
  before everything else: Tfas paints them behind the lines of every sheet;
* a text is laid out in character cells: its height is the cell height, and a
  cell that is not square becomes a width factor. A size given on paper is
  multiplied by the drawing scale;
* a shape has the colour, the line type and the line width it carries itself
  or takes from its Tfas layer. Where neither names one, Tfas chooses one as
  it draws; here the value is left to the layer of the IR, which has the
  default colour and a continuous line (``TFAS_ATTRIBUTES_DEFAULTED``);
* line types are named after the DXF line types of the same look, with dash
  lengths in millimetres on paper (``header.linetype_scale`` is the drawing
  scale). The lengths are approximate, and a line type whose pattern is not
  known is a continuous line (``TFAS_LINETYPE_PATTERN_UNKNOWN``);
* a black line is the colour that contrasts with the background (ACI 7).

Colours, line types, line widths and Tfas layers need ``eztfas`` 0.1.0a3 or
later; with an older ``eztfas`` every shape takes the defaults of its layer and
the shapes of hidden Tfas layers are drawn (``TFAS_STYLES_UNAVAILABLE``).
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cad2d_ir.importers.base import (
    ImportDiagnostic,
    ImporterError,
    ImportOptions,
    ImportResult,
    MissingOptionalDependencyError,
)
from cad2d_ir.schema import validate_ir

# eztfas's defaults (64 MiB of input, one million records) are sized for
# untrusted input; a production drawing can be larger. Budgets are ceilings,
# not allocations.
DEFAULT_PARSE_LIMITS: dict[str, int] = {
    "max_input_bytes": 1024**3,
    "max_block_bytes": 1024**3,
    "max_expanded_bytes": 2 * 1024**3,
    "max_records": 20_000_000,
}

CONTINUOUS = "CONTINUOUS"
_EPSILON = 1e-9
_TAU = 2.0 * math.pi
_MISSING: Any = object()

# Line types by the kind and the number eztfas reports: the DXF line type of
# the same look, and dash and gap lengths in millimetres on paper. The lengths
# are approximate. A zigzag line has no dash pattern and is drawn continuous.
_LINE_TYPES: dict[tuple[str, int], tuple[str, str, tuple[float, ...]]] = {
    ("basic", 1): ("DASHED", "Dashed line", (3.0, -1.0)),
    ("basic", 2): ("HIDDEN", "Hidden line", (1.5, -0.75)),
    ("basic", 3): ("CENTER2", "Chain line", (10.0, -0.6, 1.2, -0.6)),
    ("basic", 4): (
        "PHANTOM2",
        "Chain line with two dots",
        (10.0, -0.6, 1.2, -0.6, 1.2, -0.6),
    ),
    ("extended", 20): ("DASHED2", "Short dashed line", (1.5, -0.5)),
    ("extended", 72): ("CENTER", "Long chain line", (40.0, -1.0, 2.5, -1.0)),
    ("extended", 73): ("ZIGZAG", "Zigzag line", ()),
    ("extended", 74): ("ZIGZAG", "Zigzag line", ()),
    ("extended", 97): ("HIDDEN2", "Short hidden line", (0.75, -0.375)),
}
_LINE_TYPES_BY_NAME: dict[str, tuple[str, str, tuple[float, ...]]] = {
    entry[0]: entry for entry in _LINE_TYPES.values()
}
# Line types of eztfas that are a continuous line.
_CONTINUOUS_TYPES = frozenset({("basic", 0)})

# The point of a text that sits on its insertion point, by the stored code.
_TEXT_ANCHORS: dict[int, tuple[str, str]] = {
    1: ("left", "bottom"),
    2: ("center", "bottom"),
    3: ("right", "bottom"),
    4: ("center", "middle"),
    5: ("left", "top"),
}

_KIND_NAMES: dict[str, str] = {
    "Point": "POINT",
    "Line": "LINE",
    "Arc": "ARC",
    "Circle": "CIRCLE",
    "Polyline": "POLYLINE",
    "Ellipse": "ELLIPSE",
    "Text": "TEXT",
}
# Kinds whose line type shows.
_STROKED = frozenset({"LINE", "ARC", "CIRCLE", "POLYLINE", "ELLIPSE"})


@dataclass(slots=True)
class _ConversionContext:
    options: ImportOptions
    #: Drawing scale denominator: millimetres on paper times this are drawing units.
    scale: float
    linetypes: dict[str, dict[str, Any]] = field(default_factory=dict)
    text_styles: dict[str, dict[str, Any]] = field(default_factory=dict)
    diagnostics: list[ImportDiagnostic] = field(default_factory=list)
    converted_counts: Counter[str] = field(default_factory=Counter)
    skipped_counts: Counter[str] = field(default_factory=Counter)
    counts: Counter[str] = field(default_factory=Counter)
    #: Line types without a known pattern, by the name they have in the IR.
    unknown_linetypes: Counter[str] = field(default_factory=Counter)
    #: Text alignment codes that are not identified.
    unknown_anchors: Counter[int] = field(default_factory=Counter)
    #: IR layers for the shapes of Tfas layers that are not displayed, by the
    #: layer of the sheet and the name of the Tfas layer.
    hidden_layers: dict[tuple[str, str], str] = field(default_factory=dict)
    layers: dict[str, Any] = field(default_factory=dict)
    layer_names: set[str] = field(default_factory=set)
    next_entity_number: int = 1

    def allocate_id(self) -> str:
        entity_id = f"TFAS_E{self.next_entity_number:08d}"
        self.next_entity_number += 1
        return entity_id

    def add_converted(self, entity: dict[str, Any]) -> dict[str, Any]:
        self.converted_counts[str(entity["kind"])] += 1
        return entity


def default_limits(eztfas: Any) -> Any:
    """``eztfas`` parse limits with budgets sized for production drawings."""
    return eztfas.ParseLimits(**DEFAULT_PARSE_LIMITS)


def convert_tfas_file_to_ir(
    path: str | Path,
    *,
    options: ImportOptions | None = None,
    limits: Any = None,
    source_name: str | None = None,
) -> ImportResult:
    """Convert a Tfas drawing (TFS, TFX) or template (TFT) file to IR.

    The file is identified by content. ``limits`` is an ``eztfas.ParseLimits``;
    the default raises ``eztfas``'s budgets (see ``DEFAULT_PARSE_LIMITS``).
    ``source_name`` is the name the drawing has for its user, when ``path`` is
    a temporary copy under another name.
    """
    try:
        import eztfas
    except ImportError as exc:
        raise MissingOptionalDependencyError(
            "Tfas support requires the optional dependency eztfas; "
            'install it with `pip install "cad2d-ir[tfas]"`.'
        ) from exc

    source_path = Path(path)
    try:
        document = eztfas.readfile(
            source_path,
            limits=limits if limits is not None else default_limits(eztfas),
        )
    except eztfas.UnsupportedTfasError as exc:
        raise ImporterError(f"Unsupported Tfas file {source_path}: {exc}") from exc
    except eztfas.TfasLimitError as exc:
        raise ImporterError(
            f"Tfas file {source_path} exceeds a read limit: {exc}"
        ) from exc
    except eztfas.TfasError as exc:
        raise ImporterError(f"Failed to read Tfas file {source_path}: {exc}") from exc
    except OSError as exc:
        raise ImporterError(f"Failed to read Tfas file {source_path}: {exc}") from exc
    return tfas_document_to_ir(
        document,
        source_name=source_name if source_name is not None else source_path.name,
        source_sha256=_sha256_file(source_path),
        parser_version=str(eztfas.__version__),
        options=options,
    )


def tfas_document_to_ir(
    document: Any,
    *,
    source_name: str | None = None,
    source_sha256: str | None = None,
    parser_version: str | None = None,
    options: ImportOptions | None = None,
) -> ImportResult:
    """Convert an ``eztfas.Document`` to IR."""
    import_options = options or ImportOptions()
    stored_scale = document.scale_denominator
    scale = float(stored_scale) if stored_scale is not None else 1.0
    if not (math.isfinite(scale) and scale > 0):
        stored_scale, scale = None, 1.0
    context = _ConversionContext(options=import_options, scale=scale)

    layers = context.layers
    sheet_records: list[dict[str, Any]] = []
    fills: list[dict[str, Any]] = []
    outlines: list[dict[str, Any]] = []
    used_names = context.layer_names
    for index, sheet in enumerate(document.sheets):
        in_model = sheet.in_model
        record: dict[str, Any] = {
            "name": str(sheet.name),
            "layout": "model"
            if in_model
            else ("unknown" if in_model is None else "print"),
        }
        for key, value in (
            ("displayed", sheet.displayed),
            ("editable", sheet.editable),
            ("current", sheet.current),
        ):
            if value is not None:
                record[key] = bool(value)
        if sheet.scale_denominator is not None:
            record["scale"] = float(sheet.scale_denominator)
        sheet_records.append(record)
        context.counts["spatial_shapes"] += int(sheet.spatial_shapes)
        context.counts["unread_shapes"] += int(sheet.unread_shapes)
        if in_model is False:
            context.counts["layout_sheets"] += 1
            continue
        if in_model is None:
            context.counts["unknown_layout_sheets"] += 1
        context.counts["model_sheets"] += 1
        displayed = sheet.displayed is not False
        if not displayed:
            context.counts["hidden_sheets"] += 1
        name = _unique_name(str(sheet.name).strip() or f"Sheet{index + 1}", used_names)
        record["layer"] = name
        layers[name] = {
            "color": 7,
            "linetype": CONTINUOUS,
            "visible": displayed,
            "metadata": {"tfas": {"sheet": index}},
        }
        for shape in sheet.shapes():
            _convert_shape_safe(shape, name, context, fills, outlines)

    paper = _paper(document.paper, scale)
    header_metadata: dict[str, Any] = {"sheets": sheet_records}
    if stored_scale is not None:
        header_metadata["paper_scale"] = scale
    if paper is not None:
        header_metadata["paper"] = paper
    discipline = document.saved_discipline
    if discipline:
        header_metadata["discipline"] = str(discipline)

    raw = document.raw
    unread_blocks = [int(block) for block in document.unread_sheet_blocks]
    complete = not unread_blocks and not context.counts["unread_shapes"]
    source: dict[str, Any] = {
        "format": "tfas",
        "version": str(int(raw.header_build)),
        "metadata": {
            "tfas": {
                "parser": "eztfas",
                "parser_version": parser_version,
                "storage_layout": str(raw.storage_layout),
                "complete": complete,
            }
        },
    }
    if source_name is not None:
        source["name"] = source_name
    if source_sha256 is not None:
        source["sha256"] = source_sha256

    header: dict[str, Any] = {
        "units": "mm",
        "angle_unit": "deg",
        "coord_space": "world",
        "metadata": {"tfas": header_metadata},
    }
    if abs(scale - 1.0) > _EPSILON:
        # Line-type patterns are millimetres on paper.
        header["linetype_scale"] = scale
    tables: dict[str, Any] = {
        "layers": layers,
        "linetypes": {
            CONTINUOUS: {"description": "Continuous line", "pattern_mm": []},
            **dict(sorted(context.linetypes.items())),
        },
    }
    if context.text_styles:
        tables["text_styles"] = context.text_styles
    # Tfas paints the fills of every sheet behind the lines.
    entities = fills + outlines
    ir_document: dict[str, Any] = {
        "format": "cad2d-ir",
        "version": import_options.ir_version,
        "header": header,
        "source": source,
        "tables": tables,
        "entities": entities,
    }

    _append_summary_diagnostics(context, sheet_records, unread_blocks, paper)
    if import_options.validate:
        validate_ir(ir_document)

    statistics: dict[str, Any] = {
        "source_format": "tfas",
        "storage_layout": str(raw.storage_layout),
        "read_complete": complete,
        "sheets": len(sheet_records),
        "model_sheets": context.counts["model_sheets"],
        "hidden_sheets": context.counts["hidden_sheets"],
        "skipped_layout_sheets": context.counts["layout_sheets"],
        "source_shapes": context.counts["shapes"],
        "hidden_shapes": context.counts["hidden_shapes"],
        "hidden_layer_shapes": context.counts["hidden_layer_shapes"],
        "skipped_points": context.counts["points"],
        "converted_entities": len(entities),
        "converted_entity_counts": {
            kind: count
            for kind, count in sorted(context.converted_counts.items())
            if count > 0
        },
        "skipped_entities": sum(context.skipped_counts.values()),
        "skipped_entity_counts": dict(sorted(context.skipped_counts.items())),
    }
    return ImportResult(
        document=ir_document, diagnostics=context.diagnostics, statistics=statistics
    )


# ---------------------------------------------------------------------------
# Tables


def _unique_name(name: str, used: set[str]) -> str:
    candidate, number = name, 1
    while candidate in used:
        number += 1
        candidate = f"{name} ({number})"
    used.add(candidate)
    return candidate


def _paper(paper: Any, scale: float) -> dict[str, Any] | None:
    """The paper of the drawing, from its two corners in drawing coordinates."""
    if paper is None:
        return None
    try:
        (x0, y0), (x1, y1) = paper
        left, right = sorted((float(x0), float(x1)))
        bottom, top = sorted((float(y0), float(y1)))
    except (TypeError, ValueError):
        return None
    width, height = right - left, top - bottom
    if not (
        all(math.isfinite(value) for value in (left, right, bottom, top))
        and width > 0
        and height > 0
    ):
        return None
    return {
        "width_mm": round(width / scale, 6),
        "height_mm": round(height / scale, 6),
        "extent": [left, bottom, right, top],
    }


def _line_color(shape: Any, context: _ConversionContext) -> int | str | None:
    index = getattr(shape, "color_index", _MISSING)
    if index is _MISSING:
        return None
    if index is not None:
        number = int(index)
        if number in (0, 7):
            return 7
        if 1 <= number <= 255:
            return number
        context.counts["color_index_out_of_range"] += 1
        return None
    rgb = shape.color_rgb
    if rgb is None:
        return None
    red, green, blue = (int(value) & 0xFF for value in rgb)
    if red == green == blue == 0:
        # Drawn on a white background: the colour that contrasts with it.
        return 7
    return f"#{red:02X}{green:02X}{blue:02X}"


def _line_type(shape: Any, context: _ConversionContext) -> str | None:
    """Name of the IR line type of a shape; ``None`` where it follows its layer."""
    kind = shape.line_type_kind
    if kind is None:
        return None
    if kind == "custom":
        name = str(shape.line_type_name or "").strip()
        if not name:
            return None
        if name.upper() == CONTINUOUS:
            return CONTINUOUS
        entry = _LINE_TYPES_BY_NAME.get(name.upper())
        if entry is None:
            context.linetypes.setdefault(
                name, {"description": "Tfas line type", "pattern_mm": []}
            )
            context.unknown_linetypes[name] += 1
            return name
    else:
        key = (str(kind), int(shape.line_type_code))
        if key in _CONTINUOUS_TYPES:
            return CONTINUOUS
        entry = _LINE_TYPES.get(key)
        if entry is None:
            name = f"TFAS_{str(kind).upper()}_{key[1]}"
            context.linetypes.setdefault(
                name,
                {"description": f"Tfas {kind} line type {key[1]}", "pattern_mm": []},
            )
            context.unknown_linetypes[name] += 1
            return name
    name, description, pattern = entry
    context.linetypes.setdefault(
        name, {"description": description, "pattern_mm": list(pattern)}
    )
    return name


# ---------------------------------------------------------------------------
# Shapes


def _hidden_layer(shape: Any, sheet_layer: str, context: _ConversionContext) -> str:
    """The IR layer for a shape whose Tfas layer is not displayed."""
    name = str(getattr(shape, "layer_name", None) or "").strip()
    key = (sheet_layer, name)
    layer = context.hidden_layers.get(key)
    if layer is None:
        label = name or "-"
        layer = _unique_name(f"{sheet_layer} / {label}", context.layer_names)
        context.hidden_layers[key] = layer
        context.layers[layer] = {
            "color": 7,
            "linetype": CONTINUOUS,
            "visible": False,
            "metadata": {
                "tfas": {
                    "sheet": context.layers[sheet_layer]["metadata"]["tfas"]["sheet"],
                    "layer": name,
                }
            },
        }
    return layer


def _convert_shape_safe(
    shape: Any,
    layer: str,
    context: _ConversionContext,
    fills: list[dict[str, Any]],
    outlines: list[dict[str, Any]],
) -> None:
    kind = _KIND_NAMES.get(type(shape).__name__, type(shape).__name__.upper())
    context.counts["shapes"] += 1
    try:
        _convert_shape(shape, kind, layer, context, fills, outlines)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError) as exc:
        if context.options.strict:
            raise ImporterError(
                f"Failed to convert Tfas {kind} at record {_source_id(shape)}: {exc}"
            ) from exc
        context.skipped_counts[kind] += 1
        context.diagnostics.append(
            ImportDiagnostic(
                code="TFAS_ENTITY_CONVERSION_FAILED",
                severity="error",
                message=f"Failed to convert Tfas {kind}: {exc}",
                source_id=_source_id(shape),
                source_kind=kind,
                action="skipped",
            )
        )


def _convert_shape(
    shape: Any,
    kind: str,
    layer: str,
    context: _ConversionContext,
    fills: list[dict[str, Any]],
    outlines: list[dict[str, Any]],
) -> None:
    hidden = bool(shape.hidden)
    drawn = not hidden and kind != "POINT"
    fill = shape.fill if kind == "POLYLINE" else None
    if (drawn or fill is not None) and getattr(shape, "layer_displayed", None) is False:
        # The Tfas layer of the shape was not displayed when the drawing was saved.
        layer = _hidden_layer(shape, layer, context)
        context.counts["hidden_layer_shapes"] += 1
    if fill is not None:
        # Painted also where the outline is not drawn.
        fills.append(_fill_hatch(shape, fill, layer, context))
    if hidden:
        context.counts["hidden_shapes"] += 1
        return
    if kind == "POINT":
        _xy(shape.position)
        context.counts["points"] += 1
        return
    geometry = _geometry(shape, kind, context)
    if geometry is None:
        return
    entity = {**_common(shape, kind, layer, context), **geometry}
    if kind == "TEXT" and context.options.entity_provenance:
        entity["metadata"]["tfas"].update(
            anchor=int(shape.anchor),
            cell=[float(shape.width), float(shape.height)],
            paper_sized=bool(shape.paper_sized),
        )
    outlines.append(context.add_converted(entity))


def _common(
    shape: Any, kind: str, layer: str, context: _ConversionContext
) -> dict[str, Any]:
    result: dict[str, Any] = {"id": context.allocate_id(), "layer": layer}
    if getattr(shape, "line_type_kind", _MISSING) is _MISSING:
        context.counts["unstyled"] += 1
    else:
        color = _line_color(shape, context)
        if color is not None:
            result["color"] = color
        else:
            context.counts["color_defaulted"] += 1
        if kind in _STROKED:
            line_type = _line_type(shape, context)
            if line_type is None:
                context.counts["linetype_defaulted"] += 1
            elif line_type != CONTINUOUS:
                result["linetype"] = line_type
            width = shape.line_width_mm
            if width is not None and math.isfinite(float(width)) and float(width) > 0:
                result["lineweight_mm"] = round(float(width), 4)
    if context.options.entity_provenance:
        result["source"] = {"format": "tfas", "id": _source_id(shape), "kind": kind}
        metadata: dict[str, Any] = {
            "figure": int(shape.figure),
            "figure_type": int(shape.figure_type),
            "owner_type": int(shape.owner_type),
            "depth": int(shape.depth),
            "flags": int(shape.flags),
        }
        layer_name = getattr(shape, "layer_name", None)
        if layer_name:
            metadata["layer"] = str(layer_name)
        result["metadata"] = {"tfas": metadata}
    return result


def _source_id(shape: Any) -> str:
    try:
        return ":".join(str(int(part)) for part in shape.source)
    except (AttributeError, TypeError, ValueError):
        return "?"


def _fill_hatch(
    shape: Any, fill: Any, layer: str, context: _ConversionContext
) -> dict[str, Any]:
    vertices = [_xy(point) for point in shape.points]
    if len(vertices) < 3:
        raise ValueError("a filled polygon needs three points")
    red, green, blue = (int(value) & 0xFF for value in fill)
    hatch: dict[str, Any] = {
        "id": context.allocate_id(),
        "kind": "HATCH",
        "layer": layer,
        "color": f"#{red:02X}{green:02X}{blue:02X}",
        "solid": True,
        "loops": [{"vertices": vertices, "is_outer": True}],
        # Kept without provenance too: a consumer may treat a paint fill unlike
        # a line colour (a white fill hides what is behind it).
        "metadata": {"tfas": {"fill": True}},
    }
    if context.options.entity_provenance:
        hatch["source"] = {
            "format": "tfas",
            "id": _source_id(shape),
            "kind": "POLYLINE",
        }
    context.counts["fills"] += 1
    return context.add_converted(hatch)


def _geometry(
    shape: Any, kind: str, context: _ConversionContext
) -> dict[str, Any] | None:
    if kind == "LINE":
        return {"kind": "LINE", "p1": _xy(shape.start), "p2": _xy(shape.end)}
    if kind == "ARC":
        center = _xy(shape.center)
        radius = _positive(shape.radius, "arc radius")
        start, end = _xy(shape.start), _xy(shape.end)
        start_angle = math.degrees(
            math.atan2(start[1] - center[1], start[0] - center[0])
        )
        end_angle = math.degrees(math.atan2(end[1] - center[1], end[0] - center[0]))
        return {
            "kind": "ARC",
            "center": center,
            "radius": radius,
            "start_angle": start_angle % 360.0,
            "end_angle": end_angle % 360.0,
            "ccw": True,
        }
    if kind == "CIRCLE":
        return {
            "kind": "CIRCLE",
            "center": _xy(shape.center),
            "radius": _positive(shape.radius, "circle radius"),
        }
    if kind == "POLYLINE":
        vertices = [_xy(point) for point in shape.points]
        if len(vertices) < 2:
            raise ValueError("a polyline needs two points")
        return {
            "kind": "LWPOLYLINE",
            "vertices": vertices,
            "closed": bool(shape.closed),
        }
    if kind == "ELLIPSE":
        return _ellipse(shape)
    if kind == "TEXT":
        return _text(shape, context)
    raise ValueError(f"shape kind {kind} is not converted")


def _ellipse(shape: Any) -> dict[str, Any]:
    center = _xy(shape.center)
    major = _positive(shape.radii[0], "ellipse radius")
    minor = _positive(shape.radii[1], "ellipse radius")
    rotation = math.radians(float(shape.rotation_degrees))
    if not math.isfinite(rotation):
        raise ValueError("ellipse rotation is not finite")
    cos_r, sin_r = math.cos(rotation), math.sin(rotation)

    def parameter(point: Any) -> float:
        # The angle on the circle the ellipse is stretched from, in its own axes.
        dx, dy = point[0] - center[0], point[1] - center[1]
        along, across = dx * cos_r + dy * sin_r, -dx * sin_r + dy * cos_r
        return math.atan2(across / minor, along / major)

    partial = shape.start is not None and shape.end is not None
    start = parameter(_xy(shape.start)) if partial else 0.0
    end = parameter(_xy(shape.end)) if partial else _TAU
    if major < minor:
        # IR wants the longer axis first; the parameter moves with the axis.
        major, minor = minor, major
        rotation += math.pi / 2.0
        start -= math.pi / 2.0
        end -= math.pi / 2.0
    if partial:
        # Parameters in [0, 2π), the end after the start.
        start, end = (
            0.0 if _TAU - value % _TAU < _EPSILON else value % _TAU
            for value in (start, end)
        )
        if end - start < _EPSILON:
            end += _TAU
    return {
        "kind": "ELLIPSE",
        "center": center,
        "major_axis": [major * math.cos(rotation), major * math.sin(rotation)],
        "ratio": min(minor / major, 1.0),
        "start_param": start,
        "end_param": end,
    }


def _mtext_escape(line: str) -> str:
    return line.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _text(shape: Any, context: _ConversionContext) -> dict[str, Any] | None:
    contents = str(shape.text)
    if not contents.strip():
        context.skipped_counts["TEXT"] += 1
        context.counts["empty_text"] += 1
        return None
    # A size given on paper grows with the drawing scale.
    factor = context.scale if shape.paper_sized else 1.0
    height = float(shape.height) * factor
    if not (math.isfinite(height) and height > 0):
        raise ValueError("text height must be positive")
    fields: dict[str, Any] = {
        "insert": _xy(shape.insert),
        "height": height,
        "rotation": float(shape.rotation_degrees),
    }
    if not math.isfinite(fields["rotation"]):
        raise ValueError("text rotation is not finite")
    width_factor: float | None = None
    width = float(shape.width) * factor
    if math.isfinite(width) and width > 0:
        candidate = width / height
        if 0.05 <= candidate <= 20.0 and abs(candidate - 1.0) > 1e-6:
            width_factor = round(candidate, 6)
    anchor = int(shape.anchor)
    alignment = _TEXT_ANCHORS.get(anchor)
    if alignment is None:
        context.unknown_anchors[anchor] += 1
        alignment = _TEXT_ANCHORS[1]
    halign, valign = alignment
    font = str(shape.font or "").strip()
    if font.startswith("@"):
        # A font for vertical writing; the text is laid out horizontally.
        font = font[1:]
        context.counts["text_vertical"] += 1
    if font and "�" not in font:
        context.text_styles.setdefault(font, {"font": font})
        fields["style"] = font
    if "\n" in contents:
        text = "\\P".join(_mtext_escape(line) for line in contents.split("\n"))
        if width_factor is not None:
            text = f"\\W{width_factor:g};{text}"
        fields.update(kind="MTEXT", text=text, attach=f"{valign}_{halign}")
    else:
        fields.update(kind="TEXT", text=contents, halign=halign, valign=valign)
        if width_factor is not None:
            fields["width_factor"] = width_factor
    return fields


# ---------------------------------------------------------------------------
# Diagnostics


def _append_summary_diagnostics(
    context: _ConversionContext,
    sheets: list[dict[str, Any]],
    unread_blocks: list[int],
    paper: dict[str, Any] | None,
) -> None:
    diagnostics = context.diagnostics
    counts = context.counts
    paper_text = (
        f"; the paper is {paper['width_mm']:g} × {paper['height_mm']:g} mm"
        if paper is not None
        else ""
    )
    diagnostics.append(
        ImportDiagnostic(
            code="TFAS_SHEETS_AS_LAYERS",
            severity="info",
            message=(
                f"{counts['model_sheets']} sheets of the model layout were converted "
                f"to layers named after the sheets; {counts['hidden_sheets']} of them "
                "were not displayed when the drawing was saved and are hidden layers. "
                f"The drawing scale is {_scale_label(context.scale)}{paper_text} "
                "(header.metadata.tfas)."
            ),
            action="normalized",
            details={
                "sheets": counts["model_sheets"],
                "hidden_sheets": counts["hidden_sheets"],
                "paper_scale": context.scale,
                "paper": paper,
            },
        )
    )
    if counts["layout_sheets"]:
        diagnostics.append(
            ImportDiagnostic(
                code="TFAS_LAYOUT_SHEETS_SKIPPED",
                severity="warning",
                message=(
                    f"{counts['layout_sheets']} sheets belong to print layouts, which "
                    "show the model through windows; only the model layout was "
                    "converted."
                ),
                action="skipped",
                details={
                    "count": counts["layout_sheets"],
                    "sheets": [
                        sheet["name"] for sheet in sheets if sheet["layout"] == "print"
                    ],
                },
            )
        )
    if counts["unknown_layout_sheets"]:
        diagnostics.append(
            ImportDiagnostic(
                code="TFAS_SHEET_LAYOUT_UNKNOWN",
                severity="warning",
                message=(
                    f"The layout of {counts['unknown_layout_sheets']} sheets could not "
                    "be read; they were taken as sheets of the model layout."
                ),
                action="assumed",
                details={"count": counts["unknown_layout_sheets"]},
            )
        )
    if unread_blocks or counts["unread_shapes"]:
        diagnostics.append(
            ImportDiagnostic(
                code="TFAS_PARTIAL_READ",
                severity="warning",
                message=(
                    f"eztfas could not read every part of the drawing: "
                    f"{len(unread_blocks)} sheets and {counts['unread_shapes']} shapes "
                    "of kinds it does not read. They are left out."
                ),
                action="skipped",
                details={
                    "unread_sheets": len(unread_blocks),
                    "unread_shapes": counts["unread_shapes"],
                },
            )
        )

    def summary(
        key: str, code: str, severity: str, action: str, message: str, **details: Any
    ) -> None:
        if counts[key]:
            diagnostics.append(
                ImportDiagnostic(
                    code=code,
                    severity=severity,  # type: ignore[arg-type]
                    message=message.format(count=counts[key]),
                    action=action,
                    details={"count": counts[key], **details},
                )
            )

    summary(
        "hidden_shapes",
        "TFAS_HIDDEN_SHAPES_SKIPPED",
        "info",
        "skipped",
        "{count} shapes whose outline is stored as not drawn (construction "
        "geometry, other representations of a part, joined ends of pipes and "
        "ducts) were left out, as Tfas does not draw them.",
    )
    summary(
        "points",
        "TFAS_POINTS_SKIPPED",
        "info",
        "skipped",
        "{count} points, which mark reference positions of figures such as "
        "dimensions, were left out.",
    )
    summary(
        "spatial_shapes",
        "TFAS_3D_GEOMETRY_SKIPPED",
        "info",
        "skipped",
        "{count} vertex lists of the 3D model are not part of the 2D drawing and "
        "were left out.",
    )
    if counts["unstyled"]:
        diagnostics.append(
            ImportDiagnostic(
                code="TFAS_STYLES_UNAVAILABLE",
                severity="warning",
                message=(
                    "The installed eztfas does not report colours, line types, line "
                    "widths and the state of Tfas layers (eztfas 0.1.0a3 or later "
                    "does); every shape takes the default colour and a continuous "
                    "line, and shapes of hidden Tfas layers are drawn."
                ),
                action="assumed",
                details={"count": counts["unstyled"]},
            )
        )
    if context.hidden_layers:
        diagnostics.append(
            ImportDiagnostic(
                code="TFAS_HIDDEN_LAYERS",
                severity="info",
                message=(
                    f"{counts['hidden_layer_shapes']} shapes are on Tfas layers that "
                    "were not displayed when the drawing was saved; they were put on "
                    f"{len(context.hidden_layers)} hidden layers named after the "
                    "sheet and the Tfas layer."
                ),
                action="normalized",
                details={
                    "count": counts["hidden_layer_shapes"],
                    "layers": sorted(context.hidden_layers.values()),
                },
            )
        )
    if counts["color_defaulted"] or counts["linetype_defaulted"]:
        diagnostics.append(
            ImportDiagnostic(
                code="TFAS_ATTRIBUTES_DEFAULTED",
                severity="info",
                message=(
                    f"{counts['color_defaulted']} shapes have no colour and "
                    f"{counts['linetype_defaulted']} no line type of their own or of "
                    "their Tfas layer; Tfas chooses these as it draws. Here they "
                    "take the default colour and a continuous line."
                ),
                action="assumed",
                details={
                    "color": counts["color_defaulted"],
                    "linetype": counts["linetype_defaulted"],
                },
            )
        )
    if context.unknown_linetypes:
        diagnostics.append(
            ImportDiagnostic(
                code="TFAS_LINETYPE_PATTERN_UNKNOWN",
                severity="info",
                message=(
                    f"{sum(context.unknown_linetypes.values())} shapes use "
                    f"{len(context.unknown_linetypes)} line types whose dash pattern "
                    "is not known; they are drawn as continuous lines."
                ),
                action="approximated",
                details={
                    "count": sum(context.unknown_linetypes.values()),
                    "linetypes": dict(sorted(context.unknown_linetypes.items())),
                },
            )
        )
    summary(
        "text_vertical",
        "TFAS_TEXT_VERTICAL_IGNORED",
        "info",
        "normalized",
        "{count} texts in a font for vertical writing are laid out horizontally.",
    )
    if context.unknown_anchors:
        diagnostics.append(
            ImportDiagnostic(
                code="TFAS_TEXT_ANCHOR_UNKNOWN",
                severity="info",
                message=(
                    f"{sum(context.unknown_anchors.values())} texts have an alignment "
                    "that is not identified; their insertion point was taken as the "
                    "lower left corner."
                ),
                action="assumed",
                details={
                    "count": sum(context.unknown_anchors.values()),
                    "codes": {
                        str(code): count
                        for code, count in sorted(context.unknown_anchors.items())
                    },
                },
            )
        )


# ---------------------------------------------------------------------------
# Helpers


def _scale_label(scale: float) -> str:
    if scale >= 1.0:
        return f"1:{scale:g}"
    return f"{1.0 / scale:g}:1"


def _xy(point: Any) -> list[float]:
    x, y = float(point[0]), float(point[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("coordinate is not finite")
    return [x, y]


def _positive(value: Any, label: str) -> float:
    number = float(value)
    if not (math.isfinite(number) and number > 0):
        raise ValueError(f"{label} must be positive")
    return number


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
