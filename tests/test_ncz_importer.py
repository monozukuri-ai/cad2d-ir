from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import pytest

from cad2d_ir import convert_file_to_ir, detect_source_format, validate_ir
from cad2d_ir.cli import main
from cad2d_ir.diagnostics import DIAGNOSTIC_CODES
from cad2d_ir.importers import (
    ImporterError,
    ImportOptions,
    MissingOptionalDependencyError,
)
from cad2d_ir.importers.ncz import convert_ncz_file_to_ir, ncz_document_to_ir

# The colours of colour indices and the dash patterns come from ezncz.
ezncz = pytest.importorskip("ezncz")

# A drawing built for these tests: seven layers, one of them not displayed, and
# one entity of every kind (see tests/data/ncz/README.md).
FIXTURE = Path(__file__).parent / "data" / "ncz" / "plan.ncz"
FIXTURE_SHA256 = "55861af93afcae8a0911fccc2bcb0018b4e616efb9baf834c479551613fe3038"
E0, N0 = 500_000.0, 4_400_000.0


# ---------------------------------------------------------------------------
# Drawings built in the shape ezncz returns, without a file

_OFFSET = iter(range(1000, 100_000_000, 100))
_CLOSED = {"POLYGON", "RECTANGLE", "MAP_SHEET", "TRIANGLE", "CIRCLE"}


def _make(kind: str, values: dict[str, Any]) -> Any:
    instance = type(kind, (), {})()
    for name, value in values.items():
        setattr(instance, name, value)
    return instance


def entity(kind: str, *points: tuple[float, ...], **fields: Any) -> Any:
    """An entity of the ezncz type ``kind`` with the attributes ezncz gives it."""
    values: dict[str, Any] = {
        "type": kind,
        "offset": next(_OFFSET),
        "layer_id": 0,
        "style": ezncz.Style(
            color_index=fields.pop("color", 0),
            line_style=fields.pop("line_style", 0),
            width_factor=fields.pop("width_factor", None),
        ),
        "points": tuple(ezncz.Point3(*point) for point in points),
        "label": "",
        "class_name": None,
        "key": None,
        "closed": kind in _CLOSED,
    }
    values.update(fields)
    return _make(kind.title().replace("_", ""), values)


def line(start=(0.0, 0.0), end=(10.0, 0.0), **fields: Any) -> Any:
    return entity("LINE", start, end, **fields)


def text(value: str, at=(1.0, 2.0), **fields: Any) -> Any:
    values = {"text": value, "height": 2.0, "rotation": 0.0, "alignment": 76}
    values.update(fields)
    return entity("TEXT", at, **values)


def path(kind: str, *points: tuple[float, ...], **fields: Any) -> Any:
    values: dict[str, Any] = {}
    if kind in ("POLYLINE", "POLYGON"):
        values["filled"] = False
    values.update(fields)
    return entity(kind, *points, **values)


def insert(name: str, at=(0.0, 0.0), **fields: Any) -> Any:
    values = {"name": name, "rotation": 0.0, "scale_x": 1.0, "scale_y": 1.0}
    values.update(fields)
    return entity("INSERT", at, **values)


def layer(
    number: int,
    name: str,
    *,
    visible: bool | None = True,
    rgb: tuple[int, int, int] | None = None,
    color_index: int | None = None,
) -> Any:
    return ezncz.Layer(
        id=number,
        name=name,
        flags=0xFD if visible is not False else 0xFC,
        visible=visible,
        color_index=color_index,
        line_style=0,
        rgb=rgb,
    )


class Drawing:
    """The parts of an ``ezncz.Document`` the importer reads."""

    def __init__(
        self,
        entities: list[Any],
        *,
        layers: list[Any] | None = None,
        definitions: dict[str, list[Any]] | list[tuple[str, list[Any]]] | None = None,
        version: str | None = "8.5.0",
        projection_code: int | None = None,
        line_styles: tuple[Any, ...] = (),
        symbol_libraries: tuple[str, ...] = (),
        notes: tuple[str, ...] = (),
        viewport: Any = None,
    ) -> None:
        self._entities = entities
        self.layers = tuple(layers if layers is not None else [layer(0, "0")])
        pairs = (
            list(definitions.items())
            if isinstance(definitions, dict)
            else list(definitions or [])
        )
        self.definitions = tuple(
            _make("Definition", {"name": name}) for name, _ in pairs
        )
        members = [items for _, items in pairs]
        self.version = version
        empty = {f.name: None for f in dataclasses.fields(ezncz.Projection)}
        self.projection = ezncz.Projection(
            **{**empty, "projection_code": projection_code}
        )
        self.metadata = _make(
            "Metadata",
            {"line_styles": line_styles, "symbol_libraries": symbol_libraries},
        )
        self.header = _make("Header", {"viewport": viewport})
        self.diagnostics = tuple(_make("Diagnostic", {"code": code}) for code in notes)

        def decode(*, definition: int, strict: bool = False) -> list[Any]:
            if members[definition] is None:
                raise ezncz.NczError("definition cannot be read")
            return members[definition]

        self.catalog = _make("Catalog", {"decode": decode})

    def __iter__(self) -> Any:
        return iter(self._entities)

    @property
    def bounds(self) -> Any:
        points = [point for item in self._entities for point in item.points]
        if not points:
            return None
        return ezncz.Bounds(
            min(p.x for p in points),
            min(p.y for p in points),
            max(p.x for p in points),
            max(p.y for p in points),
        )


def convert(drawing: Any, **options: Any) -> Any:
    result = ncz_document_to_ir(drawing, options=ImportOptions(**options))
    validate_ir(result.document)
    return result


def one(*entities: Any, **options: Any) -> list[dict[str, Any]]:
    return convert(Drawing(list(entities)), **options).document["entities"]


def codes(result: Any) -> list[str]:
    return [diagnostic.code for diagnostic in result.diagnostics]


def diagnostic(result: Any, code: str) -> Any:
    (found,) = [item for item in result.diagnostics if item.code == code]
    return found


# ---------------------------------------------------------------------------
# The file


def test_fixture_is_the_file_these_tests_describe() -> None:
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256


