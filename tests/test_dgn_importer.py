from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from cad2d_ir.importers.base import ImporterError, ImportOptions
from cad2d_ir.importers.dgn import dgn_drawing_to_ir
from cad2d_ir.schema import validate_ir


def _record(index: int, element_type: int, *, level: int = 2) -> SimpleNamespace:
    return SimpleNamespace(
        index=index,
        offset=index * 100,
        element_type=element_type,
        level=level,
        deleted=False,
    )


def _style(*, fill: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        color_index=3,
        line_style=0,
        line_weight=2,
        rgb=(255, 0, 0),
        fill_color_index=6 if fill else None,
        fill_rgb=(0, 255, 0) if fill else None,
    )


def _entity(kind: str, index: int, element_type: int, **values: Any) -> SimpleNamespace:
    defaults = {
        "kind": kind,
        "record": _record(index, element_type),
        "level": 2,
        "style": _style(),
        "parent_index": None,
        "association_ids": (),
        "linkages": (),
    }
    defaults.update(values)
    return SimpleNamespace(**defaults)


def _text_entity(
    index: int,
    text_bytes: bytes,
    *,
    justification: int = 0,
) -> SimpleNamespace:
    return _entity(
        "TEXT",
        index,
        17,
        text_bytes=text_bytes,
        origin_master=(0.0, 0.0),
        height_multiplier_master=2.0,
        length_multiplier_master=1.5,
        rotation_degrees=0.0,
        font_id=0,
        justification=justification,
        editable_fields=0,
    )


class _Drawing:
    def __init__(
        self,
        entities: tuple[Any, ...],
        children: dict[int, tuple[Any, ...]],
    ) -> None:
        self.entities = entities
        self._children = children
        descendants = tuple(child for values in children.values() for child in values)
        self.all_entities = (*entities, *descendants)
        self.elements = self.all_entities
        self.unsupported_elements: tuple[Any, ...] = ()
        self.active_color_table_index = None
        self.design_settings = SimpleNamespace(
            master_unit_name="mm",
            sub_unit_name="um",
            uor_per_master=1000,
            subunits_per_master=1000,
            uor_per_subunit=1,
            scale=0.001,
        )
        self.raw_scan = SimpleNamespace(
            format=SimpleNamespace(kind="V7", dimension=2),
            records=tuple(range(len(self.all_entities))),
            termination="end_marker",
            trailing_bytes=0,
        )

    def children(self, entity: Any) -> tuple[Any, ...]:
        return self._children.get(entity.record.index, ())


