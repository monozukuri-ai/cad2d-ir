"""JWK (registered symbol of the DOS Jw_cad) import.

The native code reads the file with ``ezjww-core`` and turns its records into
the records of a drawing, so the entity conversion is the one
``test_jww_importer.py`` exercises. These tests cover what a JWK does
differently: the saved scale, the layers with that scale, the text sizing and
the diagnostics. The fixtures in ``tests/data/jwk`` are original symbols
registered with Jw_cad (see the README there).
"""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from cad2d_ir import (
    convert_file_to_ir,
    convert_ir_to_dxf_text,
    convert_jwk_file_to_ir,
    convert_jws_file_to_ir,
    detect_source_format,
)
from cad2d_ir.cli import main
from cad2d_ir.diagnostics import DIAGNOSTIC_CODES
from cad2d_ir.importers import ImporterError
from cad2d_ir.importers.jww import JWK_TEXT_SIZINGS, import_jwk_file
from cad2d_ir.schema import validate_ir

FIXTURES = Path(__file__).parent / "data" / "jwk"
FIXTURE_SHA256 = {
    "free.jwk": "41044925b5052e8b0efb763598cc19dbe2191b401ca53182ac2f39c1f41db875",
    "g50.jwk": "b38a8ba16e4963fe554fa1c60fa0b485bead787b6e1941291bab7a2ca3c0b1f1",
    "geom.jwk": "87a3b236edb5f398d5a3af0a114e4efcecc37533defad6026fc1c7b09dda6383",
    "imag.jwk": "040ab011427906e6cfb09c01e42732b86e800937208f960ba74df095fb5c9e1a",
    "m01.jwk": "1588bb31be4307c2922f3edb6e3f76b4e297e394f9214e9e3ca4bf3e2dff8bdd",
    "m50.jwk": "26419e8dc0052d9b48d0b06f36ce7097b2b8c62668bdd999a5137504a6877af5",
    "shp.jwk": "114b4bb2b90c06ac3151d70f660d1d7a5efde15b430e77117592e854e9546161",
    "m50.converted.jws": (
        "dbf2910923e2b1121cde5fd0811d15ee669298a92de39dadb80fabc8c53c967b"
    ),
}


def _codes(result) -> list[str]:
    return [diagnostic.code for diagnostic in result.diagnostics]


def _one(result, code: str):
    found = [diagnostic for diagnostic in result.diagnostics if diagnostic.code == code]
    assert len(found) == 1, (code, _codes(result))
    return found[0]


def _rounded(value):
    """A document value with its numbers rounded to a nanometre."""
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_rounded(item) for item in value]
    return value


def _without_nul(data: bytes) -> tuple[bytes, int]:
    """The header CSV ending at its space padding: the NUL becomes a space."""
    nul = data.index(b"\x00", 200, 399)
    return data[:nul] + b" " + data[nul + 1 :], nul


@pytest.mark.parametrize("name", sorted(FIXTURE_SHA256))
def test_fixtures_are_the_recorded_bytes(name: str) -> None:
    digest = hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest()
    assert digest == FIXTURE_SHA256[name]


