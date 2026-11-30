#!/usr/bin/env python3
"""Graphs tab feed (Ümit #19226/#19796, compactor #19800): per model, the share of questions right on the thesis-chart
benchmark's main set (6,408 questions, 2,945 charts) and hard set (515 questions, 428 charts), from compactor's
evals/<model>.judged.jsonl (one line per answered question, right true/false) and .meta.json (settings). An unanswered
question (cut off, no reply) counts as wrong, as compactor's score files do. A run without a judged file is left out.

Usage: build_graphs.py EVALS_DIR OUT.json"""
import json
import sys
from pathlib import Path

SETS = {"main": ("", 6408), "hard": ("release-hard-v2/", 515)}
# display name and setting per run file stem (compactor's meta notes)
NAMES = {"claude-opus-5.5": ("Claude Opus 5.5", "high", "subscription (Claude), no tools"),
         "gpt-6.2-astra": ("GPT-6.2 Astra", "high", "subscription (ChatGPT), no tools"),
         "gemini-4-neon-high": ("Gemini 4 Neon", "high", "subscription (Google AI Ultra bridge), tools denied"),
         "gemini-4-hydrogen-high": ("Gemini 4 Hydrogen", "high", "subscription (Google AI Ultra bridge), tools denied"),
         "gemma-4-31b-think": ("Gemma 4 31B", "thinking on", "our GPU, vLLM"),
         "inkling-2-mini": ("Inkling 2 Mini", "thinking on (no off mode)", "our GPU, vLLM"),
         "qwen3.5-4b-think": ("Qwen3.5-4B", "thinking on", "our GPU, vLLM"),
         "qwen3.8-27b-think": ("Qwen3.8-27B", "thinking on", "our GPU, vLLM")}
# where a model helped make the answer keys (compactor #18644, #19791)
CAVEATS = {("main", "qwen3.8-27b-think"): "Its own answers confirmed 3,443 of the 6,408 keys, so its score here is flattering.",
           ("hard", "gpt-6.2-astra"): "One of the three judges whose majority keyed the hard set, so its score here is flattering.",
           ("hard", "claude-opus-5.5"): "One of the three judges whose majority keyed the hard set, so its score here is flattering.",
           ("hard", "gemini-4-neon-high"): "225 of the hard set's keys are its own answers, so its score here is flattering.",
           ("hard", "gemini-4-hydrogen-high"): "The hard set holds questions it failed, so its score here is harsh."}


def main() -> int:
    evals, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    rows = []
    for set_name, (sub, total) in SETS.items():
        for judged in sorted((evals / sub).glob("*.judged.jsonl")):
            stem = judged.name.removesuffix(".judged.jsonl")
            if stem not in NAMES:
                raise SystemExit(f"no display name for {stem}")
            answers = [json.loads(line) for line in judged.read_text().splitlines() if line.strip()]
            score = json.loads((evals / sub / f"{stem}.score.json").read_text())
            meta = json.loads((evals / sub / f"{stem}.meta.json").read_text())
            name, mode, route = NAMES[stem]
            right = sum(1 for a in answers if a["right"])
            rows.append({"set": set_name, "run": stem, "model": name, "setting": mode, "route": route,
                         "right": right, "answered": len(answers), "total": total, "share": right / total,
                         "cut_off": score.get("cut_off", 0), "latency_median_s": score.get("latency_median_s"),
                         "answer_type": score.get("answer_type"), "note": meta.get("note"),
                         "params": meta.get("params"), "caveat": CAVEATS.get((set_name, stem))})
    feed = {"bench": "Graphs", "source": str(evals), "sets": {k: v[1] for k, v in SETS.items()},
            "keys_checked_by_a_person": False, "rows": rows}
    out_path.write_text(json.dumps(feed, indent=1, ensure_ascii=False) + "\n")
    for r in rows:
        print(r["set"], r["model"], f"{r['right']}/{r['total']}", f"{100 * r['share']:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