def test_dgn_native_entities_hierarchy_and_styles_map_to_ir() -> None:
    line = _entity(
        "LINE",
        1,
        3,
        start_master=(0.0, 0.0),
        end_master=(10.0, 5.0),
    )
    ellipse = _entity(
        "ELLIPSE",
        2,
        15,
        center_master=(5.0, 5.0),
        primary_axis_master=4.0,
        secondary_axis_master=2.0,
        rotation_degrees=30.0,
    )
    shape = _entity(
        "SHAPE",
        3,
        6,
        style=_style(fill=True),
        vertices_master=((0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 0.0)),
    )
    text = _entity(
        "TEXT",
        4,
        17,
        text_bytes="寸法".encode("cp932"),
        origin_master=(1.0, 2.0),
        height_multiplier_master=2.0,
        length_multiplier_master=1.5,
        rotation_degrees=15.0,
        font_id=3,
        justification=7,
        editable_fields=0,
    )
    cell_child = _entity(
        "LINE",
        6,
        3,
        parent_index=5,
        start_master=(20.0, 10.0),
        end_master=(21.0, 10.0),
    )
    cell = _entity(
        "CELL",
        5,
        2,
        name="DETAIL",
        cell_class=1,
        origin_master=(20.0, 10.0),
        transform=((1.0, 0.0), (0.0, 1.0)),
    )
    pole = _entity(
        "BSPLINE_POLE",
        8,
        21,
        parent_index=7,
        vertices_master=((0.0, 0.0), (1.0, 2.0), (3.0, 2.0), (4.0, 0.0)),
    )
    knot = _entity(
        "BSPLINE_KNOT",
        9,
        26,
        parent_index=7,
        values=(0.5,),
    )
    weight = _entity(
        "BSPLINE_WEIGHT",
        10,
        28,
        parent_index=7,
        values=(1.0, 1.0, 1.0, 1.0),
    )
    spline = _entity(
        "BSPLINE_CURVE",
        7,
        27,
        order=3,
        curve_type=2,
        properties=0x40,
        is_closed=False,
    )
    curve = _entity(
        "CURVE",
        11,
        11,
        vertices_master=((0.0, 0.0), (1.0, 1.0), (2.0, 0.0)),
    )
    complex_child = _entity(
        "LINE",
        13,
        3,
        parent_index=12,
        start_master=(30.0, 0.0),
        end_master=(31.0, 0.0),
    )
    complex_chain = _entity("COMPLEX_CHAIN", 12, 12)
    drawing = _Drawing(
        (line, ellipse, shape, text, cell, spline, curve, complex_chain),
        {
            5: (cell_child,),
            7: (knot, pole, weight),
            12: (complex_child,),
        },
    )

    result = dgn_drawing_to_ir(
        drawing,
        source_name="fixture.dgn",
        source_sha256="a" * 64,
        parser_version="0.1.2",
        options=ImportOptions(encoding="cp932"),
    )
    document = result.document

    assert document["source"]["format"] == "dgn"
    assert document["source"]["version"] == "V7"
    assert document["header"]["units"] == "mm"
    assert [entity["kind"] for entity in document["entities"]] == [
        "LINE",
        "ELLIPSE",
        "HATCH",
        "TEXT",
        "INSERT",
        "SPLINE",
        "LWPOLYLINE",
        "LINE",
    ]
    assert document["entities"][3]["text"] == "寸法"
    assert document["entities"][3]["halign"] == "left"
    assert document["entities"][3]["width_factor"] == pytest.approx(0.75)
    assert document["source"]["metadata"]["encoding"] == "cp932"
    assert document["source"]["metadata"]["encoding_source"] == "explicit"
    insert = document["entities"][4]
    assert insert["block"].startswith("DGN_DETAIL_5")
    assert insert["insert"] == [20.0, 10.0]
    assert "transform" not in insert
    block = document["tables"]["blocks"][insert["block"]]
    assert block["base_point"] == [20.0, 10.0]
    assert block["entities"][0]["kind"] == "LINE"
    assert block["entities"][0]["p1"] == [20.0, 10.0]
    assert block["entities"][0]["p2"] == [21.0, 10.0]
    assert block["metadata"]["dgn"] == {
        "cell_name": "DETAIL",
        "cell_class": 1,
        "source_record": "5",
        "placement_transform": [[1.0, 0.0], [0.0, 1.0]],
        "component_coordinate_space": "design",
    }
    spline_entity = document["entities"][5]
    assert spline_entity["degree"] == 2
    assert spline_entity["knots"] == [0.0, 0.0, 0.0, 0.5, 1.0, 1.0, 1.0]
    assert spline_entity["weights"] == [1.0, 1.0, 1.0, 1.0]
    assert result.statistics["converted_blocks"] == 1
    assert {diagnostic.code for diagnostic in result.diagnostics} == {
        "DGN_CURVE_APPROXIMATED",
        "DGN_COMPLEX_FLATTENED",
    }
    validate_ir(document, strict_jsonschema=True)


def test_dgn_auto_text_encoding_is_probed_once_for_the_whole_file() -> None:
    drawing = _Drawing(
        (
            _text_entity(1, b"ASCII"),
            _text_entity(2, "寸法".encode("cp932")),
        ),
        {},
    )

    result = dgn_drawing_to_ir(drawing)

    assert [entity["text"] for entity in result.document["entities"]] == [
        "ASCII",
        "寸法",
    ]
    assert result.document["source"]["metadata"]["encoding"] == "cp932"
    assert result.document["source"]["metadata"]["encoding_source"] == "cp932-probe"
    assert result.statistics["encoding"] == "cp932"
    assert result.statistics["encoding_source"] == "cp932-probe"
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "DGN_ENCODING_DETECTED"
    ]
    assert result.diagnostics[0].details == {
        "encoding": "cp932",
        "source": "cp932-probe",
        "text_elements_probed": 2,
    }


