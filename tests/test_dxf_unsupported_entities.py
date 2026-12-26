"""What the DXF reader leaves out, counted by kind, and tables drawn through their block."""

from __future__ import annotations

import gc
import weakref
from pathlib import Path
from typing import Any

from cad2d_ir.codecs.dxf import _HandleReferences, dxf_to_ir
from cad2d_ir.diagnostics import source_kind_name
from cad2d_ir.importers import import_file
from cad2d_ir.importers.base import ImportDiagnostic
from cad2d_ir.schema import validate_ir

Pairs = list[tuple[int, Any]]


def _dxf(
    entities: list[Pairs], *, tables: Pairs | None = None, blocks: Pairs | None = None
) -> str:
    pairs: Pairs = []
    if tables:
        pairs += [(0, "SECTION"), (2, "TABLES"), *tables, (0, "ENDSEC")]
    if blocks:
        pairs += [(0, "SECTION"), (2, "BLOCKS"), *blocks, (0, "ENDSEC")]
    pairs += [(0, "SECTION"), (2, "ENTITIES")]
    for record in entities:
        pairs += record
    pairs += [(0, "ENDSEC"), (0, "EOF")]
    return "\n".join(f"{code}\n{value}" for code, value in pairs) + "\n"


def _line(handle: str, x: float = 0.0, *common: tuple[int, Any]) -> Pairs:
    return [
        (0, "LINE"),
        (5, handle),
        *common,
        (8, "0"),
        (10, x),
        (20, 0),
        (11, x + 1),
        (21, 0),
    ]


def _record(kind: str, handle: str, *extra: tuple[int, Any]) -> Pairs:
    return [(0, kind), (5, handle), (8, "0"), (10, 1), (20, 2), (30, 0), *extra]


def _block(name: str, *records: Pairs) -> Pairs:
    pairs: Pairs = [
        (0, "BLOCK"),
        (8, "0"),
        (2, name),
        (70, 0),
        (10, 0),
        (20, 0),
        (30, 0),
    ]
    for record in records:
        pairs += record
    return [*pairs, (0, "ENDBLK"), (8, "0")]


def _read(text: str) -> tuple[dict[str, Any], list[ImportDiagnostic], list[str]]:
    diagnostics: list[ImportDiagnostic] = []
    warnings: list[str] = []
    document = dxf_to_ir(text, diagnostics=diagnostics, warnings=warnings)
    validate_ir(document, strict_jsonschema=True)
    return document, diagnostics, warnings


def _by_code(diagnostics: list[ImportDiagnostic], code: str) -> list[ImportDiagnostic]:
    return [diagnostic for diagnostic in diagnostics if diagnostic.code == code]


def test_unsupported_entities_are_counted_by_kind_for_the_whole_file() -> None:
    text = _dxf(
        [
            _line("A1"),
            _record("XLINE", "A2", (11, 1), (21, 0), (31, 0)),
            _record("3DSOLID", "A3"),
            _record("XLINE", "A4", (11, 0), (21, 1), (31, 0)),
            # In a paper-space layout.
            _record("3DSOLID", "A5", (67, 1)),
        ],
        blocks=_block(
            "PART", _line("B1"), _record("XLINE", "B2"), _record("RAY", "B3")
        ),
    )

    document, diagnostics, warnings = _read(text)

    assert [entity["kind"] for entity in document["entities"]] == ["LINE"]
    assert len(document["tables"]["blocks"]["PART"]["entities"]) == 1
    summaries = _by_code(diagnostics, "DXF_UNSUPPORTED_ENTITY")
    assert [
        (d.source_kind, d.details, d.severity, d.action, d.source_id) for d in summaries
    ] == [
        ("3DSOLID", {"count": 2}, "warning", "skipped", None),
        ("RAY", {"count": 1}, "warning", "skipped", None),
        ("XLINE", {"count": 3}, "warning", "skipped", None),
    ]
    assert summaries[2].message == "Skipped 3 unsupported DXF XLINE entities."
    # One warning per kind, and none per record.
    assert warnings == [summary.message for summary in summaries]


