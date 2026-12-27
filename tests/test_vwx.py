"""The registry, schema and CLI work without requiring a Vectorworks runtime."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from cad2d_ir import (
    CURRENT_IR_VERSION,
    ImportDiagnostic,
    ImportResult,
    convert_file_to_ir,
    convert_vwx_file_to_ir,
    detect_source_format,
    validate_ir,
)
from cad2d_ir.cli import main
from cad2d_ir.diagnostics import DIAGNOSTIC_CODES
from cad2d_ir.importers import ImporterError, MissingOptionalDependencyError
from cad2d_ir.importers import vwx as adapter

DATA = Path(__file__).parent / "data" / "vwx"


def _reader(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    def readfile(path: Path) -> SimpleNamespace:
        if path.stem == "broken":
            raise ValueError("invalid owner")
        return SimpleNamespace(
            sheets=[SimpleNamespace(id=41)],
            design_layers=[SimpleNamespace(id=7)],
            top_plan=lambda layer_ids: SimpleNamespace(entities=(), containers=()),
        )

    def to_ir(
        drawing: SimpleNamespace, layer_ids: list[int], *, sheet_ids: list[int]
    ) -> ImportResult:
        # Every design layer and every sheet is converted.
        assert layer_ids == [7]
        assert sheet_ids == [41]
        source = {"format": "unknown", "id": "3"}
        line = {
            "id": "line",
            "kind": "LINE",
            "layer": "plan",
            "p1": [0, 0],
            "p2": [910, 0],
            "source": source,
            "metadata": {"vwx": {"class_id": 2}},
        }
        doc = {
            "format": "cad2d-ir",
            "version": CURRENT_IR_VERSION,
            "source": {"format": "unknown"},
            "header": {"units": "mm", "angle_unit": "deg", "coord_space": "world"},
            "entities": [] if status == "unsupported" else [line],
            "tables": {
                "blocks": {"test": {"base_point": [0, 0], "entities": [dict(line)]}}
            },
            "layouts": [
                {
                    "name": "Sheet",
                    "entities": [dict(line)],
                    "viewports": [
                        {
                            "id": "vp",
                            "center": [0, 0],
                            "width": 100,
                            "height": 50,
                            "source": source,
                        }
                    ],
                }
            ],
        }
        diagnostics = []
        if status != "ok":
            diagnostics.append(
                ImportDiagnostic(
                    "vwx.unsupported_object",
                    "warning",
                    "unsupported plan object",
                    source_id="12",
                    source_kind="29",
                    action="skipped",
                    details={"path": [2, 12]},
                )
            )
        return ImportResult(
            doc,
            diagnostics,
            {
                "status": status,
                "skipped_direct_objects": len(diagnostics),
                "skipped_paper_objects": 0,
            },
        )

    monkeypatch.setitem(
        sys.modules,
        "ezvwx",
        SimpleNamespace(
            readfile=readfile,
            Sheet=object,
            InspectionError=ValueError,
        ),
    )
    monkeypatch.setitem(sys.modules, "ezvwx.cad2d", SimpleNamespace(to_ir=to_ir))


def test_vwx_detection_and_optional_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    assert detect_source_format("house.VwX") == "vwx"
    monkeypatch.setitem(sys.modules, "ezvwx", None)
    with pytest.raises(MissingOptionalDependencyError, match="ezvwx"):
        convert_file_to_ir("drawing.vwx")


def test_vwx_document_and_entity_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    _reader(monkeypatch, "ok")
    result = convert_file_to_ir("floor.VWX")
    validate_ir(result.document, strict_jsonschema=True)
    assert result.statistics["completeness"] == "complete"
    assert not result.diagnostics
    doc = result.document
    assert doc["source"] == {"format": "vwx", "name": "floor.VWX"}
    assert doc["entities"][0]["source"]["format"] == "vwx"
    assert doc["tables"]["blocks"]["test"]["entities"][0]["source"]["format"] == "vwx"
    assert doc["layouts"][0]["viewports"][0]["source"]["format"] == "vwx"
    bare = convert_vwx_file_to_ir("drawing.bin", entity_provenance=False).document
    for e in [
        bare["entities"][0],
        bare["tables"]["blocks"]["test"]["entities"][0],
        bare["layouts"][0]["entities"][0],
    ]:
        assert "source" not in e and "metadata" not in e
    # A window keeps whether it is cropped (and its scale, when the reader has one).
    window = bare["layouts"][0]["viewports"][0]
    assert "source" not in window
    assert window["metadata"] == {"vwx": {"cropped": False}}
    assert bare["source"]["format"] == "vwx"
    with pytest.raises(ImporterError, match="invalid owner"):
        convert_file_to_ir("broken.vwx")


@pytest.mark.parametrize("status", ["partial", "unsupported"])
def test_vwx_partial_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    status: str,
) -> None:
    _reader(monkeypatch, status)
    result = convert_file_to_ir(tmp_path / "input.VWX")
    assert result.statistics["completeness"] == "partial"
    summary, issue = result.diagnostics
    assert summary.code == "VWX_PARTIAL_READ"
    assert issue.source_id == "12" and issue.action == "skipped"
    assert issue.details == {"reader_code": "vwx.unsupported_object", "path": [2, 12]}
    path = tmp_path / "out.json"
    assert main(["import", "drawing.bin", "--format", "vwx", "-o", str(path)]) == 1
    assert "VWX_PARTIAL_READ" in capsys.readouterr().err
    assert json.loads(path.read_text(encoding="utf-8"))["source"]["format"] == "vwx"


# ---------------------------------------------------------------------------
# The saved state of layers, geometry of sheets only and the place of the paper
# (plain dictionaries: no reader needed)
# ---------------------------------------------------------------------------


def _entity(layer: str, path: list[int], **extra: object) -> dict[str, object]:
    return {
        "kind": "LINE",
        "layer": layer,
        "p1": [0.0, 0.0],
        "p2": [10.0, 0.0],
        "metadata": {"vwx": {"layer_id": {"A": 1, "B": 2, "C": 3}[layer[0]], "path": path}},
        **extra,
    }


def _layered() -> dict[str, object]:
    """Three design layers: A is visible, B and C are hidden in the saved file."""
    return {
        "header": {
            "metadata": {
                "vwx": {
                    "design_layers": [
                        {"id": 1, "ir_name": "A", "visibility": "visible"},
                        {"id": 2, "ir_name": "B", "visibility": "hidden"},
                        {"id": 3, "ir_name": "C", "visibility": "hidden"},
                    ]
                }
            }
        },
        "tables": {
            "layers": {name: {"visible": True} for name in ("A", "B", "C", "Sheet")},
            "blocks": {},
        },
        "entities": [
            _entity("A", [1, 10]),
            _entity("A", [1, 11]),
            _entity("B", [2, 20]),
            _entity("C", [3, 30]),
        ],
        "layouts": [
            {
                "name": "Sheet",
                "entities": [],
                # The window shows A and B, not C.
                "viewports": [
                    {"center": [0, 0], "width": 10, "height": 10, "frozen_layers": ["C"]}
                ],
            }
        ],
    }


def test_layers_carry_their_saved_state() -> None:
    doc = _layered()
    counts = adapter._mark_layers(doc, None)
    layers = doc["tables"]["layers"]
    assert layers["A"] == {"visible": True, "metadata": {"vwx": {"visibility": "visible"}}}
    # Hidden in the drawing, shown by the window: it has to stay on.
    assert layers["B"] == {"visible": True, "metadata": {"vwx": {"visibility": "hidden"}}}
    # Hidden in the drawing and in every window.
    assert layers["C"] == {"visible": False, "metadata": {"vwx": {"visibility": "hidden"}}}
    # The layer of the sheet is no design layer.
    assert layers["Sheet"] == {"visible": True}
    assert counts == {
        "hidden_design_layers": 2,
        "hidden_layers_shown_by_viewports": 1,
        "sheet_only_entities": 0,
        "sheet_only_layers": 0,
    }


def test_a_window_that_is_off_keeps_no_layer_on() -> None:
    doc = _layered()
    doc["layouts"][0]["viewports"][0]["visible"] = False
    adapter._mark_layers(doc, None)
    assert doc["tables"]["layers"]["B"]["visible"] is False


def test_geometry_of_sheets_only_gets_layers_of_its_own() -> None:
    doc = _layered()
    # The drawing displays the first line of A. The second line of A and the
    # line of B appear in windows only.
    counts = adapter._mark_layers(doc, {(1, 10), (3, 30)})
    layers = doc["tables"]["layers"]
    first, second, on_b, on_c = doc["entities"]
    # A holds both kinds: the part of the sheets is split off.
    assert (first["layer"], second["layer"]) == ("A", "A_VWX_1")
    assert layers["A"]["metadata"]["vwx"] == {"visibility": "visible"}
    assert layers["A_VWX_1"] == {
        "visible": True,
        "metadata": {"vwx": {"visibility": "visible", "sheet_only": True}},
    }
    # B holds nothing else: the layer itself is marked.
    assert on_b["layer"] == "B"
    assert layers["B"]["metadata"]["vwx"] == {"visibility": "hidden", "sheet_only": True}
    assert "sheet_only" not in layers["C"]["metadata"]["vwx"]
    assert counts["sheet_only_entities"] == 2
    assert counts["sheet_only_layers"] == 2
    # A layer of sheets only is not counted as "hidden, kept on for a window".
    assert counts["hidden_layers_shown_by_viewports"] == 0


def test_a_split_layer_is_hidden_where_its_layer_is() -> None:
    doc = _layered()
    doc["layouts"][0]["viewports"].append(
        {"center": [0, 0], "width": 10, "height": 10, "frozen_layers": ["A", "C"]}
    )
    doc["tables"]["layers"]["a_vwx_1"] = {"visible": True}  # the name is taken
    adapter._mark_layers(doc, {(1, 10), (2, 20), (3, 30)})
    shows, hides = doc["layouts"][0]["viewports"]
    assert doc["entities"][1]["layer"] == "A_VWX_2"
    assert shows["frozen_layers"] == ["C"]
    assert hides["frozen_layers"] == ["A", "C", "A_VWX_2"]


def test_the_drawing_of_a_dimension_follows_it() -> None:
    doc = _layered()
    dimension = _entity("A", [1, 12], kind="DIMENSION", definition={"block": "*D1"})
    doc["entities"].append(dimension)
    doc["tables"]["blocks"] = {
        "*D1": {"base_point": [0, 0], "entities": [_entity("A", [1, 12, 13])]},
        # A symbol definition is shared by its instances: it stays where it is.
        "VWX_5_1": {"base_point": [0, 0], "entities": [_entity("A", [1, 14, 15])]},
    }
    adapter._mark_layers(doc, {(1, 10), (1, 11), (2, 20), (3, 30)})
    assert dimension["layer"] == "A_VWX_1"
    assert doc["tables"]["blocks"]["*D1"]["entities"][0]["layer"] == "A_VWX_1"
    assert doc["tables"]["blocks"]["VWX_5_1"]["entities"][0]["layer"] == "A"


def test_sheets_start_at_the_corner_of_the_printable_area() -> None:
    doc = {
        "tables": {
            "blocks": {
                "*D1": {
                    "base_point": [0, 0],
                    "entities": [{"kind": "LINE", "p1": [0, 0], "p2": [5, 5]}],
                },
                "SYMBOL": {
                    "base_point": [0, 0],
                    "entities": [{"kind": "LINE", "p1": [0, 0], "p2": [1, 1]}],
                },
            }
        },
        "entities": [{"kind": "LINE", "p1": [0, 0], "p2": [1, 0]}],
        "layouts": [
            {
                "name": "moved",
                "metadata": {
                    "vwx": {"page_center_mm": [30.0, -20.0], "page_size_mm": [300.0, 200.0]}
                },
                "entities": [
                    {"kind": "LINE", "p1": [-120.0, -120.0], "p2": [180.0, 80.0]},
                    {"kind": "CIRCLE", "center": [30.0, -20.0], "radius": 5.0},
                    {"kind": "TEXT", "insert": [0.0, 0.0], "height": 3.0, "text": "T"},
                    {"kind": "LWPOLYLINE", "vertices": [[0.0, 0.0], [1.0, 1.0, 0.5]]},
                    {
                        "kind": "HATCH",
                        "solid": False,
                        "loops": [{"is_outer": True, "vertices": [[0.0, 0.0], [2.0, 0.0, 1.0]]}],
                        "pattern_lines": [{"angle": 0, "base": [0.0, 0.0], "offset": [0, 1]}],
                    },
                    {"kind": "ELLIPSE", "center": [1.0, 1.0], "major_axis": [4.0, 0.0]},
                    {"kind": "INSERT", "block": "SYMBOL", "insert": [5.0, 5.0]},
                    {
                        "kind": "DIMENSION",
                        "definition": {
                            "block": "*D1",
                            "points": {"p1": [0.0, 0.0], "p2": [9.0, 0.0], "text_midpoint": None},
                        },
                    },
                ],
                "viewports": [{"center": [30.0, -20.0], "width": 60, "height": 40,
                               "view_center": [1000.0, 2000.0], "view_height": 400}],
            },
            {
                "name": "in place",
                "metadata": {
                    "vwx": {"page_center_mm": [150.0, 100.0], "page_size_mm": [300.0, 200.0]}
                },
                "entities": [{"kind": "LINE", "p1": [1.0, 2.0], "p2": [3.0, 4.0]}],
            },
            {"name": "unknown paper", "entities": [{"kind": "LINE", "p1": [1, 2], "p2": [3, 4]}]},
        ],
    }
    assert adapter._place_sheets(doc) == 1
    moved, in_place, unknown = doc["layouts"]
    # The lower left corner of the printable area, (-120, -120), is the origin.
    line, circle, text, polyline, hatch, ellipse, insert, dimension = moved["entities"]
    assert (line["p1"], line["p2"]) == ([0.0, 0.0], [300.0, 200.0])
    assert circle["center"] == [150.0, 100.0]
    assert text["insert"] == [120.0, 120.0]
    assert polyline["vertices"] == [[120.0, 120.0], [121.0, 121.0, 0.5]]
    assert hatch["loops"][0]["vertices"] == [[120.0, 120.0], [122.0, 120.0, 1.0]]
    assert hatch["pattern_lines"][0] == {"angle": 0, "base": [120.0, 120.0], "offset": [0, 1]}
    # A direction is not a place.
    assert (ellipse["center"], ellipse["major_axis"]) == ([121.0, 121.0], [4.0, 0.0])
    assert insert["insert"] == [125.0, 125.0]
    assert dimension["definition"]["points"] == {
        "p1": [120.0, 120.0],
        "p2": [129.0, 120.0],
        "text_midpoint": None,
    }
    blocks = doc["tables"]["blocks"]
    # The drawing of a dimension is in the coordinates of the sheet, a symbol is not.
    assert blocks["*D1"]["entities"][0] == {"kind": "LINE", "p1": [120.0, 120.0], "p2": [125.0, 125.0]}
    assert blocks["SYMBOL"]["entities"][0] == {"kind": "LINE", "p1": [0, 0], "p2": [1, 1]}
    window = moved["viewports"][0]
    assert window["center"] == [150.0, 100.0]
    assert window["view_center"] == [1000.0, 2000.0]  # model space stays
    assert moved["metadata"]["vwx"] == {
        "page_center_mm": [150.0, 100.0],
        "page_size_mm": [300.0, 200.0],
        "paper_origin_mm": [-120.0, -120.0],
    }
    assert in_place["entities"][0] == {"kind": "LINE", "p1": [1.0, 2.0], "p2": [3.0, 4.0]}
    assert in_place["metadata"]["vwx"]["paper_origin_mm"] == [0.0, 0.0]
    assert unknown == {"name": "unknown paper", "entities": [{"kind": "LINE", "p1": [1, 2], "p2": [3, 4]}]}
    assert doc["entities"] == [{"kind": "LINE", "p1": [0, 0], "p2": [1, 0]}]


# ---------------------------------------------------------------------------
# A drawing, read by ezvwx (tests/data/vwx)
# ---------------------------------------------------------------------------


def _plan(**options: object) -> ImportResult:
    pytest.importorskip("ezvwx")
    return convert_file_to_ir(DATA / "plan.vwx", **options)


def test_plan_layers_and_sheet() -> None:
    result = _plan()
    doc = result.document
    validate_ir(doc, strict_jsonschema=True)
    assert doc["source"]["format"] == "vwx"
    assert doc["header"]["units"] == "mm"
    # Both design layers are drawn at 1:100.
    assert doc["tables"]["layers"] == {
        "平面": {
            "visible": True,
            "metadata": {"vwx": {"visibility": "visible", "scale": 100.0}},
        },
        # Hidden in the saved file and not shown by the window: off.
        "別階": {
            "visible": False,
            "metadata": {"vwx": {"visibility": "hidden", "scale": 100.0}},
        },
        "Sht-1": {"visible": True},
        # The line of the hidden class, which only the window shows.
        "平面_VWX_1": {
            "visible": True,
            "metadata": {
                "vwx": {"visibility": "visible", "scale": 100.0, "sheet_only": True}
            },
        },
    }
    assert [(e["kind"], e["layer"]) for e in doc["entities"]] == [
        ("LINE", "平面"),
        ("HATCH", "平面"),
        ("LWPOLYLINE", "平面"),
        ("TEXT", "平面"),
        ("LINE", "平面_VWX_1"),
        ("LINE", "別階"),
    ]
    line, fill, outline, text, hidden_class, upstairs = doc["entities"]
    assert (line["p1"], line["p2"]) == ([0.0, 0.0], [300.0, 140.0])
    assert (fill["solid"], fill["color"], outline["color"]) == (True, "#FFFFFF", "#000000")
    assert fill["metadata"]["vwx"]["fill"] is True
    assert fill["metadata"]["vwx"]["class_name"] == "基準"  # the provenance is kept
    assert "fill" not in outline["metadata"]["vwx"]
    assert text["text"] == "VWX"
    assert hidden_class["metadata"]["vwx"]["class_name"] == "非表示"
    assert (upstairs["p1"][1], upstairs["p2"][1]) == (200.0, 200.0)
    assert result.statistics["hidden_design_layers"] == 1
    assert result.statistics["hidden_layers_shown_by_viewports"] == 0
    assert result.statistics["sheet_only_entities"] == 1
    assert result.statistics["sheets_moved"] == 1
    # What the drawing displays of each design layer (not the line that only
    # the window shows).
    assert [
        (info["visibility"], info["scale"], info["entities"])
        for info in doc["header"]["metadata"]["vwx"]["design_layers"]
    ] == [("visible", 100.0, 4), ("hidden", 100.0, 1)]


def test_plan_sheet_starts_at_the_printable_area() -> None:
    (layout,) = _plan().document["layouts"]
    assert layout["name"] == "Sht-1"
    assert layout["paper"]["size_mm"] == pytest.approx([320.04, 213.36])
    assert layout["paper"]["margins_mm"] == pytest.approx([5.08, 7.62, 10.16, 2.54])
    meta = layout["metadata"]["vwx"]
    # The centre of the printable area was at (30, -20) of the sheet.
    assert meta["paper_origin_mm"] == pytest.approx([30 - 152.4, -20 - 101.6])
    assert meta["page_center_mm"] == pytest.approx([152.4, 101.6])
    (line,) = layout["entities"]
    # Stored from (-100, -60) to (100, -60).
    assert line["p1"] == pytest.approx([22.4, 61.6])
    assert line["p2"] == pytest.approx([222.4, 61.6])
    (window,) = layout["viewports"]
    assert window["center"] == pytest.approx([137.4, 131.6])
    assert (window["width"], window["height"]) == pytest.approx((70.0, 60.0))
    # 1:6, looking at the model as before.
    assert window["view_center"] == pytest.approx([90.0, 60.0])
    assert window["view_height"] == pytest.approx(360.0)
    # The window shows the layer of the line that only it shows.
    assert window["frozen_layers"] == ["別階"]
    # Its scale, and that its window is the extent of what it shows, not a crop.
    assert window["metadata"]["vwx"]["scale"] == pytest.approx(6.0)
    assert window["metadata"]["vwx"]["cropped"] is False
    # The line of the sheet is drawn before the window.
    assert window["metadata"]["vwx"]["order"] == 1
    assert window["metadata"]["vwx"]["crop_bounds"] is None  # the provenance is kept


def test_plan_without_provenance_keeps_the_fill_mark() -> None:
    result = _plan(entity_provenance=False)
    doc = result.document
    validate_ir(doc, strict_jsonschema=True)
    line, fill, outline, *_ = doc["entities"]
    assert fill["metadata"] == {"vwx": {"fill": True}}
    for entity in (line, outline, *doc["layouts"][0]["entities"]):
        assert "metadata" not in entity and "source" not in entity
    # A window keeps what is needed to place and cut it.
    (window,) = doc["layouts"][0]["viewports"]
    assert window["metadata"] == {
        "vwx": {"scale": pytest.approx(6.0), "cropped": False, "order": 1}
    }
    assert "source" not in window
    assert "containers" not in doc["header"]["metadata"]["vwx"]
    assert "containers" not in doc["layouts"][0]["metadata"]["vwx"]
    # What the layers and the sheet say does not depend on the provenance.
    full = _plan().document
    assert "containers" in full["header"]["metadata"]["vwx"]
    assert doc["tables"]["layers"] == full["tables"]["layers"]
    assert doc["layouts"][0]["viewports"][0]["center"] == full["layouts"][0]["viewports"][0]["center"]
    assert [e["layer"] for e in doc["entities"]] == [e["layer"] for e in full["entities"]]


def test_plan_with_classes_as_layers() -> None:
    pytest.importorskip("ezvwx")
    result = convert_vwx_file_to_ir(DATA / "plan.vwx", layers="classes")
    doc = result.document
    validate_ir(doc, strict_jsonschema=True)
    # What the drawing displays: the visible design layer, without the sheet.
    assert doc["tables"]["layers"] == {
        "基準": {
            "visible": True,
            "metadata": {"vwx": {"class_id": 3, "visibility": "visible"}},
        }
    }
    assert [(e["kind"], e["layer"]) for e in doc["entities"]] == [
        ("LINE", "基準"),
        ("HATCH", "基準"),
        ("LWPOLYLINE", "基準"),
        ("TEXT", "基準"),
    ]
    assert "layouts" not in doc
    line, fill, *_ = doc["entities"]
    assert line["metadata"]["vwx"]["layer_name"] == "平面"  # the provenance is kept
    assert fill["metadata"]["vwx"]["fill"] is True
    # The document says what its layers are.
    assert doc["header"]["metadata"]["vwx"]["layers"] == "classes"
    assert "layers" not in _plan().document["header"]["metadata"]["vwx"]
    # The names of the design layers are not layers of this document.
    design = doc["header"]["metadata"]["vwx"]["design_layers"]
    assert all("ir_name" not in info for info in design)
    assert [(info["visibility"], info["entities"]) for info in design] == [
        ("visible", 4),
        ("hidden", 0),
    ]
    assert result.statistics["class_layers"] == 1
    assert result.statistics["hidden_design_layers"] == 1
    assert result.statistics["sheet_layers_left_out"] == 1
    assert result.statistics["sheets_moved"] == 0
    by_code = {item.code: item for item in result.diagnostics}
    assert set(by_code) == {"VWX_CLASS_LAYERS", "VWX_HIDDEN_CLASS_OBJECTS_SKIPPED"}
    assert set(by_code) <= set(DIAGNOSTIC_CODES)
    assert by_code["VWX_CLASS_LAYERS"].details == {
        "classes": 1,
        "hidden_design_layers": 1,
        "sheet_layers": 1,
    }

    bare = convert_vwx_file_to_ir(
        DATA / "plan.vwx", layers="classes", entity_provenance=False
    ).document
    validate_ir(bare, strict_jsonschema=True)
    assert bare["tables"]["layers"] == doc["tables"]["layers"]
    assert [e["layer"] for e in bare["entities"]] == ["基準"] * 4
    assert [e.get("metadata") for e in bare["entities"]] == [
        None,
        {"vwx": {"fill": True}},
        None,
        None,
    ]
    with pytest.raises(ValueError, match="layers must be"):
        convert_vwx_file_to_ir(DATA / "plan.vwx", layers="class")


def test_the_place_of_a_viewport_in_the_stacking_order_of_its_sheet() -> None:
    sheet = {"id": 7, "child_ids": [9, 10, 14, 20]}
    # A border, then viewport 10 with two annotations, a note, and viewport 20
    # without annotations.
    paths = [(7, 9), (7, 10, 11), (7, 10, 12), (7, 14)]
    assert adapter._stacking_order(10, sheet, paths) == 1
    assert adapter._stacking_order(20, sheet, paths) == 4
    # A viewport in a group: its path is found through its annotations.
    grouped = [(7, 9), (7, 30, 31), (7, 30, 40, 41), (7, 50)]
    assert adapter._stacking_order(40, {"id": 7, "child_ids": [9, 30, 50]}, grouped) == 2
    # Nothing tells where it is.
    assert adapter._stacking_order(40, {"id": 7, "child_ids": [9, 30, 50]}, [(7, 9)]) is None
    assert adapter._stacking_order(None, sheet, paths) is None


def test_classes_that_share_a_name_get_layers_of_their_own() -> None:
    document = {
        "header": {
            "metadata": {
                "vwx": {
                    "classes": [
                        {"id": 3, "name": "Wall", "visibility": "visible"},
                        {"id": 9, "name": "wall", "visibility": "visible"},
                        {"id": 12, "name": None, "visibility": "gray"},
                    ],
                    "design_layers": [
                        {"id": 1, "visibility": "visible", "ir_name": "plan"},
                        {"id": 2, "visibility": "hidden", "ir_name": "attic"},
                    ],
                    "sheet_layers": [{"id": 5}],
                }
            }
        },
        "tables": {
            "layers": {"plan": {"visible": True}},
            "blocks": {
                "door": {
                    "entities": [
                        {"kind": "LINE", "layer": "plan", "metadata": {"vwx": {"class_id": 12}}}
                    ]
                }
            },
        },
        "entities": [
            {"kind": "LINE", "layer": "plan", "metadata": {"vwx": {"class_id": 3}}},
            {"kind": "LINE", "layer": "plan", "metadata": {"vwx": {"class_id": 9}}},
            {"kind": "INSERT", "layer": "plan", "metadata": {"vwx": {"class_id": 40}}},
        ],
    }
    marks = adapter._class_layers(document)
    assert [e["layer"] for e in document["entities"]] == ["Wall", "wall (9)", "Class 40"]
    assert document["tables"]["blocks"]["door"]["entities"][0]["layer"] == "Class 12"
    assert list(document["tables"]["layers"]) == ["Wall", "wall (9)", "Class 40", "Class 12"]
    assert document["tables"]["layers"]["Class 12"]["metadata"]["vwx"] == {
        "class_id": 12,
        "visibility": "gray",
    }
    assert marks["class_layers"] == 4
    assert marks["hidden_design_layers"] == 1
    assert marks["sheet_layers_left_out"] == 1


def test_plan_diagnostics() -> None:
    result = _plan()
    codes = [d.code for d in result.diagnostics]
    assert codes == [
        "VWX_PARTIAL_READ",
        "VWX_READER_DIAGNOSTIC",
        "VWX_HIDDEN_LAYERS_KEPT",
        "VWX_SHEET_ONLY_GEOMETRY",
        "VWX_HIDDEN_CLASS_OBJECTS_SKIPPED",
        "VWX_SHEET_ORIGIN_MOVED",
    ]
    assert all(code in DIAGNOSTIC_CODES for code in codes)
    by_code = {d.code: d for d in result.diagnostics}
    assert by_code["VWX_READER_DIAGNOSTIC"].details["reader_code"] == "vwx.viewport_only_geometry"
    assert by_code["VWX_HIDDEN_LAYERS_KEPT"].details == {"layers": 1, "shown_by_viewports": 0}
    assert by_code["VWX_SHEET_ONLY_GEOMETRY"].details == {"entities": 1, "layers": 1}
    assert by_code["VWX_HIDDEN_CLASS_OBJECTS_SKIPPED"].details == {"count": 1}
    assert by_code["VWX_SHEET_ORIGIN_MOVED"].details == {"layouts": 1}
    for diagnostic in result.diagnostics:
        definition = DIAGNOSTIC_CODES[diagnostic.code]
        assert diagnostic.severity == definition.severity
        if definition.action is not None:
            assert diagnostic.action == definition.action


def test_empty_drawing_and_other_files(tmp_path: Path) -> None:
    pytest.importorskip("ezvwx")
    result = convert_file_to_ir(DATA / "empty.vwx")
    assert result.document["entities"] == []
    assert "layouts" not in result.document
    assert result.statistics["status"] == "empty"
    assert result.diagnostics == []
    assert result.document["tables"]["layers"]["平面"] == {
        "visible": True,
        "metadata": {"vwx": {"visibility": "visible", "scale": 100.0}},
    }
    other = tmp_path / "other.vwx"
    other.write_bytes(b"0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n" * 8)
    with pytest.raises(ImporterError, match="Cannot read Vectorworks file"):
        convert_file_to_ir(other)
    cut = tmp_path / "cut.vwx"
    cut.write_bytes((DATA / "plan.vwx").read_bytes()[:3000])
    with pytest.raises(ImporterError, match="Cannot read Vectorworks file"):
        convert_file_to_ir(cut)
