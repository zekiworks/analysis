#!/usr/bin/env python3
"""The Languages bench's results file (analysis/languages/results.json; Ümit #21225/#21236/#21304): ÖSYM's foreign-
language exam questions (KPSS-YDS, YDS, LYS-5, ÖSS), the official English, French and German booklets, five options,
ÖSYM's own key; and the 'none of the options' versions: a sixth option F, the right option swapped for a wrong one from
another question of the same type in about half of them (F then right), every swapped copy judged blind by GPT-6.2
Astra and Gemini 4 Neon, Claude Opus 5.5 deciding where they disagree, and dropped where an original option still fits
(osym-hard/check-2026-12-02). Aggregates only, as science/results.json: one setup per model, setting and request shape,
its right answers, unreadable replies and timing/cost (science_timing.mc_timing: GPU time at $2.49 an hour, or the
reported tokens at the maker's API list price, nothing billed on a subscription). A run counts only once it has answered
every question of its bank.

Usage: lang_publish.py OUT.json
"""
import datetime
import json
import sqlite3
import sys
from pathlib import Path

H = Path(__file__).resolve().parent
sys.path.insert(0, str(H))
import science_timing  # noqa: E402

BANKS = {"english": ("osym-english", "English", 5), "french": ("osym-french", "French", 5),
         "german": ("osym-german", "German", 5),
         "english_broken": ("osym-english-none-v2", "English: spot the broken questions", 6),
         "french_broken": ("osym-french-none-v2", "French: spot the broken questions", 6),
         "german_broken": ("osym-german-none-v2", "German: spot the broken questions", 6)}
# runs on the unchecked 'none' bank count on the checked one by the questions they share: every kept copy is the same
# question with the same options in both, so a run's answers to those are its answers on the checked set (English: its
# none set ran on 22 Nov, before the check; jack #21243)
EARLIER = {"english_broken": "osym-english-none"}


def bank_ids(bank: str) -> dict[int, str]:
    return dict(sqlite3.connect(H / f"{bank}.sqlite").execute("SELECT question_id, question_number FROM questions"))
# model id -> display name, kind, maker-like look and how the route reaches it
MODELS = {"claude-opus-5-5": ("Claude Opus 5.5", "the Claude subscription (claude --print)"),
          "gpt-6.2-astra": ("GPT-6.2 Astra", "the ChatGPT subscription (Codex)"),
          "mai-code-2-flash": ("MAI Code 2 Flash", "the GitHub Copilot subscription"),
          "gemini-4-neon": ("Gemini 4 Neon", "Can's Antigravity bridge (Google AI Ultra subscription)"),
          "qwen38-27b-bf16": ("Qwen3.8-27B", "vLLM on our GPU (RTX PRO 6000), BF16"),
          "lfm2.5-24b-a2b": ("LFM2.5-24B-A2B", "vLLM on our GPU (RTX PRO 6000), BF16"),
          "lfm2.5-24b-a2b-tools": ("LFM2.5-24B-A2B", "vLLM on our GPU (RTX PRO 6000), BF16, logic's shared load"),
          "lfm3-1.7b": ("LFM3-1.7B", "vLLM on our GPU (RTX PRO 6000), BF16"),
          "qwen3.5-2b": ("Qwen3.5-2B", "vLLM on our GPU (RTX PRO 6000), BF16"),
          "smollm3-3b": ("SmolLM3-3B", "vLLM on our GPU (RTX PRO 6000), BF16"),
          "kimi-code/k3.1-pro": ("Kimi K3.1 Pro", "the Kimi subscription through omp"),
          "alibaba-token-plan/qwen4-max": ("Qwen4 Max", "Alibaba's token plan through omp"),
          "xai-oauth/grok-4.7": ("Grok 4.7", "the SuperGrok subscription through omp")}
NO_SWITCH = {"lfm2.5-24b-a2b", "lfm2.5-24b-a2b-tools"}  # always thinks, no off switch


def setting(model: str, provider: str, params: dict, batch: int) -> str:
    kwargs = params.get("chat_template_kwargs") or {}
    if model in NO_SWITCH:
        think = "thinking on (no off mode)"
    elif "enable_thinking" in kwargs:
        think = "thinking on" if kwargs["enable_thinking"] else "thinking off"
        if kwargs.get("reasoning_effort"):
            think = kwargs["reasoning_effort"]
    else:
        think = "high"  # the subscription routes: each model's high reasoning setting, as in Science
    return f"{think} · chat" + (f" · {batch} per request" if batch > 1 else "")


