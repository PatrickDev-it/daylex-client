"""The page's words as the engine wrote them, and a reader that leaves nothing behind. The engine is a stand-in here:
the real one needs Paddle and a model server, and is measured on the synthetic set instead (README)."""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from collections.abc import Callable
from dataclasses import dataclass, fields, replace
from pathlib import Path
from unittest import mock

import page_ocr
from page_ocr import Page, PageReader, ReadError, Settings, plain_text

SLOT = 8192  # what the model server gives one request: the tests' own number, as any caller's
TABLE = ("## PROSPETTO DELLE SCADENZE\n\n<table><tr><td>Scadenza</td><td>Importo</td></tr>"
         "<tr><td>15/01/2027</td><td>€ 2.400,00</td></tr></table>")


class PlainText(unittest.TestCase):
    def test_a_table_row_is_one_line_with_its_cells_between_bars(self) -> None:
        self.assertEqual(plain_text(TABLE), "PROSPETTO DELLE SCADENZE\n\n| Scadenza | Importo |\n| 15/01/2027 | € 2.400,00 |")

    def test_a_picture_link_goes_and_the_words_in_the_picture_stay(self) -> None:
        markdown = "Avv. Giulia Ferrandi\n\n![image](imgs/p/005_img.png)\n\nDEPOSITATO\n\nPagina 2 di 5"
        self.assertEqual(plain_text(markdown), "Avv. Giulia Ferrandi\n\nDEPOSITATO\n\nPagina 2 di 5")

    def test_entities_and_inline_tags_become_text_once(self) -> None:
        self.assertEqual(plain_text("Ferrandi &amp; Neri<br>art. 1453 c.c. &amp;lt;nota&amp;gt;"),
                         "Ferrandi & Neri art. 1453 c.c. &lt;nota&gt;")

    def test_a_cell_with_a_line_break_stays_one_cell(self) -> None:
        self.assertEqual(plain_text("<table><tr><td>Memoria ex art.<br>171-ter</td><td>—</td></tr></table>"),
                         "| Memoria ex art. 171-ter | — |")

    def test_a_raised_or_lowered_mark_in_latex_is_its_character(self) -> None:
        markdown = ("pari a € 42.956,56$^{1}$, art. 2770 c.c.$^{2}$, 1$^{a}$ sezione, n$^{\\circ}$ 5, 120 m$^{2}$, "
                    "H$_{2}$O, \\(\\S\\) 3, 22$\\%$\n\n$^{1}$ Importo al netto di IVA.\n\n"
                    "<table><tr><td>€ 8.438,20$^{4}$</td></tr></table>")
        self.assertEqual(plain_text(markdown), "pari a € 42.956,56¹, art. 2770 c.c.², 1ª sezione, n° 5, 120 m², H₂O, § 3, "
                                               "22%\n\n¹ Importo al netto di IVA.\n\n| € 8.438,20⁴ |")

    def test_latex_with_no_character_for_it_and_prices_stay_as_written(self) -> None:
        self.assertEqual(plain_text("x$^{bis}$ e $\\frac{1}{2}$ costano $5 e $10"),
                         "x$^{bis}$ e $\\frac{1}{2}$ costano $5 e $10")

    def test_text_the_page_wrote_between_angle_brackets_stays(self) -> None:
        """The engine writes a lone `<` on a page (a threshold) and the old pattern ran from it to the next `>`, lines
        and paragraphs later; an address in `<...>` is no tag."""
        markdown = ("Notifica a mezzo PEC: <studio@pec.example>\n\nimporti < 5.000 € restano a carico\n\n"
                    "oltre 30 giorni (> 10) decade, e se a < b > c il termine è sospeso")
        self.assertEqual(plain_text(markdown), markdown)

    def test_what_looks_like_a_tag_and_is_not_one_of_the_engines_stays(self) -> None:
        markdown = "scrivere a <b@pec.example> o <bold> o <tdx> o <p@x.example>, non a <a href=x>"
        self.assertEqual(plain_text(markdown), markdown)
        self.assertEqual(plain_text("se <b\nclass=x>"), "se <b\nclass=x>")  # a tag is on one line

    def test_the_engines_tags_go_with_their_attributes_in_any_case(self) -> None:
        markdown = 'a <b>grassetto</b> e <I>corsivo</I> <span class="x">qui</span><br/>poi<BR />fine<p>ok</p>'
        self.assertEqual(plain_text(markdown), "a grassetto e corsivo qui poi fine ok")

    def test_text_the_engine_escaped_is_text_and_no_tag(self) -> None:
        self.assertEqual(plain_text("a &lt;b&gt; c e &lt;sup&gt;1&lt;/sup&gt;"), "a <b> c e <sup>1</sup>")

    def test_a_raised_or_lowered_mark_in_html_is_the_same_character_as_in_latex(self) -> None:
        markdown = ("42.956,56<sup>1</sup> e 42.956,56$^{1}$, H<sub>2</sub>O e H$_{2}$O, 1<sup>a</sup> sezione, "
                    "n<sup>o</sup> 5, m<SUP> 2 </SUP>\n\n<table><tr><td>€ 8.438,20<sup>4</sup></td></tr></table>")
        self.assertEqual(plain_text(markdown), "42.956,56¹ e 42.956,56¹, H₂O e H₂O, 1ª sezione, nº 5, m²\n\n| € 8.438,20⁴ |")

    def test_an_html_mark_with_no_character_for_it_is_never_joined_to_the_figure_before_it(self) -> None:
        """Dropped without a space, 56 with its note `1,2` would read 561,2: as in LaTeX, the mark stays its own words."""
        self.assertEqual(plain_text("56<sup>1,2</sup> e 7<sub>bis</sub>"), "56 1,2 e 7 bis")

    def test_a_merged_cell_leaves_the_columns_it_covers_empty_so_every_value_stays_under_its_header(self) -> None:
        markdown = ('<table><tr><th rowspan="2">Voce</th><th colspan="2">Importo</th></tr>'
                    "<tr><th>Dovuto</th><th>Versato</th></tr>"
                    "<tr><td>Imposta</td><td>€ 100,00</td><td>€ 40,00</td></tr></table>")
        self.assertEqual(plain_text(markdown), "| Voce | Importo | |\n| | Dovuto | Versato |\n"
                                               "| Imposta | € 100,00 | € 40,00 |")

    def test_a_cell_merged_down_leaves_the_rows_below_it_empty(self) -> None:
        markdown = ("<table><tr><td rowspan=2>Rata 1</td><td>€ 10</td><td>7</td></tr><tr><td>€ 20</td><td>8</td></tr>"
                    "<tr><td>Rata 2</td><td>€ 30</td><td>9</td></tr></table>")
        self.assertEqual(plain_text(markdown), "| Rata 1 | € 10 | 7 |\n| | € 20 | 8 |\n| Rata 2 | € 30 | 9 |")

    def test_a_table_without_merges_keeps_its_rows_as_they_are_even_when_they_differ_in_length(self) -> None:
        self.assertEqual(plain_text("<table><tr><td>a</td></tr><tr><td>b</td><td>c</td></tr></table>"), "| a |\n| b | c |")

    def test_a_merge_is_bounded_and_a_table_of_merges_is_read_without_them(self) -> None:
        one = plain_text('<table><tr><td COLSPAN="9999">x</td><td>y</td></tr></table>')
        self.assertEqual((one.count("|"), one.endswith("| y |")), (page_ocr.MAX_SPAN + 2, True))  # x, 49 empty, y
        down = plain_text('<table><tr><td rowspan="9999">x</td><td>y</td></tr><tr><td>z</td></tr></table>')
        self.assertEqual(down, "| x | y |\n| | z |")  # only the rows there are
        rows = page_ocr.MAX_GRID // page_ocr.MAX_SPAN + 1
        wide = '<table>' + f'<tr><td colspan="{page_ocr.MAX_SPAN}">x</td></tr>' * rows + "</table>"
        self.assertEqual(set(plain_text(wide).splitlines()), {"| x |"})


