from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from cad2d_ir.codecs.dxf import (
    EntityMapEntry,
    GenericDimensionMode,
    TargetVersion,
    dxf_text_encoding,
    dxf_to_ir,
    ir_to_dxf,
    read_dxf_file,
)
from cad2d_ir.constants import CURRENT_IR_VERSION
from cad2d_ir.diagnostics import ExportDiagnostic
from cad2d_ir.importers.base import (
    ImportDiagnostic,
    ImportOptions,
    ImportResult,
)
from cad2d_ir.importers.registry import import_file
from cad2d_ir.model3d import Model3DCollector
from cad2d_ir.schema import validate_ir


@dataclass(slots=True)
class DxfToIrResult:
    document: dict[str, Any]
    warnings: list[str]
    diagnostics: list[ImportDiagnostic] = field(default_factory=list)
    # ``keep_3d=True`` の側道(cad2d_ir.model3d)。それ以外は None
    model3d: dict[str, Any] | None = None

    @property
    def encoding(self) -> str | None:
        """Return the detected file encoding when this result came from a file."""
        source = self.document.get("source")
        if not isinstance(source, dict):
            return None
        metadata = source.get("metadata")
        if not isinstance(metadata, dict):
            return None
        encoding = metadata.get("encoding")
        return str(encoding) if encoding is not None else None


@dataclass(slots=True)
class IrToDxfResult:
    dxf_text: str
    warnings: list[str]
    diagnostics: list[ExportDiagnostic] = field(default_factory=list)
    entity_map: list[EntityMapEntry] = field(default_factory=list)
    target_version: str = "AC1024"
    #: Byte encoding to store ``dxf_text`` with: UTF-8, or for DXF R12 the code
    #: page the text of the drawing asked for (named in ``$DWGCODEPAGE``).
    encoding: str = "utf-8"


@dataclass(slots=True)
class HpglToDxfResult:
    """One explicitly selected paper page and both stages' diagnostics."""

    imported: ImportResult
    exported: IrToDxfResult
    page: int  # zero based


def convert_hpgl_file_to_dxf(
    path: str | Path,
    *,
    page: int | None = None,
    strict: bool = True,
    profile: Any = None,
    limits: Any = None,
    geometry_limits: Any = None,
    max_entities: int = 200_000,
    target_version: TargetVersion = "AC1024",
) -> HpglToDxfResult:
    """Convert one page through IR; multi-page input requires a zero-based page.

    All pages remain in ``imported.document``. DXF contains only the selected
    sheet in paper space. Its name/paper setup are not reproduced by the writer.
    """
    imported = convert_hpgl_file_to_ir(
        path,
        strict=strict,
        profile=profile,
        limits=limits,
        geometry_limits=geometry_limits,
        max_entities=max_entities,
    )
    layouts = imported.document["layouts"]
    if page is None:
        if len(layouts) != 1:
            raise ValueError(
                "Multi-page HP-GL requires an explicit page (Python: 0 based; CLI: --page 1 based)"
            )
        page = 0
    if (
        isinstance(page, bool)
        or not isinstance(page, int)
        or not 0 <= page < len(layouts)
    ):
        raise ValueError("HP-GL page index is out of range")
    used_blocks = {
        e["block"] for e in layouts[page]["entities"] if e["kind"] == "INSERT"
    }
    document = copy.deepcopy(
        {
            **imported.document,
            "layouts": [layouts[page]],
            "tables": {
                **imported.document["tables"],
                "blocks": {
                    n: b
                    for n, b in imported.document["tables"]["blocks"].items()
                    if n in used_blocks
                },
            },
        }
    )
    document["layouts"][0]["active"] = True
    extra = [
        ExportDiagnostic(
            code="HPGL_DXF_LAYOUT_METADATA_OMITTED",
            severity="warning",
            action="skipped",
            message="DXF retains paper-space coordinates; layout name and paper setup are not serialized by this writer.",
        )
    ]
    if target_version == "AC1024":
        weights = (
            0,
            5,
            9,
            13,
            15,
            18,
            20,
            25,
            30,
            35,
            40,
            50,
            53,
            60,
            70,
            80,
            90,
            100,
            106,
            120,
            140,
            158,
            200,
            211,
        )
        scopes = [
            document["layouts"][0]["entities"],
            *[b["entities"] for b in document["tables"]["blocks"].values()],
        ]
        changed = 0
        for scope in scopes:
            for entity in scope:
                width = entity.get("lineweight_mm", 0.0)
                normalized = min(weights, key=lambda n: abs(n / 100 - width)) / 100
                if abs(width - normalized) > 1e-12:
                    entity["lineweight_mm"] = normalized
                    changed += 1
        if changed:
            extra.append(
                ExportDiagnostic(
                    code="HPGL_DXF_WIDTH_APPROXIMATED",
                    severity="warning",
                    action="approximated",
                    message=f"{changed} pen widths were mapped to supported DXF lineweights; original widths remain in IR.",
                )
            )
    exported = convert_ir_to_dxf_text(document, target_version=target_version)
    exported.diagnostics.extend(extra)
    exported.warnings.extend(d.message for d in extra)
    return HpglToDxfResult(imported, exported, page)


