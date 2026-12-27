# Importer Architecture

## Contract

All file adapters return the same `ImportResult`:

```text
source file
  -> format adapter
  -> IR document + structured diagnostics + statistics
```

`ImportOptions` carries the IR version, validation and strictness settings, and curve approximation resolution. Optional parser dependencies are imported lazily so core DXF workflows do not require every CAD parser.

The registry in `cad2d_ir.importers.registry` currently dispatches:

| Format | Suffix | Adapter state | Parser dependency |
| --- | --- | --- | --- |
| DXF | `.dxf` | implemented | built in |
| JWW | `.jww` | implemented | `ezjww>=0.7.13,<0.8` |
| DWG | `.dwg` | implemented | `ezdwg>=0.11,<1` |
| DGN | `.dgn` | implemented (V7 2D, V8) | `ezdgn>=0.2.1,<0.3` |
| DWF | `.dwf`, `.dwfx` | implemented (2D) | `ezdwf>=0.0.1,<0.1` |
| MI | `.mi`, `.bi` | implemented (verified typed subset) | `ezmi2d>=0.2,<0.3` |
| SXF | `.sxf`, `.sfc`, `.p21` | implemented | `ezsxf>=0.2,<0.4` |
| ICD (iCAD SX) | `.icd` | implemented (2D drawing area) | `icadkit>=0.3.10,<0.4` |
| DRA-CAD | `.mpz`, `.mps`, `.mpx`, `.mpuw` | implemented (2D, as drawn) | `ezdracad>=0.1.0a5,<0.2` |
| Tfas | `.tfs`, `.tfx`, `.tft` | implemented (model layout, as drawn) | `eztfas>=0.1.0a2,<0.2` |
| Netcad NCZ | `.ncz` | implemented (model space, 2D) | `ezncz>=0.1.0a2,<0.2` |
| KOSDIC | `.kos`; `.stp` with `source_format="kosdic"` | implemented (one sheet, as plotted) | `ezkosdic>=0.1.0a2,<0.2` |

## JWW vertical slice

The JWW adapter maps the records of the `ezjww` reader, not the DXF `ezjww` can make of them. This avoids losing source semantics before IR construction.

The entities are converted by native code (the `cad2d-ir-native` package, which is built with the reader, `ezjww-core`). `convert_jww_file_to_ir(path)` reads the header with `ezjww.read_header()` for the layers, line types and pens, and the native code reads the file for the entities, which never become Python objects on the way. `jww_document_to_ir(document)` takes the `dict` of `ezjww.read_document()` and converts its entities with the same code; a drawing whose strings are UTF-8 and a JWS symbol go this way. `cad2d_ir.importers.jww.import_jww_file(path)` returns the import with the document still held in native code (`NativeImportResult`), for a caller that hands it on to the DXF writer.

| JWW source | IR mapping | Fidelity handling |
| --- | --- | --- |
| `LINE` | `LINE` | direct |
| `ARC` / `CIRCLE` | `ARC`, `CIRCLE`, or `ELLIPSE` | flatness and tilt preserved |
| `POINT` | `POINT` | temporary marker state preserved |
| `TEXT` | `TEXT` | font, size, endpoint, and spacing metadata preserved |
| image placement `TEXT` (`^@BM`) | `IMAGE` | lower-left corner, drawn size and rotation; a file embedded in the version-700 archive is decoded into `data` (base64) with `mime_type` (`JWW_IMAGE_EMBEDDED`), an external or missing file keeps its path in `href` (`JWW_IMAGE_LINKED`); Jw_cad's trailing parameters stay in `metadata.jww.image_params` |
| internal setting `TEXT` at `(0, -1000)` | `header.metadata.jww.settings` | known printer/view keys remain metadata and do not affect drawing geometry |
| `SOLID` | solid `HATCH` | quadrilateral vertex order normalized |
| `CIRCLE_SOLID` | solid `HATCH` | polyline approximation recorded and diagnosed |
| `BLOCK` | `INSERT` plus block table | signed scale and rotation preserved |
| `DIMENSION` | `GENERIC DIMENSION` | line, text, SXF mode, auxiliary lines, and auxiliary points preserved in `definition.source_geometry` |

JWW pen color, pen style, pen width, layer/group state, source indices, file version, memo, paper size, and internal printer/view settings are retained through IR style fields, tables, provenance, or JWW metadata. `JWW_METADATA_SETTING_EXTRACTED` reports the source-entity-to-metadata separation.

Line widths: an entity pen width above 0 becomes `lineweight_mm` (1/100 mm). The usual value 0 means "the width of the pen color", which Jw_cad keeps per file in the printer pen table of the header. With `ezjww` 0.7.1 or later (`header["pens"]`) the importer records that table under `header.metadata.jww.pens` (`JWW_PEN_TABLE_PRESERVED`) rather than on the entities, so that writing the drawing back keeps the colour-dependent widths and a renderer resolves the width as `lineweight_mm` → `pens.printer[pen color].width_mm` (`pens.extended[pen color]` for 101-356) → layer:

```json
{"unit": "hundredth_mm", "max_draw_width": -101, "printer_dpi": null, "screen_widths": [1, 1, ...],
 "printer": {"0": {...}, "1": {"width": 1, "width_mm": 0.01, "color": "#000000", "point_radius_mm": 0.2}, ..., "9": {...}},
 "extended": {"100": {...}, "101": {...}, ..., "356": {...}}}
```

`width_mm` is the printed width: the stored value when the file uses 1/100 mm (`unit: "hundredth_mm"`, `max_draw_width` below 0, the "線幅を1/100mm単位とする" setting), or dots over `printer_dpi` (`unit: "dot"`); it is `null` when the width is 0 or the dpi is not recorded. Every stored pen is listed, with its raw `width` and the screen widths, so that a JWW writer can restore the table unchanged: 0 is the background, 9 the construction line color and 100 a spare slot; entities use 1-9 and 101-356.

Colors: an entity's `color` is the ACI Jw_cad itself writes for its pen color when it exports a DXF, the ACI closest to the pen's printer color in the table above (基本設定 > 色・画面 > プリンタ出力要素). Pen color 2 is always 7, as Jw_cad writes it. The pen colors 101-356 (the SXF colors 1-16 and the user colors) take their printer colors from `extended` the same way. With the default colors this gives:

| Pen color | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 (construction gray) |
|---|---|---|---|---|---|---|---|---|---|
| Printer color | cyan | black | green | yellow | magenta | blue | dark cyan | red | light gray |
| ACI | 4 | 7 | 3 | 2 | 6 | 5 | 136 | 1 | 9 |

and for the SXF colors 1-16 (pen colors 101-116): black 7, red 1, green 3, blue 5, yellow 2, magenta 6, cyan 4, white 7, deeppink 222, brown 23, orange 30, lightgreen 83, lightblue 150, lavender 171, lightgray 9, darkgray 8. A file printed in monochrome usually has black printer colors, and its entities are then 7. Black and white are 7, the drawing color; Jw_cad writes SXF black as 250, a dark gray that all but disappears on a black background. The nearest color is searched in the ACI palette whose levels are 255, 204, 153, 127 and 76, the one that reproduces Jw_cad's numbers. Without a pen table (a symbol, or an `ezjww` before 0.7.1) the numbers for the default colors above are used, and a pen color without a color of its own (0, 10 for a solid that carries its own color, 100) is 7.

The entity pen style is the Jw_cad line type number:

| Pen style | Jw_cad line type | IR linetype | `pattern_mm` |
| --- | --- | --- | --- |
| 1 | solid | `CONTINUOUS` | - |
| 2, 3, 4 | dashed 1-3 | `JWW_DASHED1`-`3` | 0.625/0.625, 1.25/1.25, 1.875/0.625 |
| 5, 6 | chain 1-2 | `JWW_DASHDOT1`-`2` | 3.125 and 8.125 long dash, then 0.625 gap, dash, gap |
| 7, 8 | double-dot chain 1-2 | `JWW_DIVIDE1`-`2` | 2.5 and 7.5 long dash, 0.3125 dots, 0.625 gaps |
| 9 | construction line | `JWW_CONSTRUCTION`, `plot: false` | 0.3125/0.9375 |
| 11-15 | random (freehand-looking) line | `BYLAYER` | not modelled |
| 16-19 | double-length chain, double-dot chain, dashed | `JWW_DASHDOT_X2`, `JWW_DIVIDE_X2`, `JWW_DASHED_X2`, `JWW_DASHED_X4` | 20 mm period (40 mm for X4) |
| 31-45 | SXF line type 1-15 | `CONTINUOUS`, `SXF_DASHED`, ... | SXF Ver.3.1 reference pitches |
| 47-62 | SXF user-defined | `SXF_USER_17`-`32` | segment lengths stored in the file; an empty slot stays `BYLAYER` |

The patterns are millimetres on paper, like JWW coordinates, so no linetype scale applies. They come from the default line type patterns stored in every JWW header (a bit mask per line type): one pattern bit prints as `printer pitch / 32` mm. Jw_cad stores, for its SXF-compatible line types, both such a bit pattern with its printer pitch and the SXF segment lengths in millimetres, and the two agree at exactly that ratio. Construction lines are displayed but never printed, which `plot: false` on the linetype records.

The table lists the Jw_cad defaults. A file records its own line type settings, and with `ezjww` 0.3.3 or later (`header["line_types"]`) the importer uses them:

- line types 2-9 and 16-19 take the bit pattern and the printer pitch of the file. A pattern the user turned solid gets an empty `pattern_mm`;
- SXF-compatible line types take the segment lengths stored with them, and keep the SXF reference pitches when the file names them without lengths;
- user-defined SXF line types (47-62) become `SXF_USER_<code>` (code 17-32) with their segment lengths, and the name given in Jw_cad goes into the description.

`header.metadata.jww.line_type_settings` is `"file"` when the settings were read and `"default"` otherwise (an older `ezjww`, or a header that ends before them). In the default case the Jw_cad default printer pitch (10; 20 or 40 for the double-length types) is assumed, so a drawing saved with another pitch prints proportionally shorter or longer dashes than the IR pattern says, and user-defined line types stay `BYLAYER`.

## JWS registered symbols

A `.jws` file is a symbol saved from a Jw_cad drawing with 図形登録 (`ezjww`
0.7 or later reads it; `read_jws_document`). Its entities are the same records
as a JWW drawing's, so the adapter above converts them unchanged
(`jws_document_to_ir` / `convert_jws_file_to_ir`), with `source.format` and
the statistics saying `jws`, entity ids `JWS_E…`, and the shared `JWW_*`
diagnostics naming the format in their messages. What differs is the header:

| JWS header | IR | Notes |
| --- | --- | --- |
| file version (351, 420, 600, 700) | `source.version`, `header.metadata.jws.version` | |
| insertion origin | `header.metadata.jws.origin` | not subtracted from the coordinates |
| scale denominator of each of the 16 layer groups | `header.metadata.jws.group_scales`, and `metadata.jww.group_scale` on each layer | not applied to the coordinates |
| recorded bounds | `header.metadata.jws.bounds_min` / `bounds_max` | as Jw_cad wrote them, not a computed extent |
| layer names, pen palette, line type patterns, paper size, memo | absent | `JWS_DRAWING_SETTINGS_DEFAULTED` |

The coordinates stay in the paper millimetres of the drawing the symbol was
registered from (`header.metadata.jws.coordinate_space` is
`"paper_millimeters"`, like a JWW drawing), which `JWS_SYMBOL_COORDINATES`
states once per document together with the origin and the scales of the layer
groups in use. Placing the symbol into a drawing at a scale is a separate
operation that a consumer performs with that metadata. Layers are created for
the group/layer pairs in use and named `<group>-<layer>` in hexadecimal, the
JWW fallback naming, which also matches the layer names `ezjww` writes when it
converts a JWS to DXF itself. Line types use the Jw_cad defaults.

A symbol can contain a `^@BM` image placement but never the image archive a
version-700 drawing appends, so the placement becomes an `IMAGE` with `href`
only (`JWS_IMAGE_REFERENCE_ONLY`). Block definitions are read, including ones
nothing references (Jw_cad keeps them with a `@@SfigorgFlag@@` suffix in the
name). The `ezjww` JWS parser is strict: a truncated body, an unsupported
version (230, 300) or trailing bytes raise an error with the byte offset
instead of producing a partial document, so `JWW_ENTITY_LIST_TRUNCATED` does
not occur for JWS.

## JWK registered symbols

A `.jwk` file is the registered symbol of the DOS Jw_cad (signature
`jw_cad(c)sym`): lines, arcs (circles, ellipses and their arcs), points and
text, in model millimetres relative to the registration point, with one saved
scale. The native code reads the file with `ezjww-core` (0.8.1 or later;
`parse_jwk` of `cad2d-ir-native`) and turns its records into the records of a
drawing, which the JWW adapter above converts
(`convert_jwk_file_to_ir` / `import_jwk_file`). `source.format` and the
statistics say `jwk`, entity ids are `JWK_E…`, and the shared `JWW_*`
diagnostics name the format in their messages.

| JWK | IR | Notes |
| --- | --- | --- |
| saved scale denominator | `header.metadata.jwk.scale_denominator` / `group_scales`, and `metadata.jww.group_scale` on each layer | one scale for all 16 layer groups |
| model coordinates and radii | divided by the saved scale | paper millimetres, registration point at the origin (`JWK_SYMBOL_COORDINATES`) |
| record counts, list preview values | `header.metadata.jwk.record_counts`, `preview` | the preview values are no geometry |
| layer group and layer of a record | layer `<group>-<layer>` (hexadecimal) | no layer names in the file |
| pen color, line style, text preset number | `metadata.jww`, with the Jw_cad default palette and line types | a number outside the table is drawn as 1 (`JWK_ATTRIBUTE_UNVERIFIED`) |
| text baseline and preset number | `TEXT` | see below |
| `^@BM` image placement | none | `JWK_IMAGE_REFERENCE_SKIPPED` |
| layer names, pen palette, line type patterns, fonts, text sizes, paper size, memo, version | absent | `JWK_DRAWING_SETTINGS_DEFAULTED`; no `source.version` |

The coordinates are paper millimetres like a JWS symbol's
(`header.metadata.jwk.coordinate_space` is `"paper_millimeters"`): the real
size of a length is the coordinate difference times the saved scale. A symbol
saved at 1/1 is in real millimetres as it is.

A JWK stores a baseline and a preset number for each text, not the cell size
of the preset: Jw_cad takes that from the drawing the symbol is placed into.
`text_sizing="stored_baseline"` (the default) keeps the Jw_cad reference
preset where its width spans the stored baseline, and otherwise scales the
cell and the spacing of the preset so that the text ends at the stored end
(`JWK_TEXT_SIZED_FROM_BASELINE`). Symbols registered with other text settings,
or saved with a scale that differs from the one they were drawn at, are
legible this way. `text_sizing="reference_presets"` always uses the reference
presets, as the batch conversion of Jw_cad to JWS does
(`JWK_TEXT_WIDTH_FROM_PRESET` when an end moves). `header.metadata.jwk.text_sizing`
records the choice, and `statistics["jwk"]` the counts of the conversion.

