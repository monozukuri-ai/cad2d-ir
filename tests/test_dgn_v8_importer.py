from __future__ import annotations

from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from cad2d_ir.importers.base import ImporterError, ImportOptions
from cad2d_ir.importers.dgn_v8 import dgn_v8_document_to_ir
from cad2d_ir.schema import validate_ir

_DATA_DEFAULTS: dict[str, Any] = {
    "vertices": (),
    "orientations": (),
    "origin": None,
    "center": None,
    "anchor": None,
    "font_id": None,
    "justification": None,
    "width_uor": None,
    "height_uor": None,
    "width_master": None,
    "height_master": None,
    "rotation_degrees": None,
    "orientation": (),
    "editable_fields": None,
    "encoding": None,
    "text_bytes": None,
    "text": None,
    "primary_axis_uor": None,
    "secondary_axis_uor": None,
    "primary_axis_master": None,
    "secondary_axis_master": None,
    "start_angle_degrees": None,
    "sweep_angle_degrees": None,
    "child_count": None,
    "node_number": None,
    "boundary_count": None,
    "transform": (),
    "name": None,
    "properties_raw": None,
    "declared_poles": None,
}


def _point(x: float, y: float, z: float = 0.0) -> SimpleNamespace:
    return SimpleNamespace(uor=(x * 1000.0, y * 1000.0, z * 1000.0), master=(x, y, z))


def _element(
    kind: str,
    element_id: int,
    element_type: int,
    *,
    index: int,
    parent_index: int | None = None,
    level: int = 2,
    **data_values: Any,
) -> SimpleNamespace:
    data = dict(_DATA_DEFAULTS)
    data["kind"] = kind
    data.update(data_values)
    return SimpleNamespace(
        index=index,
        raw=SimpleNamespace(
            element_type=element_type,
            role="graphical",
            stream_path="dgn^h/non-model",
            inflated_offset=element_id * 64,
            raw_bytes=b"",
        ),
        common=SimpleNamespace(
            level=level,
            element_id=element_id,
            model_id=1,
            graphic_group=0,
            properties=0,
            geometry_flags=0,
            line_style=1,
            line_weight=2,
            color_index=3,
            stored_dimension=2,
            dimension=2,
        ),
        data=SimpleNamespace(**data),
        parent_index=parent_index,
        child_indices=(),
        linkages=(),
        auxiliary_records=(),
        kind=kind,
        level=level,
    )


class _Model:
    def __init__(
        self,
        entities: tuple[Any, ...],
        *,
        children: dict[int, tuple[Any, ...]] | None = None,
        extra: tuple[Any, ...] = (),
        unknown: tuple[Any, ...] = (),
        dimension: int = 2,
        name: str = "Default",
        master_unit: str | None = "mm",
    ) -> None:
        self._entities = tuple(entities)
        self._children = children or {}
        self.all_entities = self._entities + tuple(extra)
        self.elements = self.all_entities + tuple(unknown)
        self.unknown_elements = tuple(unknown)
        self.metadata = SimpleNamespace(
            index=0,
            storage_path="dgn^h/non-model",
            storage_index=0,
            model_number=0,
            model_id=1,
            index_model_id=1,
            name=name,
            description="",
            dimension=dimension,
            type_and_flags=0,
            model_flags=0,
            uor_per_master=1000.0,
            scale=0.001,
            global_origin_uor=(0.0, 0.0, 0.0),
            master_unit=master_unit,
            sub_unit="um",
            linkages=(),
            raw_header=b"",
        )

    @property
    def entities(self) -> tuple[Any, ...]:
        return self._entities

    def children(self, element: Any) -> tuple[Any, ...]:
        return self._children.get(element.common.element_id, ())


def _document(*models: Any) -> SimpleNamespace:
    return SimpleNamespace(models=tuple(models))