def test_file_converts_in_map_coordinates() -> None:
    result = convert_ncz_file_to_ir(FIXTURE)
    document = result.document
    validate_ir(document)
    assert document["source"] == {
        "format": "ncz",
        "metadata": {"ncz": {"parser": "ezncz", "parser_version": ezncz.__version__}},
        "version": "8.5.0",
        "name": "plan.ncz",
        "sha256": FIXTURE_SHA256,
    }
    assert document["header"] == {
        "units": "m",
        "angle_unit": "deg",
        "coord_space": "world",
        "metadata": {
            "ncz": {
                "definitions": 2,
                "version": "8.5.0",
                "viewport": [E0 - 5, N0 - 5, E0 + 125, N0 + 85],
            }
        },
    }

    layers = document["tables"]["layers"]
    assert list(layers) == [
        "0",
        "PARSEL",
        "YAZI",
        "NOKTA",
        "YOL",
        "ESKİ DURUM",
        "PAFTA",
    ]
    # White and black are the colour that contrasts with the background.
    assert [entry["color"] for entry in layers.values()] == [
        7,
        "#FF0000",
        "#00FF00",
        "#FF00FF",
        "#0080FF",
        "#FB6B02",
        7,
    ]
    assert [
        name for name, entry in layers.items() if entry.get("visible") is False
    ] == ["ESKİ DURUM"]
    assert layers["ESKİ DURUM"]["metadata"] == {"ncz": {"id": 5, "flags": 0x1200FC}}
    assert document["tables"]["linetypes"] == {
        "CONTINUOUS": {"description": "Continuous line", "pattern_mm": []},
        "NCZ_LINE_1": {"description": "KESİK", "pattern_mm": [3.0, -1.0]},
    }

    entities = document["entities"]
    kinds = [(item["kind"], item["source"]["kind"], item["layer"]) for item in entities]
    assert kinds == [
        ("LWPOLYLINE", "MAP_SHEET", "PAFTA"),
        ("LWPOLYLINE", "POLYGON", "PARSEL"),
        ("LWPOLYLINE", "POLYGON", "PARSEL"),
        ("LWPOLYLINE", "POLYLINE", "YOL"),
        ("LINE", "LINE", "YOL"),
        ("LINE", "LINE", "YOL"),
        ("CIRCLE", "CIRCLE", "NOKTA"),
        ("ARC", "ARC", "YOL"),
        ("CIRCLE", "ARC", "NOKTA"),
        ("TEXT", "TEXT", "YAZI"),
        ("POINT", "POINT", "NOKTA"),
        ("POINT", "POINT", "NOKTA"),
        ("INSERT", "SYMBOL", "NOKTA"),
        ("INSERT", "SYMBOL", "NOKTA"),
        ("LWPOLYLINE", "RECTANGLE", "ESKİ DURUM"),
        ("LWPOLYLINE", "TRIANGLE", "ESKİ DURUM"),
        ("LWPOLYLINE", "CURVE", "YOL"),
        ("LWPOLYLINE", "CURVE", "YOL"),
        ("LWPOLYLINE", "CLOTHOID", "YOL"),
        ("INSERT", "INSERT", "NOKTA"),
        # The names of the point and of the two parcels, after the entities.
        ("TEXT", "POINT", "NOKTA"),
        ("TEXT", "POLYGON", "PARSEL"),
        ("TEXT", "POLYGON", "PARSEL"),
    ]
    assert len({item["id"] for item in entities}) == len(entities)

    sheet, parcel, repeated, road, red, plain = entities[:6]
    assert sheet["vertices"] == [
        [E0, N0],
        [E0 + 120, N0],
        [E0 + 120, N0 + 80],
        [E0, N0 + 80],
    ]
    assert sheet["closed"] is True
    assert sheet["metadata"] == {"ncz": {"label": "G22-B-07"}}
    assert parcel["metadata"] == {
        "ncz": {"label": "101/1", "class_name": "ADA", "key": "0101", "fill_mark": True}
    }
    # The first point stored again at the end is left out.
    assert repeated["closed"] is True and len(repeated["vertices"]) == 4
    assert repeated["metadata"]["ncz"] == {
        "label": "101/2",
        "class_name": "ADA",
        "key": "0102",
    }
    assert road["linetype"] == "NCZ_LINE_1" and road["closed"] is False
    assert road["vertices"] == [
        [E0 + 10, N0 + 55],
        [E0 + 60, N0 + 58],
        [E0 + 110, N0 + 55],
    ]
    assert red["color"] == "#FF0000" and "linetype" not in red
    assert red["p1"] == [E0 + 10, N0 + 50] and red["p2"] == [E0 + 110, N0 + 50]
    assert "color" not in plain and "linetype" not in plain

    circle, arc, full_turn, label, named, bare = entities[6:12]
    assert circle["center"] == [E0 + 30, N0 + 25] and circle["radius"] == 2.5
    assert (arc["start_angle"], arc["ccw"]) == (0.0, True)
    assert arc["end_angle"] == pytest.approx(math.degrees(1.5))
    assert full_turn["kind"] == "CIRCLE" and full_turn["radius"] == 4.0
    assert label["text"] == "İğde Sokağı" and label["height"] == 2.0
    assert label["rotation"] == pytest.approx(math.degrees(0.25))
    assert (label["halign"], label["valign"]) == ("left", "baseline")
    assert label["width_factor"] == 0.8
    assert named["position"] == [E0 + 10, N0 + 10]
    assert named["metadata"]["ncz"]["label"] == "N.1"
    assert named["metadata"]["ncz"]["elevation"] == pytest.approx(812.4)
    assert "metadata" not in bare

    first, second = entities[12:14]
    assert first["block"] == second["block"] == "NCZ_SYMBOL_1_300"
    assert first["scale"] == 3.0 and first["insert"] == [E0 + 90, N0 + 40]
    assert first["rotation"] == pytest.approx(math.degrees(0.2))
    blocks = document["tables"]["blocks"]
    assert list(blocks) == ["NCZ_SYMBOL_1_300", "KUYU"]
    symbol = blocks["NCZ_SYMBOL_1_300"]
    assert symbol["metadata"] == {
        "ncz": {
            "symbol": {
                "library": 1,
                "code": 300,
                "proxy": True,
                "library_name": "TESİS",
            }
        }
    }
    assert [(m["kind"], m["color"]) for m in symbol["entities"]] == [
        ("CIRCLE", 0),
        ("LINE", 0),
        ("LINE", 0),
    ]

    rectangle, triangle, piece, other, spiral, placed = entities[14:20]
    assert rectangle["vertices"] == [
        [E0 + 15, N0 + 15],
        [E0 + 25, N0 + 15],
        [E0 + 25, N0 + 22],
        [E0 + 15, N0 + 22],
    ]
    assert triangle["closed"] is True and len(triangle["vertices"]) == 3
    # The curve is cut where two flagged samples follow each other.
    assert piece["vertices"] == [
        [E0 + 10, N0 + 70],
        [E0 + 20, N0 + 72],
        [E0 + 30, N0 + 73],
    ]
    assert other["vertices"] == [
        [E0 + 40, N0 + 73],
        [E0 + 50, N0 + 72],
        [E0 + 60, N0 + 70],
    ]
    assert piece["source"]["id"] == other["source"]["id"] and piece["id"] != other["id"]
    assert spiral["approximation"] == {
        "method": "polyline",
        "source_kind": "CLOTHOID",
        "segments": len(spiral["vertices"]) - 1,
    }
    assert spiral["vertices"][0] == [E0 + 60, N0 + 70]
    assert placed["block"] == "KUYU" and placed["scale"] == [1.0, -2.0]
    assert placed["rotation"] == pytest.approx(math.degrees(0.5))
    assert blocks["KUYU"]["metadata"] == {"ncz": {"definition": 0}}
    assert [m["kind"] for m in blocks["KUYU"]["entities"]] == ["CIRCLE", "LINE"]

    point_name, first_name, second_name = entities[20:]
    assert point_name == {
        "id": point_name["id"],
        "kind": "TEXT",
        "layer": "NOKTA",
        # Centred above the point, a quarter of the height away.
        "insert": [E0 + 10, N0 + 10 + 0.375],
        "height": 1.5,
        "rotation": 0.0,
        "text": "N.1",
        "halign": "center",
        "valign": "baseline",
        "source": named["source"],
        "metadata": {"ncz": {"name_of": "point"}},
    }
    # Of block/parcel the parcel is written, in the middle of the parcel.
    assert (first_name["text"], second_name["text"]) == ("1", "2")
    assert first_name["insert"] == [E0 + 30, N0 + 25]
    assert second_name["insert"] == [E0 + 70, N0 + 25]
    for item, polygon in ((first_name, parcel), (second_name, repeated)):
        assert (item["halign"], item["valign"]) == ("center", "middle")
        assert item["height"] == 1.5 and item["layer"] == "PARSEL"
        assert item["source"] == polygon["source"]
        assert item["metadata"] == {"ncz": {"name_of": "area"}}

    assert result.statistics == {
        "source_format": "ncz",
        "producer_version": "8.5.0",
        "units": "m",
        "layers": 7,
        "hidden_layers": 1,
        "definitions": 2,
        "blocks": 2,
        "block_entities": 2,
        "source_records": 24,
        "elevated_entities": 3,
        "symbols": 2,
        "smart_objects": 1,
        "table_entries": 2,
        "fill_marks": 1,
        "names_drawn": 3,
        "names_already_text": 0,
        # The name of the map sheet and the label of the rectangle.
        "labels_not_drawn": 2,
        "converted_entities": 23,
        "converted_entity_counts": {
            "ARC": 1,
            "CIRCLE": 2,
            "INSERT": 3,
            "LINE": 2,
            "LWPOLYLINE": 9,
            "POINT": 2,
            "TEXT": 4,
        },
        "skipped_entities": 5,
        "skipped_entity_counts": {
            "SMART_OBJECT": 1,
            "SYMBOL": 1,
            "TABLE_ENTRY": 2,
            "TEXT": 1,
        },
    }
    found = {item.code: item for item in result.diagnostics}
    assert {code: (item.severity, item.action) for code, item in found.items()} == {
        "NCZ_UNITS_ASSUMED": ("info", "assumed"),
        "NCZ_HIDDEN_LAYERS": ("info", "normalized"),
        "NCZ_ELEVATION_DROPPED": ("warning", "projected"),
        "NCZ_SYMBOL_PROXY": ("warning", "approximated"),
        "NCZ_SMART_OBJECTS_SKIPPED": ("warning", "skipped"),
        "NCZ_TABLE_ENTRIES_SKIPPED": ("warning", "skipped"),
        "NCZ_NAMES_DRAWN": ("info", "converted"),
        "NCZ_LABELS_NOT_DRAWN": ("info", "skipped"),
        "NCZ_FILL_NOT_DRAWN": ("info", "approximated"),
        "NCZ_COLOR_UNMAPPED": ("info", "assumed"),
        "NCZ_LINE_STYLE_APPROXIMATED": ("info", "approximated"),
        "NCZ_DEGENERATE_SKIPPED": ("info", "skipped"),
        "NCZ_DEFINITIONS_NOT_PLACED": ("info", "skipped"),
        "NCZ_READER_NOTES": ("info", "normalized"),
    }
    assert found["NCZ_HIDDEN_LAYERS"].details == {
        "count": 1,
        "entities": 2,
        "layers": ["ESKİ DURUM"],
    }
    assert found["NCZ_ELEVATION_DROPPED"].details == {"count": 3}
    assert found["NCZ_SYMBOL_PROXY"].details == {"count": 2, "kinds": 1}
    assert found["NCZ_SMART_OBJECTS_SKIPPED"].details == {
        "count": 1,
        "owners": {"unnamed": 1},
    }
    assert found["NCZ_NAMES_DRAWN"].details == {
        "points": 1,
        "areas": 2,
        "parcel_part": 2,
        "already_text": 0,
        "height": 1.5,
    }
    assert found["NCZ_LABELS_NOT_DRAWN"].details == {"points": 0, "paths": 2}
    assert found["NCZ_COLOR_UNMAPPED"].details == {"count": 1, "indices": {"248": 1}}
    assert found["NCZ_LINE_STYLE_APPROXIMATED"].details == {
        "count": 1,
        "styles": {"2": 1},
    }
    assert found["NCZ_DEGENERATE_SKIPPED"].details == {
        "count": 2,
        "kinds": {"SYMBOL": 1, "TEXT": 1},
    }
    assert found["NCZ_DEFINITIONS_NOT_PLACED"].details == {"count": 1}
    assert found["NCZ_READER_NOTES"].details == {
        "count": 1,
        "codes": {"unplaced_table": 1},
    }


