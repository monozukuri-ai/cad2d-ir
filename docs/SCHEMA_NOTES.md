# Schema Notes

## Canonical schema

The canonical schema source is:

- `ir_schema.json`

For package runtime use, a copy is bundled at:

- `src/cad2d_ir/data/ir_schema.json`

`load_schema()` resolves schema data in this order:

1. Explicit path argument
2. Packaged schema data
3. Repository-root fallback

## Versioning

IR document version follows semantic version format (`X.Y.Z`) in the `version` field.

Schema `0.2.0` adds:

- drawing-level and entity-level `source` provenance
- `POINT` and `ELLIPSE`
- `GENERIC` dimensions for source formats without a safe subtype mapping
- signed, non-zero `INSERT.scale` values and optional affine `transform`
- entity `approximation` metadata
- `unitless` and `unknown` unit states

Schema `0.3.0` adds:

- `IMAGE` entities (see "Images")

Existing `0.1.x` and `0.2.x` documents remain valid. New conversions default to `0.3.0`.

Package `0.10.2` adds optional fields without changing the IR version:

- `header.linetype_scale` and entity `linetype_scale` (see "Linetype patterns")
- `tables.linetypes.*.plot`

Package `0.10.3` adds, in the same way:

- `HATCH.pattern_lines`, `HATCH.pattern_angle` and `HATCH.pattern_scale` (see
  "Hatch patterns")

Package `0.10.4` adds:

- `tables.layers.*.visible` (see "Visibility")
- `INSERT.attribute_texts` (see "Block attributes")

Package `0.10.5` adds:

- `layouts` (see "Layouts")

Package `0.15.2` adds:

- `tables.text_styles.*.big_font` and `tables.text_styles.*.family` (see
  "Text style fonts")

Documents without them are unchanged. Documents that use them still pass the
default validator of earlier packages, but not their `strict_jsonschema=True`
mode, because the document, `header`, layer and linetype definitions and
entities reject unknown keys there.

## Layouts

`entities` is model space: the drawing at full size. A drawing can also have
sheets (paper space). A sheet has entities of its own, in paper coordinates
(the frame, the title block, notes) and viewports: windows that show model
space at some scale. `layouts` holds them:

    {"name": "A3", "tab_order": 1, "active": true,
     "paper": {"name": "ISO_A3", "size_mm": [420.0, 297.0], "units": "mm"},
     "entities": [...],
     "viewports": [{"center": [200.0, 150.0], "width": 300.0, "height": 200.0,
                    "view_center": [2500.0, 0.0], "view_height": 4000.0}]}

A consumer that reads `entities` alone sees the model and nothing of the
sheets. The two must not be mixed: the coordinates of a sheet are millimetres
or inches on paper, those of the model are drawing units.

A viewport shows the model-space region of height `view_height` around
`view_center`, rotated by `rotation` (the view twist, counter-clockwise). A
model point `p` appears on the sheet at

    center + R(rotation) * (p - view_center) * (height / view_height)

so `height / view_height` is the scale of the view (0.05 for 1:20). `visible:
false` marks a viewport that is switched off, and `frozen_layers` names the
layers that are hidden in this viewport only. `view_center` and `view_height`
are missing when the source shows a view the IR cannot express (a view from
another direction than the top, or a perspective) or does not state the view;
the values of the source stay in `metadata`. Every sheet of a DXF or DWG file
also has one viewport that stands for the sheet itself; it shows no model space
and is not part of the IR.

`active` marks the sheet that was current when the source was saved, and
`tab_order` is its position among the layout tabs. A sheet that holds neither
entities nor a viewport is left out.

Some drawings are drafted on a sheet and leave model space empty. Their sheet
is the drawing, so the importers make its entities `entities` when model space
holds none: the active sheet, or the first one with entities. That layout is
removed from `layouts`, and `header.metadata.<format>.promoted_layout` names
it.

The DXF codec reads and writes layouts. The export holds one paper space (the
writer produces no `OBJECTS` section): the active sheet with its viewports,
or the first sheet with content. Other sheets are reported with
`DXF_LAYOUT_OMITTED`.

## SXF sheet and partial drawings

