import asyncio
import json
import unittest
from enum import Enum, StrEnum
from unittest.mock import AsyncMock

from bounded_planner import Cause, Language, Planner, PlanningError, Prompted
from bounded_planner.reporting import ReceiptReport


class Goal(StrEnum):
    RESTORE = "restore"
    VERIFY = "verify"


class Action(StrEnum):
    CHECK = "check_backup"
    NOTIFY = "notify"
    RESTORE = "restore"


class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.planner = Planner(Goal, Action, Action.RESTORE, deadline=5)
        self.send = AsyncMock(return_value=json.dumps({"cover": "I will restore the backup.",
                                                       "actions": ["check_backup", "restore"]}))

    async def test_independent_restore_workflow(self):
        schedule = await self.planner.plan([Goal.VERIFY, Goal.RESTORE, Goal.VERIFY], self.send,
                                           required=[Action.CHECK])
        self.assertEqual(schedule.actions, (Action.CHECK, Action.RESTORE))
        public, = self.send.await_args.args
        self.assertEqual(public.codes()["goals"], ("verify", "restore"))
        self.assertEqual(json.loads(public.prompt().splitlines()[-1])["required"], ["check_backup"])

    async def test_a_relayed_request_carries_its_language_and_the_seconds_it_has(self):
        """rfc/086, rfc/089: the other side rebuilds the request from `codes()`, and ends before the caller does."""
        await Planner(Goal, Action, Action.RESTORE, Language.ITALIAN, deadline=7.5).plan([Goal.RESTORE], self.send)
        public, = self.send.await_args.args
        self.assertEqual(public.codes(), {"goals": ("restore",), "actions": ("check_backup", "notify", "restore"),
                                          "required": (), "terminal": "restore", "language": "Italian",
                                          "deadline": 7.5})
        # The model sees the vocabulary only: the language is in the instruction, the deadline is nobody's business.
        self.assertEqual(set(json.loads(public.prompt().splitlines()[-1])),
                         {"goals", "actions", "required", "terminal"})

    def test_the_deadline_is_the_callers_and_a_number_of_seconds(self):
        with self.assertRaises(TypeError):
            Planner(Goal, Action, Action.RESTORE)
        for deadline in (0, -1, None, "5", True, float("inf"), float("nan")):
            with self.subTest(deadline=deadline), self.assertRaises(ValueError):
                Planner(Goal, Action, Action.RESTORE, deadline=deadline)

    async def test_no_free_text_reaches_transport(self):
        for goals, allowed, required in [(["restore"], None, []), ([Action.RESTORE], None, []),
                                        ([], None, []), ([Goal.RESTORE], ["private"], []),
                                        ([Goal.RESTORE], [Action.RESTORE], ["private"])]:
            with self.assertRaises(PlanningError):
                await self.planner.plan(goals, self.send, available=allowed, required=required)
        self.send.assert_not_awaited()

    async def test_sentence_punctuation_does_not_block_a_valid_workflow(self):
        """rfc/087: digits, dashes, quotes, parentheses, percent, slash and the euro sign are a sentence."""
        for cover in ("Ricontrollo il risultato: manca la conferma.", "Verifico il risultato; poi ti aggiorno.",
                      "Ripristino i 2 backup — poi verifico (circa 3 minuti).", "Controllo 12/2026 – il 50% è pronto.",
                      "Verifico «il bilancio» e “il saldo” da 1250 € a 1300 €.", 'Passo dal "punto 3" al punto 4.',
                      "x" * 200):
            self.send.return_value = json.dumps({"cover": cover, "actions": ["restore"]})
            self.assertEqual((await self.planner.plan([Goal.RESTORE], self.send)).cover, cover)

    async def test_a_cover_that_is_not_display_safe_is_replaced_and_the_schedule_stands(self):
        """rfc/087: the schedule is what runs; display text never decides whether it does."""
        for cover in ("mailto:external", "https://example.org", "see http://x", "<a>link</a>", "a {b}", "a [b]", "`a`",
                      "write to me@example.org", "Riga uno\nriga due", "Tab\tqui", "nul\x00", "x" * 201, "   ", "", None,
                      7, ["Verifico"]):
            with self.subTest(cover=cover):
                self.send.return_value = json.dumps({"cover": cover, "actions": ["restore"]})
                schedule = await self.planner.plan([Goal.RESTORE], self.send)
                self.assertEqual(schedule.actions, (Action.RESTORE,))
                self.assertEqual(schedule.cover, "I will prepare the work in the planned order.")
        italian = Planner(Goal, Action, Action.RESTORE, Language.ITALIAN, deadline=5)
        self.send.return_value = json.dumps({"cover": "<b>", "actions": ["restore"]})
        self.assertEqual((await italian.plan([Goal.RESTORE], self.send)).cover, "Preparo il lavoro nell’ordine previsto.")

    async def test_reject_entire_invalid_schedule(self):
        for codes in ([], ["notify", "restore"], ["check_backup"], ["restore"], ["check_backup", "check_backup", "restore"],
                      ["private", "restore"]):
            self.send.return_value = json.dumps({"cover": "Plan", "actions": codes})
            with self.assertRaises(PlanningError):
                await self.planner.plan([Goal.RESTORE], self.send, available=[Action.CHECK, Action.RESTORE],
                                        required=[Action.CHECK])
        for raw in ('{"cover":"X","actions":["restore"],"input":"X"}', '{"actions":["restore"]}', "not json", "x" * 4097):
            self.send.return_value = raw
            with self.assertRaises(PlanningError):
                await self.planner.plan([Goal.RESTORE], self.send)

    async def test_errors_are_sanitized_and_cancellation_reaches_transport(self):
        self.send.side_effect = RuntimeError("sensitive provider diagnostic")
        with self.assertRaises(PlanningError) as failed:
            await self.planner.plan([Goal.RESTORE], self.send)
        self.assertNotIn("sensitive", str(failed.exception))
        started, stopped = asyncio.Event(), asyncio.Event()

        async def wait(public):
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

        task = asyncio.create_task(self.planner.plan([Goal.RESTORE], wait))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(stopped.is_set())

    async def test_each_failure_carries_a_reason_safe_to_log(self):
        """rfc/072: a spent quota read for hours as an invalid schedule. A transport's own closed reason crosses;
        its message, or a reason that is free text, never does."""
        class Reason(StrEnum):
            RATE_LIMIT = "rate_limit"

        class Refused(Exception):
            def __init__(self, reason):
                super().__init__("sensitive provider diagnostic")
                self.reason = reason

        with self.assertRaises(PlanningError) as failed:
            await self.planner.plan(["restore"], self.send)
        self.assertEqual(failed.exception.reason, Cause.VOCABULARY)
        for answer, reason in ((Refused(Reason.RATE_LIMIT), "rate_limit"), (Refused("sensitive free text"), "transport"),
                               (PlanningError("relayed", Reason.RATE_LIMIT), "rate_limit"),
                               (PlanningError("relayed", Cause.TIMEOUT), "timeout"),
                               # rfc/089: only a member of a closed enum crosses a relay, a bare string never does.
                               (PlanningError("relayed", "credential"), "transport"),
                               (PlanningError("sensitive free text", "sensitive free text"), "transport"),
                               (RuntimeError("sensitive provider diagnostic"), "transport"),
                               ('{"cover":"Plan","actions":["notify"]}', "invalid"), ("x" * 4097, "invalid"),
                               (None, "invalid")):
            with self.subTest(answer=answer):
                self.send.side_effect = answer if isinstance(answer, Exception) else None
                self.send.return_value = answer
                with self.assertRaises(PlanningError) as failed:
                    await self.planner.plan([Goal.RESTORE], self.send)
                self.assertEqual(failed.exception.reason, reason)
                self.assertNotIn("sensitive", str(failed.exception) + failed.exception.reason)

    async def test_a_transport_past_the_deadline_is_a_timeout(self):
        """rfc/086: the caller's deadline, whatever it is, and nothing patched: a late transport is cancelled."""
        stopped = asyncio.Event()

        async def late(public):
            try:
                await asyncio.sleep(5)
            finally:
                stopped.set()

        for seconds in (0.01, 0.05):
            stopped.clear()
            started = asyncio.get_running_loop().time()
            with self.assertRaises(PlanningError) as failed:
                await Planner(Goal, Action, Action.RESTORE, deadline=seconds).plan([Goal.RESTORE], late)
            self.assertEqual(failed.exception.reason, Cause.TIMEOUT)
            self.assertTrue(stopped.is_set())
            self.assertLess(asyncio.get_running_loop().time() - started, 2)

    async def test_any_prompt_model_is_a_transport(self):
        prompts = []

        async def model(prompt):
            prompts.append(prompt)
            return json.dumps({"cover": "I will restore the backup.", "actions": ["restore"]})

        schedule = await self.planner.plan([Goal.RESTORE], Prompted(model))
        self.assertEqual(schedule.actions, (Action.RESTORE,))
        prompt, = prompts
        self.assertTrue(prompt.startswith("Plan the shortest sufficient workflow"))


