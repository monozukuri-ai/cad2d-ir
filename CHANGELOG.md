# Changelog

## 0.26.0

- Vectorworks: `.vwx` drawings are imported through `ezvwx` 0.1.0a4
  (`cad2d-ir[vwx]`, also part of `all`): `convert_vwx_file_to_ir`,
  `convert_file_to_ir` by the suffix, and `cad2d-ir import --format vwx`.
  Model space holds the saved Top/Plan graphics of every design layer, in
  millimetres; every sheet layer is a layout with its paper graphics and
  viewports. `source.format` is `vwx`.
- Vectorworks: `tables.layers[*].metadata.vwx.visibility` is the state of the
  design layer in the saved file. A hidden layer is switched off unless a
  sheet viewport shows it (`VWX_HIDDEN_LAYERS_KEPT`). Geometry that only
  viewports show is on layers marked `metadata.vwx.sheet_only`
  (`VWX_SHEET_ONLY_GEOMETRY`).
- Vectorworks: the entities and viewports of a layout are moved so that the
  printable area starts at the origin (`VWX_SHEET_ORIGIN_MOVED`);
  `layouts[*].metadata.vwx.paper_origin_mm` is the sheet point that became the
  origin.
- Vectorworks: a solid fill carries `metadata.vwx.fill`, also with
  `entity_provenance=False`, which leaves out the other per-entity metadata
  and the per-object tables of the header and the layouts.
- Vectorworks: `tables.layers[*].metadata.vwx.scale` is the scale of the
  design layer, and `header.metadata.vwx.design_layers[*].entities` the
  number of model space entities of the layer that the drawing displays. A
  viewport carries `metadata.vwx.scale`, `metadata.vwx.cropped` (whether its
  window is a crop saved in the file) and `metadata.vwx.order` (how many
  entities of its sheet are drawn before it), also with
  `entity_provenance=False`.
- Vectorworks: `convert_vwx_file_to_ir(path, layers="classes")` puts every
  entity on a layer named after its class instead of its design layer. It
  reads the design layers that the saved file displays, without sheets
  (`VWX_CLASS_LAYERS`).
- New diagnostics: `VWX_PARTIAL_READ`, `VWX_READER_DIAGNOSTIC`,
  `VWX_HIDDEN_LAYERS_KEPT`, `VWX_SHEET_ONLY_GEOMETRY`,
  `VWX_HIDDEN_CLASS_OBJECTS_SKIPPED`, `VWX_NON_PLAN_OBJECTS_SKIPPED`,
  `VWX_SHEET_ORIGIN_MOVED` and `VWX_CLASS_LAYERS`.

## 0.25.0

- DGN: dimension elements (type 33) are drawn. A DGN dimension stores what it
  is made from and no picture, so the importer lays it out from the values
  `ezdgn` 0.4 returns: a leader (dimension type 53) as the line through its
  points with an arrowhead or a dot at the first one, and a linear dimension
  between consecutive points (types 1 and 2) with its witness lines,
  dimension line, terminators and text. The result is a `DIMENSION`
  (`dim_kind` `LINEAR` for one measured distance, `GENERIC` otherwise) whose
  `definition.block` names a block `*DGN_D<id>` with the lines, polylines,
  circles and text of the picture, in drawing coordinates;
  `definition.source_geometry` keeps the stored type, points and accuracy.
  New diagnostic `DGN_DIMENSION_REBUILT` (warning, `approximated`,
  `details.count`): the picture is this reader's layout and not one read
  from the file. A measured value is written from the measured length, the
  scale of the dimension and its accuracy; unit labels, tolerances, prefixes,
  suffixes and dual units are not applied, and an arrowhead is drawn as its
  two strokes. Most bits of the flag words that say how a value is written
  have no rule yet, so a measured value is written only for the combinations
  whose display is confirmed to be that plain number; a dimension of another
  combination is drawn when all of its texts are stored and skipped when it
  needs its measured value. A dimension is drawn only when its picture
  occupies the range the element stores for itself: exactly for a leader,
  within one and a half text heights for a linear dimension, whose text
  extent is an estimate. A dimension of another type (angles, radii,
  ordinates), with an accuracy, a value format or a terminator the importer
  has no rule for, of a V7 3D design, or whose picture does not fit or would
  hold a number that is not finite stays skipped and is counted by
  `DGN_UNSUPPORTED_ENTITY` under `DIMENSION`. Dimensions used to be skipped
  altogether. The `dgn` and `all` extras now require `ezdgn` 0.4.
- DGN V8: an element of type 36, which `ezdgn` reports under the kind
  `DIMENSION`, is a multi-line. It is counted as a skipped `MULTILINE`.
- DGN: an element the reader does not decode is reported under the name of
  its element type instead of `TYPE_<n>`: `DIMENSION`, `SURFACE_3D`,
  `SOLID_3D`, `POINT_STRING`, `CONE`, `MULTILINE`, `TAG`, `RASTER`,
  `EXTENDED_ELEMENT` and so on. This is the `source_kind` of
  `DGN_UNSUPPORTED_ENTITY` and the key in `statistics.skipped_entity_counts`.
  A type without a name keeps `TYPE_<n>`.
- DGN V8: elements the drawing does not display are no longer converted: an
  element that carries the invisibility flag, and what lies inside one. They
  were drawn as if visible. `DGN_HIDDEN_ELEMENTS_SKIPPED` (info) gives their
  number and the number per kind, `statistics.hidden_elements` the total; they
  are not counted as skipped. Deleted V8 elements are left out as deleted V7
  records are (`statistics.deleted_elements`). Needs `ezdgn` 0.4, which
  reports the flags.
- DGN: a tag (type 37) is counted as a skipped `TAG` only when MicroStation
  draws it: its value is a string, an integer or a real number and the tag is
  not hidden. A tag with a binary value is data an application keeps on an
  element and is never drawn. V7 counted no tag and V8 counted every tag.
- DGN V7: a record the reader does not decode that sits on level 0 is a
  control record of an application and is no longer counted as a skipped
  element (V7 displays levels 1 to 63).
- DWG, DXF: a multileader (`MULTILEADER`) is converted. It is drawn as the
  entities a program shows for it: every leader line from the base of its
  arrowhead (`LWPOLYLINE`), the arrowhead (a solid `HATCH` triangle for the
  default one, an `INSERT` of the arrowhead block otherwise), the landing
  (`LINE`) and the label: an `MTEXT`, with the line under it or the frame
  around it where the multileader asks for one, or an `INSERT` of the block
  with the values of its attributes. Every part carries the handle of the
  multileader as `source.id`, `source.kind` `MULTILEADER` and its role in
  `metadata.<format>.multileader.part`. A file does not store how wide a text
  is drawn, so the line under a text and the frame around one are estimated
  and marked `estimated`. The background fill behind a text is not drawn, and
  a spline leader is the polyline through its points. New diagnostics
  `DWG_MULTILEADER_AS_LINES` and `DXF_MULTILEADER_AS_LINES` (info, `exploded`,
  `details.count`) and DWG statistic `exploded_multileaders`. A multileader
  with a tolerance label, with a block label whose block is not in the
  drawing, or with numbers that are not finite stays unsupported. A DWG needs
  `ezdwg` 0.24 and a file of R2000 or later. Multileaders used to be skipped:
  counted under `DWG_UNSUPPORTED_ENTITY`, and one `DXF_IMPORT_WARNING` each.
- DWG, DXF: a table (`ACAD_TABLE`) is drawn as a reference to the anonymous
  block that holds its lines and cell texts: an `INSERT` with `source.kind`
  `ACAD_TABLE`. The cells are not kept as a table. New diagnostics
  `DWG_TABLE_AS_BLOCK` and `DXF_TABLE_AS_BLOCK` (info, `converted`,
  `details.count`) and DWG statistic `table_references`. A table whose block
  is not in the file, or whose placement holds a number that is not finite,
  is counted as unsupported. In a DWG the reference has no colour of its own,
  and a table that does not lie in the XY plane stays unsupported; a DWG
  needs `ezdwg` 0.24. A DXF table used to give one `DXF_IMPORT_WARNING`, and
  a DWG table was not reported at all.
- DXF: the entities the reader does not convert are counted as the DWG
  importer counts them: one `DXF_UNSUPPORTED_ENTITY` per kind for the whole
  file (warning, `skipped`, `source_kind`, `details.count`). Each such record
  used to give one `DXF_IMPORT_WARNING` with the kind in its text.
  `statistics.skipped_entity_counts` (new for DXF) gives the numbers per kind
  together with the entities that failed to convert;
  `statistics.skipped_entities` is their sum plus the remaining parser
  warnings.
- DWG: the entities of a file that the DWG reader does not hand over are
  counted. The importer asks `ezdwg` for the type of every object of the
  file. An entity of a type the reader does not hand over (an underlay, a
  mesh, an entity of an application under the name of its class) is counted
  under `DWG_UNSUPPORTED_ENTITY`, and an entity of a kind the importer
  converts that is missing among the entities it was given is counted under
  the new `DWG_ENTITY_NOT_READ` (warning, `skipped`, `details.count`). Both
  are in `statistics.skipped_entity_counts`. Neither was reported before.
- DWG, DXF: the name of a kind that comes from the file (the record name of
  a DXF entity, the class of a DWG object) is kept as an identifier when it
  becomes a `source_kind`: upper case, a character other than `A`-`Z`, `0`-`9`
  and `_` replaced by `_`, at most 48 characters
  (`cad2d_ir.diagnostics.source_kind_name`).
- DWG, DXF: records that put nothing on a drawing are no longer counted as
  skipped entities: lights and cameras, a viewport that is not on a
  paper-space sheet or whose window has no size, DWG long transactions, and
  DXF `VERTEX` and `SEQEND` records without their entity. New diagnostics
  `DWG_NONGRAPHIC_ENTITY_IGNORED` and `DXF_NONGRAPHIC_ENTITY_IGNORED` (info)
  give their number and the number per kind. A DWG viewport without a window
  used to be counted under `DWG_UNSUPPORTED_ENTITY`, and a DXF one gave a
  warning; a viewport whose data cannot be read is still counted.
- DWG, DXF: an entity of an application whose stored picture (its proxy
  graphic) holds nothing is not counted as skipped: a program without that
  application shows nothing for it. New diagnostics
  `DWG_EMPTY_PROXY_GRAPHIC_IGNORED` and `DXF_EMPTY_PROXY_GRAPHIC_IGNORED`
  (info, `details.count`, `details.kinds` the number of kinds). One with a
  picture, or without a stored one, is counted as unsupported, and so are the
  kinds a program draws from their own data or from another file (tables,
  meshes, underlays), whatever their picture is. A DWG needs `ezdwg` 0.24 for
  this; with an older one all of them are counted as unsupported.
- DWG: `DWG_UNSUPPORTED_ENTITY` is reported for a kind also when an entity of
  that kind failed to convert. Its count leaves out the failed ones, which
  have a diagnostic of their own. The summary of the kind used to be missing
  then.
- `dwg_document_to_ir` takes `entity_type_counts`,
  `empty_proxy_graphic_counts` and `table_references` (the file entry point
  fills them from `ezdwg.raw`). IR version unchanged.

## 0.24.2

- EXB: the text alignment codes 9, 10 and 11 are read as CAXA draws them. A
  text of one line with one of them stands on its insertion point, which is
  the left end, the centre or the right end of its baseline: a `TEXT` with
  `valign` `baseline` and `halign` `left`, `center` or `right`. A text with
  inline codes is an `MTEXT`, which has no attachment on a baseline, and is
  attached at `bottom_left`, `bottom_center` or `bottom_right`, where its
  last baseline is. These codes used to be read as unknown, which is
  top-left: the text came out one text height too low, and with 10 and 11
  also to the right of its place, by half of its width and by all of it. The
  text of an attribute definition placed in a space and the attributes
  attached to a block reference are read by the same table and move with it.
- EXB: an attribute whose stored text has inline codes or several lines
  carries an alignment when its code is 9, 10 or 11. It had none, which a
  renderer takes as the left end of the baseline. With one line it stands on
  its insertion point like any text of these codes. With several lines it
  hangs below that point, the top left corner of its first line there
  (`halign` `left`, `valign` `top`), as CAXA draws an attribute of two lines
  with code 9: such an attribute came out one text height too high.
- EXB: alignment code 2 (top-right) was verified against the CAXA viewer, as
  9 to 11 were, and is no longer reported. A text of several lines with 9, 10
  or 11 stays an `MTEXT` attached at `top_left`: for several lines only the
  attribute of code 9 above was verified. `EXB_TEXT_ALIGNMENT_ASSUMED` is
  reported for such a text, for an attribute of several lines with 10 or 11,
  and for a code the importer does not know, which is read as top-left as
  before. Its details carry the number of these texts as `count`, the number
  per unknown code in `codes` and the number per code with several lines in
  `several_lines`. IR version unchanged.
- DWFx: a path filled with a gradient is converted. It becomes one solid
  `HATCH` in one colour, the mean of the gradient over the figures it paints.
  Colours count by their opacity, so a ramp that fades out keeps its colour
  and becomes partly transparent. The gradient itself (kind, spread method,
  stops and where it lies) is kept in `metadata.dwf.fill_gradient`. New
  diagnostic `DWF_GRADIENT_FILL_FLATTENED` (`details.count`) and statistic
  `flattened_gradient_fills`. Such a path used to lose its area: with a
  stroke it kept only its outline, and without one it was skipped as
  `DWF_UNSUPPORTED_ENTITY`. A gradient whose stops are all transparent paints
  nothing (`DWF_UNPAINTED_PATH_IGNORED` when the path has no stroke either),
  and one without a readable stop colour is handled as before.
- PDF: a filled outline without area (two points: a rectangle without height,
  for example) becomes a hairline `LINE` in the fill colour (`lineweight_mm`
  0) when the path is not also stroked, because a fill without area paints
  the pixels its boundary passes through (ISO 32000-1, 10.6.4). These
  outlines used to be left out without a diagnostic. New diagnostic
  `PDF_FLAT_FILL_AS_LINE` (`details.count`) and statistic
  `flat_fill_as_line`.
- DWG, JWW, SXF: the summaries of skipped entities (`DWG_UNSUPPORTED_ENTITY`,
  `JWW_UNSUPPORTED_ENTITY`, `SXF_PRIMITIVE_SKIPPED`: one diagnostic per kind)
  carry the number of entities in `details.count`, as the DGN and DWF
  summaries do. The number used to be in the message only.
- DGN: the summary of skipped elements (`DGN_UNSUPPORTED_ENTITY`, and
  `statistics.skipped_entity_counts`) counts each element the source draws
  once, so its `details.count` is a number of lost elements. A deleted V7
  record is not part of the drawing and is no longer reported as skipped
  (`statistics.deleted_elements` is the number of such records). Records that
  draw nothing by themselves are left out: the pole, boundary, knot and weight
  records of a B-spline, a shared cell definition, the parts of a complex
  element that is not decoded either (a raster image is one element, not one
  per scan line), and a V8 text node inside a cell, whose texts are converted
  as entities of the model. A record the reader does not decode was counted
  twice when it was inside a cell (as `UNSUPPORTED` or `UNKNOWN` and under its
  element type); it is counted under its element type. An element with a
  diagnostic of its own (`DGN_ENTITY_CONVERSION_FAILED`, a V7
  `DGN_SHARED_CELL_UNRESOLVED`) stays in the statistics and is left out of the
  summary.
- DWF: `DWF_UNSUPPORTED_ENTITY` no longer counts the entities whose conversion
  failed, and its sample sources are those of the unsupported entities only.
  Each failed entity has its `DWF_ENTITY_CONVERSION_FAILED`, as before, and
  stays in `statistics.skipped_entity_counts`.

