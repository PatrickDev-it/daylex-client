"""The page's words as the engine wrote them, and a reader that leaves nothing behind. The engine is a stand-in here:
the real one needs Paddle and a model server, and is measured on the synthetic set instead (README)."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import types
import unittest
from dataclasses import fields
from pathlib import Path

from page_ocr import PageReader, ReadError, Settings, plain_text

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


class FakeEngine:
    """The SDK's surface the reader uses, writing what `script` says one page comes back as."""

    def __init__(self) -> None:
        # `finishes`: the `finish_reason` of each region's answer, one call of the engine per region
        self.script: dict = {"markdown": "Atto", "blocks": 1, "failed_blocks": 0, "failed": 0, "finishes": ["stop"]}
        self.detectors: list = []
        self.started = 0
        self.seen: list[Path] = []
        self.names: list[str] = []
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

    def create_backend(self, config: dict) -> object:
        def recognize(image: object, prompt: str, max_new_tokens: int, slice_nums: int | None = None) -> dict:
            return {"text": "Atto", "finish_reason": image, "output_token_count": max_new_tokens}

        return types.SimpleNamespace(name="llamacpp", start=lambda: setattr(self, "started", self.started + 1),
                                     recognize=recognize)

    def create_layout_detector(self, layout: dict) -> object:
        detector = types.SimpleNamespace(start=lambda: None, layout=layout)
        self.detectors.append(detector)
        return detector

    @staticmethod
    def load_config(path: str, overrides: dict) -> dict:
        run = Path(overrides["run"]["run_root"]) / overrides["run"]["run_tag"]
        return {**overrides, "_meta": {"run_dir": str(run), "output_dir": str(run / "output")}}

    def pipelined_run(self, config: dict, resources: dict) -> dict:
        page = Path(config["input"]["file_path"])
        self.seen.append(page.parent)
        assert page.read_bytes() == b"png" and resources["detectors"][0] in self.detectors
        if self.script.get("raise"):
            raise self.script["raise"]
        engine = resources["engine"]
        self.names.append(engine.name)
        for finish in self.script["finishes"]:  # the image stands for the answer the server gives it
            engine.recognize(finish, prompt="Table Recognition:", max_new_tokens=8192, slice_nums=9)
        out = Path(config["_meta"]["output_dir"])
        out.mkdir(parents=True)
        if self.script["failed"]:
            (out.parent / "per_page_metrics.jsonl").write_text(
                json.dumps({"status": "failed", "error": self.script.get("error", "layout failed")}) + "\n")
        else:
            (out / "page.md").write_text(self.script["markdown"], encoding="utf-8")
        return {"counts": {k: self.script[k] for k in ("blocks", "failed_blocks", "failed")}}


class Reader(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = FakeEngine()
        self.saved = {name: sys.modules.get(name) for name in self.fake.modules}
        sys.modules.update(self.fake.modules)
        self.work = Path(tempfile.mkdtemp())
        self.settings = Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/layout"),
                                 Path("/models/upright"), pages_at_once=2, work_dir=self.work)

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
                      layout_provider="ppdoclayout4_paddlex", work_dir=self.work)
        self.assertEqual(PageReader(v4)._config(self.work)["layout"]["provider"], "ppdoclayout4_paddlex")

    def test_the_page_deformation_is_corrected_only_when_asked_so_an_sdk_without_it_still_starts(self) -> None:
        self.assertNotIn("use_layout_deform", PageReader(self.settings)._config(self.work)["layout"])
        v4 = Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/PP-DocLayoutV4_infer"),
                      layout_provider="ppdoclayout4_paddlex", layout_deform=True, work_dir=self.work)
        self.assertIs(PageReader(v4)._config(self.work)["layout"]["use_layout_deform"], True)

    def test_a_deformation_correction_asked_of_a_reader_that_cannot_make_it_is_refused(self) -> None:
        """V3 predicts no warp: the SDK would read the page as it is and say nothing of the correction asked."""
        with self.assertRaisesRegex(ValueError, "ppdoclayout4_paddlex.*not ppdoclayout3_paddlex"):
            Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/layout"), layout_deform=True)

    def test_the_settings_keep_their_order_for_a_caller_that_gives_them_by_position(self) -> None:
        """0.3.0 put `layout_provider` sixth: the OCR worker's "cpu" became the layout provider and it would not start."""
        self.assertEqual([f.name for f in fields(Settings)],
                         ["server_url", "model", "layout_model_dir", "upright_dir", "device", "pages_at_once",
                          "regions_at_once", "request_timeout_s", "work_dir", "layout_provider", "layout_deform"])

    def test_a_page_comes_back_as_text_and_its_folder_goes(self) -> None:
        self.fake.script |= {"markdown": TABLE, "blocks": 2}
        page = PageReader(self.settings).read(b"png")
        self.assertEqual((page.regions, page.unread), (2, 0))
        self.assertIn("| 15/01/2027 | € 2.400,00 |", page.text)
        self.assertFalse(self.fake.seen[0].exists())

    def test_regions_the_server_did_not_answer_are_counted(self) -> None:
        self.fake.script |= {"blocks": 4, "failed_blocks": 1}
        self.assertEqual(PageReader(self.settings).read(b"png").unread, 1)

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

    def test_the_upright_models_run_on_the_layout_device(self) -> None:
        """Unnamed, the SDK left oneDNN on for them: on 27-11 one page in twenty raised `std::exception`."""
        upright = PageReader(self.settings)._config(self.work)["upright"]
        self.assertEqual((upright["enabled"], upright["device"]), (True, "cpu"))
        self.assertFalse(upright["doc_gate"])  # a sideways page of one table is turned too, on the line vote
        self.assertEqual(upright["model_dir"], str(Path("/models/upright/PP-LCNet_x1_0_doc_ori")))

    def test_without_upright_models_the_page_is_read_as_given(self) -> None:
        reader = PageReader(Settings("http://127.0.0.1:8087", "minicpm-ocr", Path("/models/layout"),
                                     work_dir=self.work))
        self.assertEqual(reader._config(self.work)["upright"], {"enabled": False})
        self.assertIsNone(reader._slots.get()[1])


if __name__ == "__main__":
    unittest.main()
