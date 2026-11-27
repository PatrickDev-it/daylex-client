import asyncio
import json
import unittest
from enum import StrEnum
from unittest.mock import AsyncMock

from bounded_planner import Planner, PlanningError


class Goal(StrEnum):
    RESTORE = "restore"
    VERIFY = "verify"


class Action(StrEnum):
    CHECK = "check_backup"
    NOTIFY = "notify"
    RESTORE = "restore"


class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.planner = Planner(Goal, Action, Action.RESTORE)
        self.send = AsyncMock(return_value=json.dumps({"cover": "I will restore the backup.",
                                                       "actions": ["check_backup", "restore"]}))

    async def test_independent_restore_workflow(self):
        schedule = await self.planner.plan([Goal.VERIFY, Goal.RESTORE, Goal.VERIFY], self.send,
                                           required=[Action.CHECK])
        self.assertEqual(schedule.actions, (Action.CHECK, Action.RESTORE))
        public, = self.send.await_args.args
        self.assertEqual(public.codes()["goals"], ("verify", "restore"))
        self.assertEqual(json.loads(public.prompt().splitlines()[-1])["required"], ["check_backup"])

    async def test_no_free_text_reaches_transport(self):
        for goals, allowed, required in [(["restore"], None, []), ([Action.RESTORE], None, []),
                                        ([], None, []), ([Goal.RESTORE], ["private"], []),
                                        ([Goal.RESTORE], [Action.RESTORE], ["private"])]:
            with self.assertRaises(PlanningError):
                await self.planner.plan(goals, self.send, available=allowed, required=required)
        self.send.assert_not_awaited()

    async def test_sentence_punctuation_does_not_block_a_valid_workflow(self):
        for cover in ("Ricontrollo il risultato: manca la conferma.", "Verifico il risultato; poi ti aggiorno."):
            self.send.return_value = json.dumps({"cover": cover, "actions": ["restore"]})
            self.assertEqual((await self.planner.plan([Goal.RESTORE], self.send)).cover, cover)
        for cover in ("mailto:external", "https://example.org", "<a>link</a>"):
            self.send.return_value = json.dumps({"cover": cover, "actions": ["restore"]})
            with self.assertRaises(PlanningError):
                await self.planner.plan([Goal.RESTORE], self.send)

    async def test_reject_entire_invalid_schedule(self):
        for codes in ([], ["notify", "restore"], ["check_backup"], ["restore"], ["check_backup", "check_backup", "restore"],
                      ["private", "restore"]):
            self.send.return_value = json.dumps({"cover": "Plan", "actions": codes})
            with self.assertRaises(PlanningError):
                await self.planner.plan([Goal.RESTORE], self.send, available=[Action.CHECK, Action.RESTORE],
                                        required=[Action.CHECK])
        for raw in ('{"cover":"<a>","actions":["restore"]}', '{"cover":"X","actions":["restore"],"input":"X"}', "x" * 4097):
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
