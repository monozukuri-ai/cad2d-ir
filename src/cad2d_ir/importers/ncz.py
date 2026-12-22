"""Netcad NCZ to CAD 2D IR importer backed by :mod:`ezncz`.

An NCZ drawing is one model space in map coordinates, with libraries of named
definitions beside it. This adapter converts the model space:

* coordinates are kept as stored: X is the easting and Y the northing. The
  file names no unit; they are taken as metres (``NCZ_UNITS_ASSUMED``), except
  where they are longitudes and latitudes (``NCZ_GEOGRAPHIC_COORDINATES``).
  Elevations are left out (``NCZ_ELEVATION_DROPPED``);
* a layer keeps its name and its colour. A layer that was not displayed when
  the drawing was saved is a hidden layer (``NCZ_HIDDEN_LAYERS``). ``ezncz``
  reads that state for drawings saved by Netcad 8; in an older drawing every
  layer is shown (``NCZ_LAYER_STATE_UNKNOWN``). Where every layer that carries
  geometry would be hidden, all layers are shown (``NCZ_ALL_LAYERS_HIDDEN``);
* points, lines, circles, arcs and texts keep their kind. Polylines, polygons,
  rectangles, map sheets, triangles, clothoids and sampled curves become
  ``LWPOLYLINE``; a sampled curve is cut where the file marks a gap;
* a text sits with the lower left corner of its box on its stored position,
  whatever alignment the file names for it;
* a closed path can carry a mark that Netcad may paint it. What decides the
  painting is not known, so only the outline is drawn
  (``NCZ_FILL_NOT_DRAWN``); with entity provenance the mark is kept in
  ``metadata.ncz.fill_mark``;
* a symbol names an external symbol library and a code; the file does not hold
  its shape. It becomes an ``INSERT`` of a block with a circle and a cross, one
  block per library and code (``NCZ_SYMBOL_PROXY``);
* an insert of a definition becomes an ``INSERT`` of a block built from the
  members of the definition. Definitions that the model space does not place
  are left out (``NCZ_DEFINITIONS_NOT_PLACED``);
* smart objects (plan notes, legends, scale bars) and the cells of graphical
  tables that have no position are left out (``NCZ_SMART_OBJECTS_SKIPPED``,
  ``NCZ_TABLE_ENTRIES_SKIPPED``);
* a point and a closed polygon can carry a name (a point number, a parcel
  number). The file holds the name and no position for it: Netcad writes the
  names itself where its user asks for them. The name of a point becomes a
  ``TEXT`` centred above the point, the name of a polygon a ``TEXT`` centred
  on the middle of the stretch that the horizontal line through the middle of
  the height of the polygon runs inside it; of a name in the form block/parcel
  the parcel is written (``NCZ_NAMES_DRAWN``). A name that the drawing already
  holds as a text at the point or inside the polygon is not written again.
  Labels of open paths, rectangles and map sheets, and names inside
  definitions, are not drawn (``NCZ_LABELS_NOT_DRAWN``); with entity
  provenance every label is kept in ``metadata.ncz.label``;
* the colour of an entity is an index into the palette of Netcad. Where the
  colour of an index is not known the entity takes the colour of its layer
  (``NCZ_COLOR_UNMAPPED``). Black and white are the colour that contrasts with
  the background (ACI 7);
* a line style with a simple dash pattern becomes a line type whose lengths
  are the stored numbers; any other style is a continuous line
  (``NCZ_LINE_STYLE_APPROXIMATED``).
"""

from __future__ import annotations

import bisect
import hashlib
import math
import re
from collections import Counter
from collections.abc import Iterator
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

CONTINUOUS = "CONTINUOUS"
_TAU = 2.0 * math.pi
_EPSILON = 1e-9
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
#: Definitions can place each other; a chain longer than this is not followed.
_MAX_BLOCK_DEPTH = 32
#: Entities that fail to convert are reported one by one up to this number.
_MAX_FAILURE_DIAGNOSTICS = 20
#: ezncz entity types that are a run of points.
_PATH_TYPES = frozenset(
    {"POLYLINE", "POLYGON", "RECTANGLE", "MAP_SHEET", "TRIANGLE", "CLOTHOID", "CURVE"}
)
#: IR kinds whose line type shows.
_STROKED = frozenset({"LINE", "ARC", "CIRCLE", "LWPOLYLINE"})
#: Geometry of the block that stands for a symbol of size 1.
_SYMBOL_RADIUS = 0.38
_SYMBOL_ARM = 0.5
#: Height of the capitals of a name that Netcad writes at a point or in an
#: area, in drawing units. Netcad takes the size from a setting of its user,
#: which is not read from the file; this is the size measured on a print that
#: Netcad made of a drawing.
_NAME_HEIGHT = 1.5
#: A name is not higher than this part of the larger side of the drawing.
_NAME_EXTENT_RATIO = 1.0 / 20.0
#: The same for a drawing in degrees, where a height in drawing units has no
#: meaning: the names are sized to be read with the whole drawing in view.
_NAME_GEOGRAPHIC_RATIO = 1.0 / 100.0
#: The base line of the name of a point is this many heights above the point.
_POINT_NAME_GAP = 0.25
#: A text with the name of a point within this many heights of the point is
#: the name, written in the drawing already.
_POINT_NAME_NEAR = 4.0


