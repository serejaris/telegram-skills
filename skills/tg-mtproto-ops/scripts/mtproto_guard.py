from __future__ import annotations

import asyncio
from dataclasses import dataclass
import fcntl
import hashlib
import inspect
import json
import os
from pathlib import Path
import random
import re
import time
from typing import Any, Callable
import weakref

RETRY_WAIT = "retry_wait"
PEER_SLOWMODE = "peer_slowmode"
HALT_FROZEN = "halt_frozen"
HALT_PEER_FLOOD = "halt_peer_flood"
HALT_DEAD_SESSION = "halt_dead_session"
UNKNOWN = "unknown"
REJECTED = "rejected"

EDIT_PIN_INTERVAL_SECONDS = 5.5
SEND_INTERVAL_SECONDS = 1.5
DELETE_INTERVAL_SECONDS = 1.0
RESOLVE_INTERVAL_SECONDS = 1.5
GLOBAL_WRITE_FLOOR_SECONDS = 0.35
DEFAULT_INLINE_RETRY_MAX_SECONDS = 10
DEFAULT_JITTER_MAX_RATIO = 0.35
RETRY_JITTER_RANGE_SECONDS = (0.5, 2.5)
COOLDOWN_BUFFER_SECONDS = 5.0
PEER_FLOOD_COOLDOWN_SECONDS = 1800
FATAL_SESSION_COOLDOWN_SECONDS = 3600

EDIT_PIN_METHODS = frozenset(
    {
        "EditMessageRequest",
        "EditStoryRequest",
        "UpdatePinnedMessageRequest",
        "UnpinAllMessagesRequest",
        "EditChatAboutRequest",
        "EditChatTitleRequest",
        "EditChatPhotoRequest",
        "EditTitleRequest",
        "EditPhotoRequest",
        "EditAdminRequest",
        "EditBannedRequest",
        "EditChatAdminRequest",
        "EditChatDefaultBannedRightsRequest",
    }
)
SEND_METHODS = frozenset(
    {
        "SendMessageRequest",
        "SendMediaRequest",
        "SendMultiMediaRequest",
        "ForwardMessagesRequest",
        "SendScheduledMessagesRequest",
        "SendStoryRequest",
        "SendVoteRequest",
        "SendReactionRequest",
        "CreateForumTopicRequest",
        "EditForumTopicRequest",
    }
)
DELETE_METHODS = frozenset(
    {
        "DeleteMessagesRequest",
        "DeleteStoriesRequest",
        "DeleteHistoryRequest",
        "DeleteParticipantHistoryRequest",
    }
)
RESOLVE_METHODS = frozenset(
    {
        "ResolveUsernameRequest",
        "ImportContactsRequest",
    }
)

_WAIT_SUFFIX_RE = re.compile(r"(?:FLOOD_PREMIUM_WAIT|FLOOD_WAIT|SLOWMODE_WAIT)_(\d+)")
_GUARDED_SUBCLASSES: weakref.WeakKeyDictionary[type, type] = weakref.WeakKeyDictionary()


@dataclass(frozen=True)
class ErrorDecision:
    action: str
    reason: str
    wait: int = 0
    peer_local: bool = False


class MtprotoCircuitOpen(RuntimeError):
    def __init__(self, reason: str, *, retry_after: float) -> None:
        super().__init__(f"{reason} (retry_after={retry_after:.2f}s)")
        self.reason = reason
        self.retry_after = retry_after


def unwrap_request(request: Any) -> Any:
    current = request[0] if isinstance(request, (list, tuple)) and request else request
    while getattr(current, "query", None) is not None:
        current = current.query
    return current


def request_method_name(request: Any, fallback: str = "unknown") -> str:
    inner = unwrap_request(request)
    if inner is None:
        return fallback
    return type(inner).__name__