@dataclass(frozen=True)
class Dialect:
    """The SDK's own: how a client builds a request for its server and reads the answer."""

    build_payload: Callable[..., dict]
    parse_response: Callable[[dict], dict]


class Clock:
    """`time` as the reader reads it, moved by the fake server instead of by waiting."""

    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


class Detector:
    def __init__(self, layout: dict) -> None:
        self.layout, self.stopped = layout, 0

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self.stopped += 1


class Client:
    """The SDK's client as far as the reader meets it: its settings and its dialect, and requests that read their waits
    from the settings, build a payload, take the server's time and parse its answer. Whatever the method, the answer
    comes through `dialect.parse_response`, except in `recognize_raw`, a path an SDK update could add that does not."""

    name = "llamacpp"

    def __init__(self, fake: FakeEngine, engine_cfg: dict) -> None:
        self.fake, self.engine_cfg = fake, engine_cfg
        self.dialect = Dialect(lambda *_: {"messages": []},
                               lambda body: {"text": "Atto", "finish_reason": body["choices"][0]["finish_reason"]})

    def start(self) -> None:
        self.fake.started += 1

    def stop(self) -> None:
        self.fake.stopped += 1

    def recognize(self, finish: str, prompt: str, max_new_tokens: int, slice_nums: int | None = None) -> dict:
        """`finish` stands for the image: the `finish_reason` the server answers it with."""
        wait = float(self.engine_cfg.get("request_timeout_sec", 300))
        ready = float(self.engine_cfg.get("request_ready_timeout_sec", 600))
        self.dialect.build_payload(finish, self.engine_cfg, {}, {})
        self.fake.waits.append((wait, ready))  # of the requests sent: one that cannot be built is not
        if self.fake.on_request:
            self.fake.on_request()
        if self.fake.server_s > wait:  # the SDK counts the region failed
            self.fake.clock.now += wait
            raise TimeoutError("the server did not answer")
        self.fake.clock.now += self.fake.server_s
        return self.dialect.parse_response({"choices": [{"message": {"content": "Atto"}, "finish_reason": finish}]})

    predict_crop = recognize

    def recognize_table(self, *args: object, **kwargs: object) -> dict:
        return self.recognize(*args, **kwargs)  # type: ignore[arg-type]

    def recognize_raw(self, finish: str, *_: object, **__: object) -> dict:
        return {"text": "Atto", "finish_reason": finish}