def test_file_without_entity_provenance() -> None:
    result = convert_ncz_file_to_ir(
        FIXTURE, options=ImportOptions(entity_provenance=False)
    )
    document = result.document
    members = [
        member
        for block in document["tables"]["blocks"].values()
        for member in block["entities"]
    ]
    for item in [*document["entities"], *members]:
        assert "source" not in item and "metadata" not in item
    # Layers, blocks and the drawing keep what they state about the file.
    assert document["tables"]["layers"]["PARSEL"]["metadata"]["ncz"]["id"] == 1
    assert (
        "symbol" in document["tables"]["blocks"]["NCZ_SYMBOL_1_300"]["metadata"]["ncz"]
    )
    assert document["source"]["sha256"] == FIXTURE_SHA256
    assert result.statistics["converted_entities"] == 23
    # The names are texts like any other.
    assert [item["text"] for item in document["entities"][20:]] == ["N.1", "1", "2"]


def test_drawing_of_an_older_netcad_shows_every_layer(tmp_path: Path) -> None:
    data = FIXTURE.read_bytes()
    assert data.count(b"\x058.5.0") == 1
    older = tmp_path / "older.ncz"
    older.write_bytes(data.replace(b"\x058.5.0", b"\x057.6.0"))
    result = convert_ncz_file_to_ir(older)
    layers = result.document["tables"]["layers"]
    assert all("visible" not in entry for entry in layers.values())
    assert layers["ESKİ DURUM"]["metadata"]["ncz"]["flags"] == 0x1200FC
    assert result.statistics["hidden_layers"] == 0
    assert result.statistics["producer_version"] == "7.6.0"
    assert "NCZ_HIDDEN_LAYERS" not in codes(result)
    state = diagnostic(result, "NCZ_LAYER_STATE_UNKNOWN")
    assert (state.severity, state.action) == ("info", "assumed")
    assert "Netcad 7.6.0" in state.message and state.details == {"layers": 7}