The `ezjww` JWK parser is strict about the structure: a truncated body, an
invalid reference into the string pool or an oversized declaration raises an
error with the byte offset. Bytes after the declared body are skipped
(`JWK_TRAILING_DATA`). Blocks, dimensions and solids do not exist in a JWK:
Jw_cad stores them as lines, arcs, points and text when it registers the
symbol.

## DWG adapter

The DWG adapter consumes `ezdwg.read()` and enumerates every entity through `Document.entities().query()` (falling back to `modelspace().query()` on `ezdwg` releases before the placement-aware layouts), then partitions them itself: entities owned by a named block record become block-definition bodies, paper-space entities (layout frames, viewports, title blocks; `entmode == 1` or owned by a `*Paper_Space*` record) become `layouts`, and the rest form the IR modelspace. Low-level public table decoders are used only to recover layer names/colors, linetypes and block-header names.

The owner of an entity is the placement stored in its common entity data (`Document.entity_placement()`: owner handle, paper space or model space). The `owner_handle` of the type-specific decoders is only the fallback when no placement is available (R13/R14 files with `ezdwg` before 0.12.11): it is absent for several entity types (`HATCH`, `SPLINE`, `SOLID`, `ELLIPSE`, ...), which used to move block contents into model space, and it can name another object for a model-space `INSERT`.

Block names are unique in the IR. When two block headers carry the same name (anonymous blocks are stored without their number), the last one keeps the name, as a name reference resolved before, and the others are renamed: the next free number for anonymous names (`*D12`), `<name>_<HANDLE>` otherwise. The original name stays in `metadata.dwg.source_name` and `DWG_DUPLICATE_BLOCK_NAME_RENAMED` reports the count.

| DWG source | IR mapping | Fidelity handling |
| --- | --- | --- |
| `LINE`, `CIRCLE`, `ARC`, `ELLIPSE`, `POINT` | matching IR entity | direct XY mapping |
| `LWPOLYLINE`, `POLYLINE_2D` | `LWPOLYLINE` | bulges and widths metadata retained; fitted interpolation is diagnosed |
| `POLYLINE_3D` | `LWPOLYLINE` | projected to XY with straight segments, like the DXF importer reads it; one that leaves the XY plane counts as projected (`DWG_NONPLANAR_PROJECTED`); one whose vertices cannot be read is skipped |
| `POLYLINE_MESH`, `POLYLINE_PFACE` | none | 3D surfaces; skipped with `DWG_UNSUPPORTED_ENTITY` |
| `SPLINE` | `SPLINE` | degree, controls, knots, weights, closure retained |
| `TEXT`, `MTEXT` | `TEXT` / `MTEXT` | placement and exposed formatting retained; a justified `TEXT` is anchored at its alignment point. An `MTEXT` has its text without the inline formatting codes (the stored text is in `metadata.dwg.raw_text`) and is drawn with the `width_factor` of its text style (`tables.text_styles`) |
| `TOLERANCE` | `LWPOLYLINE`, `LINE`, `TEXT` | the feature control frame drawn as the box of each row, the lines between its compartments and one centered `TEXT` per compartment, with the symbols of the GDT font as Unicode characters (`DWG_TOLERANCE_EXPLODED`); the text height is the one `ezdwg` reports (stored with the entity in R13/R14, otherwise the one of the dimension style) and compartment widths are estimated; skipped with `DWG_UNSUPPORTED_ENTITY` when no height is known |
| `MULTILEADER` | `LWPOLYLINE`, `HATCH`, `LINE`, `MTEXT`, `INSERT` | drawn as its parts (`DWG_MULTILEADER_AS_LINES`): the leader lines, the arrowheads (a solid `HATCH` triangle, or an `INSERT` of the arrowhead block), the landing, and the label (an `MTEXT`, or an `INSERT` of the block with its attribute values); see "Multileaders" below. Needs `ezdwg` 0.24 or later |
| `VIEWPORT` | `viewports` of its layout | window and view of a paper-space viewport (`ezdwg` 0.12.12 or later); the viewport that stands for the sheet itself is left out |
| `ATTRIB` | `attribute_texts` and `attributes` of its `INSERT` | attached by owner handle, with its own position, size, justification, layer and color; invisible ones carry `visible: false`; one whose `INSERT` is unknown stays a `TEXT` (and is skipped when invisible) |
| `ATTDEF` | `TEXT` | definitions inside a block definition (templates) are skipped with `DWG_HIDDEN_ATTRIBUTE_SKIPPED`, constant definitions stay in the block with their value; a definition outside of a block is shown by its tag |
| `HATCH`, `SOLID`, `TRACE`, planar `3DFACE` | `HATCH` | polygon loops retained; pattern fills carry `pattern_lines` |
| `INSERT`, `MINSERT` | `INSERT` | signed scale retained; MINSERT array parameters remain metadata |
| `DIMENSION` | semantic `DIMENSION` | subtype and complete native geometry payload retained; `definition.block` names the block with the saved graphics |
| `IMAGE` | `IMAGE` | lower-left corner, drawn width and height (pixel step × pixel count) and the rotation of the column axis; the file path in `href` (`DWG_IMAGE_LINKED`), pixel size, vectors, display properties and clip boundary in `metadata.dwg.image`; needs `ezdwg` 0.16 or later |
| block-owned entities | block table body | grouped when owner handles are exposed |

Linetypes need `ezdwg` 0.12.10 or later. `tables.linetypes` holds the linetype table of the drawing with its dash patterns (`pattern_mm` in drawing units, as in DXF), layers carry their linetype, and entities carry `linetype` (`BYLAYER`, `BYBLOCK`, `CONTINUOUS` or a table entry) and `linetype_scale` when it is not 1. `$LTSCALE` fills `header.linetype_scale` when it is not 1. With an older `ezdwg` every entity is `BYLAYER` on `CONTINUOUS` layers and the table holds no patterns.

A `DIMENSION` refers to the anonymous block that holds its saved graphics by handle. When that block is in the IR, `definition.block` names it, the same reference the DXF codec keeps (group 2), so renderers and the DXF export use the saved graphics instead of rebuilding them from the definition points.

### Multileaders

A `MULTILEADER` (`ezdwg` 0.24 or later, R2000 and later files) is drawn as the entities a program shows for it. The IR has no entity for a multileader, so every part is an entity of its own with the handle of the multileader as its `source.id`, `source.kind` `MULTILEADER` and its role in `metadata.dwg.multileader.part`:

| part | IR entity | how it is drawn |
| --- | --- | --- |
| `leader_line` | `LWPOLYLINE` | from the arrowhead through the points of the line to the landing; a spline leader is the polyline through its points (`approximation.source_kind` `MULTILEADER_SPLINE`) |
| `arrowhead` | solid `HATCH`, or `INSERT` | the default arrowhead is a filled triangle, as long as the arrow size and a third of it wide, and the line begins at its base; another arrowhead is a reference to its block at the tip, scaled by the arrow size and turned along the line. A line shorter than two arrow sizes has no arrowhead |
| `landing` | `LINE` | from the end of the leader lines towards the label, when the multileader has one |
| `underline` | `LINE` | where the label asks for a line under its text |
| `text` | `MTEXT` | location, height, direction, attachment, column width and style of the label; the text is plain, and the stored text is in `metadata.dwg.raw_text` |
| `text_frame` | closed `LWPOLYLINE` | the frame around the text |
| `block` | `INSERT` | the block label, with the values of its attributes as `attribute_texts` and `attributes`, placed where the block defines them |

The leader lines, arrowheads and landings take the colour, linetype and lineweight of the leader (BYBLOCK ones are those of the multileader itself); the text takes its own colour.

A DWG does not store how wide a text is drawn, and the line under a text and the frame around one depend on it. Their length is estimated from the characters of the text and the width factor of its style, and these parts carry `estimated: true` beside `part`. `DWG_MULTILEADER_AS_LINES` gives the number of multileaders in `details.count` and, when they occur, the numbers of estimated parts (`estimated_extents`), of texts whose background fill is not drawn (`background_masks`), of spline leaders (`spline_leaders`), of arrowheads whose block is unknown (`unknown_arrowheads`) and of attribute values whose definition the block does not hold (`attributes_without_definition`). `statistics["exploded_multileaders"]` counts the multileaders.

A multileader with a tolerance label, one with a block label whose block is not in the drawing and one with numbers that are not finite are not drawn: they are counted under `DWG_UNSUPPORTED_ENTITY`. The DXF reader draws a `MULTILEADER` record the same way (`DXF_MULTILEADER_AS_LINES`, `metadata.dxf.multileader`).

### Entities that are left out

`DWG_UNSUPPORTED_ENTITY` counts, per kind, the entities the importer does not convert. They are the kinds `ezdwg` hands over and the importer has no mapping for (3D solids and surfaces, `RAY`, `XLINE`, `SHAPE`, `WIPEOUT`, OLE frames, ...) and the entities of the file `ezdwg` does not hand over at all: the importer asks `ezdwg` for the type of every object of the file (`entity_type_counts` of `dwg_document_to_ir`) and counts the entities of the other types under the name of their type, which for the entities of an application is the name of their class (`ACAD_TABLE`, the underlays, custom objects). Such a name comes from the file; it is kept in upper case with every character other than `A`-`Z`, `0`-`9` and `_` replaced by `_`, and cut after 48 characters.

A program without the application of such an entity shows the picture the file stores for it (its proxy graphic). When that picture holds nothing, the entity shows nothing there either: it is not counted as left out, and `DWG_EMPTY_PROXY_GRAPHIC_IGNORED` (info) gives the number of these entities (`ezdwg` 0.24 or later reads the pictures; with an older one they are counted as unsupported). An entity of an application with a picture, or without a stored one, and the kinds a program draws from their own data or from another file (tables, meshes, underlays, ...) are counted whatever their picture is. The DXF reader applies the same rule to the records it does not convert (`DXF_EMPTY_PROXY_GRAPHIC_IGNORED`).

An entity of a kind the importer converts that the file holds and `ezdwg` did not hand over (its record could not be read) is counted under `DWG_ENTITY_NOT_READ`.

Records that put nothing on a drawing are not counted as left out; `DWG_NONGRAPHIC_ENTITY_IGNORED` (info) gives their number: lights and cameras (aids for rendering a 3D view, which a program shows on the screen and does not plot), long transactions, and a `VIEWPORT` that is not on a paper-space sheet or whose window has no size. The vertices of polylines and the records that end a block or a sequence belong to their entity and are not counted either.

R13/R14 files need `ezdwg` 0.12.11 or later for block references, multi-line text, hatches, solids, splines, attributes and dimensions, and for block membership. With an older `ezdwg` these files only yield lines, arcs, circles, ellipses, points, lightweight polylines and single-line text, all in model space. R13/R14 have neither lineweights nor a layer plot flag, and their symbol names (layers, blocks, linetypes) are upper case.

Pattern fills carry the definition lines of their pattern (`pattern_lines`, with `pattern_angle` and `pattern_scale`; see docs/SCHEMA_NOTES.md), again with `ezdwg` 0.12.10 or later.

Raster images need `ezdwg` 0.16 or later, which decodes `IMAGE` entities together with their `IMAGEDEF`. An `IMAGE` becomes an IR `IMAGE` (see "Images" in docs/SCHEMA_NOTES.md) with the lower-left corner, the drawn width and height (the step of one pixel times the pixel count) and the rotation of the column axis. A DWG references the file by path and never embeds the pixels, so the path goes to `href` and the entity has no `data` (`DWG_IMAGE_LINKED` counts them); the pixel size, the pixel vectors, display properties (brightness, contrast, fade, show flags) and the clip boundary stay in `metadata.dwg.image`. A clip boundary is not applied (`DWG_IMAGE_CLIP_IGNORED`), and mirrored or sheared pixel axes keep only the rotation of the column axis (`DWG_IMAGE_AXES_APPROXIMATED`). With an older `ezdwg` the images are not decoded and the drawing yields none.

Layer state and lineweights need `ezdwg` 0.12.11 or later. A layer that is off or frozen gets `visible: false` (which of the two, and whether it is locked, is in `metadata.dwg`), a layer that is not plotted `plot: false`, and a layer with a lineweight of its own `lineweight_mm`. Entities carry `lineweight_mm` when they have one of their own and `visible: false` when their invisibility flag is set. With an older `ezdwg` every layer is visible and plotted and no lineweight is known.

A justified `TEXT` is anchored at its alignment point (see "Text anchor" in docs/SCHEMA_NOTES.md); both stored points stay in `metadata.dwg`.

Each `ATTRIB` is attached to the `INSERT` that owns it, wherever that reference lives: in model space, inside a block definition or on a sheet. `statistics["attached_attributes"]` counts them.

Paper space becomes `layouts` (see "Layouts" in docs/SCHEMA_NOTES.md), one per sheet that holds entities or a viewport onto model space. With `ezdwg` 0.12.12 or later, `Document.layouts()` gives each sheet its name, tab order and paper, and tells which sheet was current when the file was saved (its entities are stored without an owner). Viewports need that release as well: older ones decode no viewport geometry, and those viewports are counted under `DWG_UNSUPPORTED_ENTITY`. A viewport whose window has no size shows nothing and is not counted (`DWG_NONGRAPHIC_ENTITY_IGNORED`). Without layout objects (older `ezdwg`, or files written before R2000) the sheets are told apart by their block record and named `Layout1`, `Layout2`, ... When model space holds no entity, the active sheet becomes `entities` (`DWG_LAYOUT_PROMOTED`). `statistics["layouts"]` and `statistics["converted_layout_entities"]` count what stays in `layouts`. R13/R14 keep the view of a viewport in extended data, which is not read: their viewports have a window but no view.

DWG units come from the `$INSUNITS` header variable (`ezdwg` >= 0.11 `Document.header_variables()`); mapped codes fill `header.units` (and therefore `$INSUNITS` on DXF export), the raw code is recorded in header metadata, and unmapped codes or R14 files (no `$INSUNITS`) fall back to `unknown` with the reason in metadata plus a diagnostic. Non-zero Z coordinates are projected to XY and reported. Unsupported 3D/presentation entities are skipped with aggregate diagnostics. Block base points are also not exposed; recovered block bodies use `[0, 0]` and state that limitation in metadata.

## DGN adapter

The DGN adapter opens files with `ezdgn.open_document()` and routes each
generation to its own mapping: the V7 2D drawing model documented below, and a
native V8 document model (`cad2d_ir.importers.dgn_v8`). Both use master-unit
coordinates where available and fall back to precise UOR values without
routing through DXF.