## 0.24.1

- EXB: 3D polylines are converted, with `ezexb` 0.3.5 or later. Each becomes
  an open `LWPOLYLINE` through the XY coordinates of its stored vertices,
  which is how CAXA shows it in the drawing; the stored vertices, with Z, are
  in `metadata.exb.polyline_3d`. New diagnostic `EXB_POLYLINE_3D_PROJECTED`
  when vertices leave the XY plane. These records used to be skipped as a
  type `ezexb` does not decode. The same `ezexb` also reads on past a record
  stored with object schema 100 and no property groups, where it used to stop
  reading the block stream: the entities and block definitions behind such a
  record are converted, and block references to a definition that was not
  read resolve.
- EXB: an attribute definition placed in a space is converted as the text
  CAXA displays there, its tag, with the place, height, rotation, alignment
  and style of its stored text (`TEXT` / `MTEXT` with `source.kind`
  `AttributeDefinition`; new diagnostic `EXB_ATTRIBUTE_DEFINITIONS_DRAWN`).
  Attribute definitions inside block definitions are templates that CAXA does
  not draw and stay unconverted. `EXB_ATTRIBUTE_DEFINITIONS_SKIPPED` now
  counts only those and no longer has the action `skipped`, because nothing
  of the drawing is left out.
- EXB: the viewports of layouts are reported as `EXB_LAYOUT_VIEWPORT_SKIPPED`
  (info) and no longer as `EXB_UNSUPPORTED_ENTITY`. A viewport is the window
  of a layout onto the model and holds no geometry of its own. A drawing
  of a build that is read by the rules of its major version is not reported
  as a partial read when such viewports are its only undecoded records.
  `EXB_PARTIAL_READ` counts the other records in
  `details.unsupported_entity_count` (the viewports are in
  `details.layout_viewport_count`); for a verified build it is still
  reported with that count at 0. `source.metadata.exb` and the statistics
  keep the numbers of the reader. With `ezexb` 0.3.4 or earlier 3D polylines
  stay skipped; everything else applies to every supported `ezexb`. IR
  version unchanged.
- DWFx: a path is converted as its XPS `Path` is drawn. The Fill brush paints
  and the Stroke brush outlines, and the flags of a figure no longer replace
  them (`IsFilled` defaults to true on a path without a fill; `IsClosed` only
  says how an outline is drawn, because a fill closes every figure). A path
  with a stroke and no fill is an outline, closed or not: its closed figures
  used to become solid `HATCH` areas, and a closed figure of two points, the
  line between them, was skipped with `DWF_ENTITY_CONVERSION_FAILED`. A path
  with a fill and no stroke is an area, open or not: its open figures used to
  become outlines. A rectangle painted with one upright tile of a picture (an
  image brush) becomes an `IMAGE`; it used to be an area in the layer's
  colour. Other picture fills and fills that are not one colour (gradient and
  visual brushes) are no longer painted in one colour: the outline is kept
  when the path has a stroke, otherwise the path is skipped
  (`DWF_UNSUPPORTED_ENTITY`). Paths that draw nothing in the source (neither
  brush, or a fill without area) are left out and counted by the new
  diagnostic `DWF_UNPAINTED_PATH_IGNORED` (info). See "DWF adapter" in
  docs/IMPORTERS.md. W2D drawings (`.dwf`) are unaffected.

## 0.24.0

- KOSDIC: new importer for the drawing exchange files of the Korean
  construction CALS, `convert_kosdic_file_to_ir` / `kosdic_document_to_ir`,
  on `ezkosdic` (`pip install "cad2d-ir[kosdic]"`, also part of
  `cad2d-ir[all]`). The registry and the CLI know the format as `kosdic`, and
  `source.format` can be `"kosdic"`. A `.kos` cabinet is read by its suffix;
  the plain `.stp` form shares its suffix with STEP files of other schemas
  and is read with `source_format="kosdic"`. The first drawing sheet is
  converted as it is plotted: its views are placed and cut at their
  boundaries, symbols are resolved into their members, and items that the
  file marks as not displayed are left out. A stroke with a width becomes a
  solid `HATCH` of its outline, because an IR polyline has no width. A sheet
  with one upright view at scale 1 is moved back to the coordinates of the
  model; any other sheet keeps the coordinates of the sheet. A file without a
  sheet is read in model coordinates with its symbols as blocks. What the
  file states about its sheet and views is in `header.metadata.kosdic`. See
  "KOSDIC adapter" in docs/IMPORTERS.md and the `KOSDIC_*` diagnostics. IR
  version unchanged.

## 0.23.1

- Netcad NCZ: the names of points and of closed polygons (point numbers,
  parcel numbers) are written. The file holds a name and no position for it,
  because Netcad writes the names itself; the importer left them out. Each
  now becomes a `TEXT` on the layer and in the colour of what it names: the
  name of a point centred above the point, the name of a polygon centred on
  the horizontal line through the middle of its height, in the middle of the
  longest stretch of that line inside the polygon, as on prints made by
  Netcad. Of a name in the form block/parcel the parcel is written. The texts
  are 1.5 drawing units high; the size Netcad used, and whether it showed the
  names, are not read from the file. A name that the drawing already holds as
  a text at the point or inside the polygon is not written again. New diagnostic `NCZ_NAMES_DRAWN`;
  `NCZ_LABELS_NOT_DRAWN` now counts the labels of open paths, rectangles and
  map sheets and the names inside definitions. Statistics gain `names_drawn`
  and `names_already_text`. See "Netcad NCZ adapter" in docs/IMPORTERS.md.

## 0.23.0

- Netcad NCZ: new importer for Netcad drawings (`.ncz`),
  `convert_ncz_file_to_ir` / `ncz_document_to_ir`, on `ezncz`
  (`pip install "cad2d-ir[ncz]"`, also part of `cad2d-ir[all]`). The registry
  and the CLI know the format as `ncz`, and `source.format` can be `"ncz"`.
  The model space is converted in the stored map coordinates, X being the
  easting and Y the northing, taken as metres; elevations are left out. A
  layer keeps its name and colour, and a layer that was not displayed when the
  drawing was saved is a hidden layer (drawings saved by Netcad 8; an older
  drawing shows every layer). Points, lines, circles, arcs and texts keep
  their kind; polylines, polygons, rectangles, map sheets, triangles,
  clothoids and sampled curves become `LWPOLYLINE`. A symbol of an external
  library becomes an `INSERT` of a block with a circle and a cross, and an
  insert of a definition an `INSERT` of a block built from its members. Smart
  objects, table cells without a position, the names of points, the labels of
  paths and the painting of closed paths are not converted; each is counted
  in a diagnostic. What the file states about its producer and its coordinate
  system is in `header.metadata.ncz`. See "Netcad NCZ adapter" in
  docs/IMPORTERS.md and the `NCZ_*` diagnostics. IR version unchanged.

## 0.22.1

- EDRW: a text follows the baseline its writer stored. eDrawings' writers
  give a text a region whose first two points are the start (the text
  position) and the end of its baseline; the importer read the position only
  and drew every text horizontally. The direction of the baseline, through the
  same matrices as the position, is now the `rotation` of the `TEXT` (a text
  that runs up the sheet has 90). A text without a region, or with a region
  that carries option bits, is horizontal as before. See the text row of the
  eDrawings table in docs/IMPORTERS.md.

## 0.22.0

- JWK: the registered symbols of the DOS Jw_cad (`.jwk`) are imported
  (`convert_jwk_file_to_ir`, `import_jwk_file`, `source.format` `"jwk"`, the
  CLI format `jwk`). The native code reads the file with `ezjww-core` and
  converts its lines, arcs, points and text like the records of a JWS symbol:
  the stored model millimetres divided by the saved scale, with the scale on
  every layer (`metadata.jww.group_scale`) and in `header.metadata.jwk`. Text
  whose stored baseline the Jw_cad reference preset does not span is sized
  from that baseline (`text_sizing="stored_baseline"`, the default;
  `"reference_presets"` keeps the presets). New diagnostic codes:
  `JWK_SYMBOL_COORDINATES`, `JWK_DRAWING_SETTINGS_DEFAULTED`,
  `JWK_TEXT_SIZED_FROM_BASELINE`, `JWK_TEXT_WIDTH_FROM_PRESET`,
  `JWK_IMAGE_REFERENCE_SKIPPED`, `JWK_EMPTY_TEXT_SKIPPED`,
  `JWK_ATTRIBUTE_UNVERIFIED` and `JWK_TRAILING_DATA`. See "JWK registered
  symbols" in docs/IMPORTERS.md.
- The native code is built with `ezjww-core` 0.8.1 (was 0.7.13), and the
  `jww` and `all` extras require `ezjww>=0.8.1,<0.9`. With that reader a JWW
  block definition list above 10,000 entries is read (it came back empty), and
  a list that cannot be read to its end keeps the definitions before the
  error: the import reports `JWW_BLOCK_LIST_TRUNCATED` (error) with the counts.

## 0.21.0

- DWG, DXF: the 3D side channel (`keep_3d=True`) hands over the ACIS data of
  3DSOLID, REGION, BODY and surface entities as the drawing stores it, in a
  new list `solids` (and `blocks[name]["solids"]`): `{"id": null, "layer",
  "source_id", "kind", "format", "data"}` with the format `"sat"` (text) or
  `"sab"` (binary). The data is not interpreted here; an ACIS reader turns it
  into a shape. From a DXF file it is the text of the entity with the
  character substitution undone, or the binary data of the `ACDSDATA` section
  (2013 format and later). From a DWG file it is what `Document.acis_data()`
  of ezdwg 0.24 returns; with an older ezdwg `solids` is empty and nothing
  else changes. The entities stay counted in `unsupported` and in
  `stats.unsupported` as before, `keep_3d="stats"` does not read the data, and
  the IR document and its diagnostics are unchanged.
- DWG: with ezdwg 0.24 or later, surface entities (`SURFACE`,
  `EXTRUDEDSURFACE` and the other surface types) are counted in the
  `unsupported` list of the 3D side channel. ezdwg did not list them before.

## 0.20.2

- IDW: stored dash sequences are written to `tables.linetypes.*.pattern_mm`
  in the sign convention of that table (positive = dash, negative = gap,
  0 = dot). The importer copied the alternating dash and gap lengths as they
  are stored, all positive, which a DXF or DWG written from the IR declares
  as dashes without gaps. A dash of zero length, which inventor-kit 0.11.6
  delivers for the dots of a dotted line, is kept as a dot; the element used
  to fail with `IDW_ENTITY_CONVERSION_FAILED`. A gap that is not positive and
  a negative dash are still rejected.

## 0.20.1

- DXF: a file whose line breaks were doubled is read. A carriage return
  doubled before the line feed (CR CR LF, which a text-mode copy of a CR LF
  file leaves) is one line break, and an empty line after every line (LF LF,
  CR LF CR LF) is dropped; the code page named in the header is found through
  either. Such a file used to fail with "Invalid DXF group code at line 3".
  The import reports `DXF_LINE_BREAKS_NORMALIZED` (info) with the number of
  line breaks. A stray carriage return in front of a line break of an
  otherwise regular file no longer shifts group codes and values against each
  other. The IR of a file with regular line breaks is unchanged.
- DXF: text in which no record can be found is rejected as "Not a DXF
  document: no SECTION record found" whether or not its first lines pass for
  a group code and a value. It used to be reported as "Invalid DXF group code
  at line 1", followed by the start of the input.

## 0.20.0

- Tfas: new importer for CADWe'll Tfas drawings (`.tfs`, `.tfx`) and templates
  (`.tft`), `convert_tfas_file_to_ir` / `tfas_document_to_ir`, on `eztfas`
  (`pip install "cad2d-ir[tfas]"`, also part of `cad2d-ir[all]`). The registry
  and the CLI know the format as `tfas`, and `source.format` can be `"tfas"`.
  The drawing of the model layout is converted as Tfas shows it: a sheet
  becomes a layer, hidden where the sheet was not displayed when the drawing
  was saved; lines, arcs, circles, polylines, ellipses and texts come from
  every nesting level of pipes, ducts, placed parts and dimensions; shapes
  whose outline is stored as not drawn are left out; solid fills become solid
  `HATCH` entities behind the lines. Colours, line types and line widths are
  those of the shape or of its Tfas layer, and the shapes of a Tfas layer that
  was not displayed go to a hidden layer of their own (`eztfas` 0.1.0a3 or
  later; with 0.1.0a2 every shape takes the defaults). Coordinates are the
  stored millimetres; the drawing scale and the paper are in
  `header.metadata.tfas`. Sheets of print layouts, the symbols at the ends of
  grid lines and fills of building elements are not converted. See "Tfas
  adapter" in docs/IMPORTERS.md and the `TFAS_*` diagnostics. IR version
  unchanged.

## 0.19.3

- DWF: a drawing with many entities is imported faster. The metadata of an
  entity's style was built again for every entity, only to be found among the
  styles already kept; a style object that cannot change (`ezdwf` hands one to
  every entity drawn with the same rendition) is now looked up by the object
  first. The name of an entity's kind is no longer put in upper case several
  times per entity, and the table of a layer that exists is not built again.
  The IR is unchanged.
- SXF (SFC and P21): a large drawing is imported faster. The helpers that read
  points, colours and attributes asked `isinstance` about an abstract class
  (`Mapping`, `Sequence`) for every value, which costs several times a check
  against a built-in type; the built-in types are now told first, and the
  types found not to be mappings are remembered. The IR is unchanged.

## 0.19.2

- DRA-CAD: a drawing with objects pasted from other programs is read
  (`ezdracad` 0.1.0a5 or later). Such a drawing ends with a list of its pasted
  objects, which `ezdracad` took for a damaged file, so the whole drawing
  failed with "Failed to read DRA-CAD file". A picture pasted from the
  clipboard as a bitmap is part of the file: it becomes an `IMAGE` with the
  bytes of its bitmap file (`data`, `image/bmp`), at the rectangle DRA-CAD
  draws it in and on the layer of the object
  (`DRACAD_PASTED_PICTURE_EMBEDDED`). Any other pasted object, such as a
  metafile picture or a table of a spreadsheet, can only be drawn by the
  program it comes from and is left out; `DRACAD_PASTED_OBJECT_SKIPPED` names
  the kinds. IR version unchanged.

## 0.19.1

- MI: parts are placed with the scale and offset they are drawn with
  (`ezmi2d` 0.2.5 or later). A drawing whose views, details, frame and title
  block are drawn at different scales came out with every part at its stored
  size: a view at 1:5 five times too large next to the frame, a 20:1 detail a
  twentieth of its size. Each `INSERT` now carries the scale and position of
  its part in the units of the part it is placed in; modelspace stays in the
  units of the top part (`header.metadata.mi.top_part_scale`), and the block
  metadata states the scale and offset of each part. Drawings whose parts
  share one scale are unchanged.
- MI: empty parts that only place one child at the origin are passed through
  instead of being written as blocks (`passed_through_part_indices` on the
  placement). Drawings that nest a part inside dozens of them no longer give
  block references too deep for viewers and writers to follow.
- MI: the sheets of a multi-sheet drawing, kept on top of each other in the
  file, are laid out side by side along +X (`MI_MULTISHEET_TILED`).

## 0.19.0

