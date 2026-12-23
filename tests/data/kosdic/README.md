# KOSDIC test fixtures

`plan.stp` and `plan.kos` hold one synthetic KOSDIC 1.2 drawing, written from
scratch for these tests in the STEP Part 21 text that KOSDIC files use. It was
**not** saved by KOSCAD and contains no third-party drawing content: every
name, coordinate and text in it was chosen for the tests. It is under the MIT
license of this repository.

`plan.stp` is the plain form, in ASCII, with the title in the `\X2\` escape of
STEP. `plan.kos` is the same drawing with the title in CP949 bytes, packed in a
cabinet with one MSZIP folder, the way KOSCAD packs a drawing. The comments in
`plan.stp` describe the drawing; in short:

The sheet `Main` has one view at scale 1. The window of the view and the sheet
share one box of 100 x 60 mm whose lower left corner is at (-10, -5) of the
model, so the origin of the model lies at (10, 5) on the sheet.

| Layer | Content |
| --- | --- |
| `Wall` | a closed outline of 80 x 50 mm; a line that leaves the window of the view at x = 90; a line outside the window; a diagonal that the file marks as not displayed |
| `Column` | a symbol with a circle of radius 3, placed at (20, 25) as it is and at (60, 25) at twice its size |
| `Label` | the title `평면도` centred at (40, 42), 5 mm high, in the font `Dotum.ttf`, and a filled bar below it |
| `Road` | a stroke 2 mm wide along two edges, and an arrow that narrows from 3 mm to nothing |
| `Axis` | a quarter of a circle in the dash-dot line `CENTER`, and a line of no length |