def extract_peer_scope(request: Any) -> str:
    inner = unwrap_request(request)
    if inner is None:
        return "global"
    target = getattr(inner, "to_peer", None)
    if target is None:
        target = getattr(inner, "peer", None)
    if target is None:
        target = getattr(inner, "channel", None)
    if target is None:
        chat_id = getattr(inner, "chat_id", None)
        if isinstance(chat_id, int) and not isinstance(chat_id, bool):
            return f"chat:{abs(chat_id)}"
        return "global"
    if isinstance(target, int) and not isinstance(target, bool):
        text = str(target)
        if text.startswith("-100") and len(text) > 4:
            return f"channel:{int(text[4:])}"
        if target < 0:
            return f"chat:{abs(target)}"
        return f"user:{target}"
    if isinstance(target, str):
        cleaned = target.strip().lstrip("@").lower()
        if cleaned in ("me", "self"):
            return "self"
        return f"username:{cleaned}" if cleaned else "global"
    cls_name = type(target).__name__
    if "Self" in cls_name:
        return "self"
    if getattr(target, "channel_id", None) is not None:
        return f"channel:{int(target.channel_id)}"
    if getattr(target, "chat_id", None) is not None:
        return f"chat:{int(target.chat_id)}"
    if getattr(target, "user_id", None) is not None:
        return f"user:{int(target.user_id)}"
    if getattr(target, "id", None) is not None:
        if "Channel" in cls_name:
            return f"channel:{int(target.id)}"
        if "Chat" in cls_name:
            return f"chat:{int(target.id)}"
        return f"user:{int(target.id)}"
    return "global"


def pace_buckets_for_request(request: Any) -> list[tuple[tuple[str, str], float]]:
    inner = unwrap_request(request)
    if inner is None:
        return []
    name = type(inner).__name__
    if name in EDIT_PIN_METHODS:
        return [
            (("edit_pin", extract_peer_scope(inner)), EDIT_PIN_INTERVAL_SECONDS),
            (("write_global", "*"), GLOBAL_WRITE_FLOOR_SECONDS),
        ]
    if name in SEND_METHODS:
        return [
            (("send", extract_peer_scope(inner)), SEND_INTERVAL_SECONDS),
            (("write_global", "*"), GLOBAL_WRITE_FLOOR_SECONDS),
        ]
    if name in DELETE_METHODS:
        return [
            (("delete", extract_peer_scope(inner)), DELETE_INTERVAL_SECONDS),
            (("write_global", "*"), GLOBAL_WRITE_FLOOR_SECONDS),
        ]
    if name in RESOLVE_METHODS:
        return [(("resolve", "*"), RESOLVE_INTERVAL_SECONDS)]
    return []


def classify_mtproto_error(error: BaseException) -> ErrorDecision:
    cls_name = type(error).__name__
    rpc_message = str(getattr(error, "message", "") or "")
    code = getattr(error, "code", None)
    text = f"{cls_name} {rpc_message} {error}"

    if cls_name in ("FrozenMethodInvalidError", "FrozenParticipantMissingError") or (
        "FROZEN_METHOD_INVALID" in text or "FROZEN_PARTICIPANT_MISSING" in text
    ):
        return ErrorDecision(HALT_FROZEN, reason="account_frozen", wait=FATAL_SESSION_COOLDOWN_SECONDS)

    if cls_name == "PeerFloodError" or "PEER_FLOOD" in text:
        return ErrorDecision(HALT_PEER_FLOOD, reason="peer_flood", wait=PEER_FLOOD_COOLDOWN_SECONDS)

    if cls_name in (
        "AuthKeyDuplicatedError",
        "SessionRevokedError",
        "SessionExpiredError",
        "UserDeactivatedBanError",
        "UserDeactivatedError",
    ) or any(
        token in text
        for token in (
            "AUTH_KEY_DUPLICATED",
            "SESSION_REVOKED",
            "SESSION_EXPIRED",
            "USER_DEACTIVATED_BAN",
            "USER_DEACTIVATED",
        )
    ):
        return ErrorDecision(HALT_DEAD_SESSION, reason="dead_session", wait=FATAL_SESSION_COOLDOWN_SECONDS)

    seconds_attr = getattr(error, "seconds", None)
    parsed_wait = int(seconds_attr) if isinstance(seconds_attr, (int, float)) and not isinstance(seconds_attr, bool) else None
    if parsed_wait is None:
        match = _WAIT_SUFFIX_RE.search(text)
        if match:
            parsed_wait = int(match.group(1))

    if cls_name == "SlowModeWaitError" or "SLOWMODE_WAIT" in text:
        return ErrorDecision(
            PEER_SLOWMODE,
            reason="slowmode_wait",
            wait=max(1, parsed_wait or 1),
            peer_local=True,
        )

    if cls_name in ("FloodWaitError", "FloodPremiumWaitError", "FloodTestPhoneWaitError") or (
        "FLOOD_WAIT" in text or "FLOOD_PREMIUM_WAIT" in text
    ):
        return ErrorDecision(RETRY_WAIT, reason="flood_wait", wait=max(1, parsed_wait or 1))

    if isinstance(error, (TimeoutError, ConnectionError, OSError)) or (
        isinstance(code, int) and code >= 500
    ) or cls_name in ("ServerError", "TimedOutError", "RpcCallFailError"):
        return ErrorDecision(UNKNOWN, reason=cls_name)

    return ErrorDecision(REJECTED, reason=rpc_message or cls_name)


