"""KOSDIC (KOS / STP) to CAD 2D IR importer backed by :mod:`ezkosdic`.

KOSDIC is the drawing exchange standard of the Korean construction CALS. A
file is a STEP Part 21 exchange with the schema ``KOSDIC``, either as plain
text (``.stp``) or packed in a cabinet (``.kos``). It holds one drawing sheet
with the views of a model placed on it. ``ezkosdic`` reads the file, resolves
the sheet and builds the entities; this adapter chooses what is read and
reports it in the terms of this package:

* the first sheet of the file is read as it is plotted: the views placed on
  the sheet, cut at their boundaries, together with what the sheet itself
  carries (a frame, a title block). A file with more sheets keeps the others
  out (``KOSDIC_OTHER_SHEETS_SKIPPED``); ``sheet_id`` selects another one;
* symbols are resolved into their members, so the document has no blocks;
* a stroke with a width (a wide polyline) becomes a solid ``HATCH`` of its
  outline, because an IR polyline has no width
  (``KOSDIC_WIDE_STROKES_OUTLINED``);
* a sheet with one view at scale 1 that is not rotated is moved back to the
  coordinates of the model, so that the origin of a symbol stays its
  insertion point (``KOSDIC_MODEL_COORDINATES``). Any other sheet keeps the
  coordinates of the sheet, measured from its lower left corner in the unit
  of the sheet (``KOSDIC_SHEET_COORDINATES``);
* items that the file marks as not displayed, and items outside their view,
  are left out (``KOSDIC_HIDDEN_ITEMS_SKIPPED``, ``KOSDIC_VIEW_CLIPPED``);
* what ``ezkosdic`` notes while it reads and resolves the drawing is reported
  once per kind with the number of occurrences (the other ``KOSDIC_*``
  diagnostics).

A file without a sheet is read in model coordinates, with its symbols as
blocks (``KOSDIC_MISSING_SHEET``).
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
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
_SHEET_RECORD = "DRAWING_SHEET_REVISION"
_VIEW_RECORD = "PRESENTATION_VIEW"
#: A view is at scale 1 and upright within these bounds.
_SCALE_TOLERANCE = 1e-9
_SKEW_TOLERANCE = 1e-12
#: IR kinds that this adapter can move; a sheet of ezkosdic holds no others.
_MOVABLE = frozenset(
    {
        "LINE",
        "LWPOLYLINE",
        "POINT",
        "CIRCLE",
        "ARC",
        "ELLIPSE",
        "SPLINE",
        "TEXT",
        "HATCH",
    }
)
#: Reasons of ezkosdic for leaving out an item that has nothing to draw.
_DEGENERATE_REASONS = ("Zero-length", "Empty text", "Degenerate")
#: Reasons listed in the details of one diagnostic, and the length of one.
_MAX_REASONS = 16
_MAX_REASON_LENGTH = 120

#: Diagnostic of ezkosdic -> (code, severity, action, sentence). The sentence
#: follows the number of occurrences where it starts with ``{n}``.
_NOTES: dict[str, tuple[str, str, str, str]] = {
    "missing-header": (
        "KOSDIC_MISSING_HEADER",
        "info",
        "assumed",
        "{n} that KOSDIC files carry {is} missing; the file was read without {it}.",
    ),
    "missing-version": (
        "KOSDIC_MISSING_VERSION",
        "info",
        "assumed",
        (
            "The file does not name its KOSDIC version; it was read by the rules of "
            "versions 1.1 and 1.2."
        ),
    ),
    "unverified-version": (
        "KOSDIC_UNVERIFIED_VERSION",
        "warning",
        "assumed",
        (
            "The file names a KOSDIC version that this reader has not been checked "
            "against; it was read by the rules of versions 1.1 and 1.2."
        ),
    ),
    "undecodable-string": (
        "KOSDIC_UNDECODABLE_STRING",
        "warning",
        "preserved",
        "{n} {holds} bytes that are neither UTF-8 nor CP949; the bytes were kept.",
    ),
    "invalid-string-escape": (
        "KOSDIC_INVALID_STRING_ESCAPE",
        "warning",
        "preserved",
        "{n} {holds} a STEP escape that is not valid; {they} {was} kept as written.",
    ),
    "trailer-mismatch": (
        "KOSDIC_TRAILER_MISMATCH",
        "info",
        "normalized",
        (
            "The management data stored after the cabinet differ from the header of "
            "the STEP file inside; the header was used."
        ),
    ),
    "unresolved-reference": (
        "KOSDIC_UNRESOLVED_REFERENCE",
        "warning",
        "skipped",
        (
            "{n} {points} to an instance that the file does not define; what "
            "depends on {it} may be missing."
        ),
    ),
    "missing-sheet": (
        "KOSDIC_MISSING_SHEET",
        "warning",
        "assumed",
        (
            "The file has no drawing sheet; the models that nothing places were "
            "read in model coordinates."
        ),
    ),
    "missing-sheet-frame": (
        "KOSDIC_MISSING_SHEET_FRAME",
        "info",
        "assumed",
        "The sheet has no size or no axis; its own coordinate system was used.",
    ),
    "invalid-sheet-size": (
        "KOSDIC_INVALID_SHEET_SIZE",
        "info",
        "assumed",
        "The sheet has a negative extent; its paper origin was ignored.",
    ),
    "degenerate-paper-size": (
        "KOSDIC_DEGENERATE_PAPER_SIZE",
        "info",
        "assumed",
        (
            "{n} {shares} a camera box without a positive size; the geometry was "
            "kept without cutting it to the box."
        ),
    ),
    "unknown-paper-transform": (
        "KOSDIC_UNKNOWN_PAPER_TRANSFORM",
        "warning",
        "skipped",
        (
            "{n} {has} no usable camera or placement and could not be placed on the "
            "sheet."
        ),
    ),
    "unknown-length-unit": (
        "KOSDIC_UNKNOWN_LENGTH_UNIT",
        "warning",
        "assumed",
        (
            "{n} {names} no length unit that is supported; the coordinates were "
            "kept without scaling."
        ),
    ),
    "assumed-radians": (
        "KOSDIC_ASSUMED_RADIANS",
        "info",
        "assumed",
        "{n} {names} no angle unit that is supported; angles were read as radians.",
    ),
    "invalid-clip": (
        "KOSDIC_INVALID_CLIP",
        "warning",
        "assumed",
        (
            "{n} of a view {is} missing, open or degenerate; the rectangular "
            "window of the view was used."
        ),
    ),
    "sampled-clip": (
        "KOSDIC_SAMPLED_CLIP",
        "info",
        "approximated",
        "{n} of a view {was} sampled.",
    ),
    "clip-approximation": (
        "KOSDIC_CLIP_APPROXIMATION",
        "info",
        "approximated",
        "{n} {was} cut at the boundary of a view by sampling.",
    ),
    "partial-text-clip": (
        "KOSDIC_PARTIAL_TEXT_CLIP",
        "info",
        "approximated",
        "{n} {crosses} the boundary of {its} view; the whole text was kept.",
    ),
    "partial-stroke-clip": (
        "KOSDIC_PARTIAL_STROKE_CLIP",
        "info",
        "approximated",
        (
            "{n} with a width {crosses} the boundary of a view in a way that the "
            "outline cannot follow; only the centre line was cut there."
        ),
    ),
    "dashed-stroke": (
        "KOSDIC_DASHED_STROKE",
        "info",
        "approximated",
        (
            "{n} {has} a dash pattern that is invalid or too dense and {was} not "
            "outlined; {they} {stays} without {its} width."
        ),
    ),
    "unsupported-item": (
        "KOSDIC_UNSUPPORTED_ITEM",
        "warning",
        "skipped",
        "{n} of a kind that is not read {was} left out.",
    ),
    "invalid-geometry": (
        "KOSDIC_INVALID_GEOMETRY",
        "warning",
        "skipped",
        "{n} with invalid geometry {was} left out.",
    ),
    "cyclic-reference": (
        "KOSDIC_CYCLIC_REFERENCE",
        "warning",
        "skipped",
        "{n} {refers} to {itself} and {was} left out.",
    ),
    "unpresented-curve": (
        "KOSDIC_UNPRESENTED_CURVE",
        "info",
        "skipped",
        (
            "{n} {is} listed in a shape set without an item that presents {it}; "
            "{they} {was} not drawn."
        ),
    ),
    "inferred-closing-edge": (
        "KOSDIC_INFERRED_CLOSING_EDGE",
        "info",
        "normalized",
        (
            "{n} written by KOSCAD 1.1 {repeats} {its} first reference at the end; "
            "the closing edge was recovered from it."
        ),
    ),
    "trimmed-hatch": (
        "KOSDIC_TRIMMED_HATCH",
        "info",
        "normalized",
        "{n} {was} trimmed to one closed loop where {its} curves meet.",
    ),
    "joined-spline-fill": (
        "KOSDIC_JOINED_SPLINE_FILL",
        "info",
        "approximated",
        (
            "{n} had gaps between splines of less than a millionth of {its} size; "
            "the gaps were closed."
        ),
    ),
    "invalid-hatch": (
        "KOSDIC_INVALID_HATCH",
        "warning",
        "approximated",
        "{n} {has} an incomplete pattern; only the boundaries were kept.",
    ),
    "open-fill": (
        "KOSDIC_OPEN_FILL",
        "warning",
        "skipped",
        "{n} {has} boundaries that do not join; no closing edge was added.",
    ),
    "empty-drawing": (
        "KOSDIC_EMPTY_DRAWING",
        "warning",
        "skipped",
        "The selection holds nothing that can be drawn.",
    ),
    "export-approximation": (
        "KOSDIC_EXPORT_APPROXIMATION",
        "info",
        "approximated",
        "{n} {was} written in a form that IR entities can hold.",
    ),
    "renamed-layer": (
        "KOSDIC_RENAMED_LAYER",
        "info",
        "renamed",
        (
            "{n} {has} a name that an IR table cannot hold, or that is used twice; "
            "{they} {was} renamed."
        ),
    ),
    "flattened-blocks": (
        "KOSDIC_FLATTENED_BLOCKS",
        "info",
        "flattened",
        (
            "A placement needs shear, which an INSERT cannot express; the symbols "
            "were resolved into their members."
        ),
    ),
}
#: The thing counted by each sentence above that starts with ``{n}``.
_NOUNS: dict[str, tuple[str, str]] = {
    "missing-header": ("header record", "header records"),
    "undecodable-string": ("string", "strings"),
    "invalid-string-escape": ("string", "strings"),
    "unresolved-reference": ("reference", "references"),
    "degenerate-paper-size": ("view", "views"),
    "unknown-paper-transform": ("view", "views"),
    "unknown-length-unit": ("model", "models"),
    "assumed-radians": ("model", "models"),
    "invalid-clip": ("clipping boundary", "clipping boundaries"),
    "sampled-clip": ("curved boundary", "curved boundaries"),
    "clip-approximation": ("curve or fill", "curves or fills"),
    "partial-text-clip": ("text", "texts"),
    "partial-stroke-clip": ("stroke", "strokes"),
    "dashed-stroke": ("wide stroke", "wide strokes"),
    "unsupported-item": ("item", "items"),
    "invalid-geometry": ("item", "items"),
    "cyclic-reference": ("placement, curve or text", "placements, curves or texts"),
    "unpresented-curve": ("curve", "curves"),
    "inferred-closing-edge": ("composite curve", "composite curves"),
    "trimmed-hatch": ("hatch boundary", "hatch boundaries"),
    "joined-spline-fill": ("fill", "fills"),
    "invalid-hatch": ("hatch", "hatches"),
    "open-fill": ("fill", "fills"),
    "export-approximation": ("item", "items"),
    "renamed-layer": ("layer", "layers"),
}
#: Words of the sentences in their singular and plural forms.
_FORMS: dict[str, tuple[str, str]] = {
    "is": ("is", "are"),
    "was": ("was", "were"),
    "has": ("has", "have"),
    "holds": ("holds", "hold"),
    "points": ("points", "point"),
    "shares": ("shares", "share"),
    "names": ("names", "name"),
    "crosses": ("crosses", "cross"),
    "stays": ("stays", "stay"),
    "refers": ("refers", "refer"),
    "repeats": ("repeats", "repeat"),
    "it": ("it", "them"),
    "they": ("it", "they"),
    "its": ("its", "their"),
    "itself": ("itself", "themselves"),
}
#: Diagnostics of ezkosdic whose message is one of a fixed set of reasons.
_REASONED = frozenset(
    {
        "unsupported-item",
        "invalid-geometry",
        "clip-approximation",
        "export-skipped",
        "export-approximation",
    }
)


def _require_ezkosdic() -> Any:
    try:
        import ezkosdic
    except ImportError as exc:
        raise MissingOptionalDependencyError(
            "KOSDIC support requires the optional dependency ezkosdic; "
            'install it with `pip install "cad2d-ir[kosdic]"`.'
        ) from exc
    return ezkosdic


def convert_kosdic_file_to_ir(
    path: str | Path,
    *,
    options: ImportOptions | None = None,
    sheet_id: int | None = None,
    source_name: str | None = None,
) -> ImportResult:
    """Convert a KOSDIC drawing file (``.kos`` or ``.stp``) to IR.

    ``sheet_id`` is the instance id of the ``DRAWING_SHEET_REVISION`` to read;
    the default is the first sheet of the file. ``source_name`` is the name
    the drawing has for its user, when ``path`` is a temporary copy under
    another name.
    """
    ezkosdic = _require_ezkosdic()
    import_options = options or ImportOptions()
    source_path = Path(path)
    encoding = import_options.encoding.lower()
    if encoding not in {"auto", "utf-8", "utf8", "cp949", "euc-kr", "euc_kr"}:
        raise ImporterError(
            "KOSDIC strings are UTF-8 or CP949; use encoding auto, utf-8 or cp949."
        )
    try:
        # The saved thumbnail is not part of the drawing; it is not decoded.
        document = ezkosdic.readfile(
            source_path,
            strict=import_options.strict,
            preview=False,
            encoding=encoding,
        )
    except ezkosdic.ParseError as exc:
        raise _read_error(source_path, exc) from exc
    except OSError as exc:
        raise ImporterError(f"Failed to read KOSDIC file {source_path}: {exc}") from exc
    return kosdic_document_to_ir(
        document,
        sheet_id=sheet_id,
        source_name=source_name if source_name is not None else source_path.name,
        source_sha256=_sha256_file(source_path),
        parser_version=str(ezkosdic.__version__),
        options=import_options,
    )


def kosdic_document_to_ir(
    document: Any,
    *,
    sheet_id: int | None = None,
    source_name: str | None = None,
    source_sha256: str | None = None,
    parser_version: str | None = None,
    options: ImportOptions | None = None,
) -> ImportResult:
    """Convert an ``ezkosdic.Document`` to IR: one sheet as it is plotted."""
    ezkosdic = _require_ezkosdic()
    import_options = options or ImportOptions()
    info = document.info
    sheets = [int(value) for value in document.ids(_SHEET_RECORD)]
    if sheet_id is not None and sheet_id not in sheets:
        raise ImporterError(f"KOSDIC file has no drawing sheet #{sheet_id}.")
    chosen = sheet_id if sheet_id is not None else (sheets[0] if sheets else None)
    try:
        if chosen is not None:
            result = document.to_ir(
                space="paper",
                sheet_id=chosen,
                stroke_mode="outline",
                validate=False,
            )
            space = "sheet"
        else:
            result = _model_ir(document)
            space = "model"
    except ezkosdic.ParseError as exc:
        raise _read_error(None, exc) from exc
    except ValueError as exc:
        raise ImporterError(f"Failed to resolve the KOSDIC drawing: {exc}") from exc

    ir_document: dict[str, Any] = result.document
    entities: list[dict[str, Any]] = ir_document["entities"]
    source_metadata = ir_document.get("source", {}).get("metadata", {})
    sheet = next(iter(source_metadata.get("sheets") or ()), None)
    views = list(source_metadata.get("views") or ())

    # A stroke with a width comes as one solid fill for each of its edges.
    outline_fills = 0
    outlined_strokes: set[tuple[Any, ...]] = set()
    for entity in entities:
        provenance = entity.get("source", {})
        details = provenance.get("metadata", {})
        if entity.get("kind") == "HATCH" and "segment_widths" in details:
            outline_fills += 1
            outlined_strokes.add(
                (
                    provenance.get("id"),
                    details.get("view_index"),
                    tuple(details.get("placement_path") or ()),
                )
            )
    outlined = len(outlined_strokes)
    # In model coordinates, or with a dash pattern, a wide stroke stays a line.
    unwidened = sum(
        1
        for entity in _all_entities(ir_document)
        if entity.get("kind") != "HATCH"
        and "segment_widths" in entity.get("source", {}).get("metadata", {})
    )
    scales = [_view_scale(view.get("model_to_paper")) for view in views]
    offset = _model_offset(views, entities) if space == "sheet" else None
    if offset is not None:
        _move(entities, -offset[0], -offset[1])
    coordinates = "model" if space == "model" or offset is not None else "sheet"

    blocks = ir_document["tables"].get("blocks") or {}
    converted_counts = Counter(
        str(entity.get("kind", "UNKNOWN")) for entity in entities
    )
    block_entities = sum(len(block.get("entities") or ()) for block in blocks.values())
    for entity in _all_entities(ir_document):
        if import_options.entity_provenance:
            # ezkosdic keeps ids and matrices as tuples; the document holds lists.
            entity["source"] = _plain(entity["source"])
            entity["source"]["format"] = "kosdic"
            if "metadata" in entity:
                entity["metadata"] = _plain(entity["metadata"])
        else:
            entity.pop("source", None)
            entity.pop("metadata", None)

    header_metadata: dict[str, Any] = {
        "space": space,
        "coordinates": coordinates,
        "sheets": len(sheets),
        "views": len(views),
    }
    if info.version:
        header_metadata["version"] = str(info.version)
    if sheet is not None:
        header_metadata["sheet"] = _sheet_metadata(sheet, offset)
    known_scales = [scale for scale in scales if scale is not None]
    if known_scales:
        header_metadata["view_scales"] = known_scales
    if offset is not None:
        header_metadata["model_offset"] = [offset[0], offset[1]]

    kosdic_source: dict[str, Any] = {
        "parser": "ezkosdic",
        "parser_version": parser_version,
        "container": str(info.container),
    }
    if import_options.entity_provenance:
        # As ezkosdic states them, in the coordinates of the sheet.
        for key in ("sheets", "views", "callouts"):
            if source_metadata.get(key):
                kosdic_source[key] = _plain(source_metadata[key])
    source: dict[str, Any] = {"format": "kosdic", "metadata": {"kosdic": kosdic_source}}
    if info.version:
        source["version"] = str(info.version)
    if source_name is not None:
        source["name"] = source_name
    if source_sha256 is not None:
        source["sha256"] = source_sha256

    tables = _plain(ir_document["tables"])
    tables["linetypes"] = {
        CONTINUOUS: {"description": "Continuous line", "pattern_mm": []},
        **{
            name: value
            for name, value in sorted(tables.get("linetypes", {}).items())
            if name != CONTINUOUS
        },
    }
    if not blocks:
        tables.pop("blocks", None)
    header = dict(ir_document["header"])
    header["metadata"] = {"kosdic": header_metadata}
    ir_document = {
        "format": "cad2d-ir",
        "version": import_options.ir_version,
        "header": header,
        "source": source,
        "tables": tables,
        "entities": entities,
    }

    statistics_of_reader = result.statistics
    # ezkosdic counts an item outside its view among the clipped ones.
    outside = int(statistics_of_reader.outside)
    crossing = max(int(statistics_of_reader.clipped) - outside, 0)
    # The notes of the reader come first in the notes of the drawing.
    diagnostics = _diagnostics(
        list(result.diagnostics),
        version=str(info.version) if info.version else None,
    )
    _append_summary_diagnostics(
        diagnostics,
        sheets=sheets,
        chosen=chosen,
        views=len(views),
        scales=scales,
        offset=offset,
        space=space,
        outlined=outlined,
        outline_fills=outline_fills,
        unwidened=unwidened,
        hidden=int(statistics_of_reader.hidden),
        clipped=crossing,
        outside=outside,
        unit=str(header.get("units", "unknown")),
    )
    if import_options.validate:
        validate_ir(ir_document)

    layers = tables.get("layers", {})
    statistics: dict[str, Any] = {
        "source_format": "kosdic",
        "container": str(info.container),
        "kosdic_version": str(info.version) if info.version else None,
        "instances": info.entity_count,
        "units": header.get("units"),
        "space": space,
        "coordinates": coordinates,
        "sheets": len(sheets),
        "views": len(views),
        "view_scales": known_scales,
        "layers": len(layers),
        "hidden_layers": sum(
            1 for layer in layers.values() if layer.get("visible") is False
        ),
        "blocks": len(blocks),
        "block_entities": block_entities,
        "wide_strokes_outlined": outlined,
        "outline_fills": outline_fills,
        "wide_strokes_as_lines": unwidened,
        "approximated_entities": int(statistics_of_reader.approximated),
        "hidden_entities": int(statistics_of_reader.hidden),
        "clipped_entities": crossing,
        "outside_entities": outside,
        "converted_entities": len(entities),
        "converted_entity_counts": dict(sorted(converted_counts.items())),
        "skipped_entities": int(statistics_of_reader.skipped),
    }
    return ImportResult(
        document=ir_document, diagnostics=diagnostics, statistics=statistics
    )


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def _read_error(path: Path | None, exc: Exception) -> ImporterError:
    where = f"KOSDIC file {path}" if path is not None else "The KOSDIC drawing"
    text = str(exc)
    if text.startswith("limit exceeded"):
        return ImporterError(f"{where} exceeds a read limit: {text}")
    if path is None:
        return ImporterError(f"Failed to resolve the KOSDIC drawing: {text}")
    return ImporterError(f"Failed to read {where}: {text}")


def _model_ir(document: Any) -> Any:
    """IR of a file without a sheet: model coordinates, symbols as blocks."""
    views = [int(value) for value in document.ids(_VIEW_RECORD)]
    if len(views) > 1:
        return document.to_ir(space="model", view_id=views[0], validate=False)
    return document.to_ir(space="model", validate=False)


def _plain(value: Any) -> Any:
    """``value`` with every tuple as a list, so that a document holds JSON types only."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _all_entities(document: dict[str, Any]) -> Any:
    yield from document["entities"]
    for block in (document["tables"].get("blocks") or {}).values():
        yield from block.get("entities") or ()


