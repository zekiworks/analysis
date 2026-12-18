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
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

SETS = {"main": ("", 6408), "sample": ("release-v1-s1000/", 1000), "hard": ("release-hard-v2/", 515),
        # 102 questions the chart doesn't answer + the 1,000 sample; 'not shown' allowed, a CONFIDENCE line asked for
        # (Ümit #19983, compactor #19860/#20041)
        "notshown": ("release-notshown-v1/", 1102)}
# public prose (zeki #27489): run notes and cost texts written for us named messages, hosts and agents; the feed says
# what ran and where in public terms. Ordered: the narrow phrases first. Scores, ordering and outcomes never change.
PUBLIC_PROSE = [
    (r"\s*\((?:Ümit|Umit)['’]s OK, #\d+(?:/#\d+)*\)", ""),
    (r"\s*\((?:Ümit|Umit) #\d+(?:/#\d+)*\)", ""),
    (r";\s*compactor #\d+\)", ")"),
    (r"bariton GPU \d \(RTX PRO 6000\)", "one RTX PRO 6000 (ours)"),
    (r"bariton GPU \d", "one RTX PRO 6000 (ours)"),
    (r"\(logic's flags, MTP\)", "(the Logic & Math benchmark's flags, MTP)"),
    (r"\(logic's flags\)", "(the Logic & Math benchmark's flags)"),
    (r"logic's image", "the Logic & Math benchmark's image"),
    (r"message-bus's CUDA build", "our CUDA build"),
    (r"on toolbench's Qwen4-35B-A3B load on", "on a shared Qwen4-35B-A3B load on"),
    (r"shared with toolbench's Tool Calling/Finance, jack's Science/Languages and logic's Logic & Math",
     "shared with our Tool Calling, Finance, Science, Languages and Logic & Math benchmarks"),
    (r"toolbench's load shared with", "a shared load, also used by"),
    (r"\(toolbench's shared vLLM load", "(a shared vLLM load"),
    (r"\bCan['’]s agbench bridge", "the agbench bridge"),  # zeki #27509
    # generic fallbacks, after the specific phrases above
    (r"\blogic's\b", "the Logic & Math benchmark's"),
    (r"\b(?:toolbench|jack|message-bus|compactor)'s\b", "our"),
]
INTERNAL = re.compile(r"#\d{3,6}|/home/|cbasaran|127\.0\.0\.1|192\.168\.|bariton|\bspark\d?\b|"
                      r"\b(?:logic|toolbench|jack|compactor|message-bus|zeki|codex|grading)['’]s\b|Ümit|Umit|"
                      r"\bCan['’]s\b", re.I)
PROSE_FIELDS = ("note", "cost_basis", "caveat", "route", "setting")


def public_prose(text: str) -> str:
    for pattern, repl in PUBLIC_PROSE:
        text = re.sub(pattern, repl, text)
    if INTERNAL.search(text):
        raise SystemExit(f"internal reference left in public text: {text!r}")
    return text


# regression cases: (text written for us, public text); checked on every build
for raw, public in [("Can's agbench bridge (Antigravity agent harness)", "the agbench bridge (Antigravity agent harness)"),
                    ("vLLM, bariton GPU 2 alone", "vLLM, one RTX PRO 6000 (ours) alone"),
                    ("d1.2 on Liquid's API (Ümit's OK, #21318/#21325)", "d1.2 on Liquid's API")]:
    assert public_prose(raw) == public, (raw, public_prose(raw))
for raw in ("written for Can's account", "see zeki's #27509"):
    try:
        public_prose(raw)
    except SystemExit:
        continue
    raise AssertionError(f"internal reference passed the sanitizer: {raw!r}")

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
         "qwen3.8-flash": ("Qwen3.8 Flash", "high", "subscription (Qwen, through omp), no tools"),
         "deepseek-v4.1-flash": ("DeepSeek-V4.1-Flash", "high", "subscription (through omp), no tools"),
         "qwen3.5-0.8b-think": ("Qwen3.5-0.8B", "thinking on", "our GPU, vLLM"),
         "gemma-4-12b-think": ("Gemma 4 12B", "thinking on", "our GPU, vLLM"),
         "qwen3.6-35b-a3b-think": ("Qwen3.6-35B-A3B", "thinking on", "our GPU, vLLM"),
         # compactor's queue (#20048); a run whose file name differs stops the rebuild with 'no display name'
         "qwen3.5-2b-think": ("Qwen3.5-2B", "thinking on", "our GPU, vLLM"),
         "qwen3.5-9b-think": ("Qwen3.5-9B", "thinking on", "our GPU, vLLM"),
         "gemma-4-26b-a4b-think": ("Gemma 4 26B-A4B", "thinking on", "our GPU, vLLM"),
         "gemma-4-e2b-think": ("Gemma 4 E2B", "thinking on", "our GPU, vLLM"),
         "gemma-4-e4b-think": ("Gemma 4 E4B", "thinking on", "our GPU, vLLM"),
         # llama.cpp from Liquid's BF16 GGUF + mmproj: vLLM v0.30.0 can't load LFM3 (compactor #20358)
         "lfm3-vl-2b": ("LFM3-VL-2B", "default", "our GPU, llama.cpp (BF16)"),
         "moondream3.1-9b": ("moondream3.1-9B", "default", "our GPU, vLLM"),
         # phone-scale image readers from Artificial Analysis' mobile ranking (Ümit #20321, compactor #20334)
         "ornith-1.5-9b-think": ("Ornith-1.5-9B", "thinking on", "our GPU, vLLM"),
         "mimo-v2.6-distill-qwen-9b-think": ("MiMo-V2.6-Distill-Qwen-9B", "thinking on", "our GPU, vLLM"),
         "nemotron-3.5-bolt-e4b-think": ("Nemotron 3.5 Bolt E4B (Q4_K_M)", "thinking on", "our GPU, llama.cpp (4-bit)"),
         "nemotron-3.5-bolt-e4b": ("Nemotron 3.5 Bolt E4B (Q4_K_M)", "default", "our GPU, llama.cpp (4-bit)")}