def test_v8_native_entities_map_to_ir() -> None:
    line = _element(
        "LINE", 1, 3, index=0, vertices=(_point(0.0, 0.0), _point(10.0, 5.0))
    )
    shape = _element(
        "SHAPE",
        2,
        6,
        index=1,
        vertices=(
            _point(0.0, 0.0),
            _point(4.0, 0.0),
            _point(4.0, 4.0),
            _point(0.0, 0.0),
        ),
    )
    arc = _element(
        "ARC",
        3,
        16,
        index=2,
        center=_point(5.0, 5.0),
        primary_axis_master=2.0,
        secondary_axis_master=2.0,
        rotation_degrees=0.0,
        start_angle_degrees=10.0,
        sweep_angle_degrees=180.0,
    )
    text = _element(
        "TEXT",
        4,
        17,
        index=3,
        text="図面",
        text_bytes="図面".encode("utf-8"),
        encoding="utf-8",
        origin=_point(1.0, 2.0),
        height_master=2.0,
        width_master=1.5,
        font_id=3,
        justification=8,
        rotation_degrees=0.0,
        editable_fields=0,
    )
    cell_line = _element(
        "LINE",
        6,
        3,
        index=5,
        parent_index=4,
        vertices=(_point(0.0, 0.0), _point(1.0, 1.0)),
    )
    cell = _element(
        "CELL",
        5,
        2,
        index=4,
        origin=_point(3.0, 3.0),
        transform=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
    )
    shared = _element(
        "SHARED_CELL_INSTANCE",
        7,
        35,
        index=6,
        name="Named definition",
        origin=_point(0.0, 1.0),
        transform=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
    )
    dimension = _element("DIMENSION", 8, 36, index=7, anchor=_point(0.0, 1.0))
    point_string = _element(
        "POINT_STRING",
        9,
        22,
        index=8,
        vertices=(_point(1.0, 1.0), _point(2.0, 2.0)),
        orientations=((1.0, 0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.0)),
    )
    model = _Model(
        (line, shape, arc, text, cell, shared, dimension, point_string),
        children={5: (cell_line,)},
        extra=(cell_line,),
    )

    result = dgn_v8_document_to_ir(
        _document(model), source_name="fixture.dgn", parser_version="test"
    )

    document = result.document
    assert document["source"]["format"] == "dgn"
    assert document["source"]["version"] == "V8"
    assert document["source"]["metadata"]["dgn"]["model_name"] == "Default"
    assert document["header"]["units"] == "mm"

    kinds = Counter(entity["kind"] for entity in document["entities"])
    assert kinds == {
        "LINE": 1,
        "LWPOLYLINE": 1,
        "ARC": 1,
        "TEXT": 1,
        "INSERT": 1,
        "POINT": 2,
    }

    polyline = next(e for e in document["entities"] if e["kind"] == "LWPOLYLINE")
    assert polyline["closed"] is True
    assert len(polyline["vertices"]) == 3

    arc_entity = next(e for e in document["entities"] if e["kind"] == "ARC")
    assert arc_entity["radius"] == pytest.approx(2.0)
    assert arc_entity["start_angle"] == pytest.approx(10.0)
    assert arc_entity["end_angle"] == pytest.approx(190.0)

    text_entity = next(e for e in document["entities"] if e["kind"] == "TEXT")
    assert text_entity["text"] == "図面"
    assert text_entity["insert"] == [1.0, 2.0]
    assert text_entity["halign"] == "center"
    assert text_entity["valign"] == "bottom"
    assert text_entity["width_factor"] == pytest.approx(0.75)
    assert text_entity["metadata"]["dgn"]["justification"] == 8
    assert text_entity["layer"] == "DGN_LEVEL_2"
    assert text_entity["linetype"] == "DGN_STYLE_1"

    insert = next(e for e in document["entities"] if e["kind"] == "INSERT")
    block = document["tables"]["blocks"][insert["block"]]
    assert block["base_point"] == [3.0, 3.0]
    assert [entity["kind"] for entity in block["entities"]] == ["LINE"]

    points = [e for e in document["entities"] if e["kind"] == "POINT"]
    assert [p["position"] for p in points] == [[1.0, 1.0], [2.0, 2.0]]
    assert [p["metadata"]["dgn"]["point_index"] for p in points] == [0, 1]

    codes = {diagnostic.code for diagnostic in result.diagnostics}
    assert "DGN_SHARED_CELL_UNRESOLVED" in codes
    assert "DGN_UNSUPPORTED_ENTITY" in codes

    statistics = result.statistics
    assert statistics["source_version"] == "V8"
    assert statistics["source_models"] == 1
    assert statistics["converted_entities"] == 7
    assert statistics["converted_blocks"] == 1
    # The element of type 36 is a multi-line; the reader reports the kind
    # DIMENSION for it and it is counted under the name of its type.
    assert statistics["skipped_entity_counts"] == {
        "MULTILINE": 1,
        "SHARED_CELL_INSTANCE": 1,
    }
    assert statistics["text_encodings"] == ["utf-8"]


