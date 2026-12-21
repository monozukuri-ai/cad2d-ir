# Netcad NCZ test fixtures

`plan.ncz` is a synthetic Netcad drawing assembled from scratch for these
tests, record by record, in the byte layouts that `ezncz` documents
(`docs/NCZ_FORMAT.md`), with builders like those of the `ezncz` test suite
(`tests/python/samples.py`). It was **not** saved by Netcad and contains no
third-party drawing content: every name, coordinate and colour in it was
chosen for the tests. It is under the MIT license of this repository.

The drawing names Netcad 8.5.0 as its producer and lies at 500000 east,
4400000 north. Its seven layers:

| Layer | State | Content |
| --- | --- | --- |
| `0` | displayed, white | a smart object with two fields, and a cell and a rule of a table that have no position |
| `PARSEL` | displayed, red | two parcels with labels, a class name and a key: one carries the fill mark, the other stores its first point again at the end |
| `YAZI` | displayed, green | a rotated text with a width factor, and an empty text |
| `NOKTA` | displayed, magenta | a point with a name and an elevation, a point without either, a circle, an arc of a full turn, two symbols of one kind, a symbol of size zero and a mirrored insert of the definition `KUYU` |
| `YOL` | displayed, blue | a polyline with elevations in a dashed line style, a line in colour 4, a line in a colour index without a known colour and a line style without a simple pattern, an arc, a sampled curve with a gap and a clothoid |
| `ESKİ DURUM` | not displayed, a colour of its own | a rectangle with a label and a triangle with elevations |
| `PAFTA` | displayed, black | a map sheet |

Two definitions come before the model space: `KUYU` (a circle and a line),
which the model space places, and `KULLANILMAYAN`, which it does not.

| File | SHA-256 |
| --- | --- |
| `plan.ncz` | `55861af93afcae8a0911fccc2bcb0018b4e616efb9baf834c479551613fe3038` |

`.gitattributes` marks `*.ncz` as binary. Drawings saved by Netcad are
third-party material and are not included.