# paid chat runs through OpenRouter at high reasoning, provider as OpenRouter routed it, recorded per reply
# (Ümit #23490/#23495, compactor #23500)
NAMES.update({"kimi-k3-high": ("Kimi K3", "high", "OpenRouter (provider as routed), no tools"),
              "muse-glimmer-30b-high": ("Muse Glimmer 30B", "high", "OpenRouter (provider as routed), no tools"),
              "ling-3.2-air-high": ("Ling-3.2-air", "high", "OpenRouter (provider as routed), no tools"),
              "inkling-2-small-high": ("Inkling 2 Small", "high", "OpenRouter (provider as routed), no tools"),
              "minimax-m4-high": ("MiniMax-M4", "high", "OpenRouter (provider as routed), no tools"),
              "hy4-high": ("Hy4", "high", "OpenRouter (provider as routed), no tools"),
              "mimo-v2.6-pro-high": ("MiMo-V2.6-Pro", "high", "OpenRouter (provider as routed), no tools"),
              "mistral-large-4-high": ("Mistral Large 4", "high", "OpenRouter (provider as routed), no tools")})
# full-weight runs on toolbench's shared vLLM loads (compactor #23701, #25677); the Bolt E4B Q4_K_M rows above stay
NAMES.update({"qwen4-35b-a3b-high": ("Qwen4-35B-A3B", "high", "our GPU (toolbench's shared vLLM load, BF16)"),
              "nemotron-3.5-bolt-e4b-on": ("Nemotron 3.5 Bolt E4B", "thinking on", "our GPU (toolbench's shared vLLM load, BF16)"),
              "nemotron-3.5-bolt-e4b-off": ("Nemotron 3.5 Bolt E4B", "thinking off", "our GPU (toolbench's shared vLLM load, BF16)"),
              # Muse Glimmer's local redo on the roster route, its own row beside the OpenRouter ones (compactor #25688)
              "muse-glimmer-30b-high-local": ("Muse Glimmer 30B", "reasoning strength high (default), card sampling",
                                              "our GPU (toolbench's shared vLLM load, BF16, pinned "
                                              "meta-models/Muse-Glimmer-30B@1297fd7d)")})
# runs that go up only together with their hard set: none of their sets is published until the hard set is scored
HARD_FIRST = ("muse-glimmer-30b-high-local",)
# a '<model>-nothink' run is its '<model>-think' model with thinking off, at the maker's non-thinking settings
# (Ümit #20072/#20074, compactor #20076)
NAMES.update({stem.removesuffix("-think") + "-nothink": (name, "thinking off", route)
              for stem, (name, mode, route) in list(NAMES.items()) if stem.endswith("-think")})