@pytest.mark.parametrize(
    ("justification", "halign", "valign"),
    [
        (0, "left", "top"),
        (2, "left", "bottom"),
        (5, "left", "bottom"),
        (7, "center", "middle"),
        (12, "right", "top"),
        (14, "right", "bottom"),
        (16, "center", "bottom"),
        (99, "left", "baseline"),
    ],
)
def test_v8_text_justification_maps_to_both_alignments(
    justification: int, halign: str, valign: str
) -> None:
    text = _element(
        "TEXT",
        1,
        17,
        index=0,
        text="anchor",
        origin=_point(0.0, 0.0),
        height_master=1.0,
        width_master=1.0,
        justification=justification,
    )
    result = dgn_v8_document_to_ir(_document(_Model((text,))))
    entity = result.document["entities"][0]
    assert entity["halign"] == halign
    assert entity["valign"] == valign
    assert entity["metadata"]["dgn"]["justification"] == justification


def test_v8_first_model_with_entities_is_converted() -> None:
    empty = _Model((), name="Empty sheet")
    line = _element(
        "LINE", 1, 3, index=0, vertices=(_point(0.0, 0.0), _point(1.0, 0.0))
    )
    populated = _Model((line,), name="Design")

    result = dgn_v8_document_to_ir(_document(empty, populated))

    assert result.statistics["converted_model"] == "Design"
    assert result.statistics["source_models"] == 2
    diagnostic = next(
        d for d in result.diagnostics if d.code == "DGN_V8_EXTRA_MODELS_SKIPPED"
    )
    assert diagnostic.details == {
        "converted_model": "Design",
        "model_count": 2,
        "skipped_models": ["Empty sheet"],
    }


def test_v8_3d_model_is_projected_with_a_loss_diagnostic() -> None:
    line = _element(
        "LINE",
        1,
        3,
        index=0,
        vertices=(_point(0.0, 0.0, 7.0), _point(1.0, 2.0, 7.0)),
    )
    result = dgn_v8_document_to_ir(_document(_Model((line,), dimension=3)))

    diagnostic = next(d for d in result.diagnostics if d.code == "DGN_3D_FLATTENED")
    assert diagnostic.action == "projected"
    assert result.document["entities"][0]["p2"] == [1.0, 2.0]


def test_v8_bspline_curve_falls_back_to_pole_polyline() -> None:
    pole = _element(
        "BSPLINE_POLE",
        2,
        21,
        index=1,
        parent_index=0,
        vertices=(
            _point(0.0, 0.0),
            _point(1.0, 2.0),
            _point(2.0, 2.0),
            _point(3.0, 0.0),
        ),
    )
    curve = _element(
        "BSPLINE_CURVE", 1, 27, index=0, properties_raw=6291746, declared_poles=4
    )
    model = _Model((curve,), children={1: (pole,)})

    result = dgn_v8_document_to_ir(_document(model))

    entity = result.document["entities"][0]
    assert entity["kind"] == "LWPOLYLINE"
    assert entity["approximation"]["source_kind"] == "DGN_V8_BSPLINE_CURVE"
    assert len(entity["vertices"]) == 4
    diagnostic = next(
        d for d in result.diagnostics if d.code == "DGN_CURVE_APPROXIMATED"
    )
    assert diagnostic.source_kind == "BSPLINE_CURVE"


