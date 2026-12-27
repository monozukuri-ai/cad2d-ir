"""Stable diagnostic contracts and the public diagnostic-code catalog."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

DiagnosticSeverity = Literal["info", "warning", "error"]
ExportAction = Literal["skipped", "approximated", "exploded", "normalized"]


@dataclass(frozen=True, slots=True)
class ExportDiagnostic:
    """A structured message emitted while exporting an IR document."""

    code: str
    severity: DiagnosticSeverity
    message: str
    entity_id: str | None = None
    action: ExportAction | None = None

    def as_dict(self) -> dict[str, str]:
        """Return a JSON-serializable representation without empty fields."""
        result = {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }
        if self.entity_id is not None:
            result["entity_id"] = self.entity_id
        if self.action is not None:
            result["action"] = self.action
        return result


@dataclass(frozen=True, slots=True)
class DiagnosticCode:
    """Catalog metadata for one stable diagnostic identifier."""

    severity: DiagnosticSeverity
    action: str | None
    adapter: str
    condition: str


DIAGNOSTIC_CODES: dict[str, DiagnosticCode] = {
    "ICD_2D_UNITS_ASSUMED_MM": DiagnosticCode(
        "info",
        "assumed",
        "ICD import",
        "iCAD SX stores view-local coordinates in millimetres; the sheet was composed in millimetres.",
    ),
    "ICD_2D_VIEW_PLACED": DiagnosticCode(
        "info",
        "normalized",
        "ICD import",
        "2D views were placed on the sheet by their saved placement records (origin and scale); `details.views` lists them.",
    ),
    "ICD_2D_PLACEMENT_MISSING": DiagnosticCode(
        "warning",
        "approximated",
        "ICD import",
        "A 2D view has no placement record in the 2D global view; it was placed at the sheet origin with the scale of its header (several such views are laid out side by side).",
    ),
    "ICD_2D_REGISTERED_PART": DiagnosticCode(
        "info",
        "normalized",
        "ICD import",
        "The file is a registered part (a 2D library symbol); its view was read as the drawing at scale 1.",
    ),
    "ICD_2D_SCALE_APPLIED": DiagnosticCode(
        "info",
        "normalized",
        "ICD import",
        "The sheet was divided by the dominant view scale so the drawing is at real size; the denominator is `header.metadata.icd.paper_scale`.",
    ),
    "ICD_2D_MIXED_SCALES": DiagnosticCode(
        "warning",
        "approximated",
        "ICD import",
        "Views drawn at a scale other than the dominant one keep their place on the sheet but are not at real size; `details.scales` lists the other scales.",
    ),
    "ICD_2D_SHEET_DETECTED": DiagnosticCode(
        "info",
        "detected",
        "ICD import",
        "The paper was taken from the extent of the 2D global view (an ISO A size, or the smallest one fitted around the frame) or from the geometry bounds; it is `header.metadata.icd.sheet`.",
    ),
    "ICD_2D_NO_VIEWS": DiagnosticCode(
        "warning",
        "skipped",
        "ICD import",
        "The file has no 2D view (a 3D model only); the document is empty.",
    ),
    "ICD_2D_TYPE_UNSUPPORTED": DiagnosticCode(
        "warning",
        "skipped",
        "ICD import",
        "Saved records of types icadkit does not decode (legacy dimension and text layouts, line information, motion records) were skipped; `details.types` counts them per raw type.",
    ),
    "ICD_2D_ENTITY_INVALID": DiagnosticCode(
        "warning",
        "skipped",
        "ICD import",
        "A saved entity with invalid or non-finite geometry was skipped.",
    ),
    "ICD_2D_TEXT_UNPLACED": DiagnosticCode(
        "warning",
        "skipped",
        "ICD import",
        "A text run has no saved line origin (rotated or unobserved layout) and was skipped.",
    ),
    "ICD_2D_TEXT_LAYOUT_PARTIAL": DiagnosticCode(
        "info",
        "approximated",
        "ICD import",
        "A text with a partially qualified layout uses its saved origin and default metrics.",
    ),
    "ICD_2D_TEXT_VERTICAL_SPLIT": DiagnosticCode(
        "info",
        "approximated",
        "ICD import",
        "Vertical writing was split into one `TEXT` per character stacked downwards.",
    ),
    "ICD_2D_TEXT_PRIVATE_USE": DiagnosticCode(
        "warning",
        "approximated",
        "ICD import",
        "Texts contain private-use characters (iCAD SX's own symbol glyphs, CP932 0xF0xx); they are kept as saved and most fonts show nothing for them. `details.characters` counts them.",
    ),
    "ICD_2D_DIMENSION_FROM_SAVED": DiagnosticCode(
        "info",
        "flattened",
        "ICD import",
        "Dimensions were rebuilt from the items iCAD SX saved (arrowheads as solid fills, dimension and extension lines, the value text) in a block referenced by `definition.block`; the construction semantics are not decoded.",
    ),
    "ICD_2D_DIMENSION_PARTIAL": DiagnosticCode(
        "warning",
        "approximated",
        "ICD import",
        "Dimensions with an unobserved item layout keep their saved items only; the kind is `GENERIC`.",
    ),
    "ICD_2D_CURVE_AS_POLYLINE": DiagnosticCode(
        "info",
        "approximated",
        "ICD import",
        "Free curves were drawn as `LWPOLYLINE`s interpolated through the knots iCAD SX saved; the segment coefficients of the smooth curve are not decoded.",
    ),
    "ICD_2D_LEADER_AS_LINES": DiagnosticCode(
        "info",
        "flattened",
        "ICD import",
        "Leader notes were drawn as their text lines, a solid arrowhead and the leader lines; hidden alternative items were not drawn.",
    ),
    "ICD_2D_SYMBOL_ITEMS": DiagnosticCode(
        "info",
        "flattened",
        "ICD import",
        "Symbols were drawn from their saved items (point markers, lines, arcs) and text runs; the member lists of groups carry no geometry.",
    ),
    "ICD_2D_ATTRIBUTE_RECORDS": DiagnosticCode(
        "info",
        "skipped",
        "ICD import",
        "Attribute records (line information without framed items, motion verification) carry no drawing geometry and were not drawn; `details.count` counts them.",
    ),
    "ICD_2D_HATCH_AS_LINES": DiagnosticCode(
        "info",
        "flattened",
        "ICD import",
        "Hatches were converted to the parallel lines iCAD SX saved (`metadata.icd.hatch`); the boundary and pattern are not kept as a `HATCH`.",
    ),
    "ICD_2D_LINE_WIDTH_ASSUMED": DiagnosticCode(
        "info",
        "assumed",
        "ICD import",
        "Line width codes were mapped to provisional millimetre widths (`LINE_WIDTH_MM`: 2 = 0.25 mm, 3 = 0.35 mm, …).",
    ),
    "ICD_2D_LINE_STYLE_UNKNOWN": DiagnosticCode(
        "warning",
        "approximated",
        "ICD import",
        "Entities with an unobserved line style code were drawn as continuous lines; `details.codes` counts them.",
    ),
    "ICD_2D_COLOR_PALETTE": DiagnosticCode(
        "info",
        "skipped",
        "ICD import",
        "Colours are iCAD SX palette indices (kept in `metadata.icd.color_index`) and were not mapped to RGB.",
    ),
    "HPGL_SOURCE_DIAGNOSTIC": DiagnosticCode(
        "warning",
        "source_action",
        "HP-GL import/export",
        "ezhpgl reports a source error, approximation or known omission; details retain its code and original byte span.",
    ),
    "HPGL_SOURCE_APPROXIMATION": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "An entity depends on an approximate source label/cursor; per-entity approximation metadata retains this marker.",
    ),
    "HPGL_DOT_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "A pen dot uses POINT display semantics.",
    ),
    "HPGL_LINE_STYLE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "Nominal dash lengths are retained; per-path phase, adaptive repeats, caps or joins may differ.",
    ),
    "HPGL_CLIP_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "Rectangle clipping applies to centerlines; painted stroke edges and clipped caps may differ.",
    ),
    "HPGL_CURVE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "A clipped/degenerate curve or polygon boundary uses core preview vertices.",
    ),
    "HPGL_HATCH_EXPLODED": DiagnosticCode(
        "warning",
        "exploded",
        "HP-GL import/export",
        "Hatch/crosshatch fill uses explicit core paint segments.",
    ),
    "HPGL_FILL_OMITTED": DiagnosticCode(
        "warning",
        "skipped",
        "HP-GL import/export",
        "A collinear fill, a fill crossing its clip, or a nonzero winding fill is omitted because IR HATCH cannot express that case safely.",
    ),
    "HPGL_TEXT_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "Positioned glyphs use substitute-font TEXT; reflected glyphs use block INSERT.",
    ),
    "HPGL_TEXT_CLIP_OMITTED": DiagnosticCode(
        "warning",
        "skipped",
        "HP-GL import/export",
        "A glyph not wholly inside its clip envelope is omitted; original label bytes remain in layout metadata.",
    ),
    "HPGL_TEXT_CLIP_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "In label mode a label line crossing its clip is kept whole; IR TEXT has no clip.",
    ),
    "HPGL_TEXT_ENCODING_GUESSED": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "In label mode label bytes outside Roman-8 (0x80-0x9F) were decoded as Shift_JIS (cp932); the original bytes remain in layout metadata.",
    ),
    "HPGL_PAGE_PROMOTED": DiagnosticCode(
        "warning",
        "normalized",
        "HP-GL import/export",
        "The requested page became the model entities and its page metadata moved to header.metadata.hpgl; other pages remain layouts.",
    ),
    "HPGL_DXF_LAYOUT_METADATA_OMITTED": DiagnosticCode(
        "warning",
        "skipped",
        "HP-GL import/export",
        "The current DXF writer does not serialize layout name or paper setup.",
    ),
    "HPGL_DXF_WIDTH_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "HP-GL import/export",
        "HP-GL direct DXF export maps arbitrary pen widths to supported DXF lineweights; IR keeps original widths.",
    ),
    "DXF_IMPORT_WARNING": DiagnosticCode(
        "warning", None, "DXF import", "Legacy wrapper for a DXF parser warning."
    ),
    "DXF_UNSUPPORTED_ENTITY": DiagnosticCode(
        "warning",
        "skipped",
        "DXF import",
        "Unsupported DXF entities were skipped: one diagnostic per entity kind, "
        "and `details.count` is their number.",
    ),
    "DXF_NONGRAPHIC_ENTITY_IGNORED": DiagnosticCode(
        "info",
        None,
        "DXF import",
        "Records that put nothing on a drawing were not converted: lights and "
        "cameras, viewports off a sheet or without a window, and sequence "
        "records without their entity.",
    ),
    "DXF_EMPTY_PROXY_GRAPHIC_IGNORED": DiagnosticCode(
        "info",
        None,
        "DXF import",
        "Entities of an application whose stored picture (proxy graphic) is "
        "empty were not converted.",
    ),
    "DXF_MULTILEADER_AS_LINES": DiagnosticCode(
        "info",
        "exploded",
        "DXF import",
        "Multileaders were drawn as their leader lines, arrowheads and labels.",
    ),
    "DXF_TABLE_AS_BLOCK": DiagnosticCode(
        "info",
        "converted",
        "DXF import",
        "Tables were drawn as references to the blocks that hold their lines "
        "and texts.",
    ),
    "DXF_ENCODING_DETECTED": DiagnosticCode(
        "info", "detected", "DXF import", "The file encoding was selected."
    ),
    "DXF_DECODE_REPLACED": DiagnosticCode(
        "warning",
        "normalized",
        "DXF import",
        "Undecodable input bytes were replaced while decoding.",
    ),
    "DXF_BINARY_DETECTED": DiagnosticCode(
        "info", "detected", "DXF import", "The input was a binary DXF file."
    ),
    "DXF_LINE_BREAKS_NORMALIZED": DiagnosticCode(
        "info",
        "normalized",
        "DXF import",
        "Line breaks with a doubled carriage return were read as one line break.",
    ),
    "DXF_STREAM_RESYNCED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF import",
        "Unparsable lines were skipped and parsing resumed at the next record.",
    ),
    "DXF_TRAILING_DATA_IGNORED": DiagnosticCode(
        "info", "skipped", "DXF import", "Lines after the EOF marker were ignored."
    ),
    "DXF_TRAILING_LINE_IGNORED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF import",
        "An unpaired trailing line (truncated file or stray data) was ignored.",
    ),
    "DXF_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error", "skipped", "DXF import", "A malformed DXF entity was skipped."
    ),
    "DXF_HATCH_EDGE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF import",
        "HATCH ellipse/spline boundary edges were approximated by polyline segments.",
    ),
    "DXF_TEXT_HEIGHT_DEFAULTED": DiagnosticCode(
        "warning",
        "normalized",
        "DXF import",
        "A non-positive TEXT/MTEXT height was replaced by a unit-based default.",
    ),
    "DXF_LEADER_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF import",
        "A LEADER was imported as its polyline path without arrowhead.",
    ),
    "DXF_NON_XY_PLANE_PROJECTED": DiagnosticCode(
        "warning",
        "projected",
        "DXF import",
        "Axis-aligned XZ/YZ geometry was projected losslessly to the IR XY plane.",
    ),
    "DXF_HATCH_LOOP_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF import",
        "A HATCH boundary loop could not be reconstructed and was skipped.",
    ),
    "DXF_PAPERSPACE_LAYOUT_PRESERVED": DiagnosticCode(
        "info",
        "preserved_layout",
        "DXF import",
        "Paper-space entities were kept in layouts, apart from model space.",
    ),
    "DXF_LAYOUT_PROMOTED": DiagnosticCode(
        "info",
        "promoted",
        "DXF import",
        "Model space was empty, so a paper-space layout became the drawing.",
    ),
    "DXF_MESH_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF import",
        "A polygon mesh or polyface mesh (3D surface) was skipped.",
    ),
    "DXF_POLYLINE_3D_PROJECTED": DiagnosticCode(
        "warning",
        "projected",
        "DXF import",
        "A 3D polyline that leaves the XY plane was projected to XY.",
    ),
    "DXF_TOLERANCE_EXPLODED": DiagnosticCode(
        "warning",
        "exploded",
        "DXF import",
        "A feature control frame was drawn as lines and texts.",
    ),
    "JWW_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error", "skipped", "JWW / JWS import", "A malformed JWW entity was skipped."
    ),
    "JWW_ZERO_FLATNESS_NORMALIZED": DiagnosticCode(
        "warning",
        "normalized",
        "JWW / JWS import",
        "A zero ellipse flatness was replaced.",
    ),
    "JWW_TEXT_HEIGHT_DEFAULTED": DiagnosticCode(
        "warning",
        "normalized",
        "JWW / JWS import",
        "A non-positive text height was replaced.",
    ),
    "JWW_ZERO_BLOCK_SCALE_NORMALIZED": DiagnosticCode(
        "warning", "normalized", "JWW / JWS import", "A zero block scale was replaced."
    ),
    "DXF_IMAGE_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF export",
        "An IMAGE entity was not written: DXF R12 has no raster images, or the "
        "image has no positive size.",
    ),
    "DXF_IMAGE_REFERENCED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF export",
        "An embedded image was written as a reference to its file name; a DXF "
        "never carries the pixels.",
    ),
    "DXF_IMAGE_SIZE_ASSUMED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF export",
        "The size of an image in pixels was unknown and one pixel per drawing "
        "unit was assumed; the drawn size is kept.",
    ),
    "DXF_IMAGE_LINKED": DiagnosticCode(
        "info",
        None,
        "DXF import",
        "An IMAGE entity references its raster file by path; the IR keeps the "
        "path in href and has no pixels.",
    ),
    "DXF_IMAGE_DEF_MISSING": DiagnosticCode(
        "warning",
        None,
        "DXF import",
        "The IMAGEDEF an IMAGE refers to is not in OBJECTS; the placement is "
        "kept without a file path.",
    ),
    "DXF_IMAGE_CLIP_IGNORED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF import",
        "The clip boundary of an IMAGE was not applied; the IMAGE spans its "
        "full extent.",
    ),
    "DXF_IMAGE_AXES_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF import",
        "The pixel axes of an IMAGE are mirrored or not at a right angle; the "
        "IMAGE keeps its width, height and the rotation of the column axis only.",
    ),
    "JWW_IMAGE_EMBEDDED": DiagnosticCode(
        "info",
        "converted",
        "JWW import",
        "A ^@BM image placement became an IMAGE entity with the file bytes decoded "
        "from the drawing's image archive.",
    ),
    "JWW_IMAGE_LINKED": DiagnosticCode(
        "warning",
        None,
        "JWW import",
        "A ^@BM image placement refers to a file that is not embedded in the "
        "drawing; the IMAGE entity keeps the path in href and has no pixels.",
    ),
    "JWW_IMAGE_DECODE_FAILED": DiagnosticCode(
        "warning",
        "skipped",
        "JWW import",
        "An embedded image could not be decompressed; the IMAGE entity keeps the "
        "path in href and has no pixels.",
    ),
    "JWW_UNSUPPORTED_ENTITY": DiagnosticCode(
        "warning",
        "skipped",
        "JWW / JWS import",
        "Unsupported JWW entities were skipped: one diagnostic per entity kind, "
        "and `details.count` is their number.",
    ),
    "JWW_CURVE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "JWW / JWS import",
        "Source geometry was approximated.",
    ),
    "JWW_UNRESOLVED_BLOCK_REFERENCE": DiagnosticCode(
        "warning", None, "JWW / JWS import", "A referenced JWW block was not resolved."
    ),
    "JWW_BLOCK_LIST_TRUNCATED": DiagnosticCode(
        "error",
        "skipped",
        "JWW import",
        "The JWW block definition list ended early; definitions read before the "
        "error were kept and the image archive after the list was not read.",
    ),
    "JWW_ENTITY_LIST_TRUNCATED": DiagnosticCode(
        "error",
        "skipped",
        "JWW import",
        "The JWW entity list ended early; entities read before the error were kept.",
    ),
    "JWW_METADATA_SETTING_EXTRACTED": DiagnosticCode(
        "info",
        "preserved_metadata",
        "JWW / JWS import",
        "An internal Jw_cad setting TEXT was moved to document metadata.",
    ),
    "JWW_PEN_TABLE_PRESERVED": DiagnosticCode(
        "info",
        "preserved_metadata",
        "JWW import",
        "The printer pen table (line width per pen color) was kept in header.metadata.jww.pens; "
        "entities with pen width 0 take their pen color's width as lineweight_mm.",
    ),
    "JWW_DECODE_REPLACED": DiagnosticCode(
        "warning",
        "normalized",
        "JWW / JWS import",
        "Undecodable CP932 bytes in a JWW string were replaced.",
    ),
    "JWS_SYMBOL_COORDINATES": DiagnosticCode(
        "info",
        None,
        "JWS import",
        "The symbol's coordinates were kept in the paper millimetres of the drawing "
        "it was registered from; the insertion origin and the layer group scales "
        "are recorded in header.metadata.jws and were not applied.",
    ),
    "JWS_DRAWING_SETTINGS_DEFAULTED": DiagnosticCode(
        "info",
        "normalized",
        "JWS import",
        "A JWS symbol stores no layer names, pen palette, line type patterns, paper "
        "size or memo; layers are named by group and layer number and line types "
        "use the Jw_cad defaults.",
    ),
    "JWS_IMAGE_REFERENCE_ONLY": DiagnosticCode(
        "warning",
        None,
        "JWS import",
        "A ^@BM image placement in a symbol refers to a file that a JWS cannot "
        "carry; the IMAGE entity keeps the path in href and has no pixels.",
    ),
    "JWK_SYMBOL_COORDINATES": DiagnosticCode(
        "info",
        None,
        "JWK import",
        "The symbol's model millimetres were divided by the scale saved with it: "
        "the coordinates are paper millimetres with the registration point at "
        "the origin. The scale is on every layer and in header.metadata.jwk.",
    ),
    "JWK_DRAWING_SETTINGS_DEFAULTED": DiagnosticCode(
        "info",
        "normalized",
        "JWK import",
        "A JWK symbol stores no layer names, pen palette, line type patterns, "
        "fonts, text sizes, paper size or memo; layers are named by group and "
        "layer number, and pens, line types and text presets use the Jw_cad "
        "defaults.",
    ),
    "JWK_TEXT_SIZED_FROM_BASELINE": DiagnosticCode(
        "info",
        "normalized",
        "JWK import",
        "Text whose stored baseline the Jw_cad reference preset does not span was "
        "sized from that baseline (details carry the count).",
    ),
    "JWK_TEXT_WIDTH_FROM_PRESET": DiagnosticCode(
        "info",
        "normalized",
        "JWK import",
        "Text ends where the Jw_cad reference preset puts its end, which differs "
        "from the stored end of its baseline (details carry the count and the "
        "largest difference).",
    ),
    "JWK_IMAGE_REFERENCE_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "JWK import",
        "A ^@BM image placement in a symbol names a file that a JWK cannot carry "
        "and was skipped.",
    ),
    "JWK_EMPTY_TEXT_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "JWK import",
        "A text record without characters was skipped.",
    ),
    "JWK_ATTRIBUTE_UNVERIFIED": DiagnosticCode(
        "warning",
        "retained",
        "JWK import",
        "The reader kept a value outside the ones it has verified: a pen, line "
        "style or text preset number (drawn as number 1), or a form of the header "
        "(info).",
    ),
    "JWK_TRAILING_DATA": DiagnosticCode(
        "warning",
        "skipped",
        "JWK import",
        "Bytes after the declared body of the symbol were skipped.",
    ),
    "DRACAD_UNITS_ASSUMED_MM": DiagnosticCode(
        "info",
        "assumed",
        "DRA-CAD import",
        "A DRA-CAD drawing carries no unit; coordinates were taken as millimetres at real size. The drawing scale and the sheet are in `header.metadata.dracad`.",
    ),
    "DRACAD_GENERATION_UNVERIFIED": DiagnosticCode(
        "warning",
        "assumed",
        "DRA-CAD import",
        "The file was saved in a record generation outside those the reader was checked against (raw markers 3 to 25); it was read with the same record layouts.",
    ),
    "DRACAD_PARTIAL_READ": DiagnosticCode(
        "warning",
        "skipped",
        "DRA-CAD import",
        "`ezdracad` could not decode every object: kinds it does not read, objects that did not fit their layout, or stray records. `details` has the counts by object kind.",
    ),
    "DRACAD_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error",
        "skipped",
        "DRA-CAD import",
        "A decoded object could not be converted (non-strict mode); it was skipped.",
    ),
    "DRACAD_DIMENSION_FROM_PACKAGE": DiagnosticCode(
        "info",
        "exploded",
        "DRA-CAD import",
        "Dimensions are drawn from the lines, arcs, arrowheads and text DRA-CAD saved for them, as a block in `definition.block`; they are not associative.",
    ),
    "DRACAD_DEFINITION_NOT_DRAWN": DiagnosticCode(
        "warning",
        "skipped",
        "DRA-CAD import",
        "A dimension or hatch has a definition but no saved geometry; DRA-CAD draws nothing for it either, and it is left out.",
    ),
    "DRACAD_CURVE_APPROXIMATED": DiagnosticCode(
        "info",
        "approximated",
        "DRA-CAD import",
        "Quadratic and cubic splines and Bezier curves became polylines through the points `ezdracad` evaluates.",
    ),
    "DRACAD_POLYLINE_EXPLODED": DiagnosticCode(
        "info",
        "exploded",
        "DRA-CAD import",
        "The members of a polyline do not form one path; they are drawn as separate lines and arcs and the fill of the polyline is left out.",
    ),
    "DRACAD_3D_PROJECTED": DiagnosticCode(
        "info",
        "normalized",
        "DRA-CAD import",
        "Three-dimensional lines and the edges of faces in space were projected to the XY plane; faces are not filled.",
    ),
    "DRACAD_IMAGE_REFERENCED": DiagnosticCode(
        "info",
        "normalized",
        "DRA-CAD import",
        "A placed image keeps the path of its file in `href`; a DRA-CAD drawing does not contain the pixels.",
    ),
    "DRACAD_PASTED_PICTURE_EMBEDDED": DiagnosticCode(
        "info",
        "preserved",
        "DRA-CAD import",
        "A picture pasted into the drawing as a bitmap is an `IMAGE` with its pixels in `data`: the bitmap is part of the file.",
    ),
    "DRACAD_PASTED_OBJECT_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "DRA-CAD import",
        "An object pasted from another program that is not a bitmap picture is left out: only the program it comes from can draw it. `details.kinds` lists the kinds as their programs name them.",
    ),
    "DRACAD_EXTERNAL_REFERENCE_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "DRA-CAD import",
        "A reference to another drawing is left out, whether it is laid under this one or placed as a part: the referenced file is not part of this file. `details.files` lists the names.",
    ),
    "DRACAD_UNDEFINED_BLOCK": DiagnosticCode(
        "warning",
        "skipped",
        "DRA-CAD import",
        "A block reference names a block the file does not define; it is left out.",
    ),
    "DRACAD_TEXT_FORMAT_REMOVED": DiagnosticCode(
        "info",
        "normalized",
        "DRA-CAD import",
        "A text lost its inline formatting (font, height and colour of a part of the text); the characters are kept.",
    ),
    "DRACAD_TEXT_FIELD_FILLED": DiagnosticCode(
        "info",
        "normalized",
        "DRA-CAD import",
        "Text fields (`{TCODE:…}`, `{PSET:…}`) were replaced by what DRA-CAD prints for them: the file name, the comment, the paper, the scales and the property set of the drawing.",
    ),
    "DRACAD_TEXT_FIELD_UNRESOLVED": DiagnosticCode(
        "info",
        "normalized",
        "DRA-CAD import",
        "Text fields were left empty: DRA-CAD takes their values from the application, the user, the clock or the file system, not from the drawing.",
    ),
    "DRACAD_LAYOUT_SHEETS": DiagnosticCode(
        "info",
        "preserved",
        "DRA-CAD import",
        "Sheets of the drawing are kept as `layouts`, with their windows onto the model; `entities` is the model.",
    ),
    "DRACAD_VIEWPORT_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "DRA-CAD import",
        "A window of a sheet is left out: its outline is not a rectangle or its view is not usable.",
    ),
    "DRACAD_TEXT_VERTICAL_IGNORED": DiagnosticCode(
        "info",
        "normalized",
        "DRA-CAD import",
        "A text in a font for vertical writing is laid out horizontally.",
    ),
    "DRACAD_ARROWHEAD_UNKNOWN": DiagnosticCode(
        "warning",
        "skipped",
        "DRA-CAD import",
        "An arrowhead has a type outside the known ones and is left out.",
    ),
    "EXB_UNITS_ASSUMED_MM": DiagnosticCode(
        "info",
        "assumed",
        "EXB import",
        "An EXB drawing carries no unit; coordinates were taken as millimetres at real size (the drawing scale is `header.metadata.exb.paper_scale`).",
    ),
    "EXB_PAPER_DETECTED": DiagnosticCode(
        "info",
        "detected",
        "EXB import",
        "The paper size was measured from the `*FRAME…` block placed in the space and recorded in `header.metadata.exb.paper`.",
    ),
    "EXB_PARTIAL_READ": DiagnosticCode(
        "warning",
        None,
        "EXB import",
        "`ezexb` read the drawing in partial mode: some records could not be decoded and the dimension semantics are not decoded. For a legacy drawing: part of the content could not be decoded (the message quotes `ezexb`'s findings).",
    ),
    "EXB_UNSUPPORTED_ENTITY": DiagnosticCode(
        "warning",
        "skipped",
        "EXB import",
        "Records of a type `ezexb` cannot decode and that carry no cached display records (images and embedded objects, for example) were skipped; `details.type_id` is the record GUID and `details.count` their number. The viewports of layouts are reported as `EXB_LAYOUT_VIEWPORT_SKIPPED`. Also reported per entity for a decoded kind without an IR mapping (a 2D view).",
    ),
    "EXB_CACHED_DISPLAY_EXPLODED": DiagnosticCode(
        "info",
        "exploded",
        "EXB import",
        "Engineering symbols (surface roughness, geometric tolerance, datum, section marker), part numbers, tables, views, arrays and other records whose own fields are not decoded were drawn from the display records CAXA cached with them, as lines, arcs, texts, fills and block references in the entity list; their values and associations are not decoded. `details.types` counts them per `ezexb` kind and record GUID, `details.unsupported_records` the cached records without an IR form.",
    ),
    "EXB_CONSTRUCTION_LINE_CLIPPED": DiagnosticCode(
        "warning",
        "approximated",
        "EXB import",
        "A construction line (unbounded in both directions) was drawn as a LINE across the extent of the other entities of its space or block; one in a scope without any other entity was skipped (`details.skipped`).",
    ),
    "EXB_CURVE_BASIS_NORMALIZED": DiagnosticCode(
        "info",
        "normalized",
        "EXB import",
        "Arcs or circles stored basis vectors that are scaled or not perpendicular, or polylines a zero normal; they were read as CAXA draws them: the stored radius, starting along the stored X vector and turning toward the stored Y vector, and polyline vertices in the XY plane.",
    ),
    "EXB_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error",
        "skipped",
        "EXB import",
        "A malformed EXB entity was skipped.",
    ),
    "EXB_DIMENSION_FROM_CACHE": DiagnosticCode(
        "info",
        "flattened",
        "EXB import",
        "Dimensions were rebuilt from the display records CAXA cached (lines, arcs, arrow fills, text) in a block referenced by `definition.block`; the stored value and text are kept, the construction, associativity and tolerance semantics are not decoded.",
    ),
    "EXB_PRODUCT_BUILD_UNVERIFIED": DiagnosticCode(
        "info",
        "assumed",
        "EXB import",
        "The CAXA product build was not verified against a native sample; `ezexb` read the stored entities with the rules of its major version (`details.product_build`).",
    ),
    "EXB_TEXT_ALIGNMENT_ASSUMED": DiagnosticCode(
        "info",
        "assumed",
        "EXB import",
        "Texts were read as top-left without a verification against CAXA: they have an alignment code the importer does not know (0 to 11 are known), or several lines and a code on the baseline (9 to 11), a case verified only for attributes of code 9, which are not reported (details carry the count, the number of texts per unknown code in `codes` and, when there are any, per code with several lines in `several_lines`).",
    ),
    "EXB_TEXT_ESCAPE_NORMALIZED": DiagnosticCode(
        "info",
        "normalized",
        "EXB import",
        "CAXA text escapes were rewritten: `%c` / `%d` / `%p` / `%x` as ⌀ ° ± ×, deviation (`\\D…|a;`, `|b;`, `|c;`) and fit (`\\V…|a;`) tolerances and stacks with a height code (`\\S\\H…;上^下;`) as DXF-style `\\S上^下;` stacks; width factors and fonts for Latin and CJK characters (`\\W0.8^0.7;`, `\\W^0.8;`, `\\fArial^SimSun||;`) as DXF `\\W` and `\\f` codes, and `\\A3;` removed.",
    ),
    "EXB_TEXT_SYMBOL_DROPPED": DiagnosticCode(
        "warning",
        "skipped",
        "EXB import",
        "A surface roughness symbol embedded in text (`\\R…;`) has no text form and was removed.",
    ),
    "EXB_TEXT_FIT_WIDTH_FACTOR": DiagnosticCode(
        "info",
        "approximated",
        "EXB import",
        "A fit-to-box text got a `width_factor` derived from its stored box width, since CAXA compresses the glyphs to the box.",
    ),
    "EXB_TEXT_VERTICAL_IGNORED": DiagnosticCode(
        "warning",
        "approximated",
        "EXB import",
        "A vertical-writing text was converted as horizontal text; the writing direction is in `metadata.exb`.",
    ),
    "EXB_HATCH_BOUNDARY_SAMPLED": DiagnosticCode(
        "warning",
        "approximated",
        "EXB import",
        "Hatch or solid boundaries with arcs, ellipses, NURBS or bulges were sampled as polyline loops.",
    ),
    "EXB_HATCH_PATTERN_PRESERVED": DiagnosticCode(
        "info",
        "preserved_metadata",
        "EXB import",
        "The CAXA hatch pattern name, angle, scale and stored line definitions are kept in `metadata.exb.hatch`; the pattern lines are not regenerated.",
    ),
    "EXB_LEGACY_FORMAT": DiagnosticCode(
        "info",
        "flattened",
        "EXB import",
        "A legacy drawing (signature `CaxaEbForWindows`, `details.container_version`) was read with `ezexb`'s legacy profile: blocks, dimensions and tables are flattened into lines, arcs and text in one model space. `details.notes` lists what `ezexb` did not decode behind geometry it kept.",
    ),
    "EXB_LINE_WIDTH_PRESET": DiagnosticCode(
        "info",
        "assumed",
        "EXB import",
        "Symbolic CAXA line widths (thin / mid / wide / double wide) were mapped to the default 0.25 / 0.35 / 0.5 / 0.7 mm.",
    ),
    "EXB_POLYLINE_WIDTH_DROPPED": DiagnosticCode(
        "warning",
        "approximated",
        "EXB import",
        "A polyline had segment widths, which the IR polyline does not carry.",
    ),
    "EXB_ZERO_INSERT_SCALE_NORMALIZED": DiagnosticCode(
        "warning",
        "normalized",
        "EXB import",
        "A zero block reference scale was replaced with 1.0.",
    ),
    "EXB_ELLIPSE_AXES_ASSUMED": DiagnosticCode(
        "warning",
        "approximated",
        "EXB import",
        "An ellipse's major axis was taken as the stored x axis rotated by the stored rotation.",
    ),
    "EXB_ATTRIBUTE_DEFINITIONS_SKIPPED": DiagnosticCode(
        "info",
        None,
        "EXB import",
        "Attribute definitions inside block definitions (title block templates) were not converted: CAXA does not draw them. The values a block reference carries are kept as `attribute_texts` on the INSERT.",
    ),
    "EXB_ATTRIBUTE_DEFINITIONS_DRAWN": DiagnosticCode(
        "info",
        "converted",
        "EXB import",
        "Attribute definitions placed in a space became `TEXT` entities that show their tag, where CAXA draws them: the place, height, rotation, alignment and style are those of the stored text of the definition, and the tag, prompt and default value are in `metadata.exb.attribute_definition` with entity provenance.",
    ),
    "EXB_LAYOUT_VIEWPORT_SKIPPED": DiagnosticCode(
        "info",
        None,
        "EXB import",
        "Viewports of layout spaces (the windows of a layout onto the model) were not converted. They hold no geometry of their own: the model entities and the entities of each layout are unaffected. `details.count` is their number.",
    ),
    "EXB_POLYLINE_3D_PROJECTED": DiagnosticCode(
        "warning",
        "projected",
        "EXB import",
        "3D polylines whose stored vertices leave the XY plane were drawn through their XY coordinates, as CAXA shows them in the drawing; Z was left out (the stored vertices are in `metadata.exb.polyline_3d` with entity provenance). `details.count` is their number, `details.polylines` the number of all 3D polylines and `details.without_extent` the number without any extent in XY, which were skipped. Needs `ezexb` 0.3.5 or later.",
    ),
    "EXB_BLOCK_SOLID_ATTACHED": DiagnosticCode(
        "info",
        None,
        "EXB import",
        "A block definition's attached fill was converted as a solid HATCH inside the block.",
    ),
    "EXB_LAYOUTS_PRESERVED": DiagnosticCode(
        "info",
        "preserved_metadata",
        "EXB import",
        "Spaces after the first were kept as `layouts`.",
    ),
    "EXB_LAYOUT_PROMOTED": DiagnosticCode(
        "warning",
        "normalized",
        "EXB import",
        "The first space had no entities; the space with the most entities became the model entities.",
    ),
    "EXB_UNRESOLVED_LAYER": DiagnosticCode(
        "warning",
        "normalized",
        "EXB import",
        "Entities reference layer ids missing from the layer table; placeholder layer names `EXB_LAYER_<id>` were used.",
    ),
    "EXB_TEXT_STYLE_UNRESOLVED": DiagnosticCode(
        "warning",
        "normalized",
        "EXB import",
        "Texts reference text style ids missing from the text style table; no style was assigned.",
    ),
    "DWG_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error", "skipped", "DWG import", "A malformed DWG entity was skipped."
    ),
    "DWG_ZERO_INSERT_SCALE_NORMALIZED": DiagnosticCode(
        "warning", "normalized", "DWG import", "A zero insert scale was replaced."
    ),
    "DWG_MINSERT_ARRAY_PRESERVED": DiagnosticCode(
        "warning",
        "preserved_metadata",
        "DWG import",
        "MINSERT array data was preserved as metadata.",
    ),
    "DWG_UNRESOLVED_BLOCK_REFERENCE": DiagnosticCode(
        "warning", None, "DWG import", "A referenced DWG block was not resolved."
    ),
    "DWG_HIDDEN_ATTRIBUTE_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "DWG import",
        "Attribute definitions inside blocks and invisible attributes without a block reference were skipped.",
    ),
    "DWG_DUPLICATE_BLOCK_NAME_RENAMED": DiagnosticCode(
        "info",
        "renamed",
        "DWG import",
        "Blocks that share their name with another block were renamed.",
    ),
    "DWG_UNSUPPORTED_ENTITY": DiagnosticCode(
        "warning",
        "skipped",
        "DWG import",
        "Unsupported DWG entities were skipped: one diagnostic per entity kind, "
        "and `details.count` is their number.",
    ),
    "DWG_ENTITY_NOT_READ": DiagnosticCode(
        "warning",
        "skipped",
        "DWG import",
        "Entities of a kind the importer converts were in the file and not "
        "among the entities the DWG reader gave: one diagnostic per kind, and "
        "`details.count` is their number.",
    ),
    "DWG_NONGRAPHIC_ENTITY_IGNORED": DiagnosticCode(
        "info",
        None,
        "DWG import",
        "Records that put nothing on a drawing were not converted: viewports "
        "off a sheet or without a window, lights, cameras and long transactions.",
    ),
    "DWG_EMPTY_PROXY_GRAPHIC_IGNORED": DiagnosticCode(
        "info",
        None,
        "DWG import",
        "Entities of an application whose stored picture (proxy graphic) is "
        "empty were not converted.",
    ),
    "DWG_TABLE_AS_BLOCK": DiagnosticCode(
        "info",
        "converted",
        "DWG import",
        "Tables were drawn as references to the blocks that hold their lines "
        "and texts.",
    ),
    "DWG_MULTILEADER_AS_LINES": DiagnosticCode(
        "info",
        "exploded",
        "DWG import",
        "Multileaders were drawn as their leader lines, arrowheads and labels.",
    ),
    "DWG_IMAGE_LINKED": DiagnosticCode(
        "info",
        None,
        "DWG import",
        "IMAGE entities reference raster files by path (a DWG never embeds the "
        "pixels); each keeps the path in href, the pixel size and placement "
        "vectors in metadata.dwg.image, and has no pixels.",
    ),
    "DWG_IMAGE_CLIP_IGNORED": DiagnosticCode(
        "warning",
        "approximated",
        "DWG import",
        "The clip boundary of an IMAGE was not applied; the IMAGE spans its full "
        "extent and the boundary stays in metadata.dwg.image.",
    ),
    "DWG_IMAGE_AXES_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "DWG import",
        "The pixel axes of an IMAGE are mirrored or not at a right angle; the "
        "IMAGE keeps its width, height and the rotation of the column axis only.",
    ),
    "DWG_PAPERSPACE_ENTITY_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "DWG import",
        "Paper-space entities were skipped (packages before 0.10.5).",
    ),
    "DWG_PAPERSPACE_LAYOUT_PRESERVED": DiagnosticCode(
        "info",
        "preserved_layout",
        "DWG import",
        "Paper-space entities were kept in layouts, apart from model space.",
    ),
    "DWG_LAYOUT_PROMOTED": DiagnosticCode(
        "info",
        "promoted",
        "DWG import",
        "Model space was empty, so a paper-space layout became the drawing.",
    ),
    "DWG_TOLERANCE_EXPLODED": DiagnosticCode(
        "warning",
        "exploded",
        "DWG import",
        "Feature control frames were drawn as lines and texts.",
    ),
    "DWG_CURVE_APPROXIMATED": DiagnosticCode(
        "warning", "approximated", "DWG import", "Source geometry was approximated."
    ),
    "DWG_NONPLANAR_PROJECTED": DiagnosticCode(
        "warning", "projected", "DWG import", "Non-planar geometry was projected to XY."
    ),
    "DWG_HEADER_UNITS_UNREADABLE": DiagnosticCode(
        "warning",
        None,
        "DWG import",
        "The DWG header variables could not be decoded for units.",
    ),
    "DWG_UNSUPPORTED_INSUNITS": DiagnosticCode(
        "warning",
        "normalized",
        "DWG import",
        "A $INSUNITS code without an IR units mapping fell back to unknown.",
    ),
    "DGN_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error", "skipped", "DGN import", "A malformed DGN entity was skipped."
    ),
    "DGN_3D_FLATTENED": DiagnosticCode(
        "warning",
        "projected",
        "DGN import",
        "A 3D design was projected to the IR XY plane.",
    ),
    "DGN_ENCODING_DETECTED": DiagnosticCode(
        "info", "detected", "DGN import", "The file text encoding was selected."
    ),
    "DGN_UNSUPPORTED_ENTITY": DiagnosticCode(
        "warning",
        "skipped",
        "DGN import",
        "Unsupported DGN elements were skipped: one diagnostic per element kind, "
        "and `details.count` is their number.",
    ),
    "DGN_HIDDEN_ELEMENTS_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "DGN import",
        "V8 elements that the drawing does not display (flagged as invisible, "
        "or inside such an element) were left out.",
    ),
    "DGN_DIMENSION_REBUILT": DiagnosticCode(
        "warning",
        "approximated",
        "DGN import",
        "Dimension elements were drawn from their stored definition: the file "
        "holds no picture of a dimension, so its lines, terminators and text are "
        "laid out by this reader. `details.count` is their number.",
    ),
    "DGN_CURVE_APPROXIMATED": DiagnosticCode(
        "warning", "approximated", "DGN import", "Source geometry was approximated."
    ),
    "DGN_COMPLEX_FLATTENED": DiagnosticCode(
        "warning", "flattened", "DGN import", "A complex element was flattened."
    ),
    "DGN_TEXT_DECODE_REPLACED": DiagnosticCode(
        "warning",
        "normalized",
        "DGN import",
        "Undecodable DGN text bytes were replaced.",
    ),
    "DGN_UNKNOWN_UNITS": DiagnosticCode(
        "warning", None, "DGN import", "The DGN master unit was not mapped to IR units."
    ),
    "DGN_V8_LEVEL_TABLE_APPLIED": DiagnosticCode(
        "info",
        "preserved_metadata",
        "DGN import",
        "The V8 level table (name, number and ByLevel symbology) was put on the layers.",
    ),
    "DGN_V8_EXTRA_MODELS_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "DGN import",
        "A multi-model V8 file was reduced to one converted model.",
    ),
    "DGN_SHARED_CELL_UNRESOLVED": DiagnosticCode(
        "warning",
        "skipped",
        "DGN import",
        "Shared-cell instances were skipped: all of a V8 model (definitions are "
        "not decoded), or a V7 instance of a cell that has no definition.",
    ),
    "DWF_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error", "skipped", "DWF import", "A malformed DWF entity was skipped."
    ),
    "DWF_APPEARANCE_EFFECTS_FLATTENED": DiagnosticCode(
        "warning",
        "flattened",
        "DWF import",
        "Clipping, opacity-mask, or compositing effects were not applied to geometry.",
    ),
    "DWF_UNSUPPORTED_ENTITY": DiagnosticCode(
        "warning",
        "skipped",
        "DWF import",
        "Unsupported DWF entities were skipped: one diagnostic per entity kind, "
        "and `details.count` is their number.",
    ),
    "DWF_CURVE_APPROXIMATED": DiagnosticCode(
        "warning", "approximated", "DWF import", "Source geometry was approximated."
    ),
    "DWF_DRAWING_WARNING": DiagnosticCode(
        "warning", None, "DWF import", "The DWF parser reported a diagnostic."
    ),
    "DWF_MULTISHEET_FLATTENED": DiagnosticCode(
        "warning",
        "flattened",
        "DWF import",
        "Multiple sheets were flattened into IR modelspace.",
    ),
    "DWF_MULTISHEET_TILED": DiagnosticCode(
        "warning",
        "flattened",
        "DWF import",
        "Multiple sheets were placed on a grid in one IR modelspace with sheet "
        "offsets retained in source metadata.",
    ),
    "DWF_IMAGE_EMBEDDED": DiagnosticCode(
        "info",
        "converted",
        "DWF import",
        "Raster image records became IMAGE entities with PNG or JPEG bytes.",
    ),
    "DWF_IMAGE_DECODE_FAILED": DiagnosticCode(
        "warning",
        "skipped",
        "DWF import",
        "A raster image record could not be decoded to PNG and was skipped.",
    ),
    "DWF_MIXED_SHEET_UNITS": DiagnosticCode(
        "warning",
        None,
        "DWF import",
        "Sheets with different units were preserved without scaling.",
    ),
    "DWF_COLOR_GRADIENT_FLATTENED": DiagnosticCode(
        "warning",
        "flattened",
        "DWF import",
        "Per-vertex colors were preserved only as metadata.",
    ),
    "DWF_GRADIENT_FILL_FLATTENED": DiagnosticCode(
        "warning",
        "flattened",
        "DWF import",
        "DWFx paths filled with a gradient were painted in one colour, the mean "
        "of the gradient over the area; `details.count` is their number and the "
        "gradient is kept in `metadata.dwf.fill_gradient`.",
    ),
    "DWF_UNPAINTED_PATH_IGNORED": DiagnosticCode(
        "info",
        None,
        "DWF import",
        "Paths that paint nothing in the source were not converted.",
    ),
    "MI_PARSER_DIAGNOSTIC": DiagnosticCode(
        "warning", "forwarded", "MI import", "The ezmi2d parser reported a diagnostic."
    ),
    "MI_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error", "skipped", "MI import", "A malformed typed MI entity was skipped."
    ),
    "MI_UNSUPPORTED_ENTITY": DiagnosticCode(
        "warning",
        "skipped",
        "MI import",
        "An MI raw fallback entity without a typed mapping was skipped.",
    ),
    "MI_UNSUPPORTED_ANNOTATION": DiagnosticCode(
        "warning",
        "skipped",
        "MI import",
        "An MI annotation without a lossless IR equivalent was skipped.",
    ),
    "MI_ANNOTATION_FLATTENED": DiagnosticCode(
        "warning",
        "flattened",
        "MI import",
        "An MI annotation was represented by simpler IR geometry.",
    ),
    "MI_CURVE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "MI import",
        "An MI curve or curved hatch boundary was sampled as a polyline.",
    ),
    "MI_SOURCE_SEMANTICS_PRESERVED": DiagnosticCode(
        "warning",
        "preserved_metadata",
        "MI import",
        "Source semantics without an exact operational IR field remain in metadata.",
    ),
    "MI_UNKNOWN_UNITS": DiagnosticCode(
        "warning",
        "preserved_metadata",
        "MI import",
        "The MI drawing unit was not mapped to an IR unit.",
    ),
    "MI_INSTANCE_SKIPPED": DiagnosticCode(
        "error",
        "skipped",
        "MI import",
        "An unresolved, cyclic, or non-affine assembly instance was skipped.",
    ),
    "MI_MULTISHEET_TILED": DiagnosticCode(
        "warning",
        "flattened",
        "MI import",
        "Sheets drawn on top of each other were placed side by side in one IR "
        "modelspace with sheet offsets retained in source metadata.",
    ),
    "SXF_DIMENSION_CONVERSION_FAILED": DiagnosticCode(
        "error", "skipped", "SXF import", "A malformed SXF dimension was skipped."
    ),
    "SXF_PRIMITIVE_CONVERSION_FAILED": DiagnosticCode(
        "error", "skipped", "SXF import", "A malformed SXF primitive was skipped."
    ),
    "SXF_DRAWING_WARNING": DiagnosticCode(
        "warning", None, "SXF import", "The SXF drawing backend reported a warning."
    ),
    "SXF_CURVE_APPROXIMATED": DiagnosticCode(
        "warning", "approximated", "SXF import", "Source geometry was approximated."
    ),
    "SXF_PRIMITIVE_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "SXF import",
        "Unsupported SXF primitives were skipped: one diagnostic per primitive "
        "kind, and `details.count` is their number.",
    ),
    "SXF_P21_SEMANTICS_FLATTENED": DiagnosticCode(
        "warning",
        "flattened",
        "SXF import",
        "P21 semantics were flattened to drawing primitives.",
    ),
    "SXF_PARTIAL_DRAWING_AMBIGUOUS": DiagnosticCode(
        "warning",
        "flattened",
        "SXF import",
        "Entities of a compound figure placed in several partial drawings were "
        "left without a partial drawing.",
    ),
    "SXF_PARTIAL_DRAWING_FLATTENED": DiagnosticCode(
        "info",
        "flattened",
        "SXF import",
        "Partial drawings were flattened to sheet coordinates; their placements "
        "are kept in header.metadata.sxf.partial_drawings.",
    ),
    "DXF_CONSTRAINTS_OMITTED": DiagnosticCode(
        "warning", "skipped", "DXF export", "IR-only constraints were omitted."
    ),
    "DXF_DIMENSION_BLOCK_GENERATED": DiagnosticCode(
        "info",
        "normalized",
        "DXF export",
        "A required DIMENSION geometry block was generated.",
    ),
    "DXF_SYMBOL_NAME_NORMALIZED": DiagnosticCode(
        "warning",
        "normalized",
        "DXF export",
        "Layer, linetype or style names with characters AutoCAD does not allow "
        'in a name (`<>/\\":;?*|,=` and control characters) were written with `_` '
        "in their place.",
    ),
    "DXF_INSERT_TRANSFORM_OMITTED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF export",
        "The shear of an affine INSERT transform was dropped (a DXF INSERT has a "
        "rotation and two scale factors), or a transform that collapses the "
        "block was omitted.",
    ),
    "DXF_UNKNOWN_ENTITY_SKIPPED": DiagnosticCode(
        "warning", "skipped", "DXF export", "An unknown IR entity kind was skipped."
    ),
    "DXF_TEMPORARY_POINT_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "DXF export",
        "A temporary (construction) point was not written: DXF has no points "
        "that are left out of a plot.",
    ),
    "DXF_LINEWEIGHT_NORMALIZED": DiagnosticCode(
        "info",
        "normalized",
        "DXF export",
        "Line weights DXF has no value for were written as the nearest line "
        "weight it has (reported once, with their number).",
    ),
    "DXF_GENERIC_DIMENSION_EXPLODED": DiagnosticCode(
        "info",
        "exploded",
        "DXF export",
        "A GENERIC dimension was expanded to primitives.",
    ),
    "DXF_GENERIC_DIMENSION_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF export",
        "A GENERIC dimension was intentionally omitted.",
    ),
    "DXF_GENERIC_DIMENSION_GEOMETRY_MISSING": DiagnosticCode(
        "warning",
        "skipped",
        "DXF export",
        "A GENERIC dimension had no renderable geometry.",
    ),
    "DXF_GENERIC_DIMENSION_DEFAULTED": DiagnosticCode(
        "warning",
        "normalized",
        "DXF export",
        "Missing GENERIC dimension text placement was defaulted.",
    ),
    "DXF_TABLE_DEFAULTED": DiagnosticCode(
        "info", "normalized", "DXF export", "A required table record was synthesized."
    ),
    "DXF_R12_LWPOLYLINE_EXPLODED": DiagnosticCode(
        "info",
        "exploded",
        "DXF R12 export",
        "LWPOLYLINE was emitted as POLYLINE records.",
    ),
    "DXF_R12_MTEXT_EXPLODED": DiagnosticCode(
        "warning",
        "exploded",
        "DXF R12 export",
        "MTEXT was emitted as one or more TEXT entities.",
    ),
    "DXF_R12_MTEXT_FORMATTING_NORMALIZED": DiagnosticCode(
        "warning",
        "normalized",
        "DXF R12 export",
        "MTEXT formatting codes were removed; the width factor and the height of each line are kept on its TEXT.",
    ),
    "IDW_UNITS_ASSUMED_CM": DiagnosticCode(
        "info",
        "normalized",
        "IDW import",
        "Coordinates were scaled from Inventor internal centimetres to millimetres; "
        "the physical unit is not verified by the parser. Warning when a sheet "
        "does not match a standard paper size.",
    ),
    "IDW_MULTISHEET_TILED": DiagnosticCode(
        "warning",
        "flattened",
        "IDW import",
        "Multiple sheets were placed side by side in one IR modelspace with "
        "sheet offsets retained in source metadata.",
    ),
    "IDW_SHEET_UNAVAILABLE": DiagnosticCode(
        "warning",
        "skipped",
        "IDW import",
        "A sheet without a decodable stored display was skipped.",
    ),
    "IDW_OUT_OF_SHEET_DROPPED": DiagnosticCode(
        "warning",
        "skipped",
        "IDW import",
        "Elements lying entirely outside the sheet were dropped.",
    ),
    "IDW_CURVE_EDGE_ON_LINE": DiagnosticCode(
        "warning",
        "approximated",
        "IDW import",
        "An edge-on projected circle was represented as a line segment.",
    ),
    "IDW_CURVE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "IDW import",
        "A curve whose ellipse parameters could not be recovered was sampled "
        "as a polyline.",
    ),
    "IDW_FILLED_CURVE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "IDW import",
        "A filled arc was represented as a solid HATCH with a sampled loop.",
    ),
    "IDW_TEXT_SYMBOL_MAPPED": DiagnosticCode(
        "info",
        "normalized",
        "IDW import",
        "AIGDT symbol-font glyphs were mapped to Unicode characters.",
    ),
    "IDW_TEXT_MIRROR_IGNORED": DiagnosticCode(
        "warning",
        "preserved_metadata",
        "IDW import",
        "A mirrored text placement was recorded in metadata but not applied.",
    ),
    "IDW_TEXT_MULTILINE_SPLIT": DiagnosticCode(
        "info",
        "exploded",
        "IDW import",
        "A multi-line text item was split into one TEXT entity per line.",
    ),
    "IDW_STYLE_UNRESOLVED": DiagnosticCode(
        "info",
        "preserved_metadata",
        "IDW import",
        "Style attributes the parser could not interpret are listed by reason.",
    ),
    "IDW_ELEMENT_OMITTED": DiagnosticCode(
        "warning",
        "skipped",
        "IDW import",
        "inventor-kit omitted stored elements from the sheet display; the reason "
        "is the source kind. Info for elements hidden by a stored attribute.",
    ),
    "IDW_IMAGE_NOT_IN_IR": DiagnosticCode(
        "warning",
        "skipped",
        "IDW import",
        "Image placements (view caches, logos) have no IR representation; "
        "placements and descriptors remain in source metadata.",
    ),
    "IDW_VIEW_RASTER_ONLY": DiagnosticCode(
        "warning",
        "preserved_metadata",
        "IDW import",
        "Drawing views stored only as raster view caches have no vector geometry.",
    ),
    "IDW_UNSUPPORTED_ELEMENT": DiagnosticCode(
        "warning", "skipped", "IDW import", "An unknown element kind was skipped."
    ),
    "IDW_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error",
        "skipped",
        "IDW import",
        "A malformed IDW element was skipped in lenient mode.",
    ),
    "IDW_DRAWING_WARNING": DiagnosticCode(
        "warning",
        "forwarded",
        "IDW import",
        "An inventor-kit drawing diagnostic was forwarded with its upstream code.",
    ),
    "DXF_R12_ELLIPSE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF R12 export",
        "ELLIPSE was approximated by a polyline.",
    ),
    "DXF_R12_SPLINE_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF R12 export",
        "SPLINE was approximated by a polyline.",
    ),
    "DXF_HATCH_PATTERN_EXPLODED": DiagnosticCode(
        "warning",
        "exploded",
        "DXF R2010 export",
        "A pattern HATCH without the lines of its pattern was emitted as its "
        "boundary polylines.",
    ),
    "DXF_R12_HATCH_EXPLODED": DiagnosticCode(
        "warning",
        "exploded",
        "DXF R12 export",
        "HATCH was emitted as boundary polylines.",
    ),
    "DXF_R12_TRUE_COLOR_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF R12 export",
        "True color was approximated by an ACI color.",
    ),
    "DXF_R12_LINEWEIGHT_OMITTED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF R12 export",
        "Lineweight was omitted from R12 output.",
    ),
    "DXF_R12_LINETYPE_SCALE_OMITTED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF R12 export",
        "A per-entity linetype scale was omitted from R12 output.",
    ),
    "DXF_R12_INSUNITS_OMITTED": DiagnosticCode(
        "warning", "skipped", "DXF R12 export", "INSUNITS was omitted from R12 output."
    ),
    "DXF_R12_CODEPAGE_SELECTED": DiagnosticCode(
        "info",
        "normalized",
        "DXF R12 export",
        "The text was stored in a code page other than ANSI_932, which the characters of the drawing asked for (ANSI_936 for simplified Chinese, for example); `$DWGCODEPAGE` names it.",
    ),
    "DXF_R12_CHARACTERS_REPLACED": DiagnosticCode(
        "warning",
        "approximated",
        "DXF R12 export",
        "Characters the code page of the file cannot store were written as a "
        "similar character (`2` for `²`) or as `?` (`_` in the name of a layer, "
        "block, linetype or text style and in a font file).",
    ),
    "DXF_R12_VIEWPORT_OMITTED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF R12 export",
        "The viewports of a layout were omitted from R12 output.",
    ),
    "DXF_LAYOUT_OMITTED": DiagnosticCode(
        "warning",
        "skipped",
        "DXF export",
        "A paper-space layout other than the written one was omitted.",
    ),
    "PDF_PAGES_TILED": DiagnosticCode(
        "warning",
        "flattened",
        "PDF import",
        "Multiple pages were placed side by side in one IR modelspace with page offsets retained in metadata.",
    ),
    "PDF_PAGE_ROTATED": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "The page /Rotate was applied so coordinates follow the page as displayed.",
    ),
    "PDF_LAYERS_FROM_OCG": DiagnosticCode(
        "info",
        "detected",
        "PDF import",
        "Layers were taken from optional content group names.",
    ),
    "PDF_LAYERS_INFERRED": DiagnosticCode(
        "info",
        "detected",
        "PDF import",
        "The PDF has no layers; entities were sorted into layers by kind, linetype and line width.",
    ),
    "PDF_DASHED_LINES_REBUILT": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "Separate dash strokes on one line were joined into single lines with a dashed linetype.",
    ),
    "PDF_POLYLINE_ARC_REFITTED": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "Evenly turning polyline runs that trace a circle were replaced by arcs or circles.",
    ),
    "PDF_POINT_FROM_TINY_SHAPE": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "Closed shapes smaller than 0.1 mm (plotted point markers) were read as points.",
    ),
    "PDF_FILL_AS_LINE": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "Thin filled rectangles were read as lines with the rectangle width as lineweight.",
    ),
    "PDF_FLAT_FILL_AS_LINE": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "Filled outlines without area (two points) were read as hairlines, the "
        "way a fill without area is painted; `details.count` is their number.",
    ),
    "PDF_HATCH_FLATTENED": DiagnosticCode(
        "warning",
        "approximated",
        "PDF import",
        "Curved boundaries of filled shapes were flattened into polygon hatch loops.",
    ),
    "PDF_TEXT_AS_OUTLINES": DiagnosticCode(
        "warning",
        "flattened",
        "PDF import",
        "Many small filled curve shapes look like text converted to outlines; they stay hatches.",
    ),
    "PDF_CLIP_APPROXIMATED": DiagnosticCode(
        "warning",
        "approximated",
        "PDF import",
        "Entities crossing a non-rectangular clip were kept whole.",
    ),
    "PDF_CLIPPED_OUT": DiagnosticCode(
        "info",
        "skipped",
        "PDF import",
        "Entities entirely outside their clip were dropped.",
    ),
    "PDF_TEXT_INVISIBLE_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "PDF import",
        "Invisible text (render mode 3, typically an OCR layer) was skipped.",
    ),
    "PDF_TEXT_UNMAPPED_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "PDF import",
        "Text characters without a Unicode mapping were skipped.",
    ),
    "PDF_IMAGE_PLACEHOLDER": DiagnosticCode(
        "warning",
        "preserved_metadata",
        "PDF import",
        "A raster image keeps its placement only; pixels were not embedded.",
    ),
    "PDF_IMAGE_TOO_LARGE": DiagnosticCode(
        "warning",
        "preserved_metadata",
        "PDF import",
        "A raster image exceeded the embedding pixel limit and keeps its placement only.",
    ),
    "PDF_IMAGE_EMBED_FAILED": DiagnosticCode(
        "warning",
        "preserved_metadata",
        "PDF import",
        "A raster image could not be decoded and keeps its placement only.",
    ),
    "PDF_UNSUPPORTED_OBJECT": DiagnosticCode(
        "warning",
        "skipped",
        "PDF import",
        "An unsupported page object, such as a shading, was skipped.",
    ),
    "PDF_FORM_DEPTH_EXCEEDED": DiagnosticCode(
        "warning",
        "skipped",
        "PDF import",
        "A form XObject nested deeper than the supported depth was skipped.",
    ),
    "PDF_ANNOTATIONS_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "PDF import",
        "Annotations were skipped; only page content is read.",
    ),
    "PDF_DUPLICATE_REMOVED": DiagnosticCode(
        "info",
        "skipped",
        "PDF import",
        "Exact duplicate lines, arcs or circles were removed.",
    ),
    "PDF_SCALE_ESTIMATED": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "The plot scale recovered from dimension texts was applied; coordinates are model millimetres.",
    ),
    "PDF_SCALE_FROM_TITLE_BLOCK": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "The plot scale stated in the title block was applied; coordinates are model millimetres.",
    ),
    "PDF_SCALE_APPLIED": DiagnosticCode(
        "info",
        "normalized",
        "PDF import",
        "The requested plot scale was applied; coordinates are model millimetres.",
    ),
    "PDF_SCALE_UNKNOWN": DiagnosticCode(
        "info",
        None,
        "PDF import",
        "Too few dimension texts agreed on a plot scale; coordinates stay paper millimetres.",
    ),
    "PDF_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error",
        "skipped",
        "PDF import",
        "A PDF page object that could not be converted was skipped.",
    ),
    "EDRW_UNITS_FROM_PROFILE": DiagnosticCode(
        "info",
        "normalized",
        "EDRW import",
        "The stored unit came from edrawings-kit's drawing-plane profile (the root `length` option and the header unit words); the sheet was composed in millimetres (`details.stored_unit`, `details.mm_per_unit`).",
    ),
    "EDRW_UNITS_FROM_SHEET": DiagnosticCode(
        "info",
        "normalized",
        "EDRW import",
        "The writer stored a sheet size (`fit width` / `fit height`), which eDrawings writers give in metres; coordinates were read as metres.",
    ),
    "EDRW_UNITS_ASSUMED": DiagnosticCode(
        "warning",
        "assumed",
        "EDRW import",
        "Neither the plane profile nor a sheet size declares the stored unit; the unit (metres, inches or millimetres) whose scaled extent best fills a standard paper was assumed (`details.stored_unit`).",
    ),
    "EDRW_SHEET_DETECTED": DiagnosticCode(
        "info",
        "detected",
        "EDRW import",
        "The paper of the main sheet was taken from the writer's sheet size (orientation and origin from the drawn frame) or fitted as the smallest standard paper around the geometry; it is `header.metadata.edrw.sheet` (`details.source`).",
    ),
    "EDRW_SHEETS_AS_LAYOUTS": DiagnosticCode(
        "info",
        "preserved",
        "EDRW import",
        "The drawing has several sheets; the first drawing sheet is the model space and the others are kept as `layouts` with their own paper (`details.sheets`).",
    ),
    "EDRW_MODEL_SHEET_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "EDRW import",
        "The writer's `Model` sheet (the DXF model space the DXF/DWG Reader keeps beside the layouts) was not drawn because the file has layout sheets.",
    ),
    "EDRW_VIEW_PLACED": DiagnosticCode(
        "info",
        "normalized",
        "EDRW import",
        "Drawing views were placed on the sheet by their stored modelling matrices (scale and offset of the `2dmodel` segment); `details.views` lists them.",
    ),
    "EDRW_SCALE_APPLIED": DiagnosticCode(
        "info",
        "normalized",
        "EDRW import",
        "The sheet was divided by the dominant view scale so the drawing is at real size; the denominator is `header.metadata.edrw.paper_scale`.",
    ),
    "EDRW_MIXED_SCALES": DiagnosticCode(
        "warning",
        "approximated",
        "EDRW import",
        "Views drawn at a scale other than the dominant one keep their place on the sheet but are not at real size; `details.scales` lists the other scales.",
    ),
    "EDRW_VIEW_3D_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "EDRW import",
        "Elements of the projected 3D models (`3dmodel` subtrees of the views) are not part of the 2D sheet and were not drawn; `details.count` counts them.",
    ),
    "EDRW_VIEW_NOT_PROJECTED": DiagnosticCode(
        "warning",
        "skipped",
        "EDRW import",
        "Views that store only the 3D model they show (eDrawings projects it when it opens the file) and no 2D line work have no outlines in the drawing; `details.views` counts them out of `details.total_views`.",
    ),
    "EDRW_HIDDEN_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "EDRW import",
        "Elements hidden in eDrawings (visibility off inside the sheet: hole markers, view names, reference paths) were not drawn; `details.count` counts them.",
    ),
    "EDRW_DIMENSION_AS_LINES": DiagnosticCode(
        "info",
        "flattened",
        "EDRW import",
        "Dimensions and annotations are the lines, arrowheads and text eDrawings saved; the drawing has no editable `DIMENSION` entities.",
    ),
    "EDRW_TEXT_AS_GEOMETRY": DiagnosticCode(
        "info",
        "preserved",
        "EDRW import",
        "Text the writer stroked into line work (`textasgeom` segments, the DXF/DWG Reader's default) stays `LWPOLYLINE`s; it is not searchable text. `details.count` counts the strokes.",
    ),
    "EDRW_TEXT_HEIGHT_ASSUMED": DiagnosticCode(
        "info",
        "assumed",
        "EDRW import",
        "Texts without a stored font size, or with a size in an unsupported unit, are drawn 2.5 mm high on paper.",
    ),
    "EDRW_TEXT_ANCHOR_ASSUMED": DiagnosticCode(
        "info",
        "approximated",
        "EDRW import",
        "Text anchors were read with the convention eDrawings' writers use (`center_right` = the text lies to the right of the point, on its baseline), checked against the source DXF of the DXF/DWG Reader; the stored anchor is `metadata.edrw.anchor`.",
    ),
    "EDRW_POLYGON_AS_HATCH": DiagnosticCode(
        "info",
        "normalized",
        "EDRW import",
        "Polygons whose faces are shown (`filled` segments: arrowheads, filled glyphs) are solid `HATCH`es; outlined polygons are closed `LWPOLYLINE`s. `details.count` counts the hatches.",
    ),
    "EDRW_LINE_WIDTH_ASSUMED": DiagnosticCode(
        "info",
        "assumed",
        "EDRW import",
        "Relative line weights above the default were mapped to millimetre widths (2 = 0.5 mm, …, capped at 1 mm).",
    ),
    "EDRW_ELEMENT_UNSUPPORTED": DiagnosticCode(
        "info",
        "skipped",
        "EDRW import",
        "Elements of kinds the importer does not draw (images, meshes, splines) were skipped; `details.kinds` lists them.",
    ),
    "EDRW_ENTITY_INVALID": DiagnosticCode(
        "warning",
        "skipped",
        "EDRW import",
        "An element with invalid or non-finite geometry (a circle through collinear points, a line without two points) was skipped.",
    ),
    "EDRW_NO_GEOMETRY": DiagnosticCode(
        "error",
        "skipped",
        "EDRW import",
        "No 2D sheet geometry could be read (an old eDrawings stream edrawings-kit does not decode, or a file without sheets); the document is empty.",
    ),
    "TFAS_3D_GEOMETRY_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "Tfas import",
        "Vertex lists of the 3D model of pipes, ducts and parts are not part of the 2D drawing and are left out.",
    ),
    "TFAS_ATTRIBUTES_DEFAULTED": DiagnosticCode(
        "info",
        "assumed",
        "Tfas import",
        "Shapes carry no colour or no line type of their own and their Tfas layer names none either; Tfas chooses these as it draws. They take the default colour and a continuous line. `details` has the counts.",
    ),
    "TFAS_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error",
        "skipped",
        "Tfas import",
        "A shape could not be converted (non-strict mode); it was skipped.",
    ),
    "TFAS_HIDDEN_LAYERS": DiagnosticCode(
        "info",
        "normalized",
        "Tfas import",
        "Shapes on Tfas layers that were not displayed when the drawing was saved are on hidden layers named `sheet / layer`. `details.layers` lists them.",
    ),
    "TFAS_HIDDEN_SHAPES_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "Tfas import",
        "Shapes whose outline is stored as not drawn (construction geometry, other representations of a part, joined ends of pipes and ducts) are left out, as Tfas does not draw them.",
    ),
    "TFAS_LAYOUT_SHEETS_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "Tfas import",
        "Sheets of print layouts, which show the model through windows, are left out; only the model layout is converted. `details.sheets` lists their names.",
    ),
    "TFAS_LINETYPE_PATTERN_UNKNOWN": DiagnosticCode(
        "info",
        "approximated",
        "Tfas import",
        "Line types whose dash pattern is not known are drawn as continuous lines. `details.linetypes` has the number of shapes by line type.",
    ),
    "VWX_PARTIAL_READ": DiagnosticCode(
        "warning",
        None,
        "Vectorworks import",
        "Some or all selected VWX content could not be reproduced. The status and skipped model and paper object counts are in `details`.",
    ),
    "VWX_READER_DIAGNOSTIC": DiagnosticCode(
        "warning",
        None,
        "Vectorworks import",
        "A VWX object or table needs attention. See the action, original `details.reader_code`, source ID and path when available.",
    ),
    "VWX_HIDDEN_LAYERS_KEPT": DiagnosticCode(
        "info",
        "preserved_metadata",
        "Vectorworks import",
        "Design layers that are hidden in the saved file were imported. `tables.layers[*].metadata.vwx.visibility` has the saved state; a hidden layer is switched off unless a sheet viewport shows it. `details.layers` is their number and `details.shown_by_viewports` the number left on for a viewport.",
    ),
    "VWX_SHEET_ONLY_GEOMETRY": DiagnosticCode(
        "info",
        "preserved_metadata",
        "Vectorworks import",
        "Geometry that only sheet viewports show (a class that is hidden in the drawing and shown by a viewport) is on layers marked `metadata.vwx.sheet_only`. `details.entities` and `details.layers` count them.",
    ),
    "VWX_HIDDEN_CLASS_OBJECTS_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "Vectorworks import",
        "Objects of classes that are hidden in the saved file were left out. `details.count` is their number.",
    ),
    "VWX_NON_PLAN_OBJECTS_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "Vectorworks import",
        "Objects without saved Top/Plan graphics (3D only) were left out. `details.count` is their number.",
    ),
    "VWX_SHEET_ORIGIN_MOVED": DiagnosticCode(
        "info",
        "normalized",
        "Vectorworks import",
        "Sheets were moved so that the printable area starts at the origin. `layouts[*].metadata.vwx.paper_origin_mm` is the sheet point that became the origin; `details.layouts` is the number of sheets moved.",
    ),
    "VWX_CLASS_LAYERS": DiagnosticCode(
        "info",
        "normalized",
        "Vectorworks import",
        "With `layers=\"classes\"` the layers are the classes of the drawing. Design layers that are hidden in the saved file and sheet layers were not imported; `details` has the number of classes, hidden design layers and sheet layers.",
    ),
    "TFAS_PARTIAL_READ": DiagnosticCode(
        "warning",
        "skipped",
        "Tfas import",
        "`eztfas` could not read every part of the drawing: whole sheets, or shapes of kinds it does not read. They are left out; `details` has the counts.",
    ),
    "TFAS_POINTS_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "Tfas import",
        "Points, which mark reference positions of figures such as dimensions, are left out.",
    ),
    "TFAS_SHEETS_AS_LAYERS": DiagnosticCode(
        "info",
        "normalized",
        "Tfas import",
        "The sheets of the model layout became layers named after the sheets; a sheet that was not displayed when the drawing was saved is a hidden layer. The drawing scale and the paper are in `header.metadata.tfas`.",
    ),
    "TFAS_SHEET_LAYOUT_UNKNOWN": DiagnosticCode(
        "warning",
        "assumed",
        "Tfas import",
        "The layout a sheet belongs to could not be read; the sheet was taken as a sheet of the model layout.",
    ),
    "TFAS_STYLES_UNAVAILABLE": DiagnosticCode(
        "warning",
        "assumed",
        "Tfas import",
        "The installed `eztfas` does not report colours, line types, line widths and the state of Tfas layers (0.1.0a3 or later does); every shape takes the default colour and a continuous line, and shapes of hidden Tfas layers are drawn.",
    ),
    "TFAS_TEXT_ANCHOR_UNKNOWN": DiagnosticCode(
        "info",
        "assumed",
        "Tfas import",
        "A text has an alignment that is not identified; its insertion point was taken as the lower left corner. `details.codes` has the stored codes.",
    ),
    "TFAS_TEXT_VERTICAL_IGNORED": DiagnosticCode(
        "info",
        "normalized",
        "Tfas import",
        "A text in a font for vertical writing is laid out horizontally.",
    ),
    "NCZ_ALL_LAYERS_HIDDEN": DiagnosticCode(
        "warning",
        "assumed",
        "NCZ import",
        "Every layer that carries geometry is stored as not displayed, so nothing would be drawn; all layers are shown.",
    ),
    "NCZ_COLOR_UNMAPPED": DiagnosticCode(
        "info",
        "assumed",
        "NCZ import",
        "Entities have a colour index whose colour is not known; they take the colour of their layer. `details.indices` has the number of entities by index.",
    ),
    "NCZ_DEFINITIONS_NOT_PLACED": DiagnosticCode(
        "info",
        "skipped",
        "NCZ import",
        "Named definitions that the model space does not place are left out.",
    ),
    "NCZ_DEGENERATE_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "NCZ import",
        "Entities without an extent (a radius or a size of zero, an empty text, a path of one point) are left out. `details.kinds` has the number by kind.",
    ),
    "NCZ_ELEVATION_DROPPED": DiagnosticCode(
        "warning",
        "projected",
        "NCZ import",
        "Entities have elevations; the drawing is projected to the XY plane and the elevations are left out. With entity provenance the elevation of a point is in `metadata.ncz.elevation`.",
    ),
    "NCZ_ENTITY_CONVERSION_FAILED": DiagnosticCode(
        "error",
        "skipped",
        "NCZ import",
        "An entity could not be converted (non-strict mode); it was skipped. Past twenty entities, one more diagnostic carries the total in `details.count`.",
    ),
    "NCZ_FILL_NOT_DRAWN": DiagnosticCode(
        "info",
        "approximated",
        "NCZ import",
        "Closed paths carry a mark that Netcad may paint them. What decides the painting is not known; only the outlines are drawn.",
    ),
    "NCZ_GEOGRAPHIC_COORDINATES": DiagnosticCode(
        "warning",
        "assumed",
        "NCZ import",
        "The coordinates are longitudes and latitudes in degrees; they are kept as they are and `header.units` is `unitless`.",
    ),
    "NCZ_HIDDEN_LAYERS": DiagnosticCode(
        "info",
        "normalized",
        "NCZ import",
        "Layers that were not displayed when the drawing was saved are hidden layers. `details.layers` lists them.",
    ),
    "NCZ_INSERT_UNRESOLVED": DiagnosticCode(
        "warning",
        "skipped",
        "NCZ import",
        "An insert is left out: its definition is missing, is not the only one of its name, places itself, or has a scale of zero.",
    ),
    "NCZ_LABELS_NOT_DRAWN": DiagnosticCode(
        "info",
        "skipped",
        "NCZ import",
        "Labels of open paths, rectangles and map sheets, and names of points and areas inside definitions, are not drawn. With entity provenance they are in `metadata.ncz.label`.",
    ),
    "NCZ_LAYER_STATE_UNKNOWN": DiagnosticCode(
        "info",
        "assumed",
        "NCZ import",
        "The drawing was saved by a Netcad before version 8, or names none. Whether a layer was displayed is not read for it, and every layer is shown.",
    ),
    "NCZ_LINE_STYLE_APPROXIMATED": DiagnosticCode(
        "info",
        "approximated",
        "NCZ import",
        "Entities use line styles without a simple dash pattern; they are drawn as continuous lines. `details.styles` has the number of entities by style.",
    ),
    "NCZ_NAMES_DRAWN": DiagnosticCode(
        "info",
        "converted",
        "NCZ import",
        "Names of points and of closed polygons (point numbers, parcel numbers) became `TEXT` entities where Netcad writes them: centred above the point, and centred in the polygon on the horizontal line through the middle of its height. Of a name in the form block/parcel the parcel is written. A name that is a text of the drawing already is not written again. The size Netcad used is not read from the file; the texts are 1.5 drawing units high, less in a small drawing.",
    ),
    "NCZ_READER_NOTES": DiagnosticCode(
        "info",
        "normalized",
        "NCZ import",
        "`ezncz` noted irregularities of the file while reading it, such as a count in the header that differs from the records. `details.codes` has the number by kind.",
    ),
    "NCZ_SMART_OBJECTS_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "NCZ import",
        "Smart objects (plan notes, legends, scale bars) are left out. `details.owners` has the number by kind.",
    ),
    "NCZ_SYMBOL_PROXY": DiagnosticCode(
        "warning",
        "approximated",
        "NCZ import",
        "Symbols refer to symbol libraries outside the file; each is drawn as a circle with a cross at its position, size and rotation.",
    ),
    "NCZ_TABLE_ENTRIES_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "NCZ import",
        "Cells and rules of graphical tables that have no position in the drawing are left out.",
    ),
    "NCZ_UNITS_ASSUMED": DiagnosticCode(
        "info",
        "assumed",
        "NCZ import",
        "The file names no unit; the coordinates are taken as metres, X being the easting and Y the northing.",
    ),
    "NCZ_UNKNOWN_RECORDS_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "NCZ import",
        "Records of kinds that `ezncz` does not read are left out (non-strict mode).",
    ),
    "KOSDIC_ASSUMED_RADIANS": DiagnosticCode(
        "info",
        "assumed",
        "KOSDIC import",
        "Models name no angle unit that is supported; their angles are read as radians.",
    ),
    "KOSDIC_CLIP_APPROXIMATION": DiagnosticCode(
        "info",
        "approximated",
        "KOSDIC import",
        "Curves or fills are cut at the boundary of a view by sampling. `details.reasons` has the number by kind.",
    ),
    "KOSDIC_CYCLIC_REFERENCE": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "Placements, curves or texts refer to themselves and are left out.",
    ),
    "KOSDIC_DASHED_STROKE": DiagnosticCode(
        "info",
        "approximated",
        "KOSDIC import",
        "Strokes with a width have a dash pattern that is invalid or too dense; they are not outlined and stay without their width.",
    ),
    "KOSDIC_DEGENERATE_PAPER_SIZE": DiagnosticCode(
        "info",
        "assumed",
        "KOSDIC import",
        "Views share a camera box without a positive size; their geometry is kept without cutting it to the box.",
    ),
    "KOSDIC_DEGENERATE_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "KOSDIC import",
        "Items without an extent (a line of no length, an empty text, a fill without an area) are left out. `details.reasons` has the number by kind.",
    ),
    "KOSDIC_EMPTY_DRAWING": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "The sheet, or the file without a sheet, holds nothing that can be drawn.",
    ),
    "KOSDIC_EXPORT_APPROXIMATION": DiagnosticCode(
        "info",
        "approximated",
        "KOSDIC import",
        "Items are written in a form that IR entities can hold, such as a sampled boundary of a fill or a text without its mirroring. `details.reasons` has the number by kind.",
    ),
    "KOSDIC_EXPORT_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "Items that IR entities cannot hold are left out, such as a text of several lines, a fill with an open boundary or a hatch whose pattern is outside the file. `details.reasons` has the number by kind.",
    ),
    "KOSDIC_FLATTENED_BLOCKS": DiagnosticCode(
        "info",
        "flattened",
        "KOSDIC import",
        "A file without a sheet has a placement with shear, which an `INSERT` cannot express; the symbols are resolved into their members.",
    ),
    "KOSDIC_HIDDEN_ITEMS_SKIPPED": DiagnosticCode(
        "info",
        "skipped",
        "KOSDIC import",
        "Items that the file marks as not displayed are left out.",
    ),
    "KOSDIC_INFERRED_CLOSING_EDGE": DiagnosticCode(
        "info",
        "normalized",
        "KOSDIC import",
        "Composite curves written by KOSCAD 1.1 repeat their first reference at the end; the closing edge is recovered from it.",
    ),
    "KOSDIC_INVALID_CLIP": DiagnosticCode(
        "warning",
        "assumed",
        "KOSDIC import",
        "The clipping boundary of a view is missing, open or degenerate; the rectangular window of the view is used.",
    ),
    "KOSDIC_INVALID_GEOMETRY": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "Items with invalid geometry are left out. `details.reasons` has the number by kind.",
    ),
    "KOSDIC_INVALID_HATCH": DiagnosticCode(
        "warning",
        "approximated",
        "KOSDIC import",
        "Hatches have an incomplete pattern; only their boundaries are kept.",
    ),
    "KOSDIC_INVALID_SHEET_SIZE": DiagnosticCode(
        "info",
        "assumed",
        "KOSDIC import",
        "The sheet has a negative extent; its paper origin is ignored.",
    ),
    "KOSDIC_INVALID_STRING_ESCAPE": DiagnosticCode(
        "warning",
        "preserved",
        "KOSDIC import",
        "Strings hold a STEP escape that is not valid; they are kept as written.",
    ),
    "KOSDIC_JOINED_SPLINE_FILL": DiagnosticCode(
        "info",
        "approximated",
        "KOSDIC import",
        "Fills have gaps between splines of less than a millionth of their size; the gaps are closed.",
    ),
    "KOSDIC_MISSING_HEADER": DiagnosticCode(
        "info",
        "assumed",
        "KOSDIC import",
        "Header records that KOSDIC files carry are missing; the file is read without them.",
    ),
    "KOSDIC_MISSING_SHEET": DiagnosticCode(
        "warning",
        "assumed",
        "KOSDIC import",
        "The file has no drawing sheet; the models that nothing places are read in model coordinates, with their symbols as blocks.",
    ),
    "KOSDIC_MISSING_SHEET_FRAME": DiagnosticCode(
        "info",
        "assumed",
        "KOSDIC import",
        "The sheet has no size or no axis; its own coordinate system is used.",
    ),
    "KOSDIC_MISSING_VERSION": DiagnosticCode(
        "info",
        "assumed",
        "KOSDIC import",
        "The file does not name its KOSDIC version; it is read by the rules of versions 1.1 and 1.2.",
    ),
    "KOSDIC_MODEL_COORDINATES": DiagnosticCode(
        "info",
        "normalized",
        "KOSDIC import",
        "The sheet shows one view at scale 1 without rotation; the document is in the coordinates of the model. `details.offset` is where the origin of the model lies on the sheet.",
    ),
    "KOSDIC_OPEN_FILL": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "Fills have boundaries that do not join; no closing edge is added, and `KOSDIC_EXPORT_SKIPPED` counts them among the items left out.",
    ),
    "KOSDIC_OTHER_SHEETS_SKIPPED": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "The file holds more than one drawing sheet; one is read and the others are left out. `details.sheet_ids` lists the sheets and `details.sheet_id` the one that was read.",
    ),
    "KOSDIC_PARTIAL_STROKE_CLIP": DiagnosticCode(
        "info",
        "approximated",
        "KOSDIC import",
        "Strokes with a width cross the boundary of a view in a way that their outline cannot follow; only the centre line is cut there.",
    ),
    "KOSDIC_PARTIAL_TEXT_CLIP": DiagnosticCode(
        "info",
        "approximated",
        "KOSDIC import",
        "Texts cross the boundary of their view; the whole text is kept.",
    ),
    "KOSDIC_READER_NOTES": DiagnosticCode(
        "info",
        "normalized",
        "KOSDIC import",
        "`ezkosdic` noted something about the file or the drawing that has no diagnostic of its own. `details.codes` has the number by kind.",
    ),
    "KOSDIC_RENAMED_LAYER": DiagnosticCode(
        "info",
        "renamed",
        "KOSDIC import",
        "Layers have a name that an IR table cannot hold, or that is used twice; they are renamed.",
    ),
    "KOSDIC_SAMPLED_CLIP": DiagnosticCode(
        "info",
        "approximated",
        "KOSDIC import",
        "The curved boundary of a view is sampled.",
    ),
    "KOSDIC_SHEET_COORDINATES": DiagnosticCode(
        "info",
        "assumed",
        "KOSDIC import",
        "The document is in the coordinates of the sheet, measured from its lower left corner in the unit of the sheet, because the sheet has several views, a view that is not at scale 1 (severity `warning`: lengths are those on the sheet) or a view that is rotated. `details.reason` is `views`, `scale` or `placement`; `details.view_scales` has the scales.",
    ),
    "KOSDIC_STROKE_WIDTH_DROPPED": DiagnosticCode(
        "warning",
        "approximated",
        "KOSDIC import",
        "Strokes with a width are drawn as lines without it: in a file without a sheet, or where the stroke has a dash pattern that cannot be outlined. With entity provenance the widths are in `source.metadata.segment_widths`.",
    ),
    "KOSDIC_TRAILER_MISMATCH": DiagnosticCode(
        "info",
        "normalized",
        "KOSDIC import",
        "The management data stored after the cabinet differ from the header of the STEP file inside; the header is used.",
    ),
    "KOSDIC_TRIMMED_HATCH": DiagnosticCode(
        "info",
        "normalized",
        "KOSDIC import",
        "Boundaries of hatches are trimmed to one closed loop where their curves meet.",
    ),
    "KOSDIC_UNDECODABLE_STRING": DiagnosticCode(
        "warning",
        "preserved",
        "KOSDIC import",
        "Strings hold bytes that are neither UTF-8 nor CP949; the bytes are kept.",
    ),
    "KOSDIC_UNKNOWN_LENGTH_UNIT": DiagnosticCode(
        "warning",
        "assumed",
        "KOSDIC import",
        "Models name no length unit that is supported; their coordinates are kept without scaling.",
    ),
    "KOSDIC_UNKNOWN_PAPER_TRANSFORM": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "Views have no usable camera or placement and cannot be placed on the sheet.",
    ),
    "KOSDIC_UNPRESENTED_CURVE": DiagnosticCode(
        "info",
        "skipped",
        "KOSDIC import",
        "Curves are listed in a shape set without an item that presents them; they are not drawn.",
    ),
    "KOSDIC_UNRESOLVED_REFERENCE": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "References point to instances that the file does not define (non-strict mode); what depends on them may be missing.",
    ),
    "KOSDIC_UNSUPPORTED_ITEM": DiagnosticCode(
        "warning",
        "skipped",
        "KOSDIC import",
        "Items of a kind that `ezkosdic` does not read are left out. `details.reasons` has the number by kind.",
    ),
    "KOSDIC_UNVERIFIED_VERSION": DiagnosticCode(
        "warning",
        "assumed",
        "KOSDIC import",
        "The file names a KOSDIC version that the reader has not been checked against (`details.version`); it is read by the rules of versions 1.1 and 1.2.",
    ),
    "KOSDIC_VIEW_CLIPPED": DiagnosticCode(
        "info",
        "normalized",
        "KOSDIC import",
        "Items that cross the boundary of a view are cut there (`details.clipped`) and items outside their view are left out (`details.outside`), as on the plotted sheet.",
    ),
    "KOSDIC_WIDE_STROKES_OUTLINED": DiagnosticCode(
        "info",
        "approximated",
        "KOSDIC import",
        "Strokes with a width are written as solid fills of their outlines, one for each edge, because an IR polyline has no width. `details.count` is the number of strokes and `details.fills` the number of fills.",
    ),
}

ALL_CODES: tuple[str, ...] = tuple(sorted(DIAGNOSTIC_CODES))

_NOT_IN_A_KIND_NAME = re.compile(r"[^A-Z0-9_]")


def source_kind_name(name: object) -> str:
    """The name a file gives a kind of entity, as a ``source_kind``.

    A drawing names the kinds of the entities its applications add (the record
    name of a DXF file, the class of a DWG object). The name comes from the
    file: it is kept in upper case, a character that is no letter ``A``-``Z``,
    digit or ``_`` becomes ``_``, and it ends after 48 characters, so that it
    can be stored and shown as an identifier.
    """
    return _NOT_IN_A_KIND_NAME.sub("_", str(name).strip().upper())[:48] or "UNKNOWN"


def diagnostic_code_details(code: str) -> dict[str, Any]:
    """Return JSON-friendly catalog metadata for *code*."""
    definition = DIAGNOSTIC_CODES[code]
    return {
        "code": code,
        "severity": definition.severity,
        "action": definition.action,
        "adapter": definition.adapter,
        "condition": definition.condition,
    }