def test_a_symbol_is_paper_millimetres_with_its_saved_scale_on_the_layers() -> None:
    result = convert_jwk_file_to_ir(FIXTURES / "m50.jwk")
    document = result.document
    validate_ir(document)

    assert document["source"] == {
        "format": "jwk",
        "name": "m50.jwk",
        "sha256": FIXTURE_SHA256["m50.jwk"],
    }
    assert document["header"]["units"] == "mm"
    assert document["header"]["metadata"] == {
        "jwk": {
            "profile": "fixed400_basic_v1",
            "scale_denominator": 50.0,
            "group_scales": [50.0] * 16,
            "record_counts": {"lines": 3, "arcs": 2, "points": 1, "texts": 2},
            "preview": [62.864697, 45.551552, 0.013851],
            "coordinate_space": "paper_millimeters",
            "text_sizing": "stored_baseline",
        }
    }
    # The file stores (0, 0)-(1500, 0) in model millimetres.
    first = document["entities"][0]
    assert first["id"] == "JWK_E00000001"
    assert (first["kind"], first["p1"], first["p2"]) == (
        "LINE",
        [0.0, 0.0],
        [30.0, 0.0],
    )
    assert first["source"] == {"format": "jwk", "id": "entities[0]", "kind": "LINE"}
    assert first["metadata"]["jww"]["layer_group"] == 0

    layers = document["tables"]["layers"]
    assert set(layers) == {
        f"{entity['metadata']['jww']['layer_group']:X}-"
        f"{entity['metadata']['jww']['layer']:X}"
        for entity in document["entities"]
    }
    for name, layer in layers.items():
        group, number = (int(part, 16) for part in name.split("-"))
        assert layer["metadata"]["jww"] == {
            "layer_group": group,
            "layer": number,
            "group_scale": 50.0,
        }
    assert not document.get("blocks")

    assert _codes(result) == [
        "JWK_SYMBOL_COORDINATES",
        "JWK_DRAWING_SETTINGS_DEFAULTED",
    ]
    assert result.diagnostics[0].details == {"scale_denominator": 50.0}
    statistics = result.statistics
    assert statistics["source_format"] == "jwk"
    assert statistics["source_entity_counts"] == {
        "ARC": 2,
        "LINE": 3,
        "POINT": 1,
        "TEXT": 2,
    }
    assert statistics["converted_entities"] == 8
    assert statistics["skipped_entities"] == 0
    assert statistics["jwk"] == {
        "source_records": 8,
        "omitted_image_references": 0,
        "omitted_empty_texts": 0,
        "text_endpoints_adjusted": 0,
        "max_text_endpoint_delta_mm": 0.0,
        "text_markup_count": 0,
        "texts_sized_from_baseline": 0,
    }


def test_the_same_drawing_saved_at_two_scales_is_the_same_paper_geometry() -> None:
    at_one = convert_jwk_file_to_ir(FIXTURES / "m01.jwk").document
    at_fifty = convert_jwk_file_to_ir(FIXTURES / "m50.jwk").document
    assert at_one["header"]["metadata"]["jwk"]["scale_denominator"] == 1.0
    assert len(at_one["entities"]) == len(at_fifty["entities"]) == 8
    for one, fifty in zip(at_one["entities"], at_fifty["entities"], strict=True):
        assert one["kind"] == fifty["kind"]
        for key in ("p1", "p2", "center", "insert", "position"):
            if key in one:
                assert one[key] == pytest.approx(fifty[key], abs=1e-4), key
        for key in ("radius", "height", "text"):
            if key in one:
                assert one[key] == pytest.approx(fifty[key], abs=1e-4)


def test_a_symbol_is_the_jws_that_jw_cad_converts_it_to() -> None:
    """The batch conversion of Jw_cad wrote ``m50.converted.jws`` from ``m50.jwk``."""
    symbol = convert_jwk_file_to_ir(
        FIXTURES / "m50.jwk", text_sizing="reference_presets"
    ).document
    reference = convert_jws_file_to_ir(FIXTURES / "m50.converted.jws").document
    assert reference["header"]["metadata"]["jws"]["group_scales"] == [50.0] * 16
    assert reference["header"]["metadata"]["jws"]["origin"] == [0.0, 0.0]
    assert set(symbol["tables"]["layers"]) == set(reference["tables"]["layers"])
    for name, layer in symbol["tables"]["layers"].items():
        assert layer == reference["tables"]["layers"][name]
    assert len(symbol["entities"]) == len(reference["entities"])
    for ours, theirs in zip(symbol["entities"], reference["entities"], strict=True):
        expected = json.loads(
            json.dumps(theirs).replace("JWS_E", "JWK_E").replace('"jws"', '"jwk"')
        )
        assert _rounded(ours) == _rounded(expected)


def test_layer_groups_share_the_saved_scale() -> None:
    document = convert_jwk_file_to_ir(FIXTURES / "g50.jwk").document
    layers = document["tables"]["layers"]
    assert {layer["metadata"]["jww"]["layer_group"] for layer in layers.values()} == {
        0,
        1,
    }
    assert {layer["metadata"]["jww"]["group_scale"] for layer in layers.values()} == {
        50.0
    }


def test_curves_keep_their_kind() -> None:
    result = convert_jwk_file_to_ir(FIXTURES / "shp.jwk")
    assert result.statistics["converted_entity_counts"] == {
        "ARC": 1,
        "CIRCLE": 1,
        "ELLIPSE": 1,
        "LINE": 3,
    }
    validate_ir(result.document)


