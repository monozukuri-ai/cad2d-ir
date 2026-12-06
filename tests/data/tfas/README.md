# Tfas test fixtures

`sheets.tfs` is a synthetic CADWe'll Tfas drawing assembled from scratch for
these tests with the record builders of the `eztfas` test suite
(`tests/python`). It was **not** saved by Tfas and contains no third-party
drawing content: every name, coordinate and colour in it was chosen for the
tests. It is under the MIT license of this repository.

The drawing is at 1:50 on an A3 sheet (21000 by 14850 in drawing coordinates)
and has a layer table with three Tfas layers, one of them not displayed. Its
four sheets:

| Sheet | State | Content |
| --- | --- | --- |
| `建築` | model layout, displayed | four wall lines that follow their layer, a reference line (reference colour, centre line type) and a room name sized in drawing coordinates and anchored at its centre |
| `衛生` | model layout, displayed, current | a pipe (two blue lines of 0.2 mm, a red centre line and a joined end that is not drawn), an arc, a circle with an RGB colour, an elliptical arc, a duct whose fill belongs to an outline that is not drawn, a text sized on paper, a text of two lines, a stored point, a circle on the Tfas layer that is not displayed and a list of 3D vertices |
| `予備` | model layout, not displayed | one line whose colour and line type are defined in the other sheets |
| `印刷` | print layout | a frame and a text (the importer skips this sheet) |

| File | SHA-256 |
| --- | --- |
| `sheets.tfs` | `0050519575fbe5fb3ccf93ff3ad7e96368eca53e8dc0327d9359de76785fae3a` |

`.gitattributes` marks `*.tfs`, `*.tfx` and `*.tft` as binary. Drawings saved
by Tfas are vendor or third-party material and are not included.
