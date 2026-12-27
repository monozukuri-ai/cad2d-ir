"""Import Vectorworks saved plan geometry and paper layouts with ezvwx.

``ezvwx`` reads the file and builds the IR. This adapter adds what a consumer
needs to show the drawing the way the file was saved:

- Every design layer is imported. ``tables.layers[*].metadata.vwx.visibility``
  is the visibility saved in the file. A layer that is hidden there is
  switched off (``visible: false``) unless a sheet viewport shows it: the IR
  has one state per layer, and a viewport cannot show a layer that is off.
- Geometry that only sheet viewports show (objects of a class that is hidden
  in the drawing and shown by a viewport) is on layers of its own, marked
  ``metadata.vwx.sheet_only``.
- Sheet coordinates are moved so that the printable area starts at the
  origin, which is where the IR expects the paper of a layout.
- Solid fills carry ``metadata.vwx.fill``: their colour is paint, so a white
  fill covers what is below it.
- A design layer carries its scale (``metadata.vwx.scale``, the denominator),
  and ``header.metadata.vwx.design_layers`` the number of model space entities
  of each layer that the drawing displays (``entities``).
- A viewport carries its scale, whether its window is a saved crop, and how
  many paper entities of its sheet are drawn before it (``metadata.vwx.scale``,
  ``cropped`` and ``order``).

With ``layers="classes"`` the IR layers are the classes of the drawing instead
of its design layers: what the drawing itself displays, without sheets.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

from cad2d_ir.importers.base import (
    ImportDiagnostic,
    ImporterError,
    ImportOptions,
    ImportResult,
    MissingOptionalDependencyError,
)
from cad2d_ir.schema import validate_ir

# Saved layer states that Vectorworks displays (a gray layer is drawn dimmed).
_SHOWN = ("visible", "gray")
_POINT_KEYS = ("p1", "p2", "center", "insert")
_POINT_LIST_KEYS = ("vertices", "control_points", "fit_points")
# Per-object tables: record numbers, paths and transforms of every group,
# symbol instance, wall and plug-in object.
_OBJECT_TABLES = ("containers",)


def _vwx(item: Any) -> dict[str, Any]:
    """``metadata.vwx`` of an entity, table entry, layout or header."""
    metadata = item.get("metadata") if isinstance(item, dict) else None
    data = metadata.get("vwx") if isinstance(metadata, dict) else None
    return data if isinstance(data, dict) else {}


def _drawn(document: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Model space and block definitions: what design layers hold."""
    yield from document["entities"]
    for block in document.get("tables", {}).get("blocks", {}).values():
        yield from block["entities"]