# our own fine-tunes (compactor's Qwen3.5-4B chart student, Can #20663) are experiments, not published models: left out
# of the public tab until Can says otherwise; their scores go to compactor's own report
OWN_EXPERIMENTS = ("-charts-",)
GPU_HOUR_USD = 2.49  # the estimate Tool Calling and Reading use for one RTX PRO 6000 (toolbench #18840)
# maker's API list price, USD per 1M input / output tokens, as decision-models/results.json 'prices' holds them
# (Kimi K3.1 Pro and Claude Haiku 5.5: OpenRouter's price for the maker's own endpoint, the only one on record);
# a subscription run is priced at these on its tokens (Ümit #19873/#19889), labelled an estimate, nothing billed
LIST_PRICES = {"gemini-4-neon-high": (3.0, 15.0, "Google's API list price ($3 / $15 per 1M tokens, read 19 Nov 2026)"),
               "gemini-4-hydrogen-high": (1.5, 7.5, "Google's API list price ($1.50 / $7.50 per 1M tokens, read 12 Nov 2026)"),
               "claude-opus-5.5": (4.0, 20.0, "Anthropic's API list price ($4 / $20 per 1M tokens, read 8 Oct 2026)"),
               "claude-fable-5.2": (8.0, 40.0, "Anthropic's API list price ($8 / $40 per 1M tokens, read 11 Nov 2026)"),
               "claude-sonnet-5.5": (2.0, 10.0, "Anthropic's API list price ($2 / $10 per 1M tokens, read 8 Oct 2026)"),
               "claude-haiku-5.5": (0.1, 0.5, "OpenRouter's price for Anthropic's endpoint ($0.10 / $0.50 per 1M tokens, read 10 Nov 2026)"),
               "gpt-6.2-astra": (8.0, 40.0, "OpenAI's API list price ($8 / $40 per 1M tokens, read 20 Nov 2026)"),
               "gpt-6.2-sol": (2.0, 10.0, "OpenAI's API list price ($2 / $10 per 1M tokens, read 20 Nov 2026)"),
               "kimi-k3.1-pro": (2.0, 10.0, "OpenRouter's price for Moonshot AI's endpoint ($2 / $10 per 1M tokens, read 28 Oct 2026)"),
               "grok-4.7": (2.0, 6.0, "xAI's API list price ($2 / $6 per 1M tokens, read 28 Oct 2026)"),
               "qwen3.8-flash": (0.15, 0.47, "OpenRouter's price for Alibaba's endpoint ($0.15 / $0.47 per 1M tokens, read 11 Nov 2026)"),
               "qwen3.8-max": (2.0, 6.0, "Alibaba Cloud Model Studio's international list price ($2 / $6 per 1M tokens, https://www.alibabacloud.com/help/en/model-studio/model-pricing, read 30 Nov 2026)"),
               "deepseek-v4.1-flash": (0.3, 1.2, "DeepSeek's list price ($0.30 / $1.20 per 1M tokens, read 5 Nov 2026)")}
USAGE_SAMPLE = "release-hard-v2/{stem}-usage50.jsonl"  # compactor #19968: a fixed 50 hard-set questions re-asked with usage
EVALS = Path()  # the evals folder (main sets it)
WINDOWS: dict[tuple[str, str], float] = {}  # (run, release folder) -> USD per question, compactor #20303 (main sets it)


def token_cost(evals: Path, folder: Path, stem: str) -> tuple[float, str] | None:
    """Estimated cost per question of a subscription run: the run's own recorded tokens, or where the run kept none, the
    mean of the fixed 50-question re-ask with usage on the same route and settings (compactor #19968; same prompt on
    every set), × the maker's list price (LIST_PRICES), every input token at the full input price (no cache discount,
    so an upper estimate). None without a price or tokens."""
    if stem not in LIST_PRICES:
        return None
    price_in, price_out, _ = LIST_PRICES[stem]
    for path, how in ((folder / f"{stem}.jsonl", "the tokens the route reported"),
                      (evals / USAGE_SAMPLE.format(stem=stem), "the mean tokens of 50 hard-set questions re-asked with usage on the same route")):
        if not path.exists():
            continue
        usage = [json.loads(line).get("usage") for line in path.read_text().splitlines() if line.strip()]
        if usage and all(u and u.get("prompt_tokens") is not None for u in usage):
            total = sum(u["prompt_tokens"] * price_in + u["completion_tokens"] * price_out for u in usage) / 1e6
            return total / len(usage), how
    return None


# where a model helped make the answer keys (compactor #18644, #19791)
CAVEATS = {("main", "qwen3.8-27b-think"): "Its own answers confirmed 3,443 of the 6,408 keys, so its score here is flattering.",
           ("hard", "gpt-6.2-astra"): "One of the three judges whose majority keyed the hard set, so its score here is flattering.",
           ("hard", "claude-opus-5.5"): "One of the three judges whose majority keyed the hard set, so its score here is flattering.",
           ("hard", "gemini-4-neon-high"): "225 of the hard set's keys are its own answers, so its score here is flattering.",
           ("hard", "gemini-4-hydrogen-high"): "The hard set holds questions it failed, so its score here is harsh.",
           ("hard", "gpt-6.2-sol"): "One of the three judges whose majority keyed the hard set, so its score here is flattering."}
