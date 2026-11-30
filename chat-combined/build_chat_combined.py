#!/usr/bin/env python3
"""Zekiworks Chat Combined Index v1 (Ümit #19705, logic #19706/#19728/#19743; reviewed by codex #19772 and
antigravity-benchmark #19770): one 0-100 number per chat setup, the equal-weight mean of five raw scores read from a
Model Atlas snapshot:

  English Reading  Reading & Grammar / English Reading, share right
  Logic & Math     Logic & Math / Logic and Math (pooled standard runs), share right
  Science          mean of the six English subject tests (Maths, Physics, Chemistry, Biology, Geometry, Logic)
  Tool Calling     Toolbench / Results, pass rate
  Backgammon       Backgammon / Risk judgement ranking, risk (balanced accuracy over its own games' positions)

A row is one setup: the same model, route and reasoning setting in all five parts (logic #19728); each bench keeps its
own published protocol. A part counts only through its published primary row; variants (64k re-asks, 'card alone',
'in flight') never stand in. A setup gets a number only when all five parts exist for exactly that setting; otherwise it
is listed as incomplete with what is missing. Settings that a row's label does not state are taken only from a
reviewed receipt (RECEIPT_MODES).

Usage: build_chat_combined.py SNAPSHOT.json OUT.json"""
import json
import re
import sys
from collections import defaultdict

PARTS = ("English Reading", "Logic & Math", "Science", "Tool Calling", "Backgammon")
SUBJECTS = ("Maths", "Physics", "Chemistry", "Biology", "Geometry", "Logic")
# non-primary rows (logic #19714/#19738): 64k re-asks, 'card alone' / 'in flight' timing rows, and Logic & Math's
# experimental variants (32k-cap and sampled thinking, STEM sampling, GPU-named seed rows)
VARIANT = re.compile(r"64k|card alone|in flight|cut-off|re-ask|asked again|32k cap|sampled|\bstem\b|NVIDIA|RTX", re.I)
# reviewed receipts for rows whose label states no setting (#19721, #19751; codex #19772, antigravity #19770)
RECEIPT_MODES = {("lfm2524ba2b", "English Reading"): "on"}
ALIAS = {"bison1": "bison31b", "elephant1": "elephant9b"}


def model_key(name: str) -> str:
    name = re.sub(r"\s*·\s*thinking (on|off)$", "", name)
    name = re.sub(r"\s*\([^()]*\)", "", name)
    name = re.sub(r"^(Liquid|Fastino)\s+", "", name)
    flat = re.sub(r"[^a-z0-9]", "", name.lower())
    return ALIAS.get(flat, flat)


def display(name: str) -> str:
    return re.sub(r"\s*·\s*thinking (on|off)$", "", re.sub(r"\s*\([^()]*\)", "", name)).strip()


def setting(row: dict) -> str | None:
    """The reasoning setting a row's own label states: thinking on/off, or an effort (low, high, max ...)."""
    text = " ".join(str(row.get(k) or "") for k in ("name", "tag", "setup"))
    if re.search(r"\bno reasoning\b|reasoning off|thinking off", text):
        return "off"
    found = re.search(r"effort (xhigh|high|medium|low)|thinking on|reasoning on|\((on|off|high|low|medium|max|xhigh|minimal)\)"
                      r"|\b(on|off|high|low|medium|max|xhigh|minimal)\s*·", text)
    if not found:
        return None
    if found.group(0).startswith(("thinking on", "reasoning on")):
        return "on"
    return next(g for g in found.groups() if g)