def convert_dxf_text_to_ir(
    dxf_text: str,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    keep_3d: bool | Literal["stats"] = False,
    curve_segments: int = 96,
) -> DxfToIrResult:
    warnings: list[str] = []
    collector = (
        Model3DCollector(curve_segments=curve_segments, stats_only=keep_3d == "stats")
        if keep_3d
        else None
    )
    document = dxf_to_ir(
        dxf_text,
        ir_version=ir_version,
        validate=validate,
        warnings=warnings,
        model3d=collector,
    )
    diagnostics = [
        ImportDiagnostic(
            code="DXF_IMPORT_WARNING",
            severity="warning",
            message=warning,
        )
        for warning in warnings
    ]
    return DxfToIrResult(
        document=document,
        warnings=warnings,
        diagnostics=diagnostics,
        model3d=_finalize_model3d(collector, document),
    )


def _finalize_model3d(
    collector: Model3DCollector | None, document: dict[str, Any]
) -> dict[str, Any] | None:
    if collector is None:
        return None
    return collector.finalize(units=document.get("header", {}).get("units"))


def convert_dxf_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    encoding: str = "auto",
    keep_3d: bool | Literal["stats"] = False,
    curve_segments: int = 96,
) -> DxfToIrResult:
    warnings: list[str] = []
    diagnostics: list[ImportDiagnostic] = []
    collector = (
        Model3DCollector(curve_segments=curve_segments, stats_only=keep_3d == "stats")
        if keep_3d
        else None
    )
    document = read_dxf_file(
        path,
        ir_version=ir_version,
        validate=validate,
        warnings=warnings,
        diagnostics=diagnostics,
        encoding=encoding,
        model3d=collector,
    )
    diagnosed_messages = {diagnostic.message for diagnostic in diagnostics}
    diagnostics.extend(
        ImportDiagnostic(
            code="DXF_IMPORT_WARNING",
            severity="warning",
            message=warning,
        )
        for warning in warnings
        if warning not in diagnosed_messages
    )
    return DxfToIrResult(
        document=document,
        warnings=warnings,
        diagnostics=diagnostics,
        model3d=_finalize_model3d(collector, document),
    )


def convert_file_to_ir(
    path: str | Path,
    *,
    source_format: str = "auto",
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    encoding: str = "auto",
    entity_provenance: bool = True,
    keep_3d: bool | Literal["stats"] = False,
) -> ImportResult:
    """Convert a supported CAD file to IR using format detection or an explicit adapter.

    ``entity_provenance=False`` omits per-entity ``source``/``metadata`` (JWW,
    IDW, EXB, DRA-CAD, VWX; DWF omits ``source``), roughly halving peak memory for render-only
    imports of very large drawings.
    ``keep_3d=True`` (DWG/DXF) returns the geometry before XY projection in
    ``ImportResult.model3d``; see ``cad2d_ir.model3d``.
    ``keep_3d="stats"`` returns only its counts there, without holding the
    geometry: check them with ``cad2d_ir.model3d.has_3d_content`` and import
    again with ``keep_3d=True`` when the drawing has 3D content.
    """
    return import_file(
        path,
        source_format=source_format,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            encoding=encoding,
            entity_provenance=entity_provenance,
            keep_3d=keep_3d,
        ),
    )


