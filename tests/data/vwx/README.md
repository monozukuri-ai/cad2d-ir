# Vectorworks test fixtures

`plan.vwx` and `empty.vwx` are synthetic drawings in the Vectorworks 2022
record layout, written record by record for these tests with the builders of
the `ezvwx` test suite. They were **not** saved by Vectorworks and contain no
third-party drawing content: every name, coordinate and text in them was
chosen for the tests. They are under the MIT license of this repository.

`plan.vwx` (millimetres):

| Where | Content |
| --- | --- |
| design layer `平面` (visible) | a line from (0, 0) to (300, 140); above it a rectangle of 200 x 90 at (40, 20) with a white solid fill and a black outline; the text `VWX`; a line at y = 150 in the class `非表示`, which the drawing hides |
| design layer `別階` (hidden in the saved file) | a line at y = 200 |
| sheet layer `Sht-1` | a line on the paper, and a viewport at 1:6 that shows the layer `平面` with the class `非表示` switched on. The printable area is 304.8 x 203.2 mm (the paper 320.04 x 213.36 mm with margins of 5.08, 7.62, 10.16 and 2.54 mm), and its centre is at (30, -20) of the sheet |

`empty.vwx` has one design layer and nothing on it.