| DGN source | IR mapping | Fidelity handling |
| --- | --- | --- |
| line, line string | `LINE`, `LWPOLYLINE` | direct |
| shape | closed `LWPOLYLINE` or solid `HATCH` | fill linkage and resolved V7 color retained |
| ellipse, arc | `CIRCLE`, `ARC`, or `ELLIPSE` | native axes, rotation, and sweep retained |
| text | `TEXT` | raw bytes, font ID, justification, selected encoding, and width factor retained; anchored left because the stored V7 origin is the string's bottom-left corner |
| cell | block table plus `INSERT` | design-space children remain exact; origin and native placement matrix are retained without double-transforming them |
| B-spline curve | `SPLINE` | open interior knots are expanded to an exact clamped knot vector; closed non-uniform knots remain metadata and are diagnosed |
| type-11 curve | `LWPOLYLINE` | control-polyline approximation is diagnosed |
| complex chain/shape, text node | child IR entities | parent record indexes retained and flattening diagnosed |
| dimension (type 33) | `DIMENSION` with its picture in a block | laid out from the stored definition and diagnosed; see "Dimensions" |

V7 level numbers become deterministic layer names (`DGN_LEVEL_<n>`). V7
line-style and line-weight indexes remain metadata because they do not have a
reliable physical-mm mapping. V7 files do not store a text code page;
`encoding="auto"` probes all text bytes once using ASCII, CP932, then Latin-1,
and records the selected encoding in source metadata and statistics. An
explicit `encoding=` remains available for project-specific code pages.
`ezdgn` still rejects V7 3D in its semantic reader, so those file imports fail
explicitly. If a compatible native drawing model does report `dimension=3`,
the adapter projects coordinates to XY and emits `DGN_3D_FLATTENED` rather
than silently dropping Z.

### V8 mapping

The V8 path converts one model per file: the first model containing drawable
entities. Additional models are reported with `DGN_V8_EXTRA_MODELS_SKIPPED`,
and 3D models are projected to XY with `DGN_3D_FLATTENED`.

| V8 source | IR mapping | Fidelity handling |
| --- | --- | --- |
| line, line string | `LINE`, `LWPOLYLINE` | direct |
| shape | closed `LWPOLYLINE` | fill linkages are not semantically decoded yet, so shapes stay outlines with their linkage kind codes in metadata |
| ellipse, arc | `CIRCLE`, `ARC`, or `ELLIPSE` | native axes, rotation, and sweep retained |
| text | `TEXT` | the stored V8 origin is the justification-dependent user origin (unlike V7's bottom-left corner), so both `halign` and `valign` derive from the justification code; per-element encoding, raw bytes, and 3D orientation remain metadata |
| text node | child `TEXT` entities | text children are lifted directly from the entity view |
| point string | one `POINT` per vertex | per-point orientation retained as metadata |
| cell | block table plus `INSERT` | design-space children remain exact; the native placement matrix and translation stay metadata |
| shared-cell instance | skipped | definitions are not decoded yet; `DGN_SHARED_CELL_UNRESOLVED` reports the count and names |
| B-spline curve | `LWPOLYLINE` | the stream does not expose order or knots yet, so the pole control polyline stands in and is diagnosed |
| type-11 curve | `LWPOLYLINE` | control-polyline approximation is diagnosed |
| complex chain/shape | child IR entities | parent element indexes retained and flattening diagnosed |
| dimension (type 33) | `DIMENSION` with its picture in a block | laid out from the stored definition and diagnosed; see "Dimensions" |
| multi-line (type 36) | skipped | `ezdgn` reports it under the kind `DIMENSION` with an anchor only; counted as `MULTILINE` |

V8 level IDs become `DGN_LEVEL_<n>` layer names. With `ezdgn` 0.2.8 or later
the level table is applied to the layers (`DGN_V8_LEVEL_TABLE_APPLIED`):
`tables.layers[*].metadata.dgn` gains the level `name`, user-visible `number`
and the level's own (ByLevel) `line_weight`, `line_style` and `color_index`.
An element header stores `0xffffffff` (ByLevel) or `0xfffffffe` (ByCell) in
its `line_weight` / `color_index` / `line_style` metadata when the value comes
from the level or the enclosing cell, so a consumer resolves such an element
through its layer. The active color table still lives in control objects that
are not decoded, so colors stay indices without a resolved RGB. V8 text
arrives already decoded by `ezdgn` (UTF-8, Windows-1252, or the escaped
Windows-1252 marker), so the `encoding=` option does not apply to V8 input.

### Dimensions

A DGN dimension element (type 33) stores what the dimension is made from: its
reference points, the sizes of text, terminators and witness lines, the
directions of the dimension line and of the witness lines, option blocks and
text strings. It holds no picture. `ezdgn` 0.4 returns the stored values, and
the adapter (`cad2d_ir.importers.dgn_dimension`) lays the dimension out and
keeps the result as a `DIMENSION` whose `definition.block` names a block
`*DGN_D<id>`, in drawing coordinates, as the adapters that read a saved
picture do. `definition.source_geometry` keeps the stored type, points,
scale, accuracy and the kinds of the option blocks.

Two layouts are drawn, in V7 2D and in V8:

- a leader (dimension type 53): the line through its points and a terminator
  at the first one, an arrowhead (its two strokes) or a dot;
- a linear dimension between consecutive points (types 1 and 2): witness
  lines from the two stored sizes, the dimension line at the stored distance
  from the first point, a terminator at each end (inside while the text and
  two leaders fit between the witness lines, outside otherwise) and the text
  above the line, centred or at its stored offset. One measured distance is
  a `LINEAR` dimension with `points.p1`, `points.p2`, `rotation` and
  `measurement`; a chain of distances is `GENERIC`.

The text is the stored string of the point when it has one, with an asterisk
standing for the measured value, and otherwise the measured value: the
measured length times the scale of the dimension, in master units, with the
decimals of the accuracy code and its trailing zeros kept or dropped as the
element says. Unit labels, sub-unit notation, tolerances, prefixes, suffixes,
dual units, text frames and the fill of an arrowhead are not applied.

The first two of the four stored flag words say how a dimension writes its
value, and most of their bits have no rule here. A measured value is
therefore written only for the combinations whose display is confirmed to be
that plain number (`_VALUE_FORMATS` in the adapter: the one of the public
sample, and one found on files that are not redistributed). A dimension of
another combination that needs its measured value is not drawn; one whose
texts are all stored is drawn whatever its format.

The picture is this adapter's and not one read from the file, so every
dimension drawn is counted by `DGN_DIMENSION_REBUILT` (warning,
`approximated`) and in `statistics.approximated_entities`. A dimension is
drawn only when its picture occupies the range the element stores for
itself: within one unit of resolution for a leader, and within one and a
half text heights for a linear dimension, whose text extent is an estimate
(the file does not store how wide a text is drawn). What is not drawn is
counted by `DGN_UNSUPPORTED_ENTITY` under `DIMENSION`: the other dimension
types (angles, radii, ordinates), a terminator, an accuracy code or a value
format without a rule, texts the point flags do not account for, a 3D leader
outside a plane
parallel to XY, a V7 3D design, a design without a unit scale (leaders are
still drawn), and a picture that does not fit its range. With `ezdgn` before
0.4 every dimension is skipped, as before.

### Skipped elements

What a DGN file draws and the adapter does not convert is summed up per
element kind: one `DGN_UNSUPPORTED_ENTITY` per kind with the number in
`details.count`, and the same numbers in `statistics.skipped_entity_counts`.
A record the reader keeps as raw bytes is listed under the name of its element
type: `DIMENSION` (type 33), `SURFACE_3D` and `SOLID_3D` (18 and 19),
`POINT_STRING` (22), `CONE` (23), `MULTILINE` (36), `TAG` (37), `RASTER` (87),
`EXTENDED_ELEMENT` (106) and so on; a type without a name stays `TYPE_<n>`.
Each element is counted once, and only what the source draws:

- a deleted V7 record stays in the file until the file is compressed and is
  not part of the drawing; such records are neither converted nor skipped
  (`statistics.deleted_elements` is their number);
- control and support records draw nothing by themselves: the pole, boundary,
  knot and weight records of a B-spline belong to its header, and a shared
  cell definition is drawn only by its instances;
- a V7 record the reader does not decode that sits on level 0 is a control
  record of an application (V7 displays levels 1 to 63);
- the parts of a complex element that is not decoded either are not counted
  beside its header (a raster image is one element, not one per scan line);
- a V8 text node inside a cell is not skipped: its texts are entities of the
  model and are converted there;
- a tag (type 37) is counted when MicroStation draws it as a text: its value
  is a string, an integer or a real number, and the tag is not hidden. A tag
  with a binary value is data an application keeps on an element (a drawing
  converted from DWG holds the extended data of its entities this way) and is
  never drawn. The adapter does not draw tags yet, so a drawn tag is a skipped
  `TAG`;
- a V8 element that carries the invisibility flag, or lies inside an element
  that does, is not displayed by MicroStation. It is neither converted nor
  skipped; `DGN_HIDDEN_ELEMENTS_SKIPPED` gives the number per kind
  (`statistics.hidden_elements`). This needs `ezdgn` 0.4, which reports the
  flag; with an older reader such elements are converted as before. A deleted
  V8 element is left out in the same way as a deleted V7 record.

An element whose conversion failed (`DGN_ENTITY_CONVERSION_FAILED`) and a V7
shared cell instance without a definition (`DGN_SHARED_CELL_UNRESOLVED`) have
a diagnostic of their own. They are in the statistics, and the summary does
not count them a second time.

## DWF adapter

The DWF adapter consumes `ezdwf`'s normalized bottom-left, Y-up paper-space
model for legacy DWF, DWF 6 ePlot packages, and DWFx fixed pages. Primary and
markup entities are both imported.

| DWF source | IR mapping | Fidelity handling |
| --- | --- | --- |
| line, polyline, polygon | `LINE`, `LWPOLYLINE`, `HATCH` | paper coordinates and resolved style retained |
| circle, arc, ellipse | matching IR curve | orthogonal axes remain semantic; sheared bases are sampled and diagnosed |
| PolyBezier | `SPLINE` | cubic controls and exact composite-Bezier knots retained |
| text/glyph run | `TEXT` / `MTEXT` | MTEXT formatting codes are detected without stripping the source text; placement, font metadata, bounds, and glyph-outline count retained |
| path | `LWPOLYLINE` / `HATCH` / `IMAGE` | painted as the XPS Path is (see below); line segments direct; Bezier/elliptical segments sampled and diagnosed |
| triangle strips/contour fills | solid `HATCH` | sliding triangle topology, contours, and resolved fill color retained |
| raster image | skipped | resource, diagnostic, and aggregate count expose the unsupported boundary |

DWFx DIP coordinates use IR `units="custom"` with
`unit_scale_to_mm=25.4/96`. Uniform DWF sheet units map directly. Mixed-unit
multi-sheet documents retain each sheet's native coordinates, set document
units to `unknown`, and emit a diagnostic. Because the current IR has one
modelspace, multiple sheets overlap in that space by design; every entity
retains its sheet index/name and the drawing-level source metadata contains the
sheet table. Clip paths, opacity masks, and compositing groups are not applied
to IR geometry; their counts remain entity metadata and an aggregate diagnostic
discloses that appearance boundary.

A DWFx path is converted as its XPS `Path` is drawn. The Fill brush paints and
the Stroke brush outlines; the flags of a figure do not replace them
(`IsFilled` defaults to true on a path without a fill, and `IsClosed` only says
how an outline is drawn, because a fill closes every figure):

| Path | IR mapping |
| --- | --- |
| Stroke brush only | every figure is an `LWPOLYLINE`, closed when the figure is; a closed figure of two points is the line between them |
| Fill brush only | every filled figure of three or more points is a loop of one solid `HATCH`, open or closed; a filled figure without area draws nothing |
| both | a closed filled figure is a `HATCH` loop and the other figures are `LWPOLYLINE` |
| image brush | an `IMAGE` over the path when the path is one upright rectangle that one upright tile of the picture covers (a PNG or JPEG of at most 16 million pixels, up to 32 MiB of pictures in one drawing); any other picture fill is skipped (`DWF_UNSUPPORTED_ENTITY`) instead of being painted in one colour |
| gradient brush | one solid `HATCH` in one colour: the mean of the gradient over the figures it paints (taken at the centres of a fan of triangles, which is exact where the gradient is one straight ramp across the figure; colours count by their opacity, so a ramp that fades out keeps its colour and becomes partly transparent). The gradient is kept in `metadata.dwf.fill_gradient` and `DWF_GRADIENT_FILL_FLATTENED` reports the number of such paths. A gradient whose stops are all transparent paints nothing; one without a readable stop colour is handled like the brushes below |
| visual or unsupported brush | no area (it is not one colour); the outline is still drawn when the path has a stroke, otherwise the path is skipped (`DWF_UNSUPPORTED_ENTITY`) |
| neither brush | nothing |

Paths that draw nothing in the source (neither brush, or only filled figures
without area) are counted by `DWF_UNPAINTED_PATH_IGNORED` and are not skipped
entities.

DWF RGBA colors remain eight-digit `#RRGGBBAA` values in IR. Renderers must
composite or otherwise honor the alpha channel; reducing them to seven-character
RGB is a consumer-side loss. Standalone legacy W2D 00.30/00.50 support remains
an `ezdwf` parser boundary rather than an IR-adapter concern.

Plot sets of a million entities are read with `ezdwf.open_drawing(...,
consume=True)` when `ezdwf` 0.0.13 or later is installed: the drawing stays in
the Rust core, each sheet is materialized a chunk at a time while it is
converted, and the converted chunks are released from the core. In the IR the
constant part of every entity's `metadata.dwf` (sheet, stream, resource, markup
flag, style, effect counts) is one shared dictionary per combination, the
`approximation` dictionaries and layer / colour strings are shared the same
way, and entities with the same line weight share one `lineweight_mm` float.
`visible` is written only when it is false (the schema default is true).
`ImportOptions.entity_provenance=False` additionally omits every entity's
`source` dictionary, as the JWW, IDW and EXB adapters do; the shared
`metadata.dwf` stays. A LINE then has ten keys instead of eleven, which keeps
its dictionary in the smaller CPython size class (272 rather than 464 bytes).

## MI adapter

The MI adapter consumes the public `ezmi2d.Document` model directly. It does
not route through DXF and does not inspect private Rust records. MI source
angles are radians; converted IR angles are degrees so the resulting document
is compatible with the existing DXF export path, while the original unit is
retained in header metadata.

