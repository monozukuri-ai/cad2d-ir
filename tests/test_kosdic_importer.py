from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from cad2d_ir import (
    convert_file_to_ir,
    convert_ir_to_dxf_text,
    convert_kosdic_file_to_ir,
    detect_source_format,
    validate_ir,
)
from cad2d_ir.cli import main
from cad2d_ir.diagnostics import DIAGNOSTIC_CODES
from cad2d_ir.importers import (
    ImporterError,
    ImportOptions,
    MissingOptionalDependencyError,
    UnsupportedSourceFormatError,
)
from cad2d_ir.importers import kosdic as adapter

ezkosdic = pytest.importorskip("ezkosdic")

# A drawing written for these tests: one sheet with one view at scale 1 whose
# origin lies at (10, 5) on the sheet (see tests/data/kosdic/README.md).
DATA = Path(__file__).parent / "data" / "kosdic"
PLAN_STP = DATA / "plan.stp"
PLAN_KOS = DATA / "plan.kos"
PLAN_STP_SHA256 = "93744e577d2a96bfce6ea8eb3031d477f15faeb48982d51cb5c429a833cc6fe6"
PLAN_KOS_SHA256 = "fba736fbf6a72846b0b027dbde4c43adf9be3183f3daff262416eef1d8736a2a"
TITLE = "평면도"
END = b"ENDSEC;\nEND-ISO-10303-21;"


# ---------------------------------------------------------------------------
# Variants of the drawing


def _replace(data: bytes, old: bytes, new: bytes) -> bytes:
    assert data.count(old) == 1, old
    return data.replace(old, new)


def _append(data: bytes, records: bytes) -> bytes:
    return _replace(data, END, records + END)


def _variant(tmp_path: Path, data: bytes, name: str = "variant.stp") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def _plan() -> bytes:
    return PLAN_STP.read_bytes()


def _scaled() -> bytes:
    """The image of the view is half the size of its window: scale 0.5."""
    data = _replace(
        _plan(),
        b"#11=CAMERA_IMAGE_2D_WITH_SCALE('',#12,#4);",
        b"#11=CAMERA_IMAGE_2D_WITH_SCALE('',#12,#200);",
    )
    return _append(data, b"#200=PLANAR_BOX('',50.,30.,#18);\n")


def _rotated() -> bytes:
    """The view is placed on the sheet turned by a quarter."""
    data = _replace(
        _plan(), b"#14=MAPPED_ITEM('',#13,#3);", b"#14=MAPPED_ITEM('',#13,#201);"
    )
    return _append(
        data,
        b"#201=AXIS2_PLACEMENT_2D('',#1,#202);\n#202=DIRECTION('',(0.,1.));\n",
    )


def _two_views() -> bytes:
    """A second view of the same model at scale 0.2, placed at (70, 40)."""
    data = _replace(
        _plan(),
        b"#15=DRAWING_SHEET_REVISION('Main',(#14),#9,'');",
        b"#15=DRAWING_SHEET_REVISION('Main',(#14,#207),#9,'');",
    )
    return _append(
        data,
        b"#203=PLANAR_BOX('',20.,12.,#18);\n"
        b"#204=CAMERA_IMAGE_2D_WITH_SCALE('',#12,#203);\n"
        b"#205=PRESENTATION_VIEW('Key',(#204),#9);\n"
        b"#206=CAMERA_USAGE(#3,#205);\n"
        b"#207=MAPPED_ITEM('',#206,#209);\n"
        b"#208=CARTESIAN_POINT('',(70.,40.));\n"
        b"#209=AXIS2_PLACEMENT_2D('',#208,#2);\n",
    )


def _two_sheets() -> bytes:
    return _append(
        _plan(),
        b"#210=DRAWING_SHEET_REVISION('Second',(#14),#9,'');\n"
        b"#211=PRESENTATION_SIZE(#210,#4);\n",
    )


def _no_sheet() -> bytes:
    data = _replace(_plan(), b"#15=DRAWING_SHEET_REVISION('Main',(#14),#9,'');\n", b"")
    return _replace(data, b"#16=PRESENTATION_SIZE(#15,#4);\n", b"")


def _codes(result: Any) -> dict[str, Any]:
    codes = [diagnostic.code for diagnostic in result.diagnostics]
    assert len(codes) == len(set(codes)), codes
    return {diagnostic.code: diagnostic for diagnostic in result.diagnostics}