def test_text_the_preset_does_not_span_is_sized_from_its_baseline() -> None:
    assert JWK_TEXT_SIZINGS == ("stored_baseline", "reference_presets")
    fitted = convert_jwk_file_to_ir(FIXTURES / "free.jwk")
    preset = convert_jwk_file_to_ir(
        FIXTURES / "free.jwk", text_sizing="reference_presets"
    )
    assert fitted.document["header"]["metadata"]["jwk"]["text_sizing"] == (
        "stored_baseline"
    )
    assert preset.document["header"]["metadata"]["jwk"]["text_sizing"] == (
        "reference_presets"
    )

    diagnostic = _one(fitted, "JWK_TEXT_SIZED_FROM_BASELINE")
    assert (diagnostic.severity, diagnostic.details) == ("info", {"count": 1})
    assert "JWK_TEXT_WIDTH_FROM_PRESET" not in _codes(fitted)
    assert fitted.statistics["jwk"]["texts_sized_from_baseline"] == 1
    assert fitted.statistics["jwk"]["text_endpoints_adjusted"] == 0

    diagnostic = _one(preset, "JWK_TEXT_WIDTH_FROM_PRESET")
    assert diagnostic.details == {"count": 1, "max_delta_mm": pytest.approx(3.5)}
    assert "JWK_TEXT_SIZED_FROM_BASELINE" not in _codes(preset)
    assert preset.statistics["jwk"]["texts_sized_from_baseline"] == 0

    def texts(result):
        return [e for e in result.document["entities"] if e["kind"] == "TEXT"]

    changed = [
        (ours, theirs)
        for ours, theirs in zip(texts(fitted), texts(preset), strict=True)
        if ours != theirs
    ]
    assert len(changed) == 1
    ours, theirs = changed[0]
    # One factor for the cell and the spacing; the text ends at the stored end.
    factor = ours["height"] / theirs["height"]
    assert factor != pytest.approx(1.0)
    assert ours["insert"] == theirs["insert"]
    assert ours["text"] == theirs["text"]
    ours_jww, theirs_jww = ours["metadata"]["jww"], theirs["metadata"]["jww"]
    assert ours_jww["size_x"] == pytest.approx(theirs_jww["size_x"] * factor)
    assert ours_jww["spacing"] == pytest.approx(theirs_jww["spacing"] * factor)
    width = ours_jww["end"][0] - ours["insert"][0]
    preset_width = theirs_jww["end"][0] - theirs["insert"][0]
    assert width == pytest.approx(preset_width * factor)
    assert abs(width - preset_width) == pytest.approx(3.5)

    with pytest.raises(ImporterError, match="text_sizing"):
        convert_jwk_file_to_ir(FIXTURES / "free.jwk", text_sizing="baseline")


def test_an_image_placement_is_skipped() -> None:
    result = convert_jwk_file_to_ir(FIXTURES / "imag.jwk")
    diagnostic = _one(result, "JWK_IMAGE_REFERENCE_SKIPPED")
    assert (diagnostic.severity, diagnostic.action, diagnostic.details) == (
        "warning",
        "skipped",
        {"count": 1},
    )
    assert {entity["kind"] for entity in result.document["entities"]} == {"LINE"}
    assert result.statistics["jwk"]["source_records"] == 3
    assert result.statistics["jwk"]["omitted_image_references"] == 1
    assert result.statistics["linked_images"] == 0


def test_a_header_that_ends_at_its_padding_is_read(tmp_path: Path) -> None:
    data, end = _without_nul((FIXTURES / "m50.jwk").read_bytes())
    path = tmp_path / "padded.jwk"
    path.write_bytes(data)
    result = convert_jwk_file_to_ir(path)
    reference = convert_jwk_file_to_ir(FIXTURES / "m50.jwk")
    assert result.document["entities"] == reference.document["entities"]
    diagnostic = _one(result, "JWK_ATTRIBUTE_UNVERIFIED")
    assert (diagnostic.severity, diagnostic.action) == ("info", "retained")
    assert diagnostic.details == {
        "field": "header.csv_terminator",
        "byte_offset": end,
        "count": 1,
        "values": ["space"],
    }