def test_v8_strict_raises_and_lenient_skips_malformed_entities() -> None:
    broken = _element("LINE", 1, 3, index=0, vertices=(_point(0.0, 0.0),))

    with pytest.raises(ImporterError):
        dgn_v8_document_to_ir(_document(_Model((broken,))))

    result = dgn_v8_document_to_ir(
        _document(_Model((broken,))), options=ImportOptions(strict=False)
    )
    assert result.document["entities"] == []
    diagnostic = next(
        d for d in result.diagnostics if d.code == "DGN_ENTITY_CONVERSION_FAILED"
    )
    assert diagnostic.source_kind == "LINE"
    assert result.statistics["skipped_entity_counts"] == {"LINE": 1}
    # The failed element has its own diagnostic; the summary does not count it again.
    assert "DGN_UNSUPPORTED_ENTITY" not in {d.code for d in result.diagnostics}


def test_v8_unknown_graphic_elements_are_counted_as_skipped() -> None:
    line = _element(
        "LINE", 1, 3, index=0, vertices=(_point(0.0, 0.0), _point(1.0, 0.0))
    )
    unknown = _element("UNKNOWN", 2, 106, index=1)
    result = dgn_v8_document_to_ir(_document(_Model((line,), unknown=(unknown,))))

    assert result.statistics["skipped_entity_counts"] == {"EXTENDED_ELEMENT": 1}


def test_v8_summary_counts_each_undrawn_element_once() -> None:
    # 0: a cell that holds a text node (1, with its text 2) and a dimension the
    # reader keeps raw (3)
    cell = _element(
        "CELL",
        10,
        2,
        index=0,
        origin=_point(0.0, 0.0),
        transform=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
    )
    node = _element("TEXT_NODE", 11, 7, index=1, parent_index=0)
    text = _element(
        "TEXT",
        12,
        17,
        index=2,
        parent_index=1,
        text="A",
        text_bytes=b"A",
        encoding="utf-8",
        origin=_point(1.0, 2.0),
        height_master=2.0,
        width_master=1.5,
        font_id=3,
        justification=8,
        rotation_degrees=0.0,
        editable_fields=0,
    )
    dimension_in_cell = _element("UNKNOWN", 13, 33, index=3, parent_index=0)
    # 4: a raster image kept raw, with two scan-line records (5, 6) as its parts
    raster = _element("UNKNOWN_COMPLEX", 14, 87, index=4)
    scan_lines = (
        _element("UNKNOWN", 15, 88, index=5, parent_index=4),
        _element("UNKNOWN", 16, 88, index=6, parent_index=4),
    )
    # 7: a B-spline knot record, which belongs to the curve before it
    knot = _element("UNKNOWN", 17, 26, index=7)
    unknown = (dimension_in_cell, raster, *scan_lines, knot)
    # As the reader lists them: the texts of a node are entities of the model.
    model = _Model(
        (cell, text),
        children={10: (node, dimension_in_cell)},
        extra=(node,),
        unknown=unknown,
    )
    model.elements = (cell, node, text, dimension_in_cell, raster, *scan_lines, knot)

    result = dgn_v8_document_to_ir(_document(model))

    assert [entity["kind"] for entity in result.document["entities"]] == [
        "INSERT",
        "TEXT",
    ]
    summary = {
        diagnostic.source_kind: diagnostic.details["count"]
        for diagnostic in result.diagnostics
        if diagnostic.code == "DGN_UNSUPPORTED_ENTITY"
    }
    assert summary == {"DIMENSION": 1, "RASTER": 1}
    assert result.statistics["skipped_entity_counts"] == summary


class _ModelWithFlags(_Model):
    """A model whose elements carry the flags ezdgn 0.4 reports."""

    def is_effectively_invisible(self, element: Any) -> bool:
        while not getattr(element, "is_invisible", False):
            index = element.parent_index
            if index is None:
                return False
            element = self.elements[index]
        return True


def _flagged(element: Any, *, invisible: bool = False, deleted: bool = False) -> Any:
    element.is_invisible = invisible
    element.is_deleted = deleted
    return element


