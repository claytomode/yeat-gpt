"""Load a trained adapter and generate chat replies. Unsloth stays optional until called."""

from __future__ import annotations

from pathlib import Path

from yeat_gpt.config import LORA_DIR
from yeat_gpt.eval_score import clean_reply
from yeat_gpt.prompts import load_system_prompt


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
        max_seq_length=1024,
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


def generate_reply(
    messages: list[dict],
    *,
    model,
    tokenizer,
    max_new_tokens: int = 180,
) -> str:
    template_kwargs = {
        "tokenize": False,
        "add_generation_prompt": True,
    }
    try:
        prompt = tokenizer.apply_chat_template(
            messages, enable_thinking=False, **template_kwargs
        )
    except TypeError:
        prompt = tokenizer.apply_chat_template(messages, **template_kwargs)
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
    )
    if latin_share(reply) >= 0.9:
        return reply
    return _decode(
        model,
        tokenizer,
        inputs,
        max_new_tokens=max_new_tokens,
        temperature=0.7,
        top_p=0.9,
    )


def _decode(
    model,
    tokenizer,
    inputs,
    *,
    max_new_tokens: int,
    temperature: float,
    top_p: float,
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
    return clean_reply(text)


def adapter_chat(adapter_dir: str | Path | None = None):
    model, tokenizer = load_adapter(adapter_dir)
    system = load_system_prompt()

    def _chat(messages: list[dict]) -> str:
        packed = messages
        if not packed or packed[0].get("role") != "system":
            packed = [{"role": "system", "content": system}, *messages]
        return generate_reply(packed, model=model, tokenizer=tokenizer)

    return _chat