def main() -> int:
    snap_path, out_path = sys.argv[1], sys.argv[2]
    data = json.load(open(snap_path))
    rows = [r for r in (data if isinstance(data, list) else data["rows"]) if r.get("status") == "Published"]
    parts: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    kinds: dict[str, str] = {}
    names: dict[str, str] = {}
    science: dict[tuple, dict[str, tuple]] = defaultdict(dict)
    for r in rows:
        section, track, key = r["section"], r["track"], model_key(r["name"])
        part = value = None
        if section == "Reading & Grammar" and track == "English Reading" and r.get("acc") is not None:
            part, value = "English Reading", 100 * r["acc"]
        elif section == "Logic & Math" and track == "Logic and Math" and r.get("acc") is not None:
            part, value = "Logic & Math", 100 * r["acc"]
        elif section == "Toolbench" and track == "Results" and r.get("acc") is not None:
            part, value = "Tool Calling", 100 * r["acc"]
        elif section == "Backgammon" and track == "Risk judgement ranking" and r.get("risk") is not None:
            part, value = "Backgammon", r["risk"]
        elif section == "Science" and track in SUBJECTS and r.get("acc") is not None:
            science[(key, r["name"], r.get("tag") or "")][track] = (100 * r["acc"], r.get("ref"))
        if r.get("modelType"):
            kinds.setdefault(key, r["modelType"])
        names.setdefault(key, display(r["name"]))
        if part:
            label = f"{r['name']} [{r.get('tag') or ''}]"
            mode = setting(r) or RECEIPT_MODES.get((key, part))
            parts[key][part].append({"mode": mode, "value": value, "ref": r.get("ref"), "file": r.get("file"),
                                     "label": label, "variant": bool(VARIANT.search(f"{label} {r.get('ref') or ''}"))})
    for (key, name, tag), subjects in science.items():
        if len(subjects) == len(SUBJECTS):
            label = f"{name} [{tag}]"
            parts[key]["Science"].append({
                "mode": setting({"name": name, "tag": tag}) or RECEIPT_MODES.get((key, "Science")),
                "value": sum(v for v, _ in subjects.values()) / len(SUBJECTS),
                "subjects": {s: subjects[s][0] for s in SUBJECTS}, "ref": [subjects[s][1] for s in SUBJECTS],
                "file": "science/results.json", "label": label, "variant": bool(VARIANT.search(label))})
    out = []
    for key, by_part in parts.items():
        if kinds.get(key) != "chat":
            continue
        modes = sorted({x["mode"] for xs in by_part.values() for x in xs if x["mode"]})
        for mode in modes:
            chosen, missing = {}, {}
            for part in PARTS:
                same = [x for x in by_part.get(part, []) if x["mode"] == mode]
                primary = [x for x in same if not x["variant"]]
                if len(primary) == 1:
                    chosen[part] = primary[0]
                elif len(primary) > 1:
                    missing[part] = "several primary rows for this setting"
                elif same:
                    missing[part] = "only variant rows"
                elif by_part.get(part) and all(x["mode"] is None for x in by_part[part]):
                    missing[part] = "its row states no setting"
                elif by_part.get(part):
                    missing[part] = "run with another setting only"
                else:
                    missing[part] = "not run"
            if len(missing) > 2:
                continue  # listed only when complete or one or two parts short
            entry = {"model": names[key], "setting": mode, "kind": "chat",
                     "components": {p: {k: v for k, v in x.items() if k not in ("mode", "variant")} for p, x in chosen.items()}}
            if missing:
                entry.update({"status": "incomplete", "missing": missing})
            else:
                entry.update({"status": "complete", "value": sum(x["value"] for x in chosen.values()) / len(PARTS)})
            out.append(entry)
    out.sort(key=lambda e: (e["status"] != "complete", -(e.get("value") or 0), e["model"], e["setting"]))
    feed = {"index": "Zekiworks Chat Combined Index v1", "unit": "index points", "parts": list(PARTS),
            "weights": {p: 0.2 for p in PARTS}, "snapshot": snap_path.rsplit("/", 1)[-1].removesuffix(".json"),
            "rule": __doc__.split("\n\n", 1)[1].split("\n\nUsage")[0], "rows": out}
    open(out_path, "w").write(json.dumps(feed, indent=1, ensure_ascii=False) + "\n")
    done = [e for e in out if e["status"] == "complete"]
    print(f"{len(done)} complete, {len(out) - len(done)} incomplete; " +
          "; ".join(f"{e['model']} · {e['setting']} {e['value']:.6f}" for e in done))
    return 0


if __name__ == "__main__":
    sys.exit(main())