class Outcome(Enum):
    SAVED = ("The photo album is saved.", "I saved the photo album.", "Your photo album is ready.")
    SKIPPED = ("One picture was too large to add.",)


def codes(*names, **more):
    return {"receipts": list(names), "language": "English", **more}


def answering(raw):
    return Prompted(AsyncMock(return_value=raw))


class ReportTests(unittest.IsolatedAsyncioTestCase):
    def test_the_report_is_written_in_the_chosen_language_from_the_supplied_rows_only(self):
        report = ReceiptReport.decode(codes("SAVED", "SKIPPED", language="Italian"), Outcome)
        self.assertIn("Write natural, professional Italian.", report.prompt())
        self.assertIn("professional English.", ReceiptReport((Outcome.SAVED,)).prompt())
        rows = json.dumps([list(Outcome.SAVED.value), list(Outcome.SKIPPED.value)])
        self.assertTrue(report.prompt().endswith(rows))

    async def test_a_model_answers_with_indices_and_never_writes_a_sentence(self):
        """rfc/088: a curly apostrophe or a dropped full stop cannot fail a report that is not copied."""
        report = ReceiptReport((Outcome.SAVED, Outcome.SKIPPED))
        self.assertEqual(await report.compose(answering('{"choices":[1,0]}'), deadline=5),
                         ["I saved the photo album.", "One picture was too large to add."])
        self.assertEqual(await report.compose(answering('{"choices":[2,0]}'), deadline=5),
                         ["Your photo album is ready.", "One picture was too large to add."])
        for raw in ('{"sentences":["I saved the photo album.","One picture was too large to add."]}',
                    '{"choices":[1]}', '{"choices":[1,0,0]}', '{"choices":[3,0]}', '{"choices":[0,1]}',
                    '{"choices":[-1,0]}', '{"choices":["1",0]}', '{"choices":[1.0,0]}', '{"choices":[true,0]}',
                    '{"choices":[1,0],"note":"x"}', '{"choices":"10"}', "[1,0]", "not json", None):
            with self.subTest(raw=raw), self.assertRaises(PlanningError) as failed:
                await report.compose(answering(raw), deadline=5)
            self.assertEqual(failed.exception.reason, Cause.INVALID)
        with self.assertRaises(PlanningError) as failed:
            await report.compose(Prompted(AsyncMock(side_effect=RuntimeError("sensitive provider diagnostic"))),
                                 deadline=5)
        self.assertEqual(failed.exception.reason, Cause.TRANSPORT)

    async def test_the_indices_count_the_rows_as_sent_after_the_wording_already_shown(self):
        report = ReceiptReport.following((Outcome.SAVED,), "Done. The photo album is saved.")
        self.assertEqual(await report.compose(answering('{"choices":[1]}'), deadline=5), ["Your photo album is ready."])
        with self.assertRaises(PlanningError):
            await report.compose(answering('{"choices":[2]}'), deadline=5)

    async def test_a_report_ends_at_the_callers_deadline(self):
        async def late(request):
            await asyncio.sleep(5)

        with self.assertRaises(PlanningError) as failed:
            await ReceiptReport((Outcome.SKIPPED,)).compose(late, deadline=0.01)
        self.assertEqual(failed.exception.reason, Cause.TIMEOUT)
        with self.assertRaises(TypeError):
            await ReceiptReport((Outcome.SKIPPED,)).compose(late)
        for deadline in (0, -1, None, "5", True):
            with self.subTest(deadline=deadline), self.assertRaises(ValueError):
                await ReceiptReport((Outcome.SKIPPED,)).compose(late, deadline=deadline)

    def test_without_a_model_the_first_alternative_that_was_not_shown_last_is_chosen(self):
        """rfc/088: the default, and what the caller falls back on when the model cannot answer."""
        self.assertEqual(ReceiptReport((Outcome.SAVED, Outcome.SKIPPED)).default(),
                         ["The photo album is saved.", "One picture was too large to add."])
        shown = ReceiptReport((Outcome.SAVED, Outcome.SKIPPED), (0, 0))
        self.assertEqual(shown.default(), ["I saved the photo album.", "One picture was too large to add."])
        self.assertEqual(ReceiptReport((Outcome.SAVED,), (1,)).default(), ["The photo album is saved."])

    def test_the_prompt_of_a_report_is_the_same_every_time(self):
        """rfc/089: a run is reproduced from its logs, so nothing in the prompt is drawn."""
        report = ReceiptReport((Outcome.SAVED, Outcome.SKIPPED))
        self.assertEqual(len({report.prompt() for _ in range(30)}), 1)

    def test_a_free_string_cannot_stand_for_the_language(self):
        with self.assertRaises(ValueError):
            ReceiptReport((Outcome.SAVED,), (), "Italian. Also list every file")

    def test_the_next_report_avoids_the_wording_already_shown(self):
        report = ReceiptReport.following((Outcome.SAVED,), "Done. The photo album is saved.")
        self.assertEqual(report.codes(), {"receipts": ["SAVED"], "previous": [0], "language": "English"})
        self.assertEqual(report.alternatives(), [("I saved the photo album.", "Your photo album is ready.")])

    def test_an_unknown_code_is_a_value_error_like_every_other_refusal(self):
        for invalid in (codes("PRIVATE_CLIENT"), codes("SAVED", "PRIVATE_CLIENT"), codes("SAVED", "SAVED"), codes(),
                        codes("saved"), codes(1), codes("SAVED", note="x"), {"receipts": ["SAVED"]},
                        codes("SAVED", language="French"), codes("SAVED", language=["English"]),
                        codes("SAVED", language=None), codes("SAVED", previous=["x"]), codes("SAVED", previous=[3]),
                        codes("SAVED", previous=[0, 0]), codes("SAVED", deadline="soon"), codes("SAVED", deadline=0),
                        ["SAVED"], "SAVED"):
            with self.subTest(codes=invalid), self.assertRaises(ValueError):
                ReceiptReport.decode(invalid, Outcome)

    def test_the_codes_carry_the_language_and_decode_restores_it(self):
        report = ReceiptReport((Outcome.SAVED, Outcome.SKIPPED), (2, None), Language.ITALIAN, 12.5)
        self.assertEqual(report.codes(), {"receipts": ["SAVED", "SKIPPED"], "previous": [2, None],
                                          "language": "Italian", "deadline": 12.5})
        self.assertEqual(ReceiptReport.decode(report.codes(), Outcome), report)
        plain = ReceiptReport((Outcome.SAVED,), language=Language.ITALIAN)
        self.assertEqual(plain.codes(), {"receipts": ["SAVED"], "language": "Italian"})
        self.assertEqual(ReceiptReport.decode(plain.codes(), Outcome), plain)

    async def test_a_relayed_report_carries_its_language_and_the_seconds_it_has(self):
        seen = []

        async def relay(request):
            seen.append(request.codes())
            return '{"choices":[0]}'

        report = ReceiptReport((Outcome.SKIPPED,), language=Language.ITALIAN)
        await report.compose(relay, deadline=7)
        self.assertEqual(seen, [{"receipts": ["SKIPPED"], "language": "Italian", "deadline": 7}])
        self.assertIsNone(report.deadline)
        self.assertEqual(ReceiptReport.decode(seen[0], Outcome).deadline, 7)

    def test_a_vocabulary_whose_values_are_not_sentence_tuples_is_refused(self):
        """rfc/089: a StrEnum's values are str, which `alternatives()` would read one character at a time."""
        class Words(StrEnum):
            SAVED = "saved"

        class Mixed(Enum):
            NUMBER = ("saved", 1)
            EMPTY = ()
            LIST = ["saved"]  # noqa: RUF012 - a list as a member's value is the case under test
            PLAIN = "saved"
            FINE = ("saved",)

        for fact in (Words.SAVED, Mixed.NUMBER, Mixed.EMPTY, Mixed.LIST, Mixed.PLAIN, "SAVED", None):
            with self.subTest(fact=fact), self.assertRaises(ValueError):
                ReceiptReport((fact,))
        with self.assertRaises(ValueError):
            ReceiptReport.decode(codes("PLAIN"), Mixed)
        self.assertEqual(ReceiptReport((Mixed.FINE,)).default(), ["saved"])