def test_v8_elements_the_drawing_does_not_display_are_left_out() -> None:
    shown = _flagged(
        _element("LINE", 1, 3, index=0, vertices=(_point(0.0, 0.0), _point(1.0, 0.0)))
    )
    invisible = _flagged(
        _element("LINE", 2, 3, index=1, vertices=(_point(0.0, 1.0), _point(1.0, 1.0))),
        invisible=True,
    )
    # A chain that is invisible hides the line inside it.
    hidden_chain = _flagged(_element("COMPLEX_CHAIN", 3, 12, index=2), invisible=True)
    line_in_chain = _flagged(
        _element(
            "LINE",
            4,
            3,
            index=3,
            parent_index=2,
            vertices=(_point(0.0, 2.0), _point(1.0, 2.0)),
        )
    )
    deleted = _flagged(
        _element("LINE", 5, 3, index=4, vertices=(_point(0.0, 3.0), _point(1.0, 3.0))),
        deleted=True,
    )
    invisible_dimension = _flagged(_element("UNKNOWN", 6, 33, index=5), invisible=True)
    deleted_dimension = _flagged(_element("UNKNOWN", 7, 33, index=6), deleted=True)
    shown_dimension = _flagged(_element("UNKNOWN", 8, 33, index=7))
    model = _ModelWithFlags(
        (shown, invisible, hidden_chain, deleted),
        children={3: (line_in_chain,)},
        extra=(line_in_chain,),
        unknown=(invisible_dimension, deleted_dimension, shown_dimension),
    )
    model.elements = (
        shown,
        invisible,
        hidden_chain,
        line_in_chain,
        deleted,
        invisible_dimension,
        deleted_dimension,
        shown_dimension,
    )

    result = dgn_v8_document_to_ir(_document(model))

    assert [entity["kind"] for entity in result.document["entities"]] == ["LINE"]
    hidden = next(
        d for d in result.diagnostics if d.code == "DGN_HIDDEN_ELEMENTS_SKIPPED"
    )
    assert (hidden.severity, hidden.action, hidden.source_kind) == (
        "info",
        "skipped",
        None,
    )
    assert hidden.details == {
        "count": 3,
        "kinds": {"COMPLEX_CHAIN": 1, "DIMENSION": 1, "LINE": 1},
    }
    # Only the dimension the drawing displays is a skipped element.
    assert result.statistics["skipped_entity_counts"] == {"DIMENSION": 1}
    assert result.statistics["hidden_elements"] == 3
    assert result.statistics["deleted_elements"] == 2


