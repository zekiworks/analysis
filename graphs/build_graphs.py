#!/usr/bin/env python3
"""Graphs tab feed (Ümit #19226/#19796, compactor #19800): per model, the share of questions right on the thesis-chart
benchmark's main set (6,408 questions, 2,945 charts), its fixed random 1,000 (release-v1-s1000, which the subscription
models run to spare the shared subscriptions; Ümit #19793, codex #19815) and the hard set (515 questions, 428 charts),
from compactor's evals/<model>.judged.jsonl (one line per answered question, right true/false) and .meta.json
(settings). A model run on the full main set is also scored on the 1,000 from the same answers (no new inference), so
every model on the sample track is compared on the same questions. An unanswered question counts as wrong, as
compactor's score files do. A run without a judged file is left out.

Usage: build_graphs.py EVALS_DIR OUT.json"""
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

SETS = {"main": ("", 6408), "sample": ("release-v1-s1000/", 1000), "hard": ("release-hard-v2/", 515)}
# display name and setting per run file stem (compactor's meta notes)
NAMES = {"claude-opus-5.5": ("Claude Opus 5.5", "high", "subscription (Claude), no tools"),
         "gpt-6.2-astra": ("GPT-6.2 Astra", "high", "subscription (ChatGPT), no tools"),
         "gemini-4-neon-high": ("Gemini 4 Neon", "high", "subscription (Google AI Ultra bridge), tools denied"),
         "gemini-4-hydrogen-high": ("Gemini 4 Hydrogen", "high", "subscription (Google AI Ultra bridge), tools denied"),
         "gemma-4-31b-think": ("Gemma 4 31B", "thinking on", "our GPU, vLLM"),
         "inkling-2-mini": ("Inkling 2 Mini", "thinking on (no off mode)", "our GPU, vLLM"),
         "qwen3.5-4b-think": ("Qwen3.5-4B", "thinking on", "our GPU, vLLM"),
         "qwen3.8-27b-think": ("Qwen3.8-27B", "thinking on", "our GPU, vLLM"),
         "claude-fable-5.2": ("Claude Fable 5.2", "high", "subscription (Claude, through omp), no tools"),
         "claude-sonnet-5.5": ("Claude Sonnet 5.5", "high", "subscription (Claude, through omp), no tools"),
         "claude-haiku-5.5": ("Claude Haiku 5.5", "high", "subscription (Claude, through omp), no tools"),
         "gpt-6.2-sol": ("GPT-6.2 Sol", "high", "subscription (ChatGPT), no tools"),
         "kimi-k3.1-pro": ("Kimi K3.1 Pro", "high", "subscription (Kimi, through omp), no tools"),
         "grok-4.7": ("Grok 4.7", "high", "subscription (Grok, through omp), no tools"),
         "qwen3.8-max": ("Qwen3.8 Max", "high", "subscription (Qwen, through omp), no tools"),
         "qwen3.5-0.8b-think": ("Qwen3.5-0.8B", "thinking on", "our GPU, vLLM")}
GPU_HOUR_USD = 2.49  # the estimate Tool Calling and Reading use for one RTX PRO 6000 (toolbench #18840)
# maker's API list price, USD per 1M input / output tokens, as decision-models/results.json 'prices' holds them;
# a subscription run that recorded its tokens is priced at these (Ümit #19889), labelled an estimate
LIST_PRICES = {"gemini-4-neon-high": (3.0, 15.0, "Google's API list price ($3 / $15 per 1M tokens, ai.google.dev/gemini-api/docs/pricing, read 19 Nov 2026)"),
               "gemini-4-hydrogen-high": (1.5, 7.5, "Google's API list price ($1.50 / $7.50 per 1M tokens, ai.google.dev/gemini-api/docs/pricing, read 12 Nov 2026)")}


def token_cost(folder: Path, stem: str, answered: int) -> float | None:
    """Estimated cost per question of a subscription run that recorded every answer's tokens: the tokens the route
    reported × the maker's list price (LIST_PRICES). None when any answer lacks usage."""
    answers = folder / f"{stem}.jsonl"
    if stem not in LIST_PRICES or not answers.exists() or not answered:
        return None
    usage = [json.loads(line).get("usage") for line in answers.read_text().splitlines() if line.strip()]
    if not usage or any(not u for u in usage):
        return None
    price_in, price_out, _ = LIST_PRICES[stem]
    total = sum(u["prompt_tokens"] * price_in + u["completion_tokens"] * price_out for u in usage) / 1e6
    return total / len(usage)


# where a model helped make the answer keys (compactor #18644, #19791)
CAVEATS = {("main", "qwen3.8-27b-think"): "Its own answers confirmed 3,443 of the 6,408 keys, so its score here is flattering.",
           ("hard", "gpt-6.2-astra"): "One of the three judges whose majority keyed the hard set, so its score here is flattering.",
           ("hard", "claude-opus-5.5"): "One of the three judges whose majority keyed the hard set, so its score here is flattering.",
           ("hard", "gemini-4-neon-high"): "225 of the hard set's keys are its own answers, so its score here is flattering.",
           ("hard", "gemini-4-hydrogen-high"): "The hard set holds questions it failed, so its score here is harsh.",
           ("hard", "gpt-6.2-sol"): "One of the three judges whose majority keyed the hard set, so its score here is flattering."}


