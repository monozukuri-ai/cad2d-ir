# Diagnostic code catalog

Diagnostic codes are stable machine-readable identifiers. They are part of the
public semantic-versioning contract:

- adding a code is a minor-version change;
- removing a code or changing its meaning is a major-version change;
- message wording may be clarified without changing the code's meaning;
- consumers should preserve unknown codes so newer producers remain usable.

The severity and action below are defaults. A diagnostic instance may add
entity/source identifiers and structured details.

| Code | Default severity | Action | Adapter | Emitted when |
|---|---|---|---|---|
| `DGN_3D_FLATTENED` | warning | projected | DGN import | A native drawing model reports a 3D design whose coordinates are projected to the IR XY plane. |
| `DGN_COMPLEX_FLATTENED` | warning | flattened | DGN import | A complex chain, complex shape, or text node was expanded while retaining parent provenance. |
| `DGN_CURVE_APPROXIMATED` | warning | approximated | DGN import | A type-11 control curve was represented as a polyline, or closed non-uniform B-spline knots remained metadata. |
| `DGN_ENCODING_DETECTED` | info | detected | DGN import | `encoding="auto"` selected ASCII, CP932, or Latin-1 by probing all DGN text elements. |
| `DGN_ENTITY_CONVERSION_FAILED` | error | skipped | DGN import | A malformed DGN entity was skipped. |
| `DGN_SHARED_CELL_UNRESOLVED` | warning | skipped | DGN import | Shared-cell instances were skipped. V8: all of them, because shared-cell definitions are not decoded yet; one diagnostic, and `details.count` is their number. V7: an instance of a cell that has no definition; one diagnostic per instance. |
| `DGN_TEXT_DECODE_REPLACED` | warning | normalized | DGN import | DGN text bytes could not be decoded with the selected encoding. |
| `DGN_UNKNOWN_UNITS` | warning | - | DGN import | The DGN master-unit label had no IR unit mapping. |
| `DGN_DIMENSION_REBUILT` | warning | approximated | DGN import | Dimension elements (type 33) were drawn from their stored definition. The file holds no picture of a dimension, so the dimension line, witness lines, terminators and text are laid out by this reader and kept in the block that `definition.block` names. One diagnostic for the drawing; `details.count` is their number. A measured value is written from the measured length, the scale and the accuracy of the dimension; unit labels, tolerances, prefixes and suffixes are not applied. A dimension whose picture does not occupy the range the element stores for itself, or of a layout this reader has no rule for, is not drawn and is counted by `DGN_UNSUPPORTED_ENTITY` under `DIMENSION`. |
| `DGN_HIDDEN_ELEMENTS_SKIPPED` | info | skipped | DGN import | V8 elements that the drawing does not display were left out: those that carry the invisibility flag, and those inside an element that does. `details.count` is their number and `details.kinds` the number per element kind. They are not counted as unsupported. |
| `DGN_UNSUPPORTED_ENTITY` | warning | skipped | DGN import | Unsupported DGN graphic elements were skipped: one diagnostic per element kind, and `details.count` is their number. A record the reader does not decode is listed under the name of its element type (`DIMENSION`, `SOLID_3D`, `POINT_STRING`, `TAG`, ...; `TYPE_<n>` for a type without a name). Counted once each, and only what the source draws: not deleted records, not control and support records (B-spline poles, boundaries, knots and weights; shared cell definitions; undecoded V7 records on level 0), not tags that are not drawn (a binary value, or a hidden tag), not V8 elements the drawing does not display (`DGN_HIDDEN_ELEMENTS_SKIPPED`), not the parts of a complex element that is not decoded either, and not the elements that have a diagnostic of their own (`DGN_ENTITY_CONVERSION_FAILED`, `DGN_SHARED_CELL_UNRESOLVED`). |
| `DGN_V8_LEVEL_TABLE_APPLIED` | info | preserved_metadata | DGN import | The V8 level table (`ezdgn` >= 0.2.8) was applied to the layers: `tables.layers[*].metadata.dgn` carries the level name, number and ByLevel line weight, style and color index; `details.undefined_levels` lists level IDs used by elements but missing from the table. |
| `DGN_V8_EXTRA_MODELS_SKIPPED` | warning | skipped | DGN import | A multi-model V8 file was reduced to the first model containing drawable entities. |
| `DWG_CURVE_APPROXIMATED` | warning | approximated | DWG import | Source geometry was approximated. |
| `DWG_DUPLICATE_BLOCK_NAME_RENAMED` | info | renamed | DWG import | Blocks that share their name with another block were renamed; the last one keeps the name, and dimensions reach their block through `definition.block`. |
| `DWG_ENTITY_CONVERSION_FAILED` | error | skipped | DWG import | A malformed DWG entity was skipped. |
| `DWG_HIDDEN_ATTRIBUTE_SKIPPED` | info | skipped | DWG import | Attribute definitions inside block definitions (templates; block references show their own attribute values) and invisible attributes without a block reference were skipped. Attributes of a block reference are kept on the `INSERT`, invisible ones with `visible: false`. |
| `DWG_HEADER_UNITS_UNREADABLE` | warning | - | DWG import | The DWG header variables could not be decoded for units. |
| `DWG_IMAGE_AXES_APPROXIMATED` | warning | approximated | DWG import | The pixel axes of an `IMAGE` are mirrored or not at a right angle; the `IMAGE` keeps its width, height and the rotation of the column axis only (the vectors stay in `metadata.dwg.image`). |
| `DWG_IMAGE_CLIP_IGNORED` | warning | approximated | DWG import | The clip boundary of an `IMAGE` was not applied; the `IMAGE` spans its full extent and the boundary stays in `metadata.dwg.image`. |
| `DWG_IMAGE_LINKED` | info | - | DWG import | `IMAGE` entities reference raster files by path (a DWG never embeds the pixels, `ezdwg` 0.16 or later decodes them); each keeps the path in `href`, the pixel size and placement vectors in `metadata.dwg.image`, and has no pixels. |
| `DWG_LAYOUT_PROMOTED` | info | promoted | DWG import | Model space holds no entity, so the active paper-space layout (or the first one with entities) became `entities`; `header.metadata.dwg.promoted_layout` names it. |
| `DWG_MINSERT_ARRAY_PRESERVED` | warning | preserved_metadata | DWG import | MINSERT array data was preserved as metadata. |
| `DWG_NONPLANAR_PROJECTED` | warning | projected | DWG import | Non-planar geometry was projected to XY. |
| `DWG_PAPERSPACE_ENTITY_SKIPPED` | info | skipped | DWG import | Paper-space entities were skipped. Emitted by packages before 0.10.5 only; they are kept in `layouts` now (`DWG_PAPERSPACE_LAYOUT_PRESERVED`). |
| `DWG_PAPERSPACE_LAYOUT_PRESERVED` | info | preserved_layout | DWG import | Paper-space entities (layout frames, title blocks) and viewports were kept in `layouts`, apart from the model-space `entities`. |
| `DWG_TOLERANCE_EXPLODED` | warning | exploded | DWG import | Feature control frames (`TOLERANCE`) were drawn as the lines of their frame and one `TEXT` per compartment; compartment widths are estimated. |
| `DWG_UNSUPPORTED_INSUNITS` | warning | normalized | DWG import | A `$INSUNITS` code without an IR units mapping fell back to unknown. |
| `DWG_UNRESOLVED_BLOCK_REFERENCE` | warning | - | DWG import | A referenced DWG block was not resolved. |
| `DWG_UNSUPPORTED_ENTITY` | warning | skipped | DWG import | Unsupported DWG entities were skipped: one diagnostic per entity kind, and `details.count` is their number. The kinds are the ones the DWG reader gives and the importer does not convert, and the object types of the file the reader does not give at all (tables, underlays, the entities of an application under the name of their class). |
| `DWG_ENTITY_NOT_READ` | warning | skipped | DWG import | Entities of a kind the importer converts are in the file and not among the entities the DWG reader gave (their records could not be read): one diagnostic per kind, and `details.count` is their number. |
| `DWG_EMPTY_PROXY_GRAPHIC_IGNORED` | info | - | DWG import | Entities of an application (a custom class the DWG reader does not give) whose stored picture, the proxy graphic, holds nothing were not converted: a program without the application shows nothing for them. `details.count` is their number and `details.kinds` the number of their kinds. One with a picture, or without a stored picture, is counted under `DWG_UNSUPPORTED_ENTITY`. Needs `ezdwg` 0.24 or later; with an older one all of them are counted as unsupported. |
| `DWG_NONGRAPHIC_ENTITY_IGNORED` | info | - | DWG import | Records that put nothing on a drawing were not converted: a viewport that is not on a paper-space sheet or has no window, lights, cameras and long transactions. `details.count` is their number and `details.kinds` the number of each kind. |
| `DWG_TABLE_AS_BLOCK` | info | converted | DWG import | Tables (`ACAD_TABLE`, `ezdwg` 0.24 or later) were drawn as references to the anonymous blocks that hold their lines and texts; the cells are not kept as a table, and the reference has no colour of its own. `details.count` is their number. A table whose block is not in the drawing, or that does not lie in the XY plane, is counted under `DWG_UNSUPPORTED_ENTITY`. |
| `DWG_MULTILEADER_AS_LINES` | info | exploded | DWG import | Multileaders (`MULTILEADER`, `ezdwg` 0.24 or later) were drawn as their parts: leader lines, arrowheads, landings and the text or block label. `details.count` is their number; `details.estimated_extents` counts the lines under a text and the frames whose length is estimated (it depends on the font), `details.background_masks` the texts whose background fill is not drawn. |
| `DWG_ZERO_INSERT_SCALE_NORMALIZED` | warning | normalized | DWG import | A zero insert scale was replaced. |
| `DWF_APPEARANCE_EFFECTS_FLATTENED` | warning | flattened | DWF import | Clipping, opacity-mask, or compositing effects remain metadata counts and are not applied to IR geometry. |
| `DWF_COLOR_GRADIENT_FLATTENED` | warning | flattened | DWF import | Per-vertex colors were retained only as metadata. |
| `DWF_CURVE_APPROXIMATED` | warning | approximated | DWF import | A path curve or sheared ellipse was sampled as a polyline. |
| `DWF_DRAWING_WARNING` | warning | - | DWF import | The native DWF parser reported a diagnostic. |
| `DWF_ENTITY_CONVERSION_FAILED` | error | skipped | DWF import | A malformed DWF entity was skipped. |
| `DWF_IMAGE_DECODE_FAILED` | warning | skipped | DWF import | A raster image record could not be decoded to PNG (ezdwf `Image.to_png`) and was skipped. |
| `DWF_IMAGE_EMBEDDED` | info | converted | DWF import | Raster image records became `IMAGE` entities with PNG or JPEG bytes; `details.count` is their number. |
| `DWF_MIXED_SHEET_UNITS` | warning | - | DWF import | Sheets used different paper units, so coordinates were retained per sheet with unknown document units. |
| `DWF_MULTISHEET_FLATTENED` | warning | flattened | DWF import | Multiple sheets with different units were placed in one IR modelspace at their own coordinates, with sheet metadata retained. |
| `DWF_MULTISHEET_TILED` | warning | flattened | DWF import | Multiple sheets were laid out on a grid in one IR modelspace; each sheet's offset is in `source.metadata.dwf.sheets`. |
| `DWF_GRADIENT_FILL_FLATTENED` | warning | flattened | DWF import | DWFx paths filled with a gradient were painted in one colour, the mean of the gradient over the area; `details.count` is their number and the gradient is kept in `metadata.dwf.fill_gradient`. |
| `DWF_UNPAINTED_PATH_IGNORED` | info | - | DWF import | DWFx paths that paint nothing in the source (no fill and no stroke, or a fill without area) were not converted; `details.count` is their number. |
| `DWF_UNSUPPORTED_ENTITY` | warning | skipped | DWF import | Unsupported DWF entities were skipped: a raster image an older ezdwf cannot decode, or a DWFx path painted with a picture that is not one upright tile over a rectangle. One diagnostic per entity kind; `details.count` is their number, without the entities whose conversion failed (each of those has a `DWF_ENTITY_CONVERSION_FAILED`). |
| `DXF_BINARY_DETECTED` | info | detected | DXF import | The input carried the `AutoCAD Binary DXF` sentinel and was decoded from the binary group-code stream (`details.group_code_bytes` is 1 for R12, 2 for R13+). |
| `DXF_CONSTRAINTS_OMITTED` | warning | skipped | DXF export | IR-only constraints were omitted. |
| `DXF_DECODE_REPLACED` | warning | normalized | DXF import | Undecodable input bytes were replaced while decoding. |
| `DXF_DIMENSION_BLOCK_GENERATED` | info | normalized | DXF export | A required DIMENSION geometry block was generated. |
| `DXF_ENCODING_DETECTED` | info | detected | DXF import | The file encoding was selected. |
| `DXF_ENTITY_CONVERSION_FAILED` | error | skipped | DXF import | A malformed DXF entity (missing group codes, unparsable numbers, degenerate geometry) was skipped instead of rejecting the file. |
| `DXF_GENERIC_DIMENSION_DEFAULTED` | warning | normalized | DXF export | Missing GENERIC dimension text placement was defaulted. |
| `DXF_GENERIC_DIMENSION_EXPLODED` | info | exploded | DXF export | A GENERIC dimension was expanded to primitives. |
| `DXF_GENERIC_DIMENSION_GEOMETRY_MISSING` | warning | skipped | DXF export | A GENERIC dimension had no renderable geometry. |
| `DXF_GENERIC_DIMENSION_SKIPPED` | warning | skipped | DXF export | A GENERIC dimension was intentionally omitted. |
| `DXF_HATCH_EDGE_APPROXIMATED` | warning | approximated | DXF import | HATCH ellipse/spline boundary edges were approximated by polyline segments (line and arc edges stay exact). |
| `DXF_HATCH_LOOP_SKIPPED` | warning | skipped | DXF import | A HATCH boundary loop could not be reconstructed (unknown edge type or too few vertices) and was skipped. |
| `DXF_IMPORT_WARNING` | warning | - | DXF import | Legacy wrapper for a DXF parser warning. |
| `DXF_EMPTY_PROXY_GRAPHIC_IGNORED` | info | - | DXF import | Entities of an application (a record kind the program itself does not draw) whose stored picture, the proxy graphic, holds nothing were not converted: a program without the application shows nothing for them. `details.count` is their number and `details.kinds` the number of their kinds. One with a picture, or without a stored picture, is counted under `DXF_UNSUPPORTED_ENTITY`. |
| `DXF_MULTILEADER_AS_LINES` | info | exploded | DXF import | Multileaders (`MULTILEADER`) were drawn as their parts: leader lines, arrowheads, landings and the text or block label. `details` as for `DWG_MULTILEADER_AS_LINES`. |
| `DXF_NONGRAPHIC_ENTITY_IGNORED` | info | - | DXF import | Records that put nothing on a drawing were not converted: lights and cameras, a viewport that is not on a paper-space sheet or has no window, and `VERTEX` or `SEQEND` records without their entity. `details.count` is their number and `details.kinds` the number of each kind. |
| `DXF_SYMBOL_NAME_NORMALIZED` | warning | normalized | DXF export | Layer, linetype or style names with characters AutoCAD does not allow in a name (`<>/\":;?*\|,=` and control characters, as in the `*…` layers some applications keep) were written with `_` in their place; AutoCAD and ODA reject such a table record, and the entities on the layer were not shown. Names stay apart. |
| `DXF_INSERT_TRANSFORM_OMITTED` | warning | approximated | DXF export | An affine INSERT `transform` that shears the block was written with its rotation and scale only (a DXF INSERT has a rotation and two scale factors); one that collapses the block was omitted (`skipped`). A transform without shear is written exactly. |
| `DXF_LAYOUT_OMITTED` | warning | skipped | DXF export | A paper-space layout other than the written one was omitted: the output holds one paper space (the active layout). |
| `DXF_LAYOUT_PROMOTED` | info | promoted | DXF import | Model space holds no entity, so the active paper-space layout (or the first one with entities) became `entities`; `header.metadata.dxf.promoted_layout` names it. |
| `DXF_LEADER_APPROXIMATED` | warning | approximated | DXF import | A LEADER entity was imported as an open polyline through its vertices; the arrowhead and the link to its annotation were omitted. |
| `DXF_LINE_BREAKS_NORMALIZED` | info | normalized | DXF import | Line breaks were doubled and were read as single ones: a carriage return doubled before the line feed (CR CR LF, as a text-mode copy of a CR LF file leaves it), or an empty line after every line (LF LF, CR LF CR LF). `details.line_breaks` is how many. The drawing is read as from the file with single line breaks. |
| `DXF_MESH_SKIPPED` | warning | skipped | DXF import | A `POLYLINE` that is a polygon mesh or a polyface mesh (a 3D surface) was skipped; its `VERTEX` records are no path. |
| `DXF_NON_XY_PLANE_PROJECTED` | warning | projected | DXF import | Axis-aligned XZ/YZ WCS geometry was projected to IR XY, with CIRCLE/ARC OCS coordinates transformed into the same plane. |
| `DXF_PAPERSPACE_LAYOUT_PRESERVED` | info | preserved_layout | DXF import | Paper-space entities (group 67 = 1, and the bodies of `*Paper_Space<n>` blocks) and viewports were kept in `layouts`, apart from the model-space `entities`. |
| `DXF_POLYLINE_3D_PROJECTED` | warning | projected | DXF import | A 3D `POLYLINE` whose vertices leave the XY plane was projected to XY. |
| `DXF_R12_ELLIPSE_APPROXIMATED` | warning | approximated | DXF R12 export | ELLIPSE was approximated by a polyline. |
| `DXF_HATCH_PATTERN_EXPLODED` | warning | exploded | DXF R2010 export | A pattern HATCH without the lines of its pattern (`pattern_lines`) was written as its boundary polylines; AutoCAD and ODA drop a HATCH whose pattern has no lines. |
| `DXF_R12_HATCH_EXPLODED` | warning | exploded | DXF R12 export | HATCH was emitted as boundary polylines. |
| `DXF_R12_CHARACTERS_REPLACED` | warning | approximated | DXF R12 export | Characters the code page of the file cannot store were written as a similar character where it has one (`2` for `²`) or as `?` (`_` in the name of a layer, block, linetype or text style and in a font file; names that would become the same get a number). |
| `DXF_R12_CODEPAGE_SELECTED` | info | normalized | DXF R12 export | The text was stored in a code page other than ANSI_932, which the characters of the drawing asked for (ANSI_936 for simplified Chinese, for example); `$DWGCODEPAGE` names it. |
| `DXF_R12_INSUNITS_OMITTED` | warning | skipped | DXF R12 export | INSUNITS was omitted from R12 output. |
| `DXF_R12_LINETYPE_SCALE_OMITTED` | warning | skipped | DXF R12 export | A per-entity linetype scale was omitted from R12 output. |
| `DXF_R12_LINEWEIGHT_OMITTED` | warning | skipped | DXF R12 export | Lineweight was omitted from R12 output. |
| `DXF_R12_LWPOLYLINE_EXPLODED` | info | exploded | DXF R12 export | LWPOLYLINE was emitted as POLYLINE records. |
| `DXF_R12_MTEXT_EXPLODED` | warning | exploded | DXF R12 export | MTEXT was emitted as one or more TEXT entities. |
| `DXF_R12_MTEXT_FORMATTING_NORMALIZED` | warning | normalized | DXF R12 export | MTEXT formatting codes were removed; the width factor and the height of each line are kept on its TEXT. |
| `DXF_R12_SPLINE_APPROXIMATED` | warning | approximated | DXF R12 export | SPLINE was approximated by a polyline. |
| `DXF_R12_TRUE_COLOR_APPROXIMATED` | warning | approximated | DXF R12 export | True color was approximated by an ACI color. |
| `DXF_R12_VIEWPORT_OMITTED` | warning | skipped | DXF R12 export | The viewports of the written layout were omitted from R12 output. |
| `DXF_STREAM_RESYNCED` | warning | skipped | DXF import | A group-code line could not be parsed (e.g. a missing line break merged two lines); the lines up to the next `0`/record-name pair were skipped and parsing resumed there. |
| `DXF_TABLE_AS_BLOCK` | info | converted | DXF import | Tables (`ACAD_TABLE`) were drawn as references to the anonymous blocks that hold their lines and texts (the record names its block as an `INSERT` does); the cells are not kept as a table. `details.count` is their number. |
| `DXF_TABLE_DEFAULTED` | info | normalized | DXF export | A required table record was synthesized. |
| `DXF_TEXT_HEIGHT_DEFAULTED` | warning | normalized | DXF import | A TEXT/MTEXT record carried a non-positive height, which was replaced by a unit-based default (2.5 mm equivalent). |
| `DXF_TOLERANCE_EXPLODED` | warning | exploded | DXF import | A feature control frame (`TOLERANCE`) was drawn as the lines of its frame and one `TEXT` per compartment; compartment widths are estimated. |
| `DXF_TRAILING_DATA_IGNORED` | info | skipped | DXF import | Lines after the `0`/`EOF` marker were ignored. |
| `DXF_TRAILING_LINE_IGNORED` | warning | skipped | DXF import | The text ended with an unpaired line (truncated file or stray data) that was ignored. |
| `DXF_UNSUPPORTED_ENTITY` | warning | skipped | DXF import | Unsupported DXF entities were skipped: one diagnostic per entity kind for the whole file (model space, blocks and layouts), and `details.count` is their number. Earlier releases gave one `DXF_IMPORT_WARNING` per record. |
| `DXF_IMAGE_SKIPPED` | warning | skipped | DXF export | An `IMAGE` entity was not written: DXF R12 has no raster images, or the image has no positive width and height. |
| `DXF_IMAGE_REFERENCED` | warning | approximated | DXF export | An image the IR carried embedded (`data`) was written as an `IMAGE` that references its file name; a DXF never carries the pixels, so the file has to be placed next to the DXF. |
| `DXF_IMAGE_SIZE_ASSUMED` | warning | approximated | DXF export | The size of an image in pixels was not known (no DXF/DWG metadata, no readable PNG/GIF/BMP/JPEG header) and one pixel per drawing unit was assumed; the drawn size is kept. |
| `DXF_IMAGE_LINKED` | info | - | DXF import | An `IMAGE` entity references its raster file by path (a DXF never embeds the pixels); the `IMAGE` keeps the path in `href`, the DXF values in `metadata.dxf.image`, and has no pixels. |
| `DXF_IMAGE_DEF_MISSING` | warning | - | DXF import | The IMAGEDEF an `IMAGE` refers to (group 340) is not in OBJECTS; the placement is kept without a file path. |
| `DXF_IMAGE_CLIP_IGNORED` | warning | approximated | DXF import | The clip boundary of an `IMAGE` was not applied; the `IMAGE` spans its full extent and the boundary stays in `metadata.dxf.image`. |
| `DXF_IMAGE_AXES_APPROXIMATED` | warning | approximated | DXF import | The pixel axes of an `IMAGE` are mirrored or not at a right angle; the `IMAGE` keeps its width, height and the rotation of the column axis only (the vectors stay in `metadata.dxf.image`). |
| `DXF_UNKNOWN_ENTITY_SKIPPED` | warning | skipped | DXF export | An unknown IR entity kind was skipped. |
| `DXF_TEMPORARY_POINT_SKIPPED` | info | skipped | DXF export | A temporary (construction) point was not written: DXF has no points that are left out of a plot. |
| `DXF_LINEWEIGHT_NORMALIZED` | info | normalized | DXF export | Line weights DXF has no value for were written as the nearest line weight it has (reported once, with their number). |
| `EXB_ATTRIBUTE_DEFINITIONS_DRAWN` | info | converted | EXB import | Attribute definitions placed in a space became `TEXT` entities that show their tag, where CAXA draws them: the place, height, rotation, alignment and style are those of the stored text of the definition, and the tag, prompt and default value are in `metadata.exb.attribute_definition` with entity provenance. |
| `EXB_ATTRIBUTE_DEFINITIONS_SKIPPED` | info | - | EXB import | Attribute definitions inside block definitions (title block templates) were not converted: CAXA does not draw them. The values a block reference carries are kept as `attribute_texts` on the INSERT. |
| `EXB_BLOCK_SOLID_ATTACHED` | info | - | EXB import | A block definition's attached fill was converted as a solid HATCH inside the block. |
| `EXB_CACHED_DISPLAY_EXPLODED` | info | exploded | EXB import | Engineering symbols (surface roughness, geometric tolerance, datum, section marker), part numbers, tables, views, arrays and other records whose own fields are not decoded were drawn from the display records CAXA cached with them, as lines, arcs, texts, fills and block references in the entity list; their values and associations are not decoded. `details.types` counts them per `ezexb` kind and record GUID, `details.unsupported_records` the cached records without an IR form. |
| `EXB_CONSTRUCTION_LINE_CLIPPED` | warning | approximated | EXB import | A construction line (unbounded in both directions) was drawn as a LINE across the extent of the other entities of its space or block; one in a scope without any other entity was skipped (`details.skipped`). |
| `EXB_CURVE_BASIS_NORMALIZED` | info | normalized | EXB import | Arcs or circles stored basis vectors that are scaled or not perpendicular, or polylines a zero normal; they were read as CAXA draws them: the stored radius, starting along the stored X vector and turning toward the stored Y vector, and polyline vertices in the XY plane. |
| `EXB_DIMENSION_FROM_CACHE` | info | flattened | EXB import | Dimensions were rebuilt from the display records CAXA cached (lines, arcs, arrow fills, text) in a block referenced by `definition.block`; the stored value and text are kept, the construction, associativity and tolerance semantics are not decoded. |
| `EXB_ELLIPSE_AXES_ASSUMED` | warning | approximated | EXB import | An ellipse's major axis was taken as the stored x axis rotated by the stored rotation. |
| `EXB_ENTITY_CONVERSION_FAILED` | error | skipped | EXB import | A malformed EXB entity was skipped. |
| `EXB_HATCH_BOUNDARY_SAMPLED` | warning | approximated | EXB import | Hatch or solid boundaries with arcs, ellipses, NURBS or bulges were sampled as polyline loops. |
| `EXB_HATCH_PATTERN_PRESERVED` | info | preserved_metadata | EXB import | The CAXA hatch pattern name, angle, scale and stored line definitions are kept in `metadata.exb.hatch`; the pattern lines are not regenerated. |
| `EXB_LAYOUTS_PRESERVED` | info | preserved_metadata | EXB import | Spaces after the first were kept as `layouts`. |
| `EXB_LAYOUT_PROMOTED` | warning | normalized | EXB import | The first space had no entities; the space with the most entities became the model entities. |
| `EXB_LAYOUT_VIEWPORT_SKIPPED` | info | - | EXB import | Viewports of layout spaces (the windows of a layout onto the model) were not converted. They hold no geometry of their own: the model entities and the entities of each layout are unaffected. `details.count` is their number. |
| `EXB_LEGACY_FORMAT` | info | flattened | EXB import | A legacy drawing (signature `CaxaEbForWindows`, `details.container_version`) was read with `ezexb`'s legacy profile: blocks, dimensions and tables are flattened into lines, arcs and text in one model space. `details.notes` lists what `ezexb` did not decode behind geometry it kept. |
| `EXB_LINE_WIDTH_PRESET` | info | assumed | EXB import | Symbolic CAXA line widths (thin / mid / wide / double wide) were mapped to the default 0.25 / 0.35 / 0.5 / 0.7 mm. |
| `EXB_PAPER_DETECTED` | info | detected | EXB import | The paper size was measured from the `*FRAME…` block placed in the space and recorded in `header.metadata.exb.paper`. |
| `EXB_PARTIAL_READ` | warning | - | EXB import | `ezexb` read the drawing in partial mode: some records could not be decoded and the dimension semantics are not decoded. For a legacy drawing: part of the content could not be decoded (the message quotes `ezexb`'s findings). |
| `EXB_POLYLINE_3D_PROJECTED` | warning | projected | EXB import | 3D polylines whose stored vertices leave the XY plane were drawn through their XY coordinates, as CAXA shows them in the drawing; Z was left out (the stored vertices are in `metadata.exb.polyline_3d` with entity provenance). `details.count` is their number, `details.polylines` the number of all 3D polylines and `details.without_extent` the number without any extent in XY, which were skipped. Needs `ezexb` 0.3.5 or later. |
| `EXB_POLYLINE_WIDTH_DROPPED` | warning | approximated | EXB import | A polyline had segment widths, which the IR polyline does not carry. |
| `EXB_PRODUCT_BUILD_UNVERIFIED` | info | assumed | EXB import | The CAXA product build was not verified against a native sample; `ezexb` read the stored entities with the rules of its major version (`details.product_build`). |
| `EXB_TEXT_ALIGNMENT_ASSUMED` | info | assumed | EXB import | Texts were read as top-left without a verification against CAXA: they have an alignment code the importer does not know (0 to 11 are known), or several lines and a code on the baseline (9 to 11), a case verified only for attributes of code 9, which are not reported (details carry the count, the number of texts per unknown code in `codes` and, when there are any, per code with several lines in `several_lines`). |
| `EXB_TEXT_ESCAPE_NORMALIZED` | info | normalized | EXB import | CAXA text escapes were rewritten: `%c` / `%d` / `%p` / `%x` as ⌀ ° ± ×, deviation (`\D…\|a;`, `\|b;`, `\|c;`) and fit (`\V…\|a;`) tolerances and stacks with a height code (`\S\H…;上^下;`) as DXF-style `\S上^下;` stacks; width factors and fonts for Latin and CJK characters (`\W0.8^0.7;`, `\W^0.8;`, `\fArial^SimSun\|\|;`) as DXF `\W` and `\f` codes (characters of one script in braces with their own code), and `\A3;` removed. `details.texts_with_script_codes` counts those texts. |
| `EXB_TEXT_FIT_WIDTH_FACTOR` | info | approximated | EXB import | A fit-to-box text got a `width_factor` derived from its stored box width, since CAXA compresses the glyphs to the box. |
| `EXB_TEXT_STYLE_UNRESOLVED` | warning | normalized | EXB import | Texts reference text style ids missing from the text style table; no style was assigned. |
| `EXB_TEXT_SYMBOL_DROPPED` | warning | skipped | EXB import | A surface roughness symbol embedded in text (`\R…;`) has no text form and was removed. |
| `EXB_TEXT_VERTICAL_IGNORED` | warning | approximated | EXB import | A vertical-writing text was converted as horizontal text; the writing direction is in `metadata.exb`. |
| `EXB_UNITS_ASSUMED_MM` | info | assumed | EXB import | An EXB drawing carries no unit; coordinates were taken as millimetres at real size (the drawing scale is `header.metadata.exb.paper_scale`). |
| `EXB_UNRESOLVED_LAYER` | warning | normalized | EXB import | Entities reference layer ids missing from the layer table; placeholder layer names `EXB_LAYER_<id>` were used. |
| `EXB_UNSUPPORTED_ENTITY` | warning | skipped | EXB import | Records of a type `ezexb` cannot decode and that carry no cached display records (images and embedded objects, for example) were skipped; `details.type_id` is the record GUID and `details.count` their number. The viewports of layouts are reported as `EXB_LAYOUT_VIEWPORT_SKIPPED`. Also reported per entity for a decoded kind without an IR mapping (a 2D view). |
| `EXB_ZERO_INSERT_SCALE_NORMALIZED` | warning | normalized | EXB import | A zero block reference scale was replaced with 1.0. |
| `IDW_CURVE_APPROXIMATED` | warning | approximated | IDW import | A curve whose ellipse parameters could not be recovered was sampled as a polyline. |
| `IDW_CURVE_EDGE_ON_LINE` | warning | approximated | IDW import | An edge-on projected circle (minor axis ~0 after XY projection) was represented as a line segment. |
| `IDW_DRAWING_WARNING` | warning | forwarded | IDW import | An `inventor-kit` drawing diagnostic (for example `drawing.unverified`) was forwarded with its upstream code in `details`. The instance severity follows the upstream diagnostic. |
| `IDW_ELEMENT_OMITTED` | warning | skipped | IDW import | `inventor-kit` omitted stored elements from the sheet display; the omission reason is the source kind. Elements hidden by a stored attribute are reported as info. |
| `IDW_ENTITY_CONVERSION_FAILED` | error | skipped | IDW import | A malformed IDW element was skipped in lenient mode. |
| `IDW_FILLED_CURVE_APPROXIMATED` | warning | approximated | IDW import | A filled arc (closed along its chord) was represented as a solid `HATCH` with a sampled polyline loop. |
| `IDW_IMAGE_NOT_IN_IR` | warning | skipped | IDW import | Image placements (raster view caches, logos) have no IR representation; their placements and descriptors remain in `source.metadata.idw`. |
| `IDW_MULTISHEET_TILED` | warning | flattened | IDW import | Multiple sheets were placed side by side along +X in one IR modelspace; offsets remain in `source.metadata.idw.sheets`. |
| `IDW_OUT_OF_SHEET_DROPPED` | warning | skipped | IDW import | Elements lying entirely outside the sheet (typically unclipped projected curves) were dropped. |
| `IDW_SHEET_UNAVAILABLE` | warning | skipped | IDW import | A sheet without a decodable stored display was skipped while other sheets were converted. |
| `IDW_STYLE_UNRESOLVED` | info | preserved_metadata | IDW import | Style attributes the parser could not interpret (for example undecoded layer dash patterns) are listed by reason and count in `details`. |
| `IDW_TEXT_MIRROR_IGNORED` | warning | preserved_metadata | IDW import | A text item's up vector indicates a mirrored placement; the mirror is recorded in metadata but not applied. |
| `IDW_TEXT_MULTILINE_SPLIT` | info | exploded | IDW import | A multi-line text item was split into one `TEXT` entity per line with a 1.2 x height line spacing. |
| `IDW_TEXT_SYMBOL_MAPPED` | info | normalized | IDW import | AIGDT symbol-font glyphs (`n` diameter, `x` depth) were mapped to Unicode characters. |
| `IDW_UNITS_ASSUMED_CM` | info | normalized | IDW import | Coordinates were scaled from Inventor's internal centimetres to millimetres; the physical unit is not verified by the parser. Warning when a sheet does not match a standard paper size. |
| `IDW_UNSUPPORTED_ELEMENT` | warning | skipped | IDW import | An element kind unknown to the adapter was skipped. |
| `IDW_VIEW_RASTER_ONLY` | warning | preserved_metadata | IDW import | Drawing views stored only as raster view caches have no vector geometry in the IR. |
| `JWK_ATTRIBUTE_UNVERIFIED` | warning | retained | JWK import | The reader kept a value outside the ones it has verified: a pen, line style or text preset number (drawn as number 1), or a form of the header (info; `details.field` starts with `header.`). |
| `JWK_DRAWING_SETTINGS_DEFAULTED` | info | normalized | JWK import | A JWK symbol stores no layer names, pen palette, line type patterns, fonts, text sizes, paper size or memo; layers are named `<group>-<layer>`, and pens, line types and text presets use the Jw_cad defaults. |
| `JWK_EMPTY_TEXT_SKIPPED` | info | skipped | JWK import | A text record without characters was skipped (`details.count`). |
| `JWK_IMAGE_REFERENCE_SKIPPED` | warning | skipped | JWK import | A `^@BM` image placement in a symbol names a file that a JWK cannot carry and was skipped (`details.count`). |
| `JWK_SYMBOL_COORDINATES` | info | - | JWK import | The symbol's model millimetres were divided by the scale saved with it: the coordinates are paper millimetres with the registration point at the origin. The scale is on every layer and in `header.metadata.jwk`. |
| `JWK_TEXT_SIZED_FROM_BASELINE` | info | normalized | JWK import | Text whose stored baseline the Jw_cad reference preset does not span was sized from that baseline (`details.count`). |
| `JWK_TEXT_WIDTH_FROM_PRESET` | info | normalized | JWK import | Text ends where the Jw_cad reference preset puts its end, which differs from the stored end of its baseline (`details.count`, `details.max_delta_mm`). |
| `JWK_TRAILING_DATA` | warning | skipped | JWK import | Bytes after the declared body of the symbol were skipped. |
| `JWS_DRAWING_SETTINGS_DEFAULTED` | info | normalized | JWS import | A JWS symbol stores no layer names, pen palette, line type patterns, paper size or memo; layers are named `<group>-<layer>` and line types use the Jw_cad defaults. |
| `JWS_IMAGE_REFERENCE_ONLY` | warning | - | JWS import | A `^@BM` image placement in a symbol refers to a file that a JWS cannot carry; the `IMAGE` entity keeps the path in `href` and has no pixels. |
| `JWS_SYMBOL_COORDINATES` | info | - | JWS import | The symbol's coordinates were kept in the paper millimetres of the drawing it was registered from; the insertion origin and the layer group scales are recorded in `header.metadata.jws` and were not applied. |
| `JWW_BLOCK_LIST_TRUNCATED` | error | skipped | JWW import | `ezjww` could not read the block definition list to its end (truncated count or record, corrupt tag); definitions read before the error were kept and the image archive after the list was not read (details carry the counts). |
| `JWW_CURVE_APPROXIMATED` | warning | approximated | JWW / JWS import | Source geometry was approximated. |
| `JWW_DECODE_REPLACED` | warning | normalized | JWW / JWS import | `ezjww` replaced undecodable CP932 byte sequences in a JWW string with U+FFFD (details carry field and byte offset). |
| `JWW_ENTITY_CONVERSION_FAILED` | error | skipped | JWW / JWS import | A malformed JWW entity was skipped. |
| `JWW_ENTITY_LIST_TRUNCATED` | error | skipped | JWW import | `ezjww` could not read the main entity list to its end (truncated upload, unknown record layout, corrupt tag); entities parsed before the error were kept, the rest and all block definitions were skipped. |
| `JWW_IMAGE_DECODE_FAILED` | warning | skipped | JWW import | An embedded image could not be decompressed; the `IMAGE` keeps the path in `href` and has no pixels. |
| `JWW_IMAGE_EMBEDDED` | info | converted | JWW import | A `^@BM` image placement became an `IMAGE` entity with the file bytes decoded from the drawing's image archive into `data`. |
| `JWW_IMAGE_LINKED` | warning | - | JWW import | A `^@BM` image placement refers to a file that is not embedded in the drawing (external link, or a `%temp%` name missing from the archive); the `IMAGE` keeps the path in `href` and has no pixels. |
| `JWW_METADATA_SETTING_EXTRACTED` | info | preserved_metadata | JWW / JWS import | A sentinel-positioned Jw_cad internal setting record was retained under `header.metadata.jww.settings` instead of becoming drawing TEXT. |
| `JWW_PEN_TABLE_PRESERVED` | info | preserved_metadata | JWW import | The printer pen table of the file (the line width Jw_cad prints each pen color with, `ezjww` >= 0.7.1) was kept under `header.metadata.jww.pens`; entities with pen width 0 take their width from it. `details.widths_in_mm` counts the pens whose width could be expressed in millimetres. |
| `JWW_TEXT_HEIGHT_DEFAULTED` | warning | normalized | JWW / JWS import | A non-positive text height was replaced. |
| `JWW_UNRESOLVED_BLOCK_REFERENCE` | warning | - | JWW / JWS import | A referenced JWW block was not resolved. |
| `JWW_UNSUPPORTED_ENTITY` | warning | skipped | JWW / JWS import | Unsupported JWW entities were skipped: one diagnostic per entity kind, and `details.count` is their number. |
| `JWW_ZERO_BLOCK_SCALE_NORMALIZED` | warning | normalized | JWW / JWS import | A zero block scale was replaced. |
| `JWW_ZERO_FLATNESS_NORMALIZED` | warning | normalized | JWW / JWS import | A zero ellipse flatness was replaced. |
| `MI_ANNOTATION_FLATTENED` | warning | flattened | MI import | An MI annotation such as a leader was represented by simpler IR geometry while its source semantics remain in metadata. |
| `MI_CURVE_APPROXIMATED` | warning | approximated | MI import | An MI spline fallback or curved hatch boundary was sampled as a polyline. |
| `MI_ENTITY_CONVERSION_FAILED` | error | skipped | MI import | A malformed typed MI entity was skipped in lenient mode. |
| `MI_INSTANCE_SKIPPED` | error | skipped | MI import | An unresolved, cyclic, or non-affine MI assembly instance was skipped in lenient mode. |
| `MI_MULTISHEET_TILED` | warning | flattened | MI import | Sheets the drawing keeps on top of each other were placed side by side along +X in one IR modelspace; offsets remain in source metadata. |
| `MI_PARSER_DIAGNOSTIC` | warning | forwarded | MI import | An `ezmi2d` diagnostic was forwarded with its upstream code, action, and source span in `details`. The instance severity follows the upstream diagnostic. |
| `MI_SOURCE_SEMANTICS_PRESERVED` | warning | preserved_metadata | MI import | MI semantics without an exact operational IR field, such as unscaled lineweight values or hatch pattern definitions, were retained in metadata. |
| `MI_UNKNOWN_UNITS` | warning | preserved_metadata | MI import | The MI drawing-unit label had no IR unit mapping. |
| `MI_UNSUPPORTED_ANNOTATION` | warning | skipped | MI import | An MI annotation without a lossless IR equivalent was skipped while referenced graphics remained available. |
| `MI_UNSUPPORTED_ENTITY` | warning | skipped | MI import | An `ezmi2d.UnsupportedEntity` raw fallback had no typed mapping and was skipped. |
| `PDF_PAGES_TILED` | warning | flattened | PDF import | Multiple pages were placed side by side in one IR modelspace with page offsets retained in metadata. |
| `PDF_PAGE_ROTATED` | info | normalized | PDF import | The page /Rotate was applied so coordinates follow the page as displayed. |
| `PDF_LAYERS_FROM_OCG` | info | detected | PDF import | Layers were taken from optional content group names. |
| `PDF_LAYERS_INFERRED` | info | detected | PDF import | The PDF has no layers; entities were sorted into layers by kind, linetype and line width. |
| `PDF_DASHED_LINES_REBUILT` | info | normalized | PDF import | Separate dash strokes on one line were joined into single lines with a dashed linetype. |
| `PDF_POLYLINE_ARC_REFITTED` | info | normalized | PDF import | Evenly turning polyline runs that trace a circle were replaced by arcs or circles. |
| `PDF_POINT_FROM_TINY_SHAPE` | info | normalized | PDF import | Closed shapes smaller than 0.1 mm (plotted point markers) were read as points. |
| `PDF_FILL_AS_LINE` | info | normalized | PDF import | Thin filled rectangles were read as lines with the rectangle width as lineweight. |
| `PDF_FLAT_FILL_AS_LINE` | info | normalized | PDF import | Filled outlines without area (two points) were read as hairlines, the way a fill without area is painted; `details.count` is their number. |
| `PDF_HATCH_FLATTENED` | warning | approximated | PDF import | Curved boundaries of filled shapes were flattened into polygon hatch loops. |
| `PDF_TEXT_AS_OUTLINES` | warning | flattened | PDF import | Many small filled curve shapes look like text converted to outlines; they stay hatches. |
| `PDF_CLIP_APPROXIMATED` | warning | approximated | PDF import | Entities crossing a non-rectangular clip were kept whole. |
| `PDF_CLIPPED_OUT` | info | skipped | PDF import | Entities entirely outside their clip were dropped. |
| `PDF_TEXT_INVISIBLE_SKIPPED` | info | skipped | PDF import | Invisible text (render mode 3, typically an OCR layer) was skipped. |
| `PDF_TEXT_UNMAPPED_SKIPPED` | warning | skipped | PDF import | Text characters without a Unicode mapping were skipped. |
| `PDF_IMAGE_PLACEHOLDER` | warning | preserved_metadata | PDF import | A raster image keeps its placement only; pixels were not embedded. |
| `PDF_IMAGE_TOO_LARGE` | warning | preserved_metadata | PDF import | A raster image exceeded the embedding pixel limit and keeps its placement only. |
| `PDF_IMAGE_EMBED_FAILED` | warning | preserved_metadata | PDF import | A raster image could not be decoded and keeps its placement only. |
| `PDF_UNSUPPORTED_OBJECT` | warning | skipped | PDF import | An unsupported page object, such as a shading, was skipped. |
| `PDF_FORM_DEPTH_EXCEEDED` | warning | skipped | PDF import | A form XObject nested deeper than the supported depth was skipped. |
| `PDF_ANNOTATIONS_SKIPPED` | info | skipped | PDF import | Annotations were skipped; only page content is read. |
| `PDF_DUPLICATE_REMOVED` | info | skipped | PDF import | Exact duplicate lines, arcs or circles were removed. |
| `PDF_SCALE_ESTIMATED` | info | normalized | PDF import | The plot scale recovered from dimension texts was applied; coordinates are model millimetres. |
| `PDF_SCALE_FROM_TITLE_BLOCK` | info | normalized | PDF import | The plot scale stated in the title block was applied; coordinates are model millimetres. |
| `PDF_SCALE_APPLIED` | info | normalized | PDF import | The requested plot scale was applied; coordinates are model millimetres. |
| `PDF_SCALE_UNKNOWN` | info | - | PDF import | Too few dimension texts agreed on a plot scale; coordinates stay paper millimetres. |
| `PDF_ENTITY_CONVERSION_FAILED` | error | skipped | PDF import | A PDF page object that could not be converted was skipped. |
| `SXF_CURVE_APPROXIMATED` | warning | approximated | SXF import | Source geometry was approximated. |
| `SXF_DIMENSION_CONVERSION_FAILED` | error | skipped | SXF import | A malformed SXF dimension was skipped. |
| `SXF_DRAWING_WARNING` | warning | - | SXF import | The SXF drawing backend reported a warning. |
| `SXF_P21_SEMANTICS_FLATTENED` | warning | flattened | SXF import | P21 semantics were flattened to drawing primitives. |
| `SXF_PARTIAL_DRAWING_AMBIGUOUS` | warning | flattened | SXF import | Entities of a compound figure placed in several partial drawings were left without a partial drawing. |
| `SXF_PARTIAL_DRAWING_FLATTENED` | info | flattened | SXF import | Partial drawings were flattened to sheet coordinates; their placements are kept in `header.metadata.sxf.partial_drawings` and each entity names its partial drawing in `metadata.sxf.partial_drawing`. |
| `SXF_PRIMITIVE_CONVERSION_FAILED` | error | skipped | SXF import | A malformed SXF primitive was skipped. |
| `SXF_PRIMITIVE_SKIPPED` | warning | skipped | SXF import | Unsupported SXF primitives were skipped: one diagnostic per primitive kind, and `details.count` is their number. |

## Python access

Use `cad2d_ir.diagnostics.ALL_CODES` for exhaustive CI checks and
`cad2d_ir.diagnostics.DIAGNOSTIC_CODES` for catalog metadata.

## DRA-CAD diagnostics

The DRA-CAD adapter (`ezdracad`) reports per drawing, with the number of objects
in `details.count`:

| Code | Severity | Action | Condition |
| --- | --- | --- | --- |
| `DRACAD_3D_PROJECTED` | info | normalized | Three-dimensional lines and the edges of faces in space were projected to the XY plane; faces are not filled. |
| `DRACAD_ARROWHEAD_UNKNOWN` | warning | skipped | An arrowhead has a type outside the known ones and is left out. |
| `DRACAD_CURVE_APPROXIMATED` | info | approximated | Quadratic and cubic splines and Bezier curves became polylines through the points `ezdracad` evaluates. |
| `DRACAD_DEFINITION_NOT_DRAWN` | warning | skipped | A dimension or hatch has a definition but no saved geometry; DRA-CAD draws nothing for it either, and it is left out. |
| `DRACAD_DIMENSION_FROM_PACKAGE` | info | exploded | Dimensions are drawn from the lines, arcs, arrowheads and text DRA-CAD saved for them, as a block in `definition.block`; they are not associative. |
| `DRACAD_ENTITY_CONVERSION_FAILED` | error | skipped | A decoded object could not be converted (non-strict mode); it was skipped. |
| `DRACAD_EXTERNAL_REFERENCE_SKIPPED` | warning | skipped | A reference to another drawing is left out, whether it is laid under this one or placed as a part: the referenced file is not part of this file. `details.files` lists the names. |
| `DRACAD_GENERATION_UNVERIFIED` | warning | assumed | The file was saved in a record generation outside those the reader was checked against (raw markers 3 to 25); it was read with the same record layouts. |
| `DRACAD_IMAGE_REFERENCED` | info | normalized | A placed image keeps the path of its file in `href`; a DRA-CAD drawing does not contain the pixels. |
| `DRACAD_LAYOUT_SHEETS` | info | preserved | Sheets of the drawing are kept as `layouts`, with their windows onto the model; `entities` is the model. |
| `DRACAD_PARTIAL_READ` | warning | skipped | `ezdracad` could not decode every object: kinds it does not read, objects that did not fit their layout, or stray records. `details` has the counts by object kind. |
| `DRACAD_PASTED_OBJECT_SKIPPED` | warning | skipped | An object pasted from another program that is not a bitmap picture is left out: only the program it comes from can draw it. `details.kinds` lists the kinds as their programs name them. |
| `DRACAD_PASTED_PICTURE_EMBEDDED` | info | preserved | A picture pasted into the drawing as a bitmap is an `IMAGE` with its pixels in `data`: the bitmap is part of the file. |
| `DRACAD_POLYLINE_EXPLODED` | info | exploded | The members of a polyline do not form one path; they are drawn as separate lines and arcs and the fill of the polyline is left out. |
| `DRACAD_TEXT_FIELD_FILLED` | info | normalized | Text fields (`{TCODE:…}`, `{PSET:…}`) were replaced by what DRA-CAD prints for them: the file name, the comment, the paper, the scales and the property set of the drawing. |
| `DRACAD_TEXT_FIELD_UNRESOLVED` | info | normalized | Text fields were left empty: DRA-CAD takes their values from the application, the user, the clock or the file system, not from the drawing. |
| `DRACAD_TEXT_FORMAT_REMOVED` | info | normalized | A text lost its inline formatting (font, height and colour of a part of the text); the characters are kept. |
| `DRACAD_TEXT_VERTICAL_IGNORED` | info | normalized | A text in a font for vertical writing is laid out horizontally. |
| `DRACAD_UNDEFINED_BLOCK` | warning | skipped | A block reference names a block the file does not define; it is left out. |
| `DRACAD_UNITS_ASSUMED_MM` | info | assumed | A DRA-CAD drawing carries no unit; coordinates were taken as millimetres at real size. The drawing scale and the sheet are in `header.metadata.dracad`. |
| `DRACAD_VIEWPORT_SKIPPED` | warning | skipped | A window of a sheet is left out: its outline is not a rectangle or its view is not usable. |

## Tfas diagnostics

The Tfas adapter (`eztfas`) reports per drawing, with the number of shapes or
sheets in `details`:

| Code | Severity | Action | Condition |
| --- | --- | --- | --- |
| `TFAS_3D_GEOMETRY_SKIPPED` | info | skipped | Vertex lists of the 3D model of pipes, ducts and parts are not part of the 2D drawing and are left out. |
| `TFAS_ATTRIBUTES_DEFAULTED` | info | assumed | Shapes carry no colour or no line type of their own and their Tfas layer names none either; Tfas chooses these as it draws. They take the default colour and a continuous line. `details` has the counts. |
| `TFAS_ENTITY_CONVERSION_FAILED` | error | skipped | A shape could not be converted (non-strict mode); it was skipped. |
| `TFAS_HIDDEN_LAYERS` | info | normalized | Shapes on Tfas layers that were not displayed when the drawing was saved are on hidden layers named `sheet / layer`. `details.layers` lists them. |
| `TFAS_HIDDEN_SHAPES_SKIPPED` | info | skipped | Shapes whose outline is stored as not drawn (construction geometry, other representations of a part, joined ends of pipes and ducts) are left out, as Tfas does not draw them. |
| `TFAS_LAYOUT_SHEETS_SKIPPED` | warning | skipped | Sheets of print layouts, which show the model through windows, are left out; only the model layout is converted. `details.sheets` lists their names. |
| `TFAS_LINETYPE_PATTERN_UNKNOWN` | info | approximated | Line types whose dash pattern is not known are drawn as continuous lines. `details.linetypes` has the number of shapes by line type. |
| `TFAS_PARTIAL_READ` | warning | skipped | `eztfas` could not read every part of the drawing: whole sheets, or shapes of kinds it does not read. They are left out; `details` has the counts. |
| `TFAS_POINTS_SKIPPED` | info | skipped | Points, which mark reference positions of figures such as dimensions, are left out. |
| `TFAS_SHEETS_AS_LAYERS` | info | normalized | The sheets of the model layout became layers named after the sheets; a sheet that was not displayed when the drawing was saved is a hidden layer. The drawing scale and the paper are in `header.metadata.tfas`. |
| `TFAS_SHEET_LAYOUT_UNKNOWN` | warning | assumed | The layout a sheet belongs to could not be read; the sheet was taken as a sheet of the model layout. |
| `TFAS_STYLES_UNAVAILABLE` | warning | assumed | The installed `eztfas` does not report colours, line types, line widths and the state of Tfas layers (0.1.0a3 or later does); every shape takes the default colour and a continuous line, and shapes of hidden Tfas layers are drawn. |
| `TFAS_TEXT_ANCHOR_UNKNOWN` | info | assumed | A text has an alignment that is not identified; its insertion point was taken as the lower left corner. `details.codes` has the stored codes. |
| `TFAS_TEXT_VERTICAL_IGNORED` | info | normalized | A text in a font for vertical writing is laid out horizontally. |

## Vectorworks diagnostics

| Code | Severity | Action | Condition |
|---|---|---|---|
| `VWX_PARTIAL_READ` | warning | — | Some or all selected VWX content could not be reproduced. The status and skipped model and paper object counts are in `details`. |
| `VWX_READER_DIAGNOSTIC` | warning | varies | A VWX object or table needs attention. See the action, original `details.reader_code`, source ID and path when available. |
| `VWX_HIDDEN_LAYERS_KEPT` | info | preserved_metadata | Design layers that are hidden in the saved file were imported. `tables.layers[*].metadata.vwx.visibility` has the saved state; a hidden layer is switched off unless a sheet viewport shows it. `details.layers` is their number and `details.shown_by_viewports` the number left on for a viewport. |
| `VWX_SHEET_ONLY_GEOMETRY` | info | preserved_metadata | Geometry that only sheet viewports show (a class that is hidden in the drawing and shown by a viewport) is on layers marked `metadata.vwx.sheet_only`. `details.entities` and `details.layers` count them. |
| `VWX_HIDDEN_CLASS_OBJECTS_SKIPPED` | info | skipped | Objects of classes that are hidden in the saved file were left out. `details.count` is their number. |
| `VWX_NON_PLAN_OBJECTS_SKIPPED` | info | skipped | Objects without saved Top/Plan graphics (3D only) were left out. `details.count` is their number. |
| `VWX_SHEET_ORIGIN_MOVED` | info | normalized | Sheets were moved so that the printable area starts at the origin. `layouts[*].metadata.vwx.paper_origin_mm` is the sheet point that became the origin; `details.layouts` is the number of sheets moved. |
| `VWX_CLASS_LAYERS` | info | normalized | With `layers="classes"` the layers are the classes of the drawing. Design layers that are hidden in the saved file and sheet layers were not imported; `details` has the number of classes, hidden design layers and sheet layers. |

`details.reader_code` of `VWX_READER_DIAGNOSTIC` is the code `ezvwx` reports,
with the prefix `vwx.` (`vwx.approximation`, `vwx.unsupported_object`,
`vwx.gradient_fill`, ...). The set belongs to `ezvwx` and can grow with it.

## Netcad NCZ diagnostics

The NCZ adapter (`ezncz`) reports per drawing, with the number of entities or
layers in `details`:

| Code | Severity | Action | Condition |
| --- | --- | --- | --- |
| `NCZ_ALL_LAYERS_HIDDEN` | warning | assumed | Every layer that carries geometry is stored as not displayed, so nothing would be drawn; all layers are shown. |
| `NCZ_COLOR_UNMAPPED` | info | assumed | Entities have a colour index whose colour is not known; they take the colour of their layer. `details.indices` has the number of entities by index. |
| `NCZ_DEFINITIONS_NOT_PLACED` | info | skipped | Named definitions that the model space does not place are left out. |
| `NCZ_DEGENERATE_SKIPPED` | info | skipped | Entities without an extent (a radius or a size of zero, an empty text, a path of one point) are left out. `details.kinds` has the number by kind. |
| `NCZ_ELEVATION_DROPPED` | warning | projected | Entities have elevations; the drawing is projected to the XY plane and the elevations are left out. With entity provenance the elevation of a point is in `metadata.ncz.elevation`. |
| `NCZ_ENTITY_CONVERSION_FAILED` | error | skipped | An entity could not be converted (non-strict mode); it was skipped. Past twenty entities, one more diagnostic carries the total in `details.count`. |
| `NCZ_FILL_NOT_DRAWN` | info | approximated | Closed paths carry a mark that Netcad may paint them. What decides the painting is not known; only the outlines are drawn. |
| `NCZ_GEOGRAPHIC_COORDINATES` | warning | assumed | The coordinates are longitudes and latitudes in degrees; they are kept as they are and `header.units` is `unitless`. |
| `NCZ_HIDDEN_LAYERS` | info | normalized | Layers that were not displayed when the drawing was saved are hidden layers. `details.layers` lists them. |
| `NCZ_INSERT_UNRESOLVED` | warning | skipped | An insert is left out: its definition is missing, is not the only one of its name, places itself, or has a scale of zero. |
| `NCZ_LABELS_NOT_DRAWN` | info | skipped | Labels of open paths, rectangles and map sheets, and names of points and areas inside definitions, are not drawn. With entity provenance they are in `metadata.ncz.label`. |
| `NCZ_LAYER_STATE_UNKNOWN` | info | assumed | The drawing was saved by a Netcad before version 8, or names none. Whether a layer was displayed is not read for it, and every layer is shown. |
| `NCZ_LINE_STYLE_APPROXIMATED` | info | approximated | Entities use line styles without a simple dash pattern; they are drawn as continuous lines. `details.styles` has the number of entities by style. |
| `NCZ_NAMES_DRAWN` | info | converted | Names of points and of closed polygons (point numbers, parcel numbers) became `TEXT` entities where Netcad writes them: centred above the point, and centred in the polygon on the horizontal line through the middle of its height. Of a name in the form block/parcel the parcel is written. A name that is a text of the drawing already is not written again. The size Netcad used is not read from the file; the texts are 1.5 drawing units high, less in a small drawing. |
| `NCZ_READER_NOTES` | info | normalized | `ezncz` noted irregularities of the file while reading it, such as a count in the header that differs from the records. `details.codes` has the number by kind. |
| `NCZ_SMART_OBJECTS_SKIPPED` | warning | skipped | Smart objects (plan notes, legends, scale bars) are left out. `details.owners` has the number by kind. |
| `NCZ_SYMBOL_PROXY` | warning | approximated | Symbols refer to symbol libraries outside the file; each is drawn as a circle with a cross at its position, size and rotation. |
| `NCZ_TABLE_ENTRIES_SKIPPED` | warning | skipped | Cells and rules of graphical tables that have no position in the drawing are left out. |
| `NCZ_UNITS_ASSUMED` | info | assumed | The file names no unit; the coordinates are taken as metres, X being the easting and Y the northing. |
| `NCZ_UNKNOWN_RECORDS_SKIPPED` | warning | skipped | Records of kinds that `ezncz` does not read are left out (non-strict mode). |

## KOSDIC diagnostics

The KOSDIC adapter (`ezkosdic`) reports per drawing. What `ezkosdic` notes
while it reads the file and resolves the sheet is reported once per kind, with
the number of occurrences in `details.count`:

| Code | Severity | Action | Condition |
| --- | --- | --- | --- |
| `KOSDIC_ASSUMED_RADIANS` | info | assumed | Models name no angle unit that is supported; their angles are read as radians. |
| `KOSDIC_CLIP_APPROXIMATION` | info | approximated | Curves or fills are cut at the boundary of a view by sampling. `details.reasons` has the number by kind. |
| `KOSDIC_CYCLIC_REFERENCE` | warning | skipped | Placements, curves or texts refer to themselves and are left out. |
| `KOSDIC_DASHED_STROKE` | info | approximated | Strokes with a width have a dash pattern that is invalid or too dense; they are not outlined and stay without their width. |
| `KOSDIC_DEGENERATE_PAPER_SIZE` | info | assumed | Views share a camera box without a positive size; their geometry is kept without cutting it to the box. |
| `KOSDIC_DEGENERATE_SKIPPED` | info | skipped | Items without an extent (a line of no length, an empty text, a fill without an area) are left out. `details.reasons` has the number by kind. |
| `KOSDIC_EMPTY_DRAWING` | warning | skipped | The sheet, or the file without a sheet, holds nothing that can be drawn. |
| `KOSDIC_EXPORT_APPROXIMATION` | info | approximated | Items are written in a form that IR entities can hold, such as a sampled boundary of a fill or a text without its mirroring. `details.reasons` has the number by kind. |
| `KOSDIC_EXPORT_SKIPPED` | warning | skipped | Items that IR entities cannot hold are left out, such as a text of several lines, a fill with an open boundary or a hatch whose pattern is outside the file. `details.reasons` has the number by kind. |
| `KOSDIC_FLATTENED_BLOCKS` | info | flattened | A file without a sheet has a placement with shear, which an `INSERT` cannot express; the symbols are resolved into their members. |
| `KOSDIC_HIDDEN_ITEMS_SKIPPED` | info | skipped | Items that the file marks as not displayed are left out. |
| `KOSDIC_INFERRED_CLOSING_EDGE` | info | normalized | Composite curves written by KOSCAD 1.1 repeat their first reference at the end; the closing edge is recovered from it. |
| `KOSDIC_INVALID_CLIP` | warning | assumed | The clipping boundary of a view is missing, open or degenerate; the rectangular window of the view is used. |
| `KOSDIC_INVALID_GEOMETRY` | warning | skipped | Items with invalid geometry are left out. `details.reasons` has the number by kind. |
| `KOSDIC_INVALID_HATCH` | warning | approximated | Hatches have an incomplete pattern; only their boundaries are kept. |
| `KOSDIC_INVALID_SHEET_SIZE` | info | assumed | The sheet has a negative extent; its paper origin is ignored. |
| `KOSDIC_INVALID_STRING_ESCAPE` | warning | preserved | Strings hold a STEP escape that is not valid; they are kept as written. |
| `KOSDIC_JOINED_SPLINE_FILL` | info | approximated | Fills have gaps between splines of less than a millionth of their size; the gaps are closed. |
| `KOSDIC_MISSING_HEADER` | info | assumed | Header records that KOSDIC files carry are missing; the file is read without them. |
| `KOSDIC_MISSING_SHEET` | warning | assumed | The file has no drawing sheet; the models that nothing places are read in model coordinates, with their symbols as blocks. |
| `KOSDIC_MISSING_SHEET_FRAME` | info | assumed | The sheet has no size or no axis; its own coordinate system is used. |
| `KOSDIC_MISSING_VERSION` | info | assumed | The file does not name its KOSDIC version; it is read by the rules of versions 1.1 and 1.2. |
| `KOSDIC_MODEL_COORDINATES` | info | normalized | The sheet shows one view at scale 1 without rotation; the document is in the coordinates of the model. `details.offset` is where the origin of the model lies on the sheet. |
| `KOSDIC_OPEN_FILL` | warning | skipped | Fills have boundaries that do not join; no closing edge is added, and `KOSDIC_EXPORT_SKIPPED` counts them among the items left out. |
| `KOSDIC_OTHER_SHEETS_SKIPPED` | warning | skipped | The file holds more than one drawing sheet; one is read and the others are left out. `details.sheet_ids` lists the sheets and `details.sheet_id` the one that was read. |
| `KOSDIC_PARTIAL_STROKE_CLIP` | info | approximated | Strokes with a width cross the boundary of a view in a way that their outline cannot follow; only the centre line is cut there. |
| `KOSDIC_PARTIAL_TEXT_CLIP` | info | approximated | Texts cross the boundary of their view; the whole text is kept. |
| `KOSDIC_READER_NOTES` | info | normalized | `ezkosdic` noted something about the file or the drawing that has no diagnostic of its own. `details.codes` has the number by kind. |
| `KOSDIC_RENAMED_LAYER` | info | renamed | Layers have a name that an IR table cannot hold, or that is used twice; they are renamed. |
| `KOSDIC_SAMPLED_CLIP` | info | approximated | The curved boundary of a view is sampled. |
| `KOSDIC_SHEET_COORDINATES` | info | assumed | The document is in the coordinates of the sheet, measured from its lower left corner in the unit of the sheet, because the sheet has several views, a view that is not at scale 1 (severity `warning`: lengths are those on the sheet) or a view that is rotated. `details.reason` is `views`, `scale` or `placement`; `details.view_scales` has the scales. |
| `KOSDIC_STROKE_WIDTH_DROPPED` | warning | approximated | Strokes with a width are drawn as lines without it: in a file without a sheet, or where the stroke has a dash pattern that cannot be outlined. With entity provenance the widths are in `source.metadata.segment_widths`. |
| `KOSDIC_TRAILER_MISMATCH` | info | normalized | The management data stored after the cabinet differ from the header of the STEP file inside; the header is used. |
| `KOSDIC_TRIMMED_HATCH` | info | normalized | Boundaries of hatches are trimmed to one closed loop where their curves meet. |
| `KOSDIC_UNDECODABLE_STRING` | warning | preserved | Strings hold bytes that are neither UTF-8 nor CP949; the bytes are kept. |
| `KOSDIC_UNKNOWN_LENGTH_UNIT` | warning | assumed | Models name no length unit that is supported; their coordinates are kept without scaling. |
| `KOSDIC_UNKNOWN_PAPER_TRANSFORM` | warning | skipped | Views have no usable camera or placement and cannot be placed on the sheet. |
| `KOSDIC_UNPRESENTED_CURVE` | info | skipped | Curves are listed in a shape set without an item that presents them; they are not drawn. |
| `KOSDIC_UNRESOLVED_REFERENCE` | warning | skipped | References point to instances that the file does not define (non-strict mode); what depends on them may be missing. |
| `KOSDIC_UNSUPPORTED_ITEM` | warning | skipped | Items of a kind that `ezkosdic` does not read are left out. `details.reasons` has the number by kind. |
| `KOSDIC_UNVERIFIED_VERSION` | warning | assumed | The file names a KOSDIC version that the reader has not been checked against (`details.version`); it is read by the rules of versions 1.1 and 1.2. |
| `KOSDIC_VIEW_CLIPPED` | info | normalized | Items that cross the boundary of a view are cut there (`details.clipped`) and items outside their view are left out (`details.outside`), as on the plotted sheet. |
| `KOSDIC_WIDE_STROKES_OUTLINED` | info | approximated | Strokes with a width are written as solid fills of their outlines, one for each edge, because an IR polyline has no width. `details.count` is the number of strokes and `details.fills` the number of fills. |

## HP-GL diagnostics

| Code | Severity | Action | Condition |
|---|---|---|---|
| `HPGL_CLIP_APPROXIMATED` | warning | approximated | Rectangle clipping applies to centerlines; painted stroke edges and clipped caps may differ. |
| `HPGL_CURVE_APPROXIMATED` | warning | approximated | A clipped/degenerate curve or polygon boundary uses core preview vertices. |
| `HPGL_DOT_APPROXIMATED` | warning | approximated | A pen dot uses POINT display semantics. |
| `HPGL_DXF_LAYOUT_METADATA_OMITTED` | warning | skipped | The current DXF writer does not serialize layout name or paper setup. |
| `HPGL_DXF_WIDTH_APPROXIMATED` | warning | approximated | HP-GL direct DXF export maps arbitrary pen widths to supported DXF lineweights; IR keeps original widths. |
| `HPGL_FILL_OMITTED` | warning | skipped | A collinear fill, a fill crossing its clip, or a nonzero winding fill is omitted because IR HATCH cannot express that case safely. |
| `HPGL_HATCH_EXPLODED` | warning | exploded | Hatch/crosshatch fill uses explicit core paint segments. |
| `HPGL_LINE_STYLE_APPROXIMATED` | warning | approximated | Nominal dash lengths are retained; per-path phase, adaptive repeats, caps or joins may differ. |
| `HPGL_PAGE_PROMOTED` | warning | normalized | The requested page became the model entities and its page metadata moved to header.metadata.hpgl; other pages remain layouts. |
| `HPGL_SOURCE_APPROXIMATION` | warning | approximated | An entity depends on an approximate source label/cursor; per-entity approximation metadata retains this marker. |
| `HPGL_SOURCE_DIAGNOSTIC` | warning | source_action | ezhpgl reports a source error, approximation or known omission; details retain its code and original byte span. |
| `HPGL_TEXT_APPROXIMATED` | warning | approximated | Positioned glyphs use substitute-font TEXT; reflected glyphs use block INSERT. |
| `HPGL_TEXT_CLIP_APPROXIMATED` | warning | approximated | In label mode a label line crossing its clip is kept whole; IR TEXT has no clip. |
| `HPGL_TEXT_CLIP_OMITTED` | warning | skipped | A glyph not wholly inside its clip envelope is omitted; original label bytes remain in layout metadata. |
| `HPGL_TEXT_ENCODING_GUESSED` | warning | approximated | In label mode label bytes outside Roman-8 (0x80-0x9F) were decoded as Shift_JIS (cp932); the original bytes remain in layout metadata. |

## iCAD SX diagnostics

`cad2d-ir[icad]` composes the 2D drawing area of an iCAD SX file from the
saved views (see [the ICD adapter](IMPORTERS.md#icad-sx-adapter)).

| Code | Severity | Action | Condition |
|---|---|---|---|
| `ICD_2D_UNITS_ASSUMED_MM` | info | assumed | iCAD SX stores view-local coordinates in millimetres; the sheet was composed in millimetres. |
| `ICD_2D_VIEW_PLACED` | info | normalized | 2D views were placed on the sheet by their saved placement records (origin and scale); `details.views` lists them. |
| `ICD_2D_PLACEMENT_MISSING` | warning | approximated | A 2D view has no placement record in the 2D global view; it keeps its own coordinates with the scale of its header (`details.layout` = `kept`), or, when the saved extents of several such views overlap, they are laid out side by side (`tiled`). |
| `ICD_2D_REGISTERED_PART` | info | normalized | The file is a registered part (a 2D library symbol); its view was read as the drawing at scale 1. |
| `ICD_2D_SCALE_APPLIED` | info | normalized | The sheet was divided by the dominant view scale so the drawing is at real size; the denominator is `header.metadata.icd.paper_scale`. |
| `ICD_2D_MIXED_SCALES` | warning | approximated | Views drawn at a scale other than the dominant one keep their place on the sheet but are not at real size; `details.scales` lists the other scales. |
| `ICD_2D_SHEET_DETECTED` | info | detected | The paper was taken from the extent of the 2D global view (an ISO A size, or the smallest one fitted around the frame) or from the geometry bounds; it is `header.metadata.icd.sheet`. |
| `ICD_2D_NO_VIEWS` | warning | skipped | The file has no 2D view (a 3D model only); the document is empty. |
| `ICD_2D_TYPE_UNSUPPORTED` | warning | skipped | Saved records of types icadkit does not decode (legacy dimension and text layouts, line information, motion records) were skipped; `details.types` counts them per raw type. |
| `ICD_2D_ENTITY_INVALID` | warning | skipped | A saved entity with invalid or non-finite geometry was skipped. |
| `ICD_2D_TEXT_UNPLACED` | warning | skipped | A text run has no saved line origin (rotated or unobserved layout) and was skipped. |
| `ICD_2D_TEXT_LAYOUT_PARTIAL` | info | approximated | A text with a partially qualified layout uses its saved origin and default metrics. |
| `ICD_2D_TEXT_VERTICAL_SPLIT` | info | approximated | Vertical writing was split into one `TEXT` per character stacked downwards. |
| `ICD_2D_TEXT_PRIVATE_USE` | warning | approximated | Texts contain private-use characters (iCAD SX's own symbol glyphs, CP932 0xF0xx); they are kept as saved and most fonts show nothing for them. `details.characters` counts them. |
| `ICD_2D_DIMENSION_FROM_SAVED` | info | flattened | Dimensions were rebuilt from the items iCAD SX saved (arrowheads as solid fills, dimension and extension lines, the value text) in a block referenced by `definition.block`; the construction semantics are not decoded. |
| `ICD_2D_DIMENSION_PARTIAL` | warning | approximated | Dimensions with an unobserved item layout keep their saved items only; the kind is `GENERIC`. |
| `ICD_2D_CURVE_AS_POLYLINE` | info | approximated | Free curves were drawn as `LWPOLYLINE`s interpolated through the knots iCAD SX saved; the segment coefficients of the smooth curve are not decoded. |
| `ICD_2D_LEADER_AS_LINES` | info | flattened | Leader notes were drawn as their text lines, a solid arrowhead and the leader lines; hidden alternative items were not drawn. |
| `ICD_2D_SYMBOL_ITEMS` | info | flattened | Symbols were drawn from their saved items (point markers, lines, arcs) and text runs; the member lists of groups carry no geometry. |
| `ICD_2D_ATTRIBUTE_RECORDS` | info | skipped | Attribute records (line information without framed items, motion verification) carry no drawing geometry and were not drawn; `details.count` counts them. |
| `ICD_2D_HATCH_AS_LINES` | info | flattened | Hatches were converted to the parallel lines iCAD SX saved (`metadata.icd.hatch`); the boundary and pattern are not kept as a `HATCH`. |
| `ICD_2D_LINE_WIDTH_ASSUMED` | info | assumed | Line width codes were mapped to provisional millimetre widths (`LINE_WIDTH_MM`: 2 = 0.25 mm, 3 = 0.35 mm, …). |
| `ICD_2D_LINE_STYLE_UNKNOWN` | warning | approximated | Entities with an unobserved line style code were drawn as continuous lines; `details.codes` counts them. |
| `ICD_2D_COLOR_PALETTE` | info | skipped | Colours are iCAD SX palette indices (kept in `metadata.icd.color_index`) and were not mapped to RGB. |

## eDrawings diagnostics

`cad2d-ir[edrawings]` composes the sheets of an eDrawings drawing (`.edrw`) from
the stored segment tree (see [the eDrawings adapter](IMPORTERS.md#edrawings-adapter)).

| Code | Severity | Action | Condition |
|---|---|---|---|
| `EDRW_UNITS_FROM_PROFILE` | info | normalized | The stored unit came from edrawings-kit's drawing-plane profile (the root `length` option and the header unit words); the sheet was composed in millimetres (`details.stored_unit`, `details.mm_per_unit`). |
| `EDRW_UNITS_FROM_SHEET` | info | normalized | The writer stored a sheet size (`fit width` / `fit height`), which eDrawings writers give in metres; coordinates were read as metres. |
| `EDRW_UNITS_ASSUMED` | warning | assumed | Neither the plane profile nor a sheet size declares the stored unit; the unit (metres, inches or millimetres) whose scaled extent best fills a standard paper was assumed (`details.stored_unit`). |
| `EDRW_SHEET_DETECTED` | info | detected | The paper of the main sheet was taken from the writer's sheet size (orientation and origin from the drawn frame) or fitted as the smallest standard paper around the geometry; it is `header.metadata.edrw.sheet` (`details.source`). |
| `EDRW_SHEETS_AS_LAYOUTS` | info | preserved | The drawing has several sheets; the first drawing sheet is the model space and the others are kept as `layouts` with their own paper (`details.sheets`). |
| `EDRW_MODEL_SHEET_SKIPPED` | info | skipped | The writer's `Model` sheet (the DXF model space the DXF/DWG Reader keeps beside the layouts) was not drawn because the file has layout sheets. |
| `EDRW_VIEW_PLACED` | info | normalized | Drawing views were placed on the sheet by their stored modelling matrices (scale and offset of the `2dmodel` segment); `details.views` lists them. |
| `EDRW_SCALE_APPLIED` | info | normalized | The sheet was divided by the dominant view scale so the drawing is at real size; the denominator is `header.metadata.edrw.paper_scale`. |
| `EDRW_MIXED_SCALES` | warning | approximated | Views drawn at a scale other than the dominant one keep their place on the sheet but are not at real size; `details.scales` lists the other scales. |
| `EDRW_VIEW_3D_SKIPPED` | info | skipped | Elements of the projected 3D models (`3dmodel` subtrees of the views) are not part of the 2D sheet and were not drawn; `details.count` counts them. |
| `EDRW_VIEW_NOT_PROJECTED` | warning | skipped | Views that store only the 3D model they show (eDrawings projects it when it opens the file) and no 2D line work (texts and the hole markers a view keeps switched off are not line work) have no outlines in the drawing; `details.views` counts them out of `details.total_views`. |
| `EDRW_HIDDEN_SKIPPED` | info | skipped | Elements hidden in eDrawings (visibility off inside the sheet: hole markers, view names, reference paths) were not drawn; `details.count` counts them. |
| `EDRW_DIMENSION_AS_LINES` | info | flattened | Dimensions and annotations are the lines, arrowheads and text eDrawings saved; the drawing has no editable `DIMENSION` entities. |
| `EDRW_TEXT_AS_GEOMETRY` | info | preserved | Text the writer stroked into line work (`textasgeom` segments, the DXF/DWG Reader's default) stays `LWPOLYLINE`s; it is not searchable text. `details.count` counts the strokes. |
| `EDRW_TEXT_HEIGHT_ASSUMED` | info | assumed | Texts without a stored font size, or with a size in an unsupported unit, are drawn 2.5 mm high on paper. |
| `EDRW_TEXT_ANCHOR_ASSUMED` | info | approximated | Text anchors were read with the convention eDrawings' writers use (`center_right` = the text lies to the right of the point, on its baseline), checked against the source DXF of the DXF/DWG Reader; the stored anchor is `metadata.edrw.anchor`. |
| `EDRW_POLYGON_AS_HATCH` | info | normalized | Polygons whose faces are shown (`filled` segments: arrowheads, filled glyphs) are solid `HATCH`es; outlined polygons are closed `LWPOLYLINE`s. `details.count` counts the hatches. |
| `EDRW_LINE_WIDTH_ASSUMED` | info | assumed | Relative line weights above the default were mapped to millimetre widths (2 = 0.5 mm, …, capped at 1 mm). |
| `EDRW_ELEMENT_UNSUPPORTED` | info | skipped | Elements of kinds the importer does not draw (images, meshes, splines) were skipped; `details.kinds` lists them. |
| `EDRW_ENTITY_INVALID` | warning | skipped | An element with invalid or non-finite geometry (a circle through collinear points, a line without two points) was skipped. |
| `EDRW_NO_GEOMETRY` | error | skipped | No 2D sheet geometry could be read (an old eDrawings stream edrawings-kit does not decode, or a file without sheets); the document is empty. |
