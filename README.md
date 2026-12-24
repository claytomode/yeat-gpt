# YeatGPT

**Content warning:** explicit language. This is a character simulation of Yeat, not the real artist.

You open a chat and it should talk like him: funny, chopped, barely stuck together. Personal research project.

Talking like him and quoting lyrics are different jobs:

- Chat turns use that broken spoken cadence and still answer the question
- Real bars come from the catalog when you ask for them
- It never drops the persona, even if you ask it to talk normal or answer straight
- General instruct rows keep the model from collapsing into persona-only sludge

## Free end-to-end path

This is the no-spend path. Use a **Colab T4**. Do not pick a paid GPU.

1. Open [`notebooks/train_colab.ipynb`](notebooks/train_colab.ipynb)
2. Runtime -> Change runtime type -> **T4 GPU**
3. Run all cells

The notebook clones the repo, builds the mixed SFT set, trains **Qwen3-4B-Instruct-2507** with QLoRA, prints sample replies, scores the eval pack, and downloads the adapter zip.

If a sample cell fails after training, re-run the first clone cell, skip train if the adapter folder is already there, then re-run samples and eval. Do not switch to a paid GPU.

A 16GB+ GPU can still train **Qwen2.5-7B-Instruct** with `configs/train_7b.yaml`. That is optional and not required for a first result.

## Corpus scope

Lyrics come from **LRCLIB plain text** (no Genius token). Scope is intentional and narrow:

- **Official:** Up 2 Me, 2 Alivë (+ Geëk Pack solo cuts), Lyfë, AftërLyfe, 2093, Lyfestyle, Dangerous Summer (if LRCLIB has it)
- **Leaks:** only a few real, popular early cuts (for example Sorry Bout That) — not a dump of every unreleased file
- **Dropped:** remixes, live/paused/sped-up cuts, guest features, anything newer than Dangerous Summer

After `clean`, see `data/processed/scope.json` and `data/processed/dictionary.json` for the exact song list, slang dictionary, and spelling rules.

**Spelling rule (verified):** mark `e` as `ë` on content words (`alivë`, `monëy`). Other vowels (`ä`/`ö`/`ü`/`ï`) appear in branding sometimes but are rarer — prefer `ë` in chat. Never stylize function words (`the`, `I`, `you`). At most two stylized words per reply. Umlauts should show up sometimes, not on every line.

## Local pipeline

```powershell
uv sync
uv sync --extra general
uv run yeat-gpt prepare
```

`prepare` runs scrape, clean, fetch-general, build, and check. You can still run those steps one at a time.

`scrape` defaults to LRCLIB. Genius remains available as `uv run yeat-gpt scrape --source genius` if you set `GENIUS_CLIENT_ACCESS_TOKEN` in `.env`, but it is not required.

SFT mix target: about **60%** Yeat chat voice, about **15%** of the yeat side as real bars when asked, about **40%** UltraChat general English. `check` refuses a yeat-only mix, a bar-heavy mix, and a canned template set. `build` will not write `sft.jsonl` until general instruct data is present.

Do not commit raw lyrics, `data/processed/sft.jsonl`, or `.env` — those paths are gitignored.

## Chat / eval

After training, either:

- Chat on the Colab GPU: `uv run yeat-gpt chat --adapter artifacts/yeat-gpt-lora`
- Or export GGUF later and use Ollama: `uv run yeat-gpt chat --ollama yeat-gpt`
- Local chat app: `uv run yeat-gpt serve --adapter artifacts/yeat-gpt-lora` then open `http://127.0.0.1:8765`

This is a character simulation, not an official or licensed Yeat release. The model chooses its own tools: lyric search, user memory, and web search. The host only runs a tool after the model asks for it. Google Custom Search is used when `GOOGLE_API_KEY` and `GOOGLE_CSE_ID` are set. Otherwise search uses DuckDuckGo. Memory lives in `data/memory/user.json` and is not committed. Tool choice needs an adapter trained on the tool rows. Rebuild with `uv run yeat-gpt build` and train again after pulling this change.

Before you trust it:

```powershell
uv run yeat-gpt eval --adapter artifacts/yeat-gpt-lora --score
```

That applies hard gates: stay in the chopped Yeat voice, keep umlauts occasional, bars only when asked, never drop into assistant voice, and stay stable across a real 10-turn script. Mix ratios are a separate gate: `uv run yeat-gpt check`.

Optional paid rewrite pass: see `prompts/rewrite.txt`, then `uv run yeat-gpt rewrite` or `uv run yeat-gpt import-rewrites PATH`, then `build` again. The default build already writes local chat rewrites, so a paid API is not required.

The frozen GPT-2 notebook is in [`v1/yeat_gpt.ipynb`](v1/yeat_gpt.ipynb).