| MI source | IR mapping | Fidelity handling |
| --- | --- | --- |
| `LIN` | `LINE` | resolved endpoints map directly |
| `ARC`, `FIL` | `ARC` | center, radius, normalized angles, and explicit `ccw` map directly; unknown orientation is not guessed |
| `CIR` | `CIRCLE` | center and radius map directly |
| `BSPL` | `SPLINE` | degree, controls, knots, optional weights, and presence-aware closure map when representable; verified evaluation is sampled only as a diagnosed fallback |
| `TEX` | `TEXT` / `MTEXT` | decoded content, origin, height, rotation, alignment, width factor, font, transform, and mirror metadata are retained |
| dimension families | `GENERIC DIMENSION` | typed reference points/IDs, text position, measurement, formatted text, property/style IDs, and tolerances remain in the flexible definition; with `ezmi2d` 0.2.3 or later also `text_height` and `text_rotation` (degrees) of the main text and `text_height` of each tolerance, from the `DTA` text attribute and the stored text box; with `ezmi2d` 0.2.4 or later the drawn form the record stores as `rendered_paths` (dimension and extension line pieces, arcs as polylines, arrowheads as closed triangles) and `rendered_texts` (main, tolerance, prefix, postfix and lower texts, each with height and direction), the symbol font codes of the texts as characters, and for a linear dimension a point of the dimension line in `points.location` with its direction in `rotation` |
| `LED` | `LWPOLYLINE` | vertices map to visible geometry; arrow type/size remain metadata and flattening is diagnosed |
| `HAT` + `COC`/`PFA`/`HAPP` | patterned `HATCH` | ordered curve boundaries are sampled with an approximation record; outer/inner association and source pattern lines remain metadata |
| `ASSE` part hierarchy | block table + `INSERT` | nested/shared definitions, sheets, signed scale, rotation, translation, and exact affine transforms are retained without world-space duplication; each part is placed with the scale and offset it is drawn with |

MI color codes 0 through 7 map to their named RGB values. Named linetypes are
retained, but their physical dash lengths are not exposed by the parser, so
linetype definitions use empty patterns and disclose that boundary. The source
lineweight value is retained in metadata instead of being mislabeled as
millimeters. Multiple source layers, unknown visibility codes, mirrored text,
presence-aware spline flags, and hatch pattern definitions likewise stay in
MI metadata with one aggregate `MI_SOURCE_SEMANTICS_PRESERVED` diagnostic.

Every part of an MI drawing states the scale it is drawn with: a view at 1:5
holds geometry five times the size it has on the sheet, next to a frame kept
at 1:1. With `ezmi2d` 0.2.5 or later (`Document.part_placement`) each `INSERT`
carries the scale and position that put the part where the drawing shows it,
measured in the units of the part it is placed in, so that views, details,
frames and title blocks keep their sizes relative to each other. Modelspace
is in the units of the top part, whose scale is `header.metadata.mi.top_part_scale`;
the scale and offset of each part are in the block metadata. Parts whose
records state no scale, and all parts with an older `ezmi2d`, are placed by
their assembly matrices alone.

Empty parts that only place one child at the origin are passed through: the
placement names the part behind them (`passed_through_part_indices` lists the
ones skipped) and they are not written as blocks. Drawings nest parts dozens
of such levels deep, more than programs follow block references. The top part
and the sheets are kept.