def convert_jww_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
) -> ImportResult:
    """Convert a JWW file directly to IR without an intermediate DXF representation."""
    from cad2d_ir.importers.jww import convert_jww_file_to_ir as import_jww

    return import_jww(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
        ),
    )


def convert_jwk_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    text_sizing: str = "stored_baseline",
) -> ImportResult:
    """Convert a JWK registered symbol (DOS Jw_cad) to IR.

    ``text_sizing`` is ``"stored_baseline"`` (text that the Jw_cad reference
    preset does not span is sized from its stored baseline) or
    ``"reference_presets"``.
    """
    from cad2d_ir.importers.jww import convert_jwk_file_to_ir as import_jwk

    return import_jwk(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
        ),
        text_sizing=text_sizing,
    )


def convert_jws_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
) -> ImportResult:
    """Convert a JWS registered symbol (Jw_cad 図形登録) to IR."""
    from cad2d_ir.importers.jww import convert_jws_file_to_ir as import_jws

    return import_jws(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
        ),
    )


def convert_dwg_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    keep_3d: bool | Literal["stats"] = False,
) -> ImportResult:
    """Convert a DWG file directly to IR without an intermediate DXF."""
    from cad2d_ir.importers.dwg import convert_dwg_file_to_ir as import_dwg

    return import_dwg(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            keep_3d=keep_3d,
        ),
    )


def convert_dgn_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    encoding: str = "auto",
) -> ImportResult:
    """Convert a V7 or V8 DGN file directly to IR without an intermediate DXF."""
    from cad2d_ir.importers.dgn import convert_dgn_file_to_ir as import_dgn

    return import_dgn(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            encoding=encoding,
        ),
    )


def convert_dwf_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
) -> ImportResult:
    """Convert a 2D DWF or DWFx file directly to IR."""
    from cad2d_ir.importers.dwf import convert_dwf_file_to_ir as import_dwf

    return import_dwf(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
        ),
    )


def convert_dracad_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    entity_provenance: bool = True,
    limits: Any = None,
    read_limits: Any = None,
    source_name: str | None = None,
) -> ImportResult:
    """Convert a DRA-CAD drawing (MPZ, MPS, MPX or MPUW) directly to IR.

    Requires the ``dracad`` extra (``ezdracad``). Coordinates are the stored
    drawing coordinates taken as millimetres; the drawing scale and the sheet
    are in ``header.metadata.dracad``. Dimensions, leaders and hatches are
    converted from the geometry DRA-CAD saved for them. ``limits`` is an
    ``ezdracad.ParseLimits`` and ``read_limits`` an
    ``ezdracad.best_effort.BestEffortLimits``; by default the budgets are raised
    above ``ezdracad``'s so that production-size drawings read. A file saved
    with a password is not read. Text fields are replaced by what DRA-CAD
    prints for them; ``source_name`` gives the file name they print when
    ``path`` is a copy under another name.
    """
    from cad2d_ir.importers.dracad import convert_dracad_file_to_ir as import_dracad

    return import_dracad(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            entity_provenance=entity_provenance,
        ),
        limits=limits,
        read_limits=read_limits,
        source_name=source_name,
    )