def _by_layer(document: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for entity in document["entities"]:
        result.setdefault(entity["layer"], []).append(entity)
    return result


def _tuples(value: Any, path: str = "document") -> list[str]:
    """Where ``value`` holds a tuple (a document holds lists)."""
    if isinstance(value, tuple):
        return [path]
    if isinstance(value, dict):
        return [
            found
            for key, item in value.items()
            for found in _tuples(item, f"{path}.{key}")
        ]
    if isinstance(value, list):
        return [
            found
            for index, item in enumerate(value)
            for found in _tuples(item, f"{path}[{index}]")
        ]
    return []


def _box(loop: dict[str, Any]) -> tuple[float, float, float, float]:
    xs = [vertex[0] for vertex in loop["vertices"]]
    ys = [vertex[1] for vertex in loop["vertices"]]
    return (min(xs), min(ys), max(xs), max(ys))


# ---------------------------------------------------------------------------
# The fixture


def test_fixture_files_are_the_ones_described() -> None:
    assert hashlib.sha256(PLAN_STP.read_bytes()).hexdigest() == PLAN_STP_SHA256
    assert hashlib.sha256(PLAN_KOS.read_bytes()).hexdigest() == PLAN_KOS_SHA256
    assert PLAN_STP.read_bytes().isascii()
    assert PLAN_KOS.read_bytes().startswith(b"MSCF")


def test_plan_is_read_as_plotted_in_model_coordinates() -> None:
    result = convert_kosdic_file_to_ir(PLAN_KOS)
    document = result.document
    validate_ir(document)

    assert document["source"] == {
        "format": "kosdic",
        "version": "1.2",
        "name": "plan.kos",
        "sha256": PLAN_KOS_SHA256,
        "metadata": {
            "kosdic": {
                "parser": "ezkosdic",
                "parser_version": ezkosdic.__version__,
                "container": "kos",
                "sheets": document["source"]["metadata"]["kosdic"]["sheets"],
                "views": document["source"]["metadata"]["kosdic"]["views"],
            }
        },
    }
    assert document["header"] == {
        "units": "mm",
        "angle_unit": "deg",
        "coord_space": "world",
        "metadata": {
            "kosdic": {
                "space": "sheet",
                "coordinates": "model",
                "sheets": 1,
                "views": 1,
                "version": "1.2",
                "sheet": {
                    "id": 15,
                    "name": "Main",
                    "unit": "mm",
                    "size": [100.0, 60.0],
                    "origin": [-10.0, -5.0],
                },
                "view_scales": [1.0],
                "model_offset": [10.0, 5.0],
            }
        },
    }
    assert "blocks" not in document["tables"]
    assert list(document["tables"]["layers"]) == [
        "Wall",
        "Column",
        "Label",
        "Road",
        "Axis",
    ]
    assert document["tables"]["linetypes"] == {
        "CONTINUOUS": {"description": "Continuous line", "pattern_mm": []},
        "CENTER": {"pattern_mm": [4.0, -1.0, 0.5, -1.0]},
    }

    layers = _by_layer(document)
    outline, cut = layers["Wall"]
    assert outline["kind"] == "LWPOLYLINE" and outline["closed"] is True
    assert outline["vertices"] == [[0.0, 0.0], [80.0, 0.0], [80.0, 50.0], [0.0, 50.0]]
    # The line to (120, 25) ends where the window of the view ends.
    assert (cut["kind"], cut["p1"], cut["p2"]) == ("LINE", [70.0, 25.0], [90.0, 25.0])

    # A symbol is resolved into its members at each of its placements.
    small, large = layers["Column"]
    assert (small["kind"], small["center"], small["radius"]) == (
        "CIRCLE",
        [20.0, 25.0],
        3.0,
    )
    assert (large["kind"], large["center"], large["radius"]) == (
        "CIRCLE",
        [60.0, 25.0],
        6.0,
    )

    title, bar = layers["Label"]
    assert title["kind"] == "TEXT" and title["text"] == TITLE
    assert (title["insert"], title["height"], title["rotation"]) == (
        [40.0, 42.0],
        5.0,
        0.0,
    )
    assert (title["halign"], title["valign"]) == ("center", "middle")
    assert document["tables"]["text_styles"][title["style"]]["family"] == "Dotum"
    assert bar["kind"] == "HATCH" and bar["solid"] is True
    assert _box(bar["loops"][0]) == (28.0, 36.0, 52.0, 37.0)

    (arc,) = layers["Axis"]
    assert (arc["kind"], arc["center"], arc["radius"]) == ("ARC", [70.0, 40.0], 8.0)
    assert (arc["start_angle"], arc["end_angle"]) == (0.0, 90.0)
    assert arc["linetype"] == "CENTER"

    assert result.statistics == {
        "source_format": "kosdic",
        "container": "kos",
        "kosdic_version": "1.2",
        "instances": 112,
        "units": "mm",
        "space": "sheet",
        "coordinates": "model",
        "sheets": 1,
        "views": 1,
        "view_scales": [1.0],
        "layers": 5,
        "hidden_layers": 0,
        "blocks": 0,
        "block_entities": 0,
        "wide_strokes_outlined": 2,
        "outline_fills": 3,
        "wide_strokes_as_lines": 0,
        "approximated_entities": 0,
        "hidden_entities": 1,
        "clipped_entities": 1,
        "outside_entities": 1,
        "converted_entities": 10,
        "converted_entity_counts": {
            "ARC": 1,
            "CIRCLE": 2,
            "HATCH": 4,
            "LINE": 1,
            "LWPOLYLINE": 1,
            "TEXT": 1,
        },
        "skipped_entities": 1,
    }


def test_plan_reports_what_it_left_out_and_changed() -> None:
    codes = _codes(convert_kosdic_file_to_ir(PLAN_KOS))
    assert sorted(codes) == [
        "KOSDIC_DEGENERATE_SKIPPED",
        "KOSDIC_HIDDEN_ITEMS_SKIPPED",
        "KOSDIC_MODEL_COORDINATES",
        "KOSDIC_VIEW_CLIPPED",
        "KOSDIC_WIDE_STROKES_OUTLINED",
    ]
    assert codes["KOSDIC_MODEL_COORDINATES"].details == {"offset": [10.0, 5.0]}
    assert codes["KOSDIC_DEGENERATE_SKIPPED"].details == {
        "count": 1,
        "reasons": {"Zero-length line": 1},
    }
    assert codes["KOSDIC_HIDDEN_ITEMS_SKIPPED"].details == {"count": 1}
    # ezkosdic counts the line outside the view among the clipped ones.
    assert codes["KOSDIC_VIEW_CLIPPED"].details == {"clipped": 1, "outside": 1}
    assert codes["KOSDIC_WIDE_STROKES_OUTLINED"].details == {"count": 2, "fills": 3}
    assert all(diagnostic.severity == "info" for diagnostic in codes.values())
    for diagnostic in codes.values():
        entry = DIAGNOSTIC_CODES[diagnostic.code]
        assert (diagnostic.severity, diagnostic.action) == (
            entry.severity,
            entry.action,
        )
        assert diagnostic.message.endswith(".")


def test_strokes_with_a_width_become_solid_fills_of_their_outline() -> None:
    document = convert_kosdic_file_to_ir(PLAN_KOS).document
    first, second, arrow = _by_layer(document)["Road"]
    for fill in (first, second, arrow):
        assert fill["kind"] == "HATCH" and fill["solid"] is True
        assert fill["lineweight_mm"] == 0.0
        assert len(fill["loops"]) == 1
    # The stroke of 2 mm: one fill for each of its two edges.
    assert _box(first["loops"][0]) == (10.0, 9.0, 40.0, 11.0)
    assert _box(second["loops"][0]) == (39.0, 10.0, 41.0, 20.0)
    assert first["source"]["id"] == second["source"]["id"]
    assert first["source"]["metadata"]["segment_widths"] == [[2.0, 2.0]]
    # The arrow narrows from 3 mm at (50, 10) to nothing at (60, 10).
    assert sorted(arrow["loops"][0]["vertices"]) == [
        [50.0, 8.5],
        [50.0, 11.5],
        [60.0, 10.0],
    ]
    assert arrow["source"]["metadata"]["segment_widths"] == [[3.0, 0.0]]


def test_plain_and_packed_forms_give_the_same_document() -> None:
    packed = convert_kosdic_file_to_ir(PLAN_KOS)
    plain = convert_kosdic_file_to_ir(PLAN_STP)
    assert plain.document["source"]["name"] == "plan.stp"
    assert plain.document["source"]["sha256"] == PLAN_STP_SHA256
    assert plain.document["source"]["metadata"]["kosdic"]["container"] == "stp"
    assert plain.statistics["container"] == "stp"

    def comparable(result: Any) -> dict[str, Any]:
        document = copy.deepcopy(result.document)
        del document["source"]["name"], document["source"]["sha256"]
        del document["source"]["metadata"]["kosdic"]["container"]
        return document

    # The title is an escape in the plain file and CP949 bytes in the cabinet.
    assert comparable(plain) == comparable(packed)
    assert [d.code for d in plain.diagnostics] == [d.code for d in packed.diagnostics]
    assert {
        key: value for key, value in plain.statistics.items() if key != "container"
    } == {key: value for key, value in packed.statistics.items() if key != "container"}


def test_entity_provenance_is_optional() -> None:
    with_provenance = convert_kosdic_file_to_ir(PLAN_KOS).document
    for entity in with_provenance["entities"]:
        assert entity["source"]["format"] == "kosdic"
        assert entity["source"]["metadata"]["sheet_id"] == 15
    title = _by_layer(with_provenance)["Label"][0]
    assert title["metadata"]["kosdic"]["font"] == "Dotum.ttf"
    views = with_provenance["source"]["metadata"]["kosdic"]["views"]
    assert [view["id"] for view in views] == [10]
    # As ezkosdic states it: where a point of the model lies on the sheet.
    assert views[0]["model_to_paper"] == [1.0, 0.0, 0.0, 1.0, 10.0, 5.0]

    plain = convert_kosdic_file_to_ir(PLAN_KOS, entity_provenance=False)
    validate_ir(plain.document)
    assert all(
        "source" not in entity and "metadata" not in entity
        for entity in plain.document["entities"]
    )
    assert plain.document["source"]["metadata"] == {
        "kosdic": {
            "parser": "ezkosdic",
            "parser_version": ezkosdic.__version__,
            "container": "kos",
        }
    }
    assert plain.statistics == convert_kosdic_file_to_ir(PLAN_KOS).statistics
    # ezkosdic keeps ids, matrices and windows as tuples; a document holds JSON types only.
    assert _tuples(with_provenance) == []
    assert _tuples(plain.document) == []
    assert json.loads(json.dumps(with_provenance)) == with_provenance

    def bare(document: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            {
                key: value
                for key, value in entity.items()
                if key not in ("source", "metadata")
            }
            for entity in document["entities"]
        ]

    assert bare(plain.document) == bare(with_provenance)


def test_document_exports_to_dxf_with_hangul() -> None:
    document = convert_kosdic_file_to_ir(PLAN_KOS, entity_provenance=False).document
    text = convert_ir_to_dxf_text(document, target_version="AC1024").dxf_text
    assert TITLE in text
    assert "\nHATCH\n" in text and "\nCENTER\n" in text


# ---------------------------------------------------------------------------
# Sheets that are not the model moved


def test_scaled_view_keeps_sheet_coordinates(tmp_path: Path) -> None:
    result = convert_kosdic_file_to_ir(_variant(tmp_path, _scaled()))
    metadata = result.document["header"]["metadata"]["kosdic"]
    assert metadata["coordinates"] == "sheet"
    assert metadata["view_scales"] == [0.5]
    assert "model_offset" not in metadata
    assert metadata["sheet"]["origin"] == [0.0, 0.0]
    outline = _by_layer(result.document)["Wall"][0]
    # (0, 0)-(80, 50) of the model at half its size, from the corner of the sheet.
    assert outline["vertices"] == [[5.0, 2.5], [45.0, 2.5], [45.0, 27.5], [5.0, 27.5]]

    codes = _codes(result)
    assert "KOSDIC_MODEL_COORDINATES" not in codes
    note = codes["KOSDIC_SHEET_COORDINATES"]
    assert (note.severity, note.action) == ("warning", "assumed")
    assert note.details == {"reason": "scale", "views": 1, "view_scales": [0.5]}
    assert "not in the model" in note.message
    assert result.statistics["coordinates"] == "sheet"


def test_rotated_view_keeps_sheet_coordinates(tmp_path: Path) -> None:
    result = convert_kosdic_file_to_ir(_variant(tmp_path, _rotated()))
    assert result.document["header"]["metadata"]["kosdic"]["coordinates"] == "sheet"
    note = _codes(result)["KOSDIC_SHEET_COORDINATES"]
    assert note.severity == "info"
    assert note.details == {"reason": "placement", "views": 1, "view_scales": [1.0]}
    outline = _by_layer(result.document)["Wall"][0]
    flat = [value for vertex in outline["vertices"] for value in vertex]
    assert flat == pytest.approx([10.0, 5.0, 10.0, 85.0, -40.0, 85.0, -40.0, 5.0])


def test_several_views_keep_sheet_coordinates(tmp_path: Path) -> None:
    result = convert_kosdic_file_to_ir(_variant(tmp_path, _two_views()))
    assert _tuples(result.document) == []
    metadata = result.document["header"]["metadata"]["kosdic"]
    assert (metadata["coordinates"], metadata["views"]) == ("sheet", 2)
    assert metadata["view_scales"] == [1.0, 0.2]
    note = _codes(result)["KOSDIC_SHEET_COORDINATES"]
    assert note.severity == "warning"
    assert note.details == {"reason": "views", "views": 2, "view_scales": [1.0, 0.2]}
    # Both views show the model: every entity comes twice.
    assert result.statistics["converted_entity_counts"]["CIRCLE"] == 4
    outlines = [e for e in _by_layer(result.document)["Wall"] if e.get("closed")]
    assert outlines[0]["vertices"][0] == [10.0, 5.0]
    assert outlines[1]["vertices"][0] == pytest.approx([72.0, 41.0])
    assert outlines[1]["vertices"][2] == pytest.approx([88.0, 51.0])


def test_first_sheet_is_read_and_another_can_be_selected(tmp_path: Path) -> None:
    path = _variant(tmp_path, _two_sheets())
    first = convert_kosdic_file_to_ir(path)
    assert first.document["header"]["metadata"]["kosdic"]["sheet"]["name"] == "Main"
    note = _codes(first)["KOSDIC_OTHER_SHEETS_SKIPPED"]
    assert (note.severity, note.action) == ("warning", "skipped")
    assert note.details == {"sheets": 2, "sheet_id": 15, "sheet_ids": [15, 210]}
    assert first.statistics["sheets"] == 2

    second = convert_kosdic_file_to_ir(path, sheet_id=210)
    metadata = second.document["header"]["metadata"]["kosdic"]
    assert (metadata["sheet"]["id"], metadata["sheet"]["name"]) == (210, "Second")
    assert _codes(second)["KOSDIC_OTHER_SHEETS_SKIPPED"].details["sheet_id"] == 210

    with pytest.raises(ImporterError, match="no drawing sheet #999"):
        convert_kosdic_file_to_ir(path, sheet_id=999)


def test_file_without_a_sheet_is_read_in_model_coordinates(tmp_path: Path) -> None:
    result = convert_kosdic_file_to_ir(_variant(tmp_path, _no_sheet()))
    document = result.document
    validate_ir(document)
    assert _tuples(document) == []
    metadata = document["header"]["metadata"]["kosdic"]
    assert metadata == {
        "space": "model",
        "coordinates": "model",
        "sheets": 0,
        "views": 0,
        "version": "1.2",
    }
    # Symbols stay blocks, and nothing is cut at a view.
    inserts = [e for e in document["entities"] if e["kind"] == "INSERT"]
    assert [insert["insert"] for insert in inserts] == [[20.0, 25.0], [60.0, 25.0]]
    assert [insert["scale"] for insert in inserts] == [[1.0, 1.0], [2.0, 2.0]]
    assert list(document["tables"]["blocks"]) == [inserts[0]["block"]]
    assert inserts[1]["block"] == inserts[0]["block"]
    assert result.statistics["blocks"] == 1
    assert result.statistics["block_entities"] == 1
    assert result.statistics["converted_entity_counts"]["INSERT"] == 2
    lines = [e for e in _by_layer(document)["Wall"] if e["kind"] == "LINE"]
    assert [line["p2"] for line in lines] == [[120.0, 25.0], [110.0, 40.0]]

    codes = _codes(result)
    assert codes["KOSDIC_MISSING_SHEET"].severity == "warning"
    assert "KOSDIC_VIEW_CLIPPED" not in codes
    assert "KOSDIC_WIDE_STROKES_OUTLINED" not in codes
    # Without a sheet a wide stroke stays a line; its widths are provenance.
    dropped = codes["KOSDIC_STROKE_WIDTH_DROPPED"]
    assert (dropped.severity, dropped.details) == ("warning", {"count": 2})
    assert result.statistics["wide_strokes_as_lines"] == 2
    roads = _by_layer(document)["Road"]
    assert [road["kind"] for road in roads] == ["LWPOLYLINE", "LWPOLYLINE"]
    assert roads[1]["source"]["metadata"]["segment_widths"] == [[3.0, 0.0]]


def test_file_without_data_is_an_empty_document(tmp_path: Path) -> None:
    data = _plan()
    empty = data[: data.index(b"DATA;") + len(b"DATA;\n")] + END
    result = convert_kosdic_file_to_ir(_variant(tmp_path, empty))
    validate_ir(result.document)
    assert result.document["entities"] == []
    assert result.statistics["converted_entities"] == 0
    assert {"KOSDIC_EMPTY_DRAWING", "KOSDIC_MISSING_SHEET"} <= set(_codes(result))


# ---------------------------------------------------------------------------
# Notes of ezkosdic


def test_notes_of_the_reader_are_reported_once_per_kind(tmp_path: Path) -> None:
    data = _replace(_plan(), b"KOSDIC : 1.2", b"KOSDIC : 9.9")
    # The diagonal loses its end point: a reference to nothing.
    data = _replace(data, b"#160=CARTESIAN_POINT('',(80.,50.));\n", b"")
    path = _variant(tmp_path, data)

    with pytest.raises(ImporterError, match="undefined instance #160"):
        convert_kosdic_file_to_ir(path)

    result = convert_kosdic_file_to_ir(path, strict=False)
    codes = _codes(result)
    version = codes["KOSDIC_UNVERIFIED_VERSION"]
    assert (version.severity, version.action) == ("warning", "assumed")
    assert version.details == {"count": 1, "version": "9.9"}
    reference = codes["KOSDIC_UNRESOLVED_REFERENCE"]
    assert reference.details == {"count": 1}
    assert reference.message.startswith("1 reference points to an instance")
    assert result.document["source"]["version"] == "9.9"


def test_every_note_has_a_catalog_entry_and_a_sentence() -> None:
    for code, (name, severity, action, template) in adapter._NOTES.items():
        entry = DIAGNOSTIC_CODES[name]
        assert (entry.severity, entry.action) == (severity, action), name
        assert entry.adapter == "KOSDIC import"
        noun = adapter._NOUNS.get(code)
        assert ("{n}" in template) == (noun is not None), code
        for number in (1, 3):
            sentence = adapter._sentence(template, number, noun)
            assert "{" not in sentence and sentence.endswith("."), sentence
            if noun is not None:
                assert sentence.startswith(f"{number} {noun[number != 1]}")
    summary = {
        "KOSDIC_DEGENERATE_SKIPPED",
        "KOSDIC_EXPORT_SKIPPED",
        "KOSDIC_HIDDEN_ITEMS_SKIPPED",
        "KOSDIC_MODEL_COORDINATES",
        "KOSDIC_OTHER_SHEETS_SKIPPED",
        "KOSDIC_READER_NOTES",
        "KOSDIC_SHEET_COORDINATES",
        "KOSDIC_STROKE_WIDTH_DROPPED",
        "KOSDIC_VIEW_CLIPPED",
        "KOSDIC_WIDE_STROKES_OUTLINED",
    }
    named = {entry[0] for entry in adapter._NOTES.values()}
    assert named.isdisjoint(summary)
    assert named | summary == {
        code for code in DIAGNOSTIC_CODES if code.startswith("KOSDIC_")
    }


def test_notes_are_counted_by_kind_and_reason() -> None:
    def note(code: str, message: str = "") -> Any:
        return ezkosdic.Diagnostic(code, message, 1)

    diagnostics = adapter._diagnostics(
        [
            note("export-skipped", "Zero-length line"),
            note("export-skipped", "Zero-length line"),
            note("export-skipped", "Empty text literal"),
            note("export-skipped", "Multiline text needs explicit paragraph layout"),
            note("export-approximation", "Spline fill boundary sampled. Uniform x"),
            note("export-approximation", "Spline fill boundary sampled"),
            note("renamed-layer", "Layer 'a b' exported as 'a_b'"),
            note("a-note-of-a-later-version", "anything"),
            note("a-note-of-a-later-version", "anything else"),
        ],
        version=None,
    )
    found = {diagnostic.code: diagnostic for diagnostic in diagnostics}
    assert found["KOSDIC_DEGENERATE_SKIPPED"].details == {
        "count": 3,
        "reasons": {"Zero-length line": 2, "Empty text literal": 1},
    }
    assert found["KOSDIC_DEGENERATE_SKIPPED"].severity == "info"
    assert found["KOSDIC_EXPORT_SKIPPED"].severity == "warning"
    assert found["KOSDIC_EXPORT_SKIPPED"].details == {
        "count": 1,
        "reasons": {"Multiline text needs explicit paragraph layout": 1},
    }
    # An item approximated in two ways names both in one message.
    assert found["KOSDIC_EXPORT_APPROXIMATION"].details == {
        "count": 2,
        "reasons": {"Spline fill boundary sampled": 2, "Uniform x": 1},
    }
    # The names of layers are in the message of ezkosdic; they are not passed on.
    assert found["KOSDIC_RENAMED_LAYER"].details == {"count": 1}
    assert "a b" not in found["KOSDIC_RENAMED_LAYER"].message
    assert found["KOSDIC_READER_NOTES"].details == {
        "count": 2,
        "codes": {"a-note-of-a-later-version": 2},
    }
    assert "anything" not in json.dumps(
        [diagnostic.as_dict() for diagnostic in diagnostics]
    )


def test_reasons_are_bounded() -> None:
    many = adapter.Counter({f"reason {index:02d}": 40 - index for index in range(30)})
    many["x" * 200] = 100
    reasons = adapter._reasons(many)
    assert len(reasons) == adapter._MAX_REASONS
    assert "x" * 200 not in reasons
    assert list(reasons)[:2] == ["reason 00", "reason 01"]
    assert sum(reasons.values()) == sum(many.values())
    assert reasons["other"] == sum(many.values()) - sum(
        number for reason, number in reasons.items() if reason != "other"
    )


# ---------------------------------------------------------------------------
# Moving a sheet back to the coordinates of its model


def test_move_shifts_every_kind_of_entity() -> None:
    entities: list[dict[str, Any]] = [
        {"kind": "LINE", "p1": [1.0, 2.0], "p2": [3.0, 4.0]},
        {"kind": "LWPOLYLINE", "vertices": [[1.0, 2.0], [3.0, 4.0, 0.5]]},
        {"kind": "POINT", "position": [1.0, 2.0]},
        {"kind": "CIRCLE", "center": [1.0, 2.0], "radius": 9.0},
        {"kind": "ARC", "center": [1.0, 2.0], "radius": 9.0, "start_angle": 10.0},
        {"kind": "ELLIPSE", "center": [1.0, 2.0], "major_axis": [5.0, 0.0]},
        {"kind": "SPLINE", "control_points": [[1.0, 2.0], [3.0, 4.0]], "knots": [0.0]},
        {"kind": "TEXT", "insert": [1.0, 2.0], "height": 3.0, "rotation": 30.0},
        {
            "kind": "HATCH",
            "loops": [{"vertices": [[1.0, 2.0], [3.0, 4.0, -1.0]], "is_outer": True}],
            "pattern_lines": [
                {"angle": 45.0, "base": [1.0, 2.0], "offset": [0.0, 2.0]}
            ],
        },
        {
            "kind": "TEXT",
            "insert": [1.0, 2.0],
            "source": {"metadata": {"text_clip": [[[1.0, 2.0], [3.0, 4.0]]]}},
        },
    ]
    assert {entity["kind"] for entity in entities} == adapter._MOVABLE
    adapter._move(entities, -10.0, 5.0)
    assert entities == [
        {"kind": "LINE", "p1": [-9.0, 7.0], "p2": [-7.0, 9.0]},
        {"kind": "LWPOLYLINE", "vertices": [[-9.0, 7.0], [-7.0, 9.0, 0.5]]},
        {"kind": "POINT", "position": [-9.0, 7.0]},
        {"kind": "CIRCLE", "center": [-9.0, 7.0], "radius": 9.0},
        {"kind": "ARC", "center": [-9.0, 7.0], "radius": 9.0, "start_angle": 10.0},
        {"kind": "ELLIPSE", "center": [-9.0, 7.0], "major_axis": [5.0, 0.0]},
        {
            "kind": "SPLINE",
            "control_points": [[-9.0, 7.0], [-7.0, 9.0]],
            "knots": [0.0],
        },
        {"kind": "TEXT", "insert": [-9.0, 7.0], "height": 3.0, "rotation": 30.0},
        {
            "kind": "HATCH",
            "loops": [{"vertices": [[-9.0, 7.0], [-7.0, 9.0, -1.0]], "is_outer": True}],
            "pattern_lines": [
                {"angle": 45.0, "base": [-9.0, 7.0], "offset": [0.0, 2.0]}
            ],
        },
        {
            "kind": "TEXT",
            "insert": [-9.0, 7.0],
            "source": {"metadata": {"text_clip": [[[-9.0, 7.0], [-7.0, 9.0]]]}},
        },
    ]


@pytest.mark.parametrize(
    ("matrix", "expected"),
    [
        ((1.0, 0.0, 0.0, 1.0, 10.0, 5.0), (10.0, 5.0)),
        ((1.0, 0.0, 0.0, 1.0, 0.0, 0.0), (0.0, 0.0)),
        ((0.5, 0.0, 0.0, 0.5, 10.0, 5.0), None),
        ((0.0, 1.0, -1.0, 0.0, 10.0, 5.0), None),
        ((1.0, 0.0, 0.0, -1.0, 10.0, 5.0), None),
        ((1.0, 0.0, 0.0, 1.0, float("nan"), 5.0), None),
        (None, None),
    ],
)
def test_model_offset_needs_one_upright_view_at_scale_one(
    matrix: Any, expected: Any
) -> None:
    line = {"kind": "LINE", "p1": [0.0, 0.0], "p2": [1.0, 0.0]}
    assert adapter._model_offset([{"model_to_paper": matrix}], [line]) == expected


def test_model_offset_is_not_used_for_other_sheets() -> None:
    view = {"model_to_paper": (1.0, 0.0, 0.0, 1.0, 10.0, 5.0)}
    line = {"kind": "LINE", "p1": [0.0, 0.0], "p2": [1.0, 0.0]}
    assert adapter._model_offset([], [line]) is None
    assert adapter._model_offset([view, view], [line]) is None
    # An entity of a kind that the adapter does not move keeps the sheet as it is.
    insert = {"kind": "INSERT", "name": "B", "insert": [0.0, 0.0]}
    assert adapter._model_offset([view], [line, insert]) is None
    assert adapter._view_scale((0.0, 2.0, -2.0, 0.0, 1.0, 1.0)) == 2.0
    assert adapter._view_scale((2.0, 0.0, 0.0, 3.0, 0.0, 0.0)) is None
    assert adapter._view_scale(None) is None


# ---------------------------------------------------------------------------
# Files that are not read, the registry and the CLI


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "Failed to read KOSDIC file"),
        (b"MSCF" + b"\0" * 60, "Failed to read KOSDIC file"),
        (b"PK\x03\x04" + b"\0" * 60, "Failed to read KOSDIC file"),
    ],
)
def test_other_files_are_rejected(tmp_path: Path, data: bytes, message: str) -> None:
    with pytest.raises(ImporterError, match=message):
        convert_kosdic_file_to_ir(_variant(tmp_path, data, "other.kos"))


