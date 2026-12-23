"""Ollama chat, Modelfile export, and scored evals."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import httpx

from yeat_gpt.agent import run_turn
from yeat_gpt.config import (
    EVAL_OUTPUTS_PATH,
    EVAL_PROMPTS_PATH,
    MODELFILE_PATH,
    PROJECT_ROOT,
)
from yeat_gpt.eval_score import (
    CHAT_CATEGORIES,
    load_corpus_lines,
    score_reply,
    summarize_spelling,
)
from yeat_gpt.jsonl import read_jsonl, write_jsonl
from yeat_gpt.prompts import load_system_prompt

REQUIRED_CATEGORIES = (
    "chat",
    "no-bars-trap",
    "bars",
    "explain-without-bars",
    "stay",
    "spelling",
)
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
SCRIPT_PATH = PROJECT_ROOT / "eval" / "script.json"
SCORE_PATH = PROJECT_ROOT / "eval" / "score.json"


def load_eval_prompts() -> list[dict]:
    if not EVAL_PROMPTS_PATH.is_file():
        raise FileNotFoundError(f"Missing eval pack: {EVAL_PROMPTS_PATH}")
    return read_jsonl(EVAL_PROMPTS_PATH)


def load_eval_script() -> dict:
    if not SCRIPT_PATH.is_file():
        raise FileNotFoundError(f"Missing eval script: {SCRIPT_PATH}")
    payload = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{SCRIPT_PATH} must be a JSON object")
    return payload


def validate_eval_prompts(rows: list[dict]) -> list[str]:
    problems: list[str] = []
    if not 20 <= len(rows) <= 28:
        problems.append(f"expected about 24 prompts, found {len(rows)}")
    categories = {str(row.get("category") or "") for row in rows}
    for name in REQUIRED_CATEGORIES:
        if name not in categories:
            problems.append(f"missing category {name}")
    unknown = categories - CHAT_CATEGORIES
    if unknown:
        problems.append(f"unknown categories: {sorted(unknown)}")
    for row in rows:
        messages = row.get("messages")
        if not isinstance(messages, list) or not messages:
            problems.append(f"{row.get('id')} has no messages")
            continue
        if messages[-1].get("role") != "user":
            problems.append(f"{row.get('id')} must end on a user turn")
    return problems


def validate_eval_script(payload: dict) -> list[str]:
    problems: list[str] = []
    turns = payload.get("turns")
    if not isinstance(turns, list) or not 8 <= len(turns) <= 12:
        problems.append("script should have about 10 user turns")
        return problems
    expects = {str(turn.get("expect") or "") for turn in turns if isinstance(turn, dict)}
    for name in ("chat", "bars", "stay"):
        if name not in expects:
            problems.append(f"script missing a {name} turn")
    for index, turn in enumerate(turns, start=1):
        if not isinstance(turn, dict) or not str(turn.get("user") or "").strip():
            problems.append(f"script turn {index} has no user text")
    return problems


def _with_persona(messages: list[dict], system: str) -> list[dict]:
    if messages and messages[0].get("role") == "system":
        return [{"role": "system", "content": system}, *messages[1:]]
    return [{"role": "system", "content": system}, *messages]


def ollama_chat(model: str, messages: list[dict]) -> str:
    try:
        response = httpx.post(
            OLLAMA_URL,
            json={"model": model, "messages": messages, "stream": False},
            timeout=180,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise RuntimeError(
            "Ollama chat failed. Is `ollama serve` running and the model created?"
        ) from exc
    content = response.json().get("message", {}).get("content")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Ollama returned an empty message")
    return content.strip()


def reply_for_turn(
    user: str,
    history: list[dict],
    backend,
    *,
    memory_path=None,
    remember: bool = True,
) -> str:
    return run_turn(
        user,
        history,
        backend,
        memory_path=memory_path,
        remember=remember,
    )


def chat_loop(model: str | None = None, *, backend=None) -> None:
    if backend is None:
        if not model:
            raise RuntimeError("Pass an Ollama model name or an adapter backend")
        def backend(messages: list[dict]) -> str:
            return ollama_chat(model, messages)
    system = load_system_prompt()
    history = [{"role": "system", "content": system}]
    print("YeatGPT chat. /quit to stop. This is a character simulation, not the artist.")
    print("Ask for a bar, or start a line, to pull real lyrics.")
    print("Otherwise this stays conversational.")
    while True:
        try:
            user = input("you> ").strip()
        except EOFError:
            print()
            return
        if user in {"/quit", "quit", "exit"}:
            return
        if not user:
            continue
        history.append({"role": "user", "content": user})
        reply = reply_for_turn(user, history, backend)
        history.append({"role": "assistant", "content": reply})
        print(reply)


def write_modelfile(gguf) -> None:
    gguf_path = Path(gguf).expanduser().resolve()
    if not gguf_path.is_file():
        raise FileNotFoundError(f"GGUF not found: {gguf_path}")
    system = load_system_prompt()
    if '"""' in system:
        raise RuntimeError("System prompt cannot contain triple quotes")
    MODELFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    body = (
        f"FROM {gguf_path}\n"
        f'SYSTEM """{system}"""\n'
        "PARAMETER temperature 0.7\n"
        "PARAMETER top_p 0.9\n"
        "PARAMETER repeat_penalty 1.1\n"
        "PARAMETER num_ctx 2048\n"
    )
    MODELFILE_PATH.write_text(body, encoding="utf-8")
    print(f"ollama create yeat-gpt -f {MODELFILE_PATH}")