def test_registry_and_api_read_the_file(tmp_path: Path) -> None:
    for name in ("plan.ncz", "PLAN.NCZ"):
        assert detect_source_format(name) == "ncz"
    result = convert_file_to_ir(FIXTURE, entity_provenance=False)
    assert result.statistics["source_format"] == "ncz"
    assert all("source" not in item for item in result.document["entities"])
    # A copy under a name without a suffix is read when the format is given.
    copy = tmp_path / "upload"
    copy.write_bytes(FIXTURE.read_bytes())
    named = convert_ncz_file_to_ir(copy, source_name="imar planı.ncz")
    assert named.document["source"]["name"] == "imar planı.ncz"
    assert convert_file_to_ir(copy, source_format="ncz").document["entities"]


def test_cli_imports_the_file(tmp_path: Path) -> None:
    output = tmp_path / "out.json"
    assert main(["import", str(FIXTURE), "--format", "ncz", "-o", str(output)]) == 0
    document = json.loads(output.read_text(encoding="utf-8"))
    assert document["source"]["format"] == "ncz"
    assert "PARSEL" in document["tables"]["layers"]


def test_read_limits_and_failures(tmp_path: Path) -> None:
    with pytest.raises(ImporterError, match="exceeds a read limit"):
        convert_ncz_file_to_ir(FIXTURE, limits=ezncz.ParseLimits(max_blocks=3))
    other = tmp_path / "other.ncz"
    other.write_bytes(b"not a drawing")
    with pytest.raises(ImporterError, match="Failed to read NCZ file"):
        convert_ncz_file_to_ir(other)
    with pytest.raises(ImporterError, match="Failed to read NCZ file"):
        convert_ncz_file_to_ir(tmp_path / "missing.ncz")


def test_missing_dependency_names_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "ezncz", None)
    with pytest.raises(MissingOptionalDependencyError, match=r"cad2d-ir\[ncz\]"):
        convert_ncz_file_to_ir(FIXTURE)


def test_every_code_of_the_adapter_is_in_the_catalog() -> None:
    source = Path(sys.modules[ncz_document_to_ir.__module__].__file__).read_text(
        encoding="utf-8"
    )
    catalog = {code for code in DIAGNOSTIC_CODES if code.startswith("NCZ_")}
    assert len(catalog) == 20
    for code in catalog:
        assert f'"{code}"' in source
        assert DIAGNOSTIC_CODES[code].adapter == "NCZ import"


# ---------------------------------------------------------------------------
# Layers


def test_layers_keep_names_and_the_stored_state() -> None:
    drawing = Drawing(
        [
            line(layer_id=0),
            line(layer_id=1),
            line(layer_id=3),
            # A layer that the layer table does not hold.
            line(layer_id=9),
        ],
        layers=[
            layer(0, "Yol"),
            layer(1, "YOL", visible=False, color_index=4),
            layer(2, "", color_index=200),
            layer(3, "yol\x00", rgb=(1, 2, 3)),
        ],
    )
    result = convert(drawing)
    layers = result.document["tables"]["layers"]
    # Names that differ only in case, and a name that is empty.
    assert list(layers) == ["Yol", "YOL (2)", "Layer_2", "yol (3)", "Layer_9"]
    assert [entry["color"] for entry in layers.values()] == [
        7,
        "#FF0000",
        7,
        "#010203",
        7,
    ]
    assert [entry.get("visible", True) for entry in layers.values()] == [
        True,
        False,
        True,
        True,
        True,
    ]
    assert layers["Layer_9"]["metadata"] == {"ncz": {"id": 9}}
    assert [item["layer"] for item in result.document["entities"]] == [
        "Yol",
        "YOL (2)",
        "yol (3)",
        "Layer_9",
    ]
    hidden = diagnostic(result, "NCZ_HIDDEN_LAYERS")
    assert hidden.details == {"count": 1, "entities": 1, "layers": ["YOL (2)"]}
    assert "NCZ_LAYER_STATE_UNKNOWN" not in codes(result)


def test_drawing_that_would_show_nothing_shows_every_layer() -> None:
    layers = [
        layer(0, "A", visible=False),
        layer(1, "B", visible=False),
        layer(2, "C"),
    ]
    result = convert(Drawing([line(layer_id=0), line(layer_id=1)], layers=layers))
    assert all(
        "visible" not in entry for entry in result.document["tables"]["layers"].values()
    )
    assert result.statistics["hidden_layers"] == 0
    shown = diagnostic(result, "NCZ_ALL_LAYERS_HIDDEN")
    assert (shown.severity, shown.action) == ("warning", "assumed")
    assert shown.details == {"count": 2}
    assert "NCZ_HIDDEN_LAYERS" not in codes(result)

    # One entity on a displayed layer is enough to keep the stored state.
    kept = convert(Drawing([line(layer_id=0), line(layer_id=2)], layers=layers))
    assert kept.statistics["hidden_layers"] == 2
    assert "NCZ_ALL_LAYERS_HIDDEN" not in codes(kept)
    # Hidden layers without geometry do not make a drawing empty.
    empty = convert(Drawing([], layers=layers))
    assert empty.statistics["hidden_layers"] == 2
    assert "NCZ_ALL_LAYERS_HIDDEN" not in codes(empty)


def test_layer_state_that_the_reader_does_not_tell() -> None:
    layers = [layer(0, "A", visible=None), layer(1, "B", visible=None)]
    result = convert(Drawing([line()], layers=layers, version=None))
    assert result.statistics["hidden_layers"] == 0
    assert "not named" in diagnostic(result, "NCZ_LAYER_STATE_UNKNOWN").message
    assert "version" not in result.document["source"]
    assert "version" not in result.document["header"]["metadata"]["ncz"]


