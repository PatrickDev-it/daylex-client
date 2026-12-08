# page-ocr

This Python package turns one page image into plain text in reading order.
PP-DocLayoutV3 finds the regions; MiniCPM-OCR 1.0 reads each region through an OpenAI-compatible server.
Every region is kept: letterhead, page number, footnotes, tables, and the words inside a stamp or a picture.
A table row becomes one line with its cells between bars. A cell that merges columns or rows (`colspan`, `rowspan`)
keeps its text at its first place and leaves the others it covers empty, so every value stays under its header and no
word is on the page twice; a merge covers at most 50 columns or rows, and a table whose merges cover more than 10 000
cells is read without them.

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

settings = Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("PP-DocLayoutV3_infer"),
                    upright_dir=Path("paddle_upright"), device="cpu", pages_at_once=2, context_tokens=8192)
with PageReader(settings) as reader:
    page = reader.read(Path("scan.png").read_bytes(), deadline_s=180)
    print(page.text, page.regions, page.unread, page.notes)
```

`PageReader` loads one layout model per page read at once and shares the server connection.
`read` is safe from `pages_at_once` threads. `close()`, or leaving the `with` block, waits for the pages being read,
stops the layout models and lets go of them; a closed reader raises `RuntimeError` from `read`, and closing it again
does nothing.
`context_tokens` is the context the server gives one request, prompt and answer together: its slot, which for
llama-server is `--ctx-size` divided by `--parallel` when its cache is not unified. It has no default, because the
module cannot know it; it is given by name, and it is the only thing the SDK is told of the server's context: the SDK
caps a region's answer by it. `startup_timeout_s` (how long the server may take to answer its health
check when the reader is made) and `request_ready_timeout_s` (how long a region's request is tried again while the
server answers nothing) are settings too, 60 and 30 seconds. `Settings` refuses a number that cannot be one: a count
below 1, a time that is not above 0, `bool`, NaN and infinity.
`read`'s `deadline_s` is what the whole page may take, layout included (no limit when omitted). Every region's request
waits what is left of it, never more than `request_timeout_s`, which is the longest one region may wait. When the time
runs out, the regions not yet asked are left unread: the page comes back with the words of the ones read, `unread`
counting the others and `notes` holding `"deadline"`. A page therefore ends at its deadline, not at the deadline of
each of its regions.
`Page.regions` 0 is a page the layout model found no region on: a blank sheet and a layout failure look alike, so the
caller decides which it is. `Page.notes` holds codes for what happened to the page besides its words: `"deadline"`, and
`"cleanup_failed"` when its temporary folder was not entirely removed (a failed page says it in a note of its error).
`Page.unread` counts regions the server did not answer. The engine calls such a page `partial_failed` and writes the
words of the others, which are in `text`. Their words are missing from `text`, so the caller decides whether the page
counts as read.
`Page.cut` counts regions whose answer the server stopped short (0.4.0): `finish_reason` "length", because the
server's slot or the region's token budget ran out. The SDK keeps such a region with the words that fitted and says
nothing; a page that was one table of 70 rows came back with 29 of them whole. The end of those regions is missing
from `text`. The answers are counted where the engine reads them (its dialect's `parse_response`), whichever of its
methods asked, and a page whose regions were read with no answer of the server seen raises `ReadError`: a cut would
pass for a whole region.
The SDK gives a table up to 8192 tokens of answer, and a whole-page crop takes about 2400 of prompt, so a slot of
8192 can cut a long table short. A slot of 12288 was measured and is not advised. A table too small to read still
finishes its answer there, wrong, and the cut, the only sign of it, is gone.
The engine writes a raised or lowered mark as inline LaTeX or as `<sup>` and `<sub>`; `text` has its Unicode
character instead (0.2.0). A footnote mark `42.956,56$^{1}$` or `42.956,56<sup>1</sup>` reads 42.956,56¹, `1$^{a}$`
reads 1ª, `n$^{\circ}$` reads n° and `H$_{2}$O` or `H<sub>2</sub>O` reads H₂O.
A LaTeX span with no such character stays as written, so a mark is never dropped and glued to its figure; an HTML mark
with none loses its tag, like every tag, and stays apart from the figure before it (`56<sup>1,2</sup>` reads `56 1,2`).
Only the HTML the engine writes is removed from `text`: a table with its rows and cells, and `b i u em strong sup sub
br p div span`, on one line, with their attributes. Any other text between angle brackets is the page's own and stays:
an address `<studio@pec.example>`, a threshold `importi < 5.000 €` and a comparison `a < b > c`, as does what the
engine escaped (`&lt;b&gt;` reads `<b>`).
With `upright_dir`, every page goes through the orientation models (0.2.0), not only one the SDK counts six lines on.
A sideways page of one table counts two, and read sideways it lost its title and the line under it.
The page is still turned only when the orientation model and the vote of its text lines agree.
`layout_provider` names the SDK's reader of `layout_model_dir` (0.3.0): `ppdoclayout3_paddlex`, the default, for
PP-DocLayoutV3, `ppdoclayout4_paddlex` for PP-DocLayoutV4. It used to be left to the SDK, and SDK 1.0.6 made V4 its
default: an upgrade would have read V3's weights with V4's reader.
0.3.0 put `layout_provider` sixth among the `Settings` fields, and a caller giving the next ones by position had
each land one field off. 0.4.0 puts it last, where every new field goes, so the order of 0.2.0 holds again.
`layout_deform` (0.5.0) has PP-DocLayoutV4 straighten a curved, folded or photographed page before its regions are
cut, with the warp V4 predicts beside them (SDK 1.0.6's `use_layout_deform`). Only `ppdoclayout4_paddlex` makes it:
V3 would read the page as it is and say nothing, so `Settings` refuses it with any other reader. The engine extra
is minicpm-ocr 1.0.6, the first with V4; V3 reads there as on 1.0.5 (97.94 against 97.91% of the keys of hard pages).
Measured on synthetic legal pages, V4 with the correction against V3: 4 more keys read exactly of 4060 on everyday
scans, 5 more of 4263 on hard ones, 36 more of 6090 on extreme ones (McNemar p 0.00035), and its layout takes 1.9 s
a page on one CPU thread against 2.7. On the hard pages it also changes more punctuation and abbreviations inside
references, with the number intact (28 keys against 16).
0.6.0 changes the calls. `Settings.context_tokens` (keyword-only, last, required) is the slot the engine answers in,
which the SDK budgets a region's output from; `startup_timeout_s` and `request_ready_timeout_s` are fields with the
old values. `read(image, deadline_s=None)` gives each region what is left of the page's deadline and returns the
regions read so far, noted in `Page.notes`. `close()` and the context manager release the layout models and the
engine. `plain_text` removes only the HTML the engine writes, builds `colspan`/`rowspan` grids with the covered cells
empty, and maps `<sup>`/`<sub>` as the LaTeX marks. A page with failed regions is read with `unread` instead of
raising; a page read with no answer of the server seen raises `ReadError`. Numeric settings are validated.
`ReadError` means no region came back at all. MiniCPM gives no recognition score, so `Page` has none.
Nothing outlives a call. The page, its crops and the engine's records live in a temporary folder that is removed
before `read` returns. The engine logs warnings only.

Weights and code are Apache-2.0: `openbmb/MiniCPM-OCR-1.0-gguf` revision 0133ad8db635,
`openbmb/MiniCPM-OCR-1.0-DSpark-gguf` cab493a5a265, `PaddlePaddle/PP-DocLayoutV3`, `PaddlePaddle/PP-DocLayoutV4`,
and the `minicpm-ocr` 1.0.6 SDK.

Measured on a synthetic 20-page set (clean, scanned, fax, photo; body, columns, footnotes, letterhead, table):
character error 0.006, word error 0.010, every key figure and table cell found, and letterhead, page number and
stamp kept on every page. On CPU only (8 server threads, one slot) a page takes about 48 s.

Run `python -m unittest discover -s tests` from this folder. The tests use a stand-in for the engine.