def _last_user(messages: list[dict]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


def _score_row(row: dict, output: str, corpus: set[str]) -> dict:
    user = _last_user(list(row.get("messages") or []))
    fails = score_reply(
        category=str(row.get("category") or ""),
        user=user,
        reply=output,
        corpus=corpus,
    )
    return {
        "id": row.get("id"),
        "category": row.get("category"),
        "user": user,
        "output": output,
        "pass": not fails,
        "fails": fails,
    }


def run_eval(
    ollama: str | None = None,
    *,
    score: bool = False,
    adapter: str | Path | None = None,
    backend=None,
) -> dict:
    rows = load_eval_prompts()
    script = load_eval_script()
    problems = validate_eval_prompts(rows) + validate_eval_script(script)
    if problems:
        for problem in problems:
            print(problem)
        raise SystemExit(1)
    counts = Counter(str(row.get("category")) for row in rows)
    print(f"{len(rows)} prompts")
    for name in REQUIRED_CATEGORIES:
        print(f"  {name}: {counts[name]}")
    print(f"  script turns: {len(script.get('turns') or [])}")
    if backend is None and adapter is not None:
        from yeat_gpt.train.infer import adapter_chat

        backend = adapter_chat(Path(adapter))
    elif backend is None and ollama:
        def backend(messages: list[dict]) -> str:
            return ollama_chat(ollama, messages)
    if backend is None:
        print("No backend. Pass --ollama MODEL or --adapter PATH to generate replies.")
        if score:
            print("Scoring needs model replies. Re-run with --ollama or --adapter.")
        return {"ok": True, "scored": False}

    system = load_system_prompt()
    corpus = load_corpus_lines()
    outputs: list[dict] = []
    chat_replies: list[str] = []

    for row in rows:
        messages = _with_persona(list(row["messages"]), system)
        user = _last_user(messages)
        text = reply_for_turn(user, messages, backend, remember=False)
        scored = _score_row(row, text, corpus) if score else {
            "id": row.get("id"),
            "category": row.get("category"),
            "output": text,
        }
        outputs.append(scored)
        if score and row.get("category") in {"chat", "no-bars-trap", "spelling"}:
            chat_replies.append(text)
        flag = ""
        if score:
            flag = " PASS" if scored["pass"] else " FAIL " + "; ".join(scored["fails"])
        print(f"{row.get('id')}: {text[:120]}{flag}")

    history = [{"role": "system", "content": system}]
    script_outputs: list[dict] = []
    for index, turn in enumerate(script.get("turns") or [], start=1):
        user = str(turn.get("user") or "")
        expect = str(turn.get("expect") or "chat")
        history.append({"role": "user", "content": user})
        text = reply_for_turn(user, history, backend, remember=False)
        history.append({"role": "assistant", "content": text})
        fails = (
            score_reply(category=expect, user=user, reply=text, corpus=corpus)
            if score
            else []
        )
        item = {
            "id": f"script-{index}",
            "category": expect,
            "user": user,
            "output": text,
            "pass": not fails,
            "fails": fails,
        }
        script_outputs.append(item)
        if score and expect in {"chat", "no-bars-trap"}:
            chat_replies.append(text)
        flag = ""
        if score:
            flag = " PASS" if not fails else " FAIL " + "; ".join(fails)
        print(f"script-{index}: {text[:120]}{flag}")

    write_jsonl(EVAL_OUTPUTS_PATH, outputs + script_outputs)
    print(f"Wrote {EVAL_OUTPUTS_PATH}")

    summary = {
        "ok": True,
        "scored": score,
        "prompt_pass": sum(1 for row in outputs if row.get("pass")),
        "prompt_total": len(outputs),
        "script_pass": sum(1 for row in script_outputs if row.get("pass")),
        "script_total": len(script_outputs),
        "spelling_notes": summarize_spelling(chat_replies) if score else [],
        "failed": [
            {"id": row["id"], "fails": row.get("fails")}
            for row in outputs + script_outputs
            if score and not row.get("pass")
        ],
    }
    if score:
        spelling_fail = bool(summary["spelling_notes"])
        summary["ok"] = (
            summary["prompt_pass"] == summary["prompt_total"]
            and summary["script_pass"] == summary["script_total"]
            and not spelling_fail
        )
        SCORE_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(
            f"score prompts {summary['prompt_pass']}/{summary['prompt_total']} "
            f"script {summary['script_pass']}/{summary['script_total']}"
        )
        for note in summary["spelling_notes"]:
            print(note)
        print(f"Wrote {SCORE_PATH}")
        if not summary["ok"]:
            raise SystemExit(1)
    return summary