An SXF drawing is a sheet in millimetres with partial drawings placed on it
at a scale (1:100, 1:500, ...), possibly rotated. The importer flattens them,
so `entities` holds sheet coordinates; the sheet and the placements stay in
`header.metadata.sxf.sheet` and `header.metadata.sxf.partial_drawings`, and
each entity names its partial drawing in `metadata.sxf.partial_drawing`. See
"Sheet and partial drawings" in docs/IMPORTERS.md.

## Text anchor

`TEXT.insert` is the point that `halign` and `valign` refer to: the left end of
the baseline for the default `left` / `baseline`, the center of the text for
`center` / `middle`, and so on. A renderer places the text with that point and
needs no other.

## Text width factor

`width_factor` scales the glyphs of a `TEXT` horizontally, as the DXF width
factor does (group 41): 1.0 is the natural width of the font, and the text is
stretched or compressed about its `insert`. A DXF or DWG `MTEXT` has no factor
of its own and uses the one of its text style (`tables.text_styles.*.width_factor`,
1.0 when absent), unless the text sets one with the inline code `\W…;`.

An `MTEXT` from a format that stores a factor with each text (EXB, SXF, MI)
carries `width_factor` itself, and that one takes precedence over the text
style. The DXF export writes it as `\W…;` in front of the text.

## MTEXT inline codes

The text of an `MTEXT` carries the inline codes of DXF (`\P` paragraph,
`\W0.8;` width factor, `\H0.7x;` character height, `\fArial|b0|i0;` font,
`\S+0.1^-0.2;` stack, braces around a change, and so on). `cad2d_ir.mtext`
reads them for a consumer that draws one string per line or writes a format
without such codes:

- `mtext_lines(text, width_factor=..., height=...)` returns the lines without
  the codes, each with its width factor and its height as a multiple of the
  height of the entity. A line has one of each: when they change inside a
  line, the height is the one most of the line has, and the width factor the
  one that keeps the length of the line.
- `mtext_layout(lines, vertical)` gives the lines to draw with the distance of
  each baseline below the insertion point, for the vertical part of `attach`.
  A line advances by `LINE_PITCH` times its own height, an empty line keeps
  its room, and empty lines at the end take none.
- `mtext_plain(text)` is the text without the codes.
- `mtext_dxf_codes(text)` rewrites the codes only CAXA writes as DXF codes:
  a width factor or a font for Latin and for CJK characters (`\W0.8^0.7;`,
  `\W^0.8;`, `\fArial^SimSun||;`) becomes one code, or the characters of
  one script in braces with their own code (`{\W0.8;中文}AB`); `\A3;` is
  removed. The EXB importer and the DXF export use it.
- `mtext_source_text(entity)` is the text with its codes. The DWG importer
  puts the text without the codes into `text` and keeps the stored text in
  `metadata.dwg.raw_text`; the stored text is used while it still reads as
  `text`, that is until `text` is edited.

The DXF export uses the same functions. An `MTEXT` from DWG is written with
its stored codes. For DXF R12, which has no `MTEXT`, every line becomes a
`TEXT` at the place `mtext_layout` gives it, with the width factor and the
height of the line.

Formats that lay text out in character cells instead of font metrics (JWW,
SXF, iCAD, HP-GL labels) store a cell width or the length of the text. Their
importers take the natural width of such a text as one cell, as wide as the
text is high, for a full-width character and half a cell for a half-width one,
so a text that fills its cells has the factor 1.0.

DXF and DWG store two points for a text. The first (DXF group 10) is always the
left end of the baseline, and for a justified text the second (group 11) is the
point of the justification. The importers put the second point into `insert`
for a justified text and the first one otherwise. "Aligned" and "fit" texts
(group 72 = 3, 5) run from the first point to the second, so they are `left` /
`baseline` at the first point; "middle" (72 = 4) is `center` / `middle` at the
second. The DXF export writes `insert` as the second point of a justified text.
Its first point is the left end of the baseline as far as the export can tell
without the font: a full-width character counts as one text height wide and
any other as half, times the width factor. A reader that honours the
justification never uses it; one that does not starts the text there.

## Visibility

There are three independent reasons for an entity not to appear:

- `visible: false` on the entity: it is hidden on its own.
- `visible: false` on its layer: the layer is off or frozen in the source. The
  entities keep their own `visible`; a renderer has to look at the layer.
