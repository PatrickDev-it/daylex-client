# Reusable modules

Each folder owns an independently installable package. The server consumes its public API.
`bounded_planner` supplies the typed planning boundary and optional SDK transports.
`page_ocr` reads one page image into plain text with MiniCPM-OCR 1.0 and PP-DocLayoutV3; its tests need neither.

```check
python -m unittest discover -s bounded_planner/tests -t bounded_planner
python -m unittest discover -s page_ocr/tests -t page_ocr
```