def test_records_that_put_nothing_on_a_drawing_are_not_counted_as_left_out() -> None:
    text = _dxf(
        [
            _line("A1"),
            _record("LIGHT", "A2"),
            _record("LIGHT", "A3"),
            _record("CAMERA", "A4"),
            # A viewport is the window of a sheet: in model space it shows nothing.
            _record("VIEWPORT", "A5", (40, 100), (41, 50)),
            # Records that belong to an entity that is not there.
            [(0, "VERTEX"), (5, "A6"), (8, "0"), (10, 0), (20, 0)],
            [(0, "SEQEND"), (5, "A7"), (8, "0")],
        ]
    )

    document, diagnostics, warnings = _read(text)

    assert [entity["kind"] for entity in document["entities"]] == ["LINE"]
    assert not _by_code(diagnostics, "DXF_UNSUPPORTED_ENTITY")
    (ignored,) = _by_code(diagnostics, "DXF_NONGRAPHIC_ENTITY_IGNORED")
    assert (ignored.severity, ignored.action, ignored.source_kind) == (
        "info",
        None,
        None,
    )
    assert ignored.details == {
        "count": 6,
        "kinds": {"CAMERA": 1, "LIGHT": 2, "SEQEND": 1, "VERTEX": 1, "VIEWPORT": 1},
    }
    assert warnings == []


def test_a_kind_name_from_the_file_is_kept_as_an_identifier() -> None:
    long_name = "AEC_" + "X" * 60
    text = _dxf([_line("A1"), _record("my.entity<1>", "A2"), _record(long_name, "A3")])

    _document, diagnostics, _warnings = _read(text)

    assert [d.source_kind for d in _by_code(diagnostics, "DXF_UNSUPPORTED_ENTITY")] == [
        ("AEC_" + "X" * 60)[:48],
        "MY_ENTITY_1_",
    ]
    assert source_kind_name(" acad_proxy_entity ") == "ACAD_PROXY_ENTITY"
    assert source_kind_name("") == "UNKNOWN"


def _application_entity(kind: str, handle: str, picture_bytes: int | None) -> Pairs:
    """An entity of an application with the proxy graphic it stores."""
    pairs: Pairs = [(0, kind), (5, handle), (100, "AcDbEntity"), (8, "0")]
    if picture_bytes is not None:
        pairs += [(160, picture_bytes), (310, "08000000" + "00000000")]
    return [*pairs, (100, "AcDbCustomEntity"), (92, 8), (10, 1), (20, 2)]


def test_application_entity_with_an_empty_picture_is_not_counted_as_left_out() -> None:
    text = _dxf(
        [
            _line("A1"),
            # The stored picture is its header alone: nothing is drawn for it.
            _application_entity("AEC_ANCHOR", "A2", 8),
            _application_entity("AEC_ANCHOR", "A3", 8),
            _application_entity("AEC_TAG", "A4", 8),
            # A picture with something in it, and no stored picture.
            _application_entity("AEC_WALL", "A5", 4808),
            _application_entity("AEC_WALL", "A6", None),
            # A proxy entity states the size of its picture in its own data.
            [
                (0, "ACAD_PROXY_ENTITY"),
                (5, "A7"),
                (100, "AcDbEntity"),
                (8, "0"),
                (100, "AcDbProxyEntity"),
                (90, 498),
                (91, 500),
                (92, 8),
                (310, "0800000000000000"),
                (93, 64),
            ],
            # The program draws an underlay from another file, whatever the picture.
            _application_entity("PDFUNDERLAY", "A8", 8),
        ]
    )

    _document, diagnostics, warnings = _read(text)

    assert [
        (d.source_kind, d.details["count"])
        for d in _by_code(diagnostics, "DXF_UNSUPPORTED_ENTITY")
    ] == [("AEC_WALL", 2), ("PDFUNDERLAY", 1)]
    (unshown,) = _by_code(diagnostics, "DXF_EMPTY_PROXY_GRAPHIC_IGNORED")
    assert (unshown.severity, unshown.action, unshown.source_kind) == (
        "info",
        None,
        None,
    )
    # Four entities of three kinds (the proxy entity is one of them).
    assert unshown.details == {"count": 4, "kinds": 3}
    assert len(warnings) == 2


def test_import_file_counts_what_was_left_out_once(tmp_path: Path) -> None:
    zero_circle = [(0, "CIRCLE"), (5, "C1"), (8, "0"), (10, 0), (20, 0), (40, 0)]
    path = tmp_path / "unsupported.dxf"
    path.write_text(
        _dxf(
            [
                _line("A1"),
                zero_circle,
                _record("XLINE", "A2"),
                _record("XLINE", "A3"),
                _record("REGION", "A4"),
                _record("LIGHT", "A5"),
            ]
        ),
        encoding="utf-8",
    )

    result = import_file(path)

    codes = [diagnostic.code for diagnostic in result.diagnostics]
    # The summaries are structured: they are not wrapped as parser warnings.
    assert "DXF_IMPORT_WARNING" not in codes
    assert codes.count("DXF_UNSUPPORTED_ENTITY") == 2
    assert result.statistics["converted_entities"] == 1
    # The light is no entity of the drawing.
    assert result.statistics["skipped_entities"] == 4
    assert result.statistics["skipped_entity_counts"] == {
        "CIRCLE": 1,
        "REGION": 1,
        "XLINE": 2,
    }


