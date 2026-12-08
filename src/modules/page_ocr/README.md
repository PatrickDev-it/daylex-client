# page-ocr

This Python package turns one page image into plain text in reading order.
PP-DocLayoutV3 finds the regions; MiniCPM-OCR 1.0 reads each region through an OpenAI-compatible server.
Every region is kept: letterhead, page number, footnotes, tables, and the words inside a stamp or a picture.
A table row becomes one line with its cells between bars.

Install with `python -m pip install .[engine]`, plus the Paddle wheel for the layout device (`paddlepaddle` for CPU,
`paddlepaddle-gpu` for CUDA). Serve the model with llama.cpp, as its authors deploy it:

```sh
llama-server --model MiniCPM-OCR-1_0-Q8_0.gguf --mmproj mmproj-model-f16-4x.gguf \
  --model-draft dspark-MiniCPM-OCR-1_0-Q8_0.gguf --spec-type draft-dspark --spec-draft-n-max 15 \
  --ctx-size 8192 --alias minicpm-ocr --jinja --reasoning off --port 8087
```

```python
from pathlib import Path
from page_ocr import PageReader, Settings

reader = PageReader(Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("PP-DocLayoutV3_infer"),
                             upright_dir=Path("paddle_upright"), device="cpu", pages_at_once=2))
page = reader.read(Path("scan.png").read_bytes())
print(page.text, page.regions, page.unread)
```

`PageReader` loads one layout model per page read at once and shares the server connection.
`read` is safe from `pages_at_once` threads. `Page.unread` counts regions the server did not answer.
Their words are missing from `text`, so the caller decides whether the page counts as read.
`Page.cut` counts regions whose answer the server stopped short (0.4.0): `finish_reason` "length", because the
server's slot or the region's token budget ran out. The SDK keeps such a region with the words that fitted and says
nothing; a page that was one table of 70 rows came back with 29 of them whole. The end of those regions is missing
from `text`.
The SDK gives a table up to 8192 tokens of answer, and a whole-page crop takes about 2400 of prompt, so a slot of
12288 holds the largest answer the SDK asks for (`--ctx-size` = 12288 × `--parallel`).
The engine writes a raised or lowered mark as inline LaTeX; `text` has its Unicode character instead (0.2.0).
A footnote mark `42.956,56$^{1}$` reads 42.956,56¹, `1$^{a}$` reads 1ª, `n$^{\circ}$` reads n° and `H$_{2}$O` reads H₂O.
A span with no such character stays as written, so a mark is never dropped and glued to its figure.
With `upright_dir`, every page goes through the orientation models (0.2.0), not only one the SDK counts six lines on.
A sideways page of one table counts two, and read sideways it lost its title and the line under it.
The page is still turned only when the orientation model and the vote of its text lines agree.
`layout_provider` names the SDK's reader of `layout_model_dir` (0.3.0): `ppdoclayout3_paddlex`, the default, for
PP-DocLayoutV3, `ppdoclayout4_paddlex` for PP-DocLayoutV4. It used to be left to the SDK, and SDK 1.0.6 made V4 its
default: an upgrade would have read V3's weights with V4's reader.
0.3.0 put `layout_provider` sixth among the `Settings` fields, and a caller giving the next ones by position had
each land one field off. 0.4.0 puts it last, where every new field goes, so the order of 0.2.0 holds again.
`ReadError` means no region came back at all. MiniCPM gives no recognition score, so `Page` has none.
Nothing outlives a call. The page, its crops and the engine's records live in a temporary folder that is removed
before `read` returns. The engine logs warnings only.

Weights and code are Apache-2.0: `openbmb/MiniCPM-OCR-1.0-gguf` revision 0133ad8db635,
`openbmb/MiniCPM-OCR-1.0-DSpark-gguf` cab493a5a265, `PaddlePaddle/PP-DocLayoutV3`, and the `minicpm-ocr` 1.0.5 SDK.

Measured on a synthetic 20-page set (clean, scanned, fax, photo; body, columns, footnotes, letterhead, table):
character error 0.006, word error 0.010, every key figure and table cell found, and letterhead, page number and
stamp kept on every page. On CPU only (8 server threads, one slot) a page takes about 48 s.

Run `python -m unittest discover -s tests` from this folder. The tests use a stand-in for the engine.