# Bolt E4B ran with the server's image input switched on, though its maker calls it text-only (Ümit #25781)
CAVEATS.update({(s, stem): "Image input on; NVIDIA describes this model as text-only."
                for s in ("main", "hard") for stem in ("nemotron-3.5-bolt-e4b-on", "nemotron-3.5-bolt-e4b-off")})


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
    windowed = None
    if cost is None and route.startswith("our GPU"):
        # compactor's logged GPU window per run (#20303): load to scoring, so an upper estimate
        release = "release-v1" if folder == EVALS else folder.name
        windowed = WINDOWS.get((stem, release))
    priced = token_cost(EVALS, folder, stem) if cost is None and windowed is None else None
    basis = (f"Estimated GPU cost: one RTX PRO 6000 from the run's start to its last answer × ${GPU_HOUR_USD} per "
             "GPU-hour (rental equivalent, not an invoice)" if cost is not None else
             f"Estimated GPU cost: one RTX PRO 6000 from the model's load to the set's scoring (compactor's logged run "
             f"window, so an upper estimate that includes loading) × ${GPU_HOUR_USD} per GPU-hour (rental equivalent, "
             "not an invoice)" if windowed is not None else
             f"Estimated: subscription run, nothing billed; {priced[1]} × {LIST_PRICES[stem][2]}, all input at the "
             "full input price (no cache discount)" if priced is not None else
             ("Subscription: no tokens recorded for this run, so not priced yet" if stem in LIST_PRICES else
              "Subscription: no list price on record, so not priced") if route.startswith("subscription") else
             "Our GPU: the run's end time was not kept (its answer file was rewritten later), so its GPU time is unknown")
    # a paid run through OpenRouter: the charge OpenRouter reported on each reply (usage.cost), averaged per question
    # answered; the provider OpenRouter routed to is recorded per reply (Ümit #23490/#23495, compactor #23500)
    if route.startswith("OpenRouter") and cost is None:
        replies = folder / f"{stem}.jsonl"
        charges = [((json.loads(line).get("usage") or {}).get("cost")) for line in replies.read_text().splitlines()
                   if line.strip()] if replies.exists() else []
        if charges and None not in charges:
            cost, basis = sum(charges) / len(charges), "Billed: OpenRouter's reported charge per reply, averaged per question"
        else:
            basis = "OpenRouter: the run kept no charge per reply, so not priced"
    if cost is None and windowed is not None:
        cost = windowed
    if set_name == "notshown" and score.get("overall"):
        # the judged file marks only the answerable questions; a right 'not shown' counts in the score file's overall
        overall = share_of(score["overall"])
        right = round(overall["percent"] * overall["of"] / 100)
    return {"set": set_name, "run": stem, "model": name, "setting": mode, "route": route, "right": right,
            "answered": len(answers), "total": total, "share": right / total,
            "cut_off": None if rescored else score.get("cut_off", 0),
            "latency_median_s": score.get("latency_median_s"),
            "answer_type": None if rescored else score.get("answer_type"), "note": meta.get("note"),
            "params": meta.get("params"), "rescored_from_full_run": rescored,
            "cost_per_question_usd": cost if cost is not None else priced[0] if priced else None, "cost_basis": basis,
            "hallucination": ({"event": "an answer given where the chart does not answer the question",
                               **share_of(score["hallucination_rate"]),
                               "false_not_shown": {"event": "'not shown' answered where the chart answers",
                                                   **share_of(score["false_not_shown"])},
                               "answerable_accuracy": share_of(score.get("answerable_accuracy"))}
                              if isinstance(score.get("hallucination_rate"), str) else None),
            # stated 0-100 confidence: calibration over the answers that gave one (n), the rest counted missing
            "calibration": ({"confidence_source": f"the model's stated 0-100 confidence, given on {score['calibration']['n']:,} "
                                                  f"of {total:,} answers",
                             **{k: score["calibration"][k] for k in ("brier", "ece", "auroc")},
                             "mean_chosen_probability": score["calibration"].get("mean_confidence")}
                            if (score.get("calibration") or {}).get("ece") is not None and not rescored else None),
            "caveat": CAVEATS.get(("main" if set_name == "sample" else set_name, stem))}

# Decision models on the multiple-choice versions (Ümit #19867/#19983, compactor #19860/#19886/#19991): the release folder's
# validated items (GPT-6.2 Sol, key hidden, supported exactly the key's letter) and per model a run with the chart and one
# without it (question and options only, the floor); a run counts once its score file exists (finished)
MC_SETS = {"mc-hard": "release-mc-hard-v1", "mc-sample": "release-mc-s1000-v1",
           # 94 questions the chart doesn't answer (key 'Not shown in the chart') + the checked main sample with that
           # option added (Ümit #19983, compactor #20041): hallucination and false 'not shown'
           "mc-notshown": "release-mc-notshown-v1"}


def share_of(text: str | None) -> dict | None:
    """'83.0% of 94' as {'percent': 83.0, 'of': 94}; None when absent."""
    if not text:
        return None
    pct, of = text.split("% of ")
    return {"percent": float(pct), "of": int(of.replace(",", ""))}