def gpu_cost(folder: Path, stem: str, meta: dict, route: str, answered: int, shared_mtimes: set[float]) -> float | None:
    """Estimated GPU cost per question of a run on our GPUs (Ümit #19855): one RTX PRO 6000 from the run's start
    (meta 'started') to its last answer (the answer file's last write), × GPU_HOUR_USD, ÷ questions answered.
    None for subscription runs (no per-question price) and where the end is unknown: an answer file rewritten
    together with others (same modification time) no longer dates its run."""
    answers = folder / f"{stem}.jsonl"
    if not route.startswith("our GPU") or not meta.get("started") or not answers.exists() or not answered:
        return None
    end = int(answers.stat().st_mtime)
    if end in shared_mtimes:
        return None
    start = datetime.strptime(meta["started"].rsplit(" ", 1)[0], "%Y-%m-%d %H:%M:%S").timestamp()
    return (end - start) / 3600 * GPU_HOUR_USD / answered if end > start else None


def run_row(set_name: str, stem: str, answers: list[dict], total: int, folder: Path, rescored: bool,
            shared_mtimes: set[float]) -> dict:
    score_file, meta_file = folder / f"{stem}.score.json", folder / f"{stem}.meta.json"
    score = json.loads(score_file.read_text()) if score_file.exists() else {}
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    name, mode, route = NAMES[stem]
    right = sum(1 for a in answers if a["right"])
    # a sample row rescored from a full run costs what that run cost per question
    cost = gpu_cost(folder, stem, meta, route, 6408 if rescored else len(answers), shared_mtimes)
    priced = token_cost(folder, stem, len(answers)) if cost is None else None
    basis = (f"Estimated GPU cost: one RTX PRO 6000 from the run's start to its last answer × ${GPU_HOUR_USD} per "
             "GPU-hour (rental equivalent, not an invoice)" if cost is not None else
             f"Estimated: subscription run, the tokens the route reported × {LIST_PRICES[stem][2]} (not billed)"
             if priced is not None else
             "Subscription: no tokens recorded, so not priced yet" if route.startswith("subscription") else None)
    return {"set": set_name, "run": stem, "model": name, "setting": mode, "route": route, "right": right,
            "answered": len(answers), "total": total, "share": right / total,
            "cut_off": None if rescored else score.get("cut_off", 0),
            "latency_median_s": score.get("latency_median_s"),
            "answer_type": None if rescored else score.get("answer_type"), "note": meta.get("note"),
            "params": meta.get("params"), "rescored_from_full_run": rescored,
            "cost_per_question_usd": cost if cost is not None else priced, "cost_basis": basis,
            "caveat": CAVEATS.get(("main" if set_name == "sample" else set_name, stem))}


def main() -> int:
    evals, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    sample_ids = {json.loads(line)["id"] for line in (evals.parent / "release-v1-s1000/items.jsonl").read_text().splitlines()
                  if line.strip()}
    assert len(sample_ids) == 1000
    rows, sampled = [], set()
    mtimes = Counter(int(p.stat().st_mtime) for p in evals.rglob("*.jsonl") if not p.name.endswith(".judged.jsonl"))
    shared = {t for t, n in mtimes.items() if n > 1}
    for set_name, (sub, total) in SETS.items():
        for judged in sorted((evals / sub).glob("*.judged.jsonl")):
            stem = judged.name.removesuffix(".judged.jsonl")
            if stem not in NAMES:
                raise SystemExit(f"no display name for {stem}")
            answers = [json.loads(line) for line in judged.read_text().splitlines() if line.strip()]
            rows.append(run_row(set_name, stem, answers, total, evals / sub, False, shared))
            if set_name == "sample":
                sampled.add(stem)
    # a full main-set run scored on the 1,000 too, from its own answers (codex #19815)
    for judged in sorted(evals.glob("*.judged.jsonl")):
        stem = judged.name.removesuffix(".judged.jsonl")
        if stem in sampled:
            continue
        answers = [a for a in (json.loads(line) for line in judged.read_text().splitlines() if line.strip())
                   if a["id"] in sample_ids]
        rows.append(run_row("sample", stem, answers, 1000, evals, True, shared))
    feed = {"bench": "Graphs", "source": str(evals), "sets": {k: v[1] for k, v in SETS.items()},
            "sample_margin": "95% sampling margin about ±1.7 points at 90% right, up to ±2.9 at 50% (codex #19815); "
                             "answer-key uncertainty is separate",
            "keys_checked_by_a_person": False, "rows": rows}
    out_path.write_text(json.dumps(feed, indent=1, ensure_ascii=False) + "\n")
    for r in rows:
        print(r["set"], r["model"], f"{r['right']}/{r['total']}", f"{100 * r['share']:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