A drawing of several sheets keeps them in the same place and shows one at a
time. Sheets that would cover each other in one modelspace are laid out side
by side along +X with a gap of a tenth of the widest sheet
(`MI_MULTISHEET_TILED`, `sheet_offset` in the placement's metadata); sheets
the file keeps apart stay where they are.

`ezmi2d` parser diagnostics are forwarded as `MI_PARSER_DIAGNOSTIC` without
discarding their upstream code, action, severity, or byte/line span. Raw
fallback entities and symbols without a lossless IR equivalent are skipped
explicitly. Strict mode raises on malformed typed geometry or invalid assembly
graphs; lenient mode skips the affected entity/instance and emits a stable
diagnostic.

Both `.mi` and `.bi` suffixes dispatch to this adapter. The `.bi` route means
the gzip-wrapped product-generated MI envelope currently verified by
`ezmi2d`; zlib, ZIP, UNIX `compress`, UNIX `pack`, and arbitrary historical BI
encodings are not inferred.

## IDW adapter

**Licensing:** The optional `inventor-kit` dependency is offered under PolyForm
Noncommercial 1.0.0 with separate commercial licenses. Review the
[IDW licensing terms](../README.md#idw-licensing-inventor-kit) before commercial
use, including internal business use, or redistribution with your application.
`cad2d-ir` itself remains MIT-licensed.

The IDW adapter consumes `inventor_kit.DrawingDocument` (the saved sheet display
that Inventor wrote into the file). `convert_idw_file_to_ir` reads the file with
`inventor_kit.read_drawing_file`; `idw_document_to_ir` accepts an already-read
document so callers that also need the image bytes read the file once. Nothing is
reprojected or regenerated and no referenced IPT/IAM file is opened.

| IDW display item | IR mapping | Fidelity handling |
| --- | --- | --- |
| `polyline` (2 points) | `LINE` | direct; repeated closing point removed |
| `polyline` (3+ points) | `LWPOLYLINE` | closed when the last point repeats the first; splines arrive pre-sampled from the parser |
| `curve` (affine ellipse arc `C + u cos t + v sin t`) | `CIRCLE` / `ARC` / `ELLIPSE` | the XY projection of a 3D circle is generally a skewed ellipse; a 2x2 SVD recovers the principal axes and the parameter range is recovered numerically. Edge-on projections (minor axis ~0) become `LINE` with an `approximation` record |
| `curve` with `filled: true` | solid `HATCH` | the arc closes along its chord; the loop is sampled with `curve_segments` |
| `triangles` | solid `HATCH` per triangle | filled arrowheads and similar saved fills |
| `text` | `TEXT` | cap-height candidate becomes `height`; rotation from the direction vector; multi-line strings split into one entity per line (1.2 x height); AIGDT `n`/`x` map to U+2300/U+21A7; mirrored up vectors are recorded, not applied |
| `image` | none | placements (origin, u, v in mm) and image descriptors stay in `source.metadata.idw`; raster-only views are diagnosed |

Coordinates are Inventor's internal units, which are centimetres for every
observed file (A-series and ANSI sheets match exactly). The adapter multiplies by
`unit_scale` (default 10) and reports `IDW_UNITS_ASSUMED_CM` with the matched
paper size. Coordinates are paper space with view scales already applied, so
DXF output is the sheet at 1:1. Multiple available sheets are tiled along +X with
a gap of `sheet_gap_ratio` times the widest sheet (`IDW_MULTISHEET_TILED`);
sheets without a decodable display are skipped (`IDW_SHEET_UNAVAILABLE`) and a
document without any decodable sheet raises `ImporterError` naming the segment
major. Elements lying entirely outside the sheet (unclipped projected curves)
are dropped with `IDW_OUT_OF_SHEET_DROPPED`.

Style handling: entity colors come from stored RGBA values (most items inherit
an unknown layer color and stay unset), stored line widths become
`lineweight_mm`, dash arrays become `IDW_LTYPE_nnnn` linetypes with nominal
millimetre patterns, and font families become `IDW_<family>[_BOLD][_ITALIC]`
text styles. Parser-side omissions (`hidden_by_stored_attribute`,
`display_type_not_decoded`, ...) and unresolved style reasons are forwarded as
counted diagnostics; `inventor-kit` document diagnostics are forwarded as
`IDW_DRAWING_WARNING`. Supported segment majors are those of the installed
`inventor-kit` (23, 24, 26, 28, 29 and 31 in 0.6.0).

`ImportOptions.entity_provenance=False` omits per-entity `source`/`metadata`
for render-only imports of large drawings.

## PDF adapter

The PDF adapter reads a vector PDF's page objects natively through PDFium
(`pypdfium2`); nothing is rasterised. A plot keeps geometry and pen attributes but
not CAD structure, so this is the one importer that infers structure. Every
inference is disclosed by a `PDF_*` diagnostic and counted in `statistics`
(`bezier_arcs`, `polyline_arc_refits`, `splines`, `fill_as_line`, `flat_fill_as_line`, `text_runs`,
`dashed_lines_rebuilt`, `inferred_layers`, `images`, `paper_scale`). `convert_pdf_file_to_ir` reads a file;
`pdf_document_to_ir` accepts an open `pypdfium2.PdfDocument`.

| PDF object | IR mapping | Fidelity handling |
| --- | --- | --- |
| stroked straight segments | `LINE` (one or two segments) / `LWPOLYLINE` (three or more, `closed` from the path) | direct |
| cubic Bezier shaped like a circular arc (control distance `4/3 tan(t/4) r`) | `ARC`; consecutive pieces merged; a full turn is a `CIRCLE` | fit checked at 0.02 mm; counted in `bezier_arcs` |
| other cubic Beziers | `SPLINE` degree 3 with Bezier knots | exact |
| polyline tracing a circle (six or more similar segments turning evenly, within 0.02 mm) | `ARC` / `CIRCLE` | `PDF_POLYLINE_ARC_REFITTED` |
| closed stroked shape smaller than 0.1 mm (a plotted point marker) | `POINT` at its centre | `PDF_POINT_FROM_TINY_SHAPE` |
| filled path | solid `HATCH`; a thin rectangle (at most 1 mm wide, four times longer) becomes a `LINE` with that lineweight; an outline without area (two points) that is not also stroked becomes a hairline `LINE` (`lineweight_mm` 0), because a fill without area paints its boundary one pixel wide | curves flattened at 0.05 mm (`PDF_HATCH_FLATTENED`); `PDF_FILL_AS_LINE`; `PDF_FLAT_FILL_AS_LINE`; many small filled curve shapes raise `PDF_TEXT_AS_OUTLINES` |
| stroke width, stroke/fill colour | `lineweight_mm`, `color` (`#RRGGBB`) | paper width in millimetres |
| dash array | `tables.linetypes` entry named by class (`DASHED`, `DOT`, `DASHDOT`, `CENTER`, `DIVIDE`, `PHANTOM`, `PDF_DASH`; `_2`, `_3` when patterns differ) | pattern in paper millimetres |
| `/OC` marked content | layer named after the optional content group; other objects on layer `0` | `PDF_LAYERS_FROM_OCG`; visibility expressions are not evaluated. Without any group the layers are inferred (below) |
| rectangular clip | applied exactly to lines, polylines, arcs and circles; objects entirely outside are dropped | `PDF_CLIPPED_OUT`; other clip shapes keep objects whole (`PDF_CLIP_APPROXIMATED`) |
| text (PDFium text page) | `TEXT` per glyph run: insert at the first glyph origin, rotation and width factor from the text matrix, `style` `PDF_<font>` | height is the measured capital/digit height for axis-aligned Latin text, the em size for CJK text, else 0.72 em; invisible text (render mode 3) is skipped (`PDF_TEXT_INVISIBLE_SKIPPED`) |
| image | `IMAGE` placement with pixel size in metadata; `embed_images=True` embeds PNG data up to 16 Mpx. A mirrored placement starts at the far end of the row axis and its embedded rows are reversed, so it shows as on the page (`metadata.pdf.mirrored`) | `PDF_IMAGE_PLACEHOLDER` / `PDF_IMAGE_TOO_LARGE` |
| form XObject | recursed with its matrix (16 levels) | `PDF_FORM_DEPTH_EXCEEDED` |
| shading, annotation | skipped | `PDF_UNSUPPORTED_OBJECT`, `PDF_ANNOTATIONS_SKIPPED` |

Coordinates are paper millimetres from the lower-left corner of the page as
displayed: `/Rotate` and `/CropBox` are applied (`PDF_PAGE_ROTATED`). Several
pages are laid out along +X with a gap of a tenth of the widest page
(`PDF_PAGES_TILED`); `pages=[...]` selects 1-based pages, and the page sizes,
offsets and object counts stay in `source.metadata.pdf.pages`.

`scale="auto"` (default) recovers the plot scale with `cad2d_ir.paper_scale`: each
number that reads as a dimension value is paired with the extension lines on both
sides of its dimension line, the ratio value/span is the scale, and the densest
cluster within 3 % wins. When at least four pairs and a quarter of the numeric
texts agree, the drawing is scaled to model millimetres, `header.linetype_scale`
keeps the dash lengths on paper, and `PDF_SCALE_ESTIMATED` reports the label
(`1:50`); otherwise the drawing stays in paper millimetres (`PDF_SCALE_UNKNOWN`).
When the dimensions do not settle it, the scale a title block states is taken
(`paper_scale.labelled_scale`): a text that names the scale (`SCALE 1:50`,
`縮尺 1/100`, `尺度 2:1`) or a bare ratio with such a word in a cell close by.
A label on a single view (`S=1:2`) is not used, and labels that disagree are
not either. `PDF_SCALE_FROM_TITLE_BLOCK` reports it, with
`paper_scale.method` `"title_block"` (`"dimensions"` for the estimate).
`scale="none"` keeps paper millimetres; a number applies that factor
(`PDF_SCALE_APPLIED`). `header.metadata.pdf.coordinate_space` says which, and
`paper_scale.known` is true whenever the scale is known, also when it is 1:1
and nothing had to be scaled.

A printer driver draws a dashed line as its dashes, each one a stroke of its
own, and writes no layers. Two passes put that structure back
(`cad2d_ir.importers.pdf_structure`), each with a switch on
`convert_pdf_file_to_ir`:

- `rebuild_dashes=True`: strokes of one pen that lie on one straight line with
  even gaps become a single `LINE` with a linetype that carries the measured
  pattern in paper millimetres (`PDF_DASHED_LINES_REBUILT`, statistics
  `dashed_lines_rebuilt` and `dash_pieces_joined`, `metadata.pdf.dash_pieces`
  on the line). Plain dashed lines, chain lines (long, short) and double-chain
  lines (long, short, short) are read; the long dash of a chain line differs
  from part to part of a centre line and is not compared. The end dashes may
  be cut or stretched, a dash may be drawn in parts end to end, and dashes
  merged where dashed lines cross are tolerated. Left alone: fewer than three
  pieces, uneven gaps, long pieces with only two gaps (a line broken by
  labels), a single short piece between two lines unless the line is
  horizontal or vertical and the piece small, strokes that other strokes
  start from (lettering drawn as lines) and rows of strokes right beside each
  other (shapes filled with scan strokes). Dashed arcs and circles are not
  joined.
- `infer_layers=True`: when the PDF has no optional content groups, text goes
  to layer `TEXT`, fills to `FILL`, images to `IMAGE`, and strokes to
  `<linetype class>_<width in mm>` such as `LINE_0.25` or `CENTER_0.13`, with
  `_<RRGGBB>` appended when the strokes have several colours
  (`PDF_LAYERS_INFERRED`, statistics `inferred_layers`). Above 24 layers the
  colour, and then the width, is left out of the names.

`statistics.short_strokes` counts the straight strokes under 1 mm against
`statistics.strokes` (lines, polylines, arcs and circles, before the dashes are
joined). A plot whose text was drawn as lines has thousands of them and no
`TEXT`.

Provenance: `source.id` is `page:object index` (nested forms as `3/1`),
`metadata.pdf` keeps the page, the optional content group, the fill rule, the
font and the font size. Exact duplicate lines, arcs and circles, which plotters
emit for thick strokes, are removed (`PDF_DUPLICATE_REMOVED`). Elliptical arcs
stay splines, glyph outlines are not recognised as text, and blend modes and
soft masks are ignored.

## EXB adapter

`convert_exb_file_to_ir` / `exb_document_to_ir` read a CAXA CAD (电子图板)
drawing through `ezexb` (`cad2d-ir[exb]`), always in `ezexb`'s partial mode
and with resource budgets raised far above its defaults
(`cad2d_ir.importers.exb.DEFAULT_PARSE_BUDGETS`; pass an `ezexb.ParseOptions`
as `parse_options` to change them). `ezexb` 0.1 decodes five observed product
builds (`10.0.0.0000`, `11.7.0.5203`, `15.0.0.5681`, `16.4.0.13104`,
`18.0.0.18159`); any other build raises `ImporterError` ("Unsupported EXB
product build …"), as do compound documents without EXB streams.

A file written before the compound-document format (signature
`CaxaEbForWindows`, CAXA 2005 and earlier) is read with `ezexb`'s legacy
profile (`ezexb` 0.3.3 or later; `EXB_LEGACY_FORMAT`). It has one model space
in which blocks, dimensions, tables and hatches are already flattened into
`LINE`, `CIRCLE`, `ARC`, `LWPOLYLINE`, `POINT` and `TEXT` / `MTEXT`; there are
no `INSERT`, `DIMENSION` or `HATCH` entities, no paper and no drawing scale
(`paper_scale` is 1). Colours, linetypes, widths and text (alignment, rotation,
fit-to-box, style) map as in the table below; `ezexb` resolves the legacy
palette and line styles, and the value a flattened member inherits from its
group (ByBlock) is written on the entity. `EXB_PARTIAL_READ` is reported only
when drawing content was lost (bytes that are not a readable record, a missing
table); fields that are not decoded behind kept geometry (dimension values,
table data, spline and ellipse definitions, whose stored sample points become
an `LWPOLYLINE`) are listed in `EXB_LEGACY_FORMAT`'s `details.notes`. A container
version `ezexb` does not read raises `ImporterError` ("Unsupported legacy EXB
container version …").

| EXB | IR | Notes |
| --- | --- | --- |
| first space (`model` / `Paper1`, id -7) | `entities` | the fullest space is promoted when the first is empty (`EXB_LAYOUT_PROMOTED`); further spaces become `layouts` (`EXB_LAYOUTS_PRESERVED`) |
| stored coordinates | millimetres at real size | `EXB_UNITS_ASSUMED_MM`; `header.metadata.exb.paper_scale` is the drawing scale (1:3 is `3.0`, 2:1 is `0.5`) and `header.metadata.exb.paper` the sheet measured from the `*FRAME…` block (`EXB_PAPER_DETECTED`) |
| POINT | `POINT` | |
| LINE / CIRCLE / ARC | `LINE` / `CIRCLE` / `ARC` | arc direction from the basis handedness and the sweep sign; an arc or circle whose stored basis vectors are scaled or not perpendicular is read as CAXA draws it (the stored radius, starting along the stored X vector; `EXB_CURVE_BASIS_NORMALIZED`, needs `ezexb` after 0.3.3) |
| construction line | `LINE` | unbounded in the drawing: drawn across the extent of the other entities of its space or block and the sheet frame (`EXB_CONSTRUCTION_LINE_CLIPPED`) |
| POLYLINE | `LWPOLYLINE` with bulges | segment widths dropped (`EXB_POLYLINE_WIDTH_DROPPED`); a zero stored normal is the XY plane (`EXB_CURVE_BASIS_NORMALIZED`) |
| 3D polyline | open `LWPOLYLINE` | the XY coordinates of the stored vertices, joined by straight segments, as CAXA shows the polyline in the drawing; Z is left out (`EXB_POLYLINE_3D_PROJECTED` when a vertex leaves the XY plane) and the stored vertices are in `metadata.exb.polyline_3d.vertices_stored`. Vertices above the same point become one; a polyline without any extent in XY is skipped. Needs `ezexb` 0.3.5 or later |
| TEXT | `TEXT`, or `MTEXT` when it has `\P` or formatting | height = stored height × drawing scale; alignment codes 0 to 8 on a 3×3 grid (0 top-left … 8 bottom-right) and 9 to 11 on the baseline of a text of one line, at its left end, its centre and its right end (`valign` `baseline`; an `MTEXT`, which has no attachment on a baseline, is attached at its bottom, where its last baseline is). The twelve codes were verified against the CAXA viewer. A code the importer does not know is read as top-left, and so is a text of several lines with 9 to 11, which is how CAXA draws an attribute of two lines with code 9 (`EXB_TEXT_ALIGNMENT_ASSUMED` for both, but not for that attribute); `%c %d %p %x`, tolerance escapes and the height code inside a stack (`\S\H0.7x;2^;`) normalised, and the width factors and fonts CAXA gives Latin and CJK characters (`\W0.8^0.7;`, `\W^0.8;`, `\fArial^SimSun||;`) written as DXF codes, `\A3;` removed (`EXB_TEXT_ESCAPE_NORMALIZED`; `cad2d_ir.mtext.mtext_dxf_codes`), roughness symbols dropped (`EXB_TEXT_SYMBOL_DROPPED`); attribute texts are plain text with the width code as `width_factor`; fit-to-box texts get a `width_factor` (`EXB_TEXT_FIT_WIDTH_FACTOR`) |
| INSERT with attached attributes | `INSERT` with `attribute_texts` | attribute texts are in the INSERT's coordinate system. An attribute is a plain text: one whose stored text has inline codes or several lines loses the codes, and carries an alignment for the codes 9 to 11 only (one line on its baseline, several lines top-left); with another code it has none |
| attribute definition | `TEXT` / `MTEXT` in a space, nothing in a block definition | in a space CAXA displays the definition itself, by its stored text, which is its tag: it becomes a text with the place, height, rotation, alignment and style of that stored text, whatever the attribute mode says about showing attribute values (`EXB_ATTRIBUTE_DEFINITIONS_DRAWN`; `source.kind` is `AttributeDefinition`, and tag, prompt and default value are in `metadata.exb.attribute_definition`). Inside a block definition it is a template that CAXA does not draw (`EXB_ATTRIBUTE_DEFINITIONS_SKIPPED`): a block reference shows the values of its own attributes |
| HATCH / SOLID | `HATCH` (`solid` for SOLID) | boundary curves sampled (`EXB_HATCH_BOUNDARY_SAMPLED`); pattern name, angle, scale and line definitions kept in `metadata.exb.hatch` (`EXB_HATCH_PATTERN_PRESERVED`); a block's attached SOLID becomes a solid HATCH in the block (`EXB_BLOCK_SOLID_ATTACHED`) |
| NURBS | `SPLINE` | weights only when they differ from 1 |
| ELLIPSE | `ELLIPSE` | major axis = x axis rotated by the stored rotation (`EXB_ELLIPSE_AXES_ASSUMED`) |
| Dimension (linear, diameter, radius, leader, angular, three-point angle) | `DIMENSION` with `definition.block` | the cached presentation (lines, arcs, arrow solids, block arrowheads as `INSERT`, text) goes into a `*EXB_D<id>` block; `definition.measurement`, `text`, `points.location` / `text_midpoint` and the stored fields in `source_geometry`; semantics not decoded (`EXB_DIMENSION_FROM_CACHE`). The leader type is `GENERIC` |
| Symbol (roughness, geometric tolerance, datum, section marker), part number, table, BOM table, and any record `ezexb` returns as `CachedDisplay` (a symbol or table of another save version, a 3D view, an array, an unknown class) | `LINE`, `ARC`, `CIRCLE`, `LWPOLYLINE`, `TEXT` / `MTEXT`, solid `HATCH`, `INSERT` | the display records CAXA cached with the entity, exploded into the entity list (`EXB_CACHED_DISPLAY_EXPLODED`): each record keeps its own layer, explicit colour, width and linetype, a ByBlock value is the entity's, a hidden record or entity is `visible: false`; `source` names the entity. Values, table cells and associations are not decoded |
| Layer / Linetype / TextStyle | tables | layer colour from the stored COLORREF, width flag 2 = stored millimetres, 3–6 = preset (`EXB_LINE_WIDTH_PRESET`); `pattern_mm` = dashes × scale; `font` = the CJK font name |
| viewport of a layout | skipped | the window of a layout onto the model has no geometry of its own; the model entities and the entities of the layout are unaffected (`EXB_LAYOUT_VIEWPORT_SKIPPED`, in a drawing with more than one space) |
| other records `ezexb` cannot decode and that carry no cached display records (images, embedded objects) | skipped | `EXB_UNSUPPORTED_ENTITY` per record type GUID, with their number in `details.count`; `EXB_PARTIAL_READ` once per document |

Explicit entity colours are the low 24 bits of the stored value read as a
COLORREF (`0x00BBGGRR`); ByLayer and ByBlock colours, widths and line types are
left to the layer, except a ByBlock value `ezexb` resolved for a flattened
member of a legacy group. Entity ids are `EXB_E…`; `source.metadata` keeps the record
type GUID, block id and stream path and `metadata.exb` the raw attribute values
when `entity_provenance` is on.

## SXF adapter

The SXF adapter parses either SFC or AP202/P21 and consumes `ezsxf.build_drawing()` (the private `ezsxf._drawing` entry point on ezsxf before 0.3.1). No DXF text is produced or reparsed.

| SXF drawing primitive | IR mapping | Fidelity handling |
| --- | --- | --- |
| two-point path | `LINE` | direct |
| other path | `LWPOLYLINE` | SFC curve source kinds carry `approximation`; P21 paths disclose the flattening boundary |
| fill with outer/inner rings | solid `HATCH` | holes retained |
| text | `TEXT` / `MTEXT` | layer, RGB color, line width, font, anchor and angle retained; `width_factor` is the stored box width against the character cells of the text (one cell, as wide as the text is high, for a full-width character, half a cell for a half-width one), and the width itself is in `metadata.sxf.width` |
| marker/symbol insertion point | `POINT` | code, scale, and symbol name retained |
| SFC dimension feature | semantic `DIMENSION` | native feature plus grouped rendered world-space paths/text retained |

Line types keep their SXF name (`dashed`, `chain`, a user-defined name, ...). Predefined ones get the SXF Ver.3.1 reference pitches as `pattern_mm`; user-defined ones get the pitch list of their `user_defined_font` feature, which only SFC exposes. Lengths are millimetres on the sheet.

SFC `typed_features` allow dimension kinds and source curve kinds to be recovered. P21 currently exposes generic STEP entities but no equivalent typed feature model, so the adapter preserves rendered primitives and emits `SXF_P21_SEMANTICS_FLATTENED`. Externally defined hatch/symbol limitations reported by `ezsxf` are forwarded as diagnostics.

### Sheet and partial drawings

`ezsxf` flattens every compound-figure placement into sheet coordinates, so
`entities` is the drawing as it appears on the paper (millimetres, origin at
the lower-left corner of the sheet). The sheet and the partial drawings are
kept so that a writer can put the entities back at their original scale:

- `header.metadata.sxf.sheet` is the drawing sheet: `name`, `sheet_type` (0-4 =
  A0-A4, 9 = FREE), `paper` (`"A3"`, ..., `"FREE"`), `orientation`
  (`"landscape"` / `"portrait"`) and `width_mm` / `height_mm`. SFC reads it
  from `drawing_sheet_feature`; P21 from `DRAWING_SHEET_REVISION` (its name,
  `A3_horizontal` for example), the `PLANAR_BOX` of the sheet and the
  `DRAUGHTING_TITLE` of the drawing. It is absent when the file has no sheet.
- `header.metadata.sxf.partial_drawings` lists the partial drawings placed on
  the sheet (compound figures of kind 1, the mathematical system, and kind 2,
  the geodetic system; drawing groups and parts are not listed): `name`,
  `coordinate_system` (`"mathematical"` / `"geodetic"`), the placement
  `position` (sheet mm), `angle_deg`, `ratio_x` / `ratio_y`, and
  `scale_denominator` (100 for 1:100) when both ratios are equal;
  `entity_count` says how many entities were rendered through it. A local
  point `p` of the partial drawing appears on the sheet at
  `position + R(angle) * (ratio_x * p.x, ratio_y * p.y)`.
- `metadata.sxf.partial_drawing` on an entity names the partial drawing it was
  rendered through (also through nested groups and parts inside it); entities
  drawn directly on the sheet have no such key. A part that is placed in more
  than one partial drawing cannot be attributed, so its entities carry no name
  and `SXF_PARTIAL_DRAWING_AMBIGUOUS` is reported.

`SXF_PARTIAL_DRAWING_FLATTENED` (info) states how many partial drawings and
entities were flattened this way.

## 3D side channel (`keep_3d`)

The IR is two-dimensional and the DWG/DXF importers project every entity to
XY. `ImportOptions(keep_3d=True)` makes them also return, outside the IR
document, what they had before projecting: `ImportResult.model3d` (and
`DxfToIrResult.model3d` for the DXF-specific API). The IR document, its
diagnostics and its statistics are byte-identical with or without the option.

The dictionary (`cad2d_ir.model3d.SIDE_CHANNEL_VERSION == 1`) holds:

- `curves`: `{"id", "layer", "source_id", "kind", "closed", "planar",
  "points": [[x, y, z], ...]}` in world coordinates, sampled with
  `ImportOptions.curve_segments` per full turn. Lines, arcs, circles,
  ellipses, lightweight/2D/3D polylines (bulges expanded), splines (evaluated,
  rational supported), leaders and multilines. OCS entities are mapped to
  world space with the DXF arbitrary-axis algorithm.
- `faces`: `{"id", "layer", "source_id", "kind", "triangles": [[[x, y, z] × 3],
  ...]}` from 3DFACE, SOLID/TRACE, polyface meshes, polygon meshes and the
  DXF MESH entity. Records the IR has no entity for carry `"id": null`.
- `inserts`: `{"id", "layer", "source_id", "block", "matrix"}` with a 4×4
  row-major world placement (`OCS · T(insert) · Rz(rotation) · S(scale) ·
  T(-base_point)`); MINSERT arrays are expanded into one record per cell
  (`"cell": [column, row]`).
- `solids`: `{"id": null, "layer", "source_id", "kind", "format", "data"}`, the
  ACIS data of a 3DSOLID, REGION, BODY or surface entity as the drawing stores
  it: `format` is `"sat"` (text) or `"sab"` (binary) and `data` is `bytes`.
  The importers do not interpret the data; an ACIS reader turns it into a
  shape, in the units of the drawing. `layer` is the layer name of the entity.
  From a DWG file the data is what ezdwg 0.24 or later hands over
  (`Document.acis_data()`); with an older ezdwg the list is empty. From a DXF
  file it is the text of the entity with the character substitution undone
  (lines joined by line feeds, UTF-8), or the binary data of the `ACDSDATA`
  section of a drawing of the 2013 format or later. An entity without readable
  data is not listed.
- `blocks`: the same lists for every block definition, in block space,
  plus `base_point`, under the IR block name.
- `unsupported`: counts per source kind of the 3D entities the importers do
  not turn into curves or faces (3DSOLID, REGION, BODY, surfaces, DWG MESH).
  An entity is counted here whether or not its data is in `solids`.
- `stats`: `curves_total`, `curves_3d` (curves that do not lie in a plane
  parallel to XY), `elevations` (distinct z levels of the ones that do),
  `faces` (triangles), `faces_3d` (the triangles that are not horizontal: a
  horizontal one, such as the `SOLID` of a dimension arrow, lies in the drawing
  like its curves), `levels` (distinct z levels of the planar curves and the
  horizontal triangles together), `inserts`, `unsupported`. `planar` on a curve means
  "constant z". `cad2d_ir.model3d.has_3d_content` tells whether any of this
  exceeds what the 2D drawing shows (non-planar curves, faces, unreadable
  solids, or more than one elevation).

`ImportOptions(keep_3d="stats")` collects the counts only: the side channel is
then `version`, `units`, `stats_only: true`, `unsupported` and `stats`,
without the lists, and the ACIS data is not read. The lists hold every curve
of the drawing as points, about as much memory as the IR itself, and most
drawings are flat; a caller that builds a model only for drawings with 3D
content can read the counts first and import again with `keep_3d=True` when
they call for one.

Paper-space entities are not collected. Text, dimensions, hatches, images and
points are not collected either. Known limits: ezdwg does not expose the
extrusion of DWG circles, arcs and lightweight polylines, so those stay in the
XY plane at their elevation; DWG `MESH` entities are not decoded by ezdwg and
are not counted.

The side channel is a transfer format for the importer's caller (a 3D viewer
builds a mesh from it), not part of the IR schema, and its compatibility
promise is weaker: fields may be added in minor releases, and the version
number changes when the shape changes.

## Validation gates

The implementation was exercised against the current local upstream corpora with strict parsing and IR schema validation:

- DWG: 55 files spanning AC1014 through AC1027; 143 decoded source entities, 139 top-level entities, two recovered block-body entities, and zero failures.
- DGN: three V7 2D files; 321 top-level IR entities and zero conversion failures. The V7 3D seed was rejected explicitly at the documented parser boundary.
- DGN V8: the ODA-authored GDAL fixture (53 drawable source entities across 14 kinds, 3D model); 43 strict-mode top-level IR entities plus 4 block-body entities in 2 blocks, zero conversion failures, and explicit skip diagnostics for the dimension anchor and the shared-cell instance.
- DWF: seven supported DWF 6 package/DWFx files; 24,360 IR entities and zero conversion failures. Standalone W2D 00.30 and 00.50 files were recognized and rejected explicitly as unsupported versions.
- MI: three byte-stable synthetic `ezmi2d` v0.2.0 fixtures cover direct geometry, UTF-8 text, fillet/B-spline geometry, generic dimensions, leaders, associative hatches, nested/shared parts, and two sheet occurrences. Plain MI and a test-created gzip BI envelope pass strict JSON Schema validation. These adapter fixtures do not expand `ezmi2d`'s documented format-family or corpus guarantees.
- IDW: inventor-kit 0.6.0 public regression inputs (segment majors 23, 24, 26, 28, 29 and 31; 10 decodable files, 13 sheets, about 50,000 display items including one 28,820-item sheet) plus 136 Inventor 2027 control drawings; 146 of 151 local inputs converted, every result passed strict JSON Schema validation with zero conversion failures and zero curve sampling fallbacks, and DXF re-import reproduced the entity kind counts. The remaining five inputs (three copies of the major21 VISE drawing and two holdout major31 resaves) have no decodable stored display in `inventor-kit` and raise `unsupported IDW profile`. Raster-only views are disclosed, not converted.
- SFC: 20 files; 46,305 source/typed features, 49,929 IR entities, 1,491 semantic dimensions, zero skipped entities, and zero failures.
- P21: 20 files; 538,130 generic STEP entities, 57,094 IR entities, zero skipped entities, and zero failures.

Every successful DGN/DWF result and each MI fixture above also passed strict
JSON Schema validation. These are development corpus observations, not
format-wide coverage guarantees. The upstream corpora and parser versions
should be rechecked when dependency bounds change.

## Adding another importer

An additional adapter should:

1. consume the parser's native public document model;
2. map entities directly into schema-supported IR entities;
3. attach drawing/entity provenance;
4. represent unavoidable approximations in `approximation` and diagnostics;
5. preserve unsupported semantics in metadata or emit an explicit skip diagnostic;
6. return source and converted entity counts;
7. keep its parser dependency in an optional extra and load it lazily;
8. add synthetic mapping tests plus a real-corpus validation gate.

Register the suffix and dispatch branch only after the adapter passes those gates. A parser-to-DXF-to-IR shortcut should not be used where it destroys dimensions, block semantics, or source metadata.

## HP-GL adapter

`cad2d-ir[hpgl]` maps the `ezhpgl` Rust plot model to separate paper-space
layouts in mm. See [the HP-GL contract](HPGL.md) for supported geometry,
source metadata, clipping/fill/text losses, page selection and resource limits.

## iCAD SX adapter

`convert_icad_file_to_ir` / `icad_document_to_ir` read the 2D drawing area of
an iCAD SX file (`.icd`) through `icadkit` (`cad2d-ir[icad]`, 0.3.10 or later
for the view placement records). The file must carry the `MOD0` … `MOD1`
signature (IEC 61850 and IronCAD also use `.icd`); versions whose view layout
icadkit has not qualified (V8L4 and later, V3L6) raise `ImporterError`
("Unqualified iCAD SX version …"). The 3D parts of the same file are read by
`cad3d-ir-icad`, not here.

| iCAD SX | IR | Notes |
| --- | --- | --- |
| `2d_view` placed by its record in the 2D global view | sheet composition | view-local mm × placement scale + placement origin (`ICD_2D_VIEW_PLACED`); a view without a record keeps its own coordinates with its header scale; several such views are laid out side by side by their saved extents only when those overlap (`ICD_2D_PLACEMENT_MISSING`, `details.layout` = `kept` / `tiled`) |
| vectors (type 12), surface-texture strokes (type 28) | `LINE`s | the segments from the saved point (view-direction marks, the strokes of a symbol) |
| underlined text (type 21 with a line item) | `TEXT` + `LINE` | the underline of view labels ("A-A", "Z矢視図") |
| the sheet | real-size millimetres | the sheet is divided by the dominant view scale (the one with most entities), `header.metadata.icd.paper_scale` (`ICD_2D_SCALE_APPLIED`); other scales keep their place but are not at real size (`ICD_2D_MIXED_SCALES`); the paper from the global view's extent or the geometry bounds is `header.metadata.icd.sheet` (`ICD_2D_SHEET_DETECTED`) |
| point / line / circle / arc | `POINT` / `LINE` / `CIRCLE` / `ARC` | arcs with a negative sweep are reversed to counter-clockwise; a full sweep becomes a `CIRCLE` |
| ellipse / elliptical arc (types 88, 89) | `ELLIPSE` | the saved semi-axes, axis rotation and parametric angles (the DXF convention); the longer axis becomes `major_axis`, negative sweeps are reversed |
| free curve (type 16) | `LWPOLYLINE` | a smooth interpolation (Catmull-Rom, six vertices per segment) through the saved knots (`ICD_2D_CURVE_AS_POLYLINE`); the segment coefficients of the smooth curve are not decoded |
| leader note (types 22, 34, 44) | `TEXT` per line, a solid `HATCH` arrowhead, `LINE`s, the balloon `CIRCLE` | the leader from the arrowhead tip to the elbow and the shelf (`ICD_2D_LEADER_AS_LINES`); balloons (type 34) add their circle; hidden alternative items are not drawn |
| symbol (type 212) | `POINT` / `LINE` / `ARC` / `TEXT` | the drawn items and text runs of the record (`ICD_2D_SYMBOL_ITEMS`); the member lists of groups carry no geometry |
| line information (type 224: P&ID and circuit lines, junction and connection marks, symbol instances) | `LINE` / `CIRCLE` / `ARC` / `TEXT` | the drawn items of the record, with the saved name in `metadata.icd.symbol`; records without framed items and motion-verification records (230–234) are counted as attribute records (`ICD_2D_ATTRIBUTE_RECORDS`) |
| text | one `TEXT` per line | placed at the saved line origin (bottom-left of the first cell), height × view scale, `width_factor` from the character pitch, style `ICD`; vertical writing is one `TEXT` per character (`ICD_2D_TEXT_VERTICAL_SPLIT`). Legacy CP932 runs (big-endian documents, V7L2–V7L5) read the same way |
| dimension (length, angle, diameter, radius, including the leader variant; chamfer dimensions as `GENERIC` with the chamfer size as `measurement`) | `DIMENSION` with `definition.block` | the drawn items (the saved arrowheads as solid `HATCH` triangles, dimension and extension lines, the dimension arc) and the value text go into a `*ICD_D<n>` block; hidden items (the measured circle, mirrored arrowheads, the second aux line of an angle) are not drawn. `definition.text`, `measurement` (the measured length, the angle in degrees or the radius / diameter) and `source_geometry` keep the saved fields; angle dimensions carry the two legs through the vertex as `p1`–`p2` and `p3`–`p4` and the arc point as `location` (`ICD_2D_DIMENSION_FROM_SAVED`, `ICD_2D_DIMENSION_PARTIAL` for unobserved layouts) |
| hatch | `LINE`s with `metadata.icd.hatch` | the parallel lines iCAD SX saved (`ICD_2D_HATCH_AS_LINES`); the boundary is not re-emitted |
| layer / line width / line style / colour | layer `"<n>"`, `lineweight_mm`, `linetype` | width codes map to provisional ISO widths (`ICD_2D_LINE_WIDTH_ASSUMED`; the flag bit `0x10` that V8 projected lines carry above the index is masked), style 2 / 3 / 4 to `DASHED` / `CENTER` / `PHANTOM` (`ICD_2D_LINE_STYLE_UNKNOWN` otherwise); palette indices stay in `metadata.icd` (`ICD_2D_COLOR_PALETTE`) |
| records icadkit does not decode | skipped | `ICD_2D_TYPE_UNSUPPORTED` with the count per raw type |

Entity ids are `ICD_E…`; `source` keeps the saved entity id, raw type, view
and byte range and `metadata.icd` the raw attribute codes when
`entity_provenance` is on. The fixtures in `tests/data/icad` are written with
icadkit's `DrawingWriter`; iCAD SX-authored drawings are run from a local
directory through `CAD2D_IR_ICAD_FIXTURES`.

## eDrawings adapter

`convert_edrw_file_to_ir` / `edrawings_document_to_ir` read an eDrawings
drawing (`.edrw`) through `edrawings-kit` (`cad2d-ir[edrawings]`, 0.2 or later).
The file must be an eDrawings container: a HOOPS Stream File (`;; HSF V…`), a
ZIP whose first entry is `eModel`, or the prefixed ZIP of older writers
(`is_edrw_signature`); anything else raises `ImporterError`. The parts and
assemblies of the same family (`.eprt`, `.easm`) are read by
`cad3d-ir-edrawings`, not here. Only the 2D sheet is drawn: the `3dmodel`
subtrees that hold the models the views project are skipped
(`EDRW_VIEW_3D_SKIPPED`). A view that stores no 2D line work beside its
`3dmodel` subtree — eDrawings projects the model when it opens such a file — has
no outline in the drawing and is reported (`EDRW_VIEW_NOT_PROJECTED`).

| eDrawings | IR | Notes |
| --- | --- | --- |
| `sheetN` segments under the root | model space + `layouts` | the first sheet with 2D geometry is the model space, further sheets are `layouts` in the millimetres of their own paper (`EDRW_SHEETS_AS_LAYOUTS`, `metadata.edrw.coordinates` is `paper`); the `Model` sheet the DXF/DWG Reader keeps beside the layouts is skipped when layouts exist (`EDRW_MODEL_SHEET_SKIPPED`). Sheet names come from the `name` option |
| `viewN` / `borderviewN` → `2dmodel` | sheet composition | points go through the chain of modelling matrices (row vectors, `p · M_node · … · M_root`); the `2dmodel` matrix of a SOLIDWORKS view carries its scale and offset (`EDRW_VIEW_PLACED`), the DXF/DWG Reader stores sheet coordinates directly |
| stored unit | millimetres | the drawing-plane profile of edrawings-kit (`EDRW_UNITS_FROM_PROFILE`), else the writer's `fit width` / `fit height` (metres, `EDRW_UNITS_FROM_SHEET`), else the unit whose extent best fills a standard paper (`EDRW_UNITS_ASSUMED`); `header.metadata.edrw.units` |
| the sheet | real-size millimetres | the model-space sheet is divided by the dominant scale of its own views (most entities; a scale within single precision of 1:n is taken as 1:n), `header.metadata.edrw.paper_scale` (`EDRW_SCALE_APPLIED`, `EDRW_MIXED_SCALES` for other scales on that sheet); the paper is the writer's sheet size with the orientation and origin of the drawn sheet (of the sheet format alone when a view reaches past the paper), or the smallest standard paper (ISO/JIS for millimetre drawings, ANSI/Arch for inch drawings) around the geometry, `header.metadata.edrw.sheet` (`EDRW_SHEET_DETECTED`) |
| visibility | shown / hidden | evaluated inside the sheet: writers save sheets other than the shown one (the DXF/DWG Reader: all of them) with everything off and eDrawings turns the shown sheet on; segments switched off inside the sheet (hole markers, view names, reference paths) are not drawn (`EDRW_HIDDEN_SKIPPED`) |
| line, polyline, poly_polyline | `LINE`, `LWPOLYLINE` | one `LWPOLYLINE` per part of a poly_polyline; the writer's 1 µm gap marks (lines shorter than 0.005 mm) are dropped |
| polygon | solid `HATCH` / closed `LWPOLYLINE` | filled when a segment inside the sheet turns faces on (`filled`: arrowheads, filled glyphs), otherwise an outline (`EDRW_POLYGON_AS_HATCH`) |
| circle, circular_arc (three points) | `CIRCLE`, `ARC` | the circle through the three points; arcs run counter-clockwise from the first to the third point |
| ellipse, elliptical_arc (centre and a point on each axis; arcs with a start and an end as fractions of a turn; read by edrawings-kit 0.2.5 and later) | `ELLIPSE` (`CIRCLE` / `ARC` when both axes are equal) | the two stored half-axes are taken as conjugate half-diameters, so an ellipse a view matrix mirrors or shears keeps its shape; an arc runs from its start to its end in the direction from the first axis to the second and wraps when the end is not after the start |
| marker | `POINT` | |
| text | `TEXT` | height from the `text_font` record in force (world-space and object-unit sizes are heights on the sheet, which eDrawings' writers store in both; points × 25.4/72), else 2.5 mm (`EDRW_TEXT_HEIGHT_ASSUMED`); the width tag early SOLIDWORKS writers put in front of a text (`<SWTS=0.050000>582TEXT`: the width the text takes and a three-digit code) is removed, the width kept in `metadata.edrw.stored_width`; the anchor is read with the convention eDrawings' writers use (`center_right` = the text lies to the right of the point, on its baseline; checked against the source DXF of the DXF/DWG Reader) and kept in `metadata.edrw.anchor` (`EDRW_TEXT_ANCHOR_ASSUMED`); the angle is the direction of the baseline the writer stores as the text's region (its start, the text position, and its end, through the same matrices as the position), so a text that runs up the sheet has `rotation` 90; a text without a region, or with a region that carries option bits, is horizontal; style `EDRW`, font name in `metadata.edrw.font` |
| `textasgeom` segments | `LWPOLYLINE`s | text the writer stroked into line work (the DXF/DWG Reader's default) stays geometry (`EDRW_TEXT_AS_GEOMETRY`) |
| dimensions | lines, arrowheads, text | eDrawings saves annotations as drawn; there are no editable `DIMENSION`s (`EDRW_DIMENSION_AS_LINES`) |
| colour / weight / layer | `color`, `lineweight_mm`, `layer` | from the segment name (`c<COLORREF>t<thickness>` of the DXF/DWG Reader, `color<aci>thickness<n>` of old writers) or the colour record of the geometry kind; white and black are colour 7; relative line weights above 1 map to millimetres (`EDRW_LINE_WIDTH_ASSUMED`); layers from the `layername` option (`layer-1` is layer `0`) |
| images, meshes, other kinds | skipped | `EDRW_ELEMENT_UNSUPPORTED` |

Entity ids are `EDRW_E…`; `source` keeps the kit's primitive and record ids and
the sheet when `entity_provenance` is on. `source.version` names the HSF version
and the writer (`eDrawings (HSF 19.10, DXF/DWG Reader AddIn (34.4.1.0003))`);
`header.metadata.edrw` has the units, the paper, every sheet with its role and
views, and the view scales. Streams edrawings-kit does not decode (an HSF
version without a syntax profile, such as 10.x) yield an empty document with
`EDRW_NO_GEOMETRY`.

The fixtures in `tests/data/edrw` are edrawings-kit's self-authored drawings
(project-authored DXFs exported by eDrawings 2026 SP4.1); eDrawings-authored
corpus files are run from a local directory through `CAD2D_IR_EDRW_FIXTURES`.

## DRA-CAD adapter

`convert_dracad_file_to_ir` / `dracad_drawing_to_ir` read a DRA-CAD drawing
through `ezdracad`'s best-effort reader (`cad2d-ir[dracad]`): MPZ, flat MPX, and
MPS and MPUW files saved without a password, in every record generation DRA-CAD
can save and in the one of its oldest part libraries. The container is
identified by content, including the compound files older releases saved
without a class identifier. A file saved with a password raises `ImporterError`
("Unsupported DRA-CAD file …"). The resource budgets are raised above
`ezdracad`'s defaults (`cad2d_ir.importers.dracad.DEFAULT_PARSE_LIMITS` and
`DEFAULT_READ_LIMITS`; pass `limits` and `read_limits` to change them). Objects
`ezdracad` does not decode are counted in `DRACAD_PARTIAL_READ`.

The file stores drawing coordinates, a drawing scale and a sheet. The adapter
converts what DRA-CAD draws:

| DRA-CAD source | IR mapping | Notes |
| --- | --- | --- |
| line, 3D line | `LINE` | a 3D line is projected to XY (`DRACAD_3D_PROJECTED`) |
| 3D polyline, face in space with holes | `LWPOLYLINE` | the edges, projected to XY; the surface of a face is not filled, since the faces of a model seen from above would cover each other |
| camera, light | left out | they are no part of what is drawn |
| circle, arc | `CIRCLE`, `ARC` | |
| ellipse, elliptical arc | `ELLIPSE` | the longer radius becomes the major axis |
| point | `POINT` | the marker type is in `metadata.dracad.point_type`: 1 dot, 2 cross, 3 diagonal cross, 4 circle, 5 square, 6 circle with cross, 7 square with cross, 8 asterisk, 9 triangle, 10 to 12 the filled circle, square and triangle; 0 follows a setting of DRA-CAD, which draws a dot |
| text | `TEXT`, or `MTEXT` for several lines | cell height as `height`; a stored character advance becomes `width_factor` (one cell per full-width character, half a cell per half-width one); sizes given on the output sheet are multiplied by the drawing scale |
| polyline of lines and arcs | `LWPOLYLINE` with bulges | members that are not one path are drawn separately (`DRACAD_POLYLINE_EXPLODED`) |
| quadratic and cubic spline, Bezier curve | `LWPOLYLINE` with `approximation` | through the points `ezdracad` evaluates (`DRACAD_CURVE_APPROXIMATED`) |
| fill of a circle, ellipse, polyline or region | solid `HATCH` before the outline | colour as `#RRGGBB`, or `#RRGGBBAA` with a transparency; `metadata.dracad.fill` is `true`; a region lists its holes as loops with `is_outer: false` |
| named area (a room, a site) | its fill, its outline and the `TEXT` of its label | |
| gradation hatch | solid `HATCH` bands | the bands of one colour each that DRA-CAD saved for it |
| dimension | `DIMENSION` with `definition.block` | the block holds the lines, arcs, arrowheads and text DRA-CAD saved (`DRACAD_DIMENSION_FROM_PACKAGE`) |
| leader, hatch | their saved geometry | `LINE`, `LWPOLYLINE`, `TEXT` and arrowhead shapes; a hatch of a named pattern is the lines DRA-CAD drew for it |
| arrowhead | `LINE`, `LWPOLYLINE`, `CIRCLE` or solid `HATCH` | by its type; the tip is the stored position; a one-sided head stands on the left of its direction, and on the right when it points anywhere from straight up over left to straight down |
| block reference, block definition | `INSERT`, `tables.blocks` | |
| image | `IMAGE` with `href` | lower-left corner and drawn size; no pixels (`DRACAD_IMAGE_REFERENCED`) |
| picture pasted from the clipboard as a bitmap | `IMAGE` with `data` | the bytes of its bitmap file as `image/bmp`, at the rectangle DRA-CAD draws it in (`DRACAD_PASTED_PICTURE_EMBEDDED`) |
| any other object pasted from another program (a metafile picture, a table of a spreadsheet) | left out | only its own program can draw it (`DRACAD_PASTED_OBJECT_SKIPPED`) |
| reference to another drawing, laid under this one or placed as a part | left out | `DRACAD_EXTERNAL_REFERENCE_SKIPPED` |
| sheet with its windows onto the model | `layouts` | see below (`DRACAD_LAYOUT_SHEETS`) |

A dimension, a leader and a hatch are stored as a definition and as a package of
the geometry DRA-CAD drew for it. The package is converted and the definition is
kept only as `definition.source_geometry` of a dimension. A definition without a
package draws nothing in DRA-CAD and is left out (`DRACAD_DEFINITION_NOT_DRAWN`).

Layers are named by their name, or by their three-digit number when they have
none (`001`), as DRA-CAD's own DXF export names them; only layers that are named
or used are listed. A layer keeps its visibility and whether it is printed.
Line types are `CONTINUOUS` and `DRACAD_LT02` … `DRACAD_LT32` with the stored
dash and gap lengths, which are millimetres on the output sheet:
`header.linetype_scale` is the drawing scale. Line widths come from the width
table of the file. A colour is the RGB value of its palette entry; white and
black lines and texts are ACI 7, the colour that contrasts with the background,
as DRA-CAD draws them, while a fill keeps its RGB value.

DRA-CAD paints the last object of the file first. The entities are listed in
the reverse of the stored order, so that a later IR entity is drawn over an
earlier one.

A text can hold fields that DRA-CAD replaces when it draws. The adapter prints
what the drawing says (`DRACAD_TEXT_FIELD_FILLED`): `{TCODE:DrawingName}` and
`{TCODE:FileName}` the file name without and with its extension,
`{TCODE:Comment}` the comment of the drawing, `{TCODE:PaperSizeName}` and
`{TCODE:PaperOrientation}` the paper, `{TCODE:PaperScale}` and
`{TCODE:DrawingScale}` the scales as `1:100`, and `{PSET:name}` a value of the
property set of the drawing. A cut after the name (`@"L4"`, `@"R3"`, `@"M6"`,
`@"M2,3"`) keeps a part of the value. A name DRA-CAD does not know prints as
`{ERR:name}`, as in DRA-CAD. Fields for the user, the licence, dates, the
folder and the file size take their value from outside the drawing and are
left empty (`DRACAD_TEXT_FIELD_UNRESOLVED`); a text that then holds nothing is
left out. The file name is that of `path`; pass `source_name` when `path` is a
copy under another name. With `entity_provenance`,
`metadata.dracad.stored_text` keeps the text as stored.

A drawing can hold sheets next to its model. Each becomes one entry of
`layouts`, named by its name, with its paper, the entities drawn on it in
millimetres, and its windows onto the model as viewports: `center`, `width`
and `height` on the sheet, `view_center`, `view_height` and `rotation` for the
part of the model they show. `entities` is the model. A window whose outline is
not a rectangle is left out (`DRACAD_VIEWPORT_SKIPPED`).

When the drawing is printed with the pen width of each colour, `lineweight_mm`
is that pen width instead of the width of the object, and
`header.metadata.dracad.width_by_color` is `true`.

`header.metadata.dracad` has the container (`format`), the record generation
(`marker`), `paper_scale` (the drawing scale denominator) and `paper` with the
sheet size in millimetres and its `extent` in drawing coordinates, the
`comment` of the drawing, and `stated_scale` when the scale the drawing states
differs from `paper_scale`: a title block drawn at full size for drawings at
1:100 has `paper_scale` 1 and `stated_scale` 100. Entity ids
are `DRA_E…`; with `entity_provenance` each entity keeps the record it came
from in `source` and its stored attribute numbers in `metadata.dracad`.

The fixtures in `tests/data/dracad` are `ezdracad`'s independently authored
payloads; drawings saved by DRA-CAD are run from a local directory through
`CAD2D_IR_DRACAD_FIXTURES`.

## Tfas adapter

`convert_tfas_file_to_ir` / `tfas_document_to_ir` read a CADWe'll Tfas drawing
(TFS, TFX) or template (TFT) through `eztfas` (`cad2d-ir[tfas]`). The file is
identified by content. The resource budgets are raised above `eztfas`'s
defaults (`cad2d_ir.importers.tfas.DEFAULT_PARSE_LIMITS`); pass `limits` to set
your own. Sheets and shapes `eztfas` does not read are counted in
`TFAS_PARTIAL_READ`.

A Tfas drawing is a stack of sheets. The sheets belong to layouts: the model,
and print layouts that show the model through windows. The adapter converts
the drawing of the model layout, as Tfas shows it:

| Tfas source | IR mapping | Notes |
| --- | --- | --- |
| sheet of the model layout | layer named after the sheet | a sheet that was not displayed when the drawing was saved is a hidden layer (`TFAS_SHEETS_AS_LAYERS`); a sheet without a name is `Sheet<n>`, and a name used twice gets ` (2)` |
| sheet of a print layout | not converted | `TFAS_LAYOUT_SHEETS_SKIPPED` lists the names |
| line | `LINE` | from every nesting level of a figure: pipes, ducts, placed parts, dimensions |
| arc | `ARC` | counter-clockwise from its start point to its end point |
| circle | `CIRCLE` | |
| polyline, polygon | `LWPOLYLINE` | |
| ellipse, elliptical arc | `ELLIPSE` | the longer axis first |
| text | `TEXT`, or `MTEXT` for several lines | `height` is the height of a character cell; a cell that is not square becomes `width_factor`. A size given on paper is multiplied by the drawing scale. The font is a text style |
| solid fill of a polygon | solid `HATCH` | `#RRGGBB`; `metadata.tfas.fill` is `true`. All fills come first in `entities`: Tfas paints them behind the lines of every sheet |
| shape whose outline is stored as not drawn | not converted | construction geometry, another representation of a part, the end of a pipe or duct that continues in the next part (`TFAS_HIDDEN_SHAPES_SKIPPED`) |
| point | not converted | a point marks a reference position of a figure (`TFAS_POINTS_SKIPPED`) |
| vertex list of the 3D model | not converted | `TFAS_3D_GEOMETRY_SKIPPED` |

Coordinates are the ones the file stores, in millimetres: millimetres on
paper multiplied by the drawing scale, for every sheet. `header.metadata.tfas`
has the drawing scale (`paper_scale`, 50 for 1:50), the paper (`paper`, with
its size in millimetres and its `extent` in drawing coordinates), the
discipline the drawing was saved in and the list of all sheets with their
layout and state.

Tfas has layers of its own inside a sheet. With `entity_provenance`,
`metadata.tfas.layer` of an entity is the name of its Tfas layer. The shapes
of a Tfas layer that was not displayed when the drawing was saved go to a
hidden layer named `sheet / layer` (`TFAS_HIDDEN_LAYERS`).

A shape has the colour, the line type and the line width it carries itself or
takes from its Tfas layer. An indexed colour is an ACI number and a colour
given as red, green and blue is `#RRGGBB`; a black line is ACI 7, the colour
that contrasts with the background. Where neither the shape nor its layer
names a value, Tfas chooses one as it draws; such an entity has no `color` or
`linetype` and takes the defaults of the IR layer, colour 7 and a continuous
line (`TFAS_ATTRIBUTES_DEFAULTED`). Line widths are millimetres on paper.

Line types are named after the DXF line types of the same look: `DASHED`,
`HIDDEN`, `CENTER2`, `PHANTOM2`, `DASHED2`, `CENTER`, `HIDDEN2` and `ZIGZAG`.
Their dash and gap lengths are millimetres on paper (`header.linetype_scale`
is the drawing scale) and are approximate. A zigzag line and a line type
whose pattern is not known (`TFAS_LINETYPE_PATTERN_UNKNOWN`) have no pattern
and are drawn as continuous lines.

The insertion point of a text is its lower left corner, the middle or the
right end of its lower edge, its centre or its upper left corner, as the file
says. An alignment that is not identified is taken as the lower left corner
(`TFAS_TEXT_ANCHOR_UNKNOWN`). A text in a font for vertical writing is laid
out horizontally (`TFAS_TEXT_VERTICAL_IGNORED`).

Colours, line types, line widths and Tfas layers need `eztfas` 0.1.0a3 or
later. With `eztfas` 0.1.0a2 the geometry and the texts are the same, every
shape takes the defaults of its layer and the shapes of hidden Tfas layers are
drawn (`TFAS_STYLES_UNAVAILABLE`).

Not converted: the symbols at the ends of grid lines, fills of building
elements, and the sheets of print layouts with their windows onto the model.

## Netcad NCZ adapter

`convert_ncz_file_to_ir` / `ncz_document_to_ir` read a Netcad NCZ drawing
through `ezncz` (`cad2d-ir[ncz]`). `limits` takes an `ezncz.ParseLimits`. With
`strict` the reader rejects records it does not know; without it they are
left out and counted (`NCZ_UNKNOWN_RECORDS_SKIPPED`).

An NCZ drawing is one model space in map coordinates, with libraries of named
definitions beside it. The adapter converts the model space:

| NCZ source | IR mapping | Notes |
| --- | --- | --- |
| layer | layer of the same name | the colour is the one the drawing gives the layer. A layer that was not displayed when the drawing was saved is a hidden layer (`NCZ_HIDDEN_LAYERS`); a name used twice, also in another case, gets ` (2)` |
| point | `POINT` | its name becomes a `TEXT` (see the names below) |
| line | `LINE` | |
| circle | `CIRCLE` | |
| arc | `ARC`, or `CIRCLE` for a full turn | counter-clockwise from its start angle |
| text | `TEXT` | `halign` is `left` and `valign` is `baseline`: the stored position is the lower left corner of the stored box of a text for every alignment code of the file |
| polyline, polygon, rectangle, map sheet, triangle | `LWPOLYLINE` | a first point stored again at the end of a closed path is left out. The name of a closed polygon becomes a `TEXT` (see the names below); the label of an open path, a rectangle or a map sheet is not drawn (`NCZ_LABELS_NOT_DRAWN`) |
| clothoid | `LWPOLYLINE` | the points `ezncz` samples; `approximation` records it |
| sampled curve | `LWPOLYLINE`, one for each drawn piece | two flagged samples in a row mark a gap |
| symbol | `INSERT` of a block `NCZ_SYMBOL_<library>_<code>` | the file names an external symbol library and a code and does not hold the shape. The block is a circle with a cross for a symbol of size 1 (`NCZ_SYMBOL_PROXY`) |
| insert of a definition | `INSERT` of a block built from the members of the definition | scales can be negative. An insert whose definition cannot be used is left out (`NCZ_INSERT_UNRESOLVED`) |
| smart object | not converted | plan notes, legends, scale bars (`NCZ_SMART_OBJECTS_SKIPPED`) |
| table cell or rule without a position | not converted | `NCZ_TABLE_ENTRIES_SKIPPED` |

Coordinates are kept as stored: X is the easting and Y the northing. The file
names no unit. They are taken as metres (`header.units` is `m`,
`NCZ_UNITS_ASSUMED`). Where the file says that its projection is geographic, or
a drawing of a few units lies inside the range of longitudes and latitudes and
names no projection, the coordinates are degrees and `header.units` is
`unitless` (`NCZ_GEOGRAPHIC_COORDINATES`). Elevations are left out
(`NCZ_ELEVATION_DROPPED`). `header.metadata.ncz` has the producer version, what
the file states about its coordinate system and the part of the drawing that
was on screen when it was saved.

`ezncz` reads whether a layer was displayed for drawings saved by Netcad 8. In
an older drawing every layer is shown (`NCZ_LAYER_STATE_UNKNOWN`). Where every
layer that carries geometry is stored as not displayed, the stored state does
not describe a view and all layers are shown (`NCZ_ALL_LAYERS_HIDDEN`).

The colour of an entity is an index into the palette of Netcad. `ezncz` knows
the colour of an index from the layer table of the drawing and from its own
table. Where it does not, the entity takes the colour of its layer
(`NCZ_COLOR_UNMAPPED`). Colours are `#RRGGBB`. Black and white are ACI 7, the
colour that contrasts with the background.

A line style with a simple pattern of dashes and gaps becomes the line type
`NCZ_LINE_<index>`, with the stored numbers as its lengths. Any other style is
a continuous line (`NCZ_LINE_STYLE_APPROXIMATED`).

A closed path can carry a mark that Netcad may paint it. What decides the
painting is not known, so only the outline is drawn (`NCZ_FILL_NOT_DRAWN`).

A point and a closed polygon can carry a name: a point number, a parcel
number. The file holds the name and no position for it, because Netcad writes
the names itself where its user asks for them. The adapter writes them as
`TEXT` entities after the other entities, on the layer and in the colour of
what they name (`NCZ_NAMES_DRAWN`):

| Name of | `TEXT` |
| --- | --- |
| a point | `halign` `center`, `valign` `baseline`; `insert` is a quarter of the height above the point |
| a closed polygon | `halign` `center`, `valign` `middle`; `insert` is on the horizontal line through the middle of the height of the polygon, in the middle of the longest stretch of that line inside the polygon. Of a name in the form block/parcel the parcel is written |

The place of the name of a polygon and its size follow prints made by Netcad;
the place of the name of a point follows the texts Netcad generates for point
names. The size is a setting of the user of Netcad; it is not read from the
file. The texts are 1.5 drawing units high (the height of a capital), not more
than a twentieth of the larger side of the drawing, and in a drawing in
degrees a hundredth of that side. Whether Netcad showed the names when the
drawing was saved is not read either, so every name is written. A name that the drawing already holds as
a text, within four heights of the point or inside the polygon (the whole name
or the parcel), is taken to be written already and is not written again.
Labels of open paths, rectangles and map sheets, and names inside definitions,
are not drawn (`NCZ_LABELS_NOT_DRAWN`).

With `entity_provenance`, `source.id` of an entity is the offset of its record
in the file and `metadata.ncz` keeps its label, its class name and key, the
elevation of a point and the fill mark. The `TEXT` of a name has the
`source.id` of what it names and `metadata.ncz.name_of` (`point` or `area`).

Not converted: definitions that the model space does not place
(`NCZ_DEFINITIONS_NOT_PLACED`), fonts, the shapes of symbols, database
references and the embedded preview.

## KOSDIC adapter

`convert_kosdic_file_to_ir` / `kosdic_document_to_ir` read a KOSDIC drawing
through `ezkosdic` (`cad2d-ir[kosdic]`). KOSDIC is the drawing exchange
standard of the Korean construction CALS: a STEP Part 21 exchange with the
schema `KOSDIC`, as plain text (`.stp`) or packed in a cabinet (`.kos`). The
registry reads `.kos` by its suffix. The plain form shares its suffix with
STEP files of other schemas, so it is read with `source_format="kosdic"`; a
STEP file of another schema is rejected. With `strict` a reference to an
instance that the file does not define is an error; without it the reference
is counted (`KOSDIC_UNRESOLVED_REFERENCE`).

A KOSDIC file holds a drawing sheet with views of a model placed on it. The
adapter converts the first sheet as it is plotted; `sheet_id` selects another
one, and the others are left out (`KOSDIC_OTHER_SHEETS_SKIPPED`):

| KOSDIC source | IR mapping | Notes |
| --- | --- | --- |
| layer | layer of the same name | a name that an IR table cannot hold, or that is used twice, is changed (`KOSDIC_RENAMED_LAYER`) |
| view | not an entity | its content is placed on the sheet and cut at its window or boundary. An item outside is left out and an item that crosses is cut (`KOSDIC_VIEW_CLIPPED`); a text that crosses is kept whole (`KOSDIC_PARTIAL_TEXT_CLIP`) |
| symbol placement | the members of the symbol, placed | the document has no blocks |
| polyline, composite curve | `LINE`, `LWPOLYLINE` | arcs of a composite curve are bulges |
| circle, ellipse, trimmed curve | `CIRCLE`, `ARC`, `ELLIPSE` | |
| spline | `SPLINE` | |
| point | `POINT` | |
| text | `TEXT` | one line; `style` names an entry of `tables.text_styles` with the font of the file. A text of several lines is left out (`KOSDIC_EXPORT_SKIPPED`), and mirroring and a writing direction other than left to right are not expressed (`KOSDIC_EXPORT_APPROXIMATION`) |
| fill area | solid `HATCH` | curved boundaries are sampled (`KOSDIC_EXPORT_APPROXIMATION`) |
| hatching | `HATCH` with `pattern_lines` | a hatch whose pattern is outside the file is left out (`KOSDIC_EXPORT_SKIPPED`) |
| stroke with a width | solid `HATCH` of its outline, one for each edge | an IR polyline has no width (`KOSDIC_WIDE_STROKES_OUTLINED`). The widths at the start and the end of each edge are in `source.metadata.segment_widths` |
| dimension, leader | their curves, terminators and texts as drawn | not a `DIMENSION` entity |
| item marked as not displayed | not converted | `KOSDIC_HIDDEN_ITEMS_SKIPPED` |

Coordinates: a sheet with one view at scale 1 that is neither rotated nor
mirrored is the model moved, and the adapter moves it back, so the document
is in the coordinates of the model and the origin of a symbol stays its
insertion point (`KOSDIC_MODEL_COORDINATES`). Any other sheet (several views,
a view at another scale, a rotated view) keeps the coordinates of the sheet,
measured from its lower left corner in the unit of the sheet
(`KOSDIC_SHEET_COORDINATES`): there the lengths of a scaled view are lengths
on the sheet, not in the model. `header.metadata.kosdic` says which
coordinates the document has and carries the sheet, its size and the scales
of its views.

A file without a sheet is read in model coordinates with its symbols as
blocks and `INSERT` entities (`KOSDIC_MISSING_SHEET`). There a stroke with a
width stays a polyline without it (`KOSDIC_STROKE_WIDTH_DROPPED`).

Colours are ACI numbers for the named colours of the standard and `#RRGGBB`
otherwise. `lineweight_mm` is the stored pen width. A curve font with a
pattern becomes a line type of its name with the stored lengths.

What `ezkosdic` notes while it reads the file and resolves the sheet is
reported once per kind, with the number of occurrences in `details.count`
(see "KOSDIC diagnostics" in docs/DIAGNOSTICS.md). The reader has limits on
the size of a file and on the work to resolve a sheet; a file beyond one is
an `ImporterError` that says so.

With `entity_provenance`, `source.id` of an entity is the instance id of its
geometry and `source.metadata` has the ids of its item, model, sheet and view
and its placement path. `metadata.kosdic` of a text keeps its font, its style
and its attribute, and `source.metadata.kosdic` of the document keeps the
sheets, views and callouts (dimensions and leaders) as `ezkosdic` states
them, in the coordinates of the sheet.

Not converted: the other sheets of a file, the saved preview image, the
management data of the header (project, drawing and revision fields) and
raster images.

## Vectorworks adapter

`convert_vwx_file_to_ir` reads a Vectorworks drawing (`.vwx`) through `ezvwx`
(`cad2d-ir[vwx]`, 0.1.0a4 or later). `ezvwx` reads the saved 2D graphics of
the file: it does not regenerate 3D views, plug-in objects or worksheet
formulas, so what a drawing shows only after Vectorworks recomputes it is not
there. A file that is not a Vectorworks drawing, or of a version the reader
does not know, is an `ImporterError`.

| Vectorworks source | IR mapping | Notes |
| --- | --- | --- |
| design layer | layer of the same name | every design layer is imported, hidden ones as well (below). A name that an IR table cannot hold, or that is used twice, is changed; `header.metadata.vwx.design_layers` has both names |
| class | not a layer | `metadata.vwx.class_name` of each entity (with provenance), and `header.metadata.vwx.classes`. With `layers="classes"` the classes are the layers (below) |
| line, rectangle, polygon, polyline, arc, oval | `LINE`, `LWPOLYLINE`, `ARC`, `CIRCLE`, `ELLIPSE` | Top/Plan graphics, in millimetres, relative to the internal origin of the file |
| fill | solid `HATCH`, or `HATCH` with `pattern_lines` | a solid fill carries `metadata.vwx.fill`: its colour is paint, so a white fill covers what is below it |
| text | `TEXT`, `MTEXT` | |
| symbol | block and `INSERT` | expanded when a viewport shows only part of it |
| dimension | `DIMENSION` with a block of its own | |
| image | `IMAGE` with its data | |
| wall, plug-in object | their saved Top/Plan graphics | |
| sheet layer | layout | paper graphics, annotations and the saved line work of elevations are entities of the layout; a viewport of a plan is a viewport of the layout |
| object of a hidden class | not converted | `VWX_HIDDEN_CLASS_OBJECTS_SKIPPED`, unless a viewport shows it (below) |
| object without Top/Plan graphics (3D only) | not converted | `VWX_NON_PLAN_OBJECTS_SKIPPED` |

**Layers as saved.** A Vectorworks file stores, for each design layer, whether
the drawing displays it, and each sheet viewport has its own list of layers.
The IR has one state per layer. `tables.layers[*].metadata.vwx.visibility`
is the saved state (`visible`, `gray` or `hidden`), and `visible` is `false`
for a hidden layer that no viewport shows. A hidden layer that a viewport
shows stays on, because a viewport cannot show a layer that is off
(`VWX_HIDDEN_LAYERS_KEPT`). A consumer that wants model space as the file
displays it hides the layers whose `metadata.vwx.visibility` is `hidden`.
`metadata.vwx.scale` is the scale of the design layer (the denominator: 100
for 1:100). Each entry of `header.metadata.vwx.design_layers` has `entities`:
the number of model space entities of that layer that the drawing displays,
which tells the scale that most of the drawing is drawn at.

**Geometry of sheets only.** A viewport can show a class that the drawing
hides. Such objects belong to a design layer but are not part of what the
drawing displays, so they are on layers of their own, marked
`metadata.vwx.sheet_only` (`VWX_SHEET_ONLY_GEOMETRY`). `ezvwx` already gives
geometry that viewports show differently a layer `<layer>_VWX_<n>`; the part
of a layer that only viewports show is split off under the next free name of
that form, and a viewport hides it exactly when it hides the layer it came
from. A symbol instance that only viewports show stays with its definition.

**Sheets.** Vectorworks stores where the printable area lies on the sheet.
The entities and viewports of a layout are moved so that the lower left
corner of the printable area is the origin, which is where the IR expects the
paper (`VWX_SHEET_ORIGIN_MOVED`). `layouts[*].metadata.vwx.paper_origin_mm` is
the sheet point that became the origin and `page_center_mm` is given in the
moved coordinates; `paper.size_mm` and `paper.margins_mm` are those of the
printer setup when the file has one, otherwise the printable area. A viewport
carries `metadata.vwx.scale` (the denominator) and `metadata.vwx.cropped`:
whether its window is a crop saved in the file, or only the extent of what it
shows. `metadata.vwx.order` is its place in the stacking order of the sheet:
the number of entities of the layout that are drawn before what the viewport
shows (a border below it, its annotations above it). It is left out when the
file does not tell. These three are there without provenance as well.

**Classes as layers.** `convert_vwx_file_to_ir(path, layers="classes")` puts
every entity on a layer named after its class, which is how Vectorworks can
export a drawing to DXF and DWG. It reads what the drawing itself displays:
the design layers that are visible in the saved file. Sheets are not imported
in this mode, because a viewport chooses design layers. A class without a
name is `Class <record number>`, and of two classes whose names differ only
by case the later one gets its record number (`VWX_CLASS_LAYERS`). The
document says so in `header.metadata.vwx.layers` (`"classes"`).

`result.statistics["status"]` is the status `ezvwx` gives the conversion
(`ok`, `partial`, `unsupported`, `empty`, `hidden`), and
`VWX_PARTIAL_READ` / `VWX_READER_DIAGNOSTIC` carry what it reports.
`statistics` also has `hidden_design_layers`,
`hidden_layers_shown_by_viewports`, `sheet_only_entities`,
`sheet_only_layers` and `sheets_moved`.

With `entity_provenance=False` the entities and viewports carry no `source`
and no `metadata` except the fill mark, and the per-object tables
(`header.metadata.vwx.containers` and `layouts[*].metadata.vwx.containers`)
are left out. `ezvwx.cad2d.write_dxf` needs the provenance.