# ---------------------------------------------------------------------------
# Units and what the file states about itself


def test_coordinates_in_degrees_have_no_length_unit() -> None:
    small = [line((28.26, 41.05), (28.50, 41.25))]
    # A drawing of a few units inside the range of longitudes and latitudes.
    for code in (None, 0):
        result = convert(Drawing(small, projection_code=code))
        assert result.document["header"]["units"] == "unitless"
        degrees = diagnostic(result, "NCZ_GEOGRAPHIC_COORDINATES")
        assert (degrees.severity, degrees.action) == ("warning", "assumed")
        assert "NCZ_UNITS_ASSUMED" not in codes(result)
    # The file says that its projection is geographic.
    stated = convert(Drawing([line((100.0, 20.0), (160.0, 80.0))], projection_code=1))
    assert stated.document["header"]["units"] == "unitless"
    # A projected drawing, a larger one and one outside that range are metres.
    for drawing in (
        Drawing(small, projection_code=3),
        Drawing([line((0.0, 0.0), (120.0, 80.0))]),
        Drawing([line((1000.0, 2000.0), (1001.0, 2001.0))]),
        Drawing([]),
    ):
        result = convert(drawing)
        assert result.document["header"]["units"] == "m"
        assert result.statistics["units"] == "m"
        assert "NCZ_UNITS_ASSUMED" in codes(result)


def test_projection_fields_are_repeated_as_stated() -> None:
    drawing = Drawing([line()], viewport=ezncz.Bounds(0.0, 1.0, 2.0, 3.0))
    drawing.projection = dataclasses.replace(
        drawing.projection,
        projection_code=3,
        datum_code=1,
        zone=30,
        central_meridian=float("nan"),
        tiled_epsg=7932,
    )
    metadata = convert(drawing).document["header"]["metadata"]["ncz"]
    assert metadata == {
        "definitions": 0,
        "version": "8.5.0",
        "projection": {
            "projection_code": 3,
            "datum_code": 1,
            "zone": 30,
            "tiled_epsg": 7932,
            "projection_name": "TM 3°",
            "datum_name": "ITRF",
        },
        "viewport": [0.0, 1.0, 2.0, 3.0],
    }
    assert (
        "projection"
        not in convert(Drawing([line()])).document["header"]["metadata"]["ncz"]
    )


def test_reader_notes_are_counted_by_kind() -> None:
    result = convert(
        Drawing([line()], notes=("count_mismatch", "extreme_z", "extreme_z"))
    )
    notes = diagnostic(result, "NCZ_READER_NOTES")
    assert notes.details == {"count": 3, "codes": {"count_mismatch": 1, "extreme_z": 2}}


# ---------------------------------------------------------------------------
# Entities


def test_colours_and_line_styles() -> None:
    dashed = ezncz.LineStyle("KESİK", "", 2, (3.0, -1.0))
    mixed = ezncz.LineStyle("ÖZEL", "", 4, (5.0, -1.0, 0.0, -1.0))
    drawing = Drawing(
        [
            line(color=1),
            line(color=16),
            line(color=15),
            line(color=9, line_style=1),
            line(color=199, line_style=2),
            line(color=199, line_style=7),
            line(),
            # A text has no line type.
            text("A", line_style=1),
        ],
        layers=[layer(0, "L", rgb=(10, 20, 30), color_index=9)],
        line_styles=(ezncz.LineStyle("", "", 0, ()), dashed, mixed),
    )
    result = convert(drawing)
    blue, black, white, own, unknown, outside, plain, label = result.document[
        "entities"
    ]
    assert blue["color"] == "#0000FF"
    assert black["color"] == white["color"] == 7
    # The colour that the layer table of the drawing gives the index.
    assert own["color"] == "#0A141E" and own["linetype"] == "NCZ_LINE_1"
    for item in (unknown, outside, plain, label):
        assert "color" not in item and "linetype" not in item
    assert result.document["tables"]["linetypes"]["NCZ_LINE_1"] == {
        "description": "KESİK",
        "pattern_mm": [3.0, -1.0],
    }
    assert diagnostic(result, "NCZ_COLOR_UNMAPPED").details == {
        "count": 2,
        "indices": {"199": 2},
    }
    assert diagnostic(result, "NCZ_LINE_STYLE_APPROXIMATED").details == {
        "count": 2,
        "styles": {"2": 1, "7": 1},
    }


def test_circles_arcs_and_entities_without_an_extent() -> None:
    def arc(start: float, end: float, radius: float = 5.0) -> Any:
        sweep = (end - start) % math.tau
        if abs(end - start) >= math.tau:
            sweep = math.tau
        return entity(
            "ARC",
            (1.0, 2.0),
            radius=radius,
            start_angle=start,
            end_angle=end,
            sweep=sweep,
        )

    result = convert(
        Drawing(
            [
                arc(math.pi / 2, math.pi),
                arc(math.pi, math.pi / 2),
                arc(0.0, math.tau),
                arc(1.0, 1.0),
                arc(0.0, 1.0, radius=0.0),
                entity("CIRCLE", (0.0, 0.0), radius=0.0),
                text("  "),
                text("A", height=0.0),
                entity("SYMBOL", (0.0, 0.0), size=0.0, rotation=0.0, code=1, library=0),
                path("POLYLINE", (0.0, 0.0)),
            ]
        )
    )
    quarter, rest, full = result.document["entities"]
    assert (quarter["start_angle"], quarter["end_angle"]) == pytest.approx(
        (90.0, 180.0)
    )
    assert (rest["start_angle"], rest["end_angle"]) == pytest.approx((180.0, 90.0))
    assert quarter["ccw"] is rest["ccw"] is True
    assert full == {**full, "kind": "CIRCLE", "center": [1.0, 2.0], "radius": 5.0}
    assert diagnostic(result, "NCZ_DEGENERATE_SKIPPED").details == {
        "count": 7,
        "kinds": {"ARC": 2, "CIRCLE": 1, "POLYLINE": 1, "SYMBOL": 1, "TEXT": 2},
    }
    assert result.statistics["skipped_entities"] == 7