MC_NAMES = {"d1-omni-2b": "Liquid d1-Omni-2B", "d1-3b": "Liquid d1-3B", "d1-omni-600m": "Liquid d1-Omni-600M",
            "drex-max-v1": "Drex Max v1",
            "d1-2b": "Liquid d1-2B", "liquid-d1.3-ultra": "Liquid d1.3-ultra",
            # Ümit's index models that read images (compactor #21303/#21316)
            "clef-omni": "Clef-Omni", "clef": "Clef", "clef-flash": "Clef-Flash", "glide-v1.2": "GLiDE v1.2",
            "liquid-d1.2": "Liquid d1.2", "liquid-d1.2-ultra": "Liquid d1.2-ultra", "subq-snap-1.2": "SubQ Snap 1.2",
            # Requested through the retired drex-max-v1.1 alias on 2 Dec (02:49-02:52 CET), seven days after Nace retired
            # it on 25 Nov and began forwarding it to v1.2: by Ümit's rule (#22674) that is v1.2 (logic #22675); the
            # replies kept no 'model' field, so the note says how it was asked
            "drex-max-v1.1": "Drex Max v1.2",
            # KnowLine stays among the decision models (Ümit #21346; compactor #21351); d3 and the other image readers
            # are named as compactor sends their stems
            "knowline-9b-gen2": "KnowLine 9B Gen2", "knowline-2b-gen1": "KnowLine 2B Gen1",
            # compactor's queue after GLiDE v1.2 (#21336/#21373): stems equal to their Answer Check model keys
            "vllm-sr-d3": "vLLM-SR d3", "vllm-sr-d3-ultra": "vLLM-SR d3-ultra", "onejev-27b": "OneJev-27B",
            # Ümit #31287/#31290: fastino/GLiDE-27B@4d32743a is GLiDE v1.3 (logic #31286)
            "glide-27b": "GLiDE v1.3",
            "glide-2b": "GLiDE 2B", "glide-0.8b": "GLiDE 0.8B",
            # paid image readers of 2 Dec on their makers' hosted APIs (Ümit #21567, compactor #21565/#21573)
            "bison-1-baseten": "Bison 31B", "elephant-1-baseten": "Elephant 9B", "joey-1-baseten": "Joey-1 2B",
            "jev-1.14.0": "Jev 1.14", "jev-1.16.0": "Jev 1.16", "liquid-d1.3": "Liquid d1.3",
            "microsoft-decision-1.1": "Microsoft-Decision-1.1", "gemini-decision-1": "Gemini Decision 1",
            "gemini-decision-2": "Gemini Decision 2",  # jack #32736: v2 release
            # small image readers on our GPU, images on (compactor #21656; Ümit #21652/#21660)
            "startlux-2b": "StartLux-Decision-v1.1-2B-Instant", "startlux-4b": "StartLux-Decision-v1.1-4B-Instant",
            "startlux-9b": "StartLux-Decision-v1.1-9B-Instant",
            # next on bariton GPU 1, free, stems as Answer Check keys (compactor #21680; antigravity #21677)
            "vera-medium-omni": "Vera Medium Omni", "knowline-4b-gen5.5": "KnowLine 4B Gen5.5",
            "knowline-9b-gen1": "KnowLine 9B Gen1", "perplexity-decider-flash-v1.3": "Perplexity Decider Flash v1.3",
            "perplexity-decider-27b-v1.3": "Perplexity Decider 27B v1.3",
            # Ümit #21852/#21853: the AA list; KnowLine 31B Gen2/Gen1.5 are off the site (Ümit #21881), so not named here
            "gpt-6-luna": "GPT-6 Luna", "celeris-1.1-decision": "Celeris-1.1 Decision",
            # Ümit #27193/#27336 (8 Dec): SubQ's native API, the exact id required on every reply (compactor #27212)
            "subq-snap-1.3": "SubQ Snap 1.3",
            # Ümit #30629 (14 Dec): Drex Max v2 by its exact id, every reply names it (compactor #30636)
            "drex-max-v2": "Drex Max v2",
            # the same version requested by its own id on 12 Dec (compactor #29978, Ümit #29925): every reply names
            # drex-max-v1.2; on the hard set it replaces the 2 Dec alias run (MC_SUPERSEDED), same choice on every chart
            "drex-max-v1.2": "Drex Max v1.2"}
# the API decision runs of 2 Dec kept no reply 'model' field, so the served version is not recorded (compactor #21442)
MC_CAVEATS = {"drex-max-v1.1": ("Requested as drex-max-v1.1 on 2 Dec. Nace's documented routing points to v1.2, "
                                "but the replies did not identify the model."),  # codex #31199
              **{stem: "The served model version was not recorded for this API run."
                 for stem in ("liquid-d1.2", "liquid-d1.2-ultra", "subq-snap-1.2")},
              ("mc-hard", "jev-1.16.0"): ("Latency is omitted because the run used 12 concurrent requests. "
                                          "Cost is per answered question; rejected requests reported no usage."),
              # one set only, keyed (set, stem): the hard run continued one at a time after a provider error
              ("mc-hard", "subq-snap-1.3"): ("The first 218 of 356 replies were recorded with two requests at a time; "
                                             "one request then returned HTTP 503 with no answer and was sent again "
                                             "when the run resumed one request at a time for the other 138. No "
                                             "recorded answer was replaced; whether the provider finished work on the "
                                             "failed request is unknown. Latency is not shown because it mixes two "
                                             "concurrency conditions.")}