- DRA-CAD importer (`cad2d-ir[dracad]`, `ezdracad` 0.1.0a4 or later):
  `convert_dracad_file_to_ir` and `source_format="dracad"` read MPZ, flat MPX,
  and MPS and MPUW drawings saved without a password, in every record
  generation DRA-CAD can save (`.mpz`, `.mps`, `.mpx`, `.mpuw`). The drawing is
  converted as DRA-CAD shows it: a dimension, a leader and a hatch from the
  lines, arcs, arrowheads and text DRA-CAD saved for them (a dimension as a
  `DIMENSION` with `definition.block`, a hatch of a named pattern as its drawn
  lines), the fills of circles, ellipses, polylines and regions as solid
  `HATCH` entities with their transparency, splines and Bezier curves as
  polylines, texts in character cells with the sizes given on the output sheet
  multiplied by the drawing scale, and images as references to their files.
  The drawing scale and the sheet are in `header.metadata.dracad`, the
  line-type patterns scale with `header.linetype_scale`, and the entities are
  listed in the order DRA-CAD paints them. Text fields print what the drawing
  says: the file name, the comment, the paper, the scales and the property set
  (`{TCODE:…}`, `{PSET:…}`; `source_name` gives the file name when the path is
  a copy under another name). Sheets become `layouts` with their windows onto
  the model as viewports, named areas keep their label, gradation hatches are
  the colour bands DRA-CAD saved, a point keeps its marker type, the faces of a
  model are drawn by their edges, and a drawing that is printed with the pen
  width of each colour gets those widths. Compound files that older releases
  saved without a class identifier and the record generation of the oldest part
  libraries are read. Nineteen `DRACAD_*` diagnostics report what was assumed,
  approximated or left out. `ezdracad` is offered under PolyForm Noncommercial
  1.0.0, so the extra is not part of `all`.
- `source.format` accepts `"dracad"`.

## 0.18.6

- MI importer: a dimension is drawn as the file stores it. An MI dimension record
  keeps its drawn form after the formatted text: the pieces of the dimension line
  and of the extension lines, the dimension arcs, the terminators, and where the
  main text, the tolerance texts and the texts before, after and below the main
  text start. `ezmi2d` 0.2.4 reads it, and the importer states it as
  `definition.rendered_paths` (lines, arcs as polylines, arrowheads as closed
  triangles) and `definition.rendered_texts` (each text with its height and
  direction), the form the DXF writer and other consumers already draw. Until now
  such a dimension was one line between its two reference points and the measured
  value. The limits of a tolerance drawn in place of the main text replace it, and
  a terminator the file stores without drawing leaves no arrowhead. With an older
  `ezmi2d`, without a text height, or for a record that does not follow the known
  layout, the dimension is converted as before.
- MI importer: dimension texts show the characters of the symbol font. The degree
  sign, the diameter sign, the plus-minus sign and the marks for minutes and
  seconds are stored as codes (private use characters in a UTF-8 file, a code
  between two control characters in an older one), so an angle of 3 degrees could
  be read as `30`. `definition.text` and the rendered texts carry the characters
  (`ezmi2d` 0.2.4).
- MI importer: a linear dimension (`DSGL`) states its dimension line.
  `definition.points.location` is a point on the dimension line (the tip of a
  terminator) instead of the text position, which stays in `text_midpoint`, and
  `definition.rotation` is the direction of the line in degrees. The line between
  the two reference points need not be parallel to it.

## 0.18.5

- MI importer: a dimension states the height and the direction of its text
  (`definition.text_height`, `definition.text_rotation` in degrees), and each of
  its tolerances the height of the tolerance text. They come from the text
  attribute record (`DTA`) the dimension points to and from the text box stored
  with it, which `ezmi2d` 0.2.3 reads; with an older `ezmi2d` they are left out
  as before. The DXF writer already wrote the text of such a dimension with
  `text_height` and fell back to 2.5 without it, whatever the size of the text
  in the drawing was.
- MI importer: the last field of a tolerance record is named
  `text_attribute_id` in `definition.tolerances` (it points to the `DTA` of the
  tolerance text). It was `alignment`, the name `ezmi2d` gave it before 0.2.3.
- DXF writer: the text of a `GENERIC` dimension that states its text height is
  written with its middle at the text midpoint and along `text_rotation`. The
  text of such a dimension started at the midpoint and was never turned, so a
  vertical dimension of an MI drawing had a horizontal value beside it. A
  `GENERIC` dimension without a text height is written as before.

## 0.18.4

- DXF writer: a clockwise arc (`ccw: false`) is written as the same curve. A DXF
  `ARC` always runs counter-clockwise from its start angle to its end angle, and
  the writer wrote the two angles of the entity as they were: a clockwise arc of
  26 degrees was read back as the other 334 degrees of the circle. The angles
  are now swapped for a clockwise arc, as the extents in the header and the
  writer of `ELLIPSE` already did. Arcs are clockwise in drawings from DGN, MI
  and HP-GL (a negative sweep) and for mirrored arcs of a projected DXF.
- DXF writer: the angles of an `ARC` outside one turn are brought into 0 to 360
  degrees (448.5 to 472.5 is written as 88.5 to 112.5). Angles already inside
  one turn are written unchanged, and an arc of a whole turn or more is written
  with equal angles, which readers take as the full circle.
- JWW importer: a solid (`SOLID`) is the polygon through its four corners in
  the order of the file, as Jw_cad fills it (checked in Jw_cad 10.02.1). The
  corners were taken in another order and, when two sides crossed, put in the
  order round their centre: a convex quadrilateral came out right, but one with
  a reflex corner (an arrow head) became another shape with several times the
  area. A solid whose opposite sides cross is now the two triangles Jw_cad
  draws and no longer a convex quadrilateral.
- DWG importer: a block without entities that a block reference names is kept
  in the block table, as an empty block. It was left out, so the reference was
  reported as unresolved (`DWG_UNRESOLVED_BLOCK_REFERENCE`) and a viewer drew a
  marker where the file draws nothing, often far from the drawing.

## 0.18.3

- DXF writer: the header states the extents of model space (`$EXTMIN`,
  `$EXTMAX`), for both targets. A program that opens the file takes its first
  view from them, and Jw_cad chooses the scale of the drawing from them: without
  them it kept the scale it had, so a drawing in real size opened far outside
  the paper. The extents are those of the geometry the entities state, the
  blocks of block references and dimensions included; a text counts with the
  box its height and the number of its characters give. A model space without
  geometry states none.
- DXF writer: an entity whose linetype is `BYLAYER` is written without a
  linetype, which means the same and is what AutoCAD writes. Jw_cad draws an
  entity that states `BYLAYER` with a solid line instead of the linetype of its
  layer, so the centre lines of a DWG became solid (the DWG importer states
  `BYLAYER` on every entity). No `BYLAYER` linetype is added to the table for
  such an entity, so `DXF_TABLE_DEFAULTED` is no longer reported for it.
- DXF writer: a true colour that is one of the six pure colours of the colour
  index (`#FF0000` red, `#FFFF00` yellow, `#00FF00` green, `#00FFFF` cyan,
  `#0000FF` blue, `#FF00FF` magenta) is written as its colour number (group 62,
  1 to 6) and no longer as a true colour (group 420), for entities, layers and
  attributes. The number is exactly that colour and every reader knows it;
  Jw_cad showed a pure red of group 420 as blue and a pure blue as red. Read
  back, such a colour is the number (`1`, not `"#FF0000"`). For DXF R12 it was
  the nearest number already; it is no longer reported as approximated
  (`DXF_R12_TRUE_COLOR_APPROXIMATED`), because it is exact.
- DXF files end their lines with CR and LF, as the files of AutoCAD do:
  `write_dxf_file()`, the `ir2dxf` and `hpgl2dxf` commands and
  `NativeDocument.to_dxf_bytes()`. Jw_cad read no entity of a UTF-8 DXF with
  Japanese layer names whose lines ended with a line feed alone. The text
  `ir_to_dxf()` returns keeps the line feed of a Python text; the new
  `dxf_text_to_bytes(dxf_text, encoding=None, *, errors="strict")` gives the
  bytes of its file, in `dxf_text_encoding(dxf_text)` unless an encoding is
  given. A caller that encoded the text itself gets the same file from it.
- DXF reader: a solid fill states `solid: true` (a `HATCH` with a solid fill,
  and the `HATCH` made of a `SOLID` or a `TRACE`), as every other importer
  states it. The key was left out, which the schema reads as `true`; a consumer
  that only fills `solid is True` drew the fills of a DXF as outlines.

## 0.18.2

- eDrawings drawings (`.edrw`): ellipses and elliptical arcs are drawn (with
  `edrawings-kit` 0.2.5 or later, which reads their records). They were
  skipped with `EDRW_ELEMENT_UNSUPPORTED`. An ellipse becomes an
  `ELLIPSE` (a `CIRCLE` or an `ARC` when both axes are equal); the two stored
  half-axes are read as conjugate half-diameters, so a curve that a view matrix
  mirrors or shears keeps its shape and its direction.
- eDrawings drawings with several sheets: the further sheets (`layouts`) are in
  the millimetres of their own paper. When the model space was divided by a
  view scale, the layouts were divided by it too while their paper kept its
  size, so a viewer showed one corner of each. The model space now takes its
  scale from the views of its own sheet (it used the views of every sheet), and
  a scale within single precision of 1:n is 1:n (`paper_scale` 96, not
  95.999997). A layout says `metadata.edrw.coordinates: "paper"`.
- eDrawings drawings: font sizes stored in object units are used as heights on
  the sheet, like world-space sizes. Their texts were all drawn 2.5 mm high
  (`EDRW_TEXT_HEIGHT_ASSUMED`).
- eDrawings drawings of early SOLIDWORKS writers: the width tag in front of a
  text (`<SWTS=0.050000>582TEXT`) is removed; the stored width is kept in
  `metadata.edrw.stored_width` (IR units). When a view reaches past the paper,
  the orientation of the paper comes from the sheet format alone.
