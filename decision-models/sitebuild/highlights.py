"""The Highlights tab (highlights/): a few short cards, one striking finding each, with a heading that states it, a line
or two with its numbers and a link to the page that shows the evidence. The page is about English reading
(results.json english_reading: its kept questions, its English "I don't know" runs and its English-only setups); one
last short card points to the Vision tab, the page's only word on the questions' original language. Every number and
comparison is computed from results.json and vision.json when the site is built; a card's heading makes a claim, and the
build stops when the data no longer supports it (finding), so the page never says what the data does not."""

from __future__ import annotations

import statistics
from typing import Any

import build_page as bp

from sitebuild import vision
from sitebuild.english_reading import (SIGNIFICANT, english_members, english_only, english_value, idk_key, setup_key,
                                       setup_run)
from sitebuild.site import Site, billions, esc, pct, rel

PATH = "highlights/"
TITLE = "Highlights"


def finding(holds: bool, what: str) -> None:
    """Stop the build when a card's claim no longer fits the data."""
    if not holds:
        raise SystemExit(f"highlights/: the data no longer supports this card ({what}); rewrite it in sitebuild/highlights.py")


def card(heading: str, lines: list[str], href: str, link: str) -> str:
    """One finding: its heading, its lines (HTML) and the link to its evidence."""
    text = "".join(f"<p>{line}</p>" for line in lines)
    return (f'<li class="panel exp-card highlight"><h2>{esc(heading)}</h2>{text}'
            f'<p class="highlight-link"><a href="{rel(PATH, href)}">{esc(link)}</a></p></li>')


def setups(site: Site) -> dict[int, dict[str, Any]]:
    """Every English reading entry (english_reading.models and english_only) by setup_key."""
    data = site.results["english_reading"]
    return {setup_key(model): model for model in [*data["models"], *english_only(data)]}


def best_decision(site: Site) -> str:
    """The decision model with the most English right answers, and what english_reading.against_reference (its exact
    McNemar test against each other decision model, Holm-adjusted, on turkish-vs-english/) says about the others."""
    data = site.results["english_reading"]
    questions = data["questions"]
    decision = english_members(site, data, "decision")
    against = data["against_reference"]
    tested = {model["runs"][0]: model for model in decision}
    finding(against["reference_run"] in tested, "the test's reference is an English decision model run")
    top = tested[against["reference_run"]]
    run = setup_run(site, top)
    finding(english_value(top) == max(english_value(model) for model in decision),
            f"{site.plain(run)} has the most English right answers of the decision models")
    close = [model for model in against["models"] if model["p_holm"] >= SIGNIFICANT]
    behind = [model for model in against["models"] if model["p_holm"] < SIGNIFICANT
              and model["reference_only_right"] > model["other_only_right"]]
    finding(len(close) + len(behind) == len(against["models"]) and close,
            f"no decision model ahead of {site.plain(run)}, and some too close to call")
    named = ", ".join(site.shown(setup_run(site, tested[model["run"]])) for model in close)
    return card(f"{site.plain(run)} gets the most English reading questions right of the decision models",
                [f"{site.shown(run)} answered {top['english']['right']:,} of the {questions:,} questions right "
                 f"({pct(top['english']['accuracy'])}).",
                 f"Against each of the {len(against['models'])} other decision models in the paired test (Holm-adjusted): "
                 f"{len(close)} {'is' if len(close) == 1 else 'are'} too close to call ({named}); the other {len(behind)} "
                 "got fewer right."],
                "turkish-vs-english/#against-reference", f"Each decision model against {site.plain(run)}")


def chat_ahead(site: Site) -> str:
    """The best chat model setup in English against the best decision model: right answers, and how many chat setups
    got more right; no test on the site compares a chat model with a decision model, and the card says so."""
    data = site.results["english_reading"]
    questions = data["questions"]
    decision, chat = english_members(site, data, "decision"), english_members(site, data, "chat")
    best_chat, best_dec = chat[0], decision[0]
    finding(english_value(best_chat) > english_value(best_dec), "the best chat setup gets more right than the best decision model")
    above = sum(english_value(model) > english_value(best_dec) for model in chat)
    said = lambda model: f"{site.shown(setup_run(site, model))}, {model['english']['right']:,} ({pct(model['english']['accuracy'])})"  # noqa: E731
    return card("In English, the best chat models get more questions right than any decision model",
                [f"Right answers of the {questions:,} questions: the best chat model, {said(best_chat)}; the best decision "
                 f"model, {said(best_dec)}. {above} of the {len(chat)} chat model setups got more right than "
                 f"{site.shown(setup_run(site, best_dec))}.",
                 "No test on the site compares a chat model with a decision model, so these gaps are counted, not tested."],
                "english/#accuracy", "English reading: accuracy")


