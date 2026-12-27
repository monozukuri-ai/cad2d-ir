from __future__ import annotations

import json
from pathlib import Path

import pytest

from cad2d_ir import convert_file_to_ir, detect_source_format
from cad2d_ir.cli import main
from cad2d_ir.importers import UnsupportedSourceFormatError


def test_detect_source_format_is_case_insensitive() -> None:
    assert detect_source_format("drawing.DXF") == "dxf"
    assert detect_source_format("drawing.JWW") == "jww"
    assert detect_source_format("symbol.JWS") == "jws"
    assert detect_source_format("symbol.JWK") == "jwk"
    assert detect_source_format("drawing.DWG") == "dwg"
    assert detect_source_format("drawing.DGN") == "dgn"
    assert detect_source_format("drawing.DWF") == "dwf"
    assert detect_source_format("drawing.DWFX") == "dwf"
    assert detect_source_format("drawing.IDW") == "idw"
    assert detect_source_format("sheet.PDF") == "pdf"
    assert detect_source_format("drawing.MI") == "mi"
    assert detect_source_format("drawing.BI") == "mi"
    assert detect_source_format("drawing.SFC") == "sxf"
    assert detect_source_format("drawing.TFS") == "tfas"
    assert detect_source_format("drawing.NCZ") == "ncz"
    assert detect_source_format("drawing.KOS") == "kosdic"
    assert detect_source_format("drawing.VWX") == "vwx"

    with pytest.raises(UnsupportedSourceFormatError):
        detect_source_format("drawing.bin")


def test_generic_file_import_and_cli_support_dxf(tmp_path: Path) -> None:
    source = tmp_path / "line.dxf"
    output = tmp_path / "line.json"
    source.write_text(
        "0\nSECTION\n2\nENTITIES\n0\nLINE\n10\n0\n20\n0\n11\n1\n21\n1\n0\nENDSEC\n0\nEOF\n",
        encoding="utf-8",
    )

    result = convert_file_to_ir(source)
    assert result.document["version"] == "0.3.0"
    assert result.document["source"]["format"] == "dxf"
    assert result.document["source"]["name"] == "line.dxf"
    assert result.document["source"]["metadata"]["encoding"] == "utf-8"
    assert result.statistics["converted_entity_counts"] == {"LINE": 1}

    assert main(["import", str(source), "-o", str(output), "--pretty"]) == 0
    written = json.loads(output.read_text(encoding="utf-8"))
    assert written["entities"][0]["kind"] == "LINE"