- Inventor drawings (`.idw`): when no sheet can be shown because the drawing ran
  out of one of inventor-kit's work limits, the `ImporterError` says so (`IDW
  drawing exceeds the reader limits: segment major …`, with the limit the
  reader named). It used to read `unsupported IDW profile: segment major …`,
  which told the user of a large drawing that its Inventor version was not
  supported. A segment kind without a framing profile beside the drawing's
  own `Dl…` segments (drawings of every generation carry some) no longer hides
  the limit.
- eDrawings drawings: a view that stores only the 3D model it shows and no 2D
  line work is reported with the new warning `EDRW_VIEW_NOT_PROJECTED`
  (`details.views` out of `details.total_views`; `views_not_projected` in the
  statistics). eDrawings projects the model of such a view when it opens the
  file, so the drawing has the annotations of the view but not its outlines.
  It used to be converted without a word about the missing outlines. A view's
  name text and the hole markers it keeps switched off are not line work.
- EXB: engineering symbols (surface roughness, geometric tolerance, datum,
  section marker), part numbers, tables and BOM tables are drawn. `ezexb`
  returned them with the display records CAXA cached, and the importer skipped
  them as kinds without an IR mapping. Those records are now exploded into the
  entity list as `LINE`, `ARC`, `CIRCLE`, `LWPOLYLINE`, `TEXT` / `MTEXT`, solid
  `HATCH` and `INSERT` (`EXB_CACHED_DISPLAY_EXPLODED`, info). Each record keeps
  its own layer, explicit colour, width and linetype; a ByBlock value is the
  entity's, and a hidden record or entity is `visible: false`. The values,
  table cells and associations of these entities are still not decoded.
- EXB, with an `ezexb` later than 0.3.3: the `CachedDisplay` kind (a symbol,
  part number or table of a save version whose fields `ezexb` does not decode, a
  3D view, an array, an unknown record class) is drawn the same way; block
  arrowheads of a dimension are `INSERT` entities in its `*EXB_D<id>` block;
  the three-point angle dimension is an `ANGULAR` dimension; arcs and circles
  with scaled or non-perpendicular stored vectors and polylines with a zero
  normal are converted (`EXB_CURVE_BASIS_NORMALIZED`, info); a construction line
  becomes a `LINE` across the extent of its space or block
  (`EXB_CONSTRUCTION_LINE_CLIPPED`, warning). With `ezexb` 0.3.3 nothing changes
  for these: it does not return them.
- EXB: `EXB_PARTIAL_READ` is no longer reported for a drawing of a build that is
  not verified whose only remaining read diagnostics describe entities that
  were drawn from their cached display records or read as CAXA draws them. The
  message of `EXB_UNSUPPORTED_ENTITY` names what is still skipped (records
  without cached display records: viewports, images, embedded objects).
- IR version unchanged: the new entities use existing kinds and fields.

## 0.18.0

- The DXF writer and the entity conversion of the JWW / JWS importer exist
  once, in Rust. They were written twice since 0.17.21: in Python here and in
  Rust in `cad2d-ir-native`, kept equal by tests. The Python implementations
  are removed and `cad2d-ir` now depends on `cad2d-ir-native` of the same
  version (the dependency used to point the other way). `ir_to_dxf` validates
  the document and hands it to the native writer; the importer makes what
  comes from the header of a file (layers, line types, pens, metadata) and
  leaves the entities to the native conversion. The native code now covers
  everything the Python code did: DXF R12 and R2010, every entity kind, paper
  space layouts and the entity map for the writer; JWS symbols, drawings whose
  strings are UTF-8, entities on a layer the header does not have and embedded
  images that do not decompress for the importer. Nothing falls back to
  Python, and `Unsupported` is no longer raised by this package.
- The output is the one the Python code made: before it was removed the two
  were compared byte for byte on the tests, on real drawings of every format
  and on generated documents. `native/tests/golden` now holds the DXF of a set
  of documents as files, for DXF R12 and R2010 with their diagnostics and
  entity maps; a change of the writer's output shows as a difference there.
  What does differ from 0.17.22 is listed in the next items.
- DXF export is several times faster and takes less memory than the Python
  writer did. A `dict` is handed to the native writer one entity at a time
  (with `consume=True` each entity is let go as it is taken), and without what
  the writer never reads: the `source` of an entity, and the `metadata` of the
  kinds that are written from their fields alone. For a large drawing the
  export then stays under the peak of the import that made the document.
- Installation: `pip install cad2d-ir` also installs `cad2d-ir-native`, from a
  wheel on Linux (x86_64 and aarch64, glibc), Windows (x86_64) and macOS
  (universal2) for every Python from 3.10. On another platform `pip` builds
  its source distribution, which needs a Rust toolchain. `cad2d-ir` cannot be
  used without the native code any more.
- The `jww` extra requires `ezjww>=0.7.13,<0.8` (it accepted `>=0.2.6`): the
  reader the native code is built with, or a later one. The header of a file is
  read by `ezjww`, its entities by the native code.
- DXF export writes the same text in every process for a document with names
  that differ only in case (a dimension style `Standard` next to `STANDARD`,
  two such layers, line types or text styles). The Python writer went through
  such names in the order of a `set`, which changes from one process to the
  next, so which of the names was kept could change between two runs.
- DXF export takes a text with the two halves of a surrogate pair as two code
  points (as a lenient decoder leaves them): the pair is written as the
  character it stands for, and a half without the other as U+FFFD. The Python
  writer returned a `str` that no encoder accepts.
- DXF export with `validate=False` raises `ValueError`, naming the entity, for
  a document it cannot read (a required key that is missing, a value of
  another type). The Python writer raised `KeyError`, `TypeError` or
  `AttributeError`, depending on where it met the value. Geometry blocks of
  `GENERIC` dimensions that are nested more than 64 deep, or that name each
  other in a circle, are a `ValueError` as well (they ended in
  `RecursionError`).
- JWW import: the message of `JWW_IMAGE_DECODE_FAILED` ends with the reason the
  native reader gives (`incomplete deflate stream`), not the one of Python's
  `gzip`. For a hand-made `dict` handed to `jww_document_to_ir`, the parts of
  a dimension that have no `base` get one with zeros in
  `definition.source_geometry`; a `dict` from `ezjww` always has it, and the
  import of a file is unchanged.
- New: `cad2d_ir.importers.jww.import_jww_file(path, options=...)` reads a JWW
  file into a document held in native code (`NativeImportResult`, whose
  `document` is a `cad2d_ir_native.NativeDocument`). `document.to_dict()` is
  the `dict` of `convert_jww_file_to_ir`, and `document.to_dxf_bytes()`
  writes DXF without the entities becoming Python objects. It replaces
  `cad2d_ir_native.jww.convert_jww_file`.
- New: `convert_ir_to_dxf_text(..., entity_map=False)` leaves the entity map
  out, for a caller that does not read it.
- `cad2d_ir_native`: `write_dxf(document, target_version=..., curve_segments=...,
  generic_dimensions=..., entity_map=..., consume=...)` replaces `ir_to_dxf`,
  and `NativeDocument.to_dxf` takes the same options. Both return the entity
  map as a third item. `convert_jw_document`, `sample_ellipse`,
  `sample_spline` and `text_cells` are new, and the module
  `cad2d_ir_native.jww` is gone. The package no longer depends on `cad2d-ir`
  and is not meant to be installed on its own.

## 0.17.22

- DXF R2010 export writes line weights AutoCAD and ODA keep. Group 370 was the
  width in hundredths of a millimetre as it came (17 for a 0.17 mm pen); DXF
  has a fixed set of line weights, and readers take any other value for "by
  layer", so such lines lost their width. A width is now written as the nearest
  line weight DXF has (0.17 mm as 18, 0.08 mm as 9, 0.42 mm as 40), for
  entities and for layers. One `DXF_LINEWEIGHT_NORMALIZED` diagnostic (info)
  counts the widths that were written as another value; a width DXF has is
  written as before.
- DXF export leaves out temporary (construction) points: `POINT` entities with
  `temporary: true`, as the JWW import makes of the temporary points of
  Jw_cad. Jw_cad shows them and does not plot them; written as `POINT` they
  became part of the drawing. Each one is reported with
  `DXF_TEMPORARY_POINT_SKIPPED` (info) and named in the entity map. This holds
  for R2010 and R12.
- `cad2d-ir-native` writes the same DXF and the same diagnostics for both.

## 0.17.21

- New package `cad2d-ir-native` (experimental, under `native/`): the JWW import
  and the DXF R2010 writer in Rust, on a typed form of the IR. Its output is the
  one of the Python importer and writer (the tests compare them byte for byte),
  and what it has not learnt raises `Unsupported` so that a caller falls back
  to Python. It is released with `cad2d-ir` under the same version and pins it;
  `cad2d-ir` stays pure Python and does not depend on it. See
  `native/README.md`.
- Releases are built by CI: the tag `v<version>` builds `cad2d-ir` and the
  `cad2d-ir-native` wheels for Linux (x86_64, aarch64), Windows (x86_64) and
  macOS (universal2), tests each wheel on its platform and publishes all of
  them together. `scripts/check_release.py` checks that the versions agree.
- PDF import places a mirrored image where the page shows it. An image whose
  matrix flips it (the row axis clockwise of the column axis, as in
  `1 0 0 -1` or `-1 0 0 1`) was written as if it were not flipped: the `IMAGE`
  started at the wrong corner, so it sat beside its place, and with
  `embed_images=True` the picture was upside down. The entity now starts at
  the far end of the row axis and the embedded PNG has its rows reversed, so
  the placement and the picture match the page. `metadata.pdf.mirrored` is
  still recorded.

## 0.17.20

- The `idw` extra requires `inventor-kit>=0.10,<0.11`. From 0.10 `inventor-kit`
  installs CadQuery/OCCT only through its own `cadquery` / `occt` extras, so
  `cad2d-ir[idw]` no longer pulls them in and the `cq-acis` override that kept
  them out is not needed. An environment that set
  `override-dependencies = ["cq-acis; python_full_version < '0'"]` for this
  reason can drop it. IDW reading is unchanged.

## 0.17.19

- PDF import joins the strokes of a dashed line. A printer driver draws a dashed
  line as its dashes, each one a stroke of its own; strokes of one pen on one
  straight line with even gaps now become a single `LINE` with a linetype that
  carries the measured pattern (`PDF_DASHED_LINES_REBUILT`). Plain dashed lines,
  chain lines and double-chain lines are read. Lettering drawn as lines, hatch
  lines broken by labels and shapes filled with scan strokes are left alone, and
  dashed arcs are not joined. `rebuild_dashes=False` turns it off.
- PDF import sorts a PDF without optional content groups into layers: `TEXT`,
  `FILL`, `IMAGE`, and strokes by linetype class and line width (`LINE_0.25`,
  `CENTER_0.13`), with the colour in the name when there are several
  (`PDF_LAYERS_INFERRED`). `infer_layers=False` keeps everything on layer `0`.
- PDF import takes the plot scale from the title block when the dimensions do
  not settle it (`SCALE 1:50`, `縮尺 1/100`, or a bare ratio beside such a word;
  `PDF_SCALE_FROM_TITLE_BLOCK`, `paper_scale.labelled_scale`).
  `header.metadata.pdf.paper_scale` has `method` (`"dimensions"` or
  `"title_block"`) and `known`, which is true also for a scale of 1:1.
- PDF statistics have `dashed_lines_rebuilt`, `dash_pieces_joined`,
  `inferred_layers`, `strokes` and `short_strokes` (straight strokes under 1 mm:
  a plot whose text was drawn as lines has thousands).

## 0.17.18

- DXF export uses less memory on a large drawing, with the same output. The
  group pairs of the file are no longer copied whole to escape `%%`, to find the
  code page or to join the sections, and the text is joined a chunk of lines at
  a time; the copies and the list of all lines took about as much again as the
  pairs themselves.
- `convert_ir_to_dxf_text(..., consume=True)` and `ir_to_dxf(..., consume=True)`
  use the IR up: the model space entities are taken out of
  `document["entities"]` as they are written (the list is empty afterwards), and
  blocks for dimensions are added to the document itself rather than to a deep
  copy. For a caller that does not need the IR again.

## 0.17.17

- `keep_3d="stats"` (`ImportOptions`, `convert_file_to_ir`, `convert_dwg_file_to_ir`,
  `convert_dxf_file_to_ir`, `convert_dxf_text_to_ir`): the 3D side channel with
  its counts only (`stats_only: true`, no `curves`, `faces`, `inserts` or
  `blocks`). The lists hold every curve of a drawing as points, about as much
  memory as the IR, and are thrown away for a flat drawing; a caller can read
  the counts first and import again with `keep_3d=True` when the drawing has
  3D content.
- The side channel `stats` have `faces_3d`, the triangles that are not
  horizontal, and `levels`, the distinct heights of the planar curves and the
  horizontal triangles together. A horizontal `SOLID` or `TRACE` (a dimension
  arrow) is a face, but nothing a flat drawing cannot show.

## 0.17.16

- DXF import uses about half the memory on a large drawing (a synthetic 72 MB DXF of
  435,000 entities: peak 2.27 GB → 1.06 GB, and 16 s → 10 s), with the same IR.
  The header variables that pick the text encoding are looked up in the HEADER
  section only; the whole file was split into lines for each of them. The lines
  are counted for `DXF_DECODE_REPLACED` only when something was replaced. The
  file's bytes and text are let go once split into group pairs, the pairs are not
  copied to decode `\U+` escapes or to group them into records, and the model
  space records are let go as their entities are built.

## 0.17.15

- JWW import: an entity's `color` is the ACI Jw_cad writes for its pen color when
  it exports a DXF, the ACI closest to the pen's printer color recorded in the
  file (`header.metadata.jww.pens`), with pen color 2 always 7. The pen colors
  101-356 (the SXF colors and the user colors) take their printer colors the same
  way. Before, the pen colors 1-9 followed a fixed table that does not match
  Jw_cad (pen color 2, black, was 5, blue), and the pen colors 101-356 were taken
  as ACI numbers themselves, so a drawing in SXF black (101) came out in a pale
  green. Black and white are 7, where Jw_cad writes SXF black as 250. Without a
  pen table the numbers for Jw_cad's default colors are used. See
  `docs/IMPORTERS.md`.

## 0.17.14

- DXF R2010 export: the file has the structure AutoCAD and ODA read a DXF
  R2000 or later file by: all nine symbol tables (VPORT, LTYPE with ByBlock,
  ByLayer and Continuous, LAYER, STYLE, VIEW, UCS, APPID with ACAD, DIMSTYLE
  with the styles the dimensions name, BLOCK_RECORD), a block record for
  model space, paper space and every block, the blocks `*Model_Space` and
  `*Paper_Space`, the owner (group 330) of every table record and entity,
  `CLASSES`, and the named object dictionary with `ACAD_GROUP` in `OBJECTS`.
  ODA rejected the file before. Blocks whose name starts with `*` are marked
  anonymous. The handles given before stay as they were.
- DXF R2010 export: `$DWGCODEPAGE` names the code page the characters of the
  drawing ask for (as for R12; the text itself stays UTF-8). Without it ODA
  garbled the `MTEXT` of a drawing it saved as R2000.
- DXF R2010 export: the horizontal justification (72) and the second point
  (11, 21) of a `TEXT` are in its first `AcDbText` group, where AutoCAD and
  ODA read them; they were in the second one, so centered and right-aligned
  texts lost their alignment there. A linear dimension has the subclass
  `AcDbAlignedDimension` before `AcDbRotatedDimension`.
- DXF R2010 export: every boundary path of a `HATCH` ends with its number of
  source objects (97). A pattern hatch without the lines of its pattern
  (`pattern_lines`) is written as its boundary polylines
  (`DXF_HATCH_PATTERN_EXPLODED`): AutoCAD and ODA drop a `HATCH` whose pattern
  has no lines.
- DXF export: an `INSERT` with an affine `transform` is written with the
  insertion point, rotation and signed scale factors the transform has, so
  rotated, scaled and mirrored blocks land where the transform puts them. The
  transform was left out, and the block was placed without it. A transform
  that shears is written without the shear (`DXF_INSERT_TRANSFORM_OMITTED`,
  now `approximated`).
- DXF export: a dimension read from DWG is written with its points, which the
  DWG importer keeps under the names of their DXF groups (`defpoint`,
  `defpoint2` to `defpoint5`), and with the rotation of a linear dimension;
  they were left out, so the definition point was at the origin and the
  other points were missing.
- DXF export: names of layers, linetypes and text or dimension styles lose
  the characters AutoCAD does not allow in a name (`<>/\":;?*|,=` and control
  characters), which become `_` (`DXF_SYMBOL_NAME_NORMALIZED`). AutoCAD and
  ODA reject such a table record, and the entities on a layer named `*…`, as
  some applications keep in DWG, were not shown. Two names stay two names.
- DXF import: the rotation of an `MTEXT` comes from its direction (groups 11
  and 21) when it has one, as AutoCAD and ODA write it; only group 50 was
  read, so their rotated `MTEXT` came in unrotated.
- DXF export: two percent signs that start no control code (`50%% off`, a
  text that ends with `%%`, as CAXA and Jw_cad texts have them) are written as
  `%%%` each; AutoCAD and ODA read `%%` as the start of a control code and
  dropped them. The control codes of a text read from DXF (`%%c`, `%%%`,
  `%%123`) stay as they are.
- New `cad2d_ir.mtext.mtext_dxf_codes`: the width factors and fonts CAXA gives
  Latin and CJK characters (`\W0.8^0.7;`, `\W^0.8;`, `\fArial^SimSun||;`)
  become one DXF code, or the characters of one script in braces with their
  own code (`{\W0.8;中文}AB`), and `\A3;` is removed. `mtext_lines` reads
  the result as it read the CAXA form. The EXB importer rewrites `MTEXT` text
  with it (`EXB_TEXT_ESCAPE_NORMALIZED` counts the texts in
  `details.texts_with_script_codes`), and the DXF export rewrites the `MTEXT`
  of a drawing CAXA saved as DWG or DXF.
- EXB importer: a deviation or fit tolerance that ends with `|c;` (or any
  other letter) becomes a stack as `|a;` and `|b;` do; CAXA draws them all
  one value above the other. It was left in the text as written.

## 0.17.13

- DXF R12 export: the text is stored in the Windows code page its characters
  ask for, and `$DWGCODEPAGE` names it: ANSI_932 for Japanese and plain ASCII
  drawings as before, ANSI_936 (GBK) for simplified Chinese, ANSI_949 for
  Korean, ANSI_950 for traditional Chinese, ANSI_1252 and the other
  single-byte pages for European, Cyrillic, Greek, Turkish, Hebrew, Arabic,
  Baltic and Thai text. R12 output always declared ANSI_932, and
  `write_dxf_file` raised `UnicodeEncodeError` for a character outside it.
  `IrToDxfResult.encoding` and the new `dxf_text_encoding(dxf_text)` give the
  codec for the text `ir_to_dxf` returns, and `resolve_dxf_output_encoding`
  takes that text as `dxf_text`. `DXF_R12_CODEPAGE_SELECTED` reports a code
  page other than ANSI_932. An explicit `encoding` for AC1009 has to be the
  one the file declares, which is no longer always CP932.
- DXF R12 export: in the text of `TEXT`, `ATTRIB`, `ATTDEF` and `DIMENSION`
  the diameter signs `⌀` and `∅` become `%%c`, and `Ø`, `°` and `±` become
  `%%c`, `%%d` and `%%p` where the code page has no such character. A
  character the code page still cannot store becomes its compatibility form
  where the code page has that (`2` for `²`, `μ` for the micro sign, `mm`
  for `㎜`), and `?` otherwise, or `_` in the name of a layer, block,
  linetype or text style and in a font file, where two names stay two names
  (`DXF_R12_CHARACTERS_REPLACED`).
- DXF export: an aligned `TEXT`, `ATTRIB` or `ATTDEF` (centered, right,
  middle and so on) has its first point (groups 10 and 20) at the estimated
  left end of its baseline; the alignment point stays in groups 11 and 21.
  The first point was a copy of the alignment point, and a program that
  ignores the alignment, as Jw_cad does, drew a centered text from its centre
  and a right-aligned one from its right end.
- DXF export and import: string values use the caret notation of DXF in
  both directions. A caret is written as `^ `, since AutoCAD and ODA read `^`
  and the character after it as one control character (the caret of a stack
  such as `\S+0.1^-0.2;` was lost there), and the reader turns `^ `, `^J`,
  `^M` and `^I` back into a caret, line feed, carriage return and tab. A
  multi-line attribute, written with `^J`, now reads back with its line
  breaks; stacks from AutoCAD (`\S1^ 2;`) lose the space. Other `^`
  sequences are read as they are.
- DXF import: the Y scale factor of an `INSERT` (group 42) defaults to 1 when
  the group is missing. It followed the X scale factor, and since AutoCAD and
  ODA leave out a factor of 1, a block mirrored in X (group 41 = -1 alone) was
  drawn mirrored in both axes.
- EXB importer: the text of a block attribute (`attribute_texts`) is the plain
  text of its lines, and a width code in it becomes the `width_factor` of the
  attribute. CAXA stores the contents and the value of an attribute with the
  inline codes of its text (`{\W0.667^0.667;d4}`, `\W0.667;\W^0.667;d4`),
  and the value was kept as it was, so the codes were shown and written to
  DXF as text.