@dataclass(slots=True)
class _ConversionContext:
    options: ImportOptions
    document: Any
    #: Colour index -> RGB, from the layer table of the drawing and ezncz.
    palette: dict[int, tuple[int, int, int]]
    #: ``ezncz.styles.dashes``.
    dashes: Any
    layers: dict[str, dict[str, Any]] = field(default_factory=dict)
    layer_names: dict[int, str] = field(default_factory=dict)
    used_layer_names: set[str] = field(default_factory=set)
    linetypes: dict[str, dict[str, Any]] = field(default_factory=dict)
    blocks: dict[str, dict[str, Any]] = field(default_factory=dict)
    block_names: dict[tuple[Any, ...], str] = field(default_factory=dict)
    used_block_names: set[str] = field(default_factory=set)
    #: Definition name -> index; ``None`` where two definitions share a name.
    definition_index: dict[str, int | None] = field(default_factory=dict)
    #: Definitions whose block is being built, outermost first.
    building: list[int] = field(default_factory=list)
    diagnostics: list[ImportDiagnostic] = field(default_factory=list)
    converted_counts: Counter[str] = field(default_factory=Counter)
    skipped_counts: Counter[str] = field(default_factory=Counter)
    counts: Counter[str] = field(default_factory=Counter)
    #: Entities left out because they have no extent, by ezncz type.
    degenerate: Counter[str] = field(default_factory=Counter)
    #: Colour indices without a known colour -> number of entities.
    unmapped_colors: Counter[int] = field(default_factory=Counter)
    #: Line styles without a simple dash pattern -> number of entities.
    plain_line_styles: Counter[int] = field(default_factory=Counter)
    #: Kinds of smart objects -> number of objects.
    smart_owners: Counter[str] = field(default_factory=Counter)
    #: Layer id -> entities of the model space on it.
    layer_usage: Counter[int] = field(default_factory=Counter)
    #: Points of the model space that carry a name, with their position.
    named_points: list[tuple[Any, list[float]]] = field(default_factory=list)
    #: Closed polygons of the model space that carry a name, with their ring.
    named_areas: list[tuple[Any, list[list[float]]]] = field(default_factory=list)
    #: Contents of the texts of the model space -> where they are.
    text_positions: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    failures: int = 0
    next_entity_number: int = 1

    def allocate_id(self) -> str:
        entity_id = f"NCZ_E{self.next_entity_number:08d}"
        self.next_entity_number += 1
        return entity_id


def convert_ncz_file_to_ir(
    path: str | Path,
    *,
    options: ImportOptions | None = None,
    limits: Any = None,
    source_name: str | None = None,
) -> ImportResult:
    """Convert a Netcad NCZ drawing file to IR.

    ``limits`` is an ``ezncz.ParseLimits``; the default is ``ezncz``'s own.
    ``source_name`` is the name the drawing has for its user, when ``path`` is
    a temporary copy under another name.
    """
    try:
        import ezncz
    except ImportError as exc:
        raise MissingOptionalDependencyError(
            "Netcad NCZ support requires the optional dependency ezncz; "
            'install it with `pip install "cad2d-ir[ncz]"`.'
        ) from exc

    import_options = options or ImportOptions()
    source_path = Path(path)
    try:
        document = ezncz.readfile(
            source_path, strict=import_options.strict, limits=limits
        )
    except ezncz.NczLimitError as exc:
        raise ImporterError(
            f"NCZ file {source_path} exceeds a read limit: {exc}"
        ) from exc
    except ezncz.NczError as exc:
        raise ImporterError(f"Failed to read NCZ file {source_path}: {exc}") from exc
    except OSError as exc:
        raise ImporterError(f"Failed to read NCZ file {source_path}: {exc}") from exc
    return ncz_document_to_ir(
        document,
        source_name=source_name if source_name is not None else source_path.name,
        source_sha256=_sha256_file(source_path),
        parser_version=str(ezncz.__version__),
        options=import_options,
    )