class FakeEngine:
    """The SDK's surface the reader uses, writing what `script` says one page comes back as."""

    def __init__(self) -> None:
        # `finishes`: the `finish_reason` of each region's answer, one request of the client per region; a dict gives
        # them by the page image. `method`: the client's method that asks.
        self.script: dict = {"markdown": "Atto", "blocks": 1, "failed_blocks": 0, "failed": 0, "finishes": ["stop"],
                             "method": "recognize"}
        self.detectors: list[Detector] = []
        self.started = self.stopped = 0
        self.clock = Clock()
        self.server_s = 0.0  # what the server takes to answer one request
        self.on_request: Callable[[], None] | None = None
        self.waits: list[tuple[float, float]] = []  # the two waits each request read from its settings
        self.seen: list[Path] = []
        self.names: list[str] = []
        self.client: Client | None = None
        self.module = types.ModuleType("minicpmvocr")
        self.module.__file__ = str(Path(tempfile.gettempdir()) / "minicpmvocr" / "__init__.py")
        self.module.create_backend = self.create_backend
        self.module.create_layout_detector = self.create_layout_detector
        self.module.load_config = self.load_config
        self.module.pipelined_run = self.pipelined_run
        upright = types.ModuleType("minicpmvocr.pipeline.upright")
        upright.build_upright_corrector = lambda config: "upright" if config["upright"]["enabled"] else None
        self.modules = {"minicpmvocr": self.module, "minicpmvocr.pipeline": types.ModuleType("minicpmvocr.pipeline"),
                        "minicpmvocr.pipeline.upright": upright}

    def create_backend(self, config: dict) -> Client:
        self.client = Client(self, config["engine"])
        return self.client

    def create_layout_detector(self, layout: dict) -> Detector:
        self.detectors.append(Detector(layout))
        return self.detectors[-1]

    @staticmethod
    def load_config(path: str, overrides: dict) -> dict:
        run = Path(overrides["run"]["run_root"]) / overrides["run"]["run_tag"]
        return {**overrides, "_meta": {"run_dir": str(run), "output_dir": str(run / "output")}}

    def pipelined_run(self, config: dict, resources: dict) -> dict:
        page = Path(config["input"]["file_path"])
        self.seen.append(page.parent)
        assert resources["detectors"][0] in self.detectors
        if self.script.get("raise"):
            raise self.script["raise"]
        engine = resources["engine"]
        self.names.append(engine.name)
        finishes = self.script["finishes"]
        failed = self.script["failed_blocks"]
        for finish in finishes[page.read_bytes()] if isinstance(finishes, dict) else finishes:
            try:
                getattr(engine, self.script["method"])(finish, prompt="Table Recognition:", max_new_tokens=8192,
                                                       slice_nums=9)
            except Exception:  # noqa: BLE001 - the SDK counts the region failed and goes on
                failed += 1
        out = Path(config["_meta"]["output_dir"])
        out.mkdir(parents=True)
        lost = self.script["failed"]
        row = {"status": "failed" if lost else "partial_failed" if failed else "ok",
               "error": self.script.get("error", "layout failed") if lost else ""}
        if not lost or self.script.get("written"):  # a page with a region that failed is written all the same
            (out / "page.md").write_text(self.script["markdown"], encoding="utf-8")
        (out.parent / "per_page_metrics.jsonl").write_text(json.dumps(row) + "\n")
        blocks = self.script["blocks"]
        return {"counts": {"blocks": blocks, "vlm_blocks": self.script.get("vlm_blocks", blocks),
                           "failed_blocks": failed, "failed": int(row["status"] != "ok")}}