- DXF import: a DXF before AutoCAD 2007 that names ANSI_936, ANSI_949,
  ANSI_950, ANSI_874 or one of ANSI_1250 to ANSI_1258 in `$DWGCODEPAGE` is
  decoded in that code page. Only ANSI_932 and ANSI_1252 were known, and the
  others were read as UTF-8 or CP932.

## 0.17.12

- New module `cad2d_ir.mtext` for the inline codes of `MTEXT` text:
  `mtext_lines` (the lines without the codes, each with its width factor and
  its height), `mtext_layout` and `mtext_baselines` (where each baseline lies
  below the insertion point), `mtext_plain` and `mtext_source_text`. The codes
  are the ones AutoCAD writes; the two-value width factor and the stack with a
  height that CAXA writes are read as well. See "MTEXT inline codes" in
  docs/SCHEMA_NOTES.md.
- DXF R12 export: the `TEXT` entities an `MTEXT` becomes hang below its
  attachment point, one line apart, as the lines of the `MTEXT` do. They were
  written left-aligned with the first baseline on the insertion point, whatever
  the attachment, and 1.2 heights apart, so a top-left `MTEXT` came out one
  line too high and a centered one off to the right. Each `TEXT` also gets the
  width factor of its line (from `\W`, the entity or its text style) and the
  height `\H` gives the line; an empty line keeps its room.
- DXF export: an `MTEXT` from DWG is written with its stored inline codes
  (`metadata.dwg.raw_text`) as long as `text` was not edited. The fonts,
  heights, colours and width factors of such a text were lost, since `text`
  has no codes.
- DXF export: a GENERIC dimension that carries the geometry the source drew
  (`definition.block`, with its base point at the origin) is written as that
  geometry. It was reduced to a line between the measured points, if any, and
  a text of the default height at the text position.
- DXF export: an `MTEXT` longer than 250 characters is written in groups 3
  with the rest in group 1, as DXF asks for.
- DXF import: the value of a multi-line attribute is read with `mtext_plain`,
  which keeps text behind a toggle such as `\L`.

## 0.17.11

- DWG importer: `tables.text_styles` carries the `width_factor` of a text style
  when it is not 1.0, as the DXF importer does. An `MTEXT` has no width factor
  of its own and is drawn with the one of its style, so a renderer could not
  know that such a text is narrower or wider than its font.
- DXF export: the `width_factor` an `MTEXT` entity carries itself (EXB, SXF and
  MI importers) is written as the inline code `\W…;` in front of the text. A
  DXF `MTEXT` has no group for it, and the factor was dropped, so the text came
  out at the natural width of its font. For DXF R12 every `TEXT` such an
  `MTEXT` becomes gets the factor. Factors outside 0.1 to 10 are not written
  for an `MTEXT`.
- EXB importer: a deviation tolerance that ends with `|a;` and a fit tolerance
  that ends with `|b;` become the stack `\S…^…;` as the other way round always
  did. They were left in the text as written
  (`\D\H0.707x;+0.021^0|a;`).
- EXB importer: a superscript, subscript or stack loses the height code CAXA
  writes behind `\S` (`m\S\H0.7x;2^;` becomes `m\S2^;`), which is no part of a
  DXF stack. `EXB_TEXT_ESCAPE_NORMALIZED` counts them in `details.stacks`.

## 0.17.10

- SXF importer: a TEXT's `width_factor` is the stored box width against the
  width of its character cells (a full-width character one cell as wide as the
  text is high, a half-width one half a cell) instead of 0.6 of the height per
  character. Full-width text that fills its cells now has the factor 1.0; it
  had 1.67, which made the text 1.67 times too wide when the IR was written to
  DXF or drawn with the factor. The stored width stays in
  `metadata.sxf.width`.
- HP-GL importer: a label's `width_factor` fits the text to the length the
  plotter lays it out on (the character cells from the first to the last one;
  a plotter advances by one and a half character widths) instead of being the
  width-to-height ratio of one character, which made a label line about a
  third of its length.

## 0.17.9

- EXB importer: drawings written before the compound-document format
  (signature `CaxaEbForWindows`, CAXA 2005 and earlier) are imported instead
  of being rejected with "Unsupported legacy EXB file". They are read with the
  legacy profile of `ezexb` 0.3.3: one model space of `LINE`, `CIRCLE`, `ARC`,
  `LWPOLYLINE`, `POINT` and `TEXT` / `MTEXT` in which blocks, dimensions,
  tables and hatches are already flattened, with layers, colours, linetypes,
  line widths, text alignment, rotation, fit-to-box and text styles
  (`EXB_LEGACY_FORMAT`). `EXB_PARTIAL_READ` is reported for such a drawing only
  when content was lost. The `exb` extra now needs `ezexb>=0.3.3`.
- EXB importer: a colour, linetype or line width whose source is ByBlock is
  written on the entity when `ezexb` supplies its value (the members of a
  flattened legacy group); a ByBlock entity inside a block definition is
  unchanged.
- EXB importer: POINT records become `POINT` entities instead of an
  `EXB_UNSUPPORTED_ENTITY` warning.

## 0.17.8

- EXB importer: a hatch or solid boundary arc or ellipse whose stored sweep,
  radius or angles are not finite no longer aborts the conversion with
  `OverflowError: cannot convert float infinity to integer`; the curve is
  skipped, and a sweep beyond a full turn is sampled as one turn.

## 0.17.7

- DWG importer: strings every entity repeats are one object each: the layer
  handle in `metadata.dwg` (per layer, kept in the conversion context), the
  source kind (per entity type) and the built-in linetype names. The IR is
  unchanged; with ezdwg 0.19.2 the peak of reading production drawings of
  185,000 to 220,000 entities is 518 MB and 662 MB instead of 540 MB and
  691 MB (638 MB and 808 MB with ezdwg 0.19.1).

## 0.17.6

- DWG importer: the per-entity type checks test the concrete `tuple`, `list`,
  `dict` and `float` types before the `Sequence` / `Mapping` ABCs, whose
  `isinstance` was the larger part of `_json_safe` (every DIMENSION copies its
  whole `dxf` into `source_geometry`) and of the point checks; `validate_ir`
  compiles the entity id pattern once. The IR is unchanged (the same JSON for
  29 R2010+ production drawings); with the same ezdwg, importing three
  production drawings of 5-9 MB takes 0.2-1.3 s (2-9 %) less.

## 0.17.5

- DWF importer: `entity_provenance=False` (the option JWW, IDW and EXB already
  honour) omits every entity's `source` dictionary; the shared `metadata.dwf`
  stays. `visible` is written only when it is false (the schema default is
  true), and the entities that share a line weight share one `lineweight_mm`
  float. The key count decides a dictionary's size class: a LINE with 11 keys
  took 464 bytes, with 10 or fewer it takes 272. A plot set of 1.75 million
  entities spent 520 MB on the entity dictionaries and 450 MB on their
  `source`; read for display only it now takes about 850 MB less.

## 0.17.4

- DWF importer: reads with `ezdwf.open_drawing(..., consume=True)` (ezdwf
  0.0.13) when it is available, so the drawing stays in the Rust core, each
  sheet's entities are materialized a chunk at a time while they are converted,
  and every converted chunk is released from the core. A 4 MB DWFx plot set
  with 4.7 million points took 2.5 GB as Python objects before, and a plot set
  of 171,000 paths peaked at 3.2 GB with the Rust drawing and the IR both alive.
  `dwf_drawing_to_ir` accepts such a reader (sheets without entities plus
  `entities(index)` / `markup_entities(index)`) as well as a `Drawing`.
- DWF importer: the constant part of every entity's `metadata.dwf` (sheet,
  stream, resource, markup flag, style, clip / mask / group / glyph counts) is one
  shared dictionary per combination; a plot set of 1.7 million entities spent
  600 MB on identical copies. Entities with their own data (`colored_points`,
  `image`, `mtext_formatting_detected`) get a copy of the shared dictionary plus
  those keys. The `approximation` dictionaries of sampled curves are shared the
  same way, per source kind and segment count, and so are the `{"dwf": ...}`
  wrappers, layer names and colour strings.
- DWF importer: curves are sampled by their length. `curve_segments` (96 for a
  full circle) stays the ceiling, but a curve of known sheet units gets no more
  pieces than its length in millimetres over a 0.25 mm step (at least 2), so a
  0.5 mm arrowhead arc or bezier takes 2 pieces rather than 96. A DWFx plot set
  with 1.9 million path segments sampled into tens of millions of points before.

## 0.17.3

- DWF importer: the sheets of a multi-sheet DWF are laid out on a grid in the
  IR modelspace (`DWF_MULTISHEET_TILED`) instead of all landing on the same paper
  coordinates. Up to four sheets form a row, more a grid of about `sqrt(n)`
  columns, with cells the size of the largest paper and a gap of a tenth of the
  cell width. The first sheet keeps its coordinates; every sheet's `offset`,
  `cell` and `placed_bounds` are in `source.metadata.dwf.sheets`, the grid in
  `header.metadata.dwf.sheet_grid`. Sheets with mixed units stay flattened.
- DWF importer: raster `Image` records become `IMAGE` entities. PNG and JPEG
  data is embedded as it is; raw rows and Group 4 data (bare or TIFF-wrapped,
  `group4x_mapped`) are decoded to PNG by ezdwf 0.0.12 (`Image.to_png`), with the
  record's two colors and their transparency. One `DWF_IMAGE_EMBEDDED` diagnostic
  counts them; `DWF_IMAGE_DECODE_FAILED` names a record that did not decode. With
  an older ezdwf those records stay `DWF_UNSUPPORTED_ENTITY`.

## 0.17.2

- DWF importer: an arc whose end angle is below its start angle crosses zero
  counterclockwise, as W2D defines it. 315 to 45 degrees was emitted clockwise, the
  270 degrees on the other side, for about one in five arcs and ellipses in real files.
- DWF importer: an ellipse with one zero axis becomes the straight line its arc
  sweeps. It failed with "ellipse axes must be non-zero" and was dropped.
- DWF importer: a strip of two triangles that form a convex quad is one polygon, which
  removes the seam along the shared edge and halves the memory of such hatches. Every
  other strip keeps its triangles.
- DWF importer: reads without ezdwf's raw W2D records (`keep_raw=False`, ezdwf
  0.0.11), which saves a quarter of the memory of reading a large drawing. The per-sheet
  `content_shift` from ezdwf is kept in `source.metadata.dwf.sheets`.

## 0.17.1

- JWW importer: a layer hidden in the file (state 0, or a group in state 0) has
  `visible: false` as well as `plot: false`. It was only `plot: false` (nothing
  at all for a hidden group), so renderers drew content Jw_cad hides. The raw
  states stay in `metadata.jww`.
- DXF export of GENERIC dimensions: the auxiliary lines and points of a JWW
  dimension are written only in SXF mode. In mode 0 those slots are unused
  storage with zeros or stale coordinates, and every dimension added four stray
  points and a zero-length line, sometimes far outside the drawing.
- DXF export of GENERIC dimensions: the value text's angle is taken as degrees,
  which is what JWW stores. Converting it again rotated a vertical dimension's
  text to 5156.62 degrees (116.6 on screen).

## 0.17.0

- New EDRW importer (`cad2d-ir[edrawings]`, backed by `edrawings-kit` 0.2):
  reads the drawing sheets of an eDrawings file (`convert_edrw_file_to_ir`,
  `edrawings_document_to_ir`, `--format edrw`, suffix detection). Each sheet is
  composed from the stored segment tree and modelling matrices; the first
  drawing sheet is the model space and further sheets are `layouts` with their
  own paper (`EDRW_SHEETS_AS_LAYOUTS`), and the sheet is divided by the
  dominant view scale so the IR is at real size (`EDRW_VIEW_PLACED`,
  `EDRW_SCALE_APPLIED`, `header.metadata.edrw`). Lines, polylines, circles,
  arcs, markers and texts map one to one; filled polygons (arrowheads, glyphs)
  become solid hatches and outlined ones closed polylines; text the writer
  stroked into line work stays geometry (`EDRW_TEXT_AS_GEOMETRY`); dimensions
  are the lines and text eDrawings saved. Units come from edrawings-kit's
  drawing-plane profile, the writer's sheet size or a paper fit
  (`EDRW_UNITS_*`); visibility is evaluated inside the sheet, as eDrawings
  shows it; the projected 3D models are skipped. The `edrw` source format is
  added to the schema.

## 0.16.3

- DGN importer: text stored as UTF-16 behind a byte order mark (`FF FE` +
  UTF-16LE, seen in V8 production drawings in Latvian, Czech and English) is
  decoded as such instead of through the drawing's code page, which kept the
  mark as `ÿþ` and a NUL after every character (the DWG writer then rejected
  the text). Such strings do not take part in the code page probe.
- iCAD SX importer: the `icad` extra requires `icadkit` 0.3.12, which reads
  leader notes whose drawn leader has more than three points and keeps one
  undecodable record from failing the whole drawing.

## 0.16.2

- EXB importer: requires `ezexb` 0.3, which reads every CAXA product build of
  majors 10–18 with the rules of its major version (production drawings came
  from eleven builds outside the verified set). A build outside that set is
  reported as `EXB_PRODUCT_BUILD_UNVERIFIED` (info, `details.product_build`)
  and no longer counts as a partial read; `EXB_PARTIAL_READ` stays for
  drawings with records that could not be decoded.
- IDW importer: the `idw` extra requires `inventor-kit` 0.9.1, which frames the
  production generations without native captures (segment majors 15–18, 21, 22,
  27 and 30) as candidate profiles and keeps sheets displayable where the field
  checks used to fail closed (43 of 51 failed production drawings now read).

## 0.16.0

- New ICD importer (`cad2d-ir[icad]`, backed by `icadkit` 0.3.10): reads the 2D
  drawing area of an iCAD SX file (`convert_icad_file_to_ir`,
  `icad_document_to_ir`, `--format icd`, suffix detection). Every 2D view is
  placed on the sheet by its saved placement record (origin and scale) and the
  sheet is divided by the dominant view scale, so the IR is at real size with
  the scale and the paper in `header.metadata.icd` (`ICD_2D_VIEW_PLACED`,
  `ICD_2D_SCALE_APPLIED`, `ICD_2D_SHEET_DETECTED`). Points, lines, circles
  and arcs map one to one; texts keep their line origins (vertical writing is
  split per character); dimensions become `DIMENSION` entities with the saved
  arrowheads, lines and value text in a `*ICD_D<n>` block; hatches become their
  saved lines. Line width and style codes map to provisional widths and dash
  patterns, palette colours stay in metadata, and undecoded record types are
  counted (`ICD_2D_*` diagnostics, see docs/DIAGNOSTICS.md). The extra is kept
  out of `all` because icadkit ships no Linux aarch64 wheel. `source.format`
  and `EntitySource.format` accept `icd` (IR version unchanged).
- ICD importer: the record types icadkit 0.3.10 decodes are mapped too.
  Ellipses and elliptical arcs become `ELLIPSE`, free curves `LWPOLYLINE`s
  through their knots (`ICD_2D_CURVE_AS_POLYLINE`), leader notes their text,
  a solid arrowhead and the leader lines (`ICD_2D_LEADER_AS_LINES`), symbols
  their drawn point markers, lines, arcs and text runs
  (`ICD_2D_SYMBOL_ITEMS`). Angle dimensions are `ANGULAR` with the legs
  through the vertex and the angle as `measurement`; the leader variant of
  diameter and radius dimensions is complete. Dimension blocks draw only the
  items iCAD marks as drawn (no hidden measured circles or mirrored
  arrowheads), and the `0x10` flag of projected lines no longer hides the
  width index.