def test_dgn_wide_text_marker_is_unpacked_before_decoding() -> None:
    # 本番の実ファイル(日本語版 MicroStation): 多バイト文字を含む文字列は FF FD の後に
    # 1文字16ビット(リトルエンディアン)で入る。"立面図-2" は A7 97 CA 96 7D 90 2D 00 32 00
    wide = b"\xff\xfd\xa7\x97\xca\x96\x7d\x90\x2d\x00\x32\x00"
    drawing = _Drawing(
        (
            _text_entity(1, b"1FL"),
            _text_entity(2, wide),
            _text_entity(3, "寸法".encode("cp932")),
        ),
        {},
    )

    result = dgn_drawing_to_ir(drawing)

    texts = [e["text"] for e in result.document["entities"] if e["kind"] == "TEXT"]
    assert texts == ["1FL", "立面図-2", "寸法"]
    # 以前は FF FD が cp932 として不正で、ファイル全体が latin-1 に落ちていた
    assert result.statistics["encoding_source"] == "cp932-probe"
    assert "DGN_TEXT_DECODE_REPLACED" not in {d.code for d in result.diagnostics}


def test_dgn_auto_text_encoding_falls_back_to_latin1() -> None:
    drawing = _Drawing((_text_entity(1, b"\x82"),), {})
    drawing.design_settings.master_unit_name = "mu"

    result = dgn_drawing_to_ir(drawing)

    assert result.document["header"]["units"] == "unknown"
    assert result.document["entities"][0]["text"] == "\x82"
    assert result.document["source"]["metadata"]["encoding"] == "latin-1"
    assert result.statistics["encoding_source"] == "latin-1-fallback"
    assert {diagnostic.code for diagnostic in result.diagnostics} == {
        "DGN_ENCODING_DETECTED",
        "DGN_UNKNOWN_UNITS",
    }


def test_dgn_explicit_decode_keeps_strict_and_replacement_behavior() -> None:
    drawing = _Drawing((_text_entity(1, "寸法".encode("cp932")),), {})

    with pytest.raises(ImporterError, match="cannot be decoded as ascii"):
        dgn_drawing_to_ir(drawing, options=ImportOptions(encoding="ascii"))

    result = dgn_drawing_to_ir(
        drawing,
        options=ImportOptions(encoding="ascii", strict=False),
    )

    assert "�" in result.document["entities"][0]["text"]
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "DGN_TEXT_DECODE_REPLACED"
    ]


@pytest.mark.parametrize("justification", [0, 3, 6, 8, 9, 14])
def test_dgn_text_halign_stays_left_for_all_justifications(
    justification: int,
) -> None:
    # The stored V7 origin is the bottom-left corner of the string regardless
    # of the justification code, so re-anchoring by justification would shift
    # the text; the code is only preserved in metadata.
    drawing = _Drawing(
        (_text_entity(1, b"alignment", justification=justification),), {}
    )

    result = dgn_drawing_to_ir(drawing)

    entity = result.document["entities"][0]
    assert entity["halign"] == "left"
    assert entity["metadata"]["dgn"]["justification"] == justification
    assert entity["width_factor"] == pytest.approx(0.75)


def test_dgn_3d_design_is_projected_with_a_loss_diagnostic() -> None:
    line = _entity(
        "LINE",
        1,
        3,
        start_master=(1.0, 2.0, 3.0),
        end_master=(4.0, 5.0, 6.0),
    )
    drawing = _Drawing((line,), {})
    drawing.raw_scan.format.dimension = 3

    result = dgn_drawing_to_ir(drawing)

    assert result.document["entities"][0]["p1"] == [1.0, 2.0]
    assert result.document["entities"][0]["p2"] == [4.0, 5.0]
    assert result.document["source"]["metadata"]["dgn"]["dimension"] == 3
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "DGN_3D_FLATTENED"
    ]
    assert result.diagnostics[0].action == "projected"
    assert result.diagnostics[0].details == {
        "source_dimension": 3,
        "target_dimension": 2,
        "projection_plane": "xy",
    }
    validate_ir(result.document, strict_jsonschema=True)