# ---------------------------------------------------------------------------
# Coordinates
# ---------------------------------------------------------------------------


def _view_scale(matrix: Any) -> float | None:
    """Length on the sheet per length in the model, where it is uniform."""
    if not isinstance(matrix, (list, tuple)) or len(matrix) != 6:
        return None
    a, b, c, d = (float(value) for value in matrix[:4])
    scale_x, scale_y = math.hypot(a, b), math.hypot(c, d)
    if not (math.isfinite(scale_x) and math.isfinite(scale_y)) or scale_x <= 0.0:
        return None
    if abs(scale_x - scale_y) > _SCALE_TOLERANCE * scale_x:
        return None
    return scale_x


def _model_offset(
    views: list[Any], entities: list[dict[str, Any]]
) -> tuple[float, float] | None:
    """Where the origin of the model is on the sheet, if the sheet is the model moved.

    That is a sheet with one view at scale 1 that is neither rotated nor
    mirrored. ``None`` for any other sheet, and where an entity is of a kind
    that this adapter does not move.
    """
    if len(views) != 1:
        return None
    matrix = views[0].get("model_to_paper")
    if not isinstance(matrix, (list, tuple)) or len(matrix) != 6:
        return None
    a, b, c, d, tx, ty = (float(value) for value in matrix)
    if not all(math.isfinite(value) for value in (a, b, c, d, tx, ty)):
        return None
    if abs(a - 1.0) > _SCALE_TOLERANCE or abs(d - 1.0) > _SCALE_TOLERANCE:
        return None
    if abs(b) > _SKEW_TOLERANCE or abs(c) > _SKEW_TOLERANCE:
        return None
    if any(entity.get("kind") not in _MOVABLE for entity in entities):
        return None
    return tx, ty