- ICD importer: legacy documents (big-endian V1L9–V7L1 and little-endian
  V7L2–V7L5) now yield their texts and dimensions (icadkit decodes their
  CP932 runs), free curves are interpolated smoothly through the knots,
  line-information records of P&ID and circuit drawings (type 224) are
  drawn from their framed items with the saved name in
  `metadata.icd.symbol`, and records without drawing geometry (motion
  verification, line information without items) are counted as attribute
  records (`ICD_2D_ATTRIBUTE_RECORDS`) rather than unsupported types.
- ICD importer: chamfer dimensions (type 29) are `GENERIC` dimensions with
  the chamfer size as `measurement` (no partial note), balloons (type 34)
  draw their circle, and the linear `measurement` is the measured distance
  projected on the dimension line, as iCAD SX saves it.
- ICD importer: 2D views without a placement record keep their own
  coordinates (old drawings save the sheet layout there) and are laid out
  side by side only when their saved extents overlap (`details.layout` of
  `ICD_2D_PLACEMENT_MISSING`), underlined view labels draw their underline
  as a `LINE`, 3D projection frames (type 211) count as attribute records,
  vector primitives (type 12) and
  the strokes of surface-texture symbols (type 28) are drawn as segments,
  and private-use characters in texts (iCAD SX's own symbol glyphs) are
  counted (`ICD_2D_TEXT_PRIVATE_USE`).

## 0.15.2

- DXF export: a text style names the font *file* AutoCAD looks for. Jw_cad,
  SXF and most other sources name a Windows face (`ＭＳ ゴシック`), which used
  to go into group 3 unchanged; AutoCAD read it as a missing SHX font,
  substituted one and showed Japanese text as `?`. The new `cad2d_ir.fonts`
  maps faces, families, PostScript names and font files of the fonts Windows
  and Office ship (`msgothic.ttc`, `HGRGM.TTC`, `arial.ttf`, ...). R2010 output
  also keeps the TrueType family in the style's `ACAD` xdata (with an `APPID`
  table), so AutoCAD picks `MS PGothic` rather than the first face of
  `msgothic.ttc`. An unknown face keeps its name as the family and gets a file
  that draws its script (`msgothic.ttc` for Japanese). SHX fonts pass through;
  `STANDARD` becomes `txt`.
- DXF import: text styles keep the SHX big font (group 4) as `big_font` and the
  TrueType family of the `ACAD` xdata as `family`; the DXF writer writes both
  back. A big font such as `extfont2.shx` is what draws Japanese text in an SHX
  style, and it used to be dropped on the way through the IR.
- DWG import: texts keep their text style. The style table is read with
  `ezdwg.raw.decode_write_tables` (font file and big font per style), and TEXT,
  ATTRIB and MTEXT refer to their style by name; before, every text was put on
  `STANDARD` with no font, so a DWG drawn in `msgothic.ttc` or with
  `extfont2.shx` lost its fonts on the way to DWG or DXF. A style missing from
  the table falls back to the file's `Standard`. `dwg_document_to_ir` takes
  the table as `text_styles_by_handle`.
- `TextStyleDef` gains the optional `big_font` and `family` (IR version
  unchanged). `cad2d_ir.fonts.face_name()` gives writers that name fonts by
  face (JWW, SXF) the face for a font file or family.

## 0.15.1

- JWW import: an entity whose own pen width is 0 (most Jw_cad entities) gets its
  pen color's printed width from the file's pen table as `lineweight_mm`, in
  model space and in block definitions. Jw_cad prints such entities at that
  width, so every consumer of the IR (renderers, DXF/DWG/SXF writers) now sees
  the widths without knowing the Jw_cad rule. `metadata.jww.pen_width` stays 0
  so a JWW writer can leave the width to the pen table again; an explicit pen
  width still wins. Pens without a width in millimetres (0, or dots without a
  recorded dpi) add nothing. JWS symbols carry no pen table and are unchanged.
  `JWW_PEN_TABLE_PRESERVED` reports the count in
  `details.entities_with_pen_color_width`.

## 0.15.0

- `ImportOptions(keep_3d=True)` (DWG and DXF): the importers hand back the
  geometry they had before projecting to XY in `ImportResult.model3d`, a
  dictionary outside the IR (`cad2d_ir.model3d`, side-channel version 1):
  world-space polylines sampled from lines, arcs, circles, ellipses, polylines
  (bulges expanded), splines, leaders and multilines (`curves`), triangles from
  3DFACE, SOLID/TRACE, polyface and polygon meshes and DXF MESH (`faces`),
  block references with their 3D placement matrix (`inserts`, MINSERT cells
  expanded), the same lists per block definition (`blocks`), counts of 3D
  entities nobody can read yet such as 3DSOLID/REGION/BODY/surfaces
  (`unsupported`), and `stats` (`curves_total`, `curves_3d`, `elevations`,
  `faces`, `inserts`, `unsupported`). Entries carry the IR entity id when an IR entity
  exists and the source handle. `convert_file_to_ir`, `convert_dwg_file_to_ir`,
  `convert_dxf_file_to_ir` and `convert_dxf_text_to_ir` accept `keep_3d`
  (`DxfToIrResult.model3d`). The IR document and diagnostics are unchanged
  with or without the option. Paper-space entities are not collected. DWG
  circles, arcs and lightweight polylines stay in the XY plane at their
  elevation until ezdwg exposes their extrusion.

## 0.14.2

- Version alignment release.

## 0.14.1

- HP-GL adapter options: `label_mode="label"` emits one TEXT per label line
  (lines grouped by glyph geometry, bytes outside Roman-8 re-decoded as
  Shift_JIS with `HPGL_TEXT_ENCODING_GUESSED`, lines crossing the clip kept
  with `HPGL_TEXT_CLIP_APPROXIMATED`), `model_page` promotes one page to the
  model entities (`HPGL_PAGE_PROMOTED`, page metadata in
  `header.metadata.hpgl`), `operation_metadata=False` omits the per-operation
  tables. The pen-down mark at the start of a drawn vector is no longer
  repeated as a POINT (plotter drivers lower the pen before every segment, which
  doubled the entity count).
- `[hpgl]` requires ezhpgl 0.1.0a2 (PS plot size, device-control commands and
  palette range of real plotter-driver output).

## 0.14.0

- New EXB importer (`cad2d-ir[exb]`, backed by `ezexb` 0.1): reads CAXA CAD
  (电子图板) drawings natively (`convert_exb_file_to_ir`, `exb_document_to_ir`,
  `--format exb`, suffix detection). The first space becomes the model
  entities and further spaces layouts; coordinates are millimetres at real
  size, with the drawing scale and the paper measured from the frame block
  in `header.metadata.exb` (`EXB_UNITS_ASSUMED_MM`, `EXB_PAPER_DETECTED`).
  Lines, circles, arcs, polylines, text (height × drawing scale, 3×3
  alignment grid, `%c %d %p %x` and tolerance escapes normalised), block
  references with attached attributes, hatches and solids (sampled
  boundaries, pattern kept as metadata), NURBS, ellipses and the five
  dimension types (rebuilt from the cached presentation in a dimension
  block) are converted; records `ezexb` cannot decode are skipped with
  `EXB_UNSUPPORTED_ENTITY`, and the reader always runs in partial mode with
  raised budgets (`DEFAULT_PARSE_BUDGETS`, `parse_options`). Everything
  assumed is disclosed by the new `EXB_*` diagnostic codes. See "EXB
  adapter" in docs/IMPORTERS.md and "EXB drawings" in docs/SCHEMA_NOTES.md.
- Schema: `source.format` accepts `exb` (additive).
- The `all` extra includes `ezexb`.

## 0.13.0

- New PDF importer (`cad2d-ir[pdf]`, backed by `pypdfium2`/PDFium): reads the page
  objects of a vector PDF natively and rebuilds CAD structure. Straight segments
  become `LINE`/`LWPOLYLINE`; cubic Beziers shaped like circular arcs become
  `ARC`/`CIRCLE` and other curves exact `SPLINE`s; polylines that trace a circle
  are refitted (`PDF_POLYLINE_ARC_REFITTED`); closed shapes under 0.1 mm become
  `POINT`s; fills become solid `HATCH`es or,
  for thin rectangles, lines with the rectangle width; stroke width, colour and
  dash arrays become `lineweight_mm`, `color` and named linetypes; optional
  content groups become layers; rectangular clips are applied; text is regrouped
  from the text page into `TEXT` runs with height, rotation, width factor and
  font; images keep their placement (`embed_images=True` embeds PNG). Pages are
  tiled along +X (`pages=` selects), `/Rotate` and `/CropBox` are applied, and
  `scale="auto"` recovers the plot scale from the dimension texts and scales the
  drawing to model millimetres when enough of them agree. `cad2d-ir import`
  accepts `.pdf`; `convert_pdf_file_to_ir` is public. Everything inferred is
  disclosed by the new `PDF_*` diagnostic codes.
- New `cad2d_ir.paper_scale` module: dimension-text based plot scale recovery
  (`estimate_scale`, `snap_paper_scale`) and `scale_entity` for every IR kind.
- Schema: `source.format` accepts `pdf` (additive).

## 0.12.5

- Importers: `isinstance` checks against `Mapping`, `Sequence` and `Iterable`
  now use the `collections.abc` classes instead of the `typing` aliases. The
  aliases go through `typing`'s instance check on every call, which the DWG,
  JWW, SXF, MI, DWF, IDW and DGN importers (and `layouts`/`tolerance`) make
  once or more per entity; on a 150k-entity DWG about a million such checks
  cost two seconds. Behaviour is unchanged.

## 0.12.4

- DXF import: `IMAGE` entities are read together with their `IMAGEDEF` objects
  (OBJECTS section) into `IMAGE` entities with the same mapping as the DWG
  importer: the lower-left corner, the drawn width and height, the rotation of
  the column axis, the file path in `href` (`DXF_IMAGE_LINKED`) and the DXF
  values (pixel size, vectors, display properties, clip boundary, definition
  name) in `metadata.dxf.image`. A missing definition keeps the placement
  (`DXF_IMAGE_DEF_MISSING`); a clip boundary is not applied
  (`DXF_IMAGE_CLIP_IGNORED`) and mirrored or sheared axes keep only the
  rotation (`DXF_IMAGE_AXES_APPROXIMATED`). Images were dropped with the plain
  "Unsupported DXF entity skipped" warning before; images inside blocks and
  on layouts are read too.
- DXF export: `IMAGE` entities are written to AC1024 output as `IMAGE`
  entities with their `IMAGEDEF` and `IMAGEDEF_REACTOR` objects, the
  `ACAD_IMAGE_DICT` dictionary, `RASTERVARIABLES` and the `CLASSES` records;
  a file without images keeps the sections it always had. A linked image
  keeps its `href`; an embedded one is written as a reference to its file name
  (`DXF_IMAGE_REFERENCED`), since a DXF never carries the pixels. The pixel
  count comes from `metadata.dxf.image`/`metadata.dwg.image` or the
  PNG/GIF/BMP/JPEG header of the embedded data, else one pixel per drawing
  unit is assumed (`DXF_IMAGE_SIZE_ASSUMED`). AC1009 output still skips images
  (`DXF_IMAGE_SKIPPED`, now also for an image without a positive size).
- DWG import: the `name` of an `IMAGE` is its file name (the IMAGEDEF name
  stood in before); the IMAGEDEF name stays in
  `metadata.dwg.image.definition_name`.

## 0.12.3

- DWG import: raster image placements (`IMAGE`, decoded by `ezdwg` 0.16 or
  later together with their `IMAGEDEF`) become `IMAGE` entities with the
  lower-left corner, the drawn width and height (pixel step × pixel count) and
  the rotation of the column axis. A DWG references the file by path and never
  embeds the pixels, so the path goes to `href` (`DWG_IMAGE_LINKED` counts
  them) while the pixel size, the pixel vectors, display properties and the
  clip boundary stay in `metadata.dwg.image`. A clip boundary is not applied
  (`DWG_IMAGE_CLIP_IGNORED`) and mirrored or sheared pixel axes keep only the
  rotation of the column axis (`DWG_IMAGE_AXES_APPROXIMATED`). Images were
  skipped as `DWG_UNSUPPORTED_ENTITY` before.

## 0.12.2

- DGN V8 import: the level table read by `ezdgn` 0.2.8 (`document.levels`) is
  applied to the layers. `tables.layers[*].metadata.dgn` gains the level
  `name`, `number` and the ByLevel `line_weight`, `line_style` and
  `color_index`, reported by `DGN_V8_LEVEL_TABLE_APPLIED`; an element whose
  header holds the ByLevel sentinel `0xffffffff` resolves through its layer.

## 0.12.1

- JWW import: the printer pen table of the file (the line width Jw_cad prints
  each pen color with, read by `ezjww` 0.7.1 as `header["pens"]`) is kept under
  `header.metadata.jww.pens` with the width in millimetres resolved from the
  file's unit (1/100 mm, or dots over the recorded dpi), and reported by
  `JWW_PEN_TABLE_PRESERVED`. Entities keep `lineweight_mm` only for an explicit
  pen width, so colour-dependent widths survive a round trip and a renderer
  resolves them through the table.

## 0.12.0

- JWS import: Jw_cad registered symbols (図形登録, `.jws`, versions 351, 420,
  600 and 700) are read through `ezjww` 0.7's `read_jws_document`
  (`convert_jws_file_to_ir`, `jws_document_to_ir`, `--format jws`, suffix
  detection). The entities are JWW records and convert like a JWW drawing's,
  in the paper millimetres of the drawing the symbol was registered from;
  the insertion origin, the scale denominator of each layer group and the
  recorded bounds go to `header.metadata.jws` and are not applied
  (`JWS_SYMBOL_COORDINATES`). Layers are created for the group/layer pairs in
  use, named `<group>-<layer>`, each with its group scale in
  `metadata.jww.group_scale`; the drawing settings a symbol does not store
  fall back to the Jw_cad defaults (`JWS_DRAWING_SETTINGS_DEFAULTED`). A
  `^@BM` placement becomes an `IMAGE` with `href` only, since a symbol has no
  image archive (`JWS_IMAGE_REFERENCE_ONLY`). See "JWS registered symbols" in
  docs/IMPORTERS.md and "JWS symbols" in docs/SCHEMA_NOTES.md.
- `source.format` accepts `jws`. The shared `JWW_*` diagnostics name the
  format (JWW or JWS) in their messages; their codes are unchanged.
- The `jww` / `all` extras accept `ezjww` 0.7. JWS import needs 0.7
  (`MissingOptionalDependencyError` otherwise); JWW import is unchanged.

## 0.11.0

- `IMAGE` entity (schema `0.3.0`): a raster image placed by its lower-left
  corner, `width`, `height` and optional `rotation`; `data` carries the file
  bytes as base64 with `mime_type` when the source embedded them, otherwise
  `href` keeps the external path. See "Images" in docs/SCHEMA_NOTES.md.
- JWW: `^@BM` image placement texts become `IMAGE` entities. Files from the
  version-700 image archive (`ezjww` 0.6 `images`) are decompressed and
  attached (`JWW_IMAGE_EMBEDDED`); external or missing files keep the path
  (`JWW_IMAGE_LINKED`), undecodable archive entries are reported
  (`JWW_IMAGE_DECODE_FAILED`). Jw_cad's trailing placement parameters stay in
  `metadata.jww.image_params`. Earlier versions kept the raw `^@BM%temp%...`
  string as drawing TEXT.
- DXF export skips `IMAGE` entities with `DXF_IMAGE_SKIPPED` (no IMAGEDEF
  support yet) instead of the generic unknown-kind diagnostic.
