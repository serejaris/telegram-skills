from __future__ import annotations

import asyncio
import itertools
from pathlib import Path
import sys
import tempfile
import textwrap
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_telethon_safety as linter
import mtproto_guard as mg


class _VirtualClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []
        self._waiters: list[tuple[float, asyncio.Future[None]]] = []
        self._driving = False

    def __call__(self) -> float:
        return self.now

    async def sleep(self, delay: float) -> None:
        self.sleeps.append(delay)
        target = self.now + delay
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[None] = loop.create_future()
        self._waiters.append((target, fut))
        if not self._driving:
            self._driving = True
            loop.call_soon(self._advance)
        await fut

    def _advance(self) -> None:
        self._driving = False
        if not self._waiters:
            return
        self._waiters.sort(key=lambda item: item[0])
        next_time, _ = self._waiters[0]
        if next_time > self.now:
            self.now = next_time
        while self._waiters and self._waiters[0][0] <= self.now:
            _, fut = self._waiters.pop(0)
            if not fut.done():
                fut.set_result(None)
        if self._waiters and not self._driving:
            self._driving = True
            asyncio.get_running_loop().call_soon(self._advance)


class EditMessageRequest:
    def __init__(self, peer: object, msg_id: int) -> None:
        self.peer = peer
        self.id = msg_id


class UpdatePinnedMessageRequest:
    def __init__(self, peer: object, msg_id: int) -> None:
        self.peer = peer
        self.id = msg_id


class SendMessageRequest:
    def __init__(self, peer: object, text: str) -> None:
        self.peer = peer
        self.message = text


class ResolveUsernameRequest:
    def __init__(self, username: str) -> None:
        self.username = username


class GetHistoryRequest:
    def __init__(self, peer: object) -> None:
        self.peer = peer


class InvokeWithoutUpdatesRequest:
    def __init__(self, query: object) -> None:
        self.query = query


class FloodWaitError(Exception):
    def __init__(self, seconds: int, request: object = None) -> None:
        super().__init__(f"FLOOD_WAIT_{seconds}")
        self.seconds = seconds
        self.code = 420
        self.message = f"FLOOD_WAIT_{seconds}"
        self.request = request


class FloodPremiumWaitError(Exception):
    def __init__(self, seconds: int) -> None:
        super().__init__(f"FLOOD_PREMIUM_WAIT_{seconds}")
        self.seconds = seconds
        self.code = 420


class SlowModeWaitError(Exception):
    def __init__(self, seconds: int) -> None:
        super().__init__(f"SLOWMODE_WAIT_{seconds}")
        self.seconds = seconds
        self.code = 420


class FrozenMethodInvalidError(Exception):
    def __init__(self) -> None:
        super().__init__("FROZEN_METHOD_INVALID")
        self.code = 420
        self.message = "FROZEN_METHOD_INVALID"


class PeerFloodError(Exception):
    def __init__(self) -> None:
        super().__init__("PEER_FLOOD")
        self.code = 400
        self.message = "PEER_FLOOD"


class AuthKeyDuplicatedError(Exception):
    def __init__(self) -> None:
        super().__init__("AUTH_KEY_DUPLICATED")
        self.code = 406
        self.message = "AUTH_KEY_DUPLICATED"