def test_v8_tags_are_counted_only_when_microstation_draws_them() -> None:
    cell = _flagged(
        _element(
            "CELL",
            10,
            2,
            index=0,
            origin=_point(0.0, 0.0),
            transform=(1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        )
    )
    tag_in_cell = _flagged(
        _element("TAG", 11, 37, index=1, parent_index=0, value_type=3, value=7)
    )
    text_tag = _flagged(_element("TAG", 12, 37, index=2, value_type=1, value="A"))
    binary_tag = _flagged(_element("TAG", 13, 37, index=3, value_type=5, value=None))
    hidden_tag = _flagged(
        _element("TAG", 14, 37, index=4, value_type=1, value="B"), invisible=True
    )
    # A tag the reader keeps raw (stored as 3D) is counted under the same name,
    # unless its bytes say that its value is binary.
    raw_tag = _flagged(_element("UNKNOWN", 15, 37, index=5))
    raw_tag.raw.primary_bytes = bytes(0xD2) + (1).to_bytes(2, "little") + bytes(8)
    raw_binary_tag = _flagged(_element("UNKNOWN", 16, 37, index=6))
    raw_binary_tag.raw.primary_bytes = (
        bytes(0xD2) + (5).to_bytes(2, "little") + bytes(8)
    )
    model = _ModelWithFlags(
        (cell,),
        children={10: (tag_in_cell,)},
        extra=(tag_in_cell, text_tag, binary_tag, hidden_tag),
        unknown=(raw_tag, raw_binary_tag),
    )
    model.elements = (
        cell,
        tag_in_cell,
        text_tag,
        binary_tag,
        hidden_tag,
        raw_tag,
        raw_binary_tag,
    )

    result = dgn_v8_document_to_ir(_document(model))

    summary = {
        diagnostic.source_kind: diagnostic.details["count"]
        for diagnostic in result.diagnostics
        if diagnostic.code == "DGN_UNSUPPORTED_ENTITY"
    }
    assert summary == {"TAG": 3}
    assert result.statistics["skipped_entity_counts"] == {"TAG": 3}
    hidden = next(
        d for d in result.diagnostics if d.code == "DGN_HIDDEN_ELEMENTS_SKIPPED"
    )
    assert hidden.details == {"count": 1, "kinds": {"TAG": 1}}


def test_v8_document_without_models_is_rejected() -> None:
    with pytest.raises(ImporterError):
        dgn_v8_document_to_ir(_document())


def test_v8_real_fixture_converts_end_to_end() -> None:
    pytest.importorskip("ezdgn")
    from cad2d_ir.importers.dgn import convert_dgn_file_to_ir

    fixture = Path(__file__).parent / "data" / "dgn" / "test_dgnv8.dgn"
    result = convert_dgn_file_to_ir(fixture)

    document = result.document
    assert document["source"]["version"] == "V8"
    assert document["header"]["units"] == "m"

    kinds = Counter(entity["kind"] for entity in document["entities"])
    assert kinds["TEXT"] == 4
    texts = {e["text"] for e in document["entities"] if e["kind"] == "TEXT"}
    assert "myTéxt" in texts
    for entity in document["entities"]:
        if entity["kind"] == "TEXT":
            # Every text in the fixture is stored with justification 0
            # (kLeftTop), matching the ODA-generated reference expectations.
            assert entity["halign"] == "left"
            assert entity["valign"] == "top"
    assert kinds["INSERT"] == 2

    codes = {diagnostic.code for diagnostic in result.diagnostics}
    assert "DGN_3D_FLATTENED" in codes
    assert "DGN_SHARED_CELL_UNRESOLVED" in codes
    assert "DGN_ENTITY_CONVERSION_FAILED" not in codes

    statistics = result.statistics
    assert statistics["source_models"] == 1
    assert statistics["skipped_entity_counts"].get("MULTILINE") == 1


def test_v7_real_fixture_still_routes_through_open_document() -> None:
    pytest.importorskip("ezdgn")
    from cad2d_ir.importers.dgn import convert_dgn_file_to_ir

    fixture = Path(__file__).parent / "data" / "dgn" / "smalltest.dgn"
    result = convert_dgn_file_to_ir(fixture)

    document = result.document
    assert document["source"]["version"].startswith("V7")
    text = next(e for e in document["entities"] if e["kind"] == "TEXT")
    assert text["text"] == "Demo Text"
    assert text["halign"] == "left"


# ---------------------------------------------------------------------------
# Level table (ezdgn >= 0.2.8): name, number and ByLevel symbology on the layers


def _level(
    level_id: int,
    name: str,
    *,
    number: int = 0,
    weight: int = 0,
    style: int = 0,
    color: int = 0,
):
    return SimpleNamespace(
        level_id=level_id,
        number=number,
        name=name,
        line_style=style,
        line_weight=weight,
        color_index=color,
    )


def test_v8_level_table_is_applied_to_the_layers() -> None:
    walls = _element(
        "LINE", 1, 3, index=0, level=66, vertices=(_point(0.0, 0.0), _point(1.0, 0.0))
    )
    other = _element(
        "LINE", 2, 3, index=1, level=70, vertices=(_point(0.0, 1.0), _point(1.0, 1.0))
    )
    document = _document(_Model((walls, other)))
    document.levels = (
        _level(66, "Walls", number=11, weight=2, style=4, color=7),
        _level(64, "Default"),
        _level(66, "Duplicate (ignored)", weight=9),
    )
    result = dgn_v8_document_to_ir(document)
    layers = result.document["tables"]["layers"]
    assert layers["DGN_LEVEL_66"]["metadata"]["dgn"] == {
        "level": 66,
        "name": "Walls",
        "number": 11,
        "line_style": 4,
        "line_weight": 2,
        "color_index": 7,
    }
    # a level used by elements but missing from the table keeps the bare metadata
    assert layers["DGN_LEVEL_70"]["metadata"]["dgn"] == {"level": 70}
    diagnostic = next(
        d for d in result.diagnostics if d.code == "DGN_V8_LEVEL_TABLE_APPLIED"
    )
    assert diagnostic.severity == "info"
    assert diagnostic.details == {"levels": 2, "layers": 1, "undefined_levels": [70]}
    # the element keeps its own header weight (ByLevel stays the sentinel)
    assert result.document["entities"][0]["metadata"]["dgn"]["line_weight"] == 2
    validate_ir(result.document)


def test_v8_document_without_a_level_table_is_unchanged() -> None:
    line = _element(
        "LINE", 1, 3, index=0, vertices=(_point(0.0, 0.0), _point(1.0, 0.0))
    )
    result = dgn_v8_document_to_ir(_document(_Model((line,))))
    assert result.document["tables"]["layers"]["DGN_LEVEL_2"]["metadata"]["dgn"] == {
        "level": 2
    }
    assert all(d.code != "DGN_V8_LEVEL_TABLE_APPLIED" for d in result.diagnostics)


def test_v8_fixture_level_table_names_the_default_level() -> None:
    ezdgn = pytest.importorskip("ezdgn")
    if not hasattr(ezdgn, "V8Level"):
        pytest.skip("ezdgn without the level table (< 0.2.8)")
    from cad2d_ir import convert_dgn_file_to_ir

    fixture = Path(__file__).parent / "data" / "dgn" / "test_dgnv8.dgn"
    if not fixture.exists():
        pytest.skip("V8 fixture not available")
    result = convert_dgn_file_to_ir(fixture)
    layer = result.document["tables"]["layers"]["DGN_LEVEL_64"]
    assert layer["metadata"]["dgn"]["name"] == "Default"
    assert layer["metadata"]["dgn"]["line_weight"] == 0


def test_v8_text_stored_as_utf16_behind_a_byte_order_mark_is_decoded() -> None:
    # ezdgn 0.3.0 は "FF FE" + UTF-16LE の文字列(本番の V8 実ファイル 3 件、2026-10-22〜27)を
    # windows-1252 で読み、"ÿþP\x00\x01\x01r\x00…" にしていた。cad2d-ir 側でも生のバイト列から
    # 救う(0.3.1 は ezdgn 自身が utf-16-le として読む)
    raw = b"\xff\xfe" + "Pārskata plāns".encode("utf-16-le")
    text = _element(
        "TEXT",
        4,
        17,
        index=0,
        text=raw.decode("cp1252", errors="replace"),
        text_bytes=raw,
        encoding="windows-1252",
        origin=_point(1.0, 2.0),
        height_master=2.0,
        width_master=1.5,
        font_id=3,
        justification=8,
        rotation_degrees=0.0,
        editable_fields=0,
    )
    result = dgn_v8_document_to_ir(_document(_Model((text,))))

    (entity,) = [e for e in result.document["entities"] if e["kind"] == "TEXT"]
    assert entity["text"] == "Pārskata plāns"
    assert entity["metadata"]["dgn"]["text_encoding"] == "utf-16-le"
    assert result.statistics["text_encodings"] == ["utf-16-le"]
    # 0.3.1 以降の ezdgn が既に utf-16-le として読んだものはそのまま
    decoded = _element(
        "TEXT",
        5,
        17,
        index=0,
        text="Pārskata plāns",
        text_bytes=raw,
        encoding="utf-16-le",
        origin=_point(1.0, 2.0),
        height_master=2.0,
        width_master=1.5,
        font_id=3,
        justification=8,
        rotation_degrees=0.0,
        editable_fields=0,
    )
    result = dgn_v8_document_to_ir(_document(_Model((decoded,))))
    assert result.document["entities"][0]["text"] == "Pārskata plāns"