class Reader(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = FakeEngine()
        self.saved = {name: sys.modules.get(name) for name in self.fake.modules}
        sys.modules.update(self.fake.modules)
        clock = mock.patch.object(page_ocr, "time", self.fake.clock)
        clock.start()
        self.addCleanup(clock.stop)
        self.work = Path(tempfile.mkdtemp())
        self.settings = Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/layout"),
                                 Path("/models/upright"), pages_at_once=2, work_dir=self.work, context_tokens=SLOT)

    def tearDown(self) -> None:
        for name, module in self.saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
        for leftover in self.work.iterdir():
            raise AssertionError(f"left behind: {leftover}")
        self.work.rmdir()

    def test_one_layout_model_per_page_at_once_and_one_shared_server(self) -> None:
        reader = PageReader(self.settings)
        self.assertEqual((len(self.fake.detectors), self.fake.started), (2, 1))
        layout = self.fake.detectors[0].layout
        self.assertEqual((layout["device"], layout["use_ocr_for_image_block"]), ("cpu", True))
        self.assertEqual(reader._config(self.work)["markdown"]["ignore_labels"], [])

    def test_the_layout_model_is_read_by_the_provider_named_for_it_whatever_the_sdk_defaults_to(self) -> None:
        """SDK 1.0.6 made PP-DocLayoutV4 its default: left unnamed, the V4 provider would have read V3's weights."""
        self.assertEqual(PageReader(self.settings)._config(self.work)["layout"]["provider"], "ppdoclayout3_paddlex")
        v4 = Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/PP-DocLayoutV4_infer"),
                      layout_provider="ppdoclayout4_paddlex", work_dir=self.work, context_tokens=SLOT)
        self.assertEqual(PageReader(v4)._config(self.work)["layout"]["provider"], "ppdoclayout4_paddlex")

    def test_the_page_deformation_is_corrected_only_when_asked_so_an_sdk_without_it_still_starts(self) -> None:
        self.assertNotIn("use_layout_deform", PageReader(self.settings)._config(self.work)["layout"])
        v4 = Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/PP-DocLayoutV4_infer"),
                      layout_provider="ppdoclayout4_paddlex", layout_deform=True, work_dir=self.work,
                      context_tokens=SLOT)
        self.assertIs(PageReader(v4)._config(self.work)["layout"]["use_layout_deform"], True)

    def test_a_deformation_correction_asked_of_a_reader_that_cannot_make_it_is_refused(self) -> None:
        """V3 predicts no warp: the SDK would read the page as it is and say nothing of the correction asked."""
        with self.assertRaisesRegex(ValueError, "ppdoclayout4_paddlex.*not ppdoclayout3_paddlex"):
            Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/layout"), layout_deform=True,
                     context_tokens=SLOT)

    def test_the_settings_keep_their_order_for_a_caller_that_gives_them_by_position(self) -> None:
        """0.3.0 put `layout_provider` sixth: the OCR worker's "cpu" became the layout provider and it would not start."""
        self.assertEqual([f.name for f in fields(Settings)],
                         ["server_url", "model", "layout_model_dir", "upright_dir", "device", "pages_at_once",
                          "regions_at_once", "request_timeout_s", "work_dir", "layout_provider", "layout_deform",
                          "startup_timeout_s", "request_ready_timeout_s", "context_tokens"])

    def test_the_slot_is_the_callers_to_give_and_by_name(self) -> None:
        """The module cannot know what its server gives a request: no number of its own stands in for it."""
        with self.assertRaises(TypeError):
            Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/layout"))  # type: ignore[call-arg]
        with self.assertRaises(TypeError):  # after the fields with a default, by position
            Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/layout"), None, "cpu", 2, 4, 180, None,
                     "ppdoclayout3_paddlex", False, 60, 30, SLOT)  # type: ignore[misc]

    def test_the_engine_is_told_the_slot_and_the_waits_it_was_given_and_no_other(self) -> None:
        engine = PageReader(self.settings)._config(self.work)["engine"]
        self.assertEqual((engine["max_model_len"], engine["startup_timeout_sec"], engine["request_timeout_sec"],
                          engine["request_ready_timeout_sec"]), (SLOT, 60, 180, 30))  # the waits' own defaults
        given = replace(self.settings, context_tokens=6000, startup_timeout_s=7, request_timeout_s=11,
                        request_ready_timeout_s=3, regions_at_once=3)
        config = PageReader(given)._config(self.work)
        self.assertEqual((config["engine"]["max_model_len"], config["engine"]["startup_timeout_sec"],
                          config["engine"]["request_timeout_sec"], config["engine"]["request_ready_timeout_sec"],
                          config["pipeline"]["max_workers"]), (6000, 7, 11, 3, 3))

    def test_every_number_of_the_settings_is_refused_where_it_is_given_when_it_cannot_be_one(self) -> None:
        for name in ("pages_at_once", "regions_at_once", "context_tokens"):
            for bad in (0, -1, 1.5, True, math.nan, math.inf, "2", None):
                with self.subTest(name=name, bad=bad), self.assertRaisesRegex(ValueError, f"^{name} must be"):
                    replace(self.settings, **{name: bad})
        for name in ("request_timeout_s", "startup_timeout_s", "request_ready_timeout_s"):
            for bad in (0, 0.0, -1, True, math.nan, math.inf, "30", None):
                with self.subTest(name=name, bad=bad), self.assertRaisesRegex(ValueError, f"^{name} must be"):
                    replace(self.settings, **{name: bad})
            self.assertEqual(getattr(replace(self.settings, **{name: 0.5}), name), 0.5)  # a second and a half is a time

    def test_a_page_comes_back_as_text_and_its_folder_goes(self) -> None:
        self.fake.script |= {"markdown": TABLE, "blocks": 2}
        page = PageReader(self.settings).read(b"png")
        self.assertEqual((page.regions, page.unread, page.cut, page.notes), (2, 0, 0, ()))
        self.assertIn("| 15/01/2027 | € 2.400,00 |", page.text)
        self.assertFalse(self.fake.seen[0].exists())

    def test_a_page_the_layout_model_found_no_region_on_says_so(self) -> None:
        """A blank sheet and a layout failure look alike in the text: the count of regions is what tells the caller."""
        self.fake.script |= {"markdown": "", "blocks": 0, "finishes": []}
        self.assertEqual(PageReader(self.settings).read(b"png"), Page("", 0, 0, 0, ()))

    def test_regions_the_server_did_not_answer_are_counted_and_the_page_is_read_with_the_others(self) -> None:
        """The engine calls a page with one region lost `partial_failed` and counts it among the failed, and its other
        regions are in the Markdown: refusing it, as the reader did, lost every word of a page for one region."""
        self.fake.script |= {"blocks": 4, "failed_blocks": 1}
        page = PageReader(self.settings).read(b"png")
        self.assertEqual((page.text, page.regions, page.unread), ("Atto", 4, 1))

    def test_a_page_the_engine_failed_is_refused_whatever_it_wrote_and_whatever_regions_it_lost(self) -> None:
        for written in (False, True):
            self.fake.script |= {"blocks": 4, "failed_blocks": 1, "failed": 1, "written": written, "error": "stage"}
            with self.subTest(written=written), self.assertRaisesRegex(ReadError, "^stage$"):
                PageReader(self.settings).read(b"png")

    def test_regions_the_server_stopped_short_are_counted_page_by_page(self) -> None:
        """A table longer than the server's slot comes back with what fitted and `finish_reason` "length", and the SDK
        keeps the region `ok`: on 08-12 a page that was one table of 70 rows gave 29 of them whole, said read."""
        reader = PageReader(self.settings)
        self.fake.script |= {"blocks": 3, "finishes": ["stop", "length", "length"]}
        self.assertEqual([reader.read(b"png").cut for _ in range(2)], [2, 2])  # each page counts its own
        self.fake.script |= {"finishes": ["stop"] * 3}
        page = reader.read(b"png")
        self.assertEqual((page.regions, page.unread, page.cut), (3, 0, 0))
        self.assertEqual(self.fake.names, ["llamacpp"] * 3)  # the rest of the engine reaches the SDK as it is

    def test_a_cut_is_counted_whatever_method_of_the_client_asked_for_it(self) -> None:
        """The answers are read where the engine reads them, its dialect: a method the SDK adds is counted too."""
        reader = PageReader(self.settings)
        for method in ("recognize", "predict_crop", "recognize_table"):
            self.fake.script |= {"blocks": 2, "finishes": ["length", "stop"], "method": method}
            with self.subTest(method=method):
                self.assertEqual(reader.read(b"png").cut, 1)

    def test_pages_read_at_once_count_their_own_answers(self) -> None:
        reader = PageReader(self.settings)
        gate, pages = threading.Barrier(2), {}
        self.fake.on_request = lambda: gate.wait(timeout=5)  # both pages' requests are in flight together
        self.fake.script |= {"blocks": 1, "finishes": {b"cut": ["length"], b"whole": ["stop"]}}
        threads = [threading.Thread(target=lambda image=image: pages.update({image: reader.read(image)}))
                   for image in (b"cut", b"whole")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual({image: page.cut for image, page in pages.items()}, {b"cut": 1, b"whole": 0})

    def test_regions_read_with_no_answer_of_the_server_seen_are_refused_rather_than_called_whole(self) -> None:
        """If the SDK ever asked by a path this reader does not see, a cut region would pass for a whole one."""
        self.fake.script |= {"blocks": 2, "finishes": ["length", "length"], "method": "recognize_raw"}
        with self.assertRaisesRegex(ReadError, "no answer of the model server was seen"):
            PageReader(self.settings).read(b"png")

    def test_a_page_whose_every_region_failed_has_no_answer_to_see_and_is_not_refused_for_it(self) -> None:
        self.fake.server_s, self.fake.script["blocks"] = 999, 2
        self.fake.script["finishes"] = ["stop", "stop"]
        page = PageReader(self.settings).read(b"png")
        self.assertEqual((page.regions, page.unread, page.cut), (2, 2, 0))

    def test_the_shared_engine_is_left_as_it_was_by_every_page(self) -> None:
        reader = PageReader(self.settings)
        client = self.fake.client
        build, parse = client.dialect.build_payload, client.dialect.parse_response
        reader.read(b"png", deadline_s=50)
        self.assertEqual((type(client.engine_cfg), client.dialect.build_payload, client.dialect.parse_response),
                         (dict, build, parse))
        self.assertEqual((client.engine_cfg["request_timeout_sec"], client.engine_cfg["request_ready_timeout_sec"]),
                         (180, 30))

    def test_a_page_ends_at_its_deadline_not_at_the_deadline_of_every_region(self) -> None:
        """Five regions the server answers in 70 s each, on a page of 100 s: the first is read, the second runs out of
        the page's time, the others are never asked. Each request waits what is left, never its settings' 180 s."""
        self.fake.server_s = 70
        self.fake.script |= {"blocks": 5, "finishes": ["stop"] * 5}
        page = PageReader(self.settings).read(b"png", deadline_s=100)
        self.assertEqual(self.fake.clock.now - 1000.0, 100)  # not 5 x 70
        self.assertEqual((page.regions, page.unread, page.notes), (5, 4, ("deadline",)))
        self.assertEqual(self.fake.waits, [(100.0, 30.0), (30.0, 30.0)])  # the other three were never sent

    def test_the_request_the_deadline_cuts_short_is_said_too_with_no_other_request_to_be_refused_after_it(self) -> None:
        self.fake.server_s = 70
        page = PageReader(self.settings).read(b"png", deadline_s=50)
        self.assertEqual((self.fake.clock.now - 1000.0, page.regions, page.unread, page.notes), (50, 1, 1, ("deadline",)))

    def test_a_region_lost_well_before_the_deadline_says_nothing_of_it(self) -> None:
        self.fake.script |= {"blocks": 3, "failed_blocks": 1, "finishes": ["stop"] * 3}
        page = PageReader(self.settings).read(b"png", deadline_s=100)
        self.assertEqual((page.unread, page.notes), (1, ()))

    def test_a_page_without_a_deadline_takes_the_time_its_regions_take(self) -> None:
        self.fake.server_s = 70
        self.fake.script |= {"blocks": 5, "finishes": ["stop"] * 5}
        page = PageReader(self.settings).read(b"png")
        self.assertEqual((self.fake.clock.now - 1000.0, page.unread, page.notes), (350, 0, ()))
        self.assertEqual(set(self.fake.waits), {(180.0, 30.0)})

    def test_a_page_that_finishes_inside_its_deadline_has_no_note(self) -> None:
        self.fake.server_s = 10
        self.fake.script |= {"blocks": 2, "finishes": ["stop"] * 2}
        self.assertEqual(PageReader(self.settings).read(b"png", deadline_s=100).notes, ())

    def test_a_deadline_that_is_no_number_of_seconds_is_refused_before_the_page_is_taken(self) -> None:
        reader = PageReader(self.settings)
        for bad in (0, -1, True, math.nan, math.inf, "5"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "^deadline_s must be"):
                reader.read(b"png", deadline_s=bad)  # type: ignore[arg-type]
        self.assertEqual((reader._slots.qsize(), self.fake.seen), (2, []))

    def test_a_failed_page_raises_and_gives_its_layout_model_back(self) -> None:
        reader = PageReader(self.settings)
        self.fake.script |= {"failed": 1, "error": "minicpm request failed until timeout (30s)"}
        with self.assertRaisesRegex(ReadError, r"^minicpm request failed until timeout \(30s\)$"):
            reader.read(b"png")
        self.fake.script |= {"failed": 0, "raise": OSError("engine")}
        with self.assertRaises(OSError):
            reader.read(b"png")
        self.assertEqual(reader._slots.qsize(), 2)

    def test_pages_read_at_once_never_share_a_layout_model(self) -> None:
        reader = PageReader(self.settings)
        held, gate, clash = set(), threading.Barrier(2), []
        original = self.fake.pipelined_run

        def run(config: dict, resources: dict) -> dict:
            detector = resources["detectors"][0]
            if id(detector) in held:
                clash.append(detector)
            held.add(id(detector))
            gate.wait(timeout=5)
            held.discard(id(detector))
            return original(config, resources)

        self.fake.module.pipelined_run = run
        threads = [threading.Thread(target=reader.read, args=(b"png",)) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(clash, [])

    def test_a_folder_that_could_not_be_removed_is_said_by_the_page_and_by_the_error(self) -> None:
        """Nothing outlives a call, or the call says what did: the removal no longer ignores what it cannot remove."""
        real = shutil.rmtree

        def stubborn(folder: Path, *, onexc: Callable[..., None]) -> None:  # rmtree's own way of saying a file stays
            real(folder)  # this test's own folder must not stay
            onexc(os.unlink, str(Path(folder) / "page.png"), PermissionError("busy"))

        reader = PageReader(self.settings)
        with mock.patch("page_ocr.shutil.rmtree", stubborn):
            page = reader.read(b"png")
            self.fake.script |= {"failed": 1}
            with self.assertRaises(ReadError) as raised:
                reader.read(b"png")
        self.assertEqual((page.notes, raised.exception.__notes__), (("cleanup_failed",), ["cleanup_failed"]))
        self.assertEqual(reader._slots.qsize(), 2)

    def test_the_upright_models_run_on_the_layout_device(self) -> None:
        """Unnamed, the SDK left oneDNN on for them: on 27-11 one page in twenty raised `std::exception`."""
        upright = PageReader(self.settings)._config(self.work)["upright"]
        self.assertEqual((upright["enabled"], upright["device"]), (True, "cpu"))
        self.assertFalse(upright["doc_gate"])  # a sideways page of one table is turned too, on the line vote
        self.assertEqual(upright["model_dir"], str(Path("/models/upright/PP-LCNet_x1_0_doc_ori")))

    def test_without_upright_models_the_page_is_read_as_given(self) -> None:
        reader = PageReader(Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/layout"),
                                     work_dir=self.work, context_tokens=SLOT))
        self.assertEqual(reader._config(self.work)["upright"], {"enabled": False})
        self.assertIsNone(reader._slots.get()[1])

    def test_closing_the_reader_stops_its_models_and_its_connection_and_it_reads_no_more(self) -> None:
        reader = PageReader(self.settings)
        reader.read(b"png")
        reader.close()
        self.assertEqual(([d.stopped for d in self.fake.detectors], self.fake.stopped), ([1, 1], 1))
        with self.assertRaisesRegex(RuntimeError, "closed"):
            reader.read(b"png")
        reader.close()  # a second time does nothing
        self.assertEqual(([d.stopped for d in self.fake.detectors], self.fake.stopped), ([1, 1], 1))

    def test_a_reader_in_a_with_block_is_closed_when_the_block_ends_whatever_ends_it(self) -> None:
        with PageReader(self.settings) as reader:
            self.assertEqual(reader.read(b"png").text, "Atto")
        self.assertEqual(self.fake.stopped, 1)
        with self.assertRaises(KeyError), PageReader(self.settings):
            raise KeyError("inside")
        self.assertEqual((self.fake.stopped, [d.stopped for d in self.fake.detectors]), (2, [1, 1, 1, 1]))

    def test_closing_waits_for_the_page_being_read(self) -> None:
        reader = PageReader(self.settings)
        started, release, closed, pages = threading.Event(), threading.Event(), threading.Event(), []
        self.fake.on_request = lambda: (started.set(), release.wait(timeout=5))
        reading = threading.Thread(target=lambda: pages.append(reader.read(b"png")))
        closing = threading.Thread(target=lambda: (reader.close(), closed.set()))
        reading.start()
        self.assertTrue(started.wait(timeout=5))
        closing.start()
        self.assertFalse(closed.wait(timeout=0.3))  # a page holds a layout model: its reading is not cut off
        release.set()
        for thread in (reading, closing):
            thread.join(timeout=10)
        self.assertEqual(([page.text for page in pages], closed.is_set(), [d.stopped for d in self.fake.detectors]),
                         (["Atto"], True, [1, 1]))


if __name__ == "__main__":
    unittest.main()