def test_text_keeps_its_stored_corner() -> None:
    upright, turned, narrow = one(
        text("Ada\x01101", alignment=77),
        text("B", rotation=-math.pi / 2, alignment=82),
        text("C", width_factor=0.5),
    )
    # Control characters do not reach the drawing.
    assert upright["text"] == "Ada 101" and upright["insert"] == [1.0, 2.0]
    assert upright["rotation"] == 0.0 and "width_factor" not in upright
    assert turned["rotation"] == pytest.approx(270.0)
    for item in (upright, turned, narrow):
        assert (item["halign"], item["valign"]) == ("left", "baseline")
    assert narrow["width_factor"] == 0.5
    # A width factor outside the usable range is not applied.
    (wide,) = one(text("D", width_factor=500.0))
    assert "width_factor" not in wide


def test_paths_and_the_gaps_of_a_sampled_curve() -> None:
    square = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
    curve = [(float(i), 0.0) for i in range(8)]
    result = convert(
        Drawing(
            [
                path("POLYGON", *square, filled=True, label="12/3"),
                path("POLYGON", *square, square[0]),
                path("POLYLINE", *square[:3], filled=True),
                # Gaps after the second and after the fifth sample.
                entity("CURVE", *curve, vertex_flags=(0, 1, 1, 0, 1, 1, 0, 0)),
                # A closed curve without a gap.
                entity("CURVE", *square, square[0], vertex_flags=(0,) * 5, closed=True),
                # A gap that leaves one sample alone.
                entity("CURVE", *curve[:3], vertex_flags=(1, 1, 0)),
            ]
        )
    )
    marked, repeated, opened, a, b, c, ring, tail, name = result.document["entities"]
    assert marked["closed"] is True and marked["metadata"]["ncz"]["fill_mark"] is True
    assert repeated["closed"] is True and len(repeated["vertices"]) == 4
    # The mark of a path that is not closed is not a fill.
    assert opened["closed"] is False and "metadata" not in opened
    assert [len(item["vertices"]) for item in (a, b, c)] == [2, 3, 3]
    assert a["vertices"][-1] == [1.0, 0.0] and b["vertices"][0] == [2.0, 0.0]
    assert ring["closed"] is True and len(ring["vertices"]) == 4
    assert tail["vertices"] == [[1.0, 0.0], [2.0, 0.0]]
    assert diagnostic(result, "NCZ_FILL_NOT_DRAWN").details == {"count": 1}
    # The name of the marked polygon, after the entities.
    assert (name["kind"], name["text"], name["insert"]) == ("TEXT", "3", [2.0, 2.0])
    assert "NCZ_LABELS_NOT_DRAWN" not in codes(result)


# ---------------------------------------------------------------------------
# Names of points and areas


def test_names_of_points_and_areas_are_written() -> None:
    # An L: the horizontal line through the middle of its height (y = 30) runs
    # inside it from x = 0 to x = 20, away from its centre of gravity.
    ell = [
        (0.0, 0.0),
        (60.0, 0.0),
        (60.0, 20.0),
        (20.0, 20.0),
        (20.0, 60.0),
        (0.0, 60.0),
    ]
    # A U: the line (y = 20) runs inside it twice, 10 and 30 long.
    you = [
        (100.0, 0.0),
        (160.0, 0.0),
        (160.0, 40.0),
        (130.0, 40.0),
        (130.0, 10.0),
        (110.0, 10.0),
        (110.0, 40.0),
        (100.0, 40.0),
    ]
    result = convert(
        Drawing(
            [
                path("POLYGON", *ell, label="104/7", layer_id=1),
                path("POLYGON", *you, label=" K12 ", color=4),
                # The first point stored again at the end, and more than one "/".
                path("POLYGON", *ell[:3], ell[0], label="5/6/7"),
                entity("POINT", (200.0, 50.0, 12.0), label="P.1", layer_id=1),
                # A name of blanks is no name.
                entity("POINT", (210.0, 50.0), label="\x01 "),
                entity("POINT", (220.0, 50.0), label="2", color=248),
            ],
            layers=[layer(0, "0"), layer(1, "ADA", visible=False, rgb=(0, 0, 255))],
        )
    )
    entities = result.document["entities"]
    assert [item["kind"] for item in entities] == [
        "LWPOLYLINE",
        "LWPOLYLINE",
        "LWPOLYLINE",
        "POINT",
        "POINT",
        "POINT",
        "TEXT",
        "TEXT",
        "TEXT",
        "TEXT",
        "TEXT",
    ]
    first, second, areas = entities[6], entities[7], entities[8:]
    # Names of points: centred above the point, on the layer of the point.
    assert (first["text"], first["insert"]) == ("P.1", [200.0, 50.375])
    assert (first["halign"], first["valign"]) == ("center", "baseline")
    assert first["layer"] == "ADA" and "color" not in first
    assert first["source"]["kind"] == "POINT"
    # A colour index without a known colour is the colour of the layer; the
    # point is counted for it once, not again for its name.
    assert (second["text"], second["insert"]) == ("2", [220.0, 50.375])
    assert "color" not in second
    assert diagnostic(result, "NCZ_COLOR_UNMAPPED").details["count"] == 1
    # Names of areas: on the horizontal line through the middle of the height,
    # in the middle of the longest stretch inside the area.
    assert [(item["text"], item["insert"]) for item in areas] == [
        ("7", [10.0, 30.0]),
        ("K12", [145.0, 20.0]),
        # A triangle: from the slanted side (x = 30) to the upright one.
        ("5/6/7", [45.0, 10.0]),
    ]
    for item in areas:
        assert (item["halign"], item["valign"]) == ("center", "middle")
        assert item["height"] == 1.5 and item["rotation"] == 0.0
        assert item["metadata"] == {"ncz": {"name_of": "area"}}
    assert areas[0]["layer"] == "ADA" and "color" not in areas[0]
    # A name takes the colour of what it names.
    assert areas[1]["layer"] == "0" and areas[1]["color"] == "#FF0000"
    # The whole name stays with the polygon.
    assert entities[0]["metadata"]["ncz"]["label"] == "104/7"

    names = diagnostic(result, "NCZ_NAMES_DRAWN")
    assert (names.severity, names.action) == ("info", "converted")
    assert names.details == {
        "points": 2,
        "areas": 3,
        "parcel_part": 1,
        "already_text": 0,
        "height": 1.5,
    }
    assert "NCZ_LABELS_NOT_DRAWN" not in codes(result)
    assert result.statistics["names_drawn"] == 5
    assert result.statistics["converted_entity_counts"]["TEXT"] == 5
    # The names of a layer that is not displayed are on that layer.
    hidden = diagnostic(result, "NCZ_HIDDEN_LAYERS")
    assert hidden.details == {"count": 1, "entities": 4, "layers": ["ADA"]}

    plain = convert(
        Drawing([path("POLYGON", *ell, label="104/7")]), entity_provenance=False
    ).document["entities"]
    assert plain[1]["text"] == "7"
    assert "source" not in plain[1] and "metadata" not in plain[1]