class SessionFileLease:
    def __init__(
        self,
        session_path: str | Path,
        *,
        profile: str = "primary",
        lock_dir: str | Path | None = None,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        target = Path(session_path)
        if not str(target).endswith(".session"):
            target = Path(str(target) + ".session")
        root = Path(lock_dir) if lock_dir is not None else target.parent / ".mtproto-locks"
        session_key = hashlib.sha256(str(target.resolve()).encode("utf-8")).hexdigest()[:24]
        profile_key = hashlib.sha256(profile.strip().encode("utf-8")).hexdigest()[:24]
        self.lock_path = root / f"{session_key}.lock"
        self.cooldown_path = root / f"{profile_key}.cooldown.json"
        self._wall_clock = wall_clock
        self._fd: int | None = None

    def acquire(self) -> "SessionFileLease":
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise MtprotoCircuitOpen("session_busy", retry_after=1.0) from exc
            self._fd = fd
            payload = json.dumps({"pid": os.getpid()}).encode("utf-8")
            os.ftruncate(fd, 0)
            os.pwrite(fd, payload, 0)
            remaining = self.cooldown_remaining()
            if remaining > 0:
                raise MtprotoCircuitOpen(self.cooldown_reason(), retry_after=remaining)
            return self
        except BaseException:
            self.release()
            if self._fd is None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            raise

    def release(self) -> None:
        if self._fd is not None:
            fd = self._fd
            self._fd = None
            os.close(fd)

    def __enter__(self) -> "SessionFileLease":
        return self.acquire()

    def __exit__(self, *args: object) -> None:
        self.release()

    def cooldown_remaining(self) -> float:
        if not self.cooldown_path.is_file():
            return 0.0
        try:
            data = json.loads(self.cooldown_path.read_text(encoding="utf-8"))
            until = float(data.get("until", 0.0))
        except (OSError, ValueError, TypeError):
            return 0.0
        return max(0.0, until - self._wall_clock())

    def cooldown_reason(self) -> str:
        if not self.cooldown_path.is_file():
            return "flood_wait"
        try:
            data = json.loads(self.cooldown_path.read_text(encoding="utf-8"))
            return str(data.get("reason") or "flood_wait")
        except (OSError, ValueError, TypeError):
            return "flood_wait"

    def remember_cooldown(
        self,
        seconds: float,
        *,
        method: str,
        reason: str = "flood_wait",
        buffer_seconds: float = COOLDOWN_BUFFER_SECONDS,
    ) -> float:
        self.cooldown_path.parent.mkdir(parents=True, exist_ok=True)
        guard_file = self.cooldown_path.with_suffix(".guard")
        with guard_file.open("a", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            now = self._wall_clock()
            until = now + max(0.0, float(seconds)) + max(0.0, float(buffer_seconds))
            if self.cooldown_path.is_file():
                try:
                    existing = json.loads(self.cooldown_path.read_text(encoding="utf-8"))
                    until = max(until, float(existing.get("until", 0.0)))
                except (OSError, ValueError, TypeError):
                    pass
            tmp = self.cooldown_path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(
                json.dumps({"until": until, "reason": reason, "method": method}),
                encoding="utf-8",
            )
            tmp.replace(self.cooldown_path)
            return max(0.0, until - now)


def batch_pause_delays(
    total_items: int,
    *,
    pace_seconds: float = 2.5,
    jitter_max_seconds: float = 2.5,
    burst_every: int = 10,
    burst_pause_range: tuple[float, float] = (20.0, 35.0),
    uniform_fn: Callable[[float, float], float] = random.uniform,
) -> list[float]:
    if not isinstance(total_items, int) or isinstance(total_items, bool) or total_items < 0:
        raise ValueError("total_items must be a non-negative integer")
    if pace_seconds < 0 or jitter_max_seconds < 0:
        raise ValueError("pace_seconds and jitter_max_seconds must be non-negative")
    delays: list[float] = []
    for sent_count in range(1, total_items):
        if burst_every > 0 and (sent_count % burst_every) == 0:
            low, high = burst_pause_range
            delays.append(max(pace_seconds, float(uniform_fn(low, high))))
        else:
            extra = max(0.0, float(uniform_fn(0.0, jitter_max_seconds))) if jitter_max_seconds > 0 else 0.0
            delays.append(float(pace_seconds) + extra)
    return delays


class MtprotoFloodGuard:
    def __init__(
        self,
        *,
        lease: SessionFileLease | None = None,
        inline_retry_max_seconds: int = DEFAULT_INLINE_RETRY_MAX_SECONDS,
        pace_scale: float = 1.0,
        jitter_max_ratio: float = DEFAULT_JITTER_MAX_RATIO,
        uniform_fn: Callable[[float, float], float] = random.uniform,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        self._lease = lease
        self._inline_retry_max = max(0, int(inline_retry_max_seconds))
        self._pace_scale = max(0.0, float(pace_scale))
        self._jitter_max_ratio = max(0.0, float(jitter_max_ratio))
        self._uniform = uniform_fn
        self._clock = clock
        self._sleep = sleep_fn
        self._next_allowed: dict[tuple[str, str], float] = {}
        self._inline_retry_used = False
        self._tripped_reason: str | None = None
        self._tripped_until: float | None = None
        self._trip_event = asyncio.Event()

    def _raise_if_tripped(self) -> None:
        if self._tripped_until is None:
            return
        now = self._clock()
        if now < self._tripped_until:
            raise MtprotoCircuitOpen(
                self._tripped_reason or "flood_wait",
                retry_after=max(0.0, self._tripped_until - now),
            )

    def _latch(self, reason: str, wait_seconds: float, *, method: str) -> None:
        recorded = float(wait_seconds)
        if self._lease is not None:
            recorded = self._lease.remember_cooldown(wait_seconds, method=method, reason=reason)
        until = self._clock() + max(0.001, recorded, float(wait_seconds))
        if self._tripped_until is None or until > self._tripped_until:
            self._tripped_until = until
        self._tripped_reason = reason
        self._trip_event.set()

    def _step_with_positive_jitter(self, interval: float) -> float:
        base = interval * self._pace_scale
        if base <= 0.0 or self._jitter_max_ratio <= 0.0:
            return base
        extra = max(0.0, float(self._uniform(0.0, self._jitter_max_ratio)))
        return base + base * extra

    async def _wait(self, delay: float) -> None:
        if delay <= 0:
            return
        if self._sleep is asyncio.sleep:
            try:
                await asyncio.wait_for(self._trip_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
        else:
            await self._sleep(delay)

    async def _pace_single(self, key: tuple[str, str], interval: float) -> None:
        now = self._clock()
        fire_at = max(now, self._next_allowed.get(key, now))
        self._next_allowed[key] = fire_at + self._step_with_positive_jitter(interval)
        delay = fire_at - now
        if delay > 0:
            await self._wait(delay)
            self._raise_if_tripped()

    async def _pace(self, keys: list[tuple[tuple[str, str], float]]) -> None:
        if not keys or self._pace_scale <= 0.0:
            return
        for key, interval in keys:
            await self._pace_single(key, interval)

    def _apply_decision_or_raise(self, error: BaseException, request: Any) -> ErrorDecision:
        decision = classify_mtproto_error(error)
        method = request_method_name(getattr(error, "request", None) or request)
        if decision.action == PEER_SLOWMODE:
            scope = extract_peer_scope(request)
            if scope != "global":
                key = ("send", scope)
                due = self._clock() + float(decision.wait) + 1.0
                self._next_allowed[key] = max(self._next_allowed.get(key, 0.0), due)
            raise error
        if decision.action in (HALT_FROZEN, HALT_PEER_FLOOD, HALT_DEAD_SESSION):
            self._latch(decision.reason, float(decision.wait), method=method)
            raise error
        if decision.action != RETRY_WAIT:
            raise error
        return decision

    async def invoke(self, request: Any, call_fn: Callable[[], Any]) -> Any:
        self._raise_if_tripped()
        keys = pace_buckets_for_request(request)
        await self._pace(keys)
        try:
            return await call_fn()
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit, asyncio.CancelledError)):
                raise
            decision = self._apply_decision_or_raise(exc, request)
            method = request_method_name(getattr(exc, "request", None) or request)
            can_retry = (
                not self._inline_retry_used
                and self._inline_retry_max > 0
                and decision.wait <= self._inline_retry_max
            )
            if not can_retry:
                self._latch("flood_wait", float(decision.wait), method=method)
                raise
            self._inline_retry_used = True
            retry_extra = (
                max(0.0, float(self._uniform(*RETRY_JITTER_RANGE_SECONDS)))
                if self._jitter_max_ratio > 0.0
                else 0.0
            )
            await self._wait(float(decision.wait) + 1.0 + retry_extra)
            self._raise_if_tripped()
            now_after = self._clock()
            for key, interval in keys:
                self._next_allowed[key] = max(
                    self._next_allowed.get(key, 0.0),
                    now_after + self._step_with_positive_jitter(interval),
                )
            try:
                return await call_fn()
            except BaseException as retry_exc:
                if isinstance(retry_exc, (KeyboardInterrupt, SystemExit, asyncio.CancelledError)):
                    raise
                retry_decision = self._apply_decision_or_raise(retry_exc, request)
                retry_method = request_method_name(getattr(retry_exc, "request", None) or request)
                self._latch("flood_wait", float(retry_decision.wait), method=retry_method)
                raise

    def attach(self, client: Any) -> Any:
        if getattr(client, "_mtproto_flood_guard", None) is not None:
            return client
        if hasattr(client, "_call") and callable(getattr(client, "_call", None)):
            orig_call = client._call
            guard = self

            async def _guarded_call(sender: Any, request: Any, *args: Any, **kwargs: Any) -> Any:
                return await guard.invoke(
                    request,
                    lambda: orig_call(sender, request, *args, **kwargs),
                )

            client._orig_mtproto_call = orig_call
            client._call = _guarded_call
            client._mtproto_flood_guard = self
            return client
        cls = type(client)
        if callable(client) and inspect.iscoroutinefunction(getattr(cls, "__call__", None)):
            sub = _GUARDED_SUBCLASSES.get(cls)
            if sub is None:
                orig_dunder = cls.__call__

                class _GuardedClient(cls):
                    async def __call__(self, request: Any, *args: Any, **kwargs: Any) -> Any:
                        active = getattr(self, "_mtproto_flood_guard", None)
                        if active is None:
                            return await orig_dunder(self, request, *args, **kwargs)
                        return await active.invoke(
                            request,
                            lambda: orig_dunder(self, request, *args, **kwargs),
                        )

                _GuardedClient.__name__ = cls.__name__
                _GuardedClient.__qualname__ = cls.__qualname__
                _GuardedClient.__module__ = cls.__module__
                _GUARDED_SUBCLASSES[cls] = _GuardedClient
                sub = _GuardedClient
            client._orig_mtproto_class = cls
            client._mtproto_flood_guard = self
            client.__class__ = sub
        return client

    def detach(self, client: Any) -> None:
        if getattr(client, "_mtproto_flood_guard", None) is None:
            return
        orig_call = getattr(client, "_orig_mtproto_call", None)
        if orig_call is not None:
            client._call = orig_call
            delattr(client, "_orig_mtproto_call")
        orig_cls = getattr(client, "_orig_mtproto_class", None)
        if orig_cls is not None:
            client.__class__ = orig_cls
            delattr(client, "_orig_mtproto_class")
        delattr(client, "_mtproto_flood_guard")
