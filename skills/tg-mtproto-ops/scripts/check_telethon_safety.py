from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys

CLIENT_MUTATION_ATTRS = frozenset(
    {
        "send_message",
        "send_file",
        "edit_message",
        "delete_messages",
        "pin_message",
        "unpin_message",
        "forward_messages",
        "get_entity",
        "get_messages",
    }
)
FLOOD_EXC_NAMES = frozenset(
    {
        "FloodWaitError",
        "FloodPremiumWaitError",
        "FLOOD_WAIT_ERRORS",
        "MtprotoCircuitOpen",
        "SyncUnavailable",
    }
)
BROAD_EXC_NAMES = frozenset({"Exception", "BaseException"})


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    severity: str
    message: str


def _call_attr_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _looks_like_client_expr(expr: ast.AST) -> bool:
    if isinstance(expr, ast.Name):
        lowered = expr.id.lower()
        return "client" in lowered or lowered in {"tg", "active", "account"}
    if isinstance(expr, ast.Attribute):
        return "client" in expr.attr.lower()
    return False


def _is_rpc_call(node: ast.Call) -> bool:
    if isinstance(node.func, ast.Attribute):
        if node.func.attr in CLIENT_MUTATION_ATTRS:
            return True
        if _looks_like_client_expr(node.func.value):
            return True
    if isinstance(node.func, ast.Name) and _looks_like_client_expr(node.func):
        return True
    return False


def _subtree_has_awaited_rpc(nodes: list[ast.stmt]) -> bool:
    for stmt in nodes:
        for child in ast.walk(stmt):
            if isinstance(child, ast.Await) and isinstance(child.value, ast.Call):
                if _is_rpc_call(child.value):
                    return True
    return False


def _handler_names(handler: ast.ExceptHandler) -> set[str]:
    if handler.type is None:
        return {"BaseException"}
    if isinstance(handler.type, ast.Name):
        return {handler.type.id}
    if isinstance(handler.type, ast.Attribute):
        return {handler.type.attr}
    if isinstance(handler.type, ast.Tuple):
        out: set[str] = set()
        for elt in handler.type.elts:
            if isinstance(elt, ast.Name):
                out.add(elt.id)
            elif isinstance(elt, ast.Attribute):
                out.add(elt.attr)
        return out
    return set()


def _handler_reraises(handler: ast.ExceptHandler) -> bool:
    for child in ast.walk(handler):
        if isinstance(child, ast.Raise):
            return True
    return False


def _is_gather_call(node: ast.Call) -> bool:
    if isinstance(node.func, ast.Name) and node.func.id == "gather":
        return True
    if isinstance(node.func, ast.Attribute) and node.func.attr == "gather":
        return True
    return False


def _gather_contains_rpc(node: ast.Call) -> bool:
    for arg in node.args:
        for child in ast.walk(arg):
            if isinstance(child, ast.Call) and _is_rpc_call(child):
                return True
    return False


def _is_scalar_delete_arg(ids_arg: ast.AST, loop_node: ast.AST) -> bool:
    if isinstance(ids_arg, ast.Constant) and isinstance(ids_arg.value, int):
        return True
    if isinstance(ids_arg, ast.Attribute) and ids_arg.attr in {"id", "msg_id", "message_id"}:
        return True
    if isinstance(ids_arg, ast.Name):
        lowered = ids_arg.id.lower()
        if any(tok in lowered for tok in ("chunk", "batch", "slice", "page", "group", "ids")):
            return False
        iter_expr = getattr(loop_node, "iter", None)
        if isinstance(iter_expr, ast.Call):
            fn_text = ast.unparse(iter_expr.func).lower()
            if any(tok in fn_text for tok in ("chunk", "batch")):
                return False
        target = getattr(loop_node, "target", None)
        if isinstance(target, ast.Name) and target.id == ids_arg.id:
            return True
    return False