def test_name_that_is_a_text_already_is_not_written_again() -> None:
    square = [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)]
    east = [(x + 50.0, y) for x, y in square]
    north = [(x, y + 50.0) for x, y in square]
    far = [(x + 50.0, y + 50.0) for x, y in square]
    result = convert(
        Drawing(
            [
                # The whole name as a text inside the parcel.
                path("POLYGON", *square, label="101/1"),
                text("101/1", (5.0, 30.0)),
                # The parcel alone as a text inside the parcel.
                path("POLYGON", *east, label="101/2"),
                text(" 2 ", (60.0, 5.0)),
                # The same text outside the parcel does not count.
                path("POLYGON", *north, label="101/3"),
                text("3", (45.0, 60.0)),
                # Another text inside the parcel does not count.
                path("POLYGON", *far, label="101/4"),
                text("Park", (60.0, 60.0)),
                # The number of a point as a text beside it, and too far away.
                entity("POINT", (100.0, 0.0), label="18"),
                text("18", (101.0, 3.0)),
                entity("POINT", (100.0, 50.0), label="19"),
                text("19", (100.0, 56.5)),
            ]
        )
    )
    written = [
        (item["text"], item["insert"])
        for item in result.document["entities"]
        if (item.get("metadata") or {}).get("ncz", {}).get("name_of")
    ]
    assert written == [
        ("19", [100.0, 50.375]),
        ("3", [20.0, 70.0]),
        ("4", [70.0, 70.0]),
    ]
    assert diagnostic(result, "NCZ_NAMES_DRAWN").details == {
        "points": 1,
        "areas": 2,
        "parcel_part": 2,
        "already_text": 3,
        "height": 1.5,
    }
    assert result.statistics["names_already_text"] == 3

    # Where every name is a text already, the note still says so.
    only = convert(
        Drawing([path("POLYGON", *square, label="7"), text("7", (5.0, 5.0))])
    )
    assert len(only.document["entities"]) == 2
    assert diagnostic(only, "NCZ_NAMES_DRAWN").details["already_text"] == 1


def test_names_that_are_the_same_string_are_told_apart_by_place() -> None:
    """Parcel 1 of every block: the texts of one string are searched by place."""
    square = [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)]
    items = []
    for block in range(12):
        ring = [(x + 50.0 * block, y) for x, y in square]
        items.append(path("POLYGON", *ring, label=f"{100 + block}/1"))
        # Every other parcel has its number as a text; on the edge counts too
        # in x, and a text above the parcel does not count.
        if block % 2 == 0:
            items.append(text("1", (50.0 * block, 20.0)))
        else:
            items.append(text("1", (50.0 * block + 20.0, 45.0)))
        items.append(entity("POINT", (50.0 * block, -20.0), label="K"))
        if block % 3 == 0:
            items.append(text("K", (50.0 * block + 6.0, -20.0)))
    result = convert(Drawing(items))
    written = [
        (item["text"], item["insert"])
        for item in result.document["entities"]
        if (item.get("metadata") or {}).get("ncz", {}).get("name_of")
    ]
    # Points first (those without a text within four heights), then areas.
    assert written == [
        *[("K", [50.0 * block, -19.625]) for block in range(12) if block % 3],
        *[("1", [50.0 * block + 20.0, 20.0]) for block in range(1, 12, 2)],
    ]
    assert diagnostic(result, "NCZ_NAMES_DRAWN").details == {
        "points": 8,
        "areas": 6,
        "parcel_part": 6,
        "already_text": 10,
        "height": 1.5,
    }


def test_labels_whose_place_is_not_known_are_not_drawn() -> None:
    square = [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)]
    result = convert(
        Drawing(
            [
                path("POLYLINE", *square[:3], label="Yol"),
                path("RECTANGLE", *square, label="Bina"),
                path("MAP_SHEET", *square, label="G22"),
                # Two points of a polygon are not an area.
                path("POLYGON", *square[:2], label="1"),
                insert("Parsel"),
            ],
            definitions={
                "Parsel": [
                    path("POLYGON", *square, label="101/1"),
                    entity("POINT", (1.0, 1.0), label="P.1"),
                ]
            },
        )
    )
    assert [item["kind"] for item in result.document["entities"]] == [
        "LWPOLYLINE",
        "LWPOLYLINE",
        "LWPOLYLINE",
        "LWPOLYLINE",
        "INSERT",
    ]
    block = result.document["tables"]["blocks"]["Parsel"]
    assert [item["kind"] for item in block["entities"]] == ["LWPOLYLINE", "POINT"]
    assert "NCZ_NAMES_DRAWN" not in codes(result)
    left = diagnostic(result, "NCZ_LABELS_NOT_DRAWN")
    assert (left.severity, left.action) == ("info", "skipped")
    assert left.details == {"points": 1, "paths": 5}
    assert result.statistics["labels_not_drawn"] == 6
    assert result.statistics["names_drawn"] == 0


def test_height_of_names_in_a_small_drawing_and_in_degrees() -> None:
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0)]
    # A name is not higher than a twentieth of the larger side of the drawing.
    (_, small) = one(path("POLYGON", *square, label="1"))
    assert small["height"] == 0.5 and small["insert"] == [5.0, 4.0]
    # One point: the drawing has no size, and the name its usual height.
    (_, alone) = one(entity("POINT", (3.0, 4.0), label="P"))
    assert alone["height"] == 1.5 and alone["insert"] == [3.0, 4.375]

    # In degrees a height in drawing units has no meaning: a hundredth of the
    # larger side of the drawing.
    degrees = convert(
        Drawing(
            [
                entity("POINT", (28.0, 41.0), label="A"),
                entity("POINT", (28.5, 41.2), label="B"),
            ],
            projection_code=1,
        )
    )
    names = degrees.document["entities"][2:]
    assert [item["height"] for item in names] == [0.005, 0.005]
    assert names[0]["insert"] == [28.0, pytest.approx(41.00125)]
    assert diagnostic(degrees, "NCZ_NAMES_DRAWN").details["height"] == 0.005
    # Without a size there is no height to give.
    single = convert(
        Drawing([entity("POINT", (28.0, 41.0), label="A")], projection_code=1)
    )
    assert [item["kind"] for item in single.document["entities"]] == ["POINT"]
    assert diagnostic(single, "NCZ_LABELS_NOT_DRAWN").details == {
        "points": 1,
        "paths": 0,
    }