def _moved(point: Any, dx: float, dy: float) -> list[Any]:
    # A vertex can carry a bulge after its two coordinates.
    return [point[0] + dx, point[1] + dy, *point[2:]]


def _move_rings(rings: Any, dx: float, dy: float) -> list[list[list[Any]]]:
    return [[_moved(point, dx, dy) for point in ring] for ring in rings]


def _move(entities: list[dict[str, Any]], dx: float, dy: float) -> None:
    """Translate entities of the kinds in ``_MOVABLE`` in place."""
    if dx == 0.0 and dy == 0.0:
        return
    for entity in entities:
        kind = entity["kind"]
        if kind == "LINE":
            entity["p1"] = _moved(entity["p1"], dx, dy)
            entity["p2"] = _moved(entity["p2"], dx, dy)
        elif kind == "LWPOLYLINE":
            entity["vertices"] = [_moved(v, dx, dy) for v in entity["vertices"]]
        elif kind == "POINT":
            entity["position"] = _moved(entity["position"], dx, dy)
        elif kind in ("CIRCLE", "ARC", "ELLIPSE"):
            entity["center"] = _moved(entity["center"], dx, dy)
        elif kind == "SPLINE":
            entity["control_points"] = [
                _moved(point, dx, dy) for point in entity["control_points"]
            ]
        elif kind == "TEXT":
            entity["insert"] = _moved(entity["insert"], dx, dy)
        elif kind == "HATCH":
            for loop in entity["loops"]:
                loop["vertices"] = [_moved(v, dx, dy) for v in loop["vertices"]]
            for line in entity.get("pattern_lines") or ():
                line["base"] = _moved(line["base"], dx, dy)
        # What ezkosdic records about cuts at a view is in the same coordinates.
        provenance = entity.get("source", {}).get("metadata", {})
        for key in ("text_clip", "stroke_clip"):
            if provenance.get(key):
                provenance[key] = _move_rings(provenance[key], dx, dy)