def test_values_outside_the_tables_and_trailing_bytes_are_reported(
    tmp_path: Path,
) -> None:
    data = bytearray((FIXTURES / "m50.jwk").read_bytes())
    data[400 + 17] = 99  # the pen color of the first line
    data += b"\x00" * 22
    path = tmp_path / "odd.jwk"
    path.write_bytes(data)
    result = convert_jwk_file_to_ir(path)
    diagnostic = _one(result, "JWK_ATTRIBUTE_UNVERIFIED")
    assert diagnostic.severity == "warning"
    assert diagnostic.details["field"] == "pen_color"
    assert diagnostic.details["values"] == ["99"]
    assert result.document["entities"][0]["metadata"]["jww"]["pen_color"] == 1
    diagnostic = _one(result, "JWK_TRAILING_DATA")
    assert (diagnostic.severity, diagnostic.action) == ("warning", "skipped")
    assert diagnostic.details == {"byte_offset": 604, "byte_length": 22}
    assert len(result.document["entities"]) == 8


def test_every_code_the_importer_reports_is_in_the_catalog() -> None:
    for code in (
        "JWK_SYMBOL_COORDINATES",
        "JWK_DRAWING_SETTINGS_DEFAULTED",
        "JWK_TEXT_SIZED_FROM_BASELINE",
        "JWK_TEXT_WIDTH_FROM_PRESET",
        "JWK_IMAGE_REFERENCE_SKIPPED",
        "JWK_EMPTY_TEXT_SKIPPED",
        "JWK_ATTRIBUTE_UNVERIFIED",
        "JWK_TRAILING_DATA",
        "JWW_BLOCK_LIST_TRUNCATED",
    ):
        assert code in DIAGNOSTIC_CODES


def test_a_broken_symbol_is_an_importer_error(tmp_path: Path) -> None:
    data = (FIXTURES / "m50.jwk").read_bytes()
    truncated = tmp_path / "truncated.jwk"
    truncated.write_bytes(data[:500])
    with pytest.raises(ImporterError, match="invalid JWK at byte 500"):
        convert_jwk_file_to_ir(truncated)

    not_a_symbol = tmp_path / "key.jwk"
    not_a_symbol.write_text('{"kty": "RSA"}', encoding="utf-8")
    with pytest.raises(ImporterError, match="jw_cad\\(c\\)sym signature"):
        convert_jwk_file_to_ir(not_a_symbol)

    # An infinite coordinate in the first line record
    broken = bytearray(data)
    broken[400:404] = struct.pack("<f", float("inf"))
    path = tmp_path / "infinite.jwk"
    path.write_bytes(broken)
    with pytest.raises(ImporterError, match="non-finite"):
        convert_jwk_file_to_ir(path)

    with pytest.raises(OSError):
        convert_jwk_file_to_ir(tmp_path / "missing.jwk")


def test_the_document_can_stay_in_native_code() -> None:
    held = import_jwk_file(FIXTURES / "geom.jwk")
    document = held.document.to_dict()
    assert document == convert_jwk_file_to_ir(FIXTURES / "geom.jwk").document
    assert held.statistics["source_entity_counts"] == {
        "ARC": 1,
        "CIRCLE": 3,
        "LINE": 6,
        "POINT": 1,
        "TEXT": 1,
    }


def test_the_registry_the_cli_and_the_dxf_writer_take_a_symbol(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert detect_source_format("part.JWK") == "jwk"
    result = convert_file_to_ir(FIXTURES / "m50.jwk")
    assert result.document["source"]["format"] == "jwk"
    dxf = convert_ir_to_dxf_text(result.document, target_version="AC1024")
    assert "配管A12" in dxf.dxf_text
    assert not any(d.severity == "error" for d in dxf.diagnostics)

    output = tmp_path / "m50.json"
    assert main(["import", str(FIXTURES / "m50.jwk"), "-o", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["source"]["format"] == "jwk"
    renamed = tmp_path / "m50.sym"
    renamed.write_bytes((FIXTURES / "m50.jwk").read_bytes())
    explicit = tmp_path / "explicit.json"
    assert main(["import", str(renamed), "--format", "jwk", "-o", str(explicit)]) == 0
    assert json.loads(explicit.read_text(encoding="utf-8"))["source"]["format"] == "jwk"
    capsys.readouterr()