- `plot: false` on its layer or linetype: it is displayed on screen but not
  printed (see below for linetypes).

For a block reference the source applications differ by the reason: AutoCAD
hides the whole reference when the layer of the `INSERT` is frozen, while block
contents on other layers stay visible when that layer is only off. The IR does
not tell off from frozen (the DWG importer keeps both flags in `metadata.dwg`
of the layer), so a renderer has to pick one behaviour for an `INSERT` on an
invisible layer.

## Block attributes

An `INSERT` can carry attributes: texts that belong to that one reference, such
as the values of a title block. `attributes` maps each tag to its value.
`attribute_texts` holds what the drawing shows:

    {"tag": "DWG_NO", "text": "A-100", "insert": [412.0, 18.5], "height": 3.5,
     "halign": "center", "valign": "middle", "layer": "TITLE"}

Each item has the fields of a `TEXT` (`insert`, `height`, `rotation`, `style`,
`halign`, `valign`, `width_factor`, `oblique_deg`) plus its own `layer` and
`color`. The coordinates are those of the `INSERT` itself, not of the block: the
source stores every attribute at its final position, so the position, rotation
and scale of the `INSERT` must not be applied again. An `INSERT` inside a block
definition has its attributes in the coordinates of that block.

`visible: false` marks an invisible attribute: it carries a value but is not
drawn. A multi-line attribute keeps its line breaks as `\n` in `text`, and its
`insert` is the point of its first line.

`attribute_texts` is omitted when the source gives no geometry (the `attributes`
map alone says nothing about where a value is drawn). The DXF codec reads and
writes it (`ATTRIB` records), and the DWG importer fills it.

Attribute definitions (`ATTDEF`) are not kept as such. Inside a block they are
templates for new references and are left out, except for constant definitions,
which every reference shows: those are a `TEXT` of the block with their value.
A definition outside of a block is displayed by its tag and becomes a `TEXT`
with the tag as its text.

## Text style fonts

`tables.text_styles.*.font` is what the source names the font by: a Windows face
name for Jw_cad, SXF, EXB, IDW, MI and PDF (`ＭＳ ゴシック`, `Arial`), a font file
or a bare SHX name for DXF and DWG (`msgothic.ttc`, `MS PGothic.ttf`, `txt`).
Both importers add `big_font`, the SHX big font that draws Japanese and Chinese
text in an SHX style (`extfont2.shx`, `bigfont.shx`; DXF group 4). The DXF
importer also adds `family` from the `ACAD` xdata of the style, the TrueType
family AutoCAD 2000 and later keep beside the file (`MS PGothic`); a style with
an empty group 3 and only the family keeps just `family`.

`cad2d_ir.fonts` maps between the two. The DXF writer passes `font` and
`family` through `style_font()`, so a face name becomes a font file AutoCAD can
find and the family goes to the xdata; SHX names and `big_font` pass through.
Writers for formats that name fonts by face use `face_name()`.

## Linetype patterns

`tables.linetypes.*.pattern_mm` follows the DXF convention: positive = dash,
negative = gap, 0 = dot. The lengths are drawing units at linetype scale 1
(millimetres when `header.units` is `mm`). A renderer draws each element

    pattern length * header.linetype_scale * entity.linetype_scale

drawing units long; both scales default to 1. DXF and DWG importers fill
`header.linetype_scale` from `$LTSCALE`, and the DXF importer fills the entity
scale from group 48. JWW and SXF store paper millimetres in a paper-scale
coordinate system, so their scale stays 1.

`$LTSCALE` is not always enough to reproduce a plot: with `PSLTSCALE = 1` a
paper-space viewport rescales the dashes, and the IR holds model space only.
Renderers should treat a pattern that is still invisible at their output scale
as "scale unknown" rather than draw it as a solid line.

## Hatch patterns

A `HATCH` with `solid: false` is a pattern fill. `pattern` is the name of the
pattern (`ANSI31`, ...), which says nothing about how it looks unless the
renderer knows that pattern file. `pattern_lines` is the definition itself, as
DXF and DWG store it with every hatch:

    {"angle": 45, "base": [0, 0], "offset": [-2.2451, 2.2451], "dashes": [6, -3]}