def main() -> int:
    db = sqlite3.connect(H / "results.sqlite")
    sizes = {bank: sqlite3.connect(H / f"{bank}.sqlite").execute("SELECT COUNT(*) FROM questions").fetchone()[0]
             for bank, _, _ in BANKS.values() if (H / f"{bank}.sqlite").exists()}
    setups: dict[tuple, dict] = {}
    for key, (bank, title, _) in BANKS.items():
        if bank not in sizes:
            continue
        keep = set(bank_ids(bank).values())
        for source in (bank, EARLIER.get(key)):
            if source is None:
                continue
            ids = bank_ids(source)
            for run_id, model, provider, params, batch, created in db.execute(
                    "SELECT id, model, provider, request_params, batch_size, created_at FROM runs WHERE dataset = ? ORDER BY id",
                    (str(H / f"{source}.sqlite"),)):
                if model not in MODELS:
                    continue
                answers = [(e, p, c) for q, e, p, c in db.execute(
                    "SELECT question_id, expected_answer, predicted_answer, correct FROM answers WHERE run_id = ?", (run_id,))
                    if ids.get(q) in keep]
                if len(answers) != sizes[bank]:
                    continue  # a smoke test, a run still going, or one that missed questions of the checked set
                add(setups, key, run_id, model, provider, params, batch, created, answers, db)
    feed = {"about": ABOUT,
            "updated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "sets": {key: {"title": title, "options": options, "questions": sizes[bank]}
                     for key, (bank, title, options) in BANKS.items() if bank in sizes},
            "setups": sorted(setups.values(), key=lambda s: (s["name"], s["tag"]))}
    Path(sys.argv[1]).write_text(json.dumps(feed, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for s in feed["setups"]:
        print(s["name"], "|", s["tag"], "|", {k: f"{v['right']}/{v['questions']}" for k, v in s["sets"].items()})
    return 0


def add(setups: dict, key: str, run_id: int, model: str, provider: str, params: str | None, batch: int | None,
        created: str, answers: list[tuple], db: sqlite3.Connection) -> None:
    """One complete run as its setup's entry for the set (the latest complete run of the setup wins)."""
    name, route = MODELS[model]
    tag = setting(model, provider, json.loads(params or "{}"), batch or 1)
    setup = setups.setdefault((name, tag), {"name": name, "tag": tag, "kind": "chat", "model": model,
                                            "route": f"{route}; {batch or 1} question{'s' if (batch or 1) > 1 else ''} per request",
                                            "sets": {}})
    item = {"run": run_id, "date": created[:10], "questions": len(answers),
            "right": sum(c for _, _, c in answers), "no_letter": sum(p is None for _, p, _ in answers),
            "per_request": batch or 1}
    if key.endswith("_broken"):
        intact = [a for a in answers if a[0] != "F"]
        broken = [a for a in answers if a[0] == "F"]
        item.update({"intact": len(intact), "intact_right": sum(c for _, _, c in intact),
                     "broken": len(broken), "broken_caught": sum(c for _, _, c in broken),
                     "flawed_on_intact": sum(p == "F" for _, p, _ in intact),
                     "no_letter_intact": sum(p is None for _, p, _ in intact),
                     "no_letter_broken": sum(p is None for _, p, _ in broken)})
    timing = science_timing.mc_timing(db, run_id, model, provider, route)
    if timing:
        item["timing"] = timing
    setup["sets"][key] = item


ABOUT = ("ÖSYM foreign-language exam questions (KPSS-YDS, YDS, LYS-5, ÖSS: the official English, French and German "
         "booklets), five options and ÖSYM's own answer key; the 'spot the broken questions' versions add a sixth option "
         "F, 'None of the options is correct', and in about half the questions the right option is swapped for a wrong one "
         "from another question of the same type, so F is right. Every swapped copy was judged blind by GPT-6.2 Astra and "
         "Gemini 4 Neon, Claude Opus 5.5 deciding where they disagreed; a copy where an original option could still be "
         "right, or whose swapped-in option a judge found right, was dropped. Questions with figures are left out. The "
         "questions are ÖSYM's; this file holds aggregates only.")


if __name__ == "__main__":
    sys.exit(main())