def _sheet_metadata(sheet: Any, offset: tuple[float, float] | None) -> dict[str, Any]:
    result: dict[str, Any] = {"id": int(sheet["id"])}
    for key in ("name", "number", "revision", "unit"):
        value = sheet.get(key)
        if value:
            result[key] = str(value)
    size = sheet.get("size")
    if (
        isinstance(size, (list, tuple))
        and len(size) == 2
        and all(math.isfinite(float(value)) and float(value) > 0.0 for value in size)
    ):
        result["size"] = [float(size[0]), float(size[1])]
        # The lower left corner of the sheet in the coordinates of the document.
        origin = (0.0, 0.0) if offset is None else offset
        result["origin"] = [0.0 - origin[0], 0.0 - origin[1]]
    return result


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


def _count(number: int, noun: tuple[str, str]) -> str:
    return f"{number:,} {noun[0] if number == 1 else noun[1]}"


def _sentence(template: str, number: int, noun: tuple[str, str] | None) -> str:
    words = {key: forms[0 if number == 1 else 1] for key, forms in _FORMS.items()}
    if noun is not None:
        words["n"] = _count(number, noun)
    return template.format(**words)


def _diagnostics(notes: list[Any], *, version: str | None) -> list[ImportDiagnostic]:
    """One diagnostic per kind of note of ezkosdic, with the number of notes."""
    counts: Counter[str] = Counter()
    reasons: dict[str, Counter[str]] = {}
    for note in notes:
        code = str(note.code)
        counts[code] += 1
        if code in _REASONED:
            # An item approximated in several ways names them in one message.
            for reason in str(note.message).split(". "):
                reasons.setdefault(code, Counter())[reason.strip(" .")] += 1

    result: list[ImportDiagnostic] = []

    def add(
        code: str, severity: str, action: str, message: str, details: dict[str, Any]
    ) -> None:
        result.append(
            ImportDiagnostic(
                code=code,
                severity=severity,  # type: ignore[arg-type]
                message=message,
                action=action,
                details=details,
            )
        )

    other: Counter[str] = Counter()
    for code, number in sorted(counts.items()):
        if code == "export-skipped":
            _add_skipped(add, reasons.get(code, Counter()))
            continue
        entry = _NOTES.get(code)
        if entry is None:
            other[code] = number
            continue
        name, severity, action, template = entry
        details: dict[str, Any] = {"count": number}
        if code in reasons:
            details["reasons"] = _reasons(reasons[code])
        if code == "unverified-version" and version is not None:
            details["version"] = version
        add(
            name,
            severity,
            action,
            _sentence(template, number, _NOUNS.get(code)),
            details,
        )
    if other:
        total = sum(other.values())
        add(
            "KOSDIC_READER_NOTES",
            "info",
            "normalized",
            f"ezkosdic noted {_count(total, ('more thing', 'more things'))} about "
            "the file or the drawing while reading it.",
            {"count": total, "codes": dict(sorted(other.items()))},
        )
    return result