Each item is one family of parallel lines. For every integer `k` a line runs
through `base + k * offset` in direction `angle` (`header.angle_unit`); the
hatch shows the parts of those lines inside its loops. The component of
`offset` across the lines is their spacing, and the component along the lines
staggers the dashes from one line to the next. `dashes` is a dash-gap pattern in
the linetype convention (positive = dash, negative = gap, 0 = dot), starting at
`base + k * offset`; it is omitted for continuous lines.

The lines are in drawing coordinates and already include the rotation and the
scale of the pattern; `pattern_angle` and `pattern_scale` only record what the
source says (DXF groups 52 and 41) and must not be applied again. Linetype
scales do not apply to hatch dashes.

`pattern_lines` is omitted when the source does not define the pattern (a
hatch written with its name only, or a format without pattern definitions);
a renderer then has to fall back to its own rendering of `pattern`. The DXF
codec reads and writes the definition (groups 78 and 53/43/44/45/46/79/49), and
the DWG importer fills it with `ezdwg` 0.12.10 or later. A family whose offset
has no component across its lines is dropped on import, because all of its
lines would coincide.

A linetype with `"plot": false` is displayed by the source application but never
printed (Jw_cad construction lines). Renderers that emulate printed output should
skip entities that use it.

Entity IDs are unique within modelspace and independently within each block definition. `validate_ir()` rejects duplicate IDs in one scope.

When changing schema behavior:

- Add/adjust tests first
- Document compatibility impact in PR and changelog
- Keep unsupported mappings explicit via structured conversion diagnostics

## Images

An `IMAGE` is a raster image placed in the drawing. `insert` is its lower-left
corner, `width` and `height` the drawn size in drawing units (paper
millimetres for JWW), `rotation` the angle in `header.angle_unit` around
`insert` (counterclockwise, default 0). `name` is the file name; `data` holds
the file bytes as base64 with `mime_type` (`image/bmp`, `image/png`, ...)
when the source embedded the file; otherwise `href` keeps the path the source
wrote and the entity has no pixels. Renderers without `data` should draw a
frame or skip the entity.

Jw_cad stores an image as a text `^@BM<path>,<width>,<height>,<trimming and
transparency parameters>` and, in version-700 files, the file itself in an
archive at the end of the drawing (`%temp%<name>` paths). The JWW importer
decodes the archive entry (gzip) into `data` and keeps the trailing
parameters verbatim in `metadata.jww.image_params`, so a JWW writer can
rebuild the placement. The DWG importer (`ezdwg` 0.16 or later) maps an
`IMAGE` entity to a placement with `href`: a DWG references the raster file by
path and never embeds it, so the entity has no pixels; the pixel size, the
pixel step vectors and the clip boundary stay in `metadata.dwg.image`. The DXF
codec reads an `IMAGE` entity with its `IMAGEDEF` object the same way (the
path in `href`, the DXF values in `metadata.dxf.image`, `DXF_IMAGE_LINKED`) and
writes an `IMAGE` to R2010 output: a linked image keeps its `href`, an
embedded one becomes a reference to its file name (`DXF_IMAGE_REFERENCED`),
and the pixel count comes from the DXF/DWG metadata or the file header
(`DXF_IMAGE_SIZE_ASSUMED` otherwise). R12 output has no raster images
(`DXF_IMAGE_SKIPPED`).

## JWS symbols

A JWS file (a symbol registered from a Jw_cad drawing) imports with
`source.format` `"jws"`. Its entities are JWW records, so they carry the same
`metadata.jww` fields as a JWW drawing's entities (pen style, pen color, pen
width, layer and group indexes, text extents, dimension parts). The drawing
level metadata is `header.metadata.jws` instead of `header.metadata.jww`:

```json
{
  "version": 700,
  "origin": [10.0, 20.0],
  "group_scales": [50.0, 100.0, 1.0, "... 16 denominators ..."],
  "bounds_min": [10.0, 20.0],
  "bounds_max": [40.0, 40.0],
  "coordinate_space": "paper_millimeters"
}
```