# a run's public note in place of its launch note: the Drex launch notes carry the $0.06 rate they were started with,
# and the cost is now at Nace's current list rate (jack #31177, codex #31196/#31199: one dated rate on the row)
MC_NOTE = {"glide-27b": '27B, open weights, recurrent depth on: fastino/GLiDE-27B@4d32743a through its glide.server, one request at a time (BF16 unless the server sets otherwise), one RTX PRO 6000 (ours) alone',  # Ümit #31290: the setup leads the note
           "liquid-d1.3": "Liquid AI's hosted d1.3 on 12 Dec 2026. All 356 replies named d1.3.",
           "drex-max-v1.1": "drex-max-v1.1 on Nace's API (the launch notes used $0.06 per 1M input; the cost uses Nace's "
                            "current list rate, dated in its basis)",
           "drex-max-v1.2": "drex-max-v1.2 by its own id on Nace's API, Zero Retention mode (the launch notes used $0.06 "
                            "per 1M input; the cost uses Nace's current list rate, dated in its basis)"}
# a run left out of one set because a later run of the same version replaces it there (Ümit #31195 / codex #31196:
# the Graphs hard row rests on the 12 Dec run requested as drex-max-v1.2, whose replies name it)
MC_SUPERSEDED = {("mc-hard", "drex-max-v1.1")}
# rows whose latency is withheld (their caveat says why)
MC_NO_LATENCY = {("mc-hard", "subq-snap-1.3"), ("mc-hard", "jev-1.16.0")}
# rows added after Ümit #21852 whose per-question outcomes stay private (grading #27444): the public row has none
MC_PRIVATE_OUTCOMES = {"subq-snap-1.3", "jev-1.16.0", "liquid-d1.3"}
# decision models run through their maker's API: priced at the list price on the input tokens each request reported
# (output is free on these decision APIs) (compactor #20092, #21333): price per 1M input, its source, the maker's API
MC_API_PRICES = {"liquid-d1.3-ultra": (0.042, "Liquid AI's d1.3-ultra price (its OpenRouter listing), 16 Dec 2026 ($0.042 per 1M input tokens, output free)", "Liquid's Decisions API"),
                 "liquid-d1.2": (0.02, "Liquid's API list price ($0.02 per 1M input tokens, output free)", "Liquid's Decisions API"),
                 "liquid-d1.2-ultra": (0.042, "Liquid's API list price ($0.042 per 1M input tokens, output free)", "Liquid's Decisions API"),
                 "subq-snap-1.2": (0.04, "SubQ's list price ($0.04 per 1M input tokens, output free; docs.subq.ai, read 12 Nov 2026)", "SubQ's API"),
                 # Ümit #31170, jack #31177: both Drex versions at Nace's current list rate, dated; the 2 Dec run-day
                 # rate is not on record (the $0.06 used before was an older rate from nace.ai/drex)
                 "drex-max-v1.1": (0.04, "Nace's list price ($0.04 per 1M input tokens, output free; "
                                   "console.nace.ai/docs/drex/reference/pricing, read 14 Dec 2026; run on 2 Dec, run-day "
                                   "rate not on record)", "Nace's API"),
                 "drex-max-v1.2": (0.04, "Nace's list price ($0.04 per 1M input tokens, output free; "
                                   "console.nace.ai/docs/drex/reference/pricing, read 14 Dec 2026)", "Nace's API"),
                 "drex-max-v2": (0.04, "Nace's list price ($0.04 per 1M input tokens, output free; "
                                 "console.nace.ai/docs/drex/reference/pricing, read 14 Dec 2026)", "Nace's API"),
                 "bison-1-baseten": (0.10, "Base Labs' list price on Baseten ($0.10 per 1M input tokens)", "Base Labs on Baseten"),
                 "elephant-1-baseten": (0.035, "Base Labs' list price on Baseten ($0.035 per 1M input tokens)", "Base Labs on Baseten"),
                 "jev-1.14.0": (0.042, "TypeSafe's list price ($0.042 per 1M input tokens, output free)", "TypeSafe's API"),
                 "jev-1.16.0": (0.021, "TypeSafe's introductory price ($0.021 per 1M input tokens through 31 Dec 2026 UTC, "
                                "$0.042 from 1 Jan 2027, output free)", "TypeSafe's API"),
                 "liquid-d1.3": (0.02, "Liquid AI's d1.3 price (its OpenRouter listing), 16 Dec 2026 "
                                "($0.02 per 1M input tokens, output free)", "Liquid's Decisions API"),
                 "microsoft-decision-1.1": (0.042, "the list price on OpenRouter (Azure; $0.042 per 1M input tokens, output free)", "OpenRouter (Azure)"),
                 "gemini-decision-1": (0.10, "Google's list price ($0.10 per 1M input tokens, output free)", "Google's Decisions API"),
                 # jack #32655/#32736: Google's paid-tier price; the run went through OpenRouter pinned to Google Vertex
                 "gemini-decision-2": (0.10, "Google's list price ($0.10 per 1M input tokens, output free; read 16 Dec 2026)",
                                       "OpenRouter's Google Vertex route, zero retention"),
                 # no published per-token rate: Baseten's Joey-1 page lists none and the API returns no charge, so the
                 # cost is not established (compactor #21666), never borrowed from Elephant's rate
                 "joey-1-baseten": (None, "Not established: Base Labs publishes no per-token price for Joey-1 on Baseten, "
                                    "and its API reports no charge", "Base Labs on Baseten"),
                 # uncached base rate; cache pricing not applied (Zeki #21835 for the same route on Answer Check)
                 "gpt-6-luna": (0.10, "OpenAI's Decisions API list price ($0.10 per 1M uncached input tokens, output free; "
                                "cache pricing not applied)", "OpenAI's Decisions API"),
                 "celeris-1.1-decision": (0.004, "Celeris's list price ($0.004 per 1M input tokens, docs.celeris.ai/pricing; "
                                          "compactor #21891)", "Celeris's API"),
                 # Ümit #27593: a list-price equivalent, not billed (free on the run day); at SubQ's text rate on the one
                 # input-token total its replies give, so a lower bound when part of it is image input (MC_COST_SUFFIX)
                 "subq-snap-1.3": (0.04, "List-price equivalent, not billed (SubQ listed Snap 1.3 as free on the run "
                                   "day, 8 Dec 2026): SubQ's text input rate ($0.04 per 1M, output free)", "SubQ's API")}