def test_dgn_control_records_are_not_reported_as_unsupported_graphics() -> None:
    drawing = _Drawing((), {})
    drawing.unsupported_elements = tuple(
        SimpleNamespace(record=_record(index, element_type), common_header=object())
        for index, element_type in enumerate((5, 8, 9, 10, 37, 66), start=1)
    ) + (SimpleNamespace(record=_record(7, 33), common_header=object()),)

    result = dgn_drawing_to_ir(drawing)

    assert [
        (diagnostic.code, diagnostic.source_kind) for diagnostic in result.diagnostics
    ] == [("DGN_UNSUPPORTED_ENTITY", "DIMENSION")]
    assert result.statistics["skipped_entities"] == 1
    assert result.statistics["skipped_entity_counts"] == {"DIMENSION": 1}


@pytest.mark.parametrize(("label", "expected"), [("'", "ft"), ('"', "inch")])
def test_dgn_symbol_unit_labels_map_to_ir(label: str, expected: str) -> None:
    drawing = _Drawing((), {})
    drawing.design_settings.master_unit_name = label

    result = dgn_drawing_to_ir(drawing)

    assert result.document["header"]["units"] == expected
    assert result.diagnostics == []


def test_shared_cell_definitions_become_blocks_and_instances_affine_inserts() -> None:
    definition_line = _entity(
        "LINE",
        2,
        3,
        start_master=(0.0, 0.0),
        end_master=(-4.0, 0.0),
    )
    definition = _entity(
        "SHARED_CELL_DEFINITION",
        1,
        34,
        name="ARR",
        origin_master=(10.0, 20.0),
        transform=((1.0, 0.0), (0.0, 1.0)),
    )
    placed = _entity(
        "SHARED_CELL_INSTANCE",
        3,
        35,
        name="ARR",
        origin_master=(100.0, 200.0),
        transform=((0.0, 2.0), (-2.0, 0.0)),
    )
    dangling = _entity(
        "SHARED_CELL_INSTANCE",
        4,
        35,
        name="MISSING",
        origin_master=(0.0, 0.0),
        transform=((1.0, 0.0), (0.0, 1.0)),
    )
    drawing = _Drawing((definition, placed, dangling), {1: (definition_line,)})

    result = dgn_drawing_to_ir(drawing)

    blocks = result.document["tables"]["blocks"]
    (block_name,) = [name for name in blocks if "ARR" in name]
    assert [entity["kind"] for entity in blocks[block_name]["entities"]] == ["LINE"]
    # 定義そのものは描画エンティティを生まない
    inserts = [
        entity for entity in result.document["entities"] if entity["kind"] == "INSERT"
    ]
    assert len(inserts) == 1
    insert = inserts[0]
    assert insert["block"] == block_name
    # Affine2DはSVG順[a,b,c,d,e,f]。平行移動は origin - M·f0
    # (f0=(10,20), M=[[0,2],[-2,0]] → e=100-(0*10+2*20)=60, f=200-(-2*10+0*20)=220)
    assert insert["transform"] == pytest.approx([0.0, -2.0, 2.0, 0.0, 60.0, 220.0])
    unresolved = [
        diagnostic
        for diagnostic in result.diagnostics
        if diagnostic.code == "DGN_SHARED_CELL_UNRESOLVED"
    ]
    assert len(unresolved) == 1
    validate_ir(result.document, strict_jsonschema=True)


def test_dgn_utf16_text_with_a_byte_order_mark_is_decoded() -> None:
    # 本番の V8 実ファイル(ラトビア語・チェコ語・英語の 3 件、2026-10-22〜27): 文字列が FF FE +
    # UTF-16LE で入っていた。コードページで読むと "ÿþP\x00\x01\x01r\x00…" になり、DWG 書き出しが
    # 「text is not representable in DWG codepage 30」で落ちていた
    latvian = b"\xff\xfe" + "Pārskata plāns".encode("utf-16-le")
    czech = (
        b"\xff\xfe" + "Čerpací šachta".encode("utf-16-le") + b"\x00"
    )  # 末尾 NUL 付き
    drawing = _Drawing(
        (
            _text_entity(1, b"1FL"),
            _text_entity(2, latvian),
            _text_entity(3, czech),
            _text_entity(4, "寸法".encode("cp932")),
        ),
        {},
    )

    result = dgn_drawing_to_ir(drawing)

    texts = [e["text"] for e in result.document["entities"] if e["kind"] == "TEXT"]
    assert texts == ["1FL", "Pārskata plāns", "Čerpací šachta", "寸法"]
    # UTF-16 の文字列はコードページの推定に使わない(cp932 のまま)
    assert result.statistics["encoding_source"] == "cp932-probe"
    assert "DGN_TEXT_DECODE_REPLACED" not in {d.code for d in result.diagnostics}


