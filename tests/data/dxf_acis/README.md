# DXF entities with ACIS data

`acadsharp_solids_AC1015.dxf`, `acadsharp_solids_AC1021.dxf` and
`acadsharp_solids_AC1032.dxf` are cut from the ASCII sample drawings of
[ACadSharp](https://github.com/DomCR/ACadSharp) (`samples/sample_AC1015_ascii.dxf`,
`samples/sample_AC1021_ascii.dxf`, `samples/sample_AC1032_ascii.dxf`), which hold
the same drawing in the R2000, R2007 and R2018 formats. ACadSharp is distributed
under the MIT License; its notice is in `LICENSE.ACadSharp.txt`.

Each file keeps, unchanged, the two 3DSOLID entities and the REGION entity of
the sample (handles `D65`, `D6A` and `D69`), the `$ACADVER` and `$INSUNITS`
header variables and, for R2018, the `ACDSDATA` section. Everything else was
left out.

The ACIS data is text of save version 400 in the R2000 file and of save
version 21200 in the R2007 file, in the groups 1 and 3 of the entities. In the
R2018 file it is binary data in the `ACDSDATA` section.