def _reasons(reasons: Counter[str]) -> dict[str, int]:
    """Occurrences by reason: the most frequent ones, the rest as ``other``."""
    result: dict[str, int] = {}
    other = 0
    for index, (reason, number) in enumerate(
        sorted(reasons.items(), key=lambda item: (-item[1], item[0]))
    ):
        if index < _MAX_REASONS and 0 < len(reason) <= _MAX_REASON_LENGTH:
            result[reason] = number
        else:
            other += number
    if other:
        result["other"] = result.get("other", 0) + other
    return result


def _add_skipped(add: Any, reasons: Counter[str]) -> None:
    """Items that ezkosdic leaves out of the IR, split by whether they draw anything."""
    degenerate = Counter(
        {
            reason: number
            for reason, number in reasons.items()
            if reason.startswith(_DEGENERATE_REASONS)
        }
    )
    lost = reasons - degenerate
    if degenerate:
        total = sum(degenerate.values())
        add(
            "KOSDIC_DEGENERATE_SKIPPED",
            "info",
            "skipped",
            f"{_count(total, ('item', 'items'))} without an extent (a line of no "
            f"length, an empty text) {'was' if total == 1 else 'were'} left out.",
            {"count": total, "reasons": _reasons(degenerate)},
        )
    if lost:
        total = sum(lost.values())
        add(
            "KOSDIC_EXPORT_SKIPPED",
            "warning",
            "skipped",
            f"{_count(total, ('item', 'items'))} that IR entities cannot hold "
            f"{'was' if total == 1 else 'were'} left out.",
            {"count": total, "reasons": _reasons(lost)},
        )