- New conversions default to IR version `0.3.0`; `0.2.x` documents stay valid.
- The `jww` extra accepts `ezjww` 0.6.

## 0.10.8

- SXF: the sheet and the partial drawings are kept. `header.metadata.sxf.sheet`
  holds the paper (A0-A4 or FREE, orientation, millimetres) and
  `header.metadata.sxf.partial_drawings` the partial drawings placed on it,
  with their coordinate system (mathematical or geodetic), placement, angle,
  ratios and scale; each entity names its partial drawing in
  `metadata.sxf.partial_drawing`. `ezsxf` flattens the placements, so
  `entities` stays in sheet coordinates and a writer can now put the entities
  back into partial drawings at the original scale. SFC reads the structure
  from the resolved model, P21 from the STEP records (`DRAWING_SHEET_REVISION`,
  `PLANAR_BOX`, `DRAUGHTING_SUBFIGURE_REPRESENTATION` with the `$$SXF_FM_` /
  `$$SXF_FG_` prefixes, `SYMBOL_TARGET`). New diagnostics
  `SXF_PARTIAL_DRAWING_FLATTENED` (info) and `SXF_PARTIAL_DRAWING_AMBIGUOUS`
  (a part placed in several partial drawings). See "Sheet and partial
  drawings" in docs/IMPORTERS.md.
- SXF: `ezsxf.build_drawing` (public since ezsxf 0.3.1) is used when present.
- `cad2d_ir.__version__` matches the package version again.

## 0.10.5

- Paper space is kept apart from model space. `entities` is model space; the
  sheets of a DXF or DWG drawing (frame, title block, notes on paper) are
  `layouts`, each with its name, tab order, paper and its own entities in
  paper coordinates. See "Layouts" in docs/SCHEMA_NOTES.md. Both importers
  mixed the two. The DXF importer read the entities of the current sheet
  (group 67 = 1) as model space. The DWG importer dropped those, and read the
  entities of every other sheet as model space, because it did not know the
  block records of the sheets. Paper coordinates are millimetres or inches on
  the sheet and have nothing to do with model coordinates, so a 420 x 297
  frame landed inside or beside a model that is thousands of units wide. In
  real-world drawings this concerns 60 of 1,342 DXF files (19,870 entities in
  model space; in 33 of them the sheet overlaps the model) and 62 of 483 DWG
  files (26,344 entities in model space), while the DWG importer dropped
  17,281 entities of current sheets.
- Viewports. A layout lists the windows through which it shows model space
  (`viewports`): the window on the sheet, the model-space point at its center,
  the height of the shown region and the view twist, the layers that are
  frozen in it and whether it is switched off. `height / view_height` is the
  scale of the view. The DXF codec reads and writes them, including the view
  that R12-R14 files keep in extended data; the DWG importer needs `ezdwg`
  0.12.12, which decodes viewport geometry and layout objects for the first
  time. The viewport that stands for the sheet itself is left out. A DWG and
  the DXF export of the same drawing give the same layouts, sheet entities and
  viewports.
- A drawing that is drafted on a sheet is the drawing. When model space holds
  no entity, the active sheet (or the first one with entities) becomes
  `entities`, and `header.metadata.<format>.promoted_layout` names it
  (`DXF_LAYOUT_PROMOTED`, `DWG_LAYOUT_PROMOTED`). 4 of the DWG drawings above
  came out empty before (5,147 entities); 7 DXF drawings (12,773 entities)
  keep the result they had by accident.
- The DXF export writes one layout: the active sheet, or the first one with
  content. Its entities carry group 67 = 1 and, in R2010 output, its viewports
  follow as `VIEWPORT` records (R12 keeps the view in extended data, which is
  not written: `DXF_R12_VIEWPORT_OMITTED`). The writer produces no `OBJECTS`
  section and therefore has one paper space; other sheets are reported with
  `DXF_LAYOUT_OMITTED`. `entity_map` entries of a sheet have the scope
  `layout:<name>`. Exported and read back, 309 real-world drawings with
  layouts return the same model space, the written sheet and all 539 of its
  viewports.
- DWG 3D polylines are read: projected to XY with straight segments, like the
  DXF importer reads them (`DWG_NONPLANAR_PROJECTED` counts the ones that
  leave the plane). They were skipped as unsupported: 9,974 polylines in 32 of
  483 real-world drawings, more than half of all entities in one of them. One
  whose vertices cannot be read is still skipped, in strict mode too. R13/R14
  files need `ezdwg` 0.12.12.
- DXF meshes are skipped with `DXF_MESH_SKIPPED` instead of being joined into
  a path (39 meshes in 6 of 1,342 real-world drawings). A polyface mesh keeps
  its face records between its `VERTEX` records, and the importer read them as
  vertices at the origin: 18 such meshes had become polylines with 28,721
  vertices, 19,004 of them at (0, 0). A polygon mesh is a grid of points, not
  a path either. The DWG importer skips both as before.
- A spline-fit DXF `POLYLINE` follows its fitted vertices. The control points
  of its frame (`VERTEX` flag 16), which the file stores in front of them, were
  part of the path: 1,255 points in 99 polylines of 10 real-world drawings.
- Feature control frames (`TOLERANCE`) are drawn: the box of each row, the
  lines between its compartments and one centered `TEXT` per compartment, with
  the characters of the GDT font as Unicode symbols (position, flatness,
  diameter, maximum material condition, ...). The IR has no entity for them:
  the DXF importer skipped them, and the DWG importer produced an `MTEXT`
  holding the raw string with its formatting codes. The text height is the
  one of the dimension style (DXF: `DIMTXT` times `DIMSCALE` from the
  `DIMSTYLE` table, with the overrides of the entity; DWG: as `ezdwg` reports
  it) and the gap is `DIMGAP`, half the text height when unknown. Compartment
  widths are estimated, since no font is at hand (`DXF_TOLERANCE_EXPLODED`,
  `DWG_TOLERANCE_EXPLODED`). The parts keep `source.kind == "TOLERANCE"` and
  the string in `metadata.<format>.tolerance_text`.
- DXF 3D polylines that leave the XY plane are reported
  (`DXF_POLYLINE_3D_PROJECTED`); they were projected silently.
- A DWF text with formatting codes (`MTEXT`) carries `attach: bottom_left`: its
  position is the start of its baseline, and without `attach` an `MTEXT` hangs
  below its insert point.
- `statistics["layouts"]` and `statistics["converted_layout_entities"]` of the
  DWG importer count what stays in `layouts`. `DWG_PAPERSPACE_ENTITY_SKIPPED` is
  no longer emitted.
- A strict conversion applies to sheets as it does to model space: a malformed
  entity on a sheet stops it. None of the real-world drawings that converted
  in strict mode before fails for that reason.

## 0.10.4

- Justified text sits where the drawing has it. DXF and DWG store two points
  for a text: the left end of its baseline and, for any justification other
  than left / baseline, the point it is justified at. Both importers put the
  first point into `insert` and kept `halign` / `valign`, so every renderer
  (and the DXF export, which writes `insert` as the justification point) moved
  the text: half a text height down for `middle`, a full height for `top`, the
  whole text width to the left for `right`. `insert` is now the point the
  justification refers to. "Aligned" and "fit" texts (DXF group 72 = 3, 5)
  become `left` / `baseline` at the first point and "middle" (4) `center` /
  `middle` at the second; the DWG importer used to report `right` for the first
  two. In real-world drawings, 5,452 of 9,191 DWG texts and 1,272 of 6,327 DXF
  texts are justified. With the fix, the anchor and justification of all 742
  texts compared between a DWG and the DXF export of the same drawing agree.
  See "Text anchor" in docs/SCHEMA_NOTES.md.
- Block attributes keep their place. `INSERT.attribute_texts` holds one text
  per attribute with its position, height, rotation, justification, layer and
  color, and `visible: false` for an invisible attribute. `attributes` alone
  (tag to value) said nothing about where a value is drawn, so the DXF importer
  dropped the geometry and the DXF export wrote every attribute at the
  insertion point with height 1. The DXF codec reads and writes the `ATTRIB`
  records in full, including multi-line attributes (the text of their embedded
  `MTEXT`). In DXF drawings with attributes, they are a fifth of all text.
- DWG attributes belong to their block reference. Each `ATTRIB` is attached to
  the `INSERT` that owns it (`attribute_texts` and `attributes`), wherever that
  reference lives. It used to become a `TEXT` in model space even when its
  reference sits inside a block definition, at block-local coordinates, or in
  paper space. `statistics["attached_attributes"]` counts them. R2007 and later
  files need `ezdwg` 0.12.11 to decode their attributes at all. The attributes
  of a DWG and of the DXF export of the same drawing agree in tag, value,
  position, height, justification, layer and visibility (77 of 77 compared).
- Attribute definitions (`ATTDEF`) appear where the drawing shows them, in DXF
  and DWG alike. A constant definition inside a block is a `TEXT` of that block
  with its value. A definition outside of a block is a `TEXT` with its tag,
  which is what the source application displays there (the DWG importer used
  the default value). Templates inside blocks and invisible definitions are not
  drawn. The DXF importer used to skip every `ATTDEF`.
- Layers that are off or frozen carry `visible: false` (DXF: a negative color
  number or flag bit 1; DWG with `ezdwg` 0.12.11 or later). The DXF export
  writes such a layer as off.
- DWG layers carry `plot` and `lineweight_mm`, and DWG entities `lineweight_mm`
  and `visible: false` for the invisibility flag (`ezdwg` 0.12.11 or later).
  Every DWG layer used to be plotted and visible, and no lineweight was known.
  Compared against DXF exports of the same drawings, the visibility, plot flag
  and lineweight of 1,673 layers and the visibility and lineweight of 32,824
  entities agree.
- The text of DWG `TEXT` and `MTEXT` entities of R2007 and later is right with
  `ezdwg` 0.12.11: earlier releases returned another string for about 6% of
  the `TEXT` and 11% of the `MTEXT` entities of such drawings. Dimension text
  overrides of these versions are filled as well (`definition.text`).
- A DWG `TOLERANCE` without a text height is skipped with
  `DWG_UNSUPPORTED_ENTITY` instead of failing the conversion. `ezdwg` 0.12.11
  decodes these entities for the first time (earlier releases never did) and
  takes the height from the dimension style; the height is 0 when that style
  cannot be read. With an earlier cad2d-ir, such an entity stops a strict
  conversion.
- R13/R14 DWG files (`ezdwg` 0.12.11 or later) yield their block references,
  multi-line text, hatches, solids, splines, attributes and dimensions, with
  block contents in their block. See docs/IMPORTERS.md.
- The default (non-strict) validator checks `attribute_texts` and the layer
  flags.

Older `ezdwg` releases keep working; they only lack the new data.

## 0.10.3

- Hatch pattern definitions reach the IR. A pattern fill (`solid: false`) carries
  `pattern_lines`: the families of parallel lines that make up the pattern
  (direction, a base point, the offset from one line to the next and an optional
  dash pattern), in drawing coordinates and already rotated and scaled.
  `pattern_angle` and `pattern_scale` record the rotation and scale the source
  states. Until now the IR only had the pattern name, so a renderer could not
  draw the lines that are in the drawing. The DXF codec reads and writes the
  definition, and the DWG importer fills it (`ezdwg` 0.12.10 or later). A hatch
  without a definition in its source stays as before. See docs/SCHEMA_NOTES.md.
- DWG linetypes (`ezdwg` 0.12.10 or later). `tables.linetypes` holds the
  linetype table with its dash patterns, layers carry their linetype, and
  entities carry `linetype` and `linetype_scale`. Every DWG entity used to be
  `BYLAYER` on `CONTINUOUS` layers. Checked against DXF exports of the same
  drawings: 300 linetype patterns, 1,648 layer linetypes and the layer, linetype
  and linetype scale of 31,334 entities agree.
- DWG block contents stay in their block. The owner of an entity now comes from
  the placement stored in its common entity data. The owner reported by the
  type-specific decoders is absent for splines, hatches, solids and ellipses, so
  those entities left their block for model space, at block-local coordinates,
  and a model-space insert could land in a block. In drawings compared against
  their DXF export, 1,996 of 28,857 entities sat in the wrong place; all
  entities of R2000 and later files agree now. R13/R14 files have no stored
  placement and keep the old behaviour.
- DWG blocks that share a name no longer overwrite each other. The last one keeps
  the name, the others are renamed (`DWG_DUPLICATE_BLOCK_NAME_RENAMED`), and no
  block body is lost.
- A DWG `DIMENSION` names the block that holds its saved graphics in
  `definition.block`, like DXF-derived dimensions. The reference is resolved by
  handle, so it is right even when block names repeat. Renderers and the DXF
  export then use the saved graphics instead of rebuilding them from the
  definition points.
- DWG attribute definitions inside block definitions are no longer drawn. They
  are templates: a block reference shows the values of its own `ATTRIB`
  entities, so the definition text doubled every attribute of a title block.
  Constant definitions stay, and invisible attributes are skipped as well
  (`DWG_HIDDEN_ATTRIBUTE_SKIPPED`).
- JWW line types follow the settings of the file (`ezjww` 0.3.3 or later): the
  bit pattern and printer pitch of line types 2-9 and 16-19, the segment lengths
  of SXF-compatible line types, and user-defined SXF line types, which were
  `BYLAYER` and are now `SXF_USER_17`-`32` with their pattern.
  `header.metadata.jww.line_type_settings` tells whether the file's settings
  (`"file"`) or the Jw_cad defaults (`"default"`) were used. In 808 real-world
  JWW files, 37% use another printer pitch than the default and 139 define
  line types of their own.
- DXF export keeps one value per line. A line break inside a text value used to
  be written as is, which shifted every following group code and made the file
  unreadable; multi-line `MTEXT` from the DWG and MI importers triggered it.
  `MTEXT` breaks become `\P`, and other values use the caret notation (`^J`).
- The default (non-strict) validator checks the new hatch fields.

Older `ezdwg` and `ezjww` releases keep working; they only lack the new data.

## 0.10.2

- Linetype scale reaches the IR. `header.linetype_scale` carries the global scale
  (DXF and DWG `$LTSCALE`) and entities carry `linetype_scale` (DXF group 48);
  both are omitted when they are 1. A dash is
  `pattern_mm * header.linetype_scale * entity.linetype_scale` drawing units
  long. The scale used to be dropped, so the dash patterns of real-size model
  space drawings (`$LTSCALE` 50 to 2000 in architectural files) came out hundreds
  of times too short for any renderer. DXF export writes both back; R12 output
  keeps `$LTSCALE` and reports a per-entity scale with
  `DXF_R12_LINETYPE_SCALE_OMITTED`. Group 48 after an entity-specific subclass
  marker (the MTEXT column width) is not read as a linetype scale.
- JWW line types follow the Jw_cad numbering: 2-4 are dashed lines, 5-6 chain
  lines, 7-8 double-dot chain lines and 9 the construction line type. The
  importer had named 3-9 after a different sequence (`DASHDOT`, `CENTER`, `DOT`,
  ...), so a chain line (5) became a dotted line and construction lines became
  `DOT2`. The linetypes are now `JWW_DASHED1`-`3`, `JWW_DASHDOT1`-`2`,
  `JWW_DIVIDE1`-`2`, `JWW_CONSTRUCTION`, the double-length types
  `JWW_DASHDOT_X2`, `JWW_DIVIDE_X2`, `JWW_DASHED_X2`, `JWW_DASHED_X4` (pen
  styles 16-19) and `SXF_*` for SXF-compatible line types (pen style 30 + SXF
  code, listed only when used). Their `pattern_mm` is the default pattern stored
  in JWW headers at the default printer pitch, in millimetres on paper (see
  docs/IMPORTERS.md). **This renames the linetypes of JWW-derived IR**; consumers
  that match on the old names need updating.