def _table(handle: str, block: str, *common: tuple[int, Any]) -> Pairs:
    return [
        (0, "ACAD_TABLE"),
        (5, handle),
        (100, "AcDbEntity"),
        (8, "TABLES"),
        *common,
        (100, "AcDbBlockReference"),
        (2, block),
        (10, 100),
        (20, 50),
        (30, 0),
        (100, "AcDbTable"),
        (342, "87"),
        # Of the table: the direction of its rows and the sizes of its cells.
        (11, 1),
        (21, 0),
        (31, 0),
        (91, 2),
        (92, 2),
        (141, 9),
        (142, 30),
        (41, 0.5),
        (50, 30),
    ]


def test_table_is_the_reference_to_the_block_that_holds_what_it_draws() -> None:
    text = _dxf(
        [_line("A1"), _table("A2", "*T1", (62, 3)), _table("A3", "*t1")],
        blocks=_block("*T1", _line("B1"), _line("B2", 5.0)),
    )

    document, diagnostics, warnings = _read(text)

    line, first, second = document["entities"]
    assert (first["kind"], first["block"], first["insert"]) == (
        "INSERT",
        "*T1",
        [100.0, 50.0],
    )
    assert (first["layer"], first["color"]) == ("TABLES", 3)
    assert first["source"] == {"format": "dxf", "id": "A2", "kind": "ACAD_TABLE"}
    # Groups of the table itself (41, 50) are no scale and no rotation of the block.
    assert "scale" not in first and "rotation" not in first
    # The name is the one of the block, whatever the case the table spells it in.
    assert second["block"] == "*T1"
    (drawn,) = _by_code(diagnostics, "DXF_TABLE_AS_BLOCK")
    assert (drawn.severity, drawn.action, drawn.source_kind) == (
        "info",
        "converted",
        "ACAD_TABLE",
    )
    assert drawn.details == {"count": 2}
    assert not _by_code(diagnostics, "DXF_UNSUPPORTED_ENTITY")
    assert warnings == []


def test_table_without_its_block_is_counted_as_left_out() -> None:
    text = _dxf(
        [_line("A1"), _table("A2", "*T7"), [(0, "ACAD_TABLE"), (5, "A3"), (8, "0")]],
        blocks=_block("*T1", _line("B1")),
    )

    document, diagnostics, _warnings = _read(text)

    assert [entity["kind"] for entity in document["entities"]] == ["LINE"]
    assert not _by_code(diagnostics, "DXF_TABLE_AS_BLOCK")
    (skipped,) = _by_code(diagnostics, "DXF_UNSUPPORTED_ENTITY")
    assert (skipped.source_kind, skipped.details) == ("ACAD_TABLE", {"count": 2})



def test_table_whose_placement_is_not_a_finite_number_is_counted_as_left_out() -> None:
    broken = [
        (code, "nan") if code == 10 else (code, value)
        for code, value in _table("A2", "*T1")
    ]
    text = _dxf(
        [_line("A1"), broken, _table("A3", "*T1")],
        blocks=_block("*T1", _line("B1")),
    )

    document, diagnostics, _warnings = _read(text)

    assert [entity["source"]["id"] for entity in document["entities"]] == ["A1", "A3"]
    (drawn,) = _by_code(diagnostics, "DXF_TABLE_AS_BLOCK")
    assert drawn.details == {"count": 1}
    (skipped,) = _by_code(diagnostics, "DXF_UNSUPPORTED_ENTITY")
    assert (skipped.source_kind, skipped.details) == ("ACAD_TABLE", {"count": 1})


def test_what_a_read_looks_up_by_handle_is_freed_without_the_collector() -> None:
    # It holds the pairs of two sections of the file: referring to itself
    # would keep them until the collector runs.
    references = _HandleReferences([], [])
    assert references.lookup.block_name(1) is None
    alive = weakref.ref(references)
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        del references
        assert alive() is None
    finally:
        if was_enabled:
            gc.enable()
