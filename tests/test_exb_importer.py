"""EXB (CAXA CAD / 电子图板) import.

The fixtures in ``tests/data/exb`` are ``ezexb``'s original synthetic compound
documents (see the README there): six stored geometry kinds, a layer, a line
type, a text style, one space and a block with an INSERT. They are not
CAD-authored, so the mapping of the CAXA-specific records (dimensions, hatches,
NURBS, attributes) is covered by the opt-in real-file gate at the end.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
import struct
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from cad2d_ir import (
    convert_exb_file_to_ir,
    convert_file_to_ir,
    convert_ir_to_dxf_text,
    detect_source_format,
)
from cad2d_ir.cli import main
from cad2d_ir.importers import ImporterError, ImportOptions
from cad2d_ir.importers.exb import (
    DEFAULT_PARSE_BUDGETS,
    DIMENSION_KINDS,
    TEXT_ALIGNMENTS,
    VERIFIED_TEXT_ALIGNMENTS,
    VIEWPORT_TYPE_ID,
    _arc_angles,
    _clip_line,
    _colorref_hex,
    _ConversionContext,
    _presentation_shape,
    _record_common,
    _sample_circular,
    _sample_ellipse,
    attribute_text,
    normalize_text,
)
from cad2d_ir.schema import validate_ir

ezexb = pytest.importorskip("ezexb")

FIXTURES = Path(__file__).parent / "data" / "exb"
FIXTURE_SHA256 = {
    "document-10.exb": "edffed56b4da2e1f28e5d2bf14fef1b67ec4f2ed33c26d728bd2ad0cd8806769",
    "document-18.exb": "8088035578bec1ff680b56d1b6bc446b4d2f40c818db30f7a4445975ef98c81c",
    "document-partial.exb": (
        "a79110f971950a047863e90a4923a812b019a752318b6c695888875cda8d2338"
    ),
    "remaining-10.exb": (
        "781a62e9b7330da3d002956a9a8af34ad02feb4aecc3d473720697d524873696"
    ),
    "remaining-18.exb": (
        "dcb133beb5d55b060428a8bde99e1be35350b051a051146a72a9f888c20dc6d8"
    ),
    "display-16.exb": "758f9628e93a397183f296d27ea3339dbc0b80ae59c95cc4e35b697a8fe7b33d",
    "display-18.exb": "a74dbc769e0ae7179ab1964421cf83c96e44d820fc49ddccf9fba4b47da09a8b",
    "polyline3d-16.exb": (
        "dc32aef658421aa8f59b0f2077f07f5f8f6fb8d5a37532d4f93d24a2dff2ffd9"
    ),
    "polyline3d-18.exb": (
        "64e4943d9e36b039f91f174e93498a050bd1cb89cfeeab5599cae2cefbdbab2d"
    ),
}
# Records only a later ezexb than 0.3.3 returns: cached display records of
# undecoded classes, block arrowheads, irregular stored bases, construction lines.
needs_cached_display = pytest.mark.skipif(
    not hasattr(importlib.import_module("ezexb.complex"), "CachedDisplay"),
    reason="needs an ezexb that returns cached display records (after 0.3.3)",
)
# 3D polylines, and records stored with object schema 100 and no property
# groups, which an ezexb before 0.3.5 stops at.
needs_polyline_3d = pytest.mark.skipif(
    not hasattr(importlib.import_module("ezexb.document"), "Polyline3D"),
    reason="needs an ezexb that decodes 3D polylines (0.3.5 or later)",
)
CFB_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")


def _codes(result) -> dict[str, int]:
    counts: dict[str, int] = {}
    for diagnostic in result.diagnostics:
        counts[diagnostic.code] = counts.get(diagnostic.code, 0) + 1
    return counts


def _geometry(entity: dict) -> dict:
    return {
        key: value
        for key, value in entity.items()
        if key not in {"id", "source", "metadata"}
    }


@pytest.mark.parametrize(("name", "expected_sha256"), sorted(FIXTURE_SHA256.items()))
def test_exb_fixtures_are_byte_stable(name: str, expected_sha256: str) -> None:
    assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == expected_sha256


def test_exb_suffix_is_detected() -> None:
    assert detect_source_format("drawing.EXB") == "exb"
    assert detect_source_format(Path("图纸.exb")) == "exb"


def test_document_maps_entities_tables_block_and_provenance() -> None:
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    document = result.document
    validate_ir(document)

    assert document["source"] == {
        "format": "exb",
        "version": "10.0.0.0000",
        "name": "document-10.exb",
        "sha256": FIXTURE_SHA256["document-10.exb"],
        "metadata": {
            "exb": {
                "parser": "ezexb",
                "parser_version": ezexb.__version__,
                "profile": "exb-stored-planar-v1",
                "complete": True,
                "decoded_entity_count": 6,
                "unsupported_entity_count": 0,
                "top_level_record_count": 8,
                "unsupported_types": {},
            }
        },
    }
    header = document["header"]
    assert header["units"] == "mm"
    assert header["angle_unit"] == "deg"
    exb = header["metadata"]["exb"]
    assert exb["product_build"] == "10.0.0.0000"
    assert exb["units_assumed"] is True
    assert exb["spaces"] == [
        {"id": -7, "name": "Sheet A", "scale": 1.0, "block_id": -5, "entities": 5}
    ]
    assert exb["main_space_id"] == -7
    assert exb["paper_scale"] == 1.0
    assert exb["paper"] is None  # the synthetic drawing has no *FRAME block

    layer = document["tables"]["layers"]["Test layer"]
    assert layer["color"] == "#563412"  # stored 0x123456 read as COLORREF (BGR)
    assert layer["lineweight_mm"] == 0.35  # width flag 2 selects the stored float
    assert layer["linetype"] == "Continuous"
    assert layer["visible"] is True and layer["plot"] is True
    assert document["tables"]["linetypes"]["Continuous"]["pattern_mm"] == []
    style = document["tables"]["text_styles"]["Original style"]
    assert style["font"] == "sans-serif"
    assert style["metadata"]["exb"]["line_spacing_factor"] == 1.5

    kinds = [entity["kind"] for entity in document["entities"]]
    assert kinds == ["LINE", "ARC", "LWPOLYLINE", "TEXT", "INSERT"]
    line, arc, polyline, text, insert = document["entities"]
    assert line["p1"] == [1.0, 2.0] and line["p2"] == [4.0, 6.0]
    assert line["layer"] == "Test layer"
    assert line["linetype_scale"] == 1.25
    assert "color" not in line  # ByLayer colour is left to the layer
    assert arc["center"] == [0.0, 0.0] and arc["radius"] == 3.0
    assert (arc["start_angle"], arc["end_angle"], arc["ccw"]) == (270.0, 0.0, True)
    assert polyline["vertices"] == [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]]
    assert polyline["closed"] is True
    assert text["text"] == "Original 日本語"
    assert text["insert"] == [7.0, 8.0] and text["height"] == 3.5
    assert (text["halign"], text["valign"]) == ("left", "top")
    assert text["style"] == "Original style"
    assert insert["block"] == "Reusable part" and insert["insert"] == [20.0, 30.0]
    assert "scale" not in insert
    block = document["tables"]["blocks"]["Reusable part"]
    assert [entity["kind"] for entity in block["entities"]] == ["CIRCLE"]
    assert block["metadata"]["exb"]["id"] == -60

    assert line["source"]["format"] == "exb"
    assert line["source"]["kind"] == "Line"
    assert line["source"]["metadata"]["block_id"] == -5
    assert line["source"]["metadata"]["stream_path"].startswith("/*BlockStg/")
    assert len(line["source"]["metadata"]["type_id"]) == 36
    assert line["metadata"]["exb"]["color_source"] == "by_layer"
    assert text["metadata"]["exb"]["alignment_raw"] == 0
    assert text["metadata"]["exb"]["contents_raw"] == "Original 日本語"

    assert result.statistics["source_format"] == "exb"
    assert result.statistics["source_entities"] == 6
    assert result.statistics["converted_entities"] == 5
    assert result.statistics["converted_block_entities"] == 1
    assert result.statistics["converted_entity_counts"] == {
        "ARC": 1,
        "CIRCLE": 1,
        "INSERT": 1,
        "LINE": 1,
        "LWPOLYLINE": 1,
        "TEXT": 1,
    }
    assert result.statistics["read_complete"] is True
    assert result.statistics["layouts"] == 0
    # alignment 0 (top-left) is verified, so nothing is reported as assumed
    assert _codes(result) == {"EXB_UNITS_ASSUMED_MM": 1}

    exported = convert_ir_to_dxf_text(document, target_version="AC1024")
    assert "Original 日本語" in exported.dxf_text
    assert "Reusable part" in exported.dxf_text


def test_build_18_layout_converts_like_build_10() -> None:
    old = convert_exb_file_to_ir(FIXTURES / "document-10.exb").document
    new = convert_exb_file_to_ir(FIXTURES / "document-18.exb").document
    assert new["source"]["version"] == "18.0.0.18159"
    assert [_geometry(e) for e in new["entities"]] == [
        _geometry(e) for e in old["entities"]
    ]
    assert new["tables"]["layers"] == old["tables"]["layers"]


def test_partial_document_reports_unsupported_records() -> None:
    result = convert_exb_file_to_ir(FIXTURES / "document-partial.exb")
    validate_ir(result.document)
    assert result.document["source"]["metadata"]["exb"]["complete"] is False
    assert result.document["source"]["metadata"]["exb"]["unsupported_types"] == {
        "11111111-1111-1111-1111-111111111111": 1
    }
    assert result.statistics["source_unsupported_entities"] == 1
    assert result.statistics["skipped_entity_counts"] == {
        "unsupported:11111111-1111-1111-1111-111111111111": 1
    }
    assert result.statistics["converted_entities"] == 5
    codes = _codes(result)
    assert codes["EXB_PARTIAL_READ"] == 1
    assert codes["EXB_UNSUPPORTED_ENTITY"] == 1
    partial = next(d for d in result.diagnostics if d.code == "EXB_PARTIAL_READ")
    assert partial.severity == "warning"
    assert partial.details["unsupported_entity_count"] == 1
    unsupported = next(
        d for d in result.diagnostics if d.code == "EXB_UNSUPPORTED_ENTITY"
    )
    assert unsupported.action == "skipped"
    assert unsupported.details == {
        "type_id": "11111111-1111-1111-1111-111111111111",
        "count": 1,
    }
    # The same decoded entities come out of the partial file
    assert [e["kind"] for e in result.document["entities"]] == [
        "LINE",
        "ARC",
        "LWPOLYLINE",
        "TEXT",
        "INSERT",
    ]


def test_entity_provenance_can_be_dropped() -> None:
    result = convert_exb_file_to_ir(
        FIXTURES / "document-10.exb", entity_provenance=False
    )
    assert result.statistics["converted_entities"] == 5
    from cad2d_ir.importers.exb import convert_exb_file_to_ir as import_exb

    same = import_exb(
        FIXTURES / "document-10.exb", options=ImportOptions(entity_provenance=False)
    )
    assert same.document["entities"] == result.document["entities"]
    for entity in result.document["entities"]:
        assert "source" not in entity
        assert "metadata" not in entity
    validate_ir(result.document)


def test_registry_and_cli_import_exb(tmp_path: Path) -> None:
    auto = convert_file_to_ir(FIXTURES / "document-10.exb")
    assert auto.document["source"]["format"] == "exb"
    explicit = convert_file_to_ir(FIXTURES / "document-10.exb", source_format="exb")
    assert explicit.statistics == auto.statistics

    output = tmp_path / "drawing.json"
    assert main(["import", str(FIXTURES / "document-10.exb"), "-o", str(output)]) == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["source"]["format"] == "exb"
    assert len(document["entities"]) == 5


def test_text_escapes_are_normalized() -> None:
    assert normalize_text("%c20\\D\\H1x;+0.0065^-0.0065|b;") == "⌀20\\S+0.0065^-0.0065;"
    assert normalize_text("10\\D\\H0.707107x;-0.013^-0.028|b;") == "10\\S-0.013^-0.028;"
    assert normalize_text("500\\V\\H0.707107x;H9^f9|a;") == "500\\SH9^f9;"
    # Either tolerance ends with |a;, |b; or |c;; CAXA stacks all of them.
    assert normalize_text("⌀40\\D\\H0.707107x;+0.075^+0.050|c;") == "⌀40\\S+0.075^+0.050;"
    counts: Counter[str] = Counter()
    assert normalize_text("60\\D\\H0.707107x;+0.021^0|a;", counts) == "60\\S+0.021^0;"
    assert normalize_text("50\\V\\H0.707107x;H7^m6|b;", counts) == "50\\SH7^m6;"
    assert (counts["text_deviation_stacked"], counts["text_fit_stacked"]) == (1, 1)
    # A superscript, subscript or stack has the height of its characters behind
    # \S; the DXF stack has none there.
    assert normalize_text("mm\\S\\H0.7x;2^;", counts) == "mm\\S2^;"
    assert normalize_text("D\\S\\H0.7x;^-0.1; x\\S\\H0.7x;+0.2^-0.1;", counts) == (
        "D\\S^-0.1; x\\S+0.2^-0.1;"
    )
    assert counts["text_stack_normalized"] == 3
    assert normalize_text("M16%x1 60%d %c114%p0.017") == "M16×1 60° ⌀114±0.017"
    assert normalize_text("型部\\R\\H0.707x;0^0^7^^0.2^^^^;尺寸公差") == "型部尺寸公差"
    # DXF-compatible escapes pass through untouched
    assert normalize_text("借用\\P件登记 {\\H2x;梯}") == "借用\\P件登记 {\\H2x;梯}"


def test_attribute_text_loses_its_codes() -> None:
    # CAXA stores the contents of an attribute with the codes of its text and
    # the value with its own two-code form; the attribute shows "d4" at 0.667.
    assert attribute_text(
        "{\\W0.667^0.667;d4}", "\\W0.667;\\W^0.667;d4", 0.667, 3.5
    ) == ("d4", 0.667)
    # The code wins over the factor of the style, and 1 is left out.
    assert attribute_text("{\\W1^1;A-100}", "A-100", 0.667, 3.5) == ("A-100", None)
    assert attribute_text("A-100", "A-100", 0.667, 3.5) == ("A-100", 0.667)
    assert attribute_text("A-100", "", None, 3.5) == ("A-100", None)
    # Lines stay lines; a stack becomes its plain form; the value stands in
    # when the contents have no text.
    assert attribute_text("件\\P登记", "件\\P登记", None, 3.5) == ("件\n登记", None)
    assert attribute_text("M\\S+0.1^-0.2;", "", None, 3.5) == ("M+0.1/-0.2", None)
    assert attribute_text(" ", "{\\W0.8^0.8;B}", None, 3.5) == ("B", 0.8)


def test_arc_angles_follow_the_basis_handedness() -> None:
    right = _arc_angles(
        (0, 0, 0), (3, 0, 0), (0, 3, 0), (1, 0, 0), (0, 1, 0), math.pi / 2
    )
    assert right == (0.0, 90.0)
    # A left-handed basis runs clockwise in world coordinates: swap the endpoints
    left = _arc_angles(
        (0, 0, 0), (3, 0, 0), (0, -3, 0), (1, 0, 0), (0, -1, 0), math.pi / 2
    )
    assert left == (270.0, 0.0)
    negative = _arc_angles(
        (0, 0, 0), (3, 0, 0), (0, -3, 0), (1, 0, 0), (0, 1, 0), -math.pi / 2
    )
    assert negative == (270.0, 0.0)


def test_colorref_reads_the_low_24_bits_as_bgr() -> None:
    assert _colorref_hex(0x0000FF) == "#FF0000"  # 中心线层 red
    assert _colorref_hex(0x00FF00) == "#00FF00"  # 尺寸线层 green
    assert _colorref_hex(0xFFFF00) == "#00FFFF"  # 剖面线层 cyan
    assert _colorref_hex(0x20FFFFFF) == "#FFFFFF"  # the high byte is a flag


def test_tables_of_codes_are_complete() -> None:
    assert sorted(TEXT_ALIGNMENTS) == list(range(12))
    # the 3×3 grid, then the three alignments on the baseline
    assert [TEXT_ALIGNMENTS[code] for code in range(9)] == [
        (column, row)
        for row in ("top", "middle", "bottom")
        for column in ("left", "center", "right")
    ]
    assert [TEXT_ALIGNMENTS[code] for code in (9, 10, 11)] == [
        ("left", "baseline"),
        ("center", "baseline"),
        ("right", "baseline"),
    ]
    assert VERIFIED_TEXT_ALIGNMENTS == frozenset(range(12))
    assert set(DIMENSION_KINDS.values()) == {
        "LINEAR",
        "DIAMETER",
        "RADIAL",
        "GENERIC",
        "ANGULAR",
    }
    budgets = ezexb.ParseOptions(**DEFAULT_PARSE_BUDGETS)
    defaults = ezexb.ParseOptions()
    assert budgets.max_records > defaults.max_records
    assert budgets.max_total_decoded_bytes > defaults.max_total_decoded_bytes


def test_non_exb_inputs_raise_importer_errors(tmp_path: Path, monkeypatch) -> None:
    # the legacy signature with a container version ezexb does not read
    legacy = tmp_path / "old.exb"
    legacy.write_bytes(b"\x10CaxaEbForWindows" + bytes(200))
    with pytest.raises(ImporterError, match="Unsupported legacy EXB container version"):
        convert_exb_file_to_ir(legacy)

    text = tmp_path / "text.exb"
    text.write_bytes(b"0\nSECTION\n" * 20)
    with pytest.raises(ImporterError, match="Not an EXB file"):
        convert_exb_file_to_ir(text)

    broken = tmp_path / "broken.exb"
    broken.write_bytes(CFB_MAGIC + bytes(600))
    with pytest.raises(ImporterError, match="Failed to read EXB file"):
        convert_exb_file_to_ir(broken)

    def unsupported(*args, **kwargs):
        raise ezexb.UnsupportedFeatureError(
            "stored-entity reader for this product build is not implemented"
        )

    class _Value:
        value = "12.70.0.5534 (x86)"

    class _FileInfo:
        product_build = _Value()

    class _Metadata:
        file_info = _FileInfo()

    monkeypatch.setattr(ezexb, "read", unsupported)
    monkeypatch.setattr(ezexb, "metadata", lambda *args, **kwargs: _Metadata())
    with pytest.raises(ImporterError) as excinfo:
        convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    assert "Unsupported EXB product build '12.70.0.5534 (x86)'" in str(excinfo.value)
    assert "10.0.0.0000" in str(excinfo.value)


# ---------------------------------------------------------------------------
# Legacy drawings (signature CaxaEbForWindows), on synthetic streams

_BY_LAYER, _BY_BLOCK = 0xFB, 0xFC
_LEGACY_TRAILER = bytes.fromhex("00000000ffff00000000")


def _counted(value: bytes) -> bytes:
    return bytes([len(value)]) + value


def _legacy_prelude(version: int) -> bytes:
    out = b"\x10CaxaEbForWindows" + struct.pack("<3I", version, 1, 0) + _counted(b"p")
    out += struct.pack("<5I", 3, 0, 50, 2, 256) + bytes(4)
    layers = [(b"0", b"", 47, 0), (b"1", "中心线层".encode("gbk"), 8, 3)]
    out += struct.pack("<I", len(layers))
    for key, description, color, line_style in layers:
        out += _counted(key) + _counted(description) + bytes([1, color, line_style])
        out += bytes([0, 1, 1]) if version >= 1070 else bytes([1])
    # no stored line style, sixteen custom colours, 64 flags
    out += bytes([2]) + struct.pack("<I", 24)
    out += bytes([0]) + struct.pack("<16I", *([0x00FFFFFF] * 16)) + bytes([1]) * 64
    if version >= 1060:
        out += struct.pack("<3I", 1, 10000, 10000)
        out += (
            _counted(b"Standard") + _counted(b"Arial") + _counted("宋体".encode("gbk"))
        )
        out += struct.pack("<7d", 3.5, 0.0, 0.1, 0.4, 0.667, 0.667, 0.0)
    return out


def _legacy_header(
    kind: int, layer: int, color: int, style: int, tags: int = 0
) -> bytes:
    return bytes([kind, kind, layer, color, style, 0, 0xFF, 0xFF]) + struct.pack(
        "<I", tags
    )


def _legacy_line(
    ends: tuple[float, float, float, float],
    layer: int = 0,
    color: int = _BY_LAYER,
    style: int = _BY_LAYER,
) -> bytes:
    return _legacy_header(0x02, layer, color, style) + struct.pack("<4d", *ends)


def _legacy_text(contents: bytes, area_width: float, flags: int) -> bytes:
    """Centred in an area of ``area_width`` × 10 whose top-left corner is (10, 20)."""
    out = _legacy_header(0x06, 0, _BY_LAYER, _BY_LAYER, tags=1)
    out += bytes([0x29, 0x29]) + struct.pack("<d", area_width)
    out += struct.pack("<5d", 10.0, 20.0, 10.0 + area_width, 10.0, 3.5) + _counted(
        contents
    )
    return out + struct.pack("<IdIBB", 10000, math.pi / 2, 0, 5, flags)


def _write_legacy(tmp_path: Path, version: int, count: int, records: bytes) -> Path:
    path = tmp_path / f"legacy-{version}.exb"
    path.write_bytes(
        _legacy_prelude(version) + struct.pack("<I", count) + records + _LEGACY_TRAILER
    )
    return path


def test_legacy_drawing_is_imported_with_its_styles(tmp_path: Path) -> None:
    records = _legacy_line((1.0, 2.0, 4.0, 6.0), layer=1)
    # a circle with its own colour (yellow) and the thick line style
    records += _legacy_header(0x03, 0, 9, 0)
    records += struct.pack("<8d", 10.0, 10.0, 11.0, 10.0, 10.0, 11.0, math.tau, 5.0)
    records += _legacy_text(b"ABC", 40.0, 0x00)
    records += _legacy_text("压缩文字压缩文字".encode("gbk"), 8.0, 0x20)
    records += _legacy_header(0x01, 0, _BY_LAYER, _BY_LAYER) + struct.pack(
        "<2d", 7.0, 8.0
    )
    # a block with its own colour and the centre line style; its member is ByBlock
    records += _legacy_header(0x08, 0, 28, 3) + struct.pack("<I", 1)
    records += _legacy_line((0.0, 0.0, 1.0, 0.0), color=_BY_BLOCK, style=_BY_BLOCK)
    path = _write_legacy(tmp_path, 1070, 6, records)

    result = convert_exb_file_to_ir(path)
    document = result.document
    validate_ir(document)
    assert document["source"]["version"] == "CaxaEbForWindows 1070"
    exb = document["header"]["metadata"]["exb"]
    assert exb["profile"] == "exb-legacy-planar-v1"
    assert exb["paper"] is None and exb["paper_scale"] == 1.0
    assert "layouts" not in document and "blocks" not in document["tables"]

    layers = document["tables"]["layers"]
    assert list(layers) == ["0", "中心线层"]
    assert (layers["0"]["color"], layers["0"]["linetype"]) == (
        "#FFFFFF",
        "LEGACY_THICK",
    )
    assert layers["0"]["lineweight_mm"] == 0.5
    centre = layers["中心线层"]
    assert (centre["color"], centre["linetype"], centre["lineweight_mm"]) == (
        "#FF0000",
        "LEGACY_CENTER",
        0.25,
    )
    linetypes = document["tables"]["linetypes"]
    assert linetypes["LEGACY_CENTER"]["pattern_mm"] == [12.0, 2.0, 2.0, 2.0]
    assert linetypes["LEGACY_THICK"]["pattern_mm"] == []
    assert document["tables"]["text_styles"]["Standard"]["font"] == "宋体"

    line, circle, text, fitted, point, member = document["entities"]
    assert [entity["kind"] for entity in document["entities"]] == [
        "LINE",
        "CIRCLE",
        "TEXT",
        "TEXT",
        "POINT",
        "LINE",
    ]
    assert (line["layer"], line["p1"], line["p2"]) == (
        "中心线层",
        [1.0, 2.0],
        [4.0, 6.0],
    )
    assert not {"color", "linetype", "lineweight_mm"} & set(line)  # left to the layer
    assert (circle["color"], circle["linetype"], circle["lineweight_mm"]) == (
        "#FFFF00",
        "LEGACY_THICK",
        0.5,
    )
    # the alignment point of the area, the rotation and the style's width factor
    assert (text["insert"], text["halign"], text["valign"]) == (
        [30.0, 15.0],
        "center",
        "middle",
    )
    assert (text["height"], text["style"], text["width_factor"]) == (
        3.5,
        "Standard",
        0.667,
    )
    assert text["rotation"] == pytest.approx(90.0)
    # a fit-to-box text is compressed to its 8 mm area: 8 / (8 chars × 3.5 mm)
    assert fitted["insert"] == [14.0, 15.0]
    assert fitted["width_factor"] == pytest.approx(8.0 / 28.0, abs=1e-6)
    assert point["position"] == [7.0, 8.0]
    # the member takes the colour, linetype and width of the block it was in
    assert (member["color"], member["linetype"], member["lineweight_mm"]) == (
        "#0000FF",
        "LEGACY_CENTER",
        0.25,
    )
    assert member["metadata"]["exb"]["color_source"] == "by_block"
    assert line["source"]["metadata"]["type_id"] == "legacy:line"

    codes = _codes(result)
    assert codes["EXB_LEGACY_FORMAT"] == 1 and codes["EXB_TEXT_FIT_WIDTH_FACTOR"] == 1
    assert "EXB_PARTIAL_READ" not in codes and "EXB_UNSUPPORTED_ENTITY" not in codes
    legacy = next(d for d in result.diagnostics if d.code == "EXB_LEGACY_FORMAT")
    assert (legacy.severity, legacy.details["container_version"]) == ("info", "1070")
    assert legacy.details["notes"] == [] and legacy.details["read_diagnostics"] == {}
    assert result.statistics["read_complete"] is True
    assert result.statistics["converted_entity_counts"] == {
        "CIRCLE": 1,
        "LINE": 2,
        "POINT": 1,
        "TEXT": 2,
    }
    # the registry and the DXF export take it like any other EXB
    assert convert_file_to_ir(path).document["entities"][0]["kind"] == "LINE"
    exported = convert_ir_to_dxf_text(document, target_version="AC1024")
    assert "LEGACY_CENTER" in exported.dxf_text and "中心线层" in exported.dxf_text


def test_legacy_undecoded_fields_are_notes_and_lost_content_is_a_warning(
    tmp_path: Path,
) -> None:
    # A dimension group in the plain header form keeps its members; the fields
    # behind them are not decoded, which is a note and not a partial read.
    dimension = bytes([0x05, 0, _BY_LAYER, _BY_LAYER, 0, 0xFF, 0xFF]) + struct.pack(
        "<2I", 0, 1
    )
    dimension += _legacy_line((0.0, 0.0, 10.0, 0.0)) + bytes([0xAA]) * 9
    records = (
        _legacy_line((5.0, 5.0, 6.0, 6.0))
        + dimension
        + _legacy_line((1.0, 1.0, 2.0, 2.0))
    )
    result = convert_exb_file_to_ir(_write_legacy(tmp_path, 1070, 3, records))
    codes = _codes(result)
    assert len(result.document["entities"]) == 3
    assert "EXB_PARTIAL_READ" not in codes
    legacy = next(d for d in result.diagnostics if d.code == "EXB_LEGACY_FORMAT")
    assert legacy.details["read_diagnostics"] == {"legacy_record_tail_skipped": 1}
    assert (
        len(legacy.details["notes"]) == 1 and "dimension" in legacy.details["notes"][0]
    )
    assert result.statistics["read_complete"] is False

    # Bytes that are not a readable record are lost content.
    records = _legacy_line((0.0, 0.0, 1.0, 0.0)) + bytes([0xEE]) * 6
    records += _legacy_line((1.0, 0.0, 2.0, 0.0))
    result = convert_exb_file_to_ir(_write_legacy(tmp_path, 1060, 2, records))
    partial = next(d for d in result.diagnostics if d.code == "EXB_PARTIAL_READ")
    assert partial.severity == "warning" and "6 bytes" in partial.message
    assert partial.details["read_diagnostics"] == {"legacy_records_skipped": 1}
    assert len(result.document["entities"]) == 2

    # A spline is its stored sample polyline, also in the oldest layout; the
    # definition behind the points is a note.
    spline = _legacy_header(0x10, 0, _BY_LAYER, _BY_LAYER) + struct.pack("<I", 2)
    spline += struct.pack("<6d", 0.0, 0.0, 1.0, 1.0, 2.0, 0.0) + bytes([0xAA]) * 12
    records = (
        _legacy_line((0.0, 0.0, 1.0, 0.0)) + spline + _legacy_line((1.0, 0.0, 2.0, 0.0))
    )
    result = convert_exb_file_to_ir(_write_legacy(tmp_path, 1050, 3, records))
    codes = _codes(result)
    assert "EXB_PARTIAL_READ" not in codes and "EXB_UNSUPPORTED_ENTITY" not in codes
    assert [entity["kind"] for entity in result.document["entities"]] == [
        "LINE",
        "LWPOLYLINE",
        "LINE",
    ]
    assert result.document["entities"][1]["vertices"] == [
        [0.0, 0.0],
        [1.0, 1.0],
        [2.0, 0.0],
    ]
    legacy = next(d for d in result.diagnostics if d.code == "EXB_LEGACY_FORMAT")
    assert set(legacy.details["read_diagnostics"]) == {
        "legacy_record_tail_skipped",
        "legacy_curve_approximated",
    }


def test_legacy_drawing_needs_a_reader_that_knows_the_format(
    tmp_path: Path, monkeypatch
) -> None:
    path = _write_legacy(tmp_path, 1070, 1, _legacy_line((0.0, 0.0, 1.0, 0.0)))
    capabilities = dict(ezexb.capabilities())
    del capabilities["legacy_profile"]
    monkeypatch.setattr(ezexb, "capabilities", lambda: capabilities)
    with pytest.raises(ImporterError, match=r"need ezexb 0\.3\.3 or later"):
        convert_exb_file_to_ir(path)


# ---------------------------------------------------------------------------
# Real-file validation gate (opt-in): CAD2D_IR_EXB_FIXTURES points at a directory
# of CAXA-authored EXB drawings (the CAXA CAD samples, for example).

_FIXTURES = os.environ.get("CAD2D_IR_EXB_FIXTURES")
needs_fixtures = pytest.mark.skipif(
    not _FIXTURES or not Path(_FIXTURES).is_dir(),
    reason="set CAD2D_IR_EXB_FIXTURES to a directory of CAXA EXB drawings",
)


@needs_fixtures
def test_real_drawings_convert_validate_and_export() -> None:
    paths = sorted(Path(_FIXTURES or "").rglob("*.exb"))
    assert paths, "no .exb files under CAD2D_IR_EXB_FIXTURES"
    converted = 0
    unsupported_builds = 0
    dimensions_with_blocks = 0
    for path in paths:
        try:
            result = convert_exb_file_to_ir(path)
        except ImporterError as exc:
            assert "Unsupported EXB product build" in str(exc), (path, exc)
            unsupported_builds += 1
            continue
        document = result.document
        validate_ir(document)
        assert document["source"]["format"] == "exb"
        assert (
            result.statistics["converted_entities"]
            + result.statistics["converted_layout_entities"]
            >= 0
        )
        for entity in document["entities"]:
            if entity["kind"] == "DIMENSION" and "block" in entity["definition"]:
                assert entity["definition"]["block"] in document["tables"]["blocks"]
                dimensions_with_blocks += 1
        convert_ir_to_dxf_text(document, target_version="AC1024")
        converted += 1
    assert converted > 0
    print(
        f"converted {converted} EXB files, {unsupported_builds} unsupported builds, "
        f"{dimensions_with_blocks} dimensions with cached presentation"
    )


def test_unverified_product_build_is_an_info_not_a_partial_read(monkeypatch) -> None:
    """ezexb 0.3 reads builds outside its verified set with the major's rules and flags them;
    that must not look like a partial read unless records were actually skipped."""
    import dataclasses

    real_read = ezexb.read
    template = real_read(
        str(FIXTURES / "document-partial.exb"), strict=False
    ).report.diagnostics[0]

    def read_unverified(path, *args, **kwargs):
        document = real_read(path, *args, **kwargs)
        note = dataclasses.replace(
            template,
            code="unverified_product_build",
            message="Product build 12.5.0.5302 was not verified against a native sample.",
        )
        report = dataclasses.replace(
            document.report,
            complete=False,
            diagnostics=[*document.report.diagnostics, note],
        )
        return dataclasses.replace(document, report=report)

    monkeypatch.setattr(ezexb, "read", read_unverified)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    codes = _codes(result)
    assert codes["EXB_PRODUCT_BUILD_UNVERIFIED"] == 1
    assert "EXB_PARTIAL_READ" not in codes
    info = next(
        d for d in result.diagnostics if d.code == "EXB_PRODUCT_BUILD_UNVERIFIED"
    )
    assert info.severity == "info" and info.action == "assumed"
    assert info.details["product_build"]
    assert result.document["source"]["metadata"]["exb"]["complete"] is False
    # Records that could not be decoded still make it a partial read
    result = convert_exb_file_to_ir(FIXTURES / "document-partial.exb")
    codes = _codes(result)
    assert codes["EXB_PRODUCT_BUILD_UNVERIFIED"] == 1
    assert codes["EXB_PARTIAL_READ"] == 1


def test_boundary_arcs_with_non_finite_or_oversized_sweeps_do_not_overflow() -> None:
    # A stored boundary arc carried an infinite sweep angle; the segment count
    # overflowed (`cannot convert float infinity to integer`) and the whole
    # drawing failed. Such a curve is skipped, a sweep beyond a full turn is
    # sampled as one turn, and ordinary arcs are unchanged.
    center, x_axis, y_axis = (0.0, 0.0), (1.0, 0.0), (0.0, 1.0)
    assert _sample_circular(center, 1.0, x_axis, y_axis, math.inf, 32) == []
    assert _sample_circular(center, 1.0, x_axis, y_axis, math.nan, 32) == []
    assert _sample_circular(center, math.inf, x_axis, y_axis, math.pi, 32) == []
    full_turn = _sample_circular(center, 1.0, x_axis, y_axis, 2.0 * math.pi, 32)
    assert len(
        _sample_circular(center, 1.0, x_axis, y_axis, 50.0 * math.pi, 32)
    ) == len(full_turn)
    half = _sample_circular(center, 1.0, x_axis, y_axis, math.pi, 32)
    assert len(half) == 17
    assert half[-1] == pytest.approx([-1.0, 0.0])
    assert (
        _sample_ellipse(center, x_axis, y_axis, 2.0, 1.0, 0.0, math.inf, 0.0, 32) == []
    )
    assert (
        _sample_ellipse(center, x_axis, y_axis, math.nan, 1.0, 0.0, 1.0, 0.0, 32) == []
    )
    assert (
        len(
            _sample_ellipse(
                center, x_axis, y_axis, 2.0, 1.0, 0.0, 9.0 * math.pi, 0.0, 32
            )
        )
        == 33
    )


def _by_source(document: dict) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for entity in document["entities"]:
        grouped.setdefault(entity["source"]["id"], []).append(entity)
    return grouped


def test_tables_are_drawn_from_their_cached_display_records() -> None:
    # A BOM table: a header and a row, each with a cached LINE and TEXT. The
    # importer used to skip it as a kind without an IR mapping.
    result = convert_exb_file_to_ir(FIXTURES / "remaining-10.exb")
    document = result.document
    validate_ir(document)
    table = _by_source(document)["160"]
    assert [entity["kind"] for entity in table] == ["LINE", "TEXT", "LINE", "TEXT"]
    for entity in table:
        assert entity["source"]["kind"] == "BomTable"
        assert entity["layer"] == "Test layer"
        assert "visible" not in entity
    assert table[0]["p1"] == [2.0, 3.0] and table[0]["p2"] == [5.0, 7.0]
    assert table[1]["text"] == "Part Ω"
    assert len({entity["id"] for entity in document["entities"]}) == len(
        document["entities"]
    )
    exploded = next(
        d for d in result.diagnostics if d.code == "EXB_CACHED_DISPLAY_EXPLODED"
    )
    assert exploded.severity == "info" and exploded.action == "exploded"
    assert exploded.details["count"] == 1 and exploded.details["entities"] == 4
    assert exploded.details["unsupported_records"] == 0
    assert list(exploded.details["types"]) == [
        "BomTable:b995fced-a25a-4940-8d79-d92a345f37ce"
    ]
    assert result.statistics["converted_entity_counts"]["TEXT"] == 3
    # The 2D view and the zero-radius arc still have no IR form.
    assert result.statistics["skipped_entity_counts"] == {
        "DegenerateArc": 1,
        "View2D": 1,
    }
    assert "Part Ω" in convert_ir_to_dxf_text(document, target_version="AC1024").dxf_text

    tables = convert_exb_file_to_ir(FIXTURES / "remaining-18.exb")
    validate_ir(tables.document)
    by_source = _by_source(tables.document)
    for source_id in ("170", "171"):
        (line,) = by_source[source_id]
        assert line["kind"] == "LINE" and line["source"]["kind"] == "Table"
    assert _codes(tables)["EXB_CACHED_DISPLAY_EXPLODED"] == 1


def test_cached_record_styles_follow_their_stored_flags() -> None:
    context = _ConversionContext(options=ImportOptions(), document=None)
    context.layer_names = {-24: "Outline", -25: "Notes"}
    context.linetype_names = {-19: "Continuous", -18: "Dashed"}
    context.layers = {"Outline": {"color": "#112233"}, "Notes": {"color": "#445566"}}

    def attributes(**changes):
        values = {
            "layer_id_raw": -24,
            "linetype_id_raw": -18,
            "color_raw": 0x0000FF,
            "line_width_raw": 0.6,
            "linetype_flag_raw": 0,
            "line_width_flag_raw": 0,
            "color_flag_raw": 0,
            "hide_flag_raw": 0,
            "linetype_scale": 1.0,
        }
        return SimpleNamespace(**{**values, **changes})

    owner = {
        "id": "EXB_E1",
        "layer": "Outline",
        "color": "#ABCDEF",
        "lineweight_mm": 0.5,
        "linetype": "Continuous",
        "source": {"format": "exb", "id": "7", "kind": "Symbol"},
        "metadata": {"exb": {"color_raw": 1}},
    }
    by_layer = _record_common(attributes(), owner, context)
    assert by_layer["layer"] == "Outline" and by_layer["id"] != owner["id"]
    assert not {"color", "lineweight_mm", "linetype", "visible"} & set(by_layer)
    assert by_layer["source"] == owner["source"]
    assert by_layer["source"] is not owner["source"]
    assert by_layer["metadata"]["exb"] is not owner["metadata"]["exb"]
    explicit = _record_common(
        attributes(
            color_flag_raw=2,
            line_width_flag_raw=2,
            linetype_flag_raw=2,
            linetype_scale=2.5,
            hide_flag_raw=0xFFFF,
        ),
        owner,
        context,
    )
    assert explicit["color"] == "#FF0000"  # COLORREF 0x0000FF is red
    assert explicit["lineweight_mm"] == 0.6 and explicit["linetype"] == "Dashed"
    assert explicit["linetype_scale"] == 2.5 and explicit["visible"] is False
    by_block = _record_common(
        attributes(color_flag_raw=1, line_width_flag_raw=1, linetype_flag_raw=1),
        owner,
        context,
    )
    assert (by_block["color"], by_block["lineweight_mm"], by_block["linetype"]) == (
        "#ABCDEF",
        0.5,
        "Continuous",
    )
    assert _record_common(attributes(line_width_flag_raw=4), owner, context)[
        "lineweight_mm"
    ] == 0.5  # the symbolic "wide" width
    # ByBlock under a ByLayer owner: nothing to write on the owner's layer, the
    # owner's layer colour on another layer.
    plain_owner = {"id": "EXB_E2", "layer": "Outline"}
    same_layer = _record_common(attributes(color_flag_raw=1), plain_owner, context)
    assert "color" not in same_layer
    other_layer = _record_common(
        attributes(color_flag_raw=1, layer_id_raw=-25), plain_owner, context
    )
    assert other_layer["layer"] == "Notes" and other_layer["color"] == "#112233"
    # A layer id outside the table keeps the owner's layer; hidden owners hide.
    unknown_layer = _record_common(attributes(layer_id_raw=99), plain_owner, context)
    assert unknown_layer["layer"] == "Outline"
    hidden = _record_common(attributes(), {**plain_owner, "visible": False}, context)
    assert hidden["visible"] is False
    assert _record_common(None, owner, context)["color"] == "#ABCDEF"


def test_construction_lines_are_clipped_to_an_extent() -> None:
    extent = (0.0, 0.0, 100.0, 50.0)
    assert _clip_line([10.0, 20.0], [1.0, 0.0], extent) == ([0.0, 20.0], [100.0, 20.0])
    assert _clip_line([10.0, 20.0], [0.0, -1.0], extent) == ([10.0, 50.0], [10.0, 0.0])
    start, end = _clip_line([0.0, 0.0], [1.0, 1.0], extent)
    assert start == [0.0, 0.0] and end == [50.0, 50.0]
    # A line that passes outside the extent keeps the extent's length along it.
    assert _clip_line([10.0, 80.0], [1.0, 0.0], extent) == ([0.0, 80.0], [100.0, 80.0])
    assert _clip_line([10.0, 20.0], [0.0, 0.0], extent) is None
    assert _clip_line([10.0, 20.0], [1.0, 0.0], (5.0, 5.0, 5.0, 5.0)) is None


@needs_cached_display
@pytest.mark.parametrize("name", ["display-16.exb", "display-18.exb"])
def test_cached_display_of_undecoded_records_is_exploded(name: str) -> None:
    result = convert_exb_file_to_ir(FIXTURES / name)
    document = result.document
    validate_ir(document)
    by_source = _by_source(document)

    # An entity of a class ezexb does not know: its cached line and text, and the
    # line and text of a hidden item below it.
    unknown = by_source["304"]
    assert [(e["kind"], e.get("visible", True)) for e in unknown] == [
        ("LINE", True),
        ("TEXT", True),
        ("LINE", False),
        ("TEXT", False),
    ]
    assert unknown[0]["p1"] == [80.0, 0.0] and unknown[0]["p2"] == [90.0, 0.0]
    assert unknown[1]["text"] == "Original Ω" and unknown[1]["insert"] == [80.0, 1.0]
    assert unknown[1]["style"] == "Original style"
    assert unknown[3]["text"] == "Hidden item"
    for entity in unknown:
        assert entity["source"]["kind"] == "CachedDisplay"
        assert entity["source"]["metadata"]["type_id"].startswith("5a17c0de-")
        assert entity["layer"] == "Test layer"
    # A surface-roughness symbol of a save version whose fields are not decoded.
    roughness = by_source["310"]
    assert [e["kind"] for e in roughness] == ["LINE", "LINE", "LINE", "TEXT"]
    assert roughness[3]["text"] == "Ra 3.2"
    assert roughness[2]["p2"] == [104.0, 4.0]
    # A record shown by a cached block reference (a view, an array).
    (array,) = by_source["305"]
    assert array["kind"] == "INSERT" and array["block"] == "Reusable part"
    assert array["insert"] == [40.0, 50.0] and "scale" not in array
    assert array["metadata"]["exb"]["insert"]["block_id"] == -60

    # Block arrowheads of a dimension are block references in its block.
    (linear,) = by_source["306"]
    assert linear["kind"] == "DIMENSION" and linear["dim_kind"] == "LINEAR"
    block = document["tables"]["blocks"][linear["definition"]["block"]]
    assert [e["kind"] for e in block["entities"]] == ["LINE", "INSERT", "INSERT"]
    assert [e["insert"] for e in block["entities"][1:]] == [[60.0, 10.0], [70.0, 10.0]]
    assert all(e["block"] == "Reusable part" for e in block["entities"][1:])
    (angle,) = by_source["307"]
    assert angle["dim_kind"] == "ANGULAR"
    assert angle["definition"]["measurement"] == math.pi / 4
    assert angle["definition"]["text"] == "45°"
    angle_block = document["tables"]["blocks"][angle["definition"]["block"]]
    assert [e["kind"] for e in angle_block["entities"]] == ["ARC", "LINE"]

    codes = _codes(result)
    exploded = next(
        d for d in result.diagnostics if d.code == "EXB_CACHED_DISPLAY_EXPLODED"
    )
    assert exploded.details["count"] == 3 and exploded.details["entities"] == 9
    assert exploded.details["unsupported_records"] == 0
    assert sorted(key.split(":")[0] for key in exploded.details["types"]) == [
        "CachedDisplay",
        "CachedDisplay",
        "CachedDisplay",
    ]
    cache = next(d for d in result.diagnostics if d.code == "EXB_DIMENSION_FROM_CACHE")
    assert cache.details["unsupported_presentation_records"] == 0
    # The one record without any display records is still reported and skipped.
    assert codes["EXB_UNSUPPORTED_ENTITY"] == 1 and codes["EXB_PARTIAL_READ"] == 1
    assert result.statistics["skipped_entity_counts"] == {
        "unsupported:5a17c0de-0000-4000-8000-0000000ba4e0": 1
    }
    assert result.statistics["source_unsupported_entities"] == 1
    assert len({e["id"] for e in document["entities"]}) == len(document["entities"])

    exported = convert_ir_to_dxf_text(document, target_version="AC1024")
    assert "Ra 3.2" in exported.dxf_text and "Original Ω" in exported.dxf_text
    plain = convert_exb_file_to_ir(FIXTURES / name, entity_provenance=False)
    validate_ir(plain.document)
    assert [_geometry(e) for e in plain.document["entities"]] == [
        _geometry(e) for e in document["entities"]
    ]
    assert all("source" not in e for e in plain.document["entities"])


@needs_cached_display
@pytest.mark.parametrize("name", ["display-16.exb", "display-18.exb"])
def test_irregular_stored_bases_and_construction_lines(name: str) -> None:
    result = convert_exb_file_to_ir(FIXTURES / name)
    by_source = _by_source(result.document)
    # Stored vectors of length two: the radius is the stored one.
    (arc,) = by_source["300"]
    assert arc["kind"] == "ARC" and arc["center"] == [30.0, 40.0]
    assert arc["radius"] == 5.0
    assert (arc["start_angle"], arc["ccw"]) == (0.0, True)
    assert arc["end_angle"] == pytest.approx(90.0)
    (circle,) = by_source["301"]
    assert circle["kind"] == "CIRCLE" and circle["radius"] == 4.0
    (polyline,) = by_source["309"]
    assert polyline["vertices"] == [[0.0, 50.0], [10.0, 50.0], [10.0, 60.0]]
    (spline,) = by_source["311"]
    assert spline["kind"] == "SPLINE" and len(spline["control_points"]) == 4
    (residue,) = by_source["303"]
    assert residue["p2"] == [35.0, 30.0]
    # The construction line spans the extent of the other entities of the space.
    (construction,) = by_source["302"]
    assert construction["kind"] == "LINE" and construction["source"]["kind"] == "Xline"
    assert construction["p1"] == [-3.0, 25.0] and construction["p2"] == [104.0, 25.0]
    assert "_exb_xline_direction" not in construction

    normalized = next(
        d for d in result.diagnostics if d.code == "EXB_CURVE_BASIS_NORMALIZED"
    )
    assert normalized.severity == "info"
    assert normalized.details == {"circular": 2, "polyline_normals": 1}
    clipped = next(
        d for d in result.diagnostics if d.code == "EXB_CONSTRUCTION_LINE_CLIPPED"
    )
    assert clipped.severity == "warning" and clipped.action == "approximated"
    assert clipped.details == {"count": 1, "skipped": 0}


@needs_cached_display
def test_handled_read_diagnostics_do_not_make_a_read_partial(monkeypatch) -> None:
    """A drawing whose remaining read diagnostics all describe entities that were
    drawn is not a partial read; a skipped record still is."""
    import dataclasses

    real_read = ezexb.read

    def read_without_the_bare_record(path, *args, **kwargs):
        document = real_read(path, *args, **kwargs)
        note = dataclasses.replace(
            document.report.diagnostics[0],
            code="unverified_product_build",
            message="Product build 16.4.0.12833 was not verified against a native sample.",
        )
        kept = [d for d in document.report.diagnostics if d.code != "unsupported_entity"]
        report = dataclasses.replace(
            document.report, unsupported_entity_count=0, diagnostics=[*kept, note]
        )
        return dataclasses.replace(document, report=report)

    monkeypatch.setattr(ezexb, "read", read_without_the_bare_record)
    result = convert_exb_file_to_ir(FIXTURES / "display-16.exb")
    codes = _codes(result)
    assert "EXB_PARTIAL_READ" not in codes and "EXB_UNSUPPORTED_ENTITY" not in codes
    assert codes["EXB_CACHED_DISPLAY_EXPLODED"] == 1
    assert codes["EXB_CURVE_BASIS_NORMALIZED"] == 1
    assert codes["EXB_PRODUCT_BUILD_UNVERIFIED"] == 1


# ---------------------------------------------------------------------------
# 3D polylines, attribute definitions and the viewports of layouts


def _diagnostic(result, code: str):
    return next(d for d in result.diagnostics if d.code == code)


@needs_polyline_3d
@pytest.mark.parametrize("name", ["polyline3d-16.exb", "polyline3d-18.exb"])
def test_polyline_3d_is_drawn_through_its_xy_coordinates(name: str) -> None:
    result = convert_exb_file_to_ir(FIXTURES / name, strict=False)
    document = result.document
    validate_ir(document)
    by_source = _by_source(document)

    (planar,) = by_source["400"]
    assert planar["kind"] == "LWPOLYLINE" and planar["closed"] is False
    assert planar["vertices"] == [[0.0, 0.0], [30.0, 0.0], [30.0, 20.0]]
    assert planar["source"]["kind"] == "Polyline3D"
    assert planar["layer"] == "Test layer"
    # Z is left out of the geometry and kept with the stored vertices.
    (lifted,) = by_source["401"]
    assert lifted["vertices"] == [[0.0, 40.0], [10.0, 40.0], [20.0, 50.0], [30.0, 50.0]]
    assert lifted["metadata"]["exb"]["polyline_3d"]["vertices_stored"] == [
        [0.0, 40.0, 0.0],
        [10.0, 40.0, 5.0],
        [20.0, 50.0, 12.5],
        [30.0, 50.0, 12.5],
    ]
    projected = _diagnostic(result, "EXB_POLYLINE_3D_PROJECTED")
    assert (projected.severity, projected.action) == ("warning", "projected")
    assert projected.source_kind == "Polyline3D"
    assert projected.details == {"count": 1, "polylines": 2, "without_extent": 0}
    assert result.statistics["source_entity_counts"]["Polyline3D"] == 2
    assert result.statistics["converted_entity_counts"]["LWPOLYLINE"] == 3

    # A record stored with object schema 100 and no property groups, and
    # everything behind it in the stream.
    (bare,) = by_source["402"]
    assert (bare["kind"], bare["p1"], bare["p2"]) == ("LINE", [50.0, 0.0], [60.0, 10.0])
    (after,) = by_source["403"]
    assert (after["p1"], after["p2"]) == ([60.0, 10.0], [70.0, 10.0])
    assert "EXB_ENTITY_CONVERSION_FAILED" not in _codes(result)

    exported = convert_ir_to_dxf_text(document, target_version="AC1024")
    assert "LWPOLYLINE" in exported.dxf_text
    plain = convert_exb_file_to_ir(
        FIXTURES / name, strict=False, entity_provenance=False
    )
    validate_ir(plain.document)
    assert [_geometry(e) for e in plain.document["entities"]] == [
        _geometry(e) for e in document["entities"]
    ]
    assert all("metadata" not in e for e in plain.document["entities"])


@needs_polyline_3d
@pytest.mark.parametrize("name", ["polyline3d-16.exb", "polyline3d-18.exb"])
def test_attribute_definitions_are_drawn_in_a_space_and_not_in_a_block(
    name: str,
) -> None:
    result = convert_exb_file_to_ir(FIXTURES / name, strict=False)
    document = result.document
    by_source = _by_source(document)

    # In a space the definition itself is displayed, by its tag.
    (shown,) = by_source["404"]
    assert (shown["kind"], shown["text"], shown["insert"]) == (
        "TEXT",
        "PART NAME",
        [80.0, 20.0],
    )
    assert shown["height"] == 3.5 and shown["rotation"] == 0.0
    assert (shown["halign"], shown["valign"]) == ("left", "top")
    assert shown["style"] == "Original style" and shown["layer"] == "Test layer"
    assert shown.get("visible", True) is True
    assert shown["source"]["kind"] == "AttributeDefinition"
    assert shown["metadata"]["exb"]["attribute_definition"] == {
        "tag": "PART NAME",
        "prompt": "Name of the part",
        "default_value": "",
        "mode_raw": 0x80000001,
    }
    # Inside a block definition it is a template: the block keeps its circle only.
    block = document["tables"]["blocks"]["Reusable part"]
    assert [e["kind"] for e in block["entities"]] == ["CIRCLE"]

    drawn = _diagnostic(result, "EXB_ATTRIBUTE_DEFINITIONS_DRAWN")
    assert (drawn.severity, drawn.action) == ("info", "converted")
    assert drawn.details == {"count": 1}
    template = _diagnostic(result, "EXB_ATTRIBUTE_DEFINITIONS_SKIPPED")
    assert (template.severity, template.action) == ("info", None)
    assert template.details == {"count": 1}
    assert template.source_kind == drawn.source_kind == "AttributeDefinition"
    assert result.statistics["converted_entity_counts"]["TEXT"] == 2
    assert "AttributeDefinition" not in result.statistics["skipped_entity_counts"]

    exported = convert_ir_to_dxf_text(document, target_version="AC1024")
    assert "PART NAME" in exported.dxf_text and "ITEM" not in exported.dxf_text


@needs_polyline_3d
@pytest.mark.parametrize("name", ["polyline3d-16.exb", "polyline3d-18.exb"])
def test_viewport_of_a_layout_is_not_an_unsupported_record(
    name: str, monkeypatch
) -> None:
    result = convert_exb_file_to_ir(FIXTURES / name, strict=False)
    document = result.document
    codes = _codes(result)
    assert "EXB_UNSUPPORTED_ENTITY" not in codes
    viewport = _diagnostic(result, "EXB_LAYOUT_VIEWPORT_SKIPPED")
    assert (viewport.severity, viewport.action) == ("info", None)
    assert viewport.source_kind == "Viewport"
    assert viewport.details == {"type_id": VIEWPORT_TYPE_ID, "count": 1}
    # The layout keeps its own entities, and the reader's numbers stay as read.
    (layout,) = document["layouts"]
    assert layout["name"] == "Layout 1"
    assert [e["kind"] for e in layout["entities"]] == ["LINE"]
    assert document["source"]["metadata"]["exb"]["unsupported_types"] == {
        VIEWPORT_TYPE_ID: 1
    }
    assert result.statistics["source_unsupported_entities"] == 1
    assert result.statistics["skipped_entity_counts"] == {
        f"unsupported:{VIEWPORT_TYPE_ID}": 1
    }
    # The build of the fixture is a verified one, for which any read diagnostic
    # is reported; the viewport is not among the records that were not decoded.
    partial = _diagnostic(result, "EXB_PARTIAL_READ")
    assert partial.details["unsupported_entity_count"] == 0
    assert partial.details["layout_viewport_count"] == 1
    assert "0 of 17 records" in partial.message

    # With a build that is read by the rules of its major version, a viewport
    # alone does not make the read a partial one.
    import dataclasses

    real_read = ezexb.read

    def read_as_unverified_build(path, *args, **kwargs):
        read = real_read(path, *args, **kwargs)
        note = dataclasses.replace(
            read.report.diagnostics[0],
            code="unverified_product_build",
            message="Product build 16.4.0.12833 was not verified against a native sample.",
        )
        report = dataclasses.replace(
            read.report, diagnostics=[*read.report.diagnostics, note]
        )
        return dataclasses.replace(read, report=report)

    monkeypatch.setattr(ezexb, "read", read_as_unverified_build)
    unverified = convert_exb_file_to_ir(FIXTURES / name, strict=False)
    codes = _codes(unverified)
    assert "EXB_PARTIAL_READ" not in codes and "EXB_UNSUPPORTED_ENTITY" not in codes
    assert codes["EXB_LAYOUT_VIEWPORT_SKIPPED"] == 1
    assert codes["EXB_PRODUCT_BUILD_UNVERIFIED"] == 1


def _with_geometry(document, replacements: dict[int, object]):
    """The read document with the geometry of some entities replaced."""
    import dataclasses

    entities = tuple(
        dataclasses.replace(entity, geometry=replacements[entity.id])
        if entity.id in replacements
        else entity
        for entity in document.entities
    )
    return dataclasses.replace(document, entities=entities)


def _definition(text, attributes, *, visibility=None, hidden: bool = False):
    import dataclasses

    return SimpleNamespace(
        kind="AttributeDefinition",
        tag=SimpleNamespace(value="DRAWING NO"),
        prompt=SimpleNamespace(value="Number of the drawing"),
        default_value=SimpleNamespace(value="A-001"),
        text=text,
        text_attributes=(
            dataclasses.replace(attributes, hide_flag_raw=0xFFFF)
            if hidden
            else attributes
        ),
        mode_raw=0x80000001,
        visibility=visibility,
    )


def test_attribute_definition_is_text_in_a_space_and_a_template_in_a_block(
    monkeypatch,
) -> None:
    """Runs with every supported ezexb: the definitions stand in for the text of
    the space (entity 5) and the circle of the block (entity 2)."""
    real_read = ezexb.read

    def read_with_definitions(path, *args, **kwargs):
        document = real_read(path, *args, **kwargs)
        by_id = {entity.id: entity for entity in document.entities}
        text = by_id[5]
        return _with_geometry(
            document,
            {
                5: _definition(text.geometry, text.attributes),
                2: _definition(text.geometry, text.attributes),
            },
        )

    plain = convert_exb_file_to_ir(FIXTURES / "document-10.exb").document
    (stored,) = [e for e in plain["entities"] if e["kind"] == "TEXT"]

    monkeypatch.setattr(ezexb, "read", read_with_definitions)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    document = result.document
    validate_ir(document)
    (shown,) = [e for e in document["entities"] if e["kind"] == "TEXT"]
    # The stored text of the definition is what is drawn, where it is stored.
    assert _geometry(shown) == _geometry(stored)
    assert shown["source"]["kind"] == "AttributeDefinition"
    assert shown["metadata"]["exb"]["attribute_definition"] == {
        "tag": "DRAWING NO",
        "prompt": "Number of the drawing",
        "default_value": "A-001",
        "mode_raw": 0x80000001,
    }
    assert document["tables"]["blocks"]["Reusable part"]["entities"] == []
    drawn = _diagnostic(result, "EXB_ATTRIBUTE_DEFINITIONS_DRAWN")
    assert (drawn.severity, drawn.action, drawn.details) == (
        "info",
        "converted",
        {"count": 1},
    )
    template = _diagnostic(result, "EXB_ATTRIBUTE_DEFINITIONS_SKIPPED")
    assert (template.severity, template.action, template.details) == (
        "info",
        None,
        {"count": 1},
    )
    assert "CAXA does not draw them" in template.message


@pytest.mark.parametrize(
    ("visibility", "hidden", "visible"),
    [
        (None, False, True),
        (True, False, True),
        (False, False, True),
        (None, True, False),
    ],
)
def test_attribute_definition_in_a_space_is_hidden_by_its_hide_flag_only(
    monkeypatch, visibility, hidden: bool, visible: bool
) -> None:
    """The attribute mode (whether attribute values are shown on a block
    reference) does not hide the definition itself."""
    real_read = ezexb.read

    def read_with_definition(path, *args, **kwargs):
        document = real_read(path, *args, **kwargs)
        text = next(entity for entity in document.entities if entity.id == 5)
        definition = _definition(
            text.geometry, text.attributes, visibility=visibility, hidden=hidden
        )
        return _with_geometry(document, {5: definition})

    monkeypatch.setattr(ezexb, "read", read_with_definition)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    (shown,) = [e for e in result.document["entities"] if e["kind"] == "TEXT"]
    assert shown.get("visible", True) is visible
    assert _diagnostic(result, "EXB_ATTRIBUTE_DEFINITIONS_DRAWN").details == {
        "count": 1
    }


def test_attribute_definition_without_text_draws_nothing(monkeypatch) -> None:
    import dataclasses

    real_read = ezexb.read

    def read_with_blank_definition(path, *args, **kwargs):
        document = real_read(path, *args, **kwargs)
        text = next(entity for entity in document.entities if entity.id == 5)
        blank = dataclasses.replace(text.geometry, contents="  ")
        return _with_geometry(document, {5: _definition(blank, text.attributes)})

    monkeypatch.setattr(ezexb, "read", read_with_blank_definition)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    assert [e["kind"] for e in result.document["entities"]] == [
        "LINE",
        "ARC",
        "LWPOLYLINE",
        "INSERT",
    ]
    codes = _codes(result)
    assert "EXB_ATTRIBUTE_DEFINITIONS_DRAWN" not in codes
    assert "EXB_ATTRIBUTE_DEFINITIONS_SKIPPED" not in codes
    assert result.statistics["skipped_entity_counts"] == {"AttributeDefinition": 1}


def _read_with_text(monkeypatch, **changes) -> None:
    """``ezexb.read`` with fields of the stored text of the fixture replaced."""
    import dataclasses

    real_read = ezexb.read

    def read_with_text(path, *args, **kwargs):
        document = real_read(path, *args, **kwargs)
        text = next(entity for entity in document.entities if entity.kind == "Text")
        changed = dataclasses.replace(text.geometry, **changes)
        return _with_geometry(document, {text.id: changed})

    monkeypatch.setattr(ezexb, "read", read_with_text)


@pytest.mark.parametrize("name", ["document-10.exb", "document-18.exb"])
@pytest.mark.parametrize(
    ("code", "halign"), [(9, "left"), (10, "center"), (11, "right")]
)
def test_text_aligned_on_its_baseline_stands_on_its_insertion_point(
    monkeypatch, name: str, code: int, halign: str
) -> None:
    """Alignment codes 9 to 11: the insertion point is the left end, the centre
    or the right end of the baseline, whatever the rotation of the text."""
    plain = convert_exb_file_to_ir(FIXTURES / name).document
    (stored,) = [e for e in plain["entities"] if e["kind"] == "TEXT"]
    assert (stored["halign"], stored["valign"]) == ("left", "top")

    _read_with_text(monkeypatch, alignment_raw=code, rotation=math.radians(30.0))
    result = convert_exb_file_to_ir(FIXTURES / name)
    document = result.document
    validate_ir(document)
    (text,) = [e for e in document["entities"] if e["kind"] == "TEXT"]
    assert (text["halign"], text["valign"]) == (halign, "baseline")
    # the point and the height are the stored ones: the alignment says what
    # the point is, it does not move it
    assert text["insert"] == stored["insert"]
    assert text["height"] == stored["height"]
    assert text["rotation"] == pytest.approx(30.0)
    assert text["metadata"]["exb"]["alignment_raw"] == code
    assert "EXB_TEXT_ALIGNMENT_ASSUMED" not in _codes(result)

    exported = convert_ir_to_dxf_text(document, target_version="AC1024")
    assert "Original 日本語" in exported.dxf_text


@pytest.mark.parametrize(
    ("code", "attach"),
    [(9, "bottom_left"), (10, "bottom_center"), (11, "bottom_right")],
)
def test_formatted_text_aligned_on_its_baseline_is_attached_at_its_bottom(
    monkeypatch, code: int, attach: str
) -> None:
    """A text with inline codes is an ``MTEXT``, which has no attachment on a
    baseline: its bottom attachment is where its last baseline is."""
    _read_with_text(monkeypatch, alignment_raw=code, contents="{\\W0.7;AB12}")
    result = convert_exb_file_to_ir(FIXTURES / "document-18.exb")
    document = result.document
    validate_ir(document)
    (text,) = [e for e in document["entities"] if e["kind"] == "MTEXT"]
    assert text["attach"] == attach
    assert "halign" not in text and "valign" not in text
    assert text["metadata"]["exb"]["alignment_raw"] == code
    assert "EXB_TEXT_ALIGNMENT_ASSUMED" not in _codes(result)


def test_attribute_definition_and_attribute_aligned_on_their_baseline(
    monkeypatch,
) -> None:
    """The stored text of an attribute definition placed in a space and the one
    of an attribute attached to a block reference are read by the same table."""
    import dataclasses

    real_read = ezexb.read

    def read_with_attributes(path, *args, **kwargs):
        document = real_read(path, *args, **kwargs)
        text = next(entity for entity in document.entities if entity.kind == "Text")
        insert = next(e for e in document.entities if e.kind == "Insert")
        attached = SimpleNamespace(
            text=dataclasses.replace(text.geometry, alignment_raw=10, contents="A-001"),
            text_attributes=text.attributes,
            tag=SimpleNamespace(value="DRAWING NO"),
            value=SimpleNamespace(value="A-001"),
            visibility=None,
        )
        return _with_geometry(
            document,
            {
                text.id: _definition(
                    dataclasses.replace(text.geometry, alignment_raw=9),
                    text.attributes,
                ),
                insert.id: dataclasses.replace(
                    insert.geometry, attached_attributes=(attached,)
                ),
            },
        )

    monkeypatch.setattr(ezexb, "read", read_with_attributes)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    document = result.document
    validate_ir(document)
    (definition,) = [e for e in document["entities"] if e["kind"] == "TEXT"]
    assert definition["source"]["kind"] == "AttributeDefinition"
    assert (definition["halign"], definition["valign"]) == ("left", "baseline")
    (insert,) = [e for e in document["entities"] if e["kind"] == "INSERT"]
    (attribute,) = insert["attribute_texts"]
    assert attribute["text"] == "A-001"
    assert (attribute["halign"], attribute["valign"]) == ("center", "baseline")
    assert "EXB_TEXT_ALIGNMENT_ASSUMED" not in _codes(result)


@pytest.mark.parametrize("code", [9, 10, 11])
def test_text_of_several_lines_with_a_baseline_code_is_read_as_top_left(
    monkeypatch, code: int
) -> None:
    """Only a text of one line stands on its insertion point. Several lines
    are read as an unknown code is, top-left, and reported: that case was not
    verified for a text."""
    _read_with_text(monkeypatch, alignment_raw=code, contents="FIRST\\PSECOND")
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    document = result.document
    validate_ir(document)
    (text,) = [e for e in document["entities"] if e["kind"] == "MTEXT"]
    assert text["attach"] == "top_left"
    assumed = _diagnostic(result, "EXB_TEXT_ALIGNMENT_ASSUMED")
    assert (assumed.severity, assumed.action) == ("info", "assumed")
    assert assumed.details == {
        "count": 1,
        "codes": {},
        "several_lines": {str(code): 1},
    }

    # an empty line at the end takes no room: this is a text of one line
    _read_with_text(monkeypatch, alignment_raw=code, contents="FIRST\\P")
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    (text,) = [e for e in result.document["entities"] if e["kind"] == "MTEXT"]
    assert text["attach"].startswith("bottom_")
    assert "EXB_TEXT_ALIGNMENT_ASSUMED" not in _codes(result)


def _read_with_attributes(monkeypatch, *stored: tuple[int, str]) -> None:
    """``ezexb.read`` with attributes attached to the block reference of the
    fixture: each has an alignment code and stored contents."""
    import dataclasses

    real_read = ezexb.read

    def read_with_attributes(path, *args, **kwargs):
        document = real_read(path, *args, **kwargs)
        text = next(entity for entity in document.entities if entity.kind == "Text")
        insert = next(e for e in document.entities if e.kind == "Insert")
        attached = tuple(
            SimpleNamespace(
                text=dataclasses.replace(
                    text.geometry, alignment_raw=code, contents=contents
                ),
                text_attributes=text.attributes,
                tag=SimpleNamespace(value=f"TAG{index}"),
                value=SimpleNamespace(value=""),
                visibility=None,
            )
            for index, (code, contents) in enumerate(stored)
        )
        return _with_geometry(
            document,
            {
                insert.id: dataclasses.replace(
                    insert.geometry, attached_attributes=attached
                )
            },
        )

    monkeypatch.setattr(ezexb, "read", read_with_attributes)


def test_attributes_with_inline_codes_keep_an_alignment_on_the_baseline(
    monkeypatch,
) -> None:
    """An attribute is a plain text. One whose stored text has inline codes or
    several lines keeps its alignment when the code is on the baseline: one
    line stands on the insertion point, several lines hang below it."""
    _read_with_attributes(
        monkeypatch,
        (9, "{\\W0.7;A-001}"),
        (10, "{\\W0.7;A-002}"),
        (11, "{\\W0.7;A-003}"),
        (9, "FIRST\\PSECOND"),
    )
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    document = result.document
    validate_ir(document)
    (insert,) = [e for e in document["entities"] if e["kind"] == "INSERT"]
    one, two, three, lines = insert["attribute_texts"]
    assert (one["text"], one["halign"], one["valign"]) == ("A-001", "left", "baseline")
    assert (two["text"], two["halign"], two["valign"]) == (
        "A-002",
        "center",
        "baseline",
    )
    assert (three["text"], three["halign"], three["valign"]) == (
        "A-003",
        "right",
        "baseline",
    )
    # two lines with code 9: the top of the first line is at the insertion
    # point, as CAXA draws it (verified), so nothing is reported
    assert (lines["text"], lines["halign"], lines["valign"]) == (
        "FIRST\nSECOND",
        "left",
        "top",
    )
    assert "EXB_TEXT_ALIGNMENT_ASSUMED" not in _codes(result)

    # the same with code 10 was not verified: read the same way and reported
    _read_with_attributes(monkeypatch, (10, "FIRST\\PSECOND"))
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    (insert,) = [e for e in result.document["entities"] if e["kind"] == "INSERT"]
    (lines,) = insert["attribute_texts"]
    assert (lines["halign"], lines["valign"]) == ("left", "top")
    assert _diagnostic(result, "EXB_TEXT_ALIGNMENT_ASSUMED").details == {
        "count": 1,
        "codes": {},
        "several_lines": {"10": 1},
    }


def test_unknown_alignment_code_is_reported_with_its_count(monkeypatch) -> None:
    """Every code of the table is verified for a text of one line: top-right
    (2) is read by the grid and not reported. A code the importer does not
    know is read as top-left and reported, with the number of texts of each
    such code."""
    _read_with_text(monkeypatch, alignment_raw=2)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    (text,) = [e for e in result.document["entities"] if e["kind"] == "TEXT"]
    assert (text["halign"], text["valign"]) == ("right", "top")
    assert "EXB_TEXT_ALIGNMENT_ASSUMED" not in _codes(result)

    _read_with_text(monkeypatch, alignment_raw=12)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    (text,) = [e for e in result.document["entities"] if e["kind"] == "TEXT"]
    assert (text["halign"], text["valign"]) == ("left", "top")
    assumed = _diagnostic(result, "EXB_TEXT_ALIGNMENT_ASSUMED")
    assert (assumed.severity, assumed.action, assumed.source_kind) == (
        "info",
        "assumed",
        "Text",
    )
    assert assumed.details == {"count": 1, "codes": {"12": 1}}


def _polyline_3d(*vertices: tuple[float, float, float]):
    return SimpleNamespace(kind="Polyline3D", vertices=vertices, tail_raw=0)


def test_polyline_3d_vertices_above_one_point_become_one(monkeypatch) -> None:
    """Runs with every supported ezexb: the polylines stand in for the line and
    the closed polyline of the space (entities 1 and 4) and for the text (5)."""
    real_read = ezexb.read

    def read_with_polylines(path, *args, **kwargs):
        return _with_geometry(
            real_read(path, *args, **kwargs),
            {
                # A vertical step between two XY points.
                1: _polyline_3d(
                    (0.0, 0.0, 0.0), (5.0, 0.0, 0.0), (5.0, 0.0, 9.0), (5.0, 4.0, 9.0)
                ),
                # Straight up: no extent in XY.
                4: _polyline_3d((2.0, 3.0, 0.0), (2.0, 3.0, 10.0)),
                # In the XY plane: nothing is left out.
                5: _polyline_3d((0.0, 1.0, 0.0), (8.0, 1.0, 0.0)),
            },
        )

    monkeypatch.setattr(ezexb, "read", read_with_polylines)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    document = result.document
    validate_ir(document)
    by_source = _by_source(document)
    (step,) = by_source["1"]
    assert step["kind"] == "LWPOLYLINE" and step["closed"] is False
    assert step["vertices"] == [[0.0, 0.0], [5.0, 0.0], [5.0, 4.0]]
    assert len(step["metadata"]["exb"]["polyline_3d"]["vertices_stored"]) == 4
    assert "4" not in by_source
    (flat,) = by_source["5"]
    assert flat["vertices"] == [[0.0, 1.0], [8.0, 1.0]]
    projected = _diagnostic(result, "EXB_POLYLINE_3D_PROJECTED")
    assert projected.details == {"count": 2, "polylines": 3, "without_extent": 1}
    assert "1 without any extent in XY were skipped" in projected.message
    assert result.statistics["skipped_entity_counts"] == {"Polyline3D": 1}
    assert "EXB_ENTITY_CONVERSION_FAILED" not in _codes(result)


def test_polyline_3d_in_the_xy_plane_is_not_reported(monkeypatch) -> None:
    real_read = ezexb.read

    def read_with_polyline(path, *args, **kwargs):
        return _with_geometry(
            real_read(path, *args, **kwargs),
            {1: _polyline_3d((0.0, 0.0, 0.0), (5.0, 0.0, 1e-12), (5.0, 4.0, 0.0))},
        )

    monkeypatch.setattr(ezexb, "read", read_with_polyline)
    result = convert_exb_file_to_ir(FIXTURES / "document-10.exb")
    assert "EXB_POLYLINE_3D_PROJECTED" not in _codes(result)
    (flat,) = _by_source(result.document)["1"]
    assert flat["vertices"] == [[0.0, 0.0], [5.0, 0.0], [5.0, 4.0]]


def test_polyline_3d_among_cached_display_records_is_drawn() -> None:
    class Polyline3D:
        def __init__(self, *vertices: tuple[float, float, float]) -> None:
            self.vertices = vertices

    context = _ConversionContext(options=ImportOptions(), document=None)
    base = {"id": "X", "layer": "0", "metadata": {"exb": {"color_raw": 0}}}
    record = SimpleNamespace(
        category="Annotation",
        geometry=Polyline3D((0.0, 0.0, 1.0), (4.0, 0.0, 1.0), (4.0, 3.0, 2.0)),
    )
    entity = _presentation_shape(record, base, context, count=True)
    assert entity["kind"] == "LWPOLYLINE" and entity["closed"] is False
    assert entity["vertices"] == [[0.0, 0.0], [4.0, 0.0], [4.0, 3.0]]
    assert entity["metadata"]["exb"]["color_raw"] == 0
    assert len(entity["metadata"]["exb"]["polyline_3d"]["vertices_stored"]) == 3
    # Straight up: nothing to draw, and not a record without an IR form.
    upright = SimpleNamespace(
        category="Annotation", geometry=Polyline3D((1.0, 1.0, 0.0), (1.0, 1.0, 5.0))
    )
    assert _presentation_shape(upright, base, context, count=True) == {}
    broken = SimpleNamespace(
        category="Annotation",
        geometry=Polyline3D((1.0, 1.0, 0.0), (1.0, math.inf, 5.0)),
    )
    assert _presentation_shape(broken, base, context, count=True) is None
    assert context.counts["polyline_3d"] == 2
    assert context.counts["polyline_3d_projected"] == 2
    assert context.counts["polyline_3d_without_extent"] == 1


def _with_viewport_record(document, *, spaces: int):
    """The partial document with its unknown record read as a viewport, in a
    drawing of one space or of two."""
    import dataclasses

    diagnostics = [
        dataclasses.replace(d, type_id=VIEWPORT_TYPE_ID)
        if d.code == "unsupported_entity"
        else d
        for d in document.report.diagnostics
    ]
    report = dataclasses.replace(document.report, diagnostics=diagnostics)
    (space,) = document.spaces
    layout = dataclasses.replace(space, id=-8, block_id=-999)
    space_context = dataclasses.replace(
        document.space_context,
        spaces=(space, layout) if spaces == 2 else (space,),
    )
    return dataclasses.replace(document, report=report, space_context=space_context)


@pytest.mark.parametrize("spaces", [1, 2])
def test_viewport_record_is_separated_only_in_a_drawing_with_layouts(
    monkeypatch, spaces: int
) -> None:
    real_read = ezexb.read
    monkeypatch.setattr(
        ezexb,
        "read",
        lambda path, *args, **kwargs: _with_viewport_record(
            real_read(path, *args, **kwargs), spaces=spaces
        ),
    )
    result = convert_exb_file_to_ir(FIXTURES / "document-partial.exb")
    codes = _codes(result)
    partial = _diagnostic(result, "EXB_PARTIAL_READ")
    assert result.statistics["skipped_entity_counts"] == {
        f"unsupported:{VIEWPORT_TYPE_ID}": 1
    }
    if spaces == 1:
        # Without a layout there is no window onto the model to speak of.
        assert "EXB_LAYOUT_VIEWPORT_SKIPPED" not in codes
        unsupported = _diagnostic(result, "EXB_UNSUPPORTED_ENTITY")
        assert unsupported.details == {"type_id": VIEWPORT_TYPE_ID, "count": 1}
        assert partial.details["unsupported_entity_count"] == 1
        assert partial.details["layout_viewport_count"] == 0
    else:
        assert "EXB_UNSUPPORTED_ENTITY" not in codes
        viewport = _diagnostic(result, "EXB_LAYOUT_VIEWPORT_SKIPPED")
        assert (viewport.severity, viewport.action) == ("info", None)
        assert viewport.details == {"type_id": VIEWPORT_TYPE_ID, "count": 1}
        assert partial.details["unsupported_entity_count"] == 0
        assert partial.details["layout_viewport_count"] == 1


def test_unsupported_records_beside_a_viewport_keep_the_read_partial(
    monkeypatch,
) -> None:
    """A viewport and a record of an unknown class in a drawing with a layout,
    read by the rules of the major version: the unknown record is what makes
    the read partial, and the numbers name it alone."""
    import dataclasses

    real_read = ezexb.read

    def read_with_two_records(path, *args, **kwargs):
        document = _with_viewport_record(real_read(path, *args, **kwargs), spaces=2)
        viewport = next(
            d for d in document.report.diagnostics if d.code == "unsupported_entity"
        )
        unknown = dataclasses.replace(
            viewport, type_id="11111111-1111-1111-1111-111111111111", record_id=901
        )
        note = dataclasses.replace(
            viewport,
            code="unverified_product_build",
            message="Product build 10.0.0.1234 was not verified against a native sample.",
        )
        report = dataclasses.replace(
            document.report,
            unsupported_entity_count=2,
            diagnostics=[*document.report.diagnostics, unknown, note],
        )
        return dataclasses.replace(document, report=report)

    monkeypatch.setattr(ezexb, "read", read_with_two_records)
    result = convert_exb_file_to_ir(FIXTURES / "document-partial.exb")
    codes = _codes(result)
    assert codes["EXB_LAYOUT_VIEWPORT_SKIPPED"] == 1
    assert codes["EXB_UNSUPPORTED_ENTITY"] == 1
    unsupported = _diagnostic(result, "EXB_UNSUPPORTED_ENTITY")
    assert unsupported.details == {
        "type_id": "11111111-1111-1111-1111-111111111111",
        "count": 1,
    }
    assert "viewports" not in unsupported.message
    partial = _diagnostic(result, "EXB_PARTIAL_READ")
    assert partial.details["unsupported_entity_count"] == 1
    assert partial.details["layout_viewport_count"] == 1
    assert result.statistics["source_unsupported_entities"] == 2