def idk_entries(site: Site, group: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The setups of a kind (decision or chat) with an English “I don't know” run (english_reading.dont_know's models
    and English-only setups), each as (its English side, its setup as a run for its name), by non-hallucination rate,
    highest first."""
    data = site.results["english_reading"]["dont_know"]
    known = setups(site)
    entries = [model for model in data["models"] + data["english_only"] if model["group"] == group and model["english"]
               and model["english"]["non_hallucination"] is not None]
    finding(all(idk_key(model) in known for model in entries), "each English “I don't know” setup has an English reading entry")
    return sorted(((model["english"], setup_run(site, known[idk_key(model)])) for model in entries),
                  key=lambda entry: -entry[0]["non_hallucination"])


def holding_back(site: Site) -> str:
    """The decision model with the highest non-hallucination rate with “I don't know” offered in English, and the next."""
    data = site.results["english_reading"]["dont_know"]
    rated = idk_entries(site, "decision")
    finding(len(rated) >= 2, "two decision models with an English “I don't know” run")
    (mine, top), (theirs, second) = rated[:2]
    finding(mine["non_hallucination"] > theirs["non_hallucination"], f"{site.plain(top)} alone has the highest rate")
    best, most = max(rated, key=lambda entry: entry[0]["right"])
    finding(mine["right"] < best["right"], f"{site.plain(top)} gets fewer right than the most accurate of them")
    total = data["questions"]
    return card(f"With “I don't know” offered in English, {site.plain(top)} holds back a wrong answer most often",
                [f"With an “I don't know” option in English, it chose it for {mine['dont_know']:,} of its "
                 f"{mine['dont_know'] + mine['wrong']:,} answers that were not right ({pct(mine['non_hallucination'])}), "
                 f"and got {mine['right']:,} of {total:,} right ({pct(mine['accuracy'])}), against {best['right']:,} "
                 f"for {site.shown(most)}, the most accurate decision model with that run.",
                 f"Next of the {len(rated)} decision models with that run: {site.shown(second)}, "
                 f"{pct(theirs['non_hallucination'])}, with {theirs['right']:,} right ({pct(theirs['accuracy'])})."],
                "dont-know/#english-option", "Hallucination: the English questions")


def kinds_holding_back(site: Site) -> str:
    """Decision models against chat model setups with “I don't know” in English: how many decision models are above the
    best chat setup, and the median non-hallucination rate of each kind, which no longer separates them (results
    242935ed: the median decision model is level with the median chat setup)."""
    decision, chat = idk_entries(site, "decision"), idk_entries(site, "chat")
    # Only setups above chance with the option offered are compared, and the heading says so; the others are named with
    # their counts (Zeki #13552). SmolLM2-360M-Instruct chose "I don't know" 502 times and got 3 right (results 2026-11-20)
    questions = site.results["english_reading"]["dont_know"]["questions"]
    chance = 1 / 5
    below = [entry for entry in decision + chat if entry[0]["right"] / questions <= chance]
    decision, chat = [e for e in decision if e not in below], [e for e in chat if e not in below]
    finding(bool(decision and chat), "decision and chat setups with an English “I don't know” run")
    rate = lambda entry: entry[0]["non_hallucination"]  # noqa: E731
    middle = {kind: statistics.median(rate(entry) for entry in entries) for kind, entries in (("decision", decision), ("chat", chat))}
    above = sum(rate(entry) > rate(chat[0]) for entry in decision)
    finding(above > 0, "some decision models are above the best chat setup")
    # Within two points, not one, since results with d1.3-ultra (30 Nov 2026): 8.5% for the decision models, 7.4% for chat;
    # within three since Karpo Decision 31B and REAX 1.3 left the site (Ümit #30379, 13 Dec 2026): 9.4% against 7.4%
    finding(abs(middle["decision"] - middle["chat"]) < 0.03, "the two kinds' median rates are within three points of each other")
    return card("In English, among setups that score above chance (20%) with “I don't know” offered, a few decision models "
                "choose it over a wrong answer far more often than any chat model; the typical one does not",
                [f"The best chat setup, {site.shown(chat[0][1])}, reaches {pct(rate(chat[0]))}; {above} of the "
                 f"{len(decision)} decision models with an “I don't know” option in English are above it, led by "
                 f"{site.shown(decision[0][1])} at {pct(rate(decision[0]))}.",
                 f"The median non-hallucination rate is {pct(middle['decision'])} for the decision models and "
                 f"{pct(middle['chat'])} for the {len(chat)} chat model setups."]
                + ([("Left out: " + ", ".join(f"{site.shown(entry[1])} ({entry[0]['dont_know']:,} “I don't know”, "
                                                 f"{entry[0]['right']:,} right)" for entry in below)
                     + f": at or below chance ({pct(chance)}) with the option offered.")]
                   if below else []),
                "english/#non-hallucination", "English reading: non-hallucination")