def test_registry_dispatches_optional_adapters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cad2d_ir.importers import (
        dgn,
        dracad,
        dwf,
        dwg,
        edrawings,
        exb,
        icad,
        idw,
        jww,
        kosdic,
        mi,
        ncz,
        sxf,
        tfas,
    )

    calls: list[tuple[str, Path]] = []

    def fake_dwg(path: Path, *, options: object) -> str:
        calls.append(("dwg", path))
        return "dwg-result"

    def fake_sxf(path: Path, *, options: object) -> str:
        calls.append(("sxf", path))
        return "sxf-result"

    def fake_dgn(path: Path, *, options: object) -> str:
        calls.append(("dgn", path))
        return "dgn-result"

    def fake_dwf(path: Path, *, options: object) -> str:
        calls.append(("dwf", path))
        return "dwf-result"

    def fake_mi(path: Path, *, options: object) -> str:
        calls.append(("mi", path))
        return "mi-result"

    def fake_idw(path: Path, *, options: object) -> str:
        calls.append(("idw", path))
        return "idw-result"

    def fake_jws(path: Path, *, options: object) -> str:
        calls.append(("jws", path))
        return "jws-result"

    def fake_jwk(path: Path, *, options: object) -> str:
        calls.append(("jwk", path))
        return "jwk-result"

    def fake_exb(path: Path, *, options: object) -> str:
        calls.append(("exb", path))
        return "exb-result"

    def fake_dracad(path: Path, *, options: object) -> str:
        calls.append(("dracad", path))
        return "dracad-result"

    def fake_tfas(path: Path, *, options: object) -> str:
        calls.append(("tfas", path))
        return "tfas-result"

    def fake_ncz(path: Path, *, options: object) -> str:
        calls.append(("ncz", path))
        return "ncz-result"

    def fake_kosdic(path: Path, *, options: object) -> str:
        calls.append(("kosdic", path))
        return "kosdic-result"

    def fake_icad(path: Path, *, options: object) -> str:
        calls.append(("icd", path))
        return "icd-result"

    def fake_edrw(path: Path, *, options: object) -> str:
        calls.append(("edrw", path))
        return "edrw-result"

    monkeypatch.setattr(dwg, "convert_dwg_file_to_ir", fake_dwg)
    monkeypatch.setattr(dgn, "convert_dgn_file_to_ir", fake_dgn)
    monkeypatch.setattr(dwf, "convert_dwf_file_to_ir", fake_dwf)
    monkeypatch.setattr(mi, "convert_mi_file_to_ir", fake_mi)
    monkeypatch.setattr(idw, "convert_idw_file_to_ir", fake_idw)
    monkeypatch.setattr(jww, "convert_jws_file_to_ir", fake_jws)
    monkeypatch.setattr(jww, "convert_jwk_file_to_ir", fake_jwk)
    monkeypatch.setattr(exb, "convert_exb_file_to_ir", fake_exb)
    monkeypatch.setattr(dracad, "convert_dracad_file_to_ir", fake_dracad)
    monkeypatch.setattr(icad, "convert_icad_file_to_ir", fake_icad)
    monkeypatch.setattr(edrawings, "convert_edrw_file_to_ir", fake_edrw)
    monkeypatch.setattr(sxf, "convert_sxf_file_to_ir", fake_sxf)
    monkeypatch.setattr(tfas, "convert_tfas_file_to_ir", fake_tfas)
    monkeypatch.setattr(ncz, "convert_ncz_file_to_ir", fake_ncz)
    monkeypatch.setattr(kosdic, "convert_kosdic_file_to_ir", fake_kosdic)

    dwg_path = tmp_path / "drawing.dwg"
    dgn_path = tmp_path / "drawing.dgn"
    dwf_path = tmp_path / "drawing.dwfx"
    mi_path = tmp_path / "drawing.mi"
    idw_path = tmp_path / "drawing.idw"
    jws_path = tmp_path / "symbol.jws"
    jwk_path = tmp_path / "symbol.JWK"
    exb_path = tmp_path / "drawing.exb"
    icd_path = tmp_path / "part.icd"
    edrw_path = tmp_path / "drawing.EDRW"
    sxf_path = tmp_path / "drawing.p21"
    dracad_paths = [
        tmp_path / f"drawing.{suffix}" for suffix in ("mpz", "MPS", "mpx", "mpuw")
    ]
    assert convert_file_to_ir(dwg_path) == "dwg-result"
    assert convert_file_to_ir(dgn_path) == "dgn-result"
    assert convert_file_to_ir(dwf_path) == "dwf-result"
    assert convert_file_to_ir(mi_path) == "mi-result"
    assert convert_file_to_ir(idw_path) == "idw-result"
    assert convert_file_to_ir(jws_path) == "jws-result"
    assert convert_file_to_ir(jwk_path) == "jwk-result"
    assert convert_file_to_ir(exb_path) == "exb-result"
    assert convert_file_to_ir(icd_path) == "icd-result"
    assert convert_file_to_ir(edrw_path) == "edrw-result"
    assert convert_file_to_ir(sxf_path) == "sxf-result"
    for dracad_path in dracad_paths:
        assert convert_file_to_ir(dracad_path) == "dracad-result"
    tfas_paths = [tmp_path / f"drawing.{suffix}" for suffix in ("tfs", "TFX", "tft")]
    for tfas_path in tfas_paths:
        assert convert_file_to_ir(tfas_path) == "tfas-result"
    ncz_path = tmp_path / "plan.NCZ"
    assert convert_file_to_ir(ncz_path) == "ncz-result"
    kos_path = tmp_path / "plan.KOS"
    assert convert_file_to_ir(kos_path) == "kosdic-result"
    # The plain form of KOSDIC shares its suffix with other STEP files.
    stp_path = tmp_path / "plan.stp"
    with pytest.raises(UnsupportedSourceFormatError):
        convert_file_to_ir(stp_path)
    assert convert_file_to_ir(stp_path, source_format="kosdic") == "kosdic-result"
    assert calls == [
        ("dwg", dwg_path),
        ("dgn", dgn_path),
        ("dwf", dwf_path),
        ("mi", mi_path),
        ("idw", idw_path),
        ("jws", jws_path),
        ("jwk", jwk_path),
        ("exb", exb_path),
        ("icd", icd_path),
        ("edrw", edrw_path),
        ("sxf", sxf_path),
        *(("dracad", dracad_path) for dracad_path in dracad_paths),
        *(("tfas", tfas_path) for tfas_path in tfas_paths),
        ("ncz", ncz_path),
        ("kosdic", kos_path),
        ("kosdic", stp_path),
    ]


def test_ir2dxf_cli_accepts_target_version_and_dimension_mode(
    tmp_path: Path,
) -> None:
    source = tmp_path / "drawing.json"
    output = tmp_path / "drawing-r12.dxf"
    source.write_text(
        json.dumps(
            {
                "format": "cad2d-ir",
                "version": "0.2.0",
                "header": {
                    "units": "mm",
                    "angle_unit": "deg",
                    "coord_space": "world",
                },
                "entities": [
                    {
                        "id": "E1",
                        "kind": "LWPOLYLINE",
                        "vertices": [[0, 0], [1, 0], [1, 1]],
                    },
                    {
                        "id": "T1",
                        "kind": "TEXT",
                        "layer": "日本語レイヤ",
                        "insert": [0, 0],
                        "height": 1,
                        "text": "寸法",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    assert (
        main(
            [
                "ir2dxf",
                str(source),
                "-o",
                str(output),
                "--target-version",
                "AC1009",
                "--generic-dimensions",
                "explode",
                "--encoding",
                "cp932",
            ]
        )
        == 0
    )
    raw = output.read_bytes()
    # the file has CR and LF, as the files of AutoCAD have
    assert raw.count(b"\n") == raw.count(b"\r\n") > 0
    dxf_text = raw.decode("cp932").replace("\r\n", "\n")
    assert "日本語レイヤ".encode("utf-8") not in raw
    assert "$ACADVER\n1\nAC1009" in dxf_text
    assert "日本語レイヤ" in dxf_text
    assert "寸法" in dxf_text
    assert "$DWGCODEPAGE\n3\nANSI_932" in dxf_text
    assert "\nPOLYLINE\n" in dxf_text
    assert "\nLWPOLYLINE\n" not in dxf_text