def test_dgn_bytes_that_merely_start_with_ff_fe_stay_on_the_code_page_path() -> None:
    from cad2d_ir.importers.dgn import _utf16_text

    # ezdgn の名前リンケージの約束(FF FE + コードページ語 + 8 ビット文字)や奇数長は UTF-16 ではない
    assert _utf16_text(b"\xff\xfe\xe4\x04ABC") is None
    assert _utf16_text(b"\xff\xfeAB\x07\x00") is None  # 制御文字(BEL)を含む
    assert _utf16_text(b"\xff\xfe") == ""
    assert _utf16_text(b"\xfe\xff" + "Plan".encode("utf-16-be")) == "Plan"
    assert _utf16_text(b"plain") is None


def _unsupported(
    index: int,
    element_type: int,
    *,
    parent_index: int | None = None,
    deleted: bool = False,
) -> SimpleNamespace:
    record = _record(index, element_type)
    record.deleted = deleted
    return SimpleNamespace(
        kind="UNSUPPORTED",
        record=record,
        common_header=object(),
        parent_index=parent_index,
    )


def _drawing_in_file_order(
    entities: tuple[Any, ...],
    children: dict[int, tuple[Any, ...]],
    elements: tuple[Any, ...],
) -> _Drawing:
    """A drawing whose ``elements`` are indexed as the reader's are: by record."""

    drawing = _Drawing(entities, children)
    drawing.elements = elements
    drawing.unsupported_elements = tuple(
        element for element in elements if getattr(element, "kind", "") == "UNSUPPORTED"
    )
    return drawing


def test_dgn_deleted_records_are_not_part_of_the_drawing() -> None:
    kept = _entity("LINE", 0, 3, start_master=(0.0, 0.0), end_master=(1.0, 0.0))
    deleted = _entity("LINE", 1, 3, start_master=(0.0, 1.0), end_master=(1.0, 1.0))
    deleted.record.deleted = True
    deleted_dimension = _unsupported(2, 33, deleted=True)
    drawing = _drawing_in_file_order(
        (kept, deleted), {}, (kept, deleted, deleted_dimension)
    )

    result = dgn_drawing_to_ir(drawing)

    assert [entity["kind"] for entity in result.document["entities"]] == ["LINE"]
    assert result.diagnostics == []
    assert result.statistics["skipped_entities"] == 0
    assert result.statistics["skipped_entity_counts"] == {}
    assert result.statistics["deleted_elements"] == 2


def test_dgn_summary_counts_each_undrawn_element_once() -> None:
    # 0: a cell that holds a line (1) and a 3D solid the reader keeps raw (2)
    cell_line = _entity(
        "LINE", 1, 3, parent_index=0, start_master=(0.0, 0.0), end_master=(1.0, 0.0)
    )
    solid_in_cell = _unsupported(2, 19, parent_index=0)
    cell = _entity(
        "CELL",
        0,
        2,
        name="PART",
        cell_class=0,
        origin_master=(0.0, 0.0),
        transform=((1.0, 0.0), (0.0, 1.0)),
    )
    # 3: a raster image kept raw, with two scan-line records (4, 5) as its parts
    raster = _unsupported(3, 87)
    scan_lines = (
        _unsupported(4, 88, parent_index=3),
        _unsupported(5, 88, parent_index=3),
    )
    # 6, 7: two dimensions; 8: a B-spline knot record; 9: a shared cell definition
    dimensions = (_unsupported(6, 33), _unsupported(7, 33))
    knot = _unsupported(8, 26)
    definition = _unsupported(9, 34)
    drawing = _drawing_in_file_order(
        (cell,),
        {0: (cell_line, solid_in_cell)},
        (
            cell,
            cell_line,
            solid_in_cell,
            raster,
            *scan_lines,
            *dimensions,
            knot,
            definition,
        ),
    )

    result = dgn_drawing_to_ir(drawing)

    summary = {
        diagnostic.source_kind: diagnostic.details["count"]
        for diagnostic in result.diagnostics
        if diagnostic.code == "DGN_UNSUPPORTED_ENTITY"
    }
    assert summary == {"SOLID_3D": 1, "DIMENSION": 2, "RASTER": 1}
    assert result.statistics["skipped_entities"] == 4
    assert result.statistics["skipped_entity_counts"] == summary
    assert result.statistics["deleted_elements"] == 0


