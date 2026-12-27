# API Guide

## High-level import API

Use `cad2d_ir.api` for file imports and diagnostic-aware DXF export.

### `convert_file_to_ir(path, *, source_format="auto", ir_version="0.2.0", validate=True, strict=True, curve_segments=96, encoding="auto")`

Dispatches to the DXF, DWG, DGN, DRA-CAD, DWF/DWFx, EXB, IDW, JWW, JWS, JWK, KOSDIC, MI/BI, NCZ, PDF, SXF, Tfas, or VWX adapter and returns
`ImportResult`:

- `document`: imported IR document
- `diagnostics`: structured `ImportDiagnostic` records
- `statistics`: source, conversion, approximation, and skip facts
- `warnings`: compatibility property containing warning/error messages

For DXF files, `encoding="auto"` checks a BOM, then `$DWGCODEPAGE`
(ANSI_932, ANSI_936, ANSI_949, ANSI_950, ANSI_874 and ANSI_1250 to ANSI_1258),
then tries UTF-8, and finally falls back to CP932. A declared codepage is
ignored in favour of UTF-8 when the non-ASCII bytes are valid UTF-8 and either
`$ACADVER` is AC1021 (AutoCAD 2007) or later, where DXF text is UTF-8 by
definition, or the declared codepage cannot decode them. The chosen encoding is available
in the `DXF_ENCODING_DETECTED.details` mapping, in
`result.statistics["encoding"]`, and in
`document["source"]["metadata"]["encoding"]`. Decode replacement is reported
as `DXF_DECODE_REPLACED` with replacement-character and affected-line counts.

When LINE/POINT coordinates unambiguously describe an axis-aligned XZ or YZ
drawing and the file contains only supported LINE/POINT/CIRCLE/ARC geometry,
the DXF importer projects that plane to IR XY. CIRCLE/ARC OCS coordinates and
arc direction are transformed consistently, and
`DXF_NON_XY_PLANE_PROJECTED` records the projection.

`strict=False` skips malformed source records with an error diagnostic.
`curve_segments` must be in `[8, 4096]`.

Format-specific helpers are also public:

- `convert_dxf_file_to_ir(path, *, encoding="auto", ...)`
- `convert_dwg_file_to_ir(path, ...)`
- `convert_dgn_file_to_ir(path, *, encoding="auto", ...)`
- `convert_dwf_file_to_ir(path, ...)`
- `convert_dracad_file_to_ir(path, *, entity_provenance=True, limits=None, read_limits=None, source_name=None, ...)` (DRA-CAD MPZ / MPS / MPX / MPUW, `ezdracad`)
- `convert_exb_file_to_ir(path, *, entity_provenance=True, parse_options=None, ...)` (CAXA EXB, `ezexb`)
- `convert_idw_file_to_ir(path, *, entity_provenance=True, ...)`
- `convert_jww_file_to_ir(path, ...)`
- `convert_jws_file_to_ir(path, ...)` (Jw_cad registered symbol)
- `convert_jwk_file_to_ir(path, ..., text_sizing="stored_baseline")` (DOS Jw_cad registered symbol)
- `convert_mi_file_to_ir(path, *, encoding="auto", ...)`
- `convert_pdf_file_to_ir(path, *, pages=None, scale="auto", embed_images=False, rebuild_dashes=True, infer_layers=True, ...)`
- `convert_sxf_file_to_ir(path, ...)`
- `convert_tfas_file_to_ir(path, *, entity_provenance=True, limits=None, source_name=None, ...)` (CADWe'll Tfas TFS / TFX / TFT, `eztfas`)
- `convert_ncz_file_to_ir(path, *, entity_provenance=True, limits=None, source_name=None, ...)` (Netcad NCZ, `ezncz`)
- `convert_kosdic_file_to_ir(path, *, entity_provenance=True, sheet_id=None, source_name=None, ...)` (KOSDIC `.kos` / `.stp`, `ezkosdic`)
- `convert_vwx_file_to_ir(path, *, entity_provenance=True, layers="design_layers", ...)` (Vectorworks `.vwx`, `ezvwx`)
- `convert_dxf_text_to_ir(dxf_text, ...)`

PDF import reads page objects through PDFium (`cad2d-ir[pdf]`). `pages` selects
1-based pages (default: all, tiled along +X); `scale="auto"` recovers the plot
scale from the dimension texts and scales the drawing to model millimetres when
enough of them agree (`PDF_SCALE_ESTIMATED`) or else takes the scale the title
block states (`PDF_SCALE_FROM_TITLE_BLOCK`), `"none"` keeps paper millimetres and
a number applies that many model millimetres per paper millimetre;
`embed_images=True` stores raster images as PNG data; `rebuild_dashes` joins the
separate strokes of dashed lines and `infer_layers` sorts a PDF without layers
into layers by kind, linetype and line width (both on by default). `cad2d_ir.importers.pdf.
pdf_document_to_ir` accepts an already open `pypdfium2.PdfDocument` (for example
built from bytes). The scale recovery itself is public as `cad2d_ir.paper_scale`.

EXB import reads CAXA CAD (电子图板) drawings through `ezexb` (`cad2d-ir[exb]`)
in partial mode with raised resource budgets; `parse_options` takes an
`ezexb.ParseOptions`. Coordinates are millimetres at real size and the drawing
scale and the paper measured from the frame block are in `header.metadata.exb`
(see "EXB adapter" in docs/IMPORTERS.md).

DRA-CAD import reads MPZ, MPS, MPX and MPUW drawings through `ezdracad`
(`cad2d-ir[dracad]`) with raised resource budgets; `limits` takes an
`ezdracad.ParseLimits` and `read_limits` an
`ezdracad.best_effort.BestEffortLimits`. Coordinates are millimetres at real
size, the drawing scale and the sheet are in `header.metadata.dracad`, and
dimensions, leaders and hatches are converted from the geometry DRA-CAD saved
for them. Text fields print what the drawing says; `source_name` is the file
name they print when `path` is a copy under another name. Sheets of the
drawing are `layouts` (see "DRA-CAD adapter" in docs/IMPORTERS.md).

Tfas import reads TFS and TFX drawings and TFT templates through `eztfas`
(`cad2d-ir[tfas]`) with raised resource budgets; `limits` takes an
`eztfas.ParseLimits`. The sheets of the model layout become layers, hidden
where the sheet was not displayed when the drawing was saved, and sheets of
print layouts are left out. Coordinates are the stored drawing coordinates in
millimetres; the drawing scale and the paper are in `header.metadata.tfas`
(see "Tfas adapter" in docs/IMPORTERS.md).

NCZ import reads Netcad drawings through `ezncz` (`cad2d-ir[ncz]`); `limits`
takes an `ezncz.ParseLimits`. The model space is converted in the stored map
coordinates, taken as metres, without elevations. A layer that was not
displayed when the drawing was saved is a hidden layer. The names of points
and of closed polygons become texts. Symbols of external libraries become
inserts of a generic block and smart objects are left out (see "Netcad NCZ
adapter" in docs/IMPORTERS.md).

KOSDIC import reads the drawing exchange files of the Korean construction
CALS through `ezkosdic` (`cad2d-ir[kosdic]`): a `.kos` cabinet by its suffix,
and the plain `.stp` form with `source_format="kosdic"`. The first drawing
sheet is converted as it is plotted, with symbols resolved into their members
and strokes with a width as solid fills of their outlines; `sheet_id` selects
another sheet. A sheet with one upright view at scale 1 is in the coordinates
of the model, any other sheet in those of the sheet (see "KOSDIC adapter" in
docs/IMPORTERS.md).

Vectorworks import reads `.vwx` drawings through `ezvwx` (`cad2d-ir[vwx]`):
the saved Top/Plan graphics of every design layer as model space, in
millimetres, and every sheet layer as a layout with its viewports. A design
layer that is hidden in the saved file is switched off unless a sheet viewport
shows it, and `tables.layers[*].metadata.vwx.visibility` has the saved state.
3D views are not regenerated (see "Vectorworks adapter" in docs/IMPORTERS.md).

`DxfToIrResult` contains `document`, `diagnostics`,
`warnings`, and an `encoding` convenience property for file input.

DGN V7 does not store a text code page. `encoding="auto"` probes every text
element once at file scope, selecting the first strict decoder in the chain
ASCII, CP932, then Latin-1. The result is reported by `DGN_ENCODING_DETECTED`,
`result.statistics["encoding"]`, and `document["source"]["metadata"]`; pass an
explicit project encoding when it is known. An explicit encoding still fails in
strict mode and uses replacement characters with `DGN_TEXT_DECODE_REPLACED`
when `strict=False`. DWF and DWFx imports include all sheets and markup
entities. Their source sheet remains in `metadata.dwf`; multiple sheets are laid
out on a grid (`DWF_MULTISHEET_TILED`, offsets in `source.metadata.dwf.sheets`),
or left at their own coordinates when their units differ
(`DWF_MULTISHEET_FLATTENED`). Raster images become `IMAGE` entities with PNG or
JPEG bytes (`DWF_IMAGE_EMBEDDED`); Group 4 and raw-row records need ezdwf 0.0.12.

MI input uses `ezmi2d`'s file-scoped encoding selection. `encoding="auto"`
leaves BOM, declaration, MI-version, and heuristic selection to the parser;
an explicit value is forwarded as the parser override. The selected name,
selection source, declared name, parser version, container kind, logical and
container sizes, and source spans are retained in `source.metadata.mi` or
entity provenance. `.mi` and `.bi` suffixes dispatch to the same adapter;
current `.bi` compatibility is limited to the verified gzip-wrapped MI
container supported by `ezmi2d`.

IDW input requires the `idw` extra (`inventor-kit`, Python 3.11+). This optional
dependency has separate PolyForm Noncommercial / commercial licensing terms;
see the [IDW license notice](../README.md#idw-licensing-inventor-kit), including
the conditions for commercial internal business use. The adapter
converts the saved sheet display, scales Inventor's internal centimetres to
millimetres (`IDW_UNITS_ASSUMED_CM`), tiles multiple sheets along +X
(`IDW_MULTISHEET_TILED`) and keeps image placements and per-sheet layout in
`source.metadata.idw`. `cad2d_ir.importers.idw.idw_document_to_ir(document, ...)`
accepts an `inventor_kit.DrawingDocument` that the caller already read, plus
`unit_scale` and `sheet_gap_ratio` overrides; `convert_idw_file_to_ir` also
forwards `limits` / `drawing_limits` to `inventor_kit.read_drawing_file`. A file
whose segment major is not supported by `inventor-kit` raises `ImporterError`
with a message starting `unsupported IDW profile`; a drawing of a supported
segment major that ran out of one of the reader's work limits raises one
starting `IDW drawing exceeds the reader limits`.

### 3D side channel

`convert_file_to_ir(path, keep_3d=True)`, `convert_dwg_file_to_ir(path, keep_3d=True)`,
`convert_dxf_file_to_ir(path, keep_3d=True)` and `convert_dxf_text_to_ir(text, keep_3d=True)`
return the pre-projection 3D geometry of DWG/DXF sources in `.model3d`
(`ImportResult.model3d` / `DxfToIrResult.model3d`). See "3D side channel" in
`IMPORTERS.md` for the dictionary layout.

## High-level DXF export API

### `convert_ir_to_dxf_text(document, *, validate=True, target_version="AC1024", curve_segments=96, generic_dimensions="explode", consume=False, entity_map=True)`

Returns `IrToDxfResult`:

- `dxf_text`: Unicode DXF text; encode it according to the target version when writing bytes
- `diagnostics`: structured `ExportDiagnostic` records
- `warnings`: compatibility list of warning/error messages
- `entity_map`: IR entity to emitted DXF entity correspondence (empty with `entity_map=False`,
  for a caller that does not read it)
- `target_version`: the selected DXF version

`consume=True` uses the document up: its model space entities are taken out of
`document["entities"]` as they are read, so a large drawing is not held whole
beside the DXF being built.

The writer is native code (the `cad2d-ir-native` package, installed with
`cad2d-ir`). With `validate=False` a document it cannot read (a required key
that is missing, a value of another type) raises `ValueError` naming the
entity.

Each `entity_map` entry contains:

- `ir_id`: source IR entity ID
- `handle`: deterministic R2010 handle, or `null` for R12/skipped output
- `dxf_type`: emitted entity type, or `null` when skipped
- `index`: zero-based emitted-entity order
- `scope`: `modelspace`, `block:<name>` or `layout:<name>`
- optional `reason_code`: diagnostic code explaining a skipped entity

One IR entity produces multiple entries when it is exploded. In AC1024 output,
re-importing the DXF places each handle in `entities[].source.id`. In AC1009
output handles are omitted and consumers use `index`.

`target_version` accepts:

| Value | CAD release | Export behavior |
|---|---|---|
| `AC1009` | R12 | LWPOLYLINE to POLYLINE; MTEXT to one TEXT per line (placed, sized and scaled as the line is; see "MTEXT inline codes" in docs/SCHEMA_NOTES.md); ELLIPSE/SPLINE to sampled POLYLINE; HATCH to boundary POLYLINE; IMAGE skipped |
| `AC1024` | R2010 | native supported entities (IMAGE with its IMAGEDEF objects), deterministic handles, `$HANDSEED` and `$DWGCODEPAGE`, all nine symbol tables, block records, owners (group 330), `*Model_Space` / `*Paper_Space` and the named object dictionary, as AutoCAD and ODA read DXF R2000+; a pattern HATCH without pattern lines as its boundary polylines |

AC1009 has no Unicode: its text is stored in one Windows code page, which
`$DWGCODEPAGE` names. The writer picks it from the characters of the drawing:
ANSI_932 (CP932) for Japanese and plain ASCII text, ANSI_936 (GBK) for
simplified Chinese, ANSI_949 for Korean, ANSI_950 for traditional Chinese,
ANSI_1252 or another single-byte page for European, Cyrillic, Greek, Turkish,
Hebrew, Arabic, Baltic and Thai text. Kana anywhere make it ANSI_932 and
Hangul ANSI_949; otherwise the first page that stores every character wins,
ANSI_932 first, and when none does, the one that loses the fewest
(`DXF_R12_CODEPAGE_SELECTED` reports a page other than ANSI_932). In the text
of `TEXT`, `ATTRIB`, `ATTDEF` and `DIMENSION` the diameter signs `⌀` and `∅`
are written as `%%c`, and `Ø`, `°` and `±` as `%%c`, `%%d` and `%%p` where the
page lacks them. A character the page still cannot store becomes its
compatibility form (NFKC) where the page has that, such as `2` for `²` and `μ`
for the micro sign, and `?` otherwise, or `_` in the name of a layer, block,
linetype or text style and in a font file; names that would become the same
get a number (`DXF_R12_CHARACTERS_REPLACED`).

`write_dxf_file(..., encoding="auto")` writes AC1009 in the declared code
page and AC1024 in UTF-8, with CR and LF at the end of the lines as in the
files of AutoCAD. Consumers of the `str` returned by `ir_to_dxf()` get the
same bytes from `dxf_text_to_bytes(dxf_text)`; the text itself keeps the line
feed of a Python text. `dxf_text_encoding(dxf_text)` reads the codec from the
header; `convert_ir_to_dxf_text()` returns the same codec as
`IrToDxfResult.encoding`.
`resolve_dxf_output_encoding(target_version=..., dxf_text=...)` validates an
explicit encoding: for AC1009 it has to be the declared one, so the declared
code page cannot disagree with the file bytes. Without `dxf_text` it answers
`cp932` for AC1009.

An aligned `TEXT`, `ATTRIB` or `ATTDEF` carries its alignment point in groups
11 and 21 and the estimated left end of its baseline in groups 10 and 20
(a full-width character counts as one text height wide, any other as half,
times the width factor), so that a program that ignores the alignment still
starts the text near the right place.

`generic_dimensions="explode"` is the default. It writes a GENERIC dimension
as the geometry of its block (`definition.block`) when it has one, and
otherwise preserves its lines, rendered paths, text, and point markers as
primitives.
`"skip"` retains the previous omission behavior with a structured reason.

Raster images (`IMAGE`) are written to AC1024 output as `IMAGE` entities with
the `IMAGEDEF` objects, reactors, dictionary entries and `CLASSES` records DXF
needs; a file without images keeps the sections it always had. A DXF never
carries the pixels: a linked image keeps its `href`, an embedded image is
written as a reference to its file name (`DXF_IMAGE_REFERENCED`), and the
pixel count comes from `metadata.dxf.image`/`metadata.dwg.image` or from the
PNG/GIF/BMP/JPEG header of the embedded data (`DXF_IMAGE_SIZE_ASSUMED`
otherwise). AC1009 output skips images (`DXF_IMAGE_SKIPPED`).

`convert_ir_file_to_dxf(path, ...)` accepts the same export options.

## Low-level API

`cad2d_ir.codecs.dxf` exposes:

- `dxf_to_ir(...)`
- `read_dxf_file(..., encoding="auto", diagnostics=None)`
- `resolve_dxf_output_encoding(target_version=..., encoding="auto")`
- `ir_to_dxf(..., target_version="AC1024", curve_segments=96, generic_dimensions="explode", diagnostics=None, entity_map=None, consume=False)`
- `write_dxf_file(..., encoding="auto")`

The low-level `ir_to_dxf()` return type remains `str`. Pass mutable
`diagnostics` and `entity_map` lists to collect the added result data.

## Determinism contract

For the same IR document and identical options, `ir_to_dxf()` returns
byte-identical text and the same entity map within a package minor version.
Entity and block order are preserved where semantically meaningful; table and
block names are emitted in a stable case-insensitive sort order (names that
differ only in case come in a fixed order as well). Checked-in golden
DXF files enforce this contract (`tests/golden`, `native/tests/golden`). A
number that comes from the sine or cosine of the platform can differ in its
last digits between platforms.

## Diagnostics

`ImportDiagnostic` includes `code`, `severity`, `message`,
optional source fields, optional `action`, and optional structured
`details`. `ExportDiagnostic` includes `code`, `severity`,
`message`, optional `entity_id`, and optional `action`.

See [the diagnostic code catalog](DIAGNOSTICS.md) for the complete stable list
and semantic-versioning policy.

## JSON helpers

- `load_ir_json(path, validate=True)`
- `dump_ir_json(document, path, pretty=True, validate=True)`

## HP-GL paper-space conversion

`convert_hpgl_file_to_ir(path, *, strict=True, profile=None, limits=None,
geometry_limits=None, max_entities=200_000, entity_provenance=True,
label_mode="glyph", model_page=None, operation_metadata=True, ...)`
returns `ImportResult` with every plot page in `document["layouts"]` in mm.
Profile and resource objects come from ezhpgl. Per-entity and document metadata
retain source spans and diagnostics; the model-space entity list stays empty
unless `model_page` (zero based) promotes one page to it. `label_mode="label"`
emits one TEXT per label line; `operation_metadata=False` omits the
per-operation tables from the page metadata.

`convert_hpgl_file_to_dxf(path, *, page=None, strict=True, profile=None,
limits=None, geometry_limits=None, max_entities=200_000, target_version="AC1024")`
returns `HpglToDxfResult(imported, exported, page)`. `page` is zero based and
mandatory for a multi-page plot. All pages remain in `imported.document`, while
`exported.dxf_text` contains only the selected paper-space sheet. Inspect both
stages' diagnostics. See [HP-GL behavior and installation](HPGL.md).