- `tables.linetypes.*.plot` (boolean, default true). `false` marks a linetype that
  is shown on screen but never printed; the JWW construction line type sets it.
- SXF linetype definitions carry `pattern_mm`: predefined line types use the SXF
  Ver.3.1 reference pitches and user-defined ones the pitch list of their
  `user_defined_font` feature (SFC only). They previously had a description only.
- The default (non-strict) validator checks the new fields.
- DXF encoding detection no longer trusts `$DWGCODEPAGE` over the bytes. DXF text
  is UTF-8 from AC1021 (AutoCAD 2007) on, yet writers keep declaring the system
  codepage (`ANSI_932` on Japanese systems); such files were decoded as CP932, so
  every Japanese layer name and text came out as mojibake with U+FFFD
  replacements. UTF-8 is now selected when the non-ASCII bytes are valid UTF-8
  and the file is AC1021 or later, or the declared codepage cannot decode them
  (`encoding_source` reads `utf-8-probe ($DWGCODEPAGE=... ignored)`). The same
  rule applies to binary DXF strings. In a corpus of 1,342 real-world DXF files
  this affected about 180.

## 0.10.1

- IDW: `IDW_VIEW_RASTER_ONLY` now recognizes views whose only stored display item
  is their own raster cache image (every view in Inventor 2027 files). 0.10.0
  counted such views as vector views because the image item is listed in the
  view's item ids.

## 0.10.0

- New IDW (Autodesk Inventor drawing) importer behind the `idw` extra
  (`inventor-kit>=0.6,<0.7`, Python 3.11+). It maps the saved sheet display
  (`inventor_kit.read_drawing_file`) directly to IR: polylines, affine ellipse
  arcs (exact `CIRCLE`/`ARC`/`ELLIPSE` recovery through a 2x2 SVD), filled arcs
  and triangle batches as solid `HATCH`, and text with cap-height sizing,
  line splitting and AIGDT symbol mapping. Inventor's internal centimetres are
  scaled to millimetres and disclosed (`IDW_UNITS_ASSUMED_CM`); multiple
  sheets are tiled along +X; raster view caches and image placements stay in
  `source.metadata.idw` with `IDW_IMAGE_NOT_IN_IR` / `IDW_VIEW_RASTER_ONLY`.
  `.idw` dispatches through `convert_file_to_ir` and the CLI; the new
  `convert_idw_file_to_ir` and `idw_document_to_ir` entry points are public.
- `source.format` accepts `idw`.
- The `idw` extra is intentionally not part of `all`: `inventor-kit` declares
  `cq-acis` (CadQuery/OCCT) for IPT/IAM geometry that the IDW path never
  imports. See the README for excluding it.

## 0.9.11

- SXF (SFC/P21) import keeps circles, arcs and ellipses as IR `CIRCLE` / `ARC` /
  `ELLIPSE` entities instead of sampled `LWPOLYLINE`s. `ezsxf` 0.1.2 attaches the
  exact curve to each curved path, already transformed through compound-figure
  placements; a placement with unequal X/Y ratios turns a circle into an
  `ELLIPSE` (principal axes are recovered from the conjugate semi-diameters) and
  a mirrored placement flips the arc direction. DXF output of SFC drawings is
  therefore editable again: a real drawing with 2,057 arcs previously produced
  2,057 polylines. Splines and clothoids are still approximated, and with
  `ezsxf` < 0.1.2 the importer falls back to the sampled polyline as before.
- DGN (V7) text: strings stored in MicroStation's 16-bit form (`FF FD` marker
  followed by one little-endian word per character, used by Japanese drawings for
  multi-byte text) are unpacked before codepage decoding. They previously came
  out as mojibake and pushed the whole file onto the latin-1 fallback.

## 0.9.9

- DXF import decodes AutoCAD text escapes for characters outside the file
  codepage: `\U+XXXX` (Unicode) and the MIF form `\M+nXXXX` (CJK codepages).
  Writers such as ezjww emit these for non-ASCII text in `ANSI_1252` files;
  they previously reached the IR as literal escape sequences.
- The `jww` / `all` extras accept `ezjww>=0.3` (ezjww 0.3.0 adds JWC reading;
  the JWW reader API used by the importer is unchanged).
- `source.format` accepts `jwc` so converters that read DOS-era Jw_cad JWC
  files through an intermediate DXF can record the real provenance.
- JWW import peak memory: `ImportOptions.entity_provenance=False`
  (`convert_file_to_ir(..., entity_provenance=False)`) omits per-entity
  `source`/`metadata.jww`, which were about 1.5 KB of the 2.5 KB per entity, and
  file imports release each raw `ezjww` entity as soon as it is converted instead
  of holding the raw document and the IR at the same time. A 32 MB JWW with
  570k entities previously needed more than 1.5 GB to render.

## 0.9.5

- DWG import now consumes native entities as a stream instead of retaining a
  second full source-entity list alongside the IR, while preserving top-level
  and block entity ordering and IDs.
- After file-based DWG import, the importer calls the optional
  `ezdwg.clear_decode_caches()` lifecycle hook so batch converters can release
  decoded per-file tables before rendering or exporting the IR.

## 0.9.4

- DWF import maps `POLYMARKER` entities (draw-polymarker opcodes, emitted by
  `ezdwf>=0.0.3`) to one IR `POINT` per marker.
- DWF zero-radius circles/arcs (dot markers) become IR `POINT` entities instead
  of failing with "ellipse axes must be non-zero".

## 0.9.3

- Binary DXF (`AutoCAD Binary DXF` sentinel, R12 1-byte and R13+ 2-byte
  group codes) is imported through the same pipeline (`DXF_BINARY_DETECTED`).
- A corrupted group-code line (e.g. two lines merged by a missing line break)
  no longer aborts the import: parsing skips to the next `0`/record-name pair
  (`DXF_STREAM_RESYNCED`).
- Two-vertex arc loops (AutoCAD's circular hatches: two half circles, or an
  arc plus its chord) are subdivided instead of being dropped.
- New entity mappings: `SOLID`/`TRACE` become solid HATCH loops in outline
  order, `LEADER` becomes its polyline path (`DXF_LEADER_APPROXIMATED`).

## 0.9.2

- DXF import is now best-effort per entity: a malformed record (missing group
  codes, unparsable numbers, degenerate geometry such as a zero-radius CIRCLE)
  is skipped with the new `DXF_ENTITY_CONVERSION_FAILED` diagnostic instead of
  rejecting the whole drawing. Non-positive TEXT/MTEXT heights are replaced by
  a unit-based default (`DXF_TEXT_HEIGHT_DEFAULTED`).
- HATCH boundary paths of edge type (line/arc/ellipse/spline edges — the form
  AutoCAD writes for most hatches) are imported. Line and arc edges keep exact
  geometry through bulges (clockwise arcs honour the DXF complementary-angle
  convention); ellipse/spline edges are approximated
  (`DXF_HATCH_EDGE_APPROXIMATED`) and unusable loops are skipped
  (`DXF_HATCH_LOOP_SKIPPED`). Previously such hatches failed the import with
  "HATCH requires at least one polyline loop".
- DXF text splitting only recognizes CR/LF breaks, ignores leading blank lines,
  data after `EOF` (`DXF_TRAILING_DATA_IGNORED`) and a single unpaired trailing
  line from truncated or padded files (`DXF_TRAILING_LINE_IGNORED`) instead of
  raising "DXF text must contain an even number of lines".
- Fixed HATCH group 70 handling: pattern hatches (`70` = 0) were imported as
  solid fills and re-exported as SOLID.
- Added `cad2d_ir.schema.validate_entity()` for per-entity validation.
- JWW import maps `ezjww` parser diagnostics onto stable codes: a main entity
  list that `ezjww>=0.2.8` could only read partially is reported as
  `JWW_ENTITY_LIST_TRUNCATED` (error) instead of failing the import, and CP932
  replacements surface as `JWW_DECODE_REPLACED`.

## 0.9.1

- DWG import enumerates entities through `ezdwg.Document.entities()` (with a
  `modelspace()` fallback for older `ezdwg`), so block-definition bodies keep
  working with `ezdwg` releases whose `modelspace()` is filtered by entity
  placement.
- Paper-space DWG entities (layout frames, viewports, title blocks) are no
  longer mixed into the IR modelspace; they are skipped with the new
  `DWG_PAPERSPACE_ENTITY_SKIPPED` info diagnostic.

## 0.9.0

- Added native MI import through `ezmi2d>=0.2,<0.3`, with `.mi` and
  gzip-wrapped `.bi` registry/CLI dispatch, a public
  `convert_mi_file_to_ir()` helper, an optional `mi` extra, and MI provenance
  values in the canonical and packaged schemas.
- Mapped lines, arcs/fillets, circles, B-splines, text, generic dimensions,
  leaders, and associative hatches directly from the typed parser model.
  Source radians normalize to IR degrees; approximations and unsupported
  annotation boundaries use stable structured diagnostics.
- Preserved nested/shared MI parts and sheet occurrences as block definitions
  and INSERTs, including exact affine-transform fallback. Added byte-stable
  synthetic fixtures for geometry, UTF-8 text, annotations, and assemblies.

## 0.8.0

- Added native MicroStation V8 DGN import through `ezdgn>=0.2.1,<0.3`. `.dgn`
  files now route through `ezdgn.open_document()`: V7 keeps its existing
  mapping, while V8 models map lines, line strings, shapes, ellipses, arcs,
  type-11 curves, texts, text nodes, point strings, cells, and complex
  chains/shapes into IR with model metadata provenance.
- V8 text maps both `halign` and `valign` from the justification code: the
  stored V8 origin is the justification-dependent user origin, unlike V7's
  fixed bottom-left corner (verified against the ODA-authored GDAL fixture
  and the GDAL DGNv8 driver anchor mapping).
- Multi-model V8 files convert the first model with drawable entities and
  report the rest (`DGN_V8_EXTRA_MODELS_SKIPPED`); 3D models are projected
  with `DGN_3D_FLATTENED`; shared-cell instances are skipped explicitly
  (`DGN_SHARED_CELL_UNRESOLVED`) until definitions are decoded upstream; V8
  B-spline curves fall back to their pole control polylines because the
  stream does not expose order or knots yet.

## 0.7.2

- Added file-scoped DGN text encoding probing (ASCII, CP932, then Latin-1)
  with a `DGN_ENCODING_DETECTED` diagnostic, an explicit 3D-to-XY projection
  diagnostic (`DGN_3D_FLATTENED`), and text `width_factor` from the V7
  length/height multipliers.
- DGN text now always carries `halign: "left"`: the stored V7 origin is the
  bottom-left corner of the string regardless of the justification code,
  which stays available in entity metadata.
- DWF text carrying MTEXT formatting codes is now emitted as `MTEXT` while
  preserving the original formatting stream.

## 0.7.0

- Added native MicroStation V7 2D DGN import through `ezdgn>=0.1.2,<0.2`,
  including levels/styles, cells as blocks and inserts, B-splines, text byte
  provenance, and explicit complex/curve approximation diagnostics.
- Added native 2D DWF and DWFx import through `ezdwf>=0.0.1,<0.1`, including
  multiple sheets, markups, paper units, core geometry, cubic Beziers, paths,
  fills, parser diagnostics, and explicit unsupported raster boundaries.
- Added `dgn` and `dwf` optional extras, suffix detection, generic registry
  dispatch, public helpers, CLI format choices, schema provenance values, and
  packaged `all` dependency coverage.

## 0.5.0

- Resolved DWG header units from `$INSUNITS` via `ezdwg`
  `Document.header_variables()` (adapter dependency raised to `ezdwg>=0.11,<1`):
  mapped codes fill IR `header.units` (and therefore `$INSUNITS` on DXF
  export) with the raw code kept in header metadata; unmapped codes and R14
  files (no `$INSUNITS`) fall back to `unknown` with structured diagnostics
  (`DWG_UNSUPPORTED_INSUNITS`, `DWG_HEADER_UNITS_UNREADABLE`).
- Expanded supported Python versions to 3.10 through 3.14 and added an
  all-extras CI matrix for every supported interpreter.
- Updated the JWW adapter dependency to `ezjww>=0.2.6,<0.3`.

## 0.4.0

- Added ANSI_932 declaration and target-aware CP932 file encoding for R12
  Japanese text output.

## 0.3.0

- Added deterministic R2010 entity handles, $HANDSEED, and IR-to-DXF
  entity-map results with 1:N and skipped-entity records.
- Added structured ExportDiagnostic records while retaining compatibility
  warning strings.
- Added selectable R12 (AC1009) and R2010 (AC1024) output, including
  documented R12 explosion and approximation rules.
- Added CP932-aware DXF file decoding with BOM/codepage/probe detection and
  structured replacement diagnostics.
- Added LAYER, LTYPE, and STYLE table write/read round-tripping.
- Added R2010 AcDb subclass markers and generated geometry blocks for native DIMENSION entities so independent DXF audits require no repairs.
- Changed GENERIC dimension export to visual primitive expansion by default,
  with an explicit generic_dimensions=skip compatibility option.
- Published the stable diagnostic-code catalog and Python code registry.
- Documented and golden-tested deterministic export.
- Enforced entity-ID uniqueness per modelspace or block scope and disambiguated
  repeated input DXF handles.

## 0.2.0

- Added a common importer result, options, diagnostics, statistics, format detection, and `cad2d-ir import` CLI.
- Added native JWW import through the optional `cad2d-ir[jww]` dependency.
- Added native DWG import through `cad2d-ir[dwg]`, including direct core geometry, dimension, style, block-owner, provenance, projection, and unsupported-entity handling.
- Added native SXF SFC/P21 import through `cad2d-ir[sxf]`, including semantic SFC dimensions, drawing styles, hatches, markers, curve approximation records, and explicit P21 flattening diagnostics.
- Added `convert_dwg_file_to_ir()` and `convert_sxf_file_to_ir()` public helpers and registry/CLI dispatch for `.dwg`, `.sfc`, `.sxf`, and `.p21`.
- Preserved JWW dimensions as `GENERIC` dimensions instead of flattening them into line/text entities.
- Added JWW layer, linetype, text style, block, provenance, and source metadata mapping.
- Added explicit approximation records for JWW circular solid boundaries.
- Extended the IR schema with `POINT`, `ELLIPSE`, provenance, approximation metadata, signed insert scales, affine transforms, and unknown/unitless units.
- Added DXF read/write support for `POINT` and `ELLIPSE`; generic dimensions are safely omitted with a warning on DXF export.
- Raised the supported Python version to 3.13 to match the JWW adapter dependency.

## 0.1.0

- Defined CAD 2D IR schema (`ir_schema.json`).
- Added DXF <-> IR conversion for:
  - `LINE`, `CIRCLE`, `ARC`, `LWPOLYLINE`, `TEXT`
  - `MTEXT`, `INSERT`, `HATCH`
  - staged `SPLINE`, `DIMENSION`
- Added IR validation API and CLI (`validate`, `dxf2ir`, `ir2dxf`).
- Added round-trip and milestone tests.

## 0.1.1 (Milestone 4 public-release prep)

- Refined public Python API in `cad2d_ir.api`.
- Added result objects with warning collection for conversions.
- Added packaged schema data (`src/cad2d_ir/data/ir_schema.json`) and schema loader fallback strategy.
- Added contributor/public docs (`README`, `docs/`, `CONTRIBUTING`).
- Added CI workflow for automated test checks.