def _check_loop_body_for_single_rpcs(loop_node: ast.AST, path_label: str, findings: list[Finding]) -> None:
    body = getattr(loop_node, "body", [])
    for stmt in body:
        for child in ast.walk(stmt):
            if not (isinstance(child, ast.Await) and isinstance(child.value, ast.Call)):
                continue
            call = child.value
            attr = _call_attr_name(call)
            if attr == "unpin_message":
                findings.append(
                    Finding(
                        path=path_label,
                        line=call.lineno,
                        rule="loop_single_rpc",
                        severity="ERROR",
                        message="Looping unpin_message sends N write RPCs; use messages.unpinAllMessages or pace >= 5.5s per peer.",
                    )
                )
            elif attr == "get_entity":
                findings.append(
                    Finding(
                        path=path_label,
                        line=call.lineno,
                        rule="loop_single_rpc",
                        severity="ERROR",
                        message="Looping get_entity triggers network lookups (~200/day ResolveUsername cliff); prefer cached get_input_entity.",
                    )
                )
            elif attr == "delete_messages" and len(call.args) >= 2:
                if _is_scalar_delete_arg(call.args[1], loop_node):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=call.lineno,
                            rule="loop_single_rpc",
                            severity="ERROR",
                            message="Looping single-ID delete_messages wastes 100x RPC quota; pass chunks of up to 100 message IDs.",
                        )
                    )


def check_source(source: str, *, path_label: str = "<string>") -> list[Finding]:
    tree = ast.parse(source, filename=path_label)
    findings: list[Finding] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Try) and _subtree_has_awaited_rpc(node.body):
            caught_flood_before_broad = False
            for handler in node.handlers:
                names = _handler_names(handler)
                if names & FLOOD_EXC_NAMES:
                    caught_flood_before_broad = True
                if (names & BROAD_EXC_NAMES) and not caught_flood_before_broad and not _handler_reraises(handler):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=handler.lineno,
                            rule="swallowed_flood_wait",
                            severity="ERROR",
                            message="Broad except swallows FloodWaitError around awaited client RPCs, escalating server bans.",
                        )
                    )

        if isinstance(node, ast.Call):
            if _is_gather_call(node) and _gather_contains_rpc(node):
                findings.append(
                    Finding(
                        path=path_label,
                        line=node.lineno,
                        rule="gather_on_client",
                        severity="ERROR",
                        message="asyncio.gather on MTProto client RPCs bypasses FloodWait state and bursts over active limits.",
                    )
                )
            attr = _call_attr_name(node)
            if attr == "start" and isinstance(node.func, ast.Attribute) and _looks_like_client_expr(node.func.value):
                findings.append(
                    Finding(
                        path=path_label,
                        line=node.lineno,
                        rule="interactive_client_start",
                        severity="ERROR",
                        message="client.start() prompts interactively on missing auth; use client.connect() + get_me() inside a session lock.",
                    )
                )
            if any(kw.arg == "flood_sleep_threshold" for kw in node.keywords):
                if (isinstance(node.func, ast.Name) and _looks_like_client_expr(node.func)) or (
                    isinstance(node.func, ast.Attribute) and node.func.attr == "__call__"
                ):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=node.lineno,
                            rule="ignored_per_call_threshold",
                            severity="ERROR",
                            message="Telethon v1 UserMethods.__call__ ignores per-call flood_sleep_threshold; set client.flood_sleep_threshold instead.",
                        )
                    )

        if isinstance(node, (ast.For, ast.AsyncFor)):
            _check_loop_body_for_single_rpcs(node, path_label, findings)

    findings.sort(key=lambda item: (item.path, item.line, item.rule))
    return findings


def check_paths(paths: list[Path]) -> list[Finding]:
    all_findings: list[Finding] = []
    for path in paths:
        src = path.read_text(encoding="utf-8")
        all_findings.extend(check_source(src, path_label=str(path)))
    return all_findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static AST safety linter for MTProto / Telethon scripts.")
    parser.add_argument("paths", nargs="+", type=Path, help="Python scripts to inspect")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON array of findings")
    args = parser.parse_args(argv)

    findings = check_paths(args.paths)
    if args.as_json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}: [{f.severity}] {f.rule}: {f.message}")
    return 1 if any(f.severity == "ERROR" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