def convert_exb_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    entity_provenance: bool = True,
    parse_options: Any = None,
) -> ImportResult:
    """Convert a CAXA EXB drawing (CAXA CAD / 电子图板) directly to IR.

    Requires the ``exb`` extra (``ezexb``). Coordinates are the stored model
    coordinates taken as millimetres; the drawing scale and the paper detected
    from the frame block are in ``header.metadata.exb``. ``parse_options`` is an
    ``ezexb.ParseOptions``; by default the resource budgets are raised well above
    ``ezexb``'s conservative defaults so that production-size drawings read.
    """
    from cad2d_ir.importers.exb import convert_exb_file_to_ir as import_exb

    return import_exb(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            entity_provenance=entity_provenance,
        ),
        parse_options=parse_options,
    )


def convert_mi_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    encoding: str = "auto",
) -> ImportResult:
    """Convert an MI text file or supported gzip-wrapped BI file directly to IR."""
    from cad2d_ir.importers.mi import convert_mi_file_to_ir as import_mi

    return import_mi(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            encoding=encoding,
        ),
    )


def convert_hpgl_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    profile: Any = None,
    limits: Any = None,
    geometry_limits: Any = None,
    max_entities: int = 200_000,
    entity_provenance: bool = True,
    label_mode: str = "glyph",
    model_page: int | None = None,
    operation_metadata: bool = True,
) -> ImportResult:
    """Import HP-GL/limited PCL/PJL into separate paper layouts in mm.

    Requires cad2d-ir[hpgl]. Profile and resource arguments are ezhpgl objects.
    Approximation and known omission diagnostics remain nonfatal in strict mode.
    ``label_mode="label"`` emits one TEXT per label line; ``model_page`` (zero
    based) promotes that page to the model entities; ``operation_metadata=False``
    omits the per-operation tables from the page metadata.
    """
    from cad2d_ir.importers.hpgl import convert_hpgl_file_to_ir as import_hpgl

    return import_hpgl(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            entity_provenance=entity_provenance,
        ),
        profile=profile,
        limits=limits,
        geometry_limits=geometry_limits,
        max_entities=max_entities,
        label_mode=label_mode,
        model_page=model_page,
        operation_metadata=operation_metadata,
    )


def convert_icad_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    entity_provenance: bool = True,
) -> ImportResult:
    """Convert the 2D drawing area of an iCAD SX file (.icd) directly to IR.

    Requires the ``icad`` extra (``icadkit`` 0.3.9 or later). Every 2D view is
    placed on the sheet by its saved placement record and the sheet is divided
    by the dominant view scale, so the coordinates are real-size millimetres;
    the scale and the paper are in ``header.metadata.icd``. The 3D parts of the
    same file are not read (see ``cad3d-ir-icad``).
    """
    from cad2d_ir.importers.icad import convert_icad_file_to_ir as import_icad

    return import_icad(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            entity_provenance=entity_provenance,
        ),
    )


def convert_edrw_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    entity_provenance: bool = True,
) -> ImportResult:
    """Convert an eDrawings drawing (.edrw) directly to IR.

    Requires the ``edrawings`` extra (``edrawings-kit`` 0.2 or later). The sheets
    of the drawing are composed in paper millimetres from the stored segment tree
    and modelling matrices; the first drawing sheet is the model space, further
    sheets are ``layouts``, and the drawing is divided by the dominant view scale
    so the main view is at real size (``header.metadata.edrw``). The 3D models the
    views project are not drawn.
    """
    from cad2d_ir.importers.edrawings import convert_edrw_file_to_ir as import_edrw

    return import_edrw(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            entity_provenance=entity_provenance,
        ),
    )


def convert_idw_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
    entity_provenance: bool = True,
) -> ImportResult:
    """Convert an Autodesk Inventor IDW drawing's saved display directly to IR.

    Requires the ``idw`` extra (``inventor-kit``). Coordinates are sheet paper
    space scaled from Inventor's internal centimetres to millimetres.
    """
    from cad2d_ir.importers.idw import convert_idw_file_to_ir as import_idw

    return import_idw(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
            entity_provenance=entity_provenance,
        ),
    )