def test_other_step_schemas_and_cut_files_are_rejected(tmp_path: Path) -> None:
    other = _replace(
        _plan(), b"FILE_SCHEMA(('KOSDIC'));", b"FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));"
    )
    with pytest.raises(ImporterError, match="FILE_SCHEMA must identify KOSDIC"):
        convert_kosdic_file_to_ir(_variant(tmp_path, other))
    with pytest.raises(ImporterError, match="Failed to read KOSDIC file"):
        convert_kosdic_file_to_ir(_variant(tmp_path, _plan()[:3000], "cut.stp"))
    with pytest.raises(ImporterError, match="Failed to read KOSDIC file"):
        convert_kosdic_file_to_ir(tmp_path / "missing.kos")


def test_read_limit_is_named(tmp_path: Path) -> None:
    points = b"".join(
        b"#%d=CARTESIAN_POINT('',(0.,0.));\n" % number
        for number in range(1000, 1000 + ezkosdic._core.MAX_ENTITIES)
    )
    path = _variant(tmp_path, _append(_plan(), points), "large.stp")
    with pytest.raises(ImporterError, match="exceeds a read limit: limit exceeded"):
        convert_kosdic_file_to_ir(path)


def test_encoding_is_utf8_or_cp949() -> None:
    with pytest.raises(ImporterError, match="UTF-8 or CP949"):
        adapter.convert_kosdic_file_to_ir(
            PLAN_KOS, options=ImportOptions(encoding="cp932")
        )
    result = adapter.convert_kosdic_file_to_ir(
        PLAN_KOS, options=ImportOptions(encoding="cp949")
    )
    assert _by_layer(result.document)["Label"][0]["text"] == TITLE


