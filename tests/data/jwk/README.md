# JWK test fixtures

Registered symbols of the DOS Jw_cad format (`jw_cad(c)sym`) copied
byte-for-byte from the `ezjww` repository's `jwk_samples/native/`. They were
made for the `ezjww` JWK reader from original generated geometry and text and
registered with Jw_cad 10.02.1 under Wine on Linux on 2026-12-16. They contain
no third-party drawing content and are redistributed under the preserved
[`ezjww` MIT license](../jws/LICENSE.ezjww.txt). No Jw_cad executable or
installed symbol library is included.

```text
repository: https://github.com/monozukuri-ai/ezjww
commit:     712495d83f41e60a4777f602198fe253de9ab3f7 (0.8.0)
paths:      jwk_samples/native/*.jwk
```

Every symbol was registered with its base point at `(10, 20)` of the input
drawing, which is the origin of the stored coordinates. `.gitattributes` marks
`*.jwk` as binary.

| File | Saved scale | Records | Purpose | SHA-256 |
| --- | --- | --- | --- | --- |
| `m01.jwk` | 1/1 | 3 lines, 2 arcs, 1 point, 2 texts | several layers, CP932 and vertical text | `1588bb31be4307c2922f3edb6e3f76b4e297e394f9214e9e3ca4bf3e2dff8bdd` |
| `m50.jwk` | 1/50 | as `m01` | the same drawing saved at 1/50 | `26419e8dc0052d9b48d0b06f36ce7097b2b8c62668bdd999a5137504a6877af5` |
| `g50.jwk` | 1/50 | 3 lines | two layer groups, one saved scale | `b38a8ba16e4963fe554fa1c60fa0b485bead787b6e1941291bab7a2ca3c0b1f1` |
| `shp.jwk` | 1/1 | 3 lines, 3 arcs | circle, tilted ellipse, arc across 0 degrees | `114b4bb2b90c06ac3151d70f660d1d7a5efde15b430e77117592e854e9546161` |
| `free.jwk` | 1/1 | 2 lines, 2 texts | a text registered wider than its preset | `41044925b5052e8b0efb763598cc19dbe2191b401ca53182ac2f39c1f41db875` |
| `geom.jwk` | 1/1 | 6 lines, 4 arcs, 1 point, 1 text | solids and a dimension as Jw_cad registers them | `87a3b236edb5f398d5a3af0a114e4efcecc37533defad6026fc1c7b09dda6383` |
| `imag.jwk` | 1/1 | 2 lines, 1 text | an image placement without its bitmap | `040ab011427906e6cfb09c01e42732b86e800937208f960ba74df095fb5c9e1a` |

`m50.converted.jws` is `jwk_samples/converted/m50.jws` of the same commit: the
JWS that the batch conversion of Jw_cad 10.02.1 wrote from `m50.jwk`
(SHA-256 `dbf2910923e2b1121cde5fd0811d15ee669298a92de39dadb80fabc8c53c967b`).
The tests compare the two imports.