def ncz_document_to_ir(
    document: Any,
    *,
    source_name: str | None = None,
    source_sha256: str | None = None,
    parser_version: str | None = None,
    options: ImportOptions | None = None,
) -> ImportResult:
    """Convert an ``ezncz.Document`` of the model space to IR."""
    try:
        from ezncz.styles import dashes, drawing_palette, layer_rgb
    except ImportError as exc:
        raise MissingOptionalDependencyError(
            "Netcad NCZ support requires the optional dependency ezncz; "
            'install it with `pip install "cad2d-ir[ncz]"`.'
        ) from exc

    import_options = options or ImportOptions()
    context = _ConversionContext(
        options=import_options,
        document=document,
        palette=dict(drawing_palette(document.layers)),
        dashes=dashes,
    )
    for index, definition in enumerate(document.definitions):
        name = str(definition.name)
        context.definition_index[name] = (
            index if name not in context.definition_index else None
        )
    for layer in document.layers:
        _add_layer(context, int(layer.id), layer, layer_rgb(layer))

    entities: list[dict[str, Any]] = []
    for entity in document:
        _convert_entity_safe(entity, context, entities)
    units, geographic = _units(document)
    name_height = _name_height(document, geographic)
    _draw_names(context, entities, name_height)

    hidden_layers = _settle_layer_visibility(context)
    version = str(document.version) if document.version else None

    header_metadata: dict[str, Any] = {"definitions": len(document.definitions)}
    if version is not None:
        header_metadata["version"] = version
    projection = _projection(document.projection)
    if projection:
        header_metadata["projection"] = projection
    viewport = document.header.viewport
    if viewport is not None and all(math.isfinite(float(v)) for v in viewport):
        # The part of the drawing that was on screen when it was saved.
        header_metadata["viewport"] = [float(v) for v in viewport]

    source: dict[str, Any] = {
        "format": "ncz",
        "metadata": {"ncz": {"parser": "ezncz", "parser_version": parser_version}},
    }
    if version is not None:
        source["version"] = version
    if source_name is not None:
        source["name"] = source_name
    if source_sha256 is not None:
        source["sha256"] = source_sha256

    tables: dict[str, Any] = {
        "layers": context.layers,
        "linetypes": {
            CONTINUOUS: {"description": "Continuous line", "pattern_mm": []},
            **dict(sorted(context.linetypes.items())),
        },
    }
    if context.blocks:
        tables["blocks"] = context.blocks
    ir_document: dict[str, Any] = {
        "format": "cad2d-ir",
        "version": import_options.ir_version,
        "header": {
            "units": units,
            "angle_unit": "deg",
            "coord_space": "world",
            "metadata": {"ncz": header_metadata},
        },
        "source": source,
        "tables": tables,
        "entities": entities,
    }

    _append_summary_diagnostics(
        context, version, hidden_layers, geographic, name_height
    )
    if import_options.validate:
        validate_ir(ir_document)

    counts = context.counts
    statistics: dict[str, Any] = {
        "source_format": "ncz",
        "producer_version": version,
        "units": units,
        "layers": len(context.layers),
        "hidden_layers": len(hidden_layers),
        "definitions": len(document.definitions),
        "blocks": len(context.blocks),
        # Members of the blocks built from definitions.
        "block_entities": counts["block_entities"],
        "source_records": counts["records"],
        "elevated_entities": counts["elevation"],
        "symbols": counts["symbols"],
        "smart_objects": counts["smart_objects"],
        "table_entries": counts["table_entries"],
        "fill_marks": counts["fill_marks"],
        "names_drawn": counts["point_names"] + counts["area_names"],
        "names_already_text": counts["names_already_text"],
        "labels_not_drawn": counts["point_labels"] + counts["path_labels"],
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


def _unique_name(name: str, fallback: str, used: set[str]) -> str:
    """A name that differs from the names in use also when case is ignored."""
    base = _CONTROL.sub(" ", name).strip() or fallback
    candidate, number = base, 1
    while candidate.casefold() in used:
        number += 1
        candidate = f"{base} ({number})"
    used.add(candidate.casefold())
    return candidate


def _color(rgb: tuple[int, int, int]) -> int | str:
    red, green, blue = (int(value) & 0xFF for value in rgb)
    if red == green == blue and red in (0, 255):
        # Black on a light background, white on a dark one.
        return 7
    return f"#{red:02X}{green:02X}{blue:02X}"


def _add_layer(
    context: _ConversionContext,
    layer_id: int,
    layer: Any,
    rgb: tuple[int, int, int] | None,
) -> str:
    raw_name = str(layer.name) if layer is not None else ""
    name = _unique_name(raw_name, f"Layer_{layer_id}", context.used_layer_names)
    entry: dict[str, Any] = {
        "color": _color(rgb) if rgb is not None else 7,
        "linetype": CONTINUOUS,
    }
    metadata: dict[str, Any] = {"id": layer_id}
    if layer is not None:
        metadata["flags"] = int(layer.flags)
        if getattr(layer, "visible", None) is False:
            entry["visible"] = False
    entry["metadata"] = {"ncz": metadata}
    context.layers[name] = entry
    context.layer_names[layer_id] = name
    return name


def _layer_name(context: _ConversionContext, layer_id: int) -> str:
    name = context.layer_names.get(layer_id)
    if name is None:
        # An entity can name a layer that the layer table does not hold.
        name = _add_layer(context, layer_id, None, None)
        context.counts["layers_without_entry"] += 1
    return name


def _settle_layer_visibility(context: _ConversionContext) -> list[str]:
    """Names of the hidden layers, after the rule for a drawing shown empty."""
    hidden = {
        layer_id: name
        for layer_id, name in context.layer_names.items()
        if context.layers[name].get("visible") is False
    }
    if not hidden:
        return []
    context.counts["hidden_layer_entities"] = sum(
        context.layer_usage[layer_id] for layer_id in hidden
    )
    shown = sum(
        count
        for layer_id, count in context.layer_usage.items()
        if layer_id not in hidden
    )
    if context.counts["hidden_layer_entities"] and not shown:
        # Nothing would be drawn: the stored state does not describe a view.
        for name in hidden.values():
            del context.layers[name]["visible"]
        context.counts["all_layers_hidden"] = len(hidden)
        return []
    return sorted(hidden.values())


def _line_type(context: _ConversionContext, style: int) -> str | None:
    """Name of the IR line type of a line style; ``None`` for a continuous line."""
    styles = context.document.metadata.line_styles
    pattern = context.dashes(styles, style)
    if not pattern:
        context.plain_line_styles[style] += 1
        return None
    name = f"NCZ_LINE_{style}"
    if name not in context.linetypes:
        label = _CONTROL.sub(" ", str(styles[style].name)).strip()
        context.linetypes[name] = {
            "description": label or f"Netcad line style {style}",
            "pattern_mm": [float(value) for value in pattern],
        }
    return name


def _symbol_block(context: _ConversionContext, library: int, code: int) -> str:
    key = ("symbol", library, code)
    name = context.block_names.get(key)
    if name is None:
        name = _unique_name(
            f"NCZ_SYMBOL_{library}_{code}", "NCZ_SYMBOL", context.used_block_names
        )
        arm = _SYMBOL_ARM
        # Colour 0: the members take the colour of the insert.
        members = [
            {"kind": "CIRCLE", "center": [0.0, 0.0], "radius": _SYMBOL_RADIUS},
            {"kind": "LINE", "p1": [-arm, 0.0], "p2": [arm, 0.0]},
            {"kind": "LINE", "p1": [0.0, -arm], "p2": [0.0, arm]},
        ]
        symbol: dict[str, Any] = {"library": library, "code": code, "proxy": True}
        libraries = context.document.metadata.symbol_libraries
        if 0 <= library < len(libraries):
            label = _CONTROL.sub(" ", str(libraries[library])).strip()
            if label:
                symbol["library_name"] = label
        context.blocks[name] = {
            "base_point": [0.0, 0.0],
            "entities": [
                {"id": context.allocate_id(), "layer": "0", "color": 0, **member}
                for member in members
            ],
            "metadata": {"ncz": {"symbol": symbol}},
        }
        context.block_names[key] = name
    return name


def _definition_block(context: _ConversionContext, name: str) -> str | None:
    """Name of the block of a definition; ``None`` where it cannot be built."""
    index = context.definition_index.get(name)
    if index is None:
        return None
    key = ("definition", index)
    block_name = context.block_names.get(key)
    if block_name is not None:
        return block_name
    if index in context.building or len(context.building) >= _MAX_BLOCK_DEPTH:
        return None
    try:
        members_source = context.document.catalog.decode(
            definition=index, strict=context.options.strict
        )
    except ValueError as exc:
        # ezncz.NczError is a ValueError.
        if context.options.strict:
            raise ImporterError(
                f"Failed to read NCZ definition {index}: {exc}"
            ) from exc
        return None
    block_name = _unique_name(name, f"NCZ_DEFINITION_{index}", context.used_block_names)
    context.building.append(index)
    try:
        members: list[dict[str, Any]] = []
        for member in members_source:
            _convert_entity_safe(member, context, members)
    finally:
        context.building.pop()
    context.blocks[block_name] = {
        "base_point": [0.0, 0.0],
        "entities": members,
        "metadata": {"ncz": {"definition": index}},
    }
    context.block_names[key] = block_name
    return block_name


# ---------------------------------------------------------------------------
# Entities


def _convert_entity_safe(
    entity: Any, context: _ConversionContext, out: list[dict[str, Any]]
) -> None:
    kind = str(entity.type)
    in_model = not context.building
    if in_model:
        context.counts["records"] += 1
    before = len(out)
    try:
        _convert_entity(entity, kind, context, out)
    except (
        AttributeError,
        IndexError,
        KeyError,
        OverflowError,
        TypeError,
        ValueError,
    ) as exc:
        if context.options.strict:
            raise ImporterError(
                f"Failed to convert NCZ {kind} at offset {entity.offset}: {exc}"
            ) from exc
        del out[before:]
        context.skipped_counts[kind] += 1
        context.failures += 1
        if context.failures <= _MAX_FAILURE_DIAGNOSTICS:
            context.diagnostics.append(
                ImportDiagnostic(
                    code="NCZ_ENTITY_CONVERSION_FAILED",
                    severity="error",
                    message=f"Failed to convert NCZ {kind}: {exc}",
                    source_id=str(entity.offset),
                    source_kind=kind,
                    action="skipped",
                )
            )
        return
    for item in out[before:]:
        if in_model:
            context.converted_counts[str(item["kind"])] += 1
            context.layer_usage[int(entity.layer_id)] += 1
        else:
            context.counts["block_entities"] += 1


def _convert_entity(
    entity: Any, kind: str, context: _ConversionContext, out: list[dict[str, Any]]
) -> None:
    if kind == "SMART_OBJECT":
        context.counts["smart_objects"] += 1
        context.smart_owners[str(entity.owner or "unnamed")] += 1
        context.skipped_counts[kind] += 1
        return
    if kind == "TABLE_ENTRY":
        context.counts["table_entries"] += 1
        context.skipped_counts[kind] += 1
        return
    if kind == "UNKNOWN":
        context.counts["unknown_records"] += 1
        context.skipped_counts[kind] += 1
        return
    points = entity.points
    if not points:
        raise ValueError("the record has no position")
    if any(point.z != 0.0 for point in points):
        context.counts["elevation"] += 1

    if kind in _PATH_TYPES:
        _convert_path(entity, kind, context, out)
        return
    position = _xy(points[0])
    if kind == "POINT":
        out.append({**_common(entity, "POINT", context), "position": position})
        if _name(entity.label):
            if context.building:
                # A name inside a definition: where an insert shows it is not known.
                context.counts["point_labels"] += 1
            else:
                context.named_points.append((entity, position))
    elif kind == "LINE":
        out.append(
            {
                **_common(entity, "LINE", context),
                "p1": position,
                "p2": _xy(points[-1]),
            }
        )
    elif kind in ("CIRCLE", "ARC"):
        geometry = _circle_or_arc(entity, kind, position, context)
        if geometry is not None:
            out.append({**_common(entity, geometry["kind"], context), **geometry})
    elif kind == "TEXT":
        geometry = _text(entity, position, context)
        if geometry is not None:
            out.append({**_common(entity, "TEXT", context), **geometry})
            if not context.building:
                context.text_positions.setdefault(
                    str(geometry["text"]).strip(), []
                ).append((position[0], position[1]))
    elif kind == "SYMBOL":
        size = float(entity.size)
        if not (math.isfinite(size) and size > 0):
            _skip_degenerate(context, kind)
            return
        context.counts["symbols"] += 1
        out.append(
            {
                **_common(entity, "INSERT", context),
                "block": _symbol_block(context, int(entity.library), int(entity.code)),
                "insert": position,
                "rotation": _degrees(entity.rotation),
                "scale": size,
            }
        )
    elif kind == "INSERT":
        scale_x, scale_y = float(entity.scale_x), float(entity.scale_y)
        block = (
            _definition_block(context, str(entity.name))
            if math.isfinite(scale_x) and math.isfinite(scale_y) and scale_x and scale_y
            else None
        )
        if block is None:
            context.counts["unresolved_inserts"] += 1
            context.skipped_counts[kind] += 1
            return
        out.append(
            {
                **_common(entity, "INSERT", context),
                "block": block,
                "insert": position,
                "rotation": _degrees(entity.rotation),
                "scale": [scale_x, scale_y],
            }
        )
    else:
        raise ValueError(f"entity type {kind} is not converted")


def _skip_degenerate(context: _ConversionContext, kind: str) -> None:
    context.degenerate[kind] += 1
    context.skipped_counts[kind] += 1


def _common(entity: Any, kind: str, context: _ConversionContext) -> dict[str, Any]:
    result: dict[str, Any] = {
        "id": context.allocate_id(),
        "kind": kind,
        "layer": _layer_name(context, int(entity.layer_id)),
    }
    style = entity.style
    color_index = int(style.color_index)
    if color_index:
        rgb = context.palette.get(color_index)
        if rgb is None:
            context.unmapped_colors[color_index] += 1
        else:
            result["color"] = _color(rgb)
    if kind in _STROKED and style.line_style:
        line_type = _line_type(context, int(style.line_style))
        if line_type is not None:
            result["linetype"] = line_type
    if context.options.entity_provenance:
        result["source"] = {
            "format": "ncz",
            "id": str(int(entity.offset)),
            "kind": str(entity.type),
        }
        metadata: dict[str, Any] = {}
        for key, value in (
            ("label", entity.label),
            ("class_name", entity.class_name),
            ("key", entity.key),
        ):
            if value:
                metadata[key] = _CONTROL.sub(" ", str(value))
        if kind == "POINT":
            elevation = float(entity.points[0].z)
            if elevation and math.isfinite(elevation):
                metadata["elevation"] = elevation
        if metadata:
            result["metadata"] = {"ncz": metadata}
    return result


def _circle_or_arc(
    entity: Any, kind: str, center: list[float], context: _ConversionContext
) -> dict[str, Any] | None:
    radius = float(entity.radius)
    if not math.isfinite(radius):
        raise ValueError("radius is not finite")
    if radius <= 0:
        _skip_degenerate(context, kind)
        return None
    if kind == "ARC":
        sweep = float(entity.sweep)
        if not math.isfinite(sweep):
            raise ValueError("arc angles are not finite")
        if sweep < _EPSILON:
            _skip_degenerate(context, kind)
            return None
        if sweep < _TAU - _EPSILON:
            return {
                "kind": "ARC",
                "center": center,
                "radius": radius,
                "start_angle": math.degrees(float(entity.start_angle)) % 360.0,
                "end_angle": math.degrees(float(entity.end_angle)) % 360.0,
                "ccw": True,
            }
    return {"kind": "CIRCLE", "center": center, "radius": radius}


def _text(
    entity: Any, insert: list[float], context: _ConversionContext
) -> dict[str, Any] | None:
    contents = _CONTROL.sub(" ", str(entity.text))
    height = float(entity.height)
    if not contents.strip() or not (math.isfinite(height) and height > 0):
        _skip_degenerate(context, "TEXT")
        return None
    fields: dict[str, Any] = {
        "insert": insert,
        "height": height,
        "rotation": _degrees(entity.rotation),
        "text": contents,
        # The stored position is the lower left corner of the stored box for
        # every alignment code of the file.
        "halign": "left",
        "valign": "baseline",
    }
    width_factor = entity.style.width_factor
    if width_factor is not None:
        factor = float(width_factor)
        if 0.05 <= factor <= 20.0 and abs(factor - 1.0) > 1e-6:
            fields["width_factor"] = round(factor, 6)
    return fields


def _convert_path(
    entity: Any, kind: str, context: _ConversionContext, out: list[dict[str, Any]]
) -> None:
    vertices = [_xy(point) for point in entity.points]
    closed = bool(entity.closed)
    runs: list[list[list[float]]]
    if kind == "CURVE":
        # Two flagged samples in a row mark a gap in the drawn curve.
        flags = tuple(entity.vertex_flags)
        runs, current = [], []
        for index, vertex in enumerate(vertices):
            if (
                index
                and index < len(flags)
                and flags[index - 1] == 1
                and flags[index] == 1
            ):
                runs.append(current)
                current = []
            current.append(vertex)
        runs.append(current)
        closed = closed and len(runs) == 1
        if len(runs) > 1:
            context.counts["curves_with_gaps"] += 1
    else:
        runs = [vertices]
    if closed and len(runs[0]) > 1 and runs[0][0] == runs[0][-1]:
        # The first point stored again at the end.
        runs[0] = runs[0][:-1]
    runs = [run for run in runs if len(run) >= 2]
    if not runs:
        _skip_degenerate(context, kind)
        return
    fill_mark = kind in ("POLYLINE", "POLYGON") and closed and bool(entity.filled)
    if fill_mark:
        context.counts["fill_marks"] += 1
    common = _common(entity, "LWPOLYLINE", context)
    if fill_mark and context.options.entity_provenance:
        common.setdefault("metadata", {"ncz": {}})["ncz"]["fill_mark"] = True
    for number, run in enumerate(runs):
        # The pieces of a cut curve share the style of the curve.
        item = (
            common
            if not number
            else {
                **{
                    key: dict(value) if isinstance(value, dict) else value
                    for key, value in common.items()
                },
                "id": context.allocate_id(),
            }
        )
        item["vertices"] = run
        item["closed"] = closed and len(run) >= 3
        if kind == "CLOTHOID":
            item["approximation"] = {
                "method": "polyline",
                "source_kind": "CLOTHOID",
                "segments": len(run) - 1,
            }
        out.append(item)
    if _name(entity.label):
        if kind == "POLYGON" and closed and len(runs[0]) >= 3 and not context.building:
            context.named_areas.append((entity, runs[0]))
        else:
            # An open path, a rectangle, a map sheet, or a name inside a
            # definition: where Netcad writes it is not known.
            context.counts["path_labels"] += 1


# ---------------------------------------------------------------------------
# Names of points and areas


def _name(label: Any) -> str:
    return _CONTROL.sub(" ", str(label or "")).strip()


def _area_name(name: str) -> str:
    """The part of the name of an area that Netcad writes in it.

    Of a name in the form block/parcel that is the parcel: the block is the
    name of the area around its parcels.
    """
    block, slash, parcel = name.partition("/")
    block, parcel = block.strip(), parcel.strip()
    if slash and block and parcel and "/" not in parcel:
        return parcel
    return name


def _area_name_point(ring: list[list[float]]) -> list[float]:
    """Where Netcad centres the name of an area.

    The horizontal line through the middle of the height of the area cuts it in
    one or more stretches; the name sits on the middle of the longest one.
    """
    xs = [vertex[0] for vertex in ring]
    ys = [vertex[1] for vertex in ring]
    y = (min(ys) + max(ys)) / 2.0
    crossings: list[float] = []
    for index, (x0, y0) in enumerate(ring):
        x1, y1 = ring[(index + 1) % len(ring)]
        if (y0 > y) != (y1 > y):
            crossings.append(x0 + (x1 - x0) * (y - y0) / (y1 - y0))
    crossings.sort()
    stretches = list(zip(crossings[0::2], crossings[1::2], strict=False))
    if not stretches:
        # An area without a height.
        return [(min(xs) + max(xs)) / 2.0, y]
    left, right = max(stretches, key=lambda stretch: stretch[1] - stretch[0])
    return [(left + right) / 2.0, y]


def _inside(x: float, y: float, ring: list[list[float]]) -> bool:
    inside = False
    for index, (x0, y0) in enumerate(ring):
        x1, y1 = ring[(index + 1) % len(ring)]
        if (y0 > y) != (y1 > y) and x < x0 + (x1 - x0) * (y - y0) / (y1 - y0):
            inside = not inside
    return inside


def _name_height(document: Any, geographic: bool) -> float:
    """Height of the names in drawing units; 0 where it cannot be given."""
    extent = 0.0
    bounds = document.bounds
    if bounds is not None:
        min_x, min_y, max_x, max_y = (float(value) for value in bounds)
        extent = max(max_x - min_x, max_y - min_y)
        if not math.isfinite(extent) or extent < 0.0:
            extent = 0.0
    if geographic:
        height = extent * _NAME_GEOGRAPHIC_RATIO
    elif extent > 0.0:
        height = min(_NAME_HEIGHT, extent * _NAME_EXTENT_RATIO)
    else:
        height = _NAME_HEIGHT
    # Six digits: the height is a size to draw at, not a measurement.
    return float(f"{height:.6g}")


def _name_text(
    context: _ConversionContext,
    entity: Any,
    name: str,
    insert: list[float],
    height: float,
    valign: str,
    role: str,
) -> dict[str, Any]:
    """The ``TEXT`` of a name, on the layer and in the colour of what it names."""
    layer_id = int(entity.layer_id)
    item: dict[str, Any] = {
        "id": context.allocate_id(),
        "kind": "TEXT",
        "layer": _layer_name(context, layer_id),
    }
    color_index = int(entity.style.color_index)
    if color_index and color_index in context.palette:
        item["color"] = _color(context.palette[color_index])
    item.update(
        insert=insert,
        height=height,
        rotation=0.0,
        text=name,
        halign="center",
        valign=valign,
    )
    if context.options.entity_provenance:
        item["source"] = {
            "format": "ncz",
            "id": str(int(entity.offset)),
            "kind": str(entity.type),
        }
        item["metadata"] = {"ncz": {"name_of": role}}
    context.converted_counts["TEXT"] += 1
    context.layer_usage[layer_id] += 1
    return item


def _texts_between(
    positions: list[tuple[float, float]], low: float, high: float
) -> Iterator[tuple[float, float]]:
    """The positions whose x lies in ``low``..``high``; ``positions`` is sorted."""
    for index in range(bisect.bisect_left(positions, (low, -math.inf)), len(positions)):
        x, y = positions[index]
        if x > high:
            return
        yield x, y


def _draw_names(
    context: _ConversionContext, out: list[dict[str, Any]], height: float
) -> None:
    """Write the names of the points and areas of the model space as texts."""
    counts = context.counts
    texts = context.text_positions
    # Many names can be the same string (parcel 1 of every block), so the
    # texts of a string are searched by x, not one by one.
    for positions in texts.values():
        positions.sort()
    for entity, position in context.named_points:
        name = _name(entity.label)
        if not height > 0.0:
            counts["point_labels"] += 1
            continue
        reach = _POINT_NAME_NEAR * height
        if any(
            math.hypot(x - position[0], y - position[1]) <= reach
            for x, y in _texts_between(
                texts.get(name, []), position[0] - reach, position[0] + reach
            )
        ):
            counts["names_already_text"] += 1
            continue
        insert = [position[0], position[1] + _POINT_NAME_GAP * height]
        out.append(
            _name_text(context, entity, name, insert, height, "baseline", "point")
        )
        counts["point_names"] += 1
    for entity, ring in context.named_areas:
        name = _name(entity.label)
        written = _area_name(name)
        if not height > 0.0:
            counts["path_labels"] += 1
            continue
        xs = [vertex[0] for vertex in ring]
        ys = [vertex[1] for vertex in ring]
        low, high = min(ys), max(ys)
        if any(
            low <= y <= high and _inside(x, y, ring)
            for candidate in {name, written}
            for x, y in _texts_between(texts.get(candidate, []), min(xs), max(xs))
        ):
            counts["names_already_text"] += 1
            continue
        insert = _area_name_point(ring)
        out.append(
            _name_text(context, entity, written, insert, height, "middle", "area")
        )
        counts["area_names"] += 1
        if written != name:
            counts["area_names_parcel"] += 1


# ---------------------------------------------------------------------------
# Header


def _units(document: Any) -> tuple[str, bool]:
    """The length unit of the coordinates, and whether they are degrees."""
    code = document.projection.projection_code
    if code == 1:
        return "unitless", True
    bounds = document.bounds
    if code in (None, 0) and bounds is not None:
        min_x, min_y, max_x, max_y = (float(value) for value in bounds)
        extent = max(max_x - min_x, max_y - min_y)
        # A drawing of a few degrees inside the range of longitudes and
        # latitudes, with no projection named.
        if (
            -180.0 <= min_x
            and max_x <= 180.0
            and -90.0 <= min_y
            and max_y <= 90.0
            and 0.0 < extent < 10.0
        ):
            return "unitless", True
    return "m", False


def _projection(projection: Any) -> dict[str, Any]:
    """What the file states about its coordinate system. The fields can disagree."""
    result: dict[str, Any] = {}
    for key in (
        "projection_code",
        "datum_code",
        "zone",
        "central_meridian",
        "scale",
        "false_easting",
        "false_northing",
        "mproj_epsg",
        "datum_epsg",
        "ref_epsg",
        "tiled_epsg",
    ):
        value = getattr(projection, key, None)
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, float) and not math.isfinite(value):
            continue
        result[key] = value
    for key in ("projection", "datum"):
        value = getattr(projection, key, None)
        if value:
            result[f"{key}_name"] = _CONTROL.sub(" ", str(value))
    return result