def test_missing_dependency_names_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "ezkosdic", None)
    with pytest.raises(MissingOptionalDependencyError, match=r"cad2d-ir\[kosdic\]"):
        convert_kosdic_file_to_ir(PLAN_KOS)


def test_registry_reads_the_cabinet_by_suffix_and_the_plain_form_by_name() -> None:
    assert detect_source_format(PLAN_KOS) == "kosdic"
    assert convert_file_to_ir(PLAN_KOS).statistics["source_format"] == "kosdic"
    # .stp is also the suffix of STEP files of other schemas.
    with pytest.raises(UnsupportedSourceFormatError):
        detect_source_format(PLAN_STP)
    explicit = convert_file_to_ir(PLAN_STP, source_format="kosdic")
    assert explicit.document["source"]["format"] == "kosdic"


def test_cli_imports_both_forms(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    output = tmp_path / "plan.json"
    assert main(["import", str(PLAN_KOS), "-o", str(output)]) == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["source"]["format"] == "kosdic"
    assert len(document["entities"]) == 10

    plain = tmp_path / "plain.json"
    assert main(["import", str(PLAN_STP), "--format", "kosdic", "-o", str(plain)]) == 0
    assert json.loads(plain.read_text(encoding="utf-8"))["source"]["name"] == "plan.stp"
    capsys.readouterr()