class MtprotoOpsTests(unittest.TestCase):
    def test_error_taxonomy_separates_waits_freezes_spamblocks_and_unknown(self) -> None:
        self.assertEqual(
            mg.classify_mtproto_error(FloodWaitError(18)).action,
            mg.RETRY_WAIT,
        )
        self.assertEqual(
            mg.classify_mtproto_error(FloodPremiumWaitError(6)).wait,
            6,
        )
        slow = mg.classify_mtproto_error(SlowModeWaitError(30))
        self.assertEqual(slow.action, mg.PEER_SLOWMODE)
        self.assertTrue(slow.peer_local)

        frozen = mg.classify_mtproto_error(FrozenMethodInvalidError())
        self.assertEqual(frozen.action, mg.HALT_FROZEN)

        peer_flood = mg.classify_mtproto_error(PeerFloodError())
        self.assertEqual(peer_flood.action, mg.HALT_PEER_FLOOD)

        dup = mg.classify_mtproto_error(AuthKeyDuplicatedError())
        self.assertEqual(dup.action, mg.HALT_DEAD_SESSION)

        unknown = mg.classify_mtproto_error(TimeoutError("socket timed out"))
        self.assertEqual(unknown.action, mg.UNKNOWN)

    def test_swallowed_flood_wait_writes_cooldown_and_halts_remaining_calls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wall = [5000.0]
            lease = mg.SessionFileLease(
                Path(tmp) / "account.session",
                profile="primary",
                wall_clock=lambda: wall[0],
            )
            clock = _VirtualClock()
            network_hits = 0

            class _FakeClient:
                async def _call(self, sender: object, request: object) -> str:
                    nonlocal network_hits
                    network_hits += 1
                    raise FloodWaitError(45, request=InvokeWithoutUpdatesRequest(request))

            client = _FakeClient()
            caught: list[str] = []

            async def run_loop() -> None:
                with lease:
                    guard = mg.MtprotoFloodGuard(
                        lease=lease,
                        inline_retry_max_seconds=10,
                        pace_scale=0.0,
                        jitter_max_ratio=0.0,
                        clock=clock,
                        sleep_fn=clock.sleep,
                    )
                    guard.attach(client)
                    try:
                        for idx in range(8):
                            try:
                                await client._call(None, UpdatePinnedMessageRequest(-1001234567, idx))
                            except Exception as exc:
                                caught.append(type(exc).__name__)
                    finally:
                        guard.detach(client)

            asyncio.run(run_loop())
            self.assertEqual(network_hits, 1)
            self.assertEqual(caught[0], "FloodWaitError")
            self.assertEqual(caught[1:], ["MtprotoCircuitOpen"] * 7)
            self.assertGreater(lease.cooldown_remaining(), 40.0)

            with self.assertRaises(mg.MtprotoCircuitOpen):
                with mg.SessionFileLease(
                    Path(tmp) / "account.session",
                    profile="primary",
                    wall_clock=lambda: wall[0],
                ):
                    pass

    def test_short_flood_retries_once_with_positive_jitter_then_second_latches(self) -> None:
        clock = _VirtualClock()
        samples = itertools.cycle([0.2, 1.25])
        guard = mg.MtprotoFloodGuard(
            inline_retry_max_seconds=10,
            pace_scale=0.0,
            jitter_max_ratio=0.35,
            uniform_fn=lambda lo, hi: max(lo, min(hi, next(samples))),
            clock=clock,
            sleep_fn=clock.sleep,
        )
        attempts = 0
        req = UpdatePinnedMessageRequest(-100999888, 1)

        async def first_call() -> str:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise FloodWaitError(4, request=req)
            return "recovered"

        async def exercise() -> None:
            result = await guard.invoke(req, first_call)
            self.assertEqual(result, "recovered")
            self.assertEqual(attempts, 2)
            self.assertGreaterEqual(clock.sleeps[0], 4.0 + 1.0 + 0.5)

            with self.assertRaises(FloodWaitError):
                await guard.invoke(req, lambda: _raise_async(FloodWaitError(3, request=req)))

            with self.assertRaises(mg.MtprotoCircuitOpen):
                await guard.invoke(req, lambda: _return_async("unreachable"))

        asyncio.run(exercise())

    def test_two_stage_pacer_keeps_channel_b_unblocked_and_enforces_positive_jitter(self) -> None:
        clock = _VirtualClock()
        guard = mg.MtprotoFloodGuard(
            pace_scale=1.0,
            jitter_max_ratio=0.0,
            clock=clock,
            sleep_fn=clock.sleep,
        )
        events: list[tuple[str, float]] = []

        async def record(tag: str) -> str:
            events.append((tag, clock()))
            return tag

        async def exercise_two_stage() -> None:
            await guard.invoke(GetHistoryRequest(-100111), lambda: record("read1"))
            await guard.invoke(GetHistoryRequest(-100111), lambda: record("read2"))
            self.assertEqual(clock.sleeps, [])

            await asyncio.gather(
                guard.invoke(EditMessageRequest(-100111, 1), lambda: record("a1")),
                guard.invoke(EditMessageRequest(-100111, 2), lambda: record("a2")),
                guard.invoke(EditMessageRequest(-100222, 1), lambda: record("b1")),
            )
            by_tag = dict(events)
            self.assertAlmostEqual(by_tag["a1"], 1000.0)
            self.assertAlmostEqual(by_tag["b1"], 1000.35)
            self.assertAlmostEqual(by_tag["a2"], 1005.5)

        asyncio.run(exercise_two_stage())

        jitter_clock = _VirtualClock()
        seq = itertools.cycle([0.08, 0.0, 0.28, 0.0, 0.19, 0.0])
        jitter_guard = mg.MtprotoFloodGuard(
            pace_scale=1.0,
            jitter_max_ratio=0.35,
            uniform_fn=lambda lo, hi: max(lo, min(hi, next(seq))),
            clock=jitter_clock,
            sleep_fn=jitter_clock.sleep,
        )
        stamps: list[float] = []

        async def exercise_jitter() -> None:
            for idx in range(3):
                await jitter_guard.invoke(
                    EditMessageRequest(-100333, idx),
                    lambda: _stamp_async(jitter_clock(), stamps),
                )

        asyncio.run(exercise_jitter())
        gaps = [round(stamps[i + 1] - stamps[i], 4) for i in range(len(stamps) - 1)]
        self.assertTrue(all(5.5 <= g <= 5.5 * 1.35 for g in gaps))
        self.assertNotEqual(gaps[0], gaps[1])

    def test_slowmode_stays_peer_local_while_frozen_halts_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lease = mg.SessionFileLease(Path(tmp) / "s.session", profile="primary")
            clock = _VirtualClock()
            guard = mg.MtprotoFloodGuard(
                lease=lease,
                pace_scale=1.0,
                jitter_max_ratio=0.0,
                clock=clock,
                sleep_fn=clock.sleep,
            )

            async def exercise() -> None:
                with lease:
                    with self.assertRaises(SlowModeWaitError):
                        await guard.invoke(
                            SendMessageRequest(-10010, "a"),
                            lambda: _raise_async(SlowModeWaitError(20)),
                        )
                    self.assertEqual(lease.cooldown_remaining(), 0.0)
                    ok = await guard.invoke(
                        SendMessageRequest(-10020, "b"),
                        lambda: _return_async("sent_other_chat"),
                    )
                    self.assertEqual(ok, "sent_other_chat")

                    with self.assertRaises(FrozenMethodInvalidError):
                        await guard.invoke(
                            SendMessageRequest(-10020, "c"),
                            lambda: _raise_async(FrozenMethodInvalidError()),
                        )
                    self.assertGreater(lease.cooldown_remaining(), 3500.0)
                    with self.assertRaises(mg.MtprotoCircuitOpen) as ctx:
                        await guard.invoke(
                            SendMessageRequest(-10020, "d"),
                            lambda: _return_async("blocked"),
                        )
                    self.assertEqual(ctx.exception.reason, "account_frozen")

            asyncio.run(exercise())

    def test_batch_pause_delays_inserts_breathing_pause_every_ten_items(self) -> None:
        seq = itertools.cycle([0.4, 1.9, 0.8, 2.2, 1.1, 26.5])
        delays = mg.batch_pause_delays(
            12,
            pace_seconds=2.5,
            jitter_max_seconds=2.5,
            burst_every=10,
            burst_pause_range=(20.0, 35.0),
            uniform_fn=lambda lo, hi: max(lo, min(hi, next(seq))),
        )
        self.assertEqual(len(delays), 11)
        regular = delays[:9] + [delays[10]]
        self.assertTrue(all(2.5 <= d <= 5.0 for d in regular))
        self.assertTrue(20.0 <= delays[9] <= 35.0)

    def test_session_file_lease_rejects_concurrent_process_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "live.session"
            first = mg.SessionFileLease(session, profile="primary")
            second = mg.SessionFileLease(session, profile="primary")
            with first:
                with self.assertRaises(mg.MtprotoCircuitOpen) as ctx:
                    second.acquire()
                self.assertEqual(ctx.exception.reason, "session_busy")

    def test_ast_linter_flags_all_five_telethon_footguns_and_passes_clean_code(self) -> None:
        unsafe = textwrap.dedent(
            """
            import asyncio

            async def bad(client, ids, names, req):
                await client.start()
                await client(req, flood_sleep_threshold=0)
                await asyncio.gather(*[client.send_message(u, "hi") for u in names])
                for mid in ids:
                    try:
                        await client.unpin_message("chan", mid)
                        await client.delete_messages("chan", mid)
                        await client.get_entity(names[0])
                    except Exception:
                        pass
            """
        )
        findings = linter.check_source(unsafe, path_label="unsafe.py")
        rules = {f.rule for f in findings}
        self.assertEqual(
            rules,
            {
                "interactive_client_start",
                "ignored_per_call_threshold",
                "gather_on_client",
                "loop_single_rpc",
                "swallowed_flood_wait",
            },
        )

        safe = textwrap.dedent(
            """
            from telethon.errors import FloodWaitError

            async def good(client, id_chunks, target):
                await client.connect()
                me = await client.get_me()
                if me is None:
                    raise RuntimeError("unauthorized")
                peer = await client.get_input_entity(target)
                for chunk in id_chunks:
                    try:
                        await client.delete_messages(peer, chunk)
                    except FloodWaitError:
                        raise
                    except Exception as exc:
                        raise RuntimeError("failed") from exc
            """
        )
        self.assertEqual(linter.check_source(safe, path_label="safe.py"), [])


async def _raise_async(exc: BaseException) -> None:
    raise exc


async def _return_async(val: str) -> str:
    return val


async def _stamp_async(ts: float, sink: list[float]) -> float:
    sink.append(ts)
    return ts


if __name__ == "__main__":
    unittest.main()