def convert_pdf_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    entity_provenance: bool = True,
    pages: Sequence[int] | None = None,
    scale: str | float = "auto",
    embed_images: bool = False,
    rebuild_dashes: bool = True,
    infer_layers: bool = True,
) -> ImportResult:
    """Rebuild the CAD structure of a vector PDF directly as IR.

    Requires the ``pdf`` extra (``pypdfium2``). Coordinates are paper
    millimetres of the page as displayed; with ``scale="auto"`` the plot scale
    is recovered from the dimension texts, or else read off the title block,
    and applied; a number is the scale to apply (model millimetres per paper
    millimetre). ``pages`` selects 1-based pages (default: all, tiled along +X).
    ``rebuild_dashes`` joins the separate strokes of dashed lines into single
    lines with a linetype, and ``infer_layers`` sorts the entities of a PDF
    without layers into layers by kind, linetype and line width.
    """
    from cad2d_ir.importers.pdf import convert_pdf_file_to_ir as import_pdf

    return import_pdf(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            entity_provenance=entity_provenance,
        ),
        pages=pages,
        scale=scale,
        embed_images=embed_images,
        rebuild_dashes=rebuild_dashes,
        infer_layers=infer_layers,
    )


def convert_sxf_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    curve_segments: int = 96,
) -> ImportResult:
    """Convert an SXF SFC/P21 file directly to IR without an intermediate DXF."""
    from cad2d_ir.importers.sxf import convert_sxf_file_to_ir as import_sxf

    return import_sxf(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            curve_segments=curve_segments,
        ),
    )


def convert_ncz_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    entity_provenance: bool = True,
    limits: Any = None,
    source_name: str | None = None,
) -> ImportResult:
    """Convert a Netcad NCZ drawing directly to IR.

    Requires the ``ncz`` extra (``ezncz``). The model space is converted in
    the stored map coordinates, X being the easting and Y the northing, taken
    as metres; elevations are left out. A layer that was not displayed when
    the drawing was saved is a hidden layer. Symbols of external libraries
    become inserts of a generic block, and smart objects are left out. What
    the file states about its producer and its coordinate system is in
    ``header.metadata.ncz``. ``limits`` is an ``ezncz.ParseLimits``.
    ``source_name`` is the name the drawing has for its user when ``path`` is
    a copy under another name.
    """
    from cad2d_ir.importers.ncz import convert_ncz_file_to_ir as import_ncz

    return import_ncz(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            entity_provenance=entity_provenance,
        ),
        limits=limits,
        source_name=source_name,
    )


def convert_kosdic_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    entity_provenance: bool = True,
    sheet_id: int | None = None,
    source_name: str | None = None,
) -> ImportResult:
    """Convert a KOSDIC drawing (a ``.kos`` cabinet or a plain ``.stp``) to IR.

    Requires the ``kosdic`` extra (``ezkosdic``). The first drawing sheet is
    converted as it is plotted: its views placed and cut at their boundaries,
    symbols resolved into their members, and strokes with a width as solid
    fills of their outlines. A sheet with one upright view at scale 1 is in
    the coordinates of the model; any other sheet is in sheet coordinates.
    What the file states about its sheet and views is in
    ``header.metadata.kosdic``. ``sheet_id`` selects another sheet by the
    instance id of its ``DRAWING_SHEET_REVISION``. ``source_name`` is the name
    the drawing has for its user when ``path`` is a copy under another name.
    """
    from cad2d_ir.importers.kosdic import convert_kosdic_file_to_ir as import_kosdic

    return import_kosdic(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            entity_provenance=entity_provenance,
        ),
        sheet_id=sheet_id,
        source_name=source_name,
    )


def convert_vwx_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    entity_provenance: bool = True,
    layers: Literal["design_layers", "classes"] = "design_layers",
) -> ImportResult:
    """Read Vectorworks Top/Plan geometry and sheet layouts using ezvwx.

    Unsupported saved geometry is reported in diagnostics and statistics.
    An unreadable container always raises an importer error.

    ``layers="classes"`` gives one IR layer per class instead of one per design
    layer: the design layers that the saved file displays, without sheets.
    """
    from cad2d_ir.importers.vwx import convert_vwx_file_to_ir as import_vwx

    return import_vwx(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            entity_provenance=entity_provenance,
        ),
        layers=layers,
    )