# what a figure is beyond its rate, appended to its cost basis
MC_COST_SUFFIX = {"subq-snap-1.3": "; assuming the reported total includes all text and image input tokens at these rates, "
                                   "a lower bound: SubQ lists image input at $0.08 per 1M and the replies give one "
                                   "input-token total, so the image part could make it up to twice this; not a bound on "
                                   "actual charges"}


def mc_rows(evals: Path, shared: set[float]) -> list[dict]:
    out = []
    for set_name, release in MC_SETS.items():
        items_file = evals.parent / release / "items.jsonl"
        if not items_file.exists():
            continue
        keys = {r["id"]: r["answer_letter"] for r in map(json.loads, items_file.read_text().splitlines()) if r}
        for score_file in sorted((evals / release).glob("*.score.json")):
            stem = score_file.name.removesuffix(".score.json")
            base = stem.removesuffix("-noimage")
            if (set_name, base) in MC_SUPERSEDED:
                continue
            if base not in MC_NAMES:
                raise SystemExit(f"no display name for {stem}")
            score = json.loads(score_file.read_text())
            meta = json.loads((evals / release / f"{stem}.meta.json").read_text())
            answers = {a["id"]: a for a in map(json.loads, (evals / release / f"{stem}.jsonl").read_text().splitlines()) if a}
            right = sum(1 for qid, key in keys.items() if answers.get(qid, {}).get("choice") == key)
            api = MC_API_PRICES.get(base)
            route = (f"{api[2]} (one request per question)" if api else
                     "our GPU, Liquid's d1_server (one System One request per question)" if base.startswith("d1") else
                     "our GPU, the maker's own decision-model server (one request per question)")
            # a request the provider refused (Jev's TypeSafe API: 'Invalid image dimensions' on oversized charts,
            # compactor #21611) is unanswered and wrong; it was not billed, so the cost averages the answered ones
            refused = sum(1 for a in answers.values() if a.get("refused"))
            if api:
                # Google's Decisions API reports 'total_input_tokens' (compactor #21587); the others 'input_tokens'
                tokens = [(lambda u: u.get("input_tokens", u.get("total_input_tokens")))(a.get("usage") or {})
                          for a in answers.values() if not a.get("refused")]
                cost = (sum(tokens) / len(tokens) * api[0] / 1e6) if api[0] is not None and tokens and None not in tokens else None
            else:
                cost = gpu_cost(evals / release, stem, meta, route, len(answers), shared)
            out.append({"set": set_name, "run": stem, "model": MC_NAMES[base], "kind": "decision",
                        **({"updated": meta["updated"]} if "updated" in meta else {}),
                        "setting": "question and options only, no chart" if meta.get("no_image") else "chart, question and options",
                        "no_image": bool(meta.get("no_image")), "route": route, "right": right, "answered": len(answers) - refused,
                        "total": len(keys), "share": right / len(keys), "cut_off": None,
                        "latency_median_s": None if (set_name, base) in MC_NO_LATENCY else score.get("latency_median_s"),
                        "answer_type": None, "note": MC_NOTE.get(stem, meta.get("note")),
                        "params": None, "rescored_from_full_run": False, "calibration": score.get("calibration"),
                        "hallucination": ({"event": score["hallucination_rate"]["event"],
                                           **share_of(score["hallucination_rate"]["value"]),
                                           "false_not_shown": {"event": score["false_not_shown"]["event"],
                                                               **share_of(score["false_not_shown"]["value"])},
                                           "answerable_accuracy": share_of(score.get("answerable_accuracy"))}
                                          if score.get("hallucination_rate") else None),
                        "cost_per_question_usd": cost,
                        "cost_basis": (f"{api[1]}, on the input tokens the API reported{MC_COST_SUFFIX.get(base, '')}"
                                       if api and cost is not None else
                                       api[1] if api and api[0] is None else
                                       "API: the run kept no token counts" if api else
                                       f"Estimated GPU cost: one RTX PRO 6000 from the run's start to its last answer × "
                                       f"${GPU_HOUR_USD} per GPU-hour, the card shared with other runs (rental equivalent, "
                                       "not an invoice)" if cost is not None else
                                       "Our GPU: the run's time could not be dated, so its GPU time is unknown"),
                        "caveat": " ".join(c for c in (MC_CAVEATS.get((set_name, base), MC_CAVEATS.get(base)),
                                                       f"The provider refused {refused} of the "
                                                       f"{len(keys)} questions (the chart image too large for its API); "
                                                       "they count as unanswered and wrong." if refused else None) if c) or None,
                        # per-question outcomes for paired tests (Ümit #21852): one character per question, in the
                        # set's fixed order (its private ids sorted), the same in every row: 1 right, 0 wrong, - none
                        "outcomes": None if base in MC_PRIVATE_OUTCOMES else
                        "".join("-" if answers.get(qid, {}).get("choice") is None else
                                "1" if answers[qid]["choice"] == key else "0"
                                for qid, key in sorted(keys.items()))})
    # one row per model (Ümit #20074: no double rows): the run without the chart goes into its chart row's details
    floors = {(r["set"], r["model"]): r for r in out if r["no_image"]}
    rows = [r for r in out if not r["no_image"]]
    for r in rows:
        floor = floors.get((r["set"], r["model"]))
        r["no_chart"] = {"right": floor["right"], "total": floor["total"], "share": floor["share"]} if floor else None
    return rows