def test_inserts_of_definitions() -> None:
    inner = [entity("CIRCLE", (0.0, 0.0), radius=1.0)]
    drawing = Drawing(
        [
            insert("Dış", (5.0, 6.0), rotation=math.pi, scale_x=2.0, scale_y=-2.0),
            insert("Dış", (7.0, 8.0)),
            insert("İç"),
            # A definition that places itself through another one.
            insert("Halka"),
            # Not usable: unknown, named twice, unreadable, without a scale.
            insert("Yok"),
            insert("Çift"),
            insert("Bozuk"),
            insert("İç", scale_x=0.0),
        ],
        definitions=[
            ("İç", inner),
            ("Dış", [insert("İç", (1.0, 0.0)), line()]),
            ("Çift", []),
            ("Çift", []),
            ("Halka", [insert("Zincir")]),
            ("Zincir", [insert("Halka")]),
            ("Bozuk", None),
            ("Kullanılmayan", [line()]),
        ],
    )
    result = convert(drawing, strict=False)
    entities = result.document["entities"]
    assert [item["block"] for item in entities] == ["Dış", "Dış", "İç", "Halka"]
    assert entities[0]["scale"] == [2.0, -2.0]
    assert entities[0]["rotation"] == pytest.approx(180.0)
    blocks = result.document["tables"]["blocks"]
    # Definitions that place each other are built up to the repetition: the
    # insert that closes the ring is left out.
    assert list(blocks) == ["İç", "Dış", "Zincir", "Halka"]
    assert [item["kind"] for item in blocks["Dış"]["entities"]] == ["INSERT", "LINE"]
    assert blocks["Dış"]["entities"][0]["block"] == "İç"
    assert blocks["Halka"]["entities"][0]["block"] == "Zincir"
    assert blocks["Zincir"]["entities"] == []
    ids = [item["id"] for item in entities] + [
        member["id"] for block in blocks.values() for member in block["entities"]
    ]
    assert len(set(ids)) == len(ids)
    # Four inserts of the model space and the one that closes the ring.
    assert diagnostic(result, "NCZ_INSERT_UNRESOLVED").details == {"count": 5}
    # Of the eight definitions, four became blocks.
    assert diagnostic(result, "NCZ_DEFINITIONS_NOT_PLACED").details == {"count": 4}
    assert result.statistics["source_records"] == 8
    assert result.statistics["converted_entity_counts"] == {"INSERT": 4}
    # An insert and a line in one block, a circle and an insert in two others.
    assert result.statistics["block_entities"] == 4
    with pytest.raises(ImporterError, match="definition"):
        convert(drawing, strict=True)


def test_symbols_share_a_block_per_library_and_code() -> None:
    def symbol(code: int, library: int, **fields: Any) -> Any:
        values = {"size": 2.0, "rotation": 0.0, "code": code, "library": library}
        values.update(fields)
        return entity("SYMBOL", (3.0, 4.0), **values)

    result = convert(
        Drawing(
            [symbol(7, 0), symbol(7, 0, color=4), symbol(7, 5), symbol(8, 0)],
            symbol_libraries=("NOKTA",),
        )
    )
    entities = result.document["entities"]
    assert [item["block"] for item in entities] == [
        "NCZ_SYMBOL_0_7",
        "NCZ_SYMBOL_0_7",
        "NCZ_SYMBOL_5_7",
        "NCZ_SYMBOL_0_8",
    ]
    assert entities[1]["color"] == "#FF0000" and entities[0]["scale"] == 2.0
    blocks = result.document["tables"]["blocks"]
    assert (
        blocks["NCZ_SYMBOL_0_7"]["metadata"]["ncz"]["symbol"]["library_name"] == "NOKTA"
    )
    # A library that the file does not list has no name.
    assert blocks["NCZ_SYMBOL_5_7"]["metadata"]["ncz"]["symbol"] == {
        "library": 5,
        "code": 7,
        "proxy": True,
    }
    assert diagnostic(result, "NCZ_SYMBOL_PROXY").details == {"count": 4, "kinds": 3}


def test_what_is_left_out_is_counted() -> None:
    result = convert(
        Drawing(
            [
                entity("SMART_OBJECT", (0.0, 0.0), owner="Lejant"),
                entity("SMART_OBJECT", (0.0, 0.0), owner=None),
                entity("SMART_OBJECT", (0.0, 0.0), owner=None),
                entity("TABLE_ENTRY", text="hücre"),
                entity("UNKNOWN", (0.0, 0.0), reason="type 99"),
                entity("POINT", (1.0, 2.0, 30.0), label="N.7"),
            ]
        ),
        strict=False,
    )
    # The point and its name.
    assert [item["kind"] for item in result.document["entities"]] == ["POINT", "TEXT"]
    assert diagnostic(result, "NCZ_SMART_OBJECTS_SKIPPED").details == {
        "count": 3,
        "owners": {"Lejant": 1, "unnamed": 2},
    }
    assert diagnostic(result, "NCZ_TABLE_ENTRIES_SKIPPED").details == {"count": 1}
    unknown = diagnostic(result, "NCZ_UNKNOWN_RECORDS_SKIPPED")
    assert (unknown.severity, unknown.details) == ("warning", {"count": 1})
    assert diagnostic(result, "NCZ_ELEVATION_DROPPED").details == {"count": 1}
    assert result.statistics["skipped_entity_counts"] == {
        "SMART_OBJECT": 3,
        "TABLE_ENTRY": 1,
        "UNKNOWN": 1,
    }


def test_entity_that_cannot_be_converted() -> None:
    broken = line((0.0, 0.0), (float("inf"), 0.0))
    with pytest.raises(ImporterError, match="Failed to convert NCZ LINE at offset"):
        convert(Drawing([broken]))
    result = convert(Drawing([line(), broken, line()]), strict=False)
    assert len(result.document["entities"]) == 2
    failed = diagnostic(result, "NCZ_ENTITY_CONVERSION_FAILED")
    assert (failed.severity, failed.action) == ("error", "skipped")
    assert failed.source_kind == "LINE" and failed.source_id == str(broken.offset)
    assert result.statistics["skipped_entity_counts"] == {"LINE": 1}

    # Many failures are listed up to a number, with the total after them.
    many = [line((0.0, 0.0), (float("nan"), 0.0)) for _ in range(25)]
    flood = convert(Drawing([*many, line()]), strict=False)
    listed = [
        item
        for item in flood.diagnostics
        if item.code == "NCZ_ENTITY_CONVERSION_FAILED"
    ]
    assert len(listed) == 21
    assert listed[-1].details == {"count": 25, "listed": 20}
    assert len(flood.document["entities"]) == 1