def _append_summary_diagnostics(
    diagnostics: list[ImportDiagnostic],
    *,
    sheets: list[int],
    chosen: int | None,
    views: int,
    scales: list[float | None],
    offset: tuple[float, float] | None,
    space: str,
    outlined: int,
    outline_fills: int,
    unwidened: int,
    hidden: int,
    clipped: int,
    outside: int,
    unit: str,
) -> None:
    def add(
        code: str, severity: str, action: str, message: str, details: dict[str, Any]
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

    if len(sheets) > 1:
        add(
            "KOSDIC_OTHER_SHEETS_SKIPPED",
            "warning",
            "skipped",
            f"The file holds {len(sheets)} drawing sheets; sheet #{chosen} was "
            "read and the others were left out.",
            {"sheets": len(sheets), "sheet_id": chosen, "sheet_ids": sheets},
        )
    if offset is not None:
        add(
            "KOSDIC_MODEL_COORDINATES",
            "info",
            "normalized",
            "The sheet shows one view at scale 1 without rotation; the "
            "coordinates are those of the model.",
            {"offset": [offset[0], offset[1]]},
        )
    elif space == "sheet":
        scaled = [
            scale
            for scale in scales
            if scale is not None and abs(scale - 1.0) > _SCALE_TOLERANCE
        ]
        if views != 1:
            reason = "views"
        elif scaled:
            reason = "scale"
        else:
            reason = "placement"
        add(
            "KOSDIC_SHEET_COORDINATES",
            "warning" if scaled else "info",
            "assumed",
            "The coordinates are those of the sheet, measured from its lower "
            f"left corner in the unit of the sheet ({unit}); "
            + (
                "lengths of a view that is not at scale 1 are lengths on the "
                "sheet, not in the model."
                if scaled
                else "they are not the coordinates of the model."
            ),
            {
                "reason": reason,
                "views": views,
                "view_scales": [scale for scale in scales if scale is not None],
            },
        )
    if outlined:
        add(
            "KOSDIC_WIDE_STROKES_OUTLINED",
            "info",
            "approximated",
            f"{_count(outlined, ('stroke', 'strokes'))} with a width "
            f"{'was' if outlined == 1 else 'were'} written as "
            f"{_count(outline_fills, ('solid fill', 'solid fills'))} of "
            f"{'its' if outlined == 1 else 'their'} outline, one for each edge; "
            "an IR polyline has no width.",
            {"count": outlined, "fills": outline_fills},
        )
    if unwidened:
        add(
            "KOSDIC_STROKE_WIDTH_DROPPED",
            "warning",
            "approximated",
            f"{_count(unwidened, ('stroke', 'strokes'))} with a width "
            f"{'is' if unwidened == 1 else 'are'} drawn as "
            f"{'a line' if unwidened == 1 else 'lines'} without it; the widths "
            "are in the provenance of the entities.",
            {"count": unwidened},
        )
    if hidden:
        add(
            "KOSDIC_HIDDEN_ITEMS_SKIPPED",
            "info",
            "skipped",
            f"{_count(hidden, ('item', 'items'))} that the file marks as not "
            f"displayed {'was' if hidden == 1 else 'were'} left out.",
            {"count": hidden},
        )
    if clipped or outside:
        add(
            "KOSDIC_VIEW_CLIPPED",
            "info",
            "normalized",
            f"{_count(clipped, ('item', 'items'))} "
            f"{'crosses' if clipped == 1 else 'cross'} the boundary of a view "
            f"and {'was' if clipped == 1 else 'were'} cut there, and "
            f"{_count(outside, ('item', 'items'))} outside a view "
            f"{'was' if outside == 1 else 'were'} left out, as on the plotted "
            "sheet.",
            {"clipped": clipped, "outside": outside},
        )