`origin` is the point Jw_cad picks the symbol up by when it is placed, in the
symbol's own coordinates; it is not subtracted on import. `group_scales[g]` is
the scale denominator of layer group `g` (also on each layer as
`metadata.jww.group_scale`); it is not applied either, so the coordinates are
the paper millimetres of the drawing the symbol was registered from, exactly
as a JWW drawing's. A consumer that inserts the symbol into a drawing moves it
by `origin` and applies the scales. There is no paper size, memo or layer
table; `JWS_DRAWING_SETTINGS_DEFAULTED` records that the layer names and line
types are generated defaults.

## JWK symbols

A JWK file (a registered symbol of the DOS Jw_cad) imports with
`source.format` `"jwk"` and no `source.version`. Its records become JWW
records, so the entities carry the same `metadata.jww` fields as those of a
JWW drawing or a JWS symbol. The drawing level metadata is
`header.metadata.jwk`:

```json
{
  "profile": "fixed400_basic_v1",
  "scale_denominator": 50.0,
  "group_scales": [50.0, 50.0, "... 16 times the saved scale ..."],
  "record_counts": {"lines": 3, "arcs": 2, "points": 1, "texts": 2},
  "preview": [62.864697, 45.551552, 0.013851],
  "coordinate_space": "paper_millimeters",
  "text_sizing": "stored_baseline"
}
```

The file stores model millimetres relative to the registration point. The IR
has them divided by `scale_denominator`: paper millimetres with the
registration point at the origin, and the scale on each layer as
`metadata.jww.group_scale`, so a consumer treats the document like a JWS
symbol whose 16 layer groups share one scale and whose origin is `[0, 0]`.
`profile` names the layout the reader accepted. `preview` holds three display
hints of the symbol list of Jw_cad. `text_sizing` is how text was sized (see
"JWK registered symbols" in [IMPORTERS.md](IMPORTERS.md)).

## EXB drawings

A CAXA EXB drawing imports with `source.format` `"exb"`, coordinates in
millimetres at real size, and the drawing-level facts in
`header.metadata.exb`:

```json
{
  "product_build": "10.0.0.0000",
  "profile": "exb-stored-planar-v1",
  "units_assumed": true,
  "spaces": [{"id": -7, "name": "Paper1", "scale": 3.0, "block_id": -5, "entities": 1204}],
  "main_space_id": -7,
  "paper_scale": 3.0,
  "paper": {"width_mm": 841.0, "height_mm": 594.0, "frame_block": "*FRAME20",
            "insert_scale": 3.0, "insert": [0.0, 0.0],
            "extent": [-1261.5, -891.0, 1261.5, 891.0]}
}
```

`paper_scale` is the space's paper scale, i.e. the drawing scale denominator
(`3.0` is 1:3, `0.5` is 2:1): the frame block, defined in paper millimetres,
is placed in the space scaled by it, so `paper` is the sheet measured from
that block and `paper.extent` the frame in model coordinates (absent when no
`*FRAME…` block is placed). A consumer that writes
the drawing to a sheet-based format divides the coordinates by `paper_scale`
and uses `paper` as the sheet. `source.metadata.exb` records the `ezexb` read
report (completeness, record counts and the GUIDs of undecoded record types),
and each entity's `metadata.exb` the raw colour, width and line type
selection; `metadata.exb.hatch` keeps the hatch pattern definition.

## DRA-CAD drawings

A DRA-CAD drawing imports with `source.format` `"dracad"`, coordinates in
millimetres at real size, and the drawing-level facts in
`header.metadata.dracad`:

```json
{
  "format": "mpz",
  "marker": 25,
  "units_assumed": true,
  "paper_scale": 100.0,
  "paper": {"width_mm": 594.0, "height_mm": 420.0,
            "extent": [0.0, 0.0, 59400.0, 42000.0]},
  "drawing_origin": [0.0, 0.0],
  "comment": "…",
  "stated_scale": 100.0,
  "width_by_color": true
}
```

