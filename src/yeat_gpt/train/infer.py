"""Load a trained adapter and generate chat replies. Unsloth stays optional until called."""

from __future__ import annotations

from pathlib import Path

from yeat_gpt.config import CHAT_MAX_NEW_TOKENS, CHAT_MAX_SEQ, LORA_DIR
from yeat_gpt.eval_score import clean_reply
from yeat_gpt.prompts import load_system_prompt
from yeat_gpt.tools import TOOL_SCHEMAS, parse_tool_calls


def adapter_path(adapter_dir: str | Path | None = None) -> Path:
    if adapter_dir is None:
        return LORA_DIR
    return Path(adapter_dir)


def load_adapter(adapter_dir: str | Path | None = None):
    path = adapter_path(adapter_dir)
    if not path.is_dir():
        raise FileNotFoundError(f"Missing adapter directory: {path}")
    try:
        import unsloth  # noqa: F401
        from unsloth import FastLanguageModel
    except ImportError as exc:
        raise RuntimeError(
            "Adapter chat needs Unsloth on a GPU. Use the Colab notebook or Ollama."
        ) from exc
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=str(path),
        max_seq_length=CHAT_MAX_SEQ,
        load_in_4bit=True,
        dtype=None,
    )
    FastLanguageModel.for_inference(model)
    return model, tokenizer


def latin_share(text: str) -> float:
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return 1.0
    allowed = set("ëüöïäËÜÖÏÄ")
    good = sum(1 for char in letters if char.isascii() or char in allowed)
    return good / len(letters)


def trim_messages(
    messages: list[dict],
    tokenizer,
    budget: int,
    tools: list[dict] | None = None,
) -> list[dict]:
    """Keep the system prompt and the newest turns that fit in the context window."""
    if not messages:
        return messages
    system = messages[0] if messages[0].get("role") == "system" else None
    rest = messages[1:] if system else list(messages)
    kept: list[dict] = []
    template_kwargs = {"tokenize": False, "add_generation_prompt": True}
    if tools:
        template_kwargs["tools"] = tools
    for message in reversed(rest):
        candidate = ([system] if system else []) + [message, *kept]
        try:
            text = tokenizer.apply_chat_template(
                candidate, enable_thinking=False, **template_kwargs
            )
        except TypeError:
            retry_kwargs = dict(template_kwargs)
            retry_kwargs.pop("tools", None)
            text = tokenizer.apply_chat_template(candidate, **retry_kwargs)
        length = len(tokenizer(text, add_special_tokens=False)["input_ids"])
        if length > budget and kept:
            break
        kept.insert(0, message)
    while kept and kept[0].get("role") != "user":
        kept.pop(0)
    return ([system] if system else []) + kept


def generate_reply(
    messages: list[dict],
    *,
    model,
    tokenizer,
    max_new_tokens: int = CHAT_MAX_NEW_TOKENS,
    tools: list[dict] | None = None,
    raw: bool = False,
) -> str:
    template_kwargs = {
        "tokenize": False,
        "add_generation_prompt": True,
    }
    if tools:
        template_kwargs["tools"] = tools
    try:
        prompt = tokenizer.apply_chat_template(
            messages, enable_thinking=False, **template_kwargs
        )
    except TypeError:
        template_kwargs.pop("tools", None)
        prompt = tokenizer.apply_chat_template(messages, **template_kwargs)
    prompt_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    budget = CHAT_MAX_SEQ - max_new_tokens
    if len(prompt_ids) > budget:
        messages = trim_messages(messages, tokenizer, budget, tools=tools)
        try:
            prompt = tokenizer.apply_chat_template(
                messages, enable_thinking=False, **template_kwargs
            )
        except TypeError:
            retry_kwargs = dict(template_kwargs)
            retry_kwargs.pop("tools", None)
            prompt = tokenizer.apply_chat_template(messages, **retry_kwargs)
    inputs = tokenizer(prompt, return_tensors="pt")
    device = getattr(model, "device", None)
    if device is not None:
        inputs = {key: value.to(device) for key, value in inputs.items()}
    generation_config = getattr(model, "generation_config", None)
    if generation_config is not None and hasattr(generation_config, "max_length"):
        generation_config.max_length = None
    reply = _decode(
        model,
        tokenizer,
        inputs,
        max_new_tokens=max_new_tokens,
        temperature=0.85,
        top_p=0.92,
        raw=raw,
    )
    if raw or parse_tool_calls(reply) or latin_share(reply) >= 0.9:
        return reply
    return _decode(
        model,
        tokenizer,
        inputs,
        max_new_tokens=max_new_tokens,
        temperature=0.7,
        top_p=0.9,
        raw=raw,
    )


def _decode(
    model,
    tokenizer,
    inputs,
    *,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
    raw: bool = False,
) -> str:
    output = model.generate(
        **inputs,
        max_new_tokens=max_new_tokens,
        do_sample=True,
        temperature=temperature,
        top_p=top_p,
        repetition_penalty=1.08,
        pad_token_id=tokenizer.eos_token_id,
    )
    text = tokenizer.decode(
        output[0][inputs["input_ids"].shape[-1] :],
        skip_special_tokens=False,
    )
    if raw:
        for token in ("<|im_end|>", "<|endoftext|>"):
            text = text.replace(token, "")
        return text.strip()
    return clean_reply(text)


def adapter_chat(adapter_dir: str | Path | None = None):
    model, tokenizer = load_adapter(adapter_dir)
    system = load_system_prompt()

    def _chat(messages: list[dict]) -> str:
        packed = messages
        if not packed or packed[0].get("role") != "system":
            packed = [{"role": "system", "content": system}, *messages]
        return generate_reply(
            packed, model=model, tokenizer=tokenizer, tools=TOOL_SCHEMAS, raw=True
        )

    return _chat