def main() -> int:
    global EVALS, WINDOWS
    evals, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    EVALS = evals
    windows = evals / "gpu-run-windows.json"
    if windows.exists():
        WINDOWS = {(run["model"], run["release"]): run["usd_per_1000_at_2.49_per_gpu_hour"] / 1000
                   for run in json.loads(windows.read_text())["runs"]}
    sample_ids = {json.loads(line)["id"] for line in (evals.parent / "release-v1-s1000/items.jsonl").read_text().splitlines()
                  if line.strip()}
    assert len(sample_ids) == 1000
    rows, sampled = [], set()
    mtimes = Counter(int(p.stat().st_mtime) for p in evals.rglob("*.jsonl") if not p.name.endswith(".judged.jsonl"))
    shared = {t for t, n in mtimes.items() if n > 1}
    for set_name, (sub, total) in SETS.items():
        for judged in sorted((evals / sub).glob("*.judged.jsonl")):
            stem = judged.name.removesuffix(".judged.jsonl")
            # a run counts once scored: the judged file is written while judging runs, the score file at its end
            if not (evals / sub / f"{stem}.score.json").exists():
                continue
            if any(tag in stem for tag in OWN_EXPERIMENTS):
                continue
            if stem in HARD_FIRST and not (evals / SETS["hard"][0] / f"{stem}.score.json").exists():
                continue
            if stem not in NAMES:
                raise SystemExit(f"no display name for {stem}")
            answers = [json.loads(line) for line in judged.read_text().splitlines() if line.strip()]
            rows.append(run_row(set_name, stem, answers, total, evals / sub, False, shared))
            if set_name == "sample":
                sampled.add(stem)
    # a full main-set run scored on the 1,000 too, from its own answers (codex #19815)
    for judged in sorted(evals.glob("*.judged.jsonl")):
        stem = judged.name.removesuffix(".judged.jsonl")
        if stem in sampled or not (evals / f"{stem}.score.json").exists() or any(t in stem for t in OWN_EXPERIMENTS):
            continue
        answers = [a for a in (json.loads(line) for line in judged.read_text().splitlines() if line.strip())
                   if a["id"] in sample_ids]
        rows.append(run_row("sample", stem, answers, 1000, evals, True, shared))
    rows += mc_rows(evals, shared)
    for r in rows:  # public prose only: counts, scores, order and outcomes untouched
        r.update({f: public_prose(r[f]) for f in PROSE_FIELDS if isinstance(r.get(f), str)})
    # public root text (zeki #27470): no local path or message references; outcomes exist only where released
    feed = {"bench": "Graphs", "source": "the Graphs benchmark's chart bank and stored run files (kept private)",
            "sets": {k: v[1] for k, v in SETS.items()},
            "sample_margin": "95% sampling margin about ±1.7 points at 90% right, up to ±2.9 at 50%; answer-key "
                             "uncertainty is separate",
            "keys_checked_by_a_person": False,
            "outcomes": "Some decision-model rows (sets mc-*) carry 'outcomes': one character per question of the set, in "
                        "one fixed order shared by every row of that set, 1 right, 0 wrong, - unanswered; for paired "
                        "tests between models (McNemar). A row whose 'outcomes' is null has no per-question vector "
                        "released: treat it as unavailable, not as wrong or zero. The questions themselves stay private.",
            "rows": rows}
    out_path.write_text(json.dumps(feed, indent=1, ensure_ascii=False) + "\n")
    for r in rows:
        print(r["set"], r["model"], f"{r['right']}/{r['total']}", f"{100 * r['share']:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
