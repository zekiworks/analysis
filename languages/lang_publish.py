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
          "smollm3-3b": ("SmolLM3-3B", "vLLM on our GPU (RTX PRO 6000), BF16")}
# Held: Kimi K3.1 Pro, Qwen4 Max and Grok 4.7 ran through the omp relay, which added omp's own harness context to every
# request (compactor #22276, logic #22280); their runs stay in results.sqlite, unpublished until rerun on a clean route.
NO_SWITCH = {"lfm2.5-24b-a2b", "lfm2.5-24b-a2b-tools"}  # always thinks, no off switch
# All models (Ümit #22646). Hosted decision models through their makers' APIs, one question per request, priced at
# list price; by (model, provider): display name, route.
DECISION_APIS = {("d1.3-ultra", "liquid"): ("Liquid d1.3-ultra", "Liquid's Decisions API"),
                 ("d1.2-ultra", "liquid"): ("Liquid d1.2-ultra", "Liquid's Decisions API"),
                 ("d1.2", "liquid"): ("Liquid d1.2", "Liquid's Decisions API"),
                 ("subq-snap-1.2", "subq"): ("SubQ Snap 1.2", "SubQ's API"),
                 ("microsoft/microsoft-decision-1.1", "openrouter"): ("Microsoft-Decision-1.1", "OpenRouter (Azure)"),
                 ("jev-1.14.0", "jev"): ("Jev 1.14", "TypeSafe's API"),
                 ("gemini-decision-1", "gemini-decisions"): ("Gemini Decision 1", "Google's Decisions API"),
                 ("celeris-1.1-decision", "celeris"): ("Celeris-1.1 Decision", "Celeris's API"),
                 ("gpt-6-luna", "openai-decisions"): ("GPT-6 Luna", "OpenAI's Decisions API"),
                 ("drex-max-v1.2", "nace"): ("Drex Max v1.2", "Nace.AI's API (every reply names drex-max-v1.2)")}
# The frontier chat models through toolbench's direct subscription adapter (our prompt only, no CLI or agent context;
# logic #22294), runner provider 'copilot' at that adapter's address; reasoning high; nothing billed.
DIRECT = {"anthropic/claude-opus-5-5": "Claude Opus 5.5", "openai-codex/gpt-6.2-sol": "GPT-6.2 Sol",
          "openai-codex/gpt-6.2-astra": "GPT-6.2 Astra", "alibaba-token-plan/qwen4-max": "Qwen4 Max",
          "kimi-code/k3.1-pro": "Kimi K3.1 Pro",
          # the Chinese models on the Alibaba token plan (Ümit #23242), same direct adapter
          "alibaba-token-plan/deepseek-v4.1-flash-1017": "DeepSeek-V4.1-Flash", "alibaba-token-plan/glm-5.3": "GLM-5.3"}
DIRECT_PORTS = (":18996/", ":18997/", ":19007/")
# Decision models on our GPU, one load at a time on logic's queue (logic #22753), each through its maker's own server;
# by model id as the runner asks it: display name. Cost: GPU time at $2.49 per GPU-hour.
LOCAL_DECISION = {"glide-v1.2": "GLiDE v1.2", "baselabs/bison-1": "Bison 31B",
                  "pplx-decider-v1.3": "Perplexity Decider 27B v1.3", "baselabs/elephant-1": "Elephant 9B",
                  "drex-v2.0": "Drex 2.0", "clef": "Clef", "Chinese-Decision-Pointer-4B": "Chinese Decision Pointer 4B",
                  "pplx-decider-flash-v1.3": "Perplexity Decider Flash v1.3", "clef-omni": "Clef-Omni",
                  "Verdin-4B-v1.1": "Verdin-4B-v1.1", "glide-2b": "GLiDE 2B"}
# loads logic put on a DGX Spark instead of GPU 2 (Ümit #22953 'urgent'; logic #22969/#22973)
ON_SPARK = {"glide-2b"}


def setup_of(model: str, provider: str, url: str | None) -> tuple[str, str, str, str | None] | None:
    """(display name, route, kind, fixed tag or None) of a run's setup, or None for a run this file does not publish."""
    if (model, provider) in DECISION_APIS:
        name, route = DECISION_APIS[(model, provider)]
        return name, route, "decision", "API · decision"
    if provider == "copilot" and model in DIRECT and any(port in (url or "") for port in DIRECT_PORTS):
        return DIRECT[model], "the subscription through toolbench's direct adapter (our prompt only)", "chat", "high · chat · direct"
    if model in MODELS:
        name, route = MODELS[model]
        return name, route, "chat", None
    if model in LOCAL_DECISION and provider not in ("vllm", "vllm-plain", "copilot"):
        machine = "a DGX Spark" if model in ON_SPARK else "RTX PRO 6000"
        return LOCAL_DECISION[model], f"our GPU (logic's load, {machine}), the maker's own server", "decision", "our GPU · decision"
    return None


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
            for run_id, model, provider, params, batch, created, url in db.execute(
                    "SELECT id, model, provider, request_params, batch_size, created_at, ollama_url FROM runs WHERE dataset = ? ORDER BY id",
                    (str(H / f"{source}.sqlite"),)):
                if setup_of(model, provider, url) is None:
                    continue
                answers = [(e, p, c) for q, e, p, c in db.execute(
                    "SELECT question_id, expected_answer, predicted_answer, correct FROM answers WHERE run_id = ?", (run_id,))
                    if ids.get(q) in keep]
                if len(answers) != sizes[bank]:
                    continue  # a smoke test, a run still going, or one that missed questions of the checked set
                add(setups, key, run_id, model, provider, params, batch, created, answers, db, url)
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
        created: str, answers: list[tuple], db: sqlite3.Connection, url: str | None = None) -> None:
    """One complete run as its setup's entry for the set (the latest complete run of the setup wins)."""
    name, route, kind, fixed = setup_of(model, provider, url)
    tag = fixed or setting(model, provider, json.loads(params or "{}"), batch or 1)
    setup = setups.setdefault((name, tag), {"name": name, "tag": tag, "kind": kind, "model": model,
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