# ---------------------------------------------------------------------------
# Diagnostics


def _append_summary_diagnostics(
    context: _ConversionContext,
    version: str | None,
    hidden_layers: list[str],
    geographic: bool,
    name_height: float,
) -> None:
    diagnostics = context.diagnostics
    counts = context.counts
    document = context.document

    def add(
        code: str,
        severity: str,
        action: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        diagnostics.append(
            ImportDiagnostic(
                code=code,
                severity=severity,  # type: ignore[arg-type]
                message=message,
                action=action,
                details=details,
            )
        )

    if context.failures > _MAX_FAILURE_DIAGNOSTICS:
        add(
            "NCZ_ENTITY_CONVERSION_FAILED",
            "error",
            "skipped",
            f"{context.failures} entities could not be converted and were left "
            f"out; the first {_MAX_FAILURE_DIAGNOSTICS} are listed one by one.",
            {"count": context.failures, "listed": _MAX_FAILURE_DIAGNOSTICS},
        )
    if geographic:
        add(
            "NCZ_GEOGRAPHIC_COORDINATES",
            "warning",
            "assumed",
            "The coordinates are longitudes and latitudes in degrees; they were "
            "kept as they are and have no length unit.",
        )
    else:
        add(
            "NCZ_UNITS_ASSUMED",
            "info",
            "assumed",
            "The file names no unit; the coordinates were taken as metres, X "
            "being the easting and Y the northing.",
        )
    if hidden_layers:
        add(
            "NCZ_HIDDEN_LAYERS",
            "info",
            "normalized",
            f"{len(hidden_layers)} layers were not displayed when the drawing "
            f"was saved and are hidden layers; they carry "
            f"{counts['hidden_layer_entities']} entities.",
            {
                "count": len(hidden_layers),
                "entities": counts["hidden_layer_entities"],
                "layers": hidden_layers,
            },
        )
    if counts["all_layers_hidden"]:
        add(
            "NCZ_ALL_LAYERS_HIDDEN",
            "warning",
            "assumed",
            "Every layer that carries geometry is stored as not displayed "
            f"({counts['all_layers_hidden']} layers); all layers are shown.",
            {"count": counts["all_layers_hidden"]},
        )
    layers = tuple(document.layers)
    if layers and all(getattr(layer, "visible", None) is None for layer in layers):
        saved_by = f"Netcad {version}" if version else "a Netcad that is not named"
        add(
            "NCZ_LAYER_STATE_UNKNOWN",
            "info",
            "assumed",
            f"The drawing was saved by {saved_by}; whether a layer was displayed "
            "is read for drawings of Netcad 8 only, so every layer is shown.",
            {"layers": len(layers)},
        )
    if counts["elevation"]:
        add(
            "NCZ_ELEVATION_DROPPED",
            "warning",
            "projected",
            f"{counts['elevation']} entities have elevations; the drawing was "
            "projected to the XY plane and the elevations were left out.",
            {"count": counts["elevation"]},
        )
    if counts["symbols"]:
        kinds = sum(1 for key in context.block_names if key[0] == "symbol")
        add(
            "NCZ_SYMBOL_PROXY",
            "warning",
            "approximated",
            f"{counts['symbols']} symbols of {kinds} kinds refer to symbol "
            "libraries outside the file; each is drawn as a circle with a cross "
            "at its position, size and rotation.",
            {"count": counts["symbols"], "kinds": kinds},
        )
    if counts["smart_objects"]:
        add(
            "NCZ_SMART_OBJECTS_SKIPPED",
            "warning",
            "skipped",
            f"{counts['smart_objects']} smart objects (plan notes, legends, "
            "scale bars and the like) were left out.",
            {
                "count": counts["smart_objects"],
                "owners": dict(sorted(context.smart_owners.items())),
            },
        )
    if counts["table_entries"]:
        add(
            "NCZ_TABLE_ENTRIES_SKIPPED",
            "warning",
            "skipped",
            f"{counts['table_entries']} cells and rules of tables have no "
            "position in the drawing and were left out.",
            {"count": counts["table_entries"]},
        )
    if counts["unknown_records"]:
        add(
            "NCZ_UNKNOWN_RECORDS_SKIPPED",
            "warning",
            "skipped",
            f"{counts['unknown_records']} records of kinds that ezncz does not "
            "read were left out.",
            {"count": counts["unknown_records"]},
        )
    if counts["unresolved_inserts"]:
        add(
            "NCZ_INSERT_UNRESOLVED",
            "warning",
            "skipped",
            f"{counts['unresolved_inserts']} inserts were left out: their "
            "definition is missing, is not the only one of its name, places "
            "itself, or has a scale of zero.",
            {"count": counts["unresolved_inserts"]},
        )
    names = counts["point_names"] + counts["area_names"]
    if names or counts["names_already_text"]:
        add(
            "NCZ_NAMES_DRAWN",
            "info",
            "converted",
            f"{counts['point_names']} names of points and "
            f"{counts['area_names']} names of areas are written as texts "
            f"{name_height:g} drawing units high, where Netcad writes them; "
            f"{counts['names_already_text']} more are texts of the drawing "
            "already.",
            {
                "points": counts["point_names"],
                "areas": counts["area_names"],
                "parcel_part": counts["area_names_parcel"],
                "already_text": counts["names_already_text"],
                "height": name_height,
            },
        )
    labels = counts["point_labels"] + counts["path_labels"]
    if labels:
        add(
            "NCZ_LABELS_NOT_DRAWN",
            "info",
            "skipped",
            f"{counts['point_labels']} names of points and "
            f"{counts['path_labels']} labels of paths are not drawn.",
            {"points": counts["point_labels"], "paths": counts["path_labels"]},
        )
    if counts["fill_marks"]:
        add(
            "NCZ_FILL_NOT_DRAWN",
            "info",
            "approximated",
            f"{counts['fill_marks']} closed paths carry a mark that Netcad may "
            "paint them; only their outlines are drawn.",
            {"count": counts["fill_marks"]},
        )
    if context.unmapped_colors:
        add(
            "NCZ_COLOR_UNMAPPED",
            "info",
            "assumed",
            f"{sum(context.unmapped_colors.values())} entities have a colour "
            "index whose colour is not known; they take the colour of their "
            "layer.",
            {
                "count": sum(context.unmapped_colors.values()),
                "indices": {
                    str(index): count
                    for index, count in sorted(context.unmapped_colors.items())
                },
            },
        )
    if context.plain_line_styles:
        add(
            "NCZ_LINE_STYLE_APPROXIMATED",
            "info",
            "approximated",
            f"{sum(context.plain_line_styles.values())} entities use "
            f"{len(context.plain_line_styles)} line styles without a simple "
            "dash pattern; they are drawn as continuous lines.",
            {
                "count": sum(context.plain_line_styles.values()),
                "styles": {
                    str(style): count
                    for style, count in sorted(context.plain_line_styles.items())
                },
            },
        )
    if context.degenerate:
        add(
            "NCZ_DEGENERATE_SKIPPED",
            "info",
            "skipped",
            f"{sum(context.degenerate.values())} entities without an extent "
            "(a radius or a size of zero, an empty text, a path of one point) "
            "were left out.",
            {
                "count": sum(context.degenerate.values()),
                "kinds": dict(sorted(context.degenerate.items())),
            },
        )
    placed = sum(1 for key in context.block_names if key[0] == "definition")
    unplaced = len(document.definitions) - placed
    if unplaced > 0:
        add(
            "NCZ_DEFINITIONS_NOT_PLACED",
            "info",
            "skipped",
            f"{unplaced} named definitions are not placed in the drawing and "
            "were left out.",
            {"count": unplaced},
        )
    # The notes of a decoded selection include those of the file as a whole.
    notes = Counter(str(note.code) for note in document.diagnostics)
    if notes:
        add(
            "NCZ_READER_NOTES",
            "info",
            "normalized",
            f"ezncz noted {sum(notes.values())} irregularities of the file while "
            "reading it.",
            {"count": sum(notes.values()), "codes": dict(sorted(notes.items()))},
        )


# ---------------------------------------------------------------------------
# Helpers


def _xy(point: Any) -> list[float]:
    x, y = float(point[0]), float(point[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError("coordinate is not finite")
    return [x, y]


def _degrees(radians: Any) -> float:
    angle = math.degrees(float(radians))
    if not math.isfinite(angle):
        raise ValueError("angle is not finite")
    return angle % 360.0


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