`format` is the container (`mpz`, `mps`, `mpx` or `mpuw`) and `marker` the
record generation. `paper_scale` is the drawing scale denominator (`100.0` is
1:100) and `paper.extent` the sheet in drawing coordinates, so a consumer that
writes the drawing to a sheet-based format divides the coordinates by
`paper_scale` and uses `paper` as the sheet. `comment`, `stated_scale` and
`width_by_color` are present only when the drawing has them: `stated_scale` is
the scale the drawing states where it differs from `paper_scale` (a title block
drawn at full size for drawings at 1:100 has `paper_scale` 1 and `stated_scale`
100; the coordinates follow `paper_scale`), and `width_by_color` says that
`lineweight_mm` is the pen width of each colour, as the drawing is printed.
Sheets of the drawing are `layouts`; `entities` is the model. Line-type patterns
are millimetres on the sheet: `header.linetype_scale` is `paper_scale`. A
`POINT` has its marker type in `metadata.dracad.point_type`. A solid `HATCH` that is
the fill of a shape has `metadata.dracad.fill` set, with or without
`entity_provenance`: unlike the colour of a line, the colour of a fill is paint,
and a white fill hides what is drawn before it. `source.metadata.dracad`
records the `ezdracad` read report (completeness and the counts of decoded and
undecoded object kinds).

## Tfas drawings

A Tfas drawing imports with `source.format` `"tfas"`, coordinates in
millimetres as the file stores them (millimetres on paper multiplied by the
drawing scale) and `header.metadata.tfas`:

```json
{
  "paper_scale": 50.0,
  "paper": {"width_mm": 420.0, "height_mm": 297.0, "extent": [0.0, 0.0, 21000.0, 14850.0]},
  "discipline": "衛生",
  "sheets": [
    {"name": "衛生", "layout": "model", "displayed": true, "editable": true, "current": true, "layer": "衛生"},
    {"name": "印刷", "layout": "print", "displayed": true, "editable": true, "current": false}
  ]
}
```

`paper_scale` is the drawing scale denominator and `paper.extent` the paper in
drawing coordinates (`[x0, y0, x1, y1]`), so a consumer that writes the drawing
to a sheet-based format divides the coordinates by `paper_scale` and uses
`paper` as the sheet. Both are absent when the drawing does not state them.
`sheets` lists every sheet of the file in its order: `layout` is `model`,
`print` or `unknown`, `layer` the IR layer of a sheet that was converted, and
`scale` the scale denominator of a sheet that has one of its own (its shapes
are still in the coordinates of the drawing). The layer of a sheet has
`metadata.tfas.sheet`, the index into this list; a hidden layer for the shapes
of a Tfas layer that was not displayed also has `metadata.tfas.layer`.
Line-type patterns are millimetres on paper: `header.linetype_scale` is
`paper_scale`. A solid `HATCH` that is the fill of a polygon has
`metadata.tfas.fill` set, with or without `entity_provenance`.
`source.version` is the build number in the file header and
`source.metadata.tfas` records the `eztfas` version, the storage layout and
whether everything was read (`complete`).

## Netcad NCZ drawings

A Netcad NCZ drawing imports with `source.format` `"ncz"`, the stored map
coordinates (X east, Y north) and `header.metadata.ncz`:

```json
{
  "version": "8.5.0",
  "definitions": 2,
  "projection": {"projection_code": 3, "datum_code": 1, "zone": 30, "projection_name": "TM 3°", "datum_name": "ITRF", "tiled_epsg": 7932},
  "viewport": [499995.0, 4399995.0, 500125.0, 4400085.0]
}
```

`header.units` is `m`: the file names no unit, and the coordinates are taken
as metres. It is `unitless` for longitudes and latitudes. `version` is the
producer string and `definitions` the number of named definitions in the
file. `projection` repeats what the file states about its coordinate system.
Its fields come from separate places of the file and can disagree; none of
them is checked against the coordinates. `viewport` is the part of the
drawing that was on screen when it was saved (`[x0, y0, x1, y1]`). `version`,
`projection` and `viewport` are absent when the file does not state them.

A layer has `metadata.ncz.id`, its number in the file, and
`metadata.ncz.flags`, the stored flag word. A block that stands for a symbol
has `metadata.ncz.symbol` with the `library` and the `code`, the name of the
library when the file lists it and `proxy` set; a block built from a
definition has `metadata.ncz.definition`, its number in the file. Line-type
lengths are the numbers of the file. `source.version` is the producer string
and `source.metadata.ncz` records the `ezncz` version.