def test_dgn_summary_leaves_out_what_has_a_diagnostic_of_its_own() -> None:
    broken = _entity("LINE", 0, 3)  # no end points: its conversion fails
    dangling = _entity(
        "SHARED_CELL_INSTANCE",
        1,
        35,
        name="MISSING",
        origin_master=(0.0, 0.0),
        transform=((1.0, 0.0), (0.0, 1.0)),
    )
    dimension = _unsupported(2, 33)
    drawing = _drawing_in_file_order(
        (broken, dangling), {}, (broken, dangling, dimension)
    )

    result = dgn_drawing_to_ir(drawing, options=ImportOptions(strict=False))

    codes = [
        (diagnostic.code, diagnostic.source_kind) for diagnostic in result.diagnostics
    ]
    assert sorted(codes) == [
        ("DGN_ENTITY_CONVERSION_FAILED", "LINE"),
        ("DGN_SHARED_CELL_UNRESOLVED", "SHARED_CELL_INSTANCE"),
        ("DGN_UNSUPPORTED_ENTITY", "DIMENSION"),
    ]
    # The statistics still hold every entity that was not converted.
    assert result.statistics["skipped_entity_counts"] == {
        "LINE": 1,
        "DIMENSION": 1,
        "SHARED_CELL_INSTANCE": 1,
    }


def _tag(
    index: int, value_type: int, *, properties: int = 0, size: int = 172
) -> SimpleNamespace:
    """A tag record as the reader keeps it: raw bytes with the value type at 74."""
    raw = bytearray(size)
    raw[74:76] = value_type.to_bytes(2, "little")
    tag = _unsupported(index, 37)
    tag.record.raw_view = memoryview(bytes(raw))
    tag.common_header = SimpleNamespace(properties=SimpleNamespace(raw=properties))
    return tag


def test_dgn_tags_are_counted_only_when_microstation_draws_them() -> None:
    line = _entity("LINE", 0, 3, start_master=(0.0, 0.0), end_master=(1.0, 0.0))
    text_tag = _tag(1, 1)
    integer_tag = _tag(2, 3)
    real_tag = _tag(3, 4)
    binary_tag = _tag(4, 5)  # data an application keeps on an element
    hidden_tag = _tag(5, 1, properties=0x0680)
    short_tag = _tag(6, 1, size=40)  # ends before the value type
    drawing = _drawing_in_file_order(
        (line,),
        {},
        (line, text_tag, integer_tag, real_tag, binary_tag, hidden_tag, short_tag),
    )

    result = dgn_drawing_to_ir(drawing)

    summary = {
        diagnostic.source_kind: diagnostic.details["count"]
        for diagnostic in result.diagnostics
        if diagnostic.code == "DGN_UNSUPPORTED_ENTITY"
    }
    assert summary == {"TAG": 3}
    assert result.statistics["skipped_entity_counts"] == {"TAG": 3}


def test_dgn_undecoded_records_on_level_zero_are_not_drawables() -> None:
    on_level_zero = _unsupported(0, 69)
    on_level_zero.record.level = 0
    dimension = _unsupported(1, 33)
    drawing = _drawing_in_file_order((), {}, (on_level_zero, dimension))

    result = dgn_drawing_to_ir(drawing)

    assert result.statistics["skipped_entity_counts"] == {"DIMENSION": 1}


def test_dgn_undecoded_elements_are_named_by_their_element_type() -> None:
    kept_raw = (
        _unsupported(0, 22),
        _unsupported(1, 23),
        _unsupported(2, 36),
        _unsupported(3, 56),  # a type without a name keeps its number
    )
    drawing = _drawing_in_file_order((), {}, kept_raw)

    result = dgn_drawing_to_ir(drawing)

    assert result.statistics["skipped_entity_counts"] == {
        "CONE": 1,
        "MULTILINE": 1,
        "POINT_STRING": 1,
        "TYPE_56": 1,
    }