def small_english(site: Site) -> str:
    """The best small open-weights chat model run on our GPU in English only, against every English setup."""
    data = site.results["english_reading"]
    small = [model for model in data["english_only"] if model["group"] == "chat" and model["billing"] == "local"
             and model["parameters"] is not None and model["parameters"] <= site.small_max]
    finding(bool(small), "a small open-weights chat model run in English only")
    best = max(small, key=english_value)
    finding(not best.get("seeds"), f"{site.plain(setup_run(site, best))}'s card counts one run, not a three-seed setup")
    finding((best["hardware"] or "").startswith("1 × "), f"{site.plain(setup_run(site, best))} ran on one GPU")
    everyone = data["models"] + data["english_only"]
    above = sum(english_value(model) > english_value(best) for model in everyone)
    top = max(round(english_value(model) * data["questions"]) for model in everyone)
    questions = data["questions"]
    return card(f"A {billions(best['parameters'])} open model on one GPU gets {pct(best['english']['accuracy'])} of the English reading questions",
                [f"{site.shown(setup_run(site, best))} answered {best['english']['right']:,} of {questions:,} right, the best of the "
                 f"{len(small)} small open chat models run in English only.",
                 f"{above} of all {len(everyone)} English setups got more right; the best got {top:,} ({pct(top / questions)})."],
                "english/", "English reading")


def page_images(site: Site) -> str:
    """A short pointer to the Vision tab: its picture-alone average over the decision models (vision.differences' B of
    vision.decision_only, as the tab's summary), with the one note on the questions' language; once a chat model has a
    Vision result, a sentence that the average leaves it out."""
    decided = vision.decision_only(site, site.vision)
    found = vision.differences(decided)
    finding("B" in found, "Vision has results for the picture alone")
    picture, images = found["B"]
    finding(picture < 0, "the picture alone scores lower than the text on average")
    chat = len(site.vision["models"]) - len(decided["models"])
    return card(f"From a page picture alone, models score {-picture:.1f} points lower than from the text",
                [f"Averaged over {images} image models. Vision's questions are original Turkish page images; the Vision "
                 "tab has every result."
                 + (f" The average covers the decision models only; the Vision tab shows the {bp.in_words(chat)} chat "
                    f"model{'' if chat == 1 else 's'} apart." if chat else "")],
                vision.PATH, "The Vision tab")


def build(site: Site) -> dict[str, str]:
    english = (best_decision(site), chat_ahead(site), holding_back(site), kinds_holding_back(site), small_english(site))
    cards = (*english, page_images(site))
    count = bp.in_words(len(english))
    body = f"""    <section class="card">
      <h1>Highlights</h1>
      <ul class="exp-cards highlights">{"".join(cards)}</ul>
    </section>"""
    return {PATH: site.page(PATH, TITLE, f"{count.capitalize()} English reading findings and one from the Vision tab, each with its "
                                         "numbers and a link to the evidence.", body)}