def convert_tfas_file_to_ir(
    path: str | Path,
    *,
    ir_version: str = CURRENT_IR_VERSION,
    validate: bool = True,
    strict: bool = True,
    entity_provenance: bool = True,
    limits: Any = None,
    source_name: str | None = None,
) -> ImportResult:
    """Convert a Tfas drawing (TFS, TFX) or template (TFT) directly to IR.

    Requires the ``tfas`` extra (``eztfas``). The sheets of the model layout
    become layers, hidden where the sheet was not displayed when the drawing
    was saved; sheets of print layouts are left out. Coordinates are the stored
    drawing coordinates in millimetres; the drawing scale and the paper are in
    ``header.metadata.tfas``. ``limits`` is an ``eztfas.ParseLimits``; by
    default the budgets are raised above ``eztfas``'s so that production-size
    drawings read. ``source_name`` is the name the drawing has for its user
    when ``path`` is a copy under another name.
    """
    from cad2d_ir.importers.tfas import convert_tfas_file_to_ir as import_tfas

    return import_tfas(
        path,
        options=ImportOptions(
            ir_version=ir_version,
            validate=validate,
            strict=strict,
            entity_provenance=entity_provenance,
        ),
        limits=limits,
        source_name=source_name,
    )


def convert_ir_to_dxf_text(
    document: dict[str, Any],
    *,
    validate: bool = True,
    target_version: TargetVersion = "AC1024",
    curve_segments: int = 96,
    generic_dimensions: GenericDimensionMode = "explode",
    consume: bool = False,
    entity_map: bool = True,
) -> IrToDxfResult:
    """Write an IR document as DXF text.

    ``consume=True`` uses the document up (see ``ir_to_dxf``): for a caller that
    does not need the IR again, a large drawing is then not held whole beside
    the DXF being built.

    ``entity_map=False`` leaves ``IrToDxfResult.entity_map`` empty: the map has
    an entry for every record written, which a caller that does not read it
    need not pay for on a large drawing.
    """
    warnings: list[str] = []
    diagnostics: list[ExportDiagnostic] = []
    written_map: list[EntityMapEntry] = []
    dxf_text = ir_to_dxf(
        document,
        validate=validate,
        warnings=warnings,
        diagnostics=diagnostics,
        entity_map=written_map if entity_map else None,
        target_version=target_version,
        curve_segments=curve_segments,
        generic_dimensions=generic_dimensions,
        consume=consume,
    )
    return IrToDxfResult(
        dxf_text=dxf_text,
        warnings=warnings,
        diagnostics=diagnostics,
        entity_map=written_map,
        target_version=target_version,
        encoding=dxf_text_encoding(dxf_text),
    )


def convert_ir_file_to_dxf(
    path: str | Path,
    *,
    validate: bool = True,
    target_version: TargetVersion = "AC1024",
    curve_segments: int = 96,
    generic_dimensions: GenericDimensionMode = "explode",
) -> IrToDxfResult:
    document = load_ir_json(path, validate=validate)
    return convert_ir_to_dxf_text(
        document,
        validate=validate,
        target_version=target_version,
        curve_segments=curve_segments,
        generic_dimensions=generic_dimensions,
    )


def load_ir_json(path: str | Path, *, validate: bool = True) -> dict[str, Any]:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if validate:
        validate_ir(document)
    return document


def dump_ir_json(
    document: dict[str, Any],
    path: str | Path,
    *,
    pretty: bool = True,
    validate: bool = True,
) -> None:
    if validate:
        validate_ir(document)
    indent = 2 if pretty else None
    text = json.dumps(document, ensure_ascii=False, indent=indent)
    if pretty:
        text += "\n"
    Path(path).write_text(text, encoding="utf-8")