def _entities(document: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield from _drawn(document)
    for layout in document.get("layouts", ()):
        yield from layout["entities"]


def _stacking_order(
    view_id: Any, sheet: dict[str, Any], paths: list[tuple[Any, ...]]
) -> int | None:
    """The number of paper entities of a sheet that are drawn before a viewport.

    Records are drawn in the order of their paths. The annotations of a
    viewport are its children, so they follow what the viewport shows.
    """
    if view_id is None:
        return None
    prefix: tuple[Any, ...] | None = None
    for path in paths:
        if view_id in path:
            prefix = path[: path.index(view_id) + 1]
            break
    if prefix is None and view_id in (sheet.get("child_ids") or ()):
        prefix = (sheet.get("id"), view_id)
    if prefix is None:
        return None
    return sum(path < prefix for path in paths)


def _count_layer_entities(
    document: dict[str, Any], names: dict[Any, Any], skip: frozenset[str] | set[str] = frozenset()
) -> None:
    """Record how many model space entities of each design layer the drawing displays.

    ``names`` maps an IR layer name to the id of its design layer.
    """
    counts: Counter[Any] = Counter()
    for entity in document["entities"]:
        layer = entity.get("layer")
        if layer in names and layer not in skip:
            counts[names[layer]] += 1
    for info in _vwx(document.get("header")).get("design_layers", ()):
        info["entities"] = counts.get(info.get("id"), 0)


def _class_layers(document: dict[str, Any]) -> dict[str, int]:
    """Put every entity on a layer named after its class.

    Two classes can share a name, or differ only by case, which layer tables of
    other formats do not tell apart: the later one gets its record number.
    """
    header = _vwx(document.get("header"))
    names: dict[Any, str] = {}
    saved: dict[Any, Any] = {}
    taken: set[str] = set()
    for info in header.get("classes", ()):
        name = info.get("name") or f"Class {info['id']}"
        if name.casefold() in taken:
            name = f"{name} ({info['id']})"
        taken.add(name.casefold())
        names[info["id"]] = name
        saved[info["id"]] = info.get("visibility")
    design = header.get("design_layers", ())
    _count_layer_entities(
        document, {info["ir_name"]: info["id"] for info in design if "ir_name" in info}
    )
    used: dict[str, Any] = {}
    for entity in _drawn(document):
        class_id = _vwx(entity).get("class_id")
        name = names.get(class_id) or f"Class {class_id}"
        entity["layer"] = name
        used.setdefault(name, class_id)
    document.setdefault("tables", {})["layers"] = {
        name: {
            "visible": True,
            "metadata": {
                "vwx": {"class_id": class_id, "visibility": saved.get(class_id)}
            },
        }
        for name, class_id in used.items()
    }
    for info in design:
        # The names of the design layers are not IR layers in this mode.
        info.pop("ir_name", None)
    header["layers"] = "classes"
    return {
        "hidden_design_layers": sum(
            info["visibility"] not in _SHOWN for info in design
        ),
        "hidden_layers_shown_by_viewports": 0,
        "sheet_only_entities": 0,
        "sheet_only_layers": 0,
        "class_layers": len(used),
        "sheet_layers_left_out": len(header.get("sheet_layers", ())),
    }


def _mark_layers(
    document: dict[str, Any], shown: set[tuple[int, ...]] | None
) -> dict[str, int]:
    """Record the saved state of every design layer and split off sheet-only geometry.

    ``shown`` holds the paths of what the drawing itself displays (no viewport
    overrides). ``None`` skips the search for sheet-only geometry.
    """
    design = _vwx(document.get("header")).get("design_layers", ())
    saved = {info["id"]: info["visibility"] for info in design}
    scales = {info["id"]: info.get("scale") for info in design}
    tables = document.setdefault("tables", {})
    table = tables.setdefault("layers", {})
    blocks = tables.get("blocks", {})
    # IR layer -> design layer. A design layer can have several IR layers: the
    # reader separates geometry that viewports show differently.
    owner = {info["ir_name"]: info["id"] for info in design if "ir_name" in info}
    total: Counter[Any] = Counter()
    for entity in _drawn(document):
        layer = entity.get("layer")
        total[layer] += 1
        layer_id = _vwx(entity).get("layer_id")
        if layer_id in saved:
            owner.setdefault(layer, layer_id)

    only: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    if shown is not None:
        candidates = list(document["entities"])
        for entity in document["entities"]:
            if entity.get("kind") == "DIMENSION":
                # The drawing of a dimension is in a block of its own.
                name = (entity.get("definition") or {}).get("block")
                candidates.extend(blocks.get(name, {}).get("entities", ()))
        for entity in candidates:
            path = _vwx(entity).get("path")
            if path is not None and tuple(path) not in shown:
                only[entity.get("layer")].append(entity)

    taken = {name.casefold() for name in table}
    split: dict[str, str] = {}
    sheet_only: set[str] = set()
    moved = 0
    for layer, entities in only.items():
        if layer not in owner:
            continue
        moved += len(entities)
        if len(entities) == total[layer]:
            sheet_only.add(layer)
            continue
        number = 1
        while (name := f"{layer}_VWX_{number}").casefold() in taken:
            number += 1
        taken.add(name.casefold())
        table[name] = dict(table.get(layer, {}))
        owner[name] = owner[layer]
        split[layer] = name
        sheet_only.add(name)
        for entity in entities:
            entity["layer"] = name

    used: set[str] = set()
    for layout in document.get("layouts", ()):
        for view in layout.get("viewports", ()):
            frozen = view.get("frozen_layers") or []
            extra = [split[name] for name in frozen if name in split]
            if extra:
                # A window shows the split-off part exactly when it shows the rest.
                frozen = view["frozen_layers"] = [*frozen, *extra]
            if view.get("visible", True):
                used.update(owner.keys() - set(frozen))

    # Geometry that only viewports show is not what the drawing displays.
    _count_layer_entities(document, owner, sheet_only)
    kept = 0
    for name, layer_id in owner.items():
        state = saved[layer_id]
        entry = table.setdefault(name, {})
        entry["visible"] = state in _SHOWN or name in used
        mark: dict[str, Any] = {"visibility": state}
        if scales.get(layer_id):
            mark["scale"] = scales[layer_id]
        if name in sheet_only:
            mark["sheet_only"] = True
        entry.setdefault("metadata", {})["vwx"] = {**_vwx(entry), **mark}
        if state not in _SHOWN and entry["visible"] and name not in sheet_only:
            kept += 1
    return {
        "hidden_design_layers": sum(state not in _SHOWN for state in saved.values()),
        "hidden_layers_shown_by_viewports": kept,
        "sheet_only_entities": moved,
        "sheet_only_layers": len(sheet_only),
    }


def _move(
    entity: dict[str, Any],
    dx: float,
    dy: float,
    blocks: dict[str, Any],
    done: set[str],
) -> None:
    """Translate one sheet entity in place."""

    def at(point: Any) -> list[Any]:
        return [point[0] + dx, point[1] + dy, *point[2:]]

    for key in _POINT_KEYS:
        if entity.get(key) is not None:
            entity[key] = at(entity[key])
    for key in _POINT_LIST_KEYS:
        if entity.get(key) is not None:
            entity[key] = [at(point) for point in entity[key]]
    for loop in entity.get("loops", ()):
        loop["vertices"] = [at(point) for point in loop["vertices"]]
    for line in entity.get("pattern_lines", ()):
        if line.get("base") is not None:
            line["base"] = at(line["base"])
    definition = entity.get("definition")
    if entity.get("kind") != "DIMENSION" or not isinstance(definition, dict):
        return
    points = definition.get("points")
    if isinstance(points, dict):
        definition["points"] = {
            key: point if point is None else at(point) for key, point in points.items()
        }
    # A dimension is drawn by a block of its own, in the coordinates of the sheet.
    name = definition.get("block")
    if name in blocks and name not in done:
        done.add(name)
        for inner in blocks[name]["entities"]:
            _move(inner, dx, dy, blocks, done)


def _place_sheets(document: dict[str, Any]) -> int:
    """Move each sheet so that its printable area starts at the origin.

    Vectorworks stores where the drawing area lies on the sheet. A layout of the
    IR has no such field: its origin is the lower left corner of the printable
    area. ``metadata.vwx.paper_origin_mm`` is the sheet point that became the
    origin, and ``page_center_mm`` is given in the moved coordinates.
    """
    blocks = document.get("tables", {}).get("blocks", {})
    done: set[str] = set()
    moved = 0
    for layout in document.get("layouts", ()):
        meta = _vwx(layout)
        center, size = meta.get("page_center_mm"), meta.get("page_size_mm")
        if not center or not size:
            continue
        dx, dy = size[0] / 2 - center[0], size[1] / 2 - center[1]
        meta["paper_origin_mm"] = [-dx, -dy]
        meta["page_center_mm"] = [size[0] / 2, size[1] / 2]
        if dx == 0 and dy == 0:
            continue
        moved += 1
        for entity in layout["entities"]:
            _move(entity, dx, dy, blocks, done)
        for view in layout.get("viewports", ()):
            x, y = view["center"][:2]
            view["center"] = [x + dx, y + dy]
    return moved


def _diagnostics(result: ImportResult, layers: dict[str, int]) -> list[ImportDiagnostic]:
    stats = result.statistics
    messages = []
    if stats["status"] in ("unsupported", "partial"):
        messages.append(
            ImportDiagnostic(
                code="VWX_PARTIAL_READ",
                severity="warning",
                message=(
                    "No supported graphics were recovered from the selected VWX objects."
                    if stats["status"] == "unsupported"
                    else "Some VWX content was skipped, approximated or retained as metadata."
                ),
                details={
                    "status": stats["status"],
                    "skipped_direct_objects": stats["skipped_direct_objects"],
                    "skipped_paper_objects": stats["skipped_paper_objects"],
                    "reader_diagnostics": len(result.diagnostics),
                },
            )
        )
    for issue in result.diagnostics:
        messages.append(
            replace(
                issue,
                code="VWX_READER_DIAGNOSTIC",
                details={**(issue.details or {}), "reader_code": issue.code},
            )
        )
    if "class_layers" in layers:
        messages.append(
            ImportDiagnostic(
                code="VWX_CLASS_LAYERS",
                severity="info",
                message=(
                    "The layers are the classes of the drawing. Design layers that "
                    "are hidden in the saved file and sheet layers were not imported."
                ),
                action="normalized",
                details={
                    "classes": layers["class_layers"],
                    "hidden_design_layers": layers["hidden_design_layers"],
                    "sheet_layers": layers["sheet_layers_left_out"],
                },
            )
        )
    elif layers["hidden_design_layers"]:
        messages.append(
            ImportDiagnostic(
                code="VWX_HIDDEN_LAYERS_KEPT",
                severity="info",
                message=(
                    "Design layers that are hidden in the saved file were imported; "
                    "tables.layers[*].metadata.vwx.visibility has the saved state."
                ),
                action="preserved_metadata",
                details={
                    "layers": layers["hidden_design_layers"],
                    "shown_by_viewports": layers["hidden_layers_shown_by_viewports"],
                },
            )
        )
    if layers["sheet_only_entities"]:
        messages.append(
            ImportDiagnostic(
                code="VWX_SHEET_ONLY_GEOMETRY",
                severity="info",
                message=(
                    "Geometry that only sheet viewports show is on layers marked "
                    "metadata.vwx.sheet_only."
                ),
                action="preserved_metadata",
                details={
                    "entities": layers["sheet_only_entities"],
                    "layers": layers["sheet_only_layers"],
                },
            )
        )
    for code, key, message in (
        (
            "VWX_HIDDEN_CLASS_OBJECTS_SKIPPED",
            "hidden_class_objects",
            "Objects of classes that are hidden in the saved file were left out.",
        ),
        (
            "VWX_NON_PLAN_OBJECTS_SKIPPED",
            "excluded_non_plan_objects",
            "Objects without saved Top/Plan graphics (3D only) were left out.",
        ),
    ):
        if stats.get(key):
            messages.append(
                ImportDiagnostic(
                    code=code,
                    severity="info",
                    message=message,
                    action="skipped",
                    details={"count": stats[key]},
                )
            )
    if stats.get("sheets_moved"):
        messages.append(
            ImportDiagnostic(
                code="VWX_SHEET_ORIGIN_MOVED",
                severity="info",
                message=(
                    "Sheets were moved so that the printable area starts at the origin; "
                    "layouts[*].metadata.vwx.paper_origin_mm is the sheet point that "
                    "became the origin."
                ),
                action="normalized",
                details={"layouts": stats["sheets_moved"]},
            )
        )
    return messages


def convert_vwx_file_to_ir(
    path: str | Path,
    *,
    options: ImportOptions | None = None,
    layers: Literal["design_layers", "classes"] = "design_layers",
) -> ImportResult:
    """Keep layout projections separate from paper graphics and annotations.

    With ``entity_provenance=False`` the entities keep only the fill mark, the
    viewports their scale, whether they are cropped and their place in the
    stacking order of the sheet, and the per-object tables
    (``header.metadata.vwx.containers`` and those of the layouts) are left out.

    ``layers="classes"`` reads what the drawing itself displays (the design
    layers that are visible in the saved file) and puts every entity on a
    layer named after its class. Sheets are not imported in that mode.
    """
    if layers not in ("design_layers", "classes"):
        raise ValueError("layers must be 'design_layers' or 'classes'")
    try:
        import ezvwx
        from ezvwx.cad2d import to_ir
    except ImportError as exc:
        raise MissingOptionalDependencyError(
            "VWX support requires the optional dependency ezvwx (0.1.0a4 or later); "
            'install it with `pip install "cad2d-ir[vwx]"`.'
        ) from exc
    if not hasattr(ezvwx, "Sheet"):
        raise MissingOptionalDependencyError(
            "VWX sheet support requires ezvwx 0.1.0a4 or later."
        )

    source_path = Path(path)
    opts = options or ImportOptions()
    by_class = layers == "classes"
    try:
        drawing = ezvwx.readfile(source_path)
        if by_class:
            result = to_ir(drawing)
        else:
            layer_ids = [layer.id for layer in drawing.design_layers]
            result = to_ir(
                drawing, layer_ids, sheet_ids=[sheet.id for sheet in drawing.sheets]
            )
            # What the drawing itself displays, without the class overrides of
            # viewports.
            plan = drawing.top_plan(layer_ids)
    except ezvwx.InspectionError as exc:
        raise ImporterError(
            f"Cannot read Vectorworks file {source_path}: {exc}"
        ) from exc
    document = result.document
    document["version"] = opts.ir_version
    document["source"].update(format="vwx", name=source_path.name)
    if by_class:
        marks = _class_layers(document)
        result.statistics.update(marks, sheets_moved=0)
    else:
        shown = {tuple(item.path) for item in (*plan.entities, *plan.containers)}
        marks = _mark_layers(document, shown)
        result.statistics.update(marks, sheets_moved=_place_sheets(document))
    for layout in document.get("layouts", ()):
        paths = [tuple(_vwx(entity).get("path") or ()) for entity in layout["entities"]]
        for view in layout.get("viewports", ()):
            saved = _vwx(view)
            window: dict[str, Any] = {"cropped": bool(saved.get("crop_bounds"))}
            if saved.get("scale"):
                window["scale"] = saved["scale"]
            order = _stacking_order(saved.get("id"), _vwx(layout), paths)
            if order is not None:
                window["order"] = order
            if opts.entity_provenance:
                if "source" in view:
                    view["source"]["format"] = "vwx"
                view["metadata"] = {
                    **(view.get("metadata") or {}),
                    "vwx": {**saved, **window},
                }
            else:
                view.pop("source", None)
                view["metadata"] = {"vwx": window}
    for entity in _entities(document):
        fill = entity.get("kind") == "HATCH" and entity.get("solid") is True
        if not opts.entity_provenance:
            entity.pop("source", None)
            entity.pop("metadata", None)
            if fill:
                entity["metadata"] = {"vwx": {"fill": True}}
            continue
        if "source" in entity:
            entity["source"]["format"] = "vwx"
        if fill:
            # A fill and its outline share one metadata dictionary: mark a copy.
            metadata = entity.get("metadata") or {}
            entity["metadata"] = {**metadata, "vwx": {**_vwx(entity), "fill": True}}
    if not opts.entity_provenance:
        for holder in (document.get("header"), *document.get("layouts", ())):
            for key in _OBJECT_TABLES:
                _vwx(holder).pop(key, None)
    if opts.validate:
        validate_ir(document)
    result.statistics["completeness"] = (
        "partial"
        if result.statistics["status"] in ("partial", "unsupported")
        else "complete"
    )
    result.diagnostics = _diagnostics(result, marks)
    return result