The name of a point or of a closed polygon is a `TEXT` of its own, after the
other entities. With entity provenance it has the `source.id` of what it
names and `metadata.ncz.name_of`, `point` or `area`; the whole name stays in
`metadata.ncz.label` of the point or the polygon.

## KOSDIC drawings

A KOSDIC drawing imports with `source.format` `"kosdic"` and
`header.metadata.kosdic`:

```json
{
  "space": "sheet",
  "coordinates": "model",
  "sheets": 1,
  "views": 1,
  "version": "1.2",
  "sheet": {"id": 15, "name": "Main", "unit": "mm", "size": [100.0, 60.0], "origin": [-10.0, -5.0]},
  "view_scales": [1.0],
  "model_offset": [10.0, 5.0]
}
```

`space` is `sheet` for a drawing sheet read as it is plotted and `model` for
a file without a sheet. `coordinates` is `model` where the document is in the
coordinates of the model, and `sheet` where it is in those of the sheet,
measured from its lower left corner. `sheets` is the number of sheets in the
file and `views` the number of views on the sheet that was read.
`view_scales` has the length on the sheet for one length in the model, for
each view with a uniform scale. `sheet` describes the sheet that was read:
its instance id, its name, number and revision where the file has them, its
unit, its `size` and `origin`, the position of its lower left corner in the
coordinates of the document (`size` and `origin` are absent for a sheet
without a valid size). `model_offset` is present where the sheet was moved
back to the coordinates of the model: the position of the origin of the model
on the sheet. `version` is the KOSDIC version the file names.

`header.units` is the length unit of the sheet (of the model for a file
without a sheet). A layer has `metadata.kosdic` with the instance `id` of its
assignment and its `name` in the file. `source.version` is the KOSDIC version
and `source.metadata.kosdic` records the `ezkosdic` version and the
`container` (`kos` or `stp`); with entity provenance it also has the
`sheets`, `views` and `callouts` as `ezkosdic` states them, in the
coordinates of the sheet.

## Vectorworks drawings

`header.metadata.vwx` is written by `ezvwx`: units, the user origin, the
design layers (`id`, `name`, `ir_name`, `visibility`, `scale`), the sheet
layers, classes, symbol definitions, colours and hatches. The importer adds:

```json
"tables": {"layers": {
  "1F": {"visible": true, "metadata": {"vwx": {"visibility": "visible"}}},
  "2F": {"visible": false, "metadata": {"vwx": {"visibility": "hidden"}}},
  "1F_VWX_1": {"visible": true,
               "metadata": {"vwx": {"visibility": "visible", "sheet_only": true}}}
}}
```

`visibility` is the state of the design layer in the saved file. `visible`
is the state the IR needs: `false` only for a hidden layer that no sheet
viewport shows. `sheet_only` marks a layer whose geometry only viewports show
(a class that the drawing hides and a viewport shows).

A layout has `metadata.vwx.page_size_mm` (the printable area),
`paper_size_mm` (the medium, when the file has a printer setup),
`page_center_mm` (the centre of the printable area, in the coordinates of the
layout) and `paper_origin_mm` (the point of the Vectorworks sheet that is the
origin of the layout). A solid `HATCH` has `metadata.vwx.fill: true`.

## Current conversion limitations

- `constraints` are IR-only metadata today and are omitted on DXF export.
- `GENERIC` dimensions are exported as visual primitives by default; they are not mislabeled as native DXF `DIMENSION` entities. One that carries the geometry the source drew (`definition.block`) is written as that geometry, the others as LINE/TEXT/POINT/polyline primitives built from `definition`.
- `HATCH` mapping currently focuses on polyline-like loops.
- `IMAGE` entities are written to R2010 DXF as references by path; a DXF never
  carries the pixels, so an embedded image is reduced to its file name
  (`DXF_IMAGE_REFERENCED`). R12 output has no raster images (`DXF_IMAGE_SKIPPED`).
- Feature control frames (`TOLERANCE`) have no entity of their own: the importers draw them as the lines of their frame and one `TEXT` per compartment, with the geometric characteristic symbols as Unicode characters. Compartment widths are estimated.
- Polygon meshes and polyface meshes are 3D surfaces and are skipped. 3D polylines are projected to XY.
- Ellipse start/end parameters are always radians, independent of `header.angle_unit`, matching the DXF ellipse parameter convention.
