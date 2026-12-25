#!/usr/bin/env python3
"""Evaluate local Ollama, OpenAI through Codex, Claude through Claude Code, TypeSafe Jev, self-hosted Open-Jev and Laya, Liquid AI d1, Perplexity Decisions, or vLLM-served models against the Turkish question bank."""

from __future__ import annotations

import argparse
import base64
import bisect
import contextlib
import copy
import decimal
import fcntl
import functools
import hashlib
import itertools
import json
import math
import os
import random
import re
import shutil
import signal
import sqlite3
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, TextIO
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import uuid4

import benchmark_metrics as bm

DEFAULT_DATA = Path("questions.sqlite")
DEFAULT_REPORT = Path("benchmark-results.md")
DEFAULT_DATABASE = Path("benchmark-results.sqlite")


def server_url(variable: str) -> str:
    """A self-hosted server's base URL: the environment variable `variable`, or the placeholder "<set VARIABLE>", which a run refuses."""
    return os.environ.get(variable, f"<set {variable}>")


DEFAULT_OLLAMA_URL = server_url("OLLAMA_URL")


# The Gemini API key (the gemini and gemini-decisions providers): GEMINI_API_KEY, else this file.
GEMINI_KEY_FILE = Path("~/.config/gemini/key")


@dataclass(frozen=True)
class SystemOneService:
    """A server of TypeSafe's System One request and response format."""

    name: str  # named in messages
    url: str  # default base URL
    path: str = "/v1/systemone"
    # Environment variables holding the API key, checked in order, then key_file when one is given. Without
    # key_required, requests carry no key when none is set.
    key_vars: tuple[str, ...] = ()
    key_required: bool = False
    key_file: Path | None = None
    # The header carrying the key: None for `Authorization: Bearer <key>`, or the name of a header that takes the bare
    # key (Google's x-goog-api-key).
    key_header: str | None = None
    # The request field holding the question and its options: System One's `state`, or `input` (Google's Decisions
    # API, which otherwise takes the same `questions` and returns the same answers).
    state_field: str = "state"
    # False when the server has one checkpoint and no `model` field; the model argument is then only
    # the report label.
    model_field: bool = True
    # Response header holding the server's request ID, stored with each answer.
    request_id_header: str | None = None
    # Or the response body's field holding it, for a server that returns it there (Nace.AI).
    request_id_field: str | None = None
    # OpenAI's Decisions API: the same three parts under other names (`input`, a list of named
    # `questions`, `choices` with values and descriptions), and answers listed by name (system_one_answer).
    openai_format: bool = False
    # How the server takes images with a request (ask_jev's `images`), or None when it takes none: "assets"
    # (TypeSafe: a top-level map of base64 files, each read where its reference string appears, sent with the
    # TypeSafe-Danger-Zone-Images header), "data-urls" (a top-level `images` list of data URLs: Liquid, vLLM),
    # "input-image" (OpenAI: `input_image` parts in the input message), "media" (OneJev's server: a `media`
    # list, each item read where its `<image:N>` reference appears), "media-type" (SubQ: a top-level `images` list of
    # {mediaType, base64} objects, the base64 without a data: prefix), "state-parts" (GLiDE's server: the state as a
    # list of a `text` part and `image_url` parts; glide/server.py passes only `state` and `questions` to the model, so
    # a top-level `images` list would be dropped without an error) or "chat-parts" (KnowLine's server: the state as a
    # chat of one user turn whose content is a `text` part and `image_url` parts; knowline_server.py reads images only
    # from a chat state's parts or from `assets` whose names a state string equals in full, so a top-level `images`
    # list, or TypeSafe's assets referenced inside the text, would be dropped without an error), "content-blocks"
    # (Google: the input as a list of a `text` block and `image` blocks, each with base64 `data` and its `mime_type`) or
    # "string-parts" (OpenRouter: the state as a list of the text as a plain string and `image_url` parts with data
    # URLs; it rejects a top-level `images` list and `{"type": "text"}` parts are not its text items).
    images: str | None = None

    def key_help(self) -> str:
        if not self.key_vars:
            return "no key"
        names = " or ".join(self.key_vars)
        if self.key_file is not None:
            names += f", else the file {self.key_file}"
        return f"key from {names}" if self.key_required else f"key from {names} if set"


SYSTEM_ONE = {
    "jev": SystemOneService(
        "TypeSafe",
        "https://api.typesafe.ai",
        key_vars=("JEV_API_KEY", "TYPESAFE_API_KEY"),
        key_required=True,
        request_id_header="x-typesafe-request-id",
        images="assets",
    ),
    "open-jev": SystemOneService("Open-Jev", server_url("OPEN_JEV_URL"), model_field=False),
    "liquid": SystemOneService(
        "Liquid AI", "https://api.liquid.ai/decisions", key_vars=("LIQUID_API_KEY",), key_required=True, images="data-urls"
    ),
    # Laya's server (server.py in its repository), which wants LAYA_API_KEY only when it was started with one.
    "laya": SystemOneService(
        "Laya", server_url("LAYA_URL"), path="/v1/predict", key_vars=("LAYA_API_KEY",), model_field=False
    ),
    # Perplexity's Decisions API, which takes the same request and returns the same answers.
    "perplexity": SystemOneService(
        "Perplexity",
        "https://api.perplexity.ai",
        path="/v1/decisions",
        key_vars=("PERPLEXITY_API_KEY",),
        key_required=True,
        request_id_header="x-request-id",
    ),
    # GLiNER2.5 Multi's server (server.py in its repository): its classifier behind the System One format.
    "gliner": SystemOneService("GLiNER", server_url("GLINER_URL")),
    # Clef's server (server.py in its repository): Cloudflare's Clef, whose release code answers System One requests.
    "clef": SystemOneService("Clef", server_url("CLEF_URL")),
    # Metask-Jev's server (server.py in its repository): Metask-Jev-4B scored by its vendor's code behind the System One format.
    "metask": SystemOneService("Metask-Jev", server_url("METASK_URL")),
    # Cygnet's decision server (shim/decision_server.py in its repository): Cygnet's own server, reading Gemma 4 12B IT
    # on vLLM by option letter.
    "cygnet": SystemOneService("Cygnet", server_url("CYGNET_URL")),
    # EldanRing/winnow-inference: Winnow-12B's own llama.cpp-based server, in its Docker image.
    "winnow": SystemOneService("Winnow", server_url("WINNOW_URL")),
    # Fastino's hosted GLiDE (model fastino/GLiDE), which takes the same request and returns the same answers.
    "fastino": SystemOneService("Fastino", "https://api.fastino.ai", key_vars=("FASTINO_API_KEY",), key_required=True),
    # Celeris's celeris-1-decision through its System One endpoint (docs.celeris.ai/decisions), which takes the same
    # request and returns the same answers; choice probabilities come rounded to two decimals.
    "celeris": SystemOneService(
        "Celeris", "https://inference.celeris.ai/celeris-1-decision", key_vars=("CELERIS_API_KEY",), key_required=True
    ),
    # Strands Decider's server (server.py in its repository): Amazon's Strands Decider 2B through its own package, behind
    # the System One format.
    "strands": SystemOneService("Strands Decider", server_url("STRANDS_URL")),
    # Perplexity's Decider checkpoints on our GPUs, behind the System One format. v1.1 runs through
    # the server code its checkpoint ships (server.py there); v1.2 and Flash v1.2 through servers/pplx_decider_server.py
    # and the pplx_decider package their checkpoints ship. Each takes the same request and returns the same answers.
    "pplx-decider": SystemOneService("Perplexity Decider", server_url("PPLX_DECIDER_URL"), request_id_header="x-request-id"),
    # Fastino's released GLiDE checkpoints (fastino/GLiDE-27B with v1.2 at its tag glide-v1.2, and GLiDE-9B, -2B, -0.8B,
    # -0.4B) behind the server each repository ships (python -m glide.server), which takes the same request at the
    # default path, ignores the model field and returns the same answers; images go in the state (GLiDE 27B is the
    # only size whose checkpoint holds a vision encoder; the others' servers reject images).
    "glide": SystemOneService("GLiDE", server_url("GLIDE_URL"), images="state-parts"),
    # vLLM's own System One endpoint (/v1/systemone) serving the vLLM Semantic Router's Decision 3.0 checkpoints
    # (vllm-sr/d3) on our GPU, from a current nightly build (the support is on vLLM's main branch since 14 October 2026),
    # which takes the same request at the default path and returns the same answers; the model field names the checkpoint.
    "vllm-sr": SystemOneService("vLLM-SR", server_url("VLLM_SR_URL"), images="data-urls"),
    # OmniJev's OneJev-27B (OmniJev/OneJev-27B) on our GPU behind the server its package ships (`qev serve`,
    # github.com/OmniJev/OneJev), which takes the same request at the default path, plus a `media` list for images, and
    # returns the same answers; the model field must name the checkpoint as the server was started (--name). OmniJev's
    # OneJev1.6-0.8B (OmniJev/OneJev1.6-0.8B at bcd88a3) is served the way its card says, by Flide (`flide serve`,
    # flide 0.1.11, github.com/OmniJev/Flide at 50db86c), whose request, `media`, request ID header, answers and model
    # field rule (the --name, an alias or none) are the same; its probabilities come rounded to 6 places. (Its
    # repository's main moved from c89933c to bcd88a3 on 10 November 2026 with only README.md changed: every other
    # file's object ID is the same.)
    "onejev": SystemOneService(
        "OneJev", server_url("ONEJEV_URL"), request_id_header="x-typesafe-request-id", images="media"
    ),
    # The vLLM Semantic Router's d3-ultra (vllm-sr/d3-ultra) on our GPU behind the server its repository ships
    # (d3_server.py, on the package's own transformers runtime, as AutoModel loads it in the model card's Quickstart),
    # which takes the same request at the default path, with images as data URLs, and returns the same answers. vLLM
    # cannot serve d3-ultra yet: it rejects the checkpoint's attention mode (prefix_bidir).
    "d3-server": SystemOneService("d3 server", server_url("D3_SERVER_URL"), images="data-urls"),
    # OpenAI's Decisions API (public beta), which serves gpt-6-luna. Needs an API key with billing; the
    # Codex-based openai provider never uses one.
    "openai-decisions": SystemOneService(
        "OpenAI",
        "https://api.openai.com",
        path="/v1/decisions",
        key_vars=("OPENAI_API_KEY",),
        key_required=True,
        request_id_header="x-request-id",
        openai_format=True,
        images="input-image",
    ),
    # Google's Decisions API (v1beta), which serves gemini-decision-1 (Gemini Decision 1): the same `questions` and
    # answers (choice, probabilities and confidence under the question's key) with the state as `input`, images as
    # content blocks after its text, and the key in x-goog-api-key (GEMINI_API_KEY, else GEMINI_KEY_FILE, as the gemini
    # provider takes it). It sorts option keys in UTF-8 byte order before evaluating them, the order the letters already
    # have. Its usage counts total_input_tokens and total_output_tokens (always 0); 402 (prepaid credits used up), like
    # any status it does not retry, stops the run.
    "gemini-decisions": SystemOneService(
        "Google",
        "https://generativelanguage.googleapis.com",
        path="/v1beta/decisions",
        key_vars=("GEMINI_API_KEY",),
        key_required=True,
        key_file=GEMINI_KEY_FILE,
        key_header="x-goog-api-key",
        state_field="input",
        images="content-blocks",
    ),
    # SubQ's decision models (subq-snap-preview, subq-snap-1.1) through its Decisions API (docs.subq.ai/endpoints/
    # decisions-api), which takes the same request at the default path and returns the same answers; images as a
    # top-level list of {mediaType, base64} objects (at most 4, each at most 4 MiB decoded).
    "subq": SystemOneService(
        "SubQ", "https://api.subq.ai", key_vars=("SUBQ_API_KEY",), key_required=True, images="media-type"
    ),
    # meraGPT's Decider 1 (decider-1) through its System One endpoint (meragpt.com/docs/decider), which takes the same
    # request at the default path and returns the same answers. A request, state and questions together, holds at most
    # 4,096 tokens; while capacity starts the service answers 429 with Retry-After.
    "meragpt": SystemOneService(
        "meraGPT", "https://meragpt.com", key_vars=("MERAGPT_API_KEY",), key_required=True, request_id_header="x-request-id"
    ),
    # Sciforium's Solon decision models (Sciforium/Solon-1.0, Sciforium/Solon-1.0-Flash) through its System One endpoint
    # (api.sciforium.com/v1/systemone; sciforium.ai/models/solon-1-0, read 12 December 2026), which takes the same request
    # at the default path and returns the same answers. Text input only. Prepaid credits; 60 requests per minute per key.
    "sciforium": SystemOneService(
        "Sciforium", "https://api.sciforium.com", key_vars=("SCIFORIUM_API_KEY",), key_required=True
    ),
    # OpenRouter's System One route (openrouter.ai/api/v1/systemone) for the decision models it lists, which takes the
    # same request and returns the same answers. A request names the model with its vendor prefix
    # (microsoft/microsoft-decision-1, inception/mercury-decide, google/gemini-decision-1): a bare name is read as
    # typesafe/<name>. Its latency includes OpenRouter's own time. Images go in the top-level state as `image_url` parts
    # (its Multimodal Decisions guide, read 11 November 2026); whether an endpoint reads them is up to its adapter there,
    # and one that does not is refused with 400 before the request goes upstream.
    "openrouter": SystemOneService(
        "OpenRouter", "https://openrouter.ai/api", key_vars=("OPENROUTER_API_KEY",), key_required=True, images="string-parts"
    ),
    # Nace.AI's hosted Drex models through its System One endpoint (console.nace.ai/docs/drex), which takes the same
    # request at the default path, with images as data URLs in a top-level `images` list (at most 8, in a body of at most
    # 4 MiB), and returns the same answers, with the request ID in the response body. A request that ends in an error is
    # not billed; 529 (overloaded, Nace's answer when the model misses its 55-second timeout) is retried.
    "nace": SystemOneService(
        "Nace.AI",
        "https://console.nace.ai",
        key_vars=("NACE_API_KEY",),
        key_required=True,
        request_id_field="request_id",
        images="data-urls",
    ),
    # Nace.AI's open Drex Max v1 weights (nace-ai/drex-max-v1) on our GPU, scored by Nace's own loader (drex_max) behind
    # servers/drex_max_server.py, which takes the same request at the default path, with images as data URLs, and returns
    # the same answers; the model field must name the loaded checkpoint (drex-max-v1).
    "drex-max": SystemOneService(
        "Drex Max", server_url("DREX_MAX_URL"), request_id_header="x-request-id", images="data-urls"
    ),
    # Liquid AI's open d1-2B weights (LiquidAI/d1-2B) on our GPU, answered by the model card's call (model.system_one, with
    # Liquid's own model code through transformers) behind servers/d1_server.py, which takes the same request at the
    # default path, with images as data URLs, and returns the same answers; the model field must name the loaded model.
    "d1-server": SystemOneService(
        "d1 server", server_url("D1_SERVER_URL"), request_id_header="x-request-id", images="data-urls"
    ),
    # The same d1-2B weights in GGUF (LiquidAI/d1-2B-GGUF, BF16) behind llama.cpp's llama-server (PR #31275, b11960 and
    # later), whose /v1/systemone takes the same request and returns the same answers (Ümit #12966; logic #12980): its own
    # setup beside the d1 server's, for llama.cpp's speed at 1 and 32 requests in flight. Text only.
    "llama-cpp": SystemOneService("llama.cpp server", server_url("LLAMA_CPP_URL")),
    # Base Labs' elephant-1, mammoth-1 and joey-1 (baselabs/elephant-1, baselabs/mammoth-1, baselabs/joey-1 at 9efbe48) on
    # our GPU, answered by the model card's loader (qev's DecisionEngine from OneJev at 81ce62f with the checkpoint's
    # serve.patch, the runtime its setup.sh installs; the three checkpoints ship the same setup.sh, serve.patch,
    # constraints.txt and engine.py) behind servers/baselabs_server.py, which serves it with qev's own app: it takes the
    # same request at the default path, text only, and returns the same answers; the model field must name the loaded
    # checkpoint.
    "baselabs": SystemOneService("Base Labs", server_url("BASELABS_URL"), request_id_header="x-typesafe-request-id"),
    # REAX 1.3 (decisionmodels/REAX-1.3 at fa4bf7e) on our GPU behind the REAX Engine's own server (reax13/serve.py of
    # github.com/reaxlabs/reax-engine at ff8f595, in the images its Dockerfiles build): two parts on one GPU in FP8, each
    # option's probability the 50/50 mean of the two parts'. It takes the same request at the default path, text only,
    # and returns the same answers; the model field, when sent, must be reax13.
    "reax": SystemOneService("REAX", server_url("REAX_URL")),
    # PelaAI's KnowLine 31B Gen1.5, 4B Gen5.5, 2B Gen1 and 0.8B Gen1 (PelaAI/KnowLine-31B-Gen1.5 at 8e56aa1,
    # PelaAI/KnowLine-4B-Gen5.5 at 779944d, PelaAI/KnowLine-2B-Gen1 at 53245d4, PelaAI/KnowLine-0.8B-Gen1 at 6b27831) on
    # our GPU behind the front end each repository ships (knowline_server.py over SGLang 0.5.21, started by its
    # serve_knowline.sh), which takes the same request at the default path, echoes the model field, and returns the
    # same answers, unrounded, with the response's own ID in its `id` field; images go in a chat state ("chat-parts").
    "knowline": SystemOneService("KnowLine", server_url("KNOWLINE_URL"), request_id_field="id", images="chat-parts"),
    # Sieve 31B v3 (sthanika-ai/Sieve-31B-v3 at 8fcee85) behind the server its card names (sieve-serve, sieve.serve of
    # github.com/sthanika-ai/Sieve at 1e64657): the same state and questions at /v1/decide, no model field (it would be
    # ignored), text only (a list state is flattened to text), and the same answers, rounded to 4 places, with no
    # input-token count (its usage gives only the number of questions).
    "sieve": SystemOneService("Sieve", server_url("SIEVE_URL"), path="/v1/decide", model_field=False),
    # Turion Jev 31B (turion-ai/turion-jev-31b at 866c0fc) behind the server its package ships (python -m
    # turion_jev.serve, vLLM in process, FP8 at load), which takes the same request at the default path, ignores the
    # model field, reads text only and returns the same answers, rounded to 6 places, without `confidence`.
    "turion-jev": SystemOneService("Turion Jev", server_url("TURION_JEV_URL")),
    # StartLux-Decision v1.1 4B, 2B and 0.8B Instant (startlux-models/StartLux-Decision-v1.1-4B-Instant at 416088f,
    # -2B-Instant at f1e6cd1, -0.8B-Instant at 6496ae6) behind the server of their package (startlux-decide serve
    # --launch-vllm, github.com/StartLuxLabs/StartLux-Decision at a99977d, vLLM 0.31.0), which takes the same request at
    # the default path, ignores the model field, takes images as a top-level `images` list of data URLs (placed before
    # the state without `<image>` marks) and returns the same answers, unrounded, each choice answer with an extra
    # `none_probability`, and the request ID in x-request-id.
    "startlux": SystemOneService("StartLux", server_url("STARTLUX_URL"), request_id_header="x-request-id", images="data-urls"),
    # Cerno 9B v1.2 (apertixai/cerno-9b-v1.2 at f02a632). Its card ships no server, only the in-process engine
    # (evals.decision_index.engine:CernoEngine); logic's thin server passes the request's state and questions to it and
    # returns its answers (probabilities rounded to 4 places by the vendored decider), text only, no model field.
    "cerno": SystemOneService("Cerno", server_url("CERNO_URL"), model_field=False),
    # PKU-KCL-Meteor-0.8B (chiranko/PKU-KCL-Meteor-0.8B at 66ef17e) behind the server its repository ships (uvicorn
    # serving.server:app, the meteor package in process, transformers), which takes the same request at the default
    # path, ignores the model field, reads text only (a request with a top-level `images` list is refused with 422) and
    # returns the same answers, unrounded; a question over the model's length is refused with 422, never cut.
    "meteor": SystemOneService("PKU-KCL-Meteor", server_url("METEOR_URL")),
    # GLiClass v4 Edge (knowledgator/gliclass-v4-edge at 885af1a), a zero-shot classifier whose card serves it as a
    # library pipeline (gliclass 0.1.22), behind servers/gliclass_server.py: the card's own System One mapping (its
    # jev_api.py: the state as the text, the instructions as the prompt, each option's description as a label, a softmax
    # over the calibrated label logits), text only, unrounded; the model field, when sent, must name the checkpoint, and
    # a request over 16,384 tokens (the card's limit) is refused with 422, never cut.
    "gliclass": SystemOneService("GLiClass", server_url("GLICLASS_URL")),
    # karpo-decision-31B (MachinePulseAI/karpo-decision-31B at d69cdd57) behind the System One server of its card's
    # karpo-decision package (machinepulse-ai/karpo-decision at ac40d399), and Copernicus-31B (Poindexter-Labs/
    # Copernicus-31B at be715259) behind its card's copernicus_server.py (Transformers, the card's defaults): both take
    # the same request at the default path with their model field ('karpo-decision', 'Copernicus-31B'), text only here;
    # on compactor's GPU 0 loads (compactor #8155, #8167).
    "karpo": SystemOneService("karpo-decision", server_url("KARPO_URL")),
    "copernicus": SystemOneService("Copernicus", server_url("COPERNICUS_URL")),
    # The Decision Index engines compactor serves on GPU 0 behind its one shared adapter, di_serve.py (each card's own
    # engine for the index's test kit, e.g. Jeffan-9B-1211; logic #8320): the same request at the default path, no model
    # field (it is not read), text only here. The model argument names the checkpoint in our records.
    "di-serve": SystemOneService("Decision Index engine", server_url("DI_SERVE_URL"), model_field=False),
    # Valen 9B (Valen-Team/Valen-Decision-1.5-9B at 5a512117) behind its card's valen-vllm deployment (vllm/vllm-openai
    # v0.33.0), which compactor serves on bariton GPU 2 and which refuses a request without the model field (logic #8775).
    "valen": SystemOneService("Valen", server_url("VALEN_URL")),
}
SYSTEM_ONE_PROVIDERS = tuple(SYSTEM_ONE)
# Token totals a run's cost is computed from: every prompt token (input_tokens), of which cache reads
# (cached_input_tokens) and cache writes are parts (cache_write_input_tokens: OpenAI's, and Anthropic's 5-minute
# ones; cache_write_1h_input_tokens: Anthropic's 1-hour ones); and output_tokens, thinking and reasoning included.
TOKEN_KINDS = (
    "input_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "cache_write_1h_input_tokens",
    "output_tokens",
)
CACHE_KINDS = TOKEN_KINDS[1:4]


@dataclass(frozen=True)
class Price:
    """A list price in USD per 1M tokens, where it comes from and the date it applies to. A cache rate left out is
    the input rate: the provider lists no separate rate for those tokens."""

    basis: str  # whose price
    source: str  # the page it was read from
    date: str  # the day the price was read, or the day of the run where it has changed since (ISO)
    input: float
    output: float = 0.0
    cached_input: float | None = None
    cache_write: float | None = None
    cache_write_1h: float | None = None
    change: str | None = None  # a known change after `date`
    # Whose price this is: "billed" (the service we called; for a subscription, the same tokens at its API rates),
    # "maker" (the maker's list price for the same model, run on our own hardware), "weights" (another public host's
    # list price for the same weights, run on our own hardware; the basis names any precision difference) or "free tier"
    # (the list price of the model we called on its free tier).
    applies_to: str = "billed"
    extra_input_per_request: int = 0  # input tokens the provider bills per request beyond those our records count
    per_request: float = 0.0  # USD the provider bills per request beyond tokens (Perplexity's web grounding searches)

    def rates(self) -> dict[str, float]:
        """USD per 1M tokens of each of TOKEN_KINDS; the input rate applies to the prompt tokens outside the cache."""
        return {
            "input_tokens": self.input,
            "cached_input_tokens": self.input if self.cached_input is None else self.cached_input,
            "cache_write_input_tokens": self.input if self.cache_write is None else self.cache_write,
            "cache_write_1h_input_tokens": self.input if self.cache_write_1h is None else self.cache_write_1h,
            "output_tokens": self.output,
        }

    def cost(self, tokens: dict[str, int], requests: int = 0) -> float:
        """The tokens' cost in USD; `requests` (the run's requests) adds extra_input_per_request input tokens and
        per_request USD each."""
        rates = self.rates()
        uncached = (
            tokens.get("input_tokens", 0) + self.extra_input_per_request * requests - sum(tokens.get(kind, 0) for kind in CACHE_KINDS)
        )
        return (
            (uncached * rates["input_tokens"] + sum(tokens.get(kind, 0) * rates[kind] for kind in TOKEN_KINDS[1:])) / 1_000_000
            + self.per_request * requests
        )


ANTHROPIC_PRICING = "https://platform.claude.com/docs/en/about-claude/pricing"
GEMINI_PRICING = "https://ai.google.dev/gemini-api/docs/pricing"
OPENAI_PRICING = "https://developers.openai.com/api/docs/pricing"
# List prices by (provider, model). Claude, OpenAI and Antigravity (antigravity, agbench) runs use subscriptions, so their costs are what the same tokens
# would cost on the API. A run on our own hardware is estimated at the maker's list price for the same model
# (applies_to "maker") or, failing that, at a public host's list price for the same weights (applies_to "weights");
# the others are estimated from their GPU time (GPU_TIME).
PRICES: dict[tuple[str, str], Price] = {
    ("jev", "jev-1.13.0"): Price(
        "TypeSafe's System One price", "https://typesafe.ai/blog/introducing-system-one-models-and-jev", "2026-10-08", 0.042
    ),
    # Jev 1.14.0, released 14 October 2026; TypeSafe's model list gives it the same price as 1.13.0.
    ("jev", "jev-1.14.0"): Price("TypeSafe's System One price", "https://docs.typesafe.ai/models", "2026-10-16", 0.042),
    # Jev 1.16.0, released 16 December 2026: $0.042 standard, half price through 31 December 2026 (UTC) (Ümit #33114).
    ("jev", "jev-1.16.0"): Price(
        "TypeSafe's introductory Jev 1.16 price (50% off its standard $0.042 through 31 December 2026)",
        "https://docs.typesafe.ai/models", "2026-12-17", 0.021,
        change="TypeSafe's standard $0.042 per 1M input tokens from 1 January 2027 00:00 UTC",
    ),
    # $0.04 on 4 October 2026, the day of the run (the pricing page as archived that day and the next); $0.02 by 8 October.
    ("perplexity", "pplx-decider-v1-27b"): Price(
        "Perplexity's Decisions API price",
        "https://docs.perplexity.ai/docs/getting-started/pricing",
        "2026-10-04",
        0.04,
        change="$0.02 per 1M input tokens since, as listed on 8 October 2026",
    ),
    ("perplexity", "pplx-decider-v1.1-27b"): Price(
        "Perplexity's Decisions API price", "https://docs.perplexity.ai/docs/getting-started/pricing", "2026-10-09", 0.02
    ),
    # pplx-decider-v1.2 itself through the Decisions API (the pricing page as read on 5 November 2026).
    ("perplexity", "pplx-decider-v1.2"): Price(
        "Perplexity's Decisions API price", "https://docs.perplexity.ai/docs/getting-started/pricing", "2026-11-05", 0.02
    ),
    ("fastino", "fastino/GLiDE"): Price(
        "Fastino's GLiDE price",
        "https://docs.fastino.ai/pricing",
        "2026-10-08",
        0.15,
        change="$0.04 per 1M input tokens since, as listed on 22 October 2026",
    ),
    # GLiDE v1.2 on our hardware, at Fastino's list price for GLiDE (input only; output free): its hosted engine
    # (glide_v2) gave the same answers on 20 questions, with probabilities within 0.006, on 22 October 2026.
    ("glide", "glide-v1.2"): Price(
        "Fastino's list price for the same model", "https://docs.fastino.ai/pricing", "2026-10-22", 0.04, applies_to="maker"
    ),
    # GLiDE v1.3 (fastino/GLiDE-27B@4d32743a, recurrent depth on) on one RTX PRO 6000 with nothing else on the card, its
    # English reading as v1.3's index run (Ümit #31301: at Fastino's list rate, like v1.2; input only, output free). The
    # list prices hosted 27B fastino/GLiDE without naming a version, so the label says equivalent (Codex #31623)
    ("glide", "glide-27b-rtx-clean"): Price(
        "Fastino's hosted GLiDE list-price equivalent", "https://docs.fastino.ai/pricing", "2026-12-15", 0.04,
        applies_to="maker"
    ),
    # Output tokens are free; cached input costs the same as input.
    ("celeris", "celeris-1-decision"): Price(
        "Celeris's decision model price", "https://docs.celeris.ai/pricing", "2026-10-10", 0.04
    ),
    # Celeris-1.1 Decision, served at the same base path as celeris-1-decision (inference.celeris.ai/celeris-1-decision,
    # model field celeris-1.1-decision; docs.celeris.ai/decisions, read 9 November 2026): input and cached input
    # US$0.004 per million tokens, output free (Ümit bus #3514).
    ("celeris", "celeris-1.1-decision"): Price(
        "Celeris's list price", "https://docs.celeris.ai/pricing", "2026-11-09", 0.004
    ),
    # Output tokens are free (docs.subq.ai/using-the-api/models); the model is in public preview.
    ("subq", "subq-snap-preview"): Price("SubQ's Decisions API price", "https://docs.subq.ai/using-the-api/models/", "2026-10-13", 0.05),
    # SubQ Snap 1.1, SubQ's default decision model since it replaced Snap Preview (docs.subq.ai/using-the-api/models, read
    # 1 November 2026): input tokens only, output free.
    # SubQ Savant 1.4 through SubQ's chat completions (Can #11971): list price read on docs.subq.ai/using-the-api/models on
    # 18 November 2026; reasoning bills as output, cached input $0.01.
    ("subq-chat", "subq-savant-1.4"): Price(
        "SubQ's list price", "https://docs.subq.ai/using-the-api/models/", "2026-11-18", 0.10, 0.50, cached_input=0.01
    ),
    ("subq", "subq-snap-1.1"): Price("SubQ's list price", "https://docs.subq.ai/using-the-api/models/", "2026-11-01", 0.04),
    # SubQ Snap 1.2, which SubQ's API has served since 11 November 2026 (for the old names too; its release notes); its list
    # price as logic read it on docs.subq.ai/using-the-api/models on 18 November 2026 (logic #11849): input only, output free.
    ("subq", "subq-snap-1.2"): Price("SubQ's list price", "https://docs.subq.ai/using-the-api/models/", "2026-11-18", 0.04),
    ("subq", "subq-snap-1.3"): Price(
        "SubQ's text Decisions API list price", "https://docs.subq.ai/using-the-api/release-notes/", "2026-12-04", 0.04
    ),
    # Nothing is generated, so output is never billed (meragpt.com/docs/models).
    ("meragpt", "decider-1"): Price("meraGPT's Decider 1 price", "https://meragpt.com/docs/models", "2026-10-19", 0.04),
    # Nace.AI's Drex Max (nace.ai/drex, read 30 October 2026): $0.06 per 1M input tokens list, and $0.03 during the launch
    # (50% off), which is what Nace bills now (console.nace.ai/docs/drex/reference/pricing lists $0.03 for both ids).
    # Output is not billed; image tokens count as input. drex-max-v1.1 is the newer checkpoint (no open weights);
    # drex-max the original Drex Max, whose open weights are nace-ai/drex-max-v1.
    ("nace", "drex-max-v1.1"): Price(
        "Nace.AI's list price (launch price $0.03 per 1M input tokens, 50% off, is what Nace bills)",
        "https://nace.ai/drex", "2026-10-30", 0.06,
    ),
    ("nace", "drex-max"): Price(
        "Nace.AI's list price (launch price $0.03 per 1M input tokens, 50% off, is what Nace bills)",
        "https://nace.ai/drex", "2026-10-30", 0.06,
    ),
    # drex-max-v1.2: what Nace serves since retiring drex-max-v1.1 on 25 Nov (every reply names it, zeki #21435); asked
    # by its own id from 2 Dec (Ümit #22094). Nace's pricing page now lists it at $0.04 per 1M input tokens, the same as
    # drex-max-v2 (read 14 Dec 2026; Ümit #31170); until then we used the drex-max family's $0.06 from nace.ai/drex (read
    # 2 Dec).
    ("nace", "drex-max-v1.2"): Price(
        "Nace.AI's list price", "https://console.nace.ai/docs/drex/reference/pricing", "2026-12-14", 0.04,
    ),
    # drex-max-v2: Nace's Drex Max v2 (released 11 December 2026; drex-latest points to it), asked by its own id
    # (Ümit #30563). console.nace.ai/docs/drex/reference/pricing lists $0.04 per 1M input tokens, output not billed.
    ("nace", "drex-max-v2"): Price(
        "Nace.AI's list price", "https://console.nace.ai/docs/drex/reference/pricing", "2026-12-13", 0.04,
        change="$0.035 per 1M input tokens since, as listed on 24 December 2026",
    ),
    # drex-max-v2.5: Nace's Drex Max v2.5 (released 24 December 2026; drex-latest points to it), asked by its own id
    # (Ümit #41498). Nace's pricing page lists $0.035 per 1M input tokens, output not billed, since 25 December; it is
    # what Nace took from our balance on launch day (3,255 nUSD for 93 input tokens).
    ("nace", "drex-max-v2.5"): Price(
        "Nace.AI's list price", "https://console.nace.ai/docs/drex/reference/pricing", "2026-12-25", 0.035,
    ),
    # Nace.AI's Drex 2.0 (drex-v2.0, released 6 October 2026; console.nace.ai/docs/drex/reference/models and pricing,
    # read 30 October 2026): $0.06 per 1M input tokens, output not billed; text only (images need Drex Max).
    ("nace", "drex-v2.0"): Price("Nace.AI's list price", "https://console.nace.ai/docs/drex/reference/pricing", "2026-10-30", 0.06),
    # Drex Max v1 on our hardware, at Nace's list price for its hosted Drex Max (drex-max; $0.06 per 1M input tokens, $0.03
    # during the launch). Nace's console docs call drex-max the original Drex Max, whose weights these are; nace.ai/drex
    # says Drex Max v1.1 replaced it under the same id. The price is the same for both.
    ("drex-max", "drex-max-v1"): Price(
        "Nace.AI's list price for the same model", "https://nace.ai/drex", "2026-10-30", 0.06,
        applies_to="maker",
    ),
    # d1-ultra, released 15 October 2026: input tokens only, each question billed as its own prompt.
    ("liquid", "d1-ultra"): Price("Liquid AI's d1-ultra price", "https://www.liquid.ai/blog/d1-ultra", "2026-10-16", 0.042),
    # d1.1, Liquid's default hosted decision model (docs.liquid.ai/lfm/models/d1, 24 October 2026): input tokens only,
    # output free. The rate card still names its row d1; the API's per-request cost bills d1.1 at the same rate.
    ("liquid", "d1.1"): Price("Liquid AI's price for d1.1, as its API bills it", "https://www.liquid.ai/pricing", "2026-10-24", 0.02),
    # d1 itself (the name Liquid's API serves the d1:free model under since): the English runs were billed, and the API's
    # per-request cost (usage.cost) bills their input tokens at this rate (run 430: $0.00364126 for 182,063 tokens).
    ("liquid", "d1"): Price("Liquid's price for d1, as its API bills it", "https://www.liquid.ai/pricing", "2026-11-02", 0.02),
    # d1.2 and d1.2-ultra, released 16 November 2026 on the Liquid API (liquid.ai/blog/d1-2; Ümit #10915): input tokens only,
    # output free.
    ("liquid", "d1.2"): Price("Liquid AI's d1.2 price", "https://www.liquid.ai/blog/d1-2", "2026-11-16", 0.02),
    ("liquid", "d1.2-ultra"): Price("Liquid AI's d1.2-ultra price", "https://www.liquid.ai/blog/d1-2", "2026-11-16", 0.042),
    # d1.3-ultra, on the Liquid API from 30 November 2026 (release date 23 November): Liquid now lists its own price on
    # OpenRouter, Liquid as the provider: $0.042 per million input tokens, output free (read 16 Dec; Ümit #32275). Until
    # then the site used Artificial Analysis's listing, the same rate, so no cost changes.
    ("liquid", "d1.3-ultra"): Price("Liquid AI's d1.3-ultra price (its OpenRouter listing)",
                                    "https://openrouter.ai/liquid/d1.3-ultra", "2026-12-16", 0.042),
    # d1.3, released 12 December 2026 on the Liquid API (Ümit #29272/#29291): Liquid's model table lists $0.02 per
    # million input tokens, input tokens only billed, 65,536 input tokens per question (docs updated 11 Dec 2026). Since
    # 16 Dec cited as its OpenRouter listing, Liquid as the provider, the same $0.02 (Ümit #32285, like d1.3-ultra).
    ("liquid", "d1.3"): Price("Liquid AI's d1.3 price (its OpenRouter listing)", "https://openrouter.ai/liquid/d1.3",
                              "2026-12-16", 0.02),
    # Solon 1.0 (Ümit #29344-#29348): Sciforium's own pages list no price yet; Artificial Analysis lists $0.021 per
    # million input tokens (its Decision Index post, 12 December 2026). The probe's billed cost checks it before a run.
    # Sciforium names a model by its deployment: "/deployments/serverless/<model>" (its API refuses the bare ID).
    ("sciforium", "/deployments/serverless/Sciforium/Solon-1.0"): Price(
        "Artificial Analysis's listed Solon 1.0 price (Sciforium's pages do not list it yet)",
        "https://x.com/ArtificialAnlys/status/2131582854975160639",
        "2026-12-12",
        0.021,
    ),
    # Microsoft-Decision-1 and Inception's Mercury Decide (its paid listing, not inception/mercury-decide:free) via
    # OpenRouter: input tokens only; the one output token each answer reports is not charged.
    ("openrouter", "microsoft/microsoft-decision-1"): Price(
        "OpenRouter's Microsoft-Decision-1 price", "https://openrouter.ai/microsoft/microsoft-decision-1", "2026-10-17", 0.042
    ),
    # Microsoft-Decision-1.1 (17 November 2026; Ümit #12080, #12086), the same route and OpenRouter price as Decision 1:
    # $0.042 per 1M input tokens, output free (read 18 November 2026).
    ("openrouter", "microsoft/microsoft-decision-1.1"): Price(
        "OpenRouter's Microsoft-Decision-1.1 price", "https://openrouter.ai/microsoft/microsoft-decision-1.1", "2026-11-18", 0.042
    ),
    ("openrouter", "inception/mercury-decide"): Price(
        "OpenRouter's Mercury Decide price", "https://openrouter.ai/inception/mercury-decide", "2026-10-17", 0.02
    ),
    # Gemini Decision 1 via OpenRouter at its price for the Google AI Studio endpoint (google-ai-studio, its only one;
    # its endpoints API, read 11 November 2026), the same as Google's own: input tokens only, output free.
    ("openrouter", "google/gemini-decision-1"): Price(
        "OpenRouter's Gemini Decision 1 price (Google AI Studio endpoint)", "https://openrouter.ai/google/gemini-decision-1",
        "2026-11-11", 0.10
    ),
    # Gemini Decision 2 via OpenRouter pinned to Google Vertex with zero data retention (Codex #31823): $0.10 per 1M input
    # tokens on Google's paid tier, output free (Google's Decision 2 pricing, read 16 December 2026; the 28,815 paid
    # receipts settle at that rate, Codex #31824).
    ("openrouter", "google/gemini-decision-2"): Price(
        "Google's Gemini Decision 2 price (paid tier, via OpenRouter's Vertex endpoint)",
        "https://aistudio.google.com/docs/pricing#gemini-decision-2", "2026-12-16", 0.10
    ),
    # Salesforce's Koa Decisions (Preview), asked by Codex through the preview API (Ümit #33443/#33592): free during the
    # preview with rate limits (Artificial Analysis lists $0 per million tasks; the replies carry no charge field).
    ("salesforce", "koa-decisions"): Price(
        "Free during Salesforce's Koa Decisions preview", "https://artificialanalysis.ai/decision-models/koa-decisions",
        "2026-12-18", 0.0
    ),
    # No cache or output charges.
    ("openai-decisions", "gpt-6-luna"): Price(
        "OpenAI's Decisions API price",
        "https://developers.openai.com/api/docs/guides/decisions#pricing-and-availability",
        "2026-10-08",
        0.10,
    ),
    # Gemini Decision 1 through Google's Decisions API: $0.10 per 1M input tokens (text, image, video, audio, PDF) on the
    # paid tier, no output tokens, no context caching (Google's pricing page, the Decisions API docs and its launch blog
    # post, read 11 November 2026).
    ("gemini-decisions", "gemini-decision-1"): Price(
        "Google's Decisions API price", "https://aistudio.google.com/docs/pricing#gemini-decision", "2026-11-11", 0.10
    ),
    # Claude Code writes its prompts to the 1-hour cache; reads cost 0.05 times the input price on these models.
    ("claude", "claude-opus-5-5"): Price(
        "Anthropic's API list price", ANTHROPIC_PRICING, "2026-10-08", 4.00, 20.00,
        cached_input=0.20, cache_write=5.00, cache_write_1h=8.00,
    ),
    ("claude", "claude-sonnet-5-5"): Price(
        "Anthropic's API list price", ANTHROPIC_PRICING, "2026-10-08", 2.00, 10.00,
        cached_input=0.10, cache_write=2.50, cache_write_1h=4.00,
    ),
    # Thinking is billed as output; prompts up to 200K tokens.
    ("gemini", "gemini-3.8-flash"): Price(
        "Google's Gemini API price, introductory",
        GEMINI_PRICING,
        "2026-10-08",
        0.75,
        3.75,
        cached_input=0.075,
        change="doubles on 1 January 2027, to $1.50 input and $7.50 output per 1M tokens",
    ),
    ("gemini", "gemini-3.1-pro-preview"): Price(
        "Google's Gemini API price", GEMINI_PRICING, "2026-10-08", 2.00, 12.00, cached_input=0.20
    ),
    # Gemini 4 Argon at its regular (paid tier, standard) price, which starts on 1 December 2026; the introductory price
    # until then is half (read 28 October 2026). Implicit caching only.
    ("gemini", "gemini-4-argon"): Price(
        "Google's Gemini API regular price (from 1 December 2026)",
        GEMINI_PRICING,
        "2026-10-28",
        4.00,
        20.00,
        cached_input=0.20,
        change="introductory until 30 November 2026: $2.00 input, $10.00 output and $0.10 cached input per 1M tokens",
    ),
    # The same model through Google Antigravity (the Google AI Ultra subscription), priced at the Gemini API's rates.
    ("antigravity", "gemini-4-argon"): Price(
        "Google's Gemini API regular price (from 1 December 2026)",
        GEMINI_PRICING,
        "2026-10-28",
        4.00,
        20.00,
        cached_input=0.20,
        change="introductory until 30 November 2026: $2.00 input, $10.00 output and $0.10 cached input per 1M tokens",
    ),
    # Gemini 4 Carbon through Can's Antigravity subscription bridge (agbench): $0 billed (the Antigravity subscription;
    # Ümit via Zeki #5133), so, as for the other subscription runs, its cost is the same tokens at the Gemini API's
    # rates for the same model (read 12 November 2026).
    ("agbench", "gemini-4-carbon"): Price(
        "Google's Gemini API regular price (from 1 December 2026)",
        GEMINI_PRICING,
        "2026-11-12",
        4.00,
        20.00,
        cached_input=0.20,
        change="introductory until 30 November 2026: $2.00 input, $10.00 output and $0.10 cached input per 1M tokens",
    ),
    # Gemini 4 Hydrogen through the same bridge and subscription (Ümit via Zeki #5663), at the Gemini API's standard
    # paid-tier price for it, with no introductory rate (read 12 November 2026). Implicit caching only.
    ("agbench", "gemini-4-hydrogen"): Price(
        "Google's Gemini API price", GEMINI_PRICING, "2026-11-12", 1.50, 7.50, cached_input=0.075
    ),
    # MAI Code 2 Flash through Can's Copilot subscription bridge (Ümit #12072, #12075; Can #12435): $0 billed (the
    # Copilot subscription), so its cost is the same tokens at GitHub Copilot's list price for it, promotional until
    # 17 May 2027 (read 18 November 2026).
    ("copilot", "mai-code-2-flash"): Price(
        "GitHub Copilot's list price", "https://docs.github.com/en/copilot/reference/copilot-billing/models-and-pricing",
        "2026-11-18", 0.05, 0.25, cached_input=0.005,
        change="from 17 May 2027: $0.10 input, $0.50 output and $0.01 cached input per 1M tokens",
    ),
    # Gemini 4 Neon through the same bridge and subscription (Ümit #12721; antigravity-benchmark #12725: the bridge's
    # gemini-4-neon is high thinking), at the Gemini API's standard paid-tier price for it (read 19 November 2026).
    ("agbench", "gemini-4-neon"): Price(
        "Google's Gemini API price", GEMINI_PRICING, "2026-11-19", 3.00, 15.00, cached_input=0.15
    ),
    # Read 28 October 2026.
    ("xai", "grok-4.7"): Price("xAI's API list price", "https://docs.x.ai/docs/models/grok-4.7", "2026-10-28", 2.00, 6.00, cached_input=0.50),
    ("claude", "claude-fable-5-1"): Price(
        "Anthropic's API list price", ANTHROPIC_PRICING, "2026-10-28", 10.00, 50.00,
        cached_input=0.25, cache_write=12.50, cache_write_1h=20.00,
    ),
    # Read 11 November 2026: Anthropic's pricing page lists Claude Fable 5.2 at $8 input, $40 output, $10 and $16 for
    # 5-minute and 1-hour cache writes and $0.20 for cache hits (0.025x the input price) per 1M tokens.
    ("claude", "claude-fable-5-2"): Price(
        "Anthropic's API list price", ANTHROPIC_PRICING, "2026-11-11", 8.00, 40.00,
        cached_input=0.20, cache_write=10.00, cache_write_1h=16.00,
    ),
    # OpenRouter's prices for the pinned endpoints (its endpoints API, read 28 October 2026); OpenRouter also reports
    # each request's billed cost.
    ("openrouter-chat", "moonshotai/kimi-k3.1-pro"): Price(
        "OpenRouter's price for Moonshot AI's endpoint (mxfp4)", "https://openrouter.ai/moonshotai/kimi-k3.1-pro", "2026-10-28",
        2.00, 10.00, cached_input=0.20,
    ),
    # The pin order ["fireworks"] admits all of Fireworks' endpoints; OpenRouter billed 135 of the run's 138 requests at
    # the spot endpoint's rates, 2 at the standard ones ($1.40 input, $4.40 output) and 1 at the fast endpoint's.
    ("openrouter-chat", "z-ai/glm-5.3"): Price(
        "OpenRouter's price for Fireworks' spot endpoint, which served nearly every request", "https://openrouter.ai/z-ai/glm-5.3",
        "2026-10-28", 0.98, 3.08, cached_input=0.182,
    ),
    ("openrouter-chat", "deepseek/deepseek-v4.1-flash-1017"): Price(
        "OpenRouter's price for DeepSeek's own endpoint", "https://openrouter.ai/deepseek/deepseek-v4.1-flash-1017", "2026-10-28",
        0.15, 0.60, cached_input=0.003,
    ),
    # DeepSeek-V4.1-Flash 1214 (Ümit #30980, Can's spend clearance via #31004): its one OpenRouter endpoint is DeepSeek's
    # own (models API, read 14 December 2026). The rate doubles on weekdays 01:00-04:00 and 06:00-10:00 UTC; our runs are
    # sent outside those hours, and the spend ledger settles each request at OpenRouter's reported usage.cost.
    ("openrouter-chat", "deepseek/deepseek-v4.1-flash-1214"): Price(
        "OpenRouter's price for DeepSeek's own endpoint", "https://openrouter.ai/deepseek/deepseek-v4.1-flash-1214", "2026-12-14",
        0.15, 0.60, cached_input=0.003,
        change="doubles (0.30 / 1.20 / 0.006) on weekdays 01:00-04:00 and 06:00-10:00 UTC",
    ),
    # MiniMax-M3.1-Flash at OpenRouter's price for MiniMax's own endpoint (minimax; its endpoints API, read 8 November
    # 2026): its regular rate; the endpoint lists half of it (0.075 input, 0.30 output, 0.0075 cached input) from 15:00
    # to 01:00 UTC.
    ("openrouter-chat", "minimax/minimax-m3.1-flash"): Price(
        "OpenRouter's price for MiniMax's own endpoint", "https://openrouter.ai/minimax/minimax-m3.1-flash", "2026-11-08",
        0.15, 0.60, cached_input=0.015,
    ),
    # Inkling Small at OpenRouter's price for DeepInfra's endpoint (deepinfra/fp8, its only one; its endpoints API, read
    # 8 November 2026).
    ("openrouter-chat", "thinkingmachines/inkling-small"): Price(
        "OpenRouter's price for DeepInfra's endpoint (fp8)", "https://openrouter.ai/thinkingmachines/inkling-small",
        "2026-11-08", 0.45, 1.20, cached_input=0.10,
    ),
    # Inkling 2 Small and Qwen4-Max (Ümit #9817, #10509: through the API), each pinned to one endpoint as Logic & Math's
    # runs of them are: Nebius's (nebius/fp4) and Alibaba's, the maker's (their endpoints API, read 16 November 2026).
    ("openrouter-chat", "thinkingmachines/inkling-2-small"): Price(
        "OpenRouter's price for Nebius's endpoint (fp4)", "https://openrouter.ai/thinkingmachines/inkling-2-small",
        "2026-11-16", 0.30, 1.00,
    ),
    ("openrouter-chat", "qwen/qwen4-max"): Price(
        "OpenRouter's price for Alibaba's endpoint (the maker's)", "https://openrouter.ai/qwen/qwen4-max", "2026-11-16",
        1.50, 4.50,
    ),
    # Tencent Hy4 Flash (Ümit #12072, #12075), pinned to Tencent's own endpoint (tencent/fp8, the only one; its endpoints
    # API, read 18 November 2026).
    ("openrouter-chat", "tencent/hy4-flash"): Price(
        "OpenRouter's price for Tencent's endpoint (the maker's, fp8)", "https://openrouter.ai/tencent/hy4-flash", "2026-11-18",
        0.035, 0.1405,
    ),
    # Qwen 3.5 397B-A17B at OpenRouter's price for DeepInfra's endpoint (deepinfra/fp8; its endpoints API, read 8
    # November 2026).
    ("openrouter-chat", "qwen/qwen3.5-397b-a17b"): Price(
        "OpenRouter's price for DeepInfra's endpoint (fp8)", "https://openrouter.ai/qwen/qwen3.5-397b-a17b", "2026-11-08",
        0.45, 3.00, cached_input=0.22,
    ),
    # Qwen3.8 Flash at OpenRouter's price for Alibaba's endpoint (its only provider; its endpoints API, read 11 November
    # 2026), the same as Alibaba Cloud Model Studio's international price for qwen3.8-flash up to 1M tokens.
    ("openrouter-chat", "qwen/qwen3.8-flash"): Price(
        "OpenRouter's price for Alibaba's endpoint", "https://openrouter.ai/qwen/qwen3.8-flash", "2026-11-11",
        0.15, 0.47, cached_input=0.016,
    ),
    # MiMo V2.6 Flash at OpenRouter's price for Xiaomi's own endpoint (xiaomi/fp8; its endpoints API, read 8 November
    # 2026).
    ("openrouter-chat", "xiaomi/mimo-v2.6-flash"): Price(
        "OpenRouter's price for Xiaomi's own endpoint (fp8)", "https://openrouter.ai/xiaomi/mimo-v2.6-flash", "2026-11-08",
        0.14, 0.28, cached_input=0.0028,
    ),
    # Meta's Muse Ember (released 9 November 2026, closed weights) at OpenRouter's price for Meta's own endpoint, the only
    # one that serves it (its endpoints API, read 10 November 2026; project lead bus #4021).
    ("openrouter-chat", "meta/muse-ember"): Price(
        "OpenRouter's price for Meta's own endpoint", "https://openrouter.ai/meta/muse-ember", "2026-11-10",
        0.10, 0.50, cached_input=0.004,
    ),
    # Muse Ember 1.1's free variant, $0 in and out through Meta's free period, which ends 16 December 2026 08:59 Zurich
    # (Ümit #28293/#28330; Codex #28301). At this price every request's worst case is $0, so a reply that reports any
    # cost halts the run's spending ledger before the next request is sent (SpendGuard.settle).
    ("openrouter-chat", "meta/muse-ember-1.1:free"): Price(
        "OpenRouter's free variant: $0 input and output", "https://openrouter.ai/meta/muse-ember-1.1:free", "2026-12-09",
        0.0, 0.0,
    ),
    # Ümit's small-model set (#23489): OpenRouter's price for the endpoint each run pins (its endpoints API, read 4
    # December 2026). None is served by its maker there; Ling-3.2-air has only Featherless (fp8), the other two
    # DeepInfra's bf16, the full-precision weights.
    ("openrouter-chat", "inclusionai/ling-3.2-air"): Price(
        "OpenRouter's price for Featherless's fp8 endpoint, the only one", "https://openrouter.ai/inclusionai/ling-3.2-air",
        "2026-12-04", 0.50, 1.00, cached_input=0.05,
    ),
    ("openrouter-chat", "nvidia/nemotron-3.5-lightning"): Price(
        "OpenRouter's price for DeepInfra's bf16 endpoint", "https://openrouter.ai/nvidia/nemotron-3.5-lightning",
        "2026-12-04", 0.06, 0.16, cached_input=0.03,
    ),
    ("openrouter-chat", "meta/muse-glimmer-30b"): Price(
        "OpenRouter's price for DeepInfra's bf16 endpoint", "https://openrouter.ai/meta/muse-glimmer-30b",
        "2026-12-04", 0.30, 1.20, cached_input=0.04,
    ),
    # Anthropic's Claude Haiku 5.5 at OpenRouter's price for Anthropic's own endpoint, the same as Anthropic's list price
    # (its endpoints API, read 10 November 2026; project lead bus #4257: a chat model on the reading bench).
    ("openrouter-chat", "anthropic/claude-haiku-5.5"): Price(
        "OpenRouter's price for Anthropic's own endpoint", "https://openrouter.ai/anthropic/claude-haiku-5.5", "2026-11-10",
        0.10, 0.50, cached_input=0.01,
    ),
    # DeepSeek-V4.1-Flash 1017 on our GPUs, at DeepSeek's own API price for the same model (deepseek-flash serves
    # DeepSeek-V4.1-Flash-1017): its regular rate, the peak hours' (01:00-04:00 and 06:00-10:00 UTC on weekdays); the
    # other hours cost half. The basis keeps the wording every maker's price has (the site names the maker from it).
    ("vllm", "deepseek-v4.1-flash-1017"): Price(
        "DeepSeek's list price for the same model",
        "https://api-docs.deepseek.com/quick_start/pricing", "2026-11-05", 0.30, 1.20, cached_input=0.006, applies_to="maker",
    ),
    # Prompts up to 272K tokens.
    ("openai", "gpt-6-astra"): Price(
        "OpenAI's API list price", OPENAI_PRICING, "2026-10-08", 10.00, 50.00, cached_input=1.00, cache_write=12.50
    ),
    ("openai", "gpt-6.1-sol"): Price(
        "OpenAI's API list price", OPENAI_PRICING, "2026-10-08", 2.00, 10.00, cached_input=0.10, cache_write=2.50
    ),
    # GPT-6.2 Astra and Sol on the ChatGPT subscription (Ümit #12132): OpenAI's API list price for prompts up to 272K
    # tokens, read 20 November 2026 (developers.openai.com/api/docs/models/gpt-6.2-astra, -sol).
    ("openai", "gpt-6.2-astra"): Price(
        "OpenAI's API list price", OPENAI_PRICING, "2026-11-20", 8.00, 40.00, cached_input=0.40, cache_write=10.00
    ),
    ("openai", "gpt-6.2-sol"): Price(
        "OpenAI's API list price", OPENAI_PRICING, "2026-11-20", 2.00, 10.00, cached_input=0.10, cache_write=2.50
    ),
    # Cache writes at the 30-minute retention rate, as for Astra and Sol.
    ("openai", "gpt-6.1-terra"): Price(
        "OpenAI's API list price", OPENAI_PRICING, "2026-10-28", 1.00, 5.00, cached_input=0.05, cache_write=1.25
    ),
    ("openai", "gpt-6-luna"): Price(
        "OpenAI's API list price", OPENAI_PRICING, "2026-10-08", 0.10, 0.50, cached_input=0.01, cache_write=0.125
    ),
    # Our own hardware, at the maker's list price for the same model (read 18 October 2026). Perplexity bills 3 input
    # tokens per request more than our server counts: its API billed 853,346 input tokens for Decider v1.1's 2,198
    # requests (run 145), where our server counted 846,752 for Decider v1.2 on the same questions (run 217).
    ("pplx-decider", "pplx-decider-v1.2"): Price(
        "Perplexity's list price for the same model", "https://docs.perplexity.ai/docs/getting-started/pricing", "2026-10-18",
        0.02, applies_to="maker", extra_input_per_request=3,
    ),
    ("pplx-decider", "pplx-decider-flash-v1.2"): Price(
        "Perplexity's list price for the same model", "https://docs.perplexity.ai/docs/getting-started/pricing", "2026-10-18",
        0.01, applies_to="maker", extra_input_per_request=3,
    ),
    # Cloudflare's Workers AI bills input tokens only; it cut Clef-flash's price on 9 October 2026.
    ("clef", "clef"): Price(
        "Cloudflare's list price for the same model", "https://developers.cloudflare.com/workers-ai/models/clef/", "2026-10-18",
        0.24, applies_to="maker",
    ),
    ("clef", "clef-flash"): Price(
        "Cloudflare's list price for the same model", "https://developers.cloudflare.com/workers-ai/models/clef-flash/",
        "2026-10-18", 0.038, applies_to="maker",
    ),
    # Clef-Omni: US$0.15 per million input tokens on Workers AI (read 9 November 2026); our runs use its open weights.
    ("clef", "clef-omni"): Price(
        "Cloudflare's list price for the same model", "https://developers.cloudflare.com/workers-ai/models/clef-omni/",
        "2026-11-09", 0.15, applies_to="maker",
    ),
    # Alibaba Cloud Model Studio's international (Singapore) price for qwen3.8-27b, implicit cache reads included; the
    # page shows no promotions and one output price, thinking or not (read again 29 October 2026). The four
    # Qwen3.8-27B setups differ only in how they ask.
    **{
        (provider, "qwen38-27b-bf16"): Price(
            "Alibaba's list price for the same model", "https://www.alibabacloud.com/help/en/model-studio/qwen3-8-27b",
            "2026-10-18", 0.50, 3.00, cached_input=0.10, applies_to="maker",
        )
        for provider in ("vllm-yes-no", "vllm-verbal", "vllm-vote", "vllm")
    },
    # d1 ran on Liquid's free tier (d1:free); its cost is estimated at Liquid's list price for the same model, input
    # tokens only.
    ("liquid", "d1:free"): Price(
        "Liquid's list price for the same model", "https://www.liquid.ai/pricing", "2026-10-18", 0.02, applies_to="free tier"
    ),
    # elephant-1 and mammoth-1 on our hardware, at Baseten's Model API list prices for the same models (input only; output
    # free).
    ("baselabs", "baselabs/elephant-1"): Price(
        "Baseten's list price for the same model", "https://www.baseten.co/library/elephant-1/", "2026-11-01", 0.035,
        applies_to="maker",
    ),
    ("baselabs", "baselabs/mammoth-1"): Price(
        "Baseten's list price for the same model", "https://www.baseten.co/library/mammoth-1/", "2026-11-01", 0.10,
        applies_to="maker",
    ),
    ("baselabs", "baselabs/bison-1"): Price(
        "Baseten's list price for the same model", "https://www.baseten.co/library/bison-1/", "2026-11-28", 0.10,
        applies_to="maker",
    ),
    # Setups on our GPUs whose weights a public API also serves (read 5 November 2026), at that host's list price for
    # the same weights. OpenRouter's endpoints API gives each host's price and precision. Gemma 4 31B and Qwen3-14B:
    # DeepInfra's standard FP8 endpoint, the price OpenRouter's model list gives for each (no cache rate).
    ("vllm", "gemma-4-31B-it"): Price(
        "DeepInfra's list price for the same weights (FP8, as ours)", "https://openrouter.ai/google/gemma-4-31b-it",
        "2026-11-05", 0.20, 0.40, applies_to="weights",
    ),
    ("vllm", "qwen3-14b"): Price(
        "DeepInfra's list price for the same weights (FP8; ours BF16)", "https://openrouter.ai/qwen/qwen3-14b",
        "2026-11-05", 0.12, 0.24, applies_to="weights",
    ),
    # DeepSeek-V4.1-Flash's first release (deepseek-v4.1-flash-20260910): DeepSeek's own API now serves only the 1017
    # update, so Together's endpoint, at the rate most hosts list (and DeepSeek's own for the update); its precision is
    # not stated.
    ("vllm", "deepseek-v4.1-flash"): Price(
        "Together's list price for the same weights (precision not stated; ours the published mixed precision)",
        "https://openrouter.ai/deepseek/deepseek-v4.1-flash-20260910", "2026-11-05", 0.30, 1.20, cached_input=0.006,
        applies_to="weights",
    ),
    # GLM-5.3-Flash at its maker's price: Z.ai's own endpoint serves it in FP8; ours is Mia's AI Lab's EXL3 checkpoint.
    ("vllm-stated", "glm-5.3-flash"): Price(
        "Z.ai's list price for the same model (FP8; ours EXL3 4-bit experts with FP8 dense layers)",
        "https://openrouter.ai/z-ai/glm-5.3-flash", "2026-11-05", 0.15, 0.50, cached_input=0.03, applies_to="maker",
    ),
    # Cygnet is frozen google/gemma-4-12B-it (revision 707f0a3, BF16, weights unchanged), read out by option letter at
    # temperature 3.4 by the recipe's shim; SiliconFlow serves google/gemma-4-12B-it (OpenRouter has no endpoint).
    ("cygnet", "cygnet"): Price(
        "SiliconFlow's list price for the same weights (Gemma 4 12B IT; precision not stated, ours BF16)",
        "https://www.siliconflow.com/models/gemma-4-12b-it", "2026-11-05", 0.10, 0.30, applies_to="weights",
    ),
    # GLiNER 2.5 Multilingual (fastino/gliner2.5-multi-v1) through Fastino's own API: input tokens only, output free.
    ("gliner", "gliner2.5-multi-v1"): Price(
        "Fastino's list price for the same model", "https://docs.fastino.ai/pricing", "2026-11-05", 0.03, applies_to="maker",
    ),
    # Ümit's small open models on logic's servers (vllm-plain, one GPU each; read 9 November 2026): LFM3-1.7B at Liquid
    # AI's own endpoint, Gemma 4 12B IT at SiliconFlow's (the weights Cygnet runs), Qwen3.5-9B at DeepInfra's BF16
    # endpoint. The rest have no API that sells the same weights, so GPU_TIME: Mistral's API sells Ministral 3's
    # Instruct checkpoints, not the Reasoning ones; Featherless AI serves VibeThinker-3B and Qwen3.5-4B by monthly plan
    # only; Together lists LFM2.5-8B-A1B as not yet served.
    ("vllm-plain", "lfm3-1.7b"): Price(
        "Liquid AI's list price for the same model (FP8 at its endpoint)", "https://openrouter.ai/liquid/lfm-3-1.7b",
        "2026-11-09", 0.08, 0.20, applies_to="maker",
    ),
    ("vllm-plain", "gemma-4-12b-it"): Price(
        "SiliconFlow's list price for the same weights (Gemma 4 12B IT; precision not stated)",
        "https://www.siliconflow.com/models/gemma-4-12b-it", "2026-11-05", 0.10, 0.30, applies_to="weights",
    ),
    ("vllm-plain", "qwen3.5-9b"): Price(
        "DeepInfra's list price for the same weights (BF16)", "https://openrouter.ai/qwen/qwen3.5-9b", "2026-11-09", 0.10,
        0.15, applies_to="weights",
    ),
    # The models joining Reading on logic's servers (Ümit via Zeki #5064, #5071; read 12 November 2026): LFM2.5-2.6B and
    # LFM2.5-24B-A2B at Liquid AI's own endpoint, Granite 4.2 8B at CoreWeave's BF16 endpoint (DeepInfra's has the same
    # input price and a higher output one). Granite 4.2 3B and 30B, MiniCPM5-2B and Spark-X2.6-4B have no API that sells
    # the same weights, so GPU_TIME.
    ("vllm-plain", "lfm2.5-2.6b"): Price(
        "Liquid AI's list price for the same model (FP8 at its endpoint)", "https://openrouter.ai/liquid/lfm-2.5-2.6b",
        "2026-11-12", 0.35, 0.50, applies_to="maker",
    ),
    ("vllm-plain", "lfm2.5-24b-a2b"): Price(
        "Liquid AI's list price for the same model (FP8 at its endpoint)", "https://openrouter.ai/liquid/lfm-2.5-24b-a2b",
        "2026-11-12", 0.05, 0.70, applies_to="maker",
    ),
    ("vllm-plain", "granite-4.2-8b"): Price(
        "CoreWeave's list price for the same weights (BF16)", "https://openrouter.ai/ibm-granite/granite-4.2-8b", "2026-11-12",
        0.06, 0.15, applies_to="weights",
    ),
}
# The frontier chat models through toolbench's direct subscription adapter (--provider copilot with its URL; our prompt
# only; Ümit #22247, logic #22294): nothing billed on the subscriptions, so each run's cost is the same tokens at the
# model's API list price, the price its other route already uses.
PRICES.update({("copilot", direct): PRICES[other] for direct, other in (
    ("anthropic/claude-opus-5-5", ("claude", "claude-opus-5-5")),
    ("openai-codex/gpt-6.2-sol", ("openai", "gpt-6.2-sol")),
    ("openai-codex/gpt-6.2-astra", ("openai", "gpt-6.2-astra")),
    ("alibaba-token-plan/qwen4-max", ("openrouter-chat", "qwen/qwen4-max")),
    ("kimi-code/k3.1-pro", ("openrouter-chat", "moonshotai/kimi-k3.1-pro")),
)})
# Prices of runs with --perplexity-mode web_grounding, by (provider, model). A grounded request runs one Fast Search per
# question at $0.001 ("Questions that produce the same search query share one search"; a failed or timed-out search is
# not billed), on top of its input tokens, which include the search evidence (usage.input_tokens). The runner sends one
# question per request, so one search per request: an upper bound, as the response does not say whether a search failed.
WEB_GROUNDING_PRICES: dict[tuple[str, str], Price] = {
    ("perplexity", "pplx-decider-v1.2"): Price(
        "Perplexity's Decisions API price with web grounding", "https://docs.perplexity.ai/docs/getting-started/pricing",
        "2026-11-05", 0.02, per_request=0.001,
    ),
}


def run_price(provider: str, model: str, perplexity_mode: str | None) -> Price | None:
    """The list price of a run's requests: WEB_GROUNDING_PRICES for a grounded run, PRICES otherwise."""
    return (WEB_GROUNDING_PRICES if perplexity_mode == "web_grounding" else PRICES).get((provider, model))


@dataclass(frozen=True)
class GpuRate:
    """A public on-demand cloud price per GPU-hour, where it comes from and the day it was read."""

    gpu: str
    basis: str
    source: str
    date: str
    usd_per_gpu_hour: float

    def cost(self, seconds: float, gpus: int) -> float:
        """The cost in USD of `gpus` GPUs held for `seconds`."""
        return seconds / 3600 * gpus * self.usd_per_gpu_hour


# Every GPU of ours is an RTX PRO 6000 Blackwell (96 GB). Runpod's pricing page lists it on demand at $2.49 per hour on
# Secure Cloud (data-centre hosts) and $1.69 on Community Cloud (updated 4 November 2026, read 5 November 2026).
GPU_RATE = GpuRate(
    "RTX PRO 6000 Blackwell (96 GB)", "Runpod's on-demand price for an RTX PRO 6000 (96 GB) on Secure Cloud",
    "https://www.runpod.io/pricing", "2026-11-05", 2.49,
)
# Setups on our GPUs with neither a maker's price for the same model nor a public host's for the same weights, by
# (provider, model): the GPUs their server held. Their cost is a GPU-time estimate at GPU_RATE, not a bill: the run's
# request time (timed_seconds, the wall-clock span its requests covered, concurrent requests counted once; server
# start-up, gaps between requests and report writing left out) x these GPUs. Where one GPU held two of our servers (the
# two Laya servers on GPU 3 on 4 October; d3, d3-ultra and Drex Max v1 on GPU 0 for the English runs of 3 November), the
# runs took turns, so each run's request time is its own. Erk-14B ran at the same time as Qwen3-14B, on another GPU
# (each vLLM server reserved 85% of a GPU's memory).
GPU_TIME: dict[tuple[str, str], int] = {
    # The DGX Spark decision models' English reading again on one RTX PRO 6000 (Ümit #11585): the same checkpoint and
    # maker's server on logic's x86 builds, a setup of its own beside the Spark one ("-rtx": our label; the server is
    # asked as the Spark one was), GPU time at the card's rate.
    ("glide", "glide-27b-rtx"): 1,
    ("sieve", "sthanika-ai/Sieve-31B-v3-rtx"): 1,
    ("knowline", "PelaAI/KnowLine-31B-Gen1.5-rtx"): 1,
    ("turion-jev", "turion-ai/turion-jev-31b-rtx"): 1,
    ("open-jev", "open-jev-27b-v1.1"): 1,
    ("laya", "laya"): 1,
    ("laya", "laya-multilingual"): 1,
    ("metask", "metask-jev-4b-policy-mix"): 1,
    ("winnow", "winnow-12b"): 1,
    ("vllm", "erk-14b"): 1,
    ("gliner", "gliner2.5-multi-decide"): 1,
    ("strands", "strands-decider-2b"): 1,
    ("vllm-sr", "vllm-sr/d3"): 1,
    ("onejev", "OmniJev/OneJev-27B"): 1,
    ("d3-server", "vllm-sr/d3-ultra"): 1,
    ("d1-server", "LiquidAI/d1-2B"): 1,
    ("llama-cpp", "LiquidAI/d1-2B"): 1,
    ("reax", "reax13"): 1,
    ("vllm-plain", "vibethinker-3b"): 1,
    ("vllm-plain", "lfm2.5-8b-a1b"): 1,
    ("vllm-plain", "gemma-4-e4b-it"): 1,
    ("vllm-plain", "ministral-3-8b-reasoning"): 1,
    ("vllm-plain", "qwen3.5-4b"): 1,
    ("vllm-plain", "gemma-4-e2b-it"): 1,
    ("vllm-plain", "ministral-3-3b-reasoning"): 1,
    ("vllm-plain", "ministral-3-14b-reasoning"): 1,
    ("vllm-plain", "lfm2.5-1.2b-thinking"): 1,
    ("vllm-plain", "lfm2-350m-math"): 1,
    ("d1-server", "LiquidAI/d1-Omni-2B"): 1,
    ("d1-server", "LiquidAI/d1-3B"): 1,
    ("vllm-plain", "minicpm5-2b"): 1,
    ("vllm-plain", "spark-x2.6-4b"): 1,
    ("vllm-plain", "granite-4.2-3b"): 1,
    # Microsoft Aion 1.0 Instruct (Ümit #12586): its own modeling code on vLLM's Transformers backend (logic #12609).
    ("vllm-plain", "aion-1.0-instruct"): 1,
    # SmolLM2-1.7B-Instruct and SmolLM2-360M-Instruct (Ümit #13248) on vLLM, logic's load (#13267, #13334)
    ("vllm-plain", "smollm2-1.7b"): 1,
    ("vllm-plain", "smollm2-360m"): 1,
    # SmolLM3-3B (Ümit #13443, #13489): one RTX PRO 6000 on logic's load, thinking on and off on the same server
    ("vllm-plain", "smollm3-3b"): 1,
    # Inkling 2 Mini (Ümit #13772): one RTX PRO 6000 on logic's load, the maker's vLLM image (logic #13802)
    ("vllm-plain", "inkling-2-mini"): 1,
    # SenseNova-Loop-9B (Ümit #12072): LightLLM on logic's load (logic #12210).
    ("vllm-plain", "sensenova-loop-9b"): 1,
    ("vllm-plain", "granite-4.2-30b"): 1,
    # Nemotron-Labs-Sigma (Ümit via Zeki #11225): the maker's Transformers code behind logic's sigma_server.py, several
    # copies on one RTX PRO 6000 (3B five, 8B two; logic #11282).
    ("vllm-plain", "nemotron-labs-sigma-3b"): 1,
    ("vllm-plain", "nemotron-labs-sigma-8b"): 1,
    # No list price for v1.3 (Perplexity's announcement offers it only free on OpenRouter for a week), so GPU time.
    ("pplx-decider", "pplx-decider-flash-v1.3"): 1,
    ("pplx-decider", "pplx-decider-v1.3"): 1,
    ("karpo", "karpo-decision"): 1,
    ("copernicus", "Copernicus-31B"): 1,
    # Raon-1 nano (KRAFTON/Raon-1-nano at fcf2d1d5) on KRAFTON's vLLM fork (krafton-ai/vllm at 13a5dd87), logic's
    # server on our GPU (logic #8180); no API sells it.
    ("vllm-plain", "raon-1-nano"): 1,
    # The Decision Index models compactor serves on GPU 0, each as its card serves it (compactor #8282, #8317, #8330):
    # KnowLine-9B-Gen1 (PelaAI/KnowLine-9B-Gen1 at 325378d1) behind its card's serve_knowline.sh; Adjudex 9B v5
    # (newsbang/adjudex-9b-v5 at ffdcb825) behind its card's autojev server, which answers only to 'jev-latest' or
    # 'autojev-qwen3.5-9b'; Jeffan-9B-1211 (tattrongvu/Jeffan-9B-1211 at 862d1a7a) behind di_serve.py.
    ("knowline", "PelaAI/KnowLine-9B-Gen1"): 1,
    # KnowLine-31B-Gen2 (fd99a9ed), KnowLine-9B-Gen2 (8ec8eb60) and KnowLine-12B-Gen1 (f26fbc2d), each behind its card's
    # serve_knowline.sh in SGLang 0.5.23 on one bariton GPU, compactor's loads after its Answer Check (Ümit #9814, #9815).
    ("knowline", "PelaAI/KnowLine-31B-Gen2"): 1,
    ("knowline", "PelaAI/KnowLine-9B-Gen2"): 1,
    ("knowline", "PelaAI/KnowLine-12B-Gen1"): 1,
    ("pplx-decider", "jev-latest"): 1,
    ("di-serve", "Jeffan-9B-1211"): 1,
    # Chinese Decision Pointer 4B (quincyqiang/chinese-decision-pointer-4b at 889f23e2) behind di_serve.py (compactor
    # #8387). Cerno 9B v1.2: its Turkish runs on GPU 0 (compactor #8353); its English runs ran on a DGX Spark
    # (SPARK_RUNS), which this rate does not fit.
    ("di-serve", "Chinese-Decision-Pointer-4B"): 1,
    ("cerno", "apertixai/cerno-9b-v1.2"): 1,
    # Logits Sigma-1 Duo (logitshq/Logits-Sigma-1-Duo at a0c1b6e8, FP8) behind di_serve.py on one GPU (compactor #8409).
    ("di-serve", "Logits-Sigma-1-Duo"): 1,
    # Qwen3.5-2B (Qwen/Qwen3.5-2B at 15852e8c) on logic's GPU 1 vLLM v0.30.0 server (Ümit #6515, #8343).
    ("vllm-plain", "qwen3.5-2b"): 1,
    # Verdin 4B (victorbennett/Verdin-4B-v1.1 at 45830d21), the card's own verdin.server on bariton GPU 2 (compactor #8630).
    ("di-serve", "Verdin-4B-v1.1"): 1,
    # vera-medium-omni (scar-ai/vera-medium-omni at 1f23a6cf), the card's own vera-serve on bariton GPU 2 (compactor #8676).
    ("di-serve", "vera-medium-omni"): 1,
    # Dexy 9B v2 on the same card through its card's d3_server.py (compactor #8697), keyed by the shared names table's name;
    # Valen 9B through its own provider, the model name its server answers to (compactor #8773).
    ("di-serve", "Dexy-Decision-9B-V2"): 1, ("valen", "valen"): 1,
}
# Runs of a GPU_TIME setup that ran on a DGX Spark, by run id: no GPU-time estimate, as for the setups that ran only on a
# Spark (the RTX PRO 6000's rate does not fit a Spark's request time; #4055). Cerno 9B v1.2's English runs on spark2.
SPARK_RUNS = frozenset({1085, 1087})
# Setups that differ from another setup of the same served model only in their requests (thinking off or on, the output
# cap), on the same checkpoint, server image and flags (Ümit #6516, #6924; logic #6770, #6955), by (provider, model):
# that setup. Each takes its list price or GPU time; its own tokens or request time make its cost. export_results.py
# keeps the same pairs by model id (SETUP_OF there) for the models' records.
SETUP_OF: dict[tuple[str, str], tuple[str, str]] = {
    ("vllm-plain", "minicpm5-2b-nothink"): ("vllm-plain", "minicpm5-2b"),
    ("vllm-plain", "lfm3-1.7b-vllm-nothink"): ("vllm-plain", "lfm3-1.7b"),
    ("vllm-plain", "granite-4.2-3b-nothink"): ("vllm-plain", "granite-4.2-3b"),
    ("vllm-plain", "qwen3.5-4b-nothink"): ("vllm-plain", "qwen3.5-4b"),
    ("vllm-plain", "qwen3.5-2b-nothink"): ("vllm-plain", "qwen3.5-2b"),
    ("vllm-plain", "raon-1-nano-nothink"): ("vllm-plain", "raon-1-nano"),
    ("vllm-plain", "gemma-4-e2b-it-think-32k"): ("vllm-plain", "gemma-4-e2b-it"),
    ("vllm-plain", "gemma-4-e4b-it-think-32k"): ("vllm-plain", "gemma-4-e4b-it"),
    ("vllm-plain", "gemma-4-12b-it-think-32k"): ("vllm-plain", "gemma-4-12b-it"),
}
PRICES.update({setup: PRICES[base] for setup, base in SETUP_OF.items() if base in PRICES})
GPU_TIME.update({setup: GPU_TIME[base] for setup, base in SETUP_OF.items() if base in GPU_TIME})


def gpu_price(gpus: int) -> dict[str, Any]:
    """A GPU-time estimate's price, as a record carries it (applies_to "gpu"; no token rates)."""
    return {
        "basis": GPU_RATE.basis,
        "source": GPU_RATE.source,
        "date": GPU_RATE.date,
        "change": None,
        "applies_to": "gpu",
        "gpu": GPU_RATE.gpu,
        "gpus": gpus,
        "usd_per_gpu_hour": GPU_RATE.usd_per_gpu_hour,
        "text": f"{usd_rate(GPU_RATE.usd_per_gpu_hour)} per GPU-hour, {gpus} GPU{'s' if gpus > 1 else ''}, for the run's request time",
    }



def usd_rate(value: float) -> str:
    """A rate in dollars: whole dollars bare, cents with two decimals, smaller fractions as they are."""
    if value == int(value):
        return f"${value:.0f}"
    return f"${value:.2f}" if round(value, 2) == value else f"${value:g}"


def price_text(price: Price) -> str:
    """The rates of a price in words, per 1M tokens, leaving out cache rates equal to the input rate."""
    rates = price.rates()
    parts = [f"{usd_rate(rates['input_tokens'])} input"]
    for kind, words in (
        ("cached_input_tokens", "cached input"),
        ("cache_write_input_tokens", "cache writes" if price.cache_write_1h is None else "5-minute cache writes"),
        ("cache_write_1h_input_tokens", "1-hour cache writes"),
    ):
        if rates[kind] != rates["input_tokens"]:
            parts.append(f"{usd_rate(rates[kind])} {words}")
    parts.append(f"{usd_rate(rates['output_tokens'])} output" if rates["output_tokens"] else "output free")
    text = ", ".join(parts) + " per 1M tokens"
    if price.extra_input_per_request:
        text += f", plus {price.extra_input_per_request} billed input tokens per request"
    if price.per_request:
        text += f", plus {usd_rate(price.per_request)} per request (one web search)"
    return text


def questions_asked(result: dict[str, Any]) -> int:
    """The questions a run asked, including those its bank has since excluded: what its time, tokens and cost cover."""
    return result.get("as_run", {}).get("evaluated", result["evaluated"])


DEFAULT_VLLM_URL = server_url("VLLM_URL")
# vllm sends the Ollama models' prompt, several questions per request, and reads the letters' token probabilities;
# vllm-stated sends the hosted models' stated-confidence prompt the same way, for a server that returns no token
# probabilities; vllm-yes-no, vllm-verbal, vllm-vote and vllm-plain send one question per request. vllm-plain asks for
# a plain answer line (PLAIN_PROMPTS) with only the request settings of --request-params.
VLLM_PROVIDERS = ("vllm", "vllm-stated", "vllm-yes-no", "vllm-verbal", "vllm-vote", "vllm-plain")
SINGLE_QUESTION_PROVIDERS = (*SYSTEM_ONE_PROVIDERS, "vllm-yes-no", "vllm-verbal", "vllm-vote", "vllm-plain")
# The request settings --request-params may carry into a vllm-plain request body (vLLM's and llama.cpp's chat API).
# frequency_penalty: logic's settings for Spark-X2.6-4B on llama.cpp set it (to its default, 0.0), so Reading's runs of
# that model carry it too.
PLAIN_REQUEST_PARAMS = (
    "temperature", "top_p", "top_k", "min_p", "presence_penalty", "frequency_penalty", "repetition_penalty",
    "repeat_penalty", "repeat_last_n", "seed", "max_tokens", "chat_template_kwargs",
)
# --provider vllm-vote: the vllm-verbal request sampled VOTE_SAMPLES times with the instruct sampling
# settings of Qwen's model card (README.md in the Qwen3.8-27B-DGX-Spark-RTX-6000 repository). The answer is the
# most frequent letter and its score the share of samples that chose it.
VOTE_SAMPLES = 10
VOTE_SAMPLING = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "presence_penalty": 1.5}
VOTE_PROVIDERS = ("vllm-vote",)
# Output tokens allowed per question for --provider vllm and vllm-stated; enough for a letter, or a letter and a
# confidence, and a stop for a reply that runs on.
VLLM_TOKENS_PER_ANSWER = 32
# Output tokens allowed per request with --vllm-thinking: the thinking and the reply together.
VLLM_THINKING_MAX_TOKENS = 65536
# Alternatives vLLM and SGLang return for each generated token (top_logprobs). At an answer letter they are
# the other option letters, so 10 cover a question's five options, with room for duplicate spellings.
VLLM_TOP_LOGPROBS = 10
# Providers whose answers carry option probabilities; the report scores each answer by the probability
# of the chosen option. vllm reads them from the token probabilities of the answer letters it writes.
# The other providers with a confidence state it with each answer.
PROBABILITY_PROVIDERS = (*SYSTEM_ONE_PROVIDERS, "vllm-yes-no", "vllm")
STATED_CONFIDENCE_PROVIDERS = (
    "vllm-verbal", "vllm-stated", "claude", "openai", "gemini", "xai", "antigravity", "openrouter-chat", "agbench",
    "copilot", "subq-chat",
)
READING_UNITS = range(1, 7)  # units 1–6 test reading, units 7–20 grammar
# Within-unit shuffles behind the p-value of the decision-model doubt analysis.
DOUBT_SHUFFLES = 200
# Paired comparisons made besides each run against the next one in the ranking: each side is a provider,
# or a (provider, model) pair when the provider serves several models.
PAIRED_CONFIGURATIONS: tuple[tuple[str | tuple[str, str], str | tuple[str, str]], ...] = (
    ("open-jev", "vllm-yes-no"),
    (("perplexity", "pplx-decider-v1-27b"), "jev"),
    (("fastino", "fastino/GLiDE"), ("perplexity", "pplx-decider-v1-27b")),
    (("vllm", "gemma-4-31B-it"), ("fastino", "fastino/GLiDE")),
    # The same model read two ways: option probabilities from the Decisions API, a stated confidence via Codex.
    (("openai-decisions", "gpt-6-luna"), ("openai", "gpt-6-luna")),
    # Two versions of Perplexity's Decider, both through Perplexity's Decisions API.
    (("perplexity", "pplx-decider-v1.1-27b"), ("perplexity", "pplx-decider-v1-27b")),
)
# Tied groups: two runs over the same questions count as told apart when their exact paired test, Holm-
# adjusted over every pair of those runs, falls below this level.
TIE_ALPHA = 0.05
# Cascade simulation: a first model answers when confident and passes the rest to a frontier run. First
# models: the decision models, and Gemma 4 31B, the most accurate run with option probabilities; each is a
# provider, or a (provider, model) pair when the provider serves several models. Frontier runs are given
# as (provider, model, thinking): the LLMs of the live tests, then the other LLMs the routing replays put
# second, then the LLM runs of 28 October (16 questions per request only). The doubt counts the mistakes
# of the live tests' LLMs only.
CASCADE_FIRST_CONFIGURATIONS: tuple[str | tuple[str, str], ...] = (
    "perplexity", "jev", "open-jev", "liquid", "clef", "metask", "cygnet", "winnow", "fastino", "celeris", "strands",
    "openai-decisions", "subq", "meragpt", "openrouter", "pplx-decider", "glide", "vllm-sr", "onejev", "d3-server", "nace",
    "drex-max", "d1-server", "baselabs", "reax",
    ("vllm", "gemma-4-31B-it"),
)
DOUBT_FRONTIER_RUNS = (
    ("openai", "gpt-6-astra", "low"),
    ("claude", "claude-opus-5-5", "low"),
    ("claude", "claude-sonnet-5-5", "high"),
)
CASCADE_FRONTIER_RUNS = (
    *DOUBT_FRONTIER_RUNS,
    ("openai", "gpt-6.1-sol", "low"),
    ("gemini", "gemini-3.8-flash", "low"),
    ("claude", "claude-opus-5-5", "high"),
    ("openai", "gpt-6-astra", "high"),
    ("openai", "gpt-6.1-sol", "high"),
    ("openai", "gpt-6.1-terra", "high"),
    ("openai", "gpt-6.1-terra", "low"),
    ("gemini", "gemini-3.8-flash", "high"),
)
# Question groups the report scores separately, by label. Missing markup: the question text refers to
# underlined or numbered words without marking them (see missing_markup).
GROUP_LABELS = {
    "all": "All questions",
    "reading": "Reading (1–6)",
    "grammar": "Grammar (7–20)",
    "missing_markup": "Missing markup",
    "marked": "Other",
    "without_suspect": "Without suspect",
}
# Groups whose AUROC also gets a bootstrap interval: the parts the page compares, meaning and form.
PART_GROUPS = ("reading", "grammar")
# A run's fields in the report that describe the run itself; the rest are metrics, recomputed whenever
# the report is written.
RESULT_FIELDS = (
    "run_key", "run_id", "model", "provider", "dataset", "database", "dataset_sha256", "selection_sha256",
    "eligible_total", "evaluated", "correct", "invalid", "skipped", "batch_size", "thinking", "num_ctx",
    "image_input", "shuffle_options", "replace_key_text", "categories", "updated", "concurrency", "as_run",
    "repeat", "question_list", "dont_know", "english", "dont_know_word", "rerun", "perplexity_mode", "request_params",
)
JEV_INSTRUCTIONS = "Which option is the correct answer to this Turkish multiple-choice question?"
# Open-Jev's per-option prompt (jev/api.py candidate_prompts), used by --provider vllm-yes-no.
YES_NO_PROMPT = (
    "Context:\n{state}\n\nQuestion: {question}\nProposed answer: {label}: {text}\n"
    "Is this proposed answer correct? Answer Yes or No."
)
ANSWER_SYSTEM_PROMPT = (
    "You are taking a Turkish multiple-choice benchmark. Select exactly one supplied option per question. "
    "Do not explain."
)
VERBAL_SYSTEM_PROMPT = (
    "You are taking a Turkish multiple-choice benchmark. Select exactly one supplied option and "
    "state your confidence in it. Do not explain."
)
VERBAL_INSTRUCTION = (
    "Aşağıdaki çoktan seçmeli soruyu yanıtlayın. Açıklama yapmadan, doğru seçeneğin harfini ve "
    "cevabınızın doğru olduğundan ne kadar emin olduğunuzu gösteren 0 ile 1 arasında bir güven "
    "puanını belirtilen JSON biçiminde birlikte döndürün."
)
ANSWER_INSTRUCTION = (
    "Aşağıdaki çoktan seçmeli soruların her birini yanıtlayın. Açıklama yapmadan, "
    "her soru için yalnızca doğru seçeneğin harfini belirtilen JSON biçiminde döndürün. "
    "Ekli görseller, soru metinlerindeki ekli görsel numarasıyla aynı sıradadır."
)
CONFIDENCE_INSTRUCTION = (
    "Aşağıdaki çoktan seçmeli soruların her birini yanıtlayın. Açıklama yapmadan, her soru için "
    "doğru seçeneğin harfini ve cevabınızın doğru olduğundan ne kadar emin olduğunuzu gösteren 0 ile "
    "1 arasında bir güven puanını belirtilen JSON biçiminde birlikte döndürün."
)
CONFIDENCE_SYSTEM_PROMPT = (
    "You are taking a Turkish multiple-choice benchmark. Select exactly one supplied option per "
    "question and state your confidence in each answer. Do not explain."
)
# The prompt templates, as answers.json publishes them. PROMPT_VERSION identifies them in each new run's record: the
# first 12 hex digits of the SHA-256 of this dict as compact JSON with sorted keys, which anyone can recompute from
# answers.json `prompts`.
PROMPTS = {
    "answer_system": ANSWER_SYSTEM_PROMPT,
    "answer_instruction": ANSWER_INSTRUCTION,
    "confidence_system": CONFIDENCE_SYSTEM_PROMPT,
    "confidence_instruction": CONFIDENCE_INSTRUCTION,
    "verbal_system": VERBAL_SYSTEM_PROMPT,
    "verbal_instruction": VERBAL_INSTRUCTION,
    "system_one_instructions": JEV_INSTRUCTIONS,
    "yes_no": YES_NO_PROMPT,
}
PROMPT_VERSION = hashlib.sha256(
    json.dumps(PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]
# The "I don't know" variant (--dont-know): every question gets the option DONT_KNOW_OPTION after its own options, never
# shuffled and never correct, and the System One instructions end with DONT_KNOW_SENTENCE. Its prompts are PROMPTS with
# those instructions and the option's text; DONT_KNOW_PROMPT_VERSION identifies them in such a run's record, computed as
# PROMPT_VERSION is, so the main runs keep PROMPT_VERSION.
DONT_KNOW_OPTION = "Bilmiyorum"
DONT_KNOW_SENTENCE = f"If you do not know the answer, choose {DONT_KNOW_OPTION}."
DONT_KNOW_INSTRUCTIONS = f"{JEV_INSTRUCTIONS} {DONT_KNOW_SENTENCE}"
DONT_KNOW_PROMPTS = {**PROMPTS, "system_one_instructions": DONT_KNOW_INSTRUCTIONS, "dont_know_option": DONT_KNOW_OPTION}
DONT_KNOW_PROMPT_VERSION = hashlib.sha256(
    json.dumps(DONT_KNOW_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]
# The option-word check (--dont-know --dont-know-word english): the Turkish "I don't know" variant with only the option
# word in English, DONT_KNOW_WORD_OPTION instead of DONT_KNOW_OPTION, in the option and in the instructions' last
# sentence; the instructions' start, the options heading and the questions stay as in the Turkish runs.
# DONT_KNOW_WORD_PROMPT_VERSION identifies these prompts, computed as PROMPT_VERSION is.
DONT_KNOW_WORDS = ("turkish", "english", "reworded")
DONT_KNOW_WORD_OPTION = "I don't know"
DONT_KNOW_WORD_SENTENCE = f"If you do not know the answer, choose {DONT_KNOW_WORD_OPTION}."
DONT_KNOW_WORD_INSTRUCTIONS = f"{JEV_INSTRUCTIONS} {DONT_KNOW_WORD_SENTENCE}"
DONT_KNOW_WORD_PROMPTS = {
    **PROMPTS, "system_one_instructions": DONT_KNOW_WORD_INSTRUCTIONS, "dont_know_option": DONT_KNOW_WORD_OPTION,
}
DONT_KNOW_WORD_PROMPT_VERSION = hashlib.sha256(
    json.dumps(DONT_KNOW_WORD_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]


def dont_know_option(english: bool, word: str | None) -> str:
    """The "I don't know" option's text of a run in English (--english) or with the option word `word`
    (--dont-know-word; None for Turkish)."""
    if english:
        return ENGLISH_DONT_KNOW_REWORDED_OPTION if word == "reworded" else ENGLISH_DONT_KNOW_OPTION
    return DONT_KNOW_WORD_OPTION if word == "english" else DONT_KNOW_OPTION


# English reading (--english): the kept reading questions in English translation (a JSONL file of question_id and
# english {body, options}), asked as the main runs ask them, with the System One instructions naming English instead of
# Turkish and the options under ENGLISH_OPTIONS_HEADING. ENGLISH_PROMPT_VERSION identifies these prompts in such a
# run's record, computed as PROMPT_VERSION is.
assert JEV_INSTRUCTIONS.count("Turkish") == 1
ENGLISH_INSTRUCTIONS = JEV_INSTRUCTIONS.replace("Turkish", "English")
ENGLISH_OPTIONS_HEADING = "Options:\n"
ENGLISH_PROMPTS = {**PROMPTS, "system_one_instructions": ENGLISH_INSTRUCTIONS, "options_heading": ENGLISH_OPTIONS_HEADING}
ENGLISH_PROMPT_VERSION = hashlib.sha256(
    json.dumps(ENGLISH_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]
# English "I don't know" (--english with --dont-know): the English reading prompts with the option
# ENGLISH_DONT_KNOW_OPTION after each question's own, as DONT_KNOW_OPTION in Turkish runs, and the English instructions
# ending with ENGLISH_DONT_KNOW_SENTENCE. ENGLISH_DONT_KNOW_PROMPT_VERSION identifies them, computed as PROMPT_VERSION is,
# so English reading runs keep ENGLISH_PROMPT_VERSION and Turkish "I don't know" runs DONT_KNOW_PROMPT_VERSION.
ENGLISH_DONT_KNOW_OPTION = "I don't know"
ENGLISH_DONT_KNOW_SENTENCE = f"If you do not know the answer, choose {ENGLISH_DONT_KNOW_OPTION}."
ENGLISH_DONT_KNOW_INSTRUCTIONS = f"{ENGLISH_INSTRUCTIONS} {ENGLISH_DONT_KNOW_SENTENCE}"
ENGLISH_DONT_KNOW_PROMPTS = {
    **ENGLISH_PROMPTS, "system_one_instructions": ENGLISH_DONT_KNOW_INSTRUCTIONS, "dont_know_option": ENGLISH_DONT_KNOW_OPTION,
}
ENGLISH_DONT_KNOW_PROMPT_VERSION = hashlib.sha256(
    json.dumps(ENGLISH_DONT_KNOW_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]
# The consistency track's reworded "I don't know" (Ümit #12211, wording as logic's, #12213): an English "I don't know"
# run (--english --dont-know --dont-know-word reworded) whose option and instructions' last sentence say
# ENGLISH_DONT_KNOW_REWORDED_OPTION instead; everything else as the English "I don't know" runs. Kept out of the main
# tables (dont_know_word is set).
ENGLISH_DONT_KNOW_REWORDED_OPTION = "I cannot determine the answer"
ENGLISH_DONT_KNOW_REWORDED_SENTENCE = f"If you do not know the answer, choose {ENGLISH_DONT_KNOW_REWORDED_OPTION}."
ENGLISH_DONT_KNOW_REWORDED_INSTRUCTIONS = f"{ENGLISH_INSTRUCTIONS} {ENGLISH_DONT_KNOW_REWORDED_SENTENCE}"
ENGLISH_DONT_KNOW_REWORDED_PROMPTS = {
    **ENGLISH_PROMPTS, "system_one_instructions": ENGLISH_DONT_KNOW_REWORDED_INSTRUCTIONS,
    "dont_know_option": ENGLISH_DONT_KNOW_REWORDED_OPTION,
}
ENGLISH_DONT_KNOW_REWORDED_PROMPT_VERSION = hashlib.sha256(
    json.dumps(ENGLISH_DONT_KNOW_REWORDED_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]
# English instructions that name no question language (--neutral-instructions; Ümit #28080, logic #27970): for questions
# in another language asked under English instructions (the French and German exam questions), where "this English
# multiple-choice question" would be wrong. Everything else as the English reading prompts; its own prompt version.
ENGLISH_NEUTRAL_INSTRUCTIONS = JEV_INSTRUCTIONS.replace("Turkish ", "")
ENGLISH_NEUTRAL_PROMPTS = {**ENGLISH_PROMPTS, "system_one_instructions": ENGLISH_NEUTRAL_INSTRUCTIONS}
ENGLISH_NEUTRAL_PROMPT_VERSION = hashlib.sha256(
    json.dumps(ENGLISH_NEUTRAL_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]


def given_prompt_version(instructions: str | None, as_given: bool) -> str:
    """The prompt version of a decision run asked with its own instructions (--instructions) and/or with each English
    body sent as the whole state (--state-as-given): a frozen bank's own request text (the decision BugBench, Codex
    #34772), so each run records exactly what it sent."""
    prompts = {**ENGLISH_PROMPTS, "system_one_instructions": instructions or ENGLISH_INSTRUCTIONS,
               "state": "as given" if as_given else "composed"}
    return hashlib.sha256(
        json.dumps(prompts, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:12]


@dataclass(frozen=True)
class ChatPrompts:
    """The prompts of a chat provider's request: the system prompts and instructions of PROMPTS, and how each question
    is headed (question_header with {index}, {page} and {image}, the image_note with {ordinal} or nothing)."""

    answer_system: str
    answer_instruction: str
    confidence_system: str
    confidence_instruction: str
    verbal_system: str
    verbal_instruction: str
    question_header: str
    image_note: str


TURKISH_CHAT = ChatPrompts(
    ANSWER_SYSTEM_PROMPT, ANSWER_INSTRUCTION, CONFIDENCE_SYSTEM_PROMPT, CONFIDENCE_INSTRUCTION, VERBAL_SYSTEM_PROMPT,
    VERBAL_INSTRUCTION, "Soru {index} (kaynak sayfa {page}{image}):", "; ekli görsel {ordinal}",
)
# English reading for the chat models (--english with a chat provider; Ümit, bus #1136 and #1146): the kept reading
# questions in English translation, asked with the Turkish runs' prompts adapted in their language only: each system
# prompt names an English benchmark instead of a Turkish one, each instruction keeps its meaning in English, the
# question headers are English and the options stand under ENGLISH_OPTIONS_HEADING (load_english). The questions, key,
# option order, model, reasoning, request size and access are those of the setup's Turkish runs.
# ENGLISH_CHAT_PROMPT_VERSION identifies these prompts in such a run's record, computed as PROMPT_VERSION is.
ENGLISH_CHAT = ChatPrompts(
    "You are taking an English multiple-choice benchmark. Select exactly one supplied option per question. Do not explain.",
    "Answer each of the following multiple-choice questions. Without explanation, return only the letter of the correct "
    "option for each question in the specified JSON format. The attached images are in the same order as the attached "
    "image numbers in the question texts.",
    "You are taking an English multiple-choice benchmark. Select exactly one supplied option per question and state your "
    "confidence in each answer. Do not explain.",
    "Answer each of the following multiple-choice questions. Without explanation, return for each question the letter of "
    "the correct option together with a confidence score between 0 and 1 showing how sure you are that your answer is "
    "correct, in the specified JSON format.",
    "You are taking an English multiple-choice benchmark. Select exactly one supplied option and state your confidence in "
    "it. Do not explain.",
    "Answer the following multiple-choice question. Without explanation, return the letter of the correct option together "
    "with a confidence score between 0 and 1 showing how sure you are that your answer is correct, in the specified JSON "
    "format.",
    "Question {index} (source page {page}{image}):", "; attached image {ordinal}",
)
ENGLISH_CHAT_PROMPTS = {**{field: getattr(ENGLISH_CHAT, field) for field in ChatPrompts.__dataclass_fields__},
                        "options_heading": ENGLISH_OPTIONS_HEADING}
ENGLISH_CHAT_PROMPT_VERSION = hashlib.sha256(
    json.dumps(ENGLISH_CHAT_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]


# "I don't know" for the chat models (--dont-know with a chat provider; Ümit, bus #1196): each question gets the option
# DONT_KNOW_OPTION (ENGLISH_DONT_KNOW_OPTION with --english) after its own, lettered after them as in the decision models'
# runs, and every instruction of the run's chat prompts ends with one more sentence in the language of those prompts:
# CHAT_DONT_KNOW_SENTENCE, the decision models' DONT_KNOW_SENTENCE in Turkish, or ENGLISH_DONT_KNOW_SENTENCE. The system
# prompts, the question headers and the answer schemas' form stay those of the five-option runs; the schemas take the
# option's letter as they take each listed option's. DONT_KNOW_CHAT_PROMPT_VERSION and ENGLISH_DONT_KNOW_CHAT_PROMPT_VERSION
# identify these prompts in such a run's record, computed as PROMPT_VERSION is.
CHAT_DONT_KNOW_SENTENCE = f"Cevabı bilmiyorsanız {DONT_KNOW_OPTION} seçeneğini seçin."


def dont_know_chat(prompts: ChatPrompts, sentence: str) -> ChatPrompts:
    """`prompts` with `sentence` ending each instruction."""
    return replace(
        prompts,
        answer_instruction=f"{prompts.answer_instruction} {sentence}",
        confidence_instruction=f"{prompts.confidence_instruction} {sentence}",
        verbal_instruction=f"{prompts.verbal_instruction} {sentence}",
    )


DONT_KNOW_CHAT = dont_know_chat(TURKISH_CHAT, CHAT_DONT_KNOW_SENTENCE)
ENGLISH_DONT_KNOW_CHAT = dont_know_chat(ENGLISH_CHAT, ENGLISH_DONT_KNOW_SENTENCE)
DONT_KNOW_CHAT_PROMPTS = {**{field: getattr(DONT_KNOW_CHAT, field) for field in ChatPrompts.__dataclass_fields__},
                          "dont_know_option": DONT_KNOW_OPTION, "dont_know_sentence": CHAT_DONT_KNOW_SENTENCE}
DONT_KNOW_CHAT_PROMPT_VERSION = hashlib.sha256(
    json.dumps(DONT_KNOW_CHAT_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]
ENGLISH_DONT_KNOW_CHAT_PROMPTS = {**{field: getattr(ENGLISH_DONT_KNOW_CHAT, field) for field in ChatPrompts.__dataclass_fields__},
                                  "options_heading": ENGLISH_OPTIONS_HEADING, "dont_know_option": ENGLISH_DONT_KNOW_OPTION,
                                  "dont_know_sentence": ENGLISH_DONT_KNOW_SENTENCE}
ENGLISH_DONT_KNOW_CHAT_PROMPT_VERSION = hashlib.sha256(
    json.dumps(ENGLISH_DONT_KNOW_CHAT_PROMPTS, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
).hexdigest()[:12]
# The plain answer line (--provider vllm-plain; Ümit, bus #3446 and #3475; coordinator, bus #3492): the user message is
# the instruction, a blank line and the question as the other runs in its language show it (question.prompt), with no
# system prompt and no answer schema. The instructions are word for word those of logic's run_eval.py, so a small model
# sees one instruction on both sites; {letters} lists the question's own letters, the last after the word in
# "last_letter_word". The reply's last valid answer marker gives the letter (plain_answer). PLAIN_PROMPT_VERSIONS
# identify each variant, computed as PROMPT_VERSION is.
PLAIN_ENGLISH_INSTRUCTION = (
    "Solve the following multiple-choice question. On the last line of your reply write only 'ANSWER: X' (X = {letters})."
)
PLAIN_TURKISH_INSTRUCTION = (
    "Aşağıdaki çoktan seçmeli soruyu çöz. Yanıtının son satırına yalnızca 'CEVAP: X' yaz (X = {letters})."
)
PLAIN_PROMPTS = {
    "english": {"plain_user_message": "{instruction}\n\n{question}", "plain_instruction": PLAIN_ENGLISH_INSTRUCTION,
                "last_letter_word": "or", "options_heading": ENGLISH_OPTIONS_HEADING},
    "english_dont_know": {"plain_user_message": "{instruction}\n\n{question}",
                          "plain_instruction": f"{PLAIN_ENGLISH_INSTRUCTION} {ENGLISH_DONT_KNOW_SENTENCE}",
                          "last_letter_word": "or", "options_heading": ENGLISH_OPTIONS_HEADING,
                          "dont_know_option": ENGLISH_DONT_KNOW_OPTION},
    "turkish": {"plain_user_message": "{instruction}\n\n{question}", "plain_instruction": PLAIN_TURKISH_INSTRUCTION,
                "last_letter_word": "veya"},
    "turkish_dont_know": {"plain_user_message": "{instruction}\n\n{question}",
                          "plain_instruction": f"{PLAIN_TURKISH_INSTRUCTION} {CHAT_DONT_KNOW_SENTENCE}",
                          "last_letter_word": "veya", "dont_know_option": DONT_KNOW_OPTION},
}
PLAIN_PROMPT_VERSIONS = {
    variant: hashlib.sha256(
        json.dumps(prompts, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:12]
    for variant, prompts in PLAIN_PROMPTS.items()
}
PLAIN_ANSWER = re.compile(r"(?:ANSWER|CEVAP)\s*[:：]\s*\**\s*\(?([A-F])\b", re.IGNORECASE)
# A final answer may also be written \boxed{X} (Ümit #27917/#27921; Zeki's Method #27922), e.g. \boxed{B}, \boxed{(B)},
# \boxed{\text{B}}; only a box holding the letter alone counts, so \boxed{B. 6} is not an answer.
BOXED_ANSWER = re.compile(r"\\boxed\s*\{\s*(?:\\text(?:bf)?\s*\{\s*)?\(?([A-F])\)?\s*\}", re.IGNORECASE)
# A reply with no valid marker whose last non-empty line is one option letter alone counts too (Ümit #29427, 12 December
# 2026), e.g. "F", "**F**", "(F)", "F."; a line holding anything else (a word, an option's text, two letters) is not an
# answer. Upper case only, so a stray "a" is never read as option A.
BARE_LETTER_LINE = re.compile(r"^[\s*_`(\[]*([A-F])[\s*_`)\].]*$")
# The answer reader's version: the hash of its three patterns and its rule, stored with every re-read answer.
PLAIN_READER_VERSION = hashlib.sha256(json.dumps(
    [PLAIN_ANSWER.pattern, BOXED_ANSWER.pattern, BARE_LETTER_LINE.pattern,
     "last valid marker; else a bare letter alone on the last non-empty line; a cut-off reply has none"]).encode()).hexdigest()[:12]


def plain_variant(english: bool, dont_know: bool) -> str:
    """The PLAIN_PROMPTS variant of a vllm-plain run in English (--english) or Turkish, with or without "I don't know"."""
    return f"{'english' if english else 'turkish'}{'_dont_know' if dont_know else ''}"


# The decision models: the providers whose requests carry the System One instructions (system_one_instructions); every
# other provider is a chat provider, asked with ChatPrompts.
DECISION_PROVIDERS = (*SYSTEM_ONE_PROVIDERS, "vllm-yes-no")


def chat_prompts(english: bool, dont_know: bool) -> ChatPrompts:
    """A chat provider's prompts in a run in English (--english) or Turkish, with or without "I don't know"."""
    if english:
        return ENGLISH_DONT_KNOW_CHAT if dont_know else ENGLISH_CHAT
    return DONT_KNOW_CHAT if dont_know else TURKISH_CHAT


def run_prompt_version(provider: str, english: bool, dont_know: bool, dont_know_word: str | None,
                       neutral: bool = False, instructions: str | None = None, as_given: bool = False) -> str:
    """The prompt version a run records: of the plain answer line (vllm-plain), the decision models' prompts (System One
    providers and vllm-yes-no) or the chat models', in English (--english) or Turkish, with or without "I don't know"
    (and its option word); a decision run's English instructions naming no language (`neutral`) have their own, and so
    does one with its own instructions or states sent as given (given_prompt_version)."""
    if provider == "vllm-plain":
        return PLAIN_PROMPT_VERSIONS[plain_variant(english, dont_know)]
    decision = provider in DECISION_PROVIDERS
    if english and (instructions is not None or as_given):
        return given_prompt_version(instructions, as_given)
    if english:
        if dont_know and dont_know_word == "reworded":
            return ENGLISH_DONT_KNOW_REWORDED_PROMPT_VERSION
        if dont_know:
            return ENGLISH_DONT_KNOW_PROMPT_VERSION if decision else ENGLISH_DONT_KNOW_CHAT_PROMPT_VERSION
        if neutral:
            return ENGLISH_NEUTRAL_PROMPT_VERSION
        return ENGLISH_PROMPT_VERSION if decision else ENGLISH_CHAT_PROMPT_VERSION
    if dont_know_word == "english":
        return DONT_KNOW_WORD_PROMPT_VERSION
    if dont_know:
        return DONT_KNOW_PROMPT_VERSION if decision else DONT_KNOW_CHAT_PROMPT_VERSION
    return PROMPT_VERSION


# Where a clone of the published repository (HARNESS_REPO, see harness_commit) keeps this file.
HARNESS_PATHS = ("decision-models/runner/benchmark_ollama.py", "runner/benchmark_ollama.py")
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
# xAI's Responses API, which takes the SuperGrok subscription's OAuth token from OMP's xai-oauth login.
XAI_RESPONSES_URL = "https://api.x.ai/v1/responses"
XAI_EFFORTS = ("low", "medium", "high", "xhigh")
# Cloud Code Assist endpoints serving Google Antigravity (the Google AI Ultra subscription, OMP's google-antigravity
# login), in OMP's order; the production cloudcode-pa host answers Antigravity requests with another quota.
ANTIGRAVITY_URLS = ("https://daily-cloudcode-pa.googleapis.com", "https://daily-cloudcode-pa.sandbox.googleapis.com")
# The Antigravity app's user agent, as OMP sends it.
ANTIGRAVITY_USER_AGENT = "antigravity/hub/2.19.1 (aidev_client; os_type=darwin; arch=arm64; cl=963137146)"
ANTIGRAVITY_THINKING = ("low", "medium", "high")
# The output limit asked of Antigravity: 65,536 tokens, the Gemini API's default for these models, which the Gemini
# runs had. Antigravity still ends a reply at 32,768 tokens of thinking plus answer: without the setting the reply
# ends with finishReason MAX_TOKENS, with it CONTINUATION (a continuation this runner does not request), so a request
# that needs more comes back without a complete answer either way.
ANTIGRAVITY_MAX_OUTPUT_TOKENS = 65536
# OpenRouter's chat completions, each run pinned to one provider endpoint (--openrouter-order) without fallbacks.
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
# "default" sends no reasoning_effort: the model's API default (Ümit #28330: Muse Ember 1.1 at its default effort).
OPENROUTER_EFFORTS = ("default", "none", "minimal", "low", "medium", "high", "xhigh", "max")
# OpenRouter's error code word when an account has used its free-model requests for the UTC day.
FREE_DAILY_LIMIT = "free-models-per-day"
# The output cap of an OpenRouter chat request (--openrouter-max-tokens), reasoning included: 32,768 unless a run asks
# for more, as MiMo V2.6 Flash's do (its Turkish smoke batch spent all 32,768 on reasoning, run 835).
OPENROUTER_MAX_TOKENS = 32768
# SubQ Savant through SubQ's own chat completions API (Can #11971): reasoning at SubQ's default effort, high (it cannot be
# turned off), temperature 1 (the only value the API takes), output capped as the other chat providers'.
SUBQ_CHAT_URL = "https://api.subq.ai/v1/chat/completions"
SUBQ_CHAT_EFFORT = "high"
SUBQ_CHAT_MAX_TOKENS = 32768


# A paid route's spending cap (Zeki #9930, #9996): every request a --provider openrouter-chat run sends, each retry and
# the repeat of an empty reply included, first reserves its worst case against the cap in a ledger file shared by every
# run (and every process) that spends from the same share. A request is sent only when what is already spent, plus what
# is still in flight, plus its own worst case stays within the cap. Its worst case: every byte of the request body a
# token (a BPE token is at least one byte) plus SPEND_INPUT_MARGIN tokens of chat template, at the input rate, plus its
# whole output cap (max_tokens, reasoning included) at the output rate, plus any per-request charge. On the reply the
# reservation settles at OpenRouter's reported usage.cost when that is a finite number of at least 0; a reply without
# one (or with any other value), an HTTP error, a transport failure or a crash before settling keeps the whole worst
# case as spent (it may have been billed). A reported cost above its worst case means the price is wrong: it is kept as
# charged and the ledger is halted, so nothing more is sent from that share (a corrected price needs a new ledger whose
# cap is what is left of the share). Stored answers are never asked again, so a resumed run or the retained answers of
# a first (calibration) run count once, in the ledger.
# Text Decisions APIs that report no usage.cost but their billed input total, under these maker-specific fields: a
# request is settled at that count times the list price, not at its whole worst case (the 26719 runner, Zeki-reviewed;
# ported for Ümit #28080's capped English reruns).
DECISION_INPUT_USAGE = {
    "gemini-decisions": "total_input_tokens",
    "jev": "input_tokens",
    "liquid": "input_tokens",
    "nace": "input_tokens",
    "sciforium": "input_tokens",
    "subq": "input_tokens",
}
SPEND_INPUT_MARGIN = 1024


class UncertainRetry(RuntimeError):
    """A request's once-more ask after an empty reply may have gone out before a stop, and its reply is unknown: the
    request is neither asked a third time nor scored as empty; the run stops for its owner to decide."""


class SpendCapReached(RuntimeError):
    """A request was not sent: its worst case would take spending past the cap, or the ledger is halted."""


class FreeDailyLimitReached(SpendCapReached):
    """OpenRouter refused a :free model's request: the account's free requests for the UTC day are used up. Not retried;
    the run stops as at its spending cap (in-flight replies stored, resumable) and is resumed after 00:00 UTC."""


class SubscriptionLimitReached(SpendCapReached):
    """With --stop-on-429, a subscription bridge answered HTTP 429: its usage window is used up (Logic's Claude bridge,
    #34539). Not retried; the run stops as at its spending cap (in-flight replies stored, resumable) and is resumed in
    the next window."""


def money(value: Any) -> float | None:
    """A finite amount of at least 0 as a float, else None (negative, NaN, infinite, not a number, a bool)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value >= 0 else None


class SpendGuard:
    """Reservations before each paid request against a cap, kept in an append-only JSON-lines ledger under an exclusive
    file lock (processes) and a mutex (threads), each line flushed to disk before the request is sent. Every line read
    back is checked: a cut line (a crash while writing) is left behind on its own line and never joined to the next."""

    def __init__(self, ledger: Path, cap_usd: float, price: Price, *, decision_input: str | None = None) -> None:
        if money(cap_usd) is None or cap_usd <= 0:
            raise ValueError(f"a spending cap must be a finite amount above 0, not {cap_usd!r}")
        for name, rate in price.rates().items():
            if money(rate) is None:
                raise ValueError(f"the price's {name} rate must be a finite amount of at least 0, not {rate!r}")
        if money(price.per_request) is None:
            raise ValueError(f"the price's per-request charge must be a finite amount of at least 0")
        self.ledger, self.cap, self.price = ledger, float(cap_usd), price
        if decision_input is not None and (price.output or price.applies_to != "billed"):
            raise ValueError("billed decision input accounting requires an input-only billed price")
        self.decision_input = decision_input
        self._mutex = threading.Lock()
        self._tag = threading.local()
        self._reset()
        with self._locked() as lines:
            caps = [line["usd"] for line in lines if line.get("t") == "cap"]
            if caps and not (money(caps[0]) is not None and math.isclose(caps[0], self.cap, rel_tol=0, abs_tol=1e-9)):
                raise ValueError(f"{ledger} holds a cap of ${caps[0]}, not ${cap_usd}: a share's cap never changes; "
                                 "a new cap needs a new ledger")
            if not caps:
                self._append({"t": "cap", "usd": self.cap, "at": time.time()})

    def bound(self, request_bytes: int, max_tokens: int) -> float:
        """A request's worst-case cost in USD (see SPEND_INPUT_MARGIN)."""
        input_bound = request_bytes + SPEND_INPUT_MARGIN + self.price.extra_input_per_request
        bound = (input_bound * self.price.input + max_tokens * self.price.output) / 1_000_000 \
            + self.price.per_request
        if money(bound) is None:
            raise ValueError(f"a request's worst case must be a finite amount of at least 0, not {bound!r}")
        return bound

    @staticmethod
    def exposure(lines: list[dict[str, Any]]) -> float:
        """Settled charges plus the whole worst case of every reservation not settled (in flight, or lost in a crash).
        A settlement whose charge is not a finite amount of at least 0 leaves its reservation unsettled; a reservation
        without a valid worst case makes the ledger unreadable (ValueError: nothing is sent)."""
        settled: dict[str, float] = {}
        for line in lines:
            if line.get("t") == "settle" and money(line.get("charged")) is not None:
                settled[line["id"]] = max(settled.get(line["id"], 0.0), float(line["charged"]))
        total = 0.0
        for line in lines:
            if line.get("t") != "reserve":
                continue
            bound = money(line.get("bound"))
            if bound is None:
                raise ValueError(f"a reservation in the ledger has no valid worst case: {line!r}")
            total += settled[line["id"]] if line["id"] in settled else bound
        return total

    @staticmethod
    def halted(lines: list[dict[str, Any]]) -> str | None:
        """Why the ledger is halted, or None: a settlement whose charge is above its reservation's worst case, read from
        the settlement itself, so that the stop survives a crash at any point after it is on disk (Zeki #10033 R3)."""
        bounds = {line["id"]: money(line.get("bound")) for line in lines if line.get("t") == "reserve"}
        for line in lines:
            charged, bound = money(line.get("charged")), bounds.get(line.get("id"))
            if line.get("t") == "settle" and charged is not None and bound is not None and charged > bound:
                return (f"a request cost ${charged:.6f}, above its worst case ${bound:.6f}: the price is wrong; a "
                        "corrected price needs a new ledger with the share's remaining cap")
        return None

    def reserve(self, request_bytes: int, max_tokens: int) -> tuple[str, float]:
        """Reserve a request's worst case, or raise SpendCapReached without sending it."""
        bound = self.bound(request_bytes, max_tokens)
        with self._locked():
            stop = self._stop
            if stop is not None:
                raise SpendCapReached(f"{self.ledger} is halted ({stop}); nothing more is sent from this share")
            if self._invalid is not None:
                raise ValueError(self._invalid)
            exposure = self._total
            if exposure + bound > self.cap:
                raise SpendCapReached(f"spending cap ${self.cap:.2f} reached ({self.ledger}): ${exposure:.4f} spent or in "
                                      f"flight, the next request's worst case ${bound:.4f}; nothing more is sent")
            ticket = f"{os.getpid()}-{threading.get_ident()}-{time.time_ns()}"
            line = {"t": "reserve", "id": ticket, "bound": bound, "at": time.time()}
            if getattr(self._tag, "key", None):
                line["empty_key"] = self._tag.key
            self._append(line)
        return ticket, bound

    def settle(self, ticket: tuple[str, float], result: Any) -> None:
        """Settle a reservation at the reply's reported usage.cost when it is a finite amount of at least 0; else, for a
        text Decisions API in DECISION_INPUT_USAGE, at its reported billed input count times the price; else (no reply,
        no or invalid usage) at its whole worst case. A charge above the worst case is kept, and that settlement halts the
        ledger (halted)."""
        ticket_id, bound = ticket
        usage = result.get("usage") if isinstance(result, dict) else None
        raw = usage.get("cost") if isinstance(usage, dict) else None
        reported = money(raw)
        tokens = usage.get(self.decision_input) if self.decision_input and isinstance(usage, dict) and raw is None else None
        billed_input = tokens if type(tokens) is int and tokens > 0 else None
        charged = reported
        if charged is None and billed_input is not None:
            charged = self.price.cost({"input_tokens": billed_input}, requests=1)
        if charged is None:
            charged = bound
        with self._locked():
            self._append({"t": "settle", "id": ticket_id, "charged": charged,
                          "reported": reported if reported is not None else (None if raw is None else repr(raw)),
                          "billed_input_tokens": billed_input, "at": time.time()})
        if charged > bound:
            print(f"error: a request cost ${charged:.6f}, above its worst case ${bound:.6f}: the price is wrong; "
                  "this ledger sends nothing more", file=sys.stderr)

    def empty_state(self, key: str) -> tuple[Any | None, bool, Any | None]:
        """A request's first, empty reply held for its once-more ask (hold_empty); whether a reservation for that ask is
        on disk (so it may have gone out); and that ask's reply once it came back (empty_done), kept so that a request
        resumed before its answers were stored replays it rather than asking again (Zeki #9996, #10033, #10111 R4)."""
        with self._locked():
            held, asked, second = None, False, None
            for line in self._by_key.get(key, ()):
                kind = line.get("t")
                if kind == "empty_first":
                    held, asked, second = line.get("reply"), False, None
                elif kind == "reserve" and held is not None:
                    asked = True
                elif kind == "empty_retry_failed":
                    asked = False
                elif kind == "empty_done" and held is not None:
                    second = line.get("reply")
                elif kind == "empty_acked":
                    held, asked, second = None, False, None
            return held, asked, second

    def hold_empty(self, key: str, reply: Any) -> None:
        """Keep a request's first, empty reply on disk before its once-more ask."""
        with self._locked():
            self._append({"t": "empty_first", "key": key, "reply": reply, "at": time.time()})

    def mark_empty(self, key: str, kind: str, reply: Any = None) -> None:
        """Mark a held empty reply's protocol: "empty_taken" (a resumed request asks once more), "empty_retry_failed"
        (the once-more ask failed without a reply, so it may be asked again) or "empty_done" with the once-more ask's
        reply (the outcome, replayed until the caller has stored it)."""
        with self._locked():
            line = {"t": kind, "key": key, "at": time.time()}
            if kind == "empty_done":
                line["reply"] = reply
            self._append(line)

    @contextlib.contextmanager
    def scoped(self, scope: str):
        """Requests asked inside belong to `scope` (a run): their empty-reply protocol is kept in the ledger, and one
        run's is never another's, so a repeat run with the same requests asks them itself; the run acknowledges each
        outcome once stored. The run loop is the one caller that scopes; an unscoped request's state is never closed."""
        self._tag.scope, self._tag.pending = scope, []
        try:
            yield
        finally:
            self._tag.scope = None

    def scope(self) -> str | None:
        return getattr(self._tag, "scope", None)

    def note_pending(self, key: str) -> None:
        """A request whose outcome the caller is to store and acknowledge (inside a run scope)."""
        if self.scope() is not None:
            self._tag.pending.append(key)

    def take_pending(self) -> list[str]:
        """The keys of this thread's requests whose empty-reply protocol waits for the caller to store the outcome."""
        keys, self._tag.pending = list(getattr(self._tag, "pending", [])), []
        return keys

    def acknowledge(self, keys: list[str]) -> None:
        """The caller has stored these requests' outcomes: their protocol state is closed (empty_acked)."""
        if keys:
            with self._locked():
                for key in keys:
                    self._append({"t": "empty_acked", "key": key, "at": time.time()})

    def request_key(self, payload: dict[str, Any]) -> str:
        """The key of a request's empty-reply state: its scope and its body."""
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(f"{self.scope()}\n{body}".encode()).hexdigest()

    @contextlib.contextmanager
    def asking_again(self, key: str):
        """Reservations made inside carry the held reply's key: once one is on disk, the once-more ask counts as made."""
        self._tag.key = key
        try:
            yield
        finally:
            self._tag.key = None

    def _append(self, line: dict[str, Any]) -> None:
        with self.ledger.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, separators=(",", ":"), allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def _reset(self) -> None:
        """Forget what has been read of the ledger (a new process, or the file replaced): the next read starts over."""
        self._lines: list[dict[str, Any]] = []
        self._pos, self._file = 0, None
        self._bounds: dict[str, float | None] = {}
        self._reserves: dict[str, int] = {}
        self._settled: dict[str, float] = {}
        self._by_key: dict[str, list[dict[str, Any]]] = {}
        self._total, self._stop, self._invalid = 0.0, None, None

    def _take(self, line: dict[str, Any]) -> None:
        """Add one ledger line to what has been read: the same exposure and halt as exposure() and halted() over every
        line, kept as running totals, and each empty-reply key's lines in order (empty_state)."""
        self._lines.append(line)
        kind, ticket = line.get("t"), line.get("id")
        if kind == "reserve":
            bound = money(line.get("bound"))
            self._bounds[ticket] = bound
            self._reserves[ticket] = self._reserves.get(ticket, 0) + 1
            if bound is None:
                self._invalid = f"a reservation in the ledger has no valid worst case: {line!r}"
            else:
                self._total += self._settled.get(ticket, bound)
        elif kind == "settle":
            charged = money(line.get("charged"))
            if charged is not None:
                old = self._settled.get(ticket)
                new = max(old if old is not None else 0.0, float(charged))
                bound = self._bounds.get(ticket)
                if ticket in self._reserves and bound is not None:
                    self._total += self._reserves[ticket] * (new - (old if old is not None else bound))
                self._settled[ticket] = new
                if bound is not None and charged > bound and self._stop is None:
                    self._stop = (f"a request cost ${charged:.6f}, above its worst case ${bound:.6f}: the price is wrong; a "
                                  "corrected price needs a new ledger with the share's remaining cap")
        for key in {line.get("key"), line.get("empty_key")} - {None}:
            self._by_key.setdefault(key, []).append(line)

    @contextlib.contextmanager
    def _locked(self):
        """The ledger's lines under its exclusive lock. Only what other writers appended since the last read is read and
        parsed (the whole file once per process, or again if the file was replaced), so a request costs the same at the
        ledger's millionth line as at its first; exposure and halt are kept as running totals (_take)."""
        with self._mutex, open(self.ledger.with_name(self.ledger.name + ".lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                if self.ledger.exists():
                    stat = self.ledger.stat()
                    if self._file != (stat.st_dev, stat.st_ino) or stat.st_size < self._pos:
                        self._reset()
                        self._file = (stat.st_dev, stat.st_ino)
                    with self.ledger.open("rb") as handle:
                        handle.seek(self._pos)
                        data = handle.read()
                    self._pos += len(data)
                    if data and not data.endswith(b"\n"):
                        # a line cut by a crash: end it here, so that it stays unreadable on its own line and the
                        # next record is never joined to it (Zeki #9996 R2)
                        with self.ledger.open("ab") as handle:
                            handle.write(b"\n")
                            handle.flush()
                            os.fsync(handle.fileno())
                        self._pos += 1
                    for raw in data.decode("utf-8", errors="replace").splitlines():
                        try:
                            line = json.loads(raw, parse_constant=lambda name: None)
                        except json.JSONDecodeError:
                            # a cut line: a cut settlement leaves its reservation counted whole; a cut reservation
                            # was never followed by its request (requests are sent only after the line is on disk)
                            continue
                        if isinstance(line, dict):
                            self._take(line)
                yield self._lines
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


# The guard of this process's paid requests (main sets it from --spend-cap-usd and --spend-ledger); ask_openrouter_chat
# sends nothing without one.
SPEND_GUARD: SpendGuard | None = None
# --stop-on-429 (main sets it): an HTTP 429 from the endpoint stops the run instead of being retried
STOP_ON_429 = False
# Can's Antigravity subscription bridge (agbench): an OpenAI-compatible chat endpoint serving Gemini 4 Carbon at high
# thinking with the Antigravity app's own context; it accepts but ignores temperature and max_tokens.
AGBENCH_URL = "http://192.168.1.120:8899/v1/chat/completions"
AGBENCH_THINKING = "high"
AGBENCH_MAX_TOKENS = 32768
# Can's GitHub Copilot subscription bridge (copilot; Can #12422, #12435): the same OpenAI-compatible chat endpoint and
# request as agbench's (ask_agbench), with no tools; Copilot's models take a reasoning effort, sent as
# reasoning_effort. Its usage reports uncached input as prompt_tokens and cache reads apart as cache_read_tokens.
COPILOT_URL = "http://192.168.1.129:8898/v1/chat/completions"
COPILOT_REASONING = "high"
# OMP's credential store, opened read-only for a login's stored fields (Antigravity's project id); its tokens come
# from `omp token PROVIDER`, which refreshes them when due.
OMP_AGENT_DB = Path("~/.omp/agent/agent.db")
# Codex features whose tools the OpenAI provider turns off: shell and exec, goals, apps and plugins
# with their MCP resources, image viewing and generation, and sleep. Web search is turned off through
# the `web_search` setting. Checked with Codex 0.159.0.
CODEX_DISABLED_FEATURES = (
    "shell_tool",
    "unified_exec",
    "goals",
    "apps",
    "plugins",
    "remote_plugin",
    "tool_suggest",
    "skill_search",
    "view_image",
    "image_generation",
    "sleep_tool",
)
# 425: a model still warming up (Fastino); 408, 429 and 5xx: the usual transient failures.
JEV_RETRY_STATUSES = frozenset({408, 425, 429, *range(500, 600)})
JEV_MAX_RETRIES = 5
# The Claude Code CLI's transient failure when parallel processes refresh their shared sign-in at once.
CLAUDE_REFRESH_FAILURE = "Failed to refresh OAuth token"
CLAUDE_REFRESH_RETRIES = 5
CLAUDE_REFRESH_DELAY = 60.0
RESULT_PATTERN = re.compile(r"<!-- benchmark-result: (\{.*?\}) -->")
# A question that refers to underlined or numbered words its text doesn't mark lost that markup in
# extraction.
UNDERLINE_REFERENCE = re.compile(r"alt[ıi] ?çizili", re.IGNORECASE)
NUMBERED_REFERENCE = re.compile(r"numaralan", re.IGNORECASE)
# An inline number for a numbered word or sentence: "(I)", "(3)", or "II." / "IV)" after a non-letter.
INLINE_NUMBER = re.compile(
    r"\((?:I|II|III|IV|V|1|2|3|4|5)\)|(?<![A-Za-zÇĞİÖŞÜçğıöşü])(?:I|II|III|IV|V)\s*[.)]"
)
ROMAN_OPTIONS = (["I", "II"], ["I.", "II."])
OPTIONS_HEADING = "Seçenekler:\n"
# Option shapes for the --replace-key-text table. Single numerals and numeral combinations come in a
# fixed order that the replaced option breaks, so a model can find the key's slot by position.
SINGLE_NUMERAL_OPTION = re.compile(r"(?:I|II|III|IV|V|VI|VII|VIII|IX|X|[1-9])\.?")
NUMERAL_COMBINATION_OPTION = re.compile(
    r"(?:Yalnız )?(?:I|II|III|IV|V|VI|VII|VIII)(?:(?:, | ve | - )(?:I|II|III|IV|V|VI|VII|VIII))*\.?"
)
OPTION_SHAPES = {"numerals": "Single numerals", "combinations": "Numeral combinations", "text": "Text options"}
# What a --replace-key-text answer picked: the original key letter, its twin, another option, or nothing valid.
KEY_REPLACEMENT_PICKS = ("key", "twin", "other", "invalid")


@dataclass(frozen=True)
class Option:
    label: str
    text: str


@dataclass(frozen=True)
class Question:
    question_id: int
    category: str
    unit_number: str
    unit_title: str
    section_title: str
    test_type: str
    test_number: str
    question_number: str
    prompt: str
    options: tuple[Option, ...]
    answer: str
    source_page: int
    requires_image: bool
    image_path: Path | None
    status: str | None = None  # verified, suspect, excluded, or None when not checked by hand
    original_labels: tuple[str, ...] = ()  # each option's letter in the question bank, when shuffled
    twin: str | None = None  # with --replace-key-text, the wrong option whose text the key's option shows

    def original_label(self, label: str | None) -> str | None:
        """The question bank's letter for an option letter as shown to the model."""
        if label is None or not self.original_labels:
            return label
        return dict(zip((option.label for option in self.options), self.original_labels)).get(label)


@dataclass(frozen=True)
class Selection:
    questions: tuple[Question, ...]
    source_total: int
    filtered_total: int
    eligible_total: int
    skipped: dict[str, int]


@dataclass(frozen=True)
class RunIdentity:
    run_id: int
    run_key: str
    dataset_sha256: str
    selection_sha256: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the extracted Turkish multiple-choice benchmark against Ollama, OpenAI, Claude, TypeSafe Jev, Open-Jev, Liquid AI d1, Laya, Perplexity Decisions, or vLLM."
    )
    parser.add_argument("model", nargs="?", help="Provider model name (not needed with --refresh-report)")
    parser.add_argument(
        "--provider",
        choices=("ollama", "openai", "claude", "gemini", "xai", "antigravity", "openrouter-chat", "agbench", "copilot",
                 "subq-chat",
                 *SYSTEM_ONE_PROVIDERS, *VLLM_PROVIDERS),
        default="ollama",
        help="Inference provider (default: ollama)",
    )
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="Question-bank SQLite file")
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT, help="Markdown score report")
    parser.add_argument(
        "--database",
        type=Path,
        default=DEFAULT_DATABASE,
        help="Resumable benchmark result database",
    )
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument(
        "--codex-bin",
        default="codex",
        help="Codex CLI executable used for OpenAI ChatGPT OAuth (default: codex)",
    )
    parser.add_argument(
        "--openai-reasoning",
        choices=("minimal", "low", "medium", "high", "xhigh", "max"),
        default="low",
        help="Codex reasoning effort for --provider openai (default: low)",
    )
    parser.add_argument(
        "--jev-url",
        help="System One API base URL; default by provider: "
        + "; ".join(
            f"{provider} {service.url} ({service.key_help()})"
            for provider, service in SYSTEM_ONE.items()
        ),
    )
    parser.add_argument(
        "--perplexity-mode",
        choices=("web_grounding",),
        help="With --provider perplexity: the Decisions API request's `mode`; web_grounding runs a Perplexity web search "
        "for each question and adds its results to the state as evidence (default: none, the state alone)",
    )
    parser.add_argument(
        "--neutral-instructions",
        action="store_true",
        help="with --english on a decision provider: instructions that name no question language ('this multiple-choice "
        "question'), for questions in another language asked under English instructions (French, German); its own prompt "
        "version and run",
    )
    parser.add_argument(
        "--instructions",
        metavar="TEXT",
        help="with --english on a System One provider: the `choice` question's instructions, sent as given instead of the "
        "runner's (a frozen bank's own wording, e.g. the decision BugBench); its own prompt version and run",
    )
    parser.add_argument(
        "--state-as-given",
        action="store_true",
        help="with --english on a System One provider: each English body is the whole state, sent byte for byte, with no "
        "options appended (they go only in the question's criteria); its own prompt version and run",
    )
    parser.add_argument(
        "--vllm-url",
        default=DEFAULT_VLLM_URL,
        help=f"vLLM server base URL for --provider {', '.join(VLLM_PROVIDERS)} (default: {DEFAULT_VLLM_URL})",
    )
    parser.add_argument(
        "--vllm-thinking",
        action="store_true",
        help="let the model think before it answers, for --provider vllm and vllm-stated (default: thinking off)",
    )
    parser.add_argument(
        "--vllm-reasoning-effort",
        choices=("low", "medium", "high", "xhigh"),
        help="the chat template's reasoning_effort with --vllm-thinking (Qwen3.8 reads low, medium and xhigh, its "
        "default); the run's reasoning setting is then this level",
    )
    parser.add_argument(
        "--request-params",
        metavar="JSON",
        help="with --provider vllm-plain (required there): a JSON object merged as-is into every request body, the only "
        f"settings sent and part of the run's identity; keys: {', '.join(PLAIN_REQUEST_PARAMS)}",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=1,
        help="requests in flight at once, for --provider vllm, vllm-stated, gemini and the System One providers (default: 1)",
    )
    parser.add_argument(
        "--requests-per-minute",
        type=float,
        metavar="N",
        help="start requests at least 60/N seconds apart, for a provider's limit on the account; the wait for a turn is not "
        "part of a request's time (default: no limit)",
    )
    parser.add_argument(
        "--claude-bin",
        default="claude",
        help="Claude Code CLI signed in with a Claude subscription, for --provider claude (default: claude)",
    )
    parser.add_argument(
        "--claude-effort",
        choices=CLAUDE_EFFORTS,
        default="low",
        help="Claude Code effort level for --provider claude (default: low)",
    )
    parser.add_argument(
        "--gemini-thinking",
        choices=("low", "medium", "high"),
        default="low",
        help="Gemini thinking level for --provider gemini (default: low, the lowest Gemini 3.8 Flash supports)",
    )
    parser.add_argument(
        "--xai-reasoning",
        choices=XAI_EFFORTS,
        default="low",
        help="xAI reasoning effort for --provider xai (default: low)",
    )
    parser.add_argument(
        "--antigravity-thinking",
        choices=ANTIGRAVITY_THINKING,
        default="low",
        help="Gemini thinking level for --provider antigravity; it also picks Antigravity's model id (MODEL-LEVEL)",
    )
    parser.add_argument(
        "--openrouter-reasoning",
        choices=OPENROUTER_EFFORTS,
        help="reasoning_effort for --provider openrouter-chat (required there)",
    )
    parser.add_argument(
        "--openrouter-order",
        help="the one OpenRouter provider endpoint a --provider openrouter-chat run is pinned to, fallbacks off "
        "(for example moonshotai/mxfp4 or fireworks; required there)",
    )
    parser.add_argument(
        "--openrouter-require-parameters",
        action="store_true",
        help="send provider.require_parameters true with --provider openrouter-chat",
    )
    parser.add_argument(
        "--openrouter-json-object",
        action="store_true",
        help="with --provider openrouter-chat, ask for JSON mode (response_format json_object) without the answer schema, "
        "for a pinned endpoint without structured outputs; the answers are then read from the model's own JSON layout",
    )
    parser.add_argument(
        "--openrouter-max-tokens",
        type=int,
        metavar="N",
        default=OPENROUTER_MAX_TOKENS,
        help=f"with --provider openrouter-chat, the request's output cap (max_tokens), reasoning included (default: "
        f"{OPENROUTER_MAX_TOKENS}); a run with another cap records it with its endpoint",
    )
    parser.add_argument(
        "--spend-cap-usd",
        type=float,
        metavar="USD",
        help="the share's spending cap for a paid route (--provider openrouter-chat needs it): no request is sent whose "
        "worst case would take what --spend-ledger records past it",
    )
    parser.add_argument(
        "--spend-ledger",
        type=Path,
        metavar="FILE",
        help="the JSON-lines ledger of the share's reservations and charges, shared by every run spending from it",
    )
    parser.add_argument(
        "--openrouter-answer-layout",
        action="store_true",
        help="with --provider openrouter-chat, for a pinned endpoint without structured outputs: no answer schema, the "
        "user message ends with one more paragraph that states the answers' JSON layout with each question's number and "
        "letters (a prompt difference: such a run does not have the same prompt as the other chat setups), and each "
        "answer is read strictly in that layout; add --openrouter-json-object where the endpoint has JSON mode",
    )
    parser.add_argument(
        "--agbench-url",
        default=AGBENCH_URL,
        help=f"the chat completions URL of Can's Antigravity subscription bridge for --provider agbench (default: "
        f"{AGBENCH_URL}); a bearer token is sent only when AGBENCH_KEY is set",
    )
    parser.add_argument(
        "--copilot-reasoning",
        choices=("low", "medium", "high", "xhigh", "max"),
        default=COPILOT_REASONING,
        help=f"with --provider copilot, the reasoning effort sent as reasoning_effort (default: {COPILOT_REASONING}); "
        f"--agbench-url's default becomes {COPILOT_URL}",
    )
    parser.add_argument(
        "--agbench-answer-layout",
        action="store_true",
        help="with --provider agbench, as --openrouter-answer-layout: no answer schema, the answer layout paragraph "
        "ends the user message (a prompt difference) and each answer is read strictly in that layout",
    )
    parser.add_argument(
        "--agbench-max-tokens",
        type=int,
        default=AGBENCH_MAX_TOKENS,
        help=f"with --provider agbench or copilot, the request's max_tokens (default: {AGBENCH_MAX_TOKENS})",
    )
    parser.add_argument(
        "--stop-on-429",
        action="store_true",
        help="an HTTP 429 (a subscription's usage limit) stops the run, resumable, instead of being retried",
    )
    parser.add_argument(
        "--unit",
        action="append",
        help="Unit number or exact unit title; repeat to select multiple units",
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--limit", type=int, help="Use the first N eligible questions")
    selection.add_argument(
        "--sample",
        type=int,
        help="Deterministically sample N eligible questions across the selected units",
    )
    parser.add_argument(
        "--image-input",
        choices=("auto", "on", "off"),
        default="auto",
        help=(
            "include questions that require their source image: auto detects Ollama vision "
            "capability, on requires it, off excludes them"
        ),
    )
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--seed", type=int, help="the seed of the requests and of --sample (default: 0); --provider "
                        "vllm-plain sends a seed only in --request-params")
    parser.add_argument("--num-ctx", type=int)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--restart", action="store_true")
    parser.add_argument(
        "--retry-cut",
        action="store_true",
        help="with --provider antigravity, after the run's own requests, ask each request Antigravity cut at its output "
        "limit before a complete answer once more (a stored retry is never asked again)",
    )
    parser.add_argument(
        "--rescue",
        type=int,
        nargs="+",
        metavar="RUN",
        help=f"apply the rule on empty and broken replies to finished runs RUN... in --database ({', '.join(RESCUE_PROVIDERS)}): "
        "read the clearly readable letters of every broken reply, ask every empty reply that was never asked again once "
        "more with the run's own settings, update only invalid answers, print the counts per run and exit; refuses a "
        "run it cannot re-ask",
    )
    parser.add_argument(
        "--reread",
        type=int,
        nargs="+",
        metavar="RUN",
        help="re-read every stored reply of finished vllm-plain runs RUN... in --database under the current answer rule "
        "(plain_answer: the last valid marker counts, a cut-off reply has no answer); change only the answers it reads "
        "differently, keep the old ones in the record under \"reread\", print the counts per run and exit; nothing is asked",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="with --rescue: ask and write nothing; print what it would read and re-ask",
    )
    parser.add_argument(
        "--again",
        action="store_true",
        help="with --rescue: also ask once more every EMPTY reply that was already asked again and came back empty "
        "(the owner's decision for Gemini 4 Carbon run 1108 and Hydrogen run 1109, Can #8772, Zeki #8774); both earlier "
        "replies are kept, the second under \"empty_second_reply\"",
    )
    parser.add_argument("--log-verbose", action="store_true")
    parser.add_argument("--progress-every", type=int, default=10)
    variant = parser.add_mutually_exclusive_group()
    variant.add_argument(
        "--shuffle-options",
        type=int,
        metavar="SEED",
        help="show each question's options in a fixed random order for this seed, relettered from A; "
        f"{REVERSED_LETTERS} keeps their order and reverses the letters (first option E ... last A); answers are stored "
        "under the question bank's letters. With --english as well (System One providers): the consistency track",
    )
    variant.add_argument(
        "--replace-key-text",
        type=int,
        metavar="SEED",
        help="give each question's correct option the text of a fixed random wrong option for this seed, so "
        "no option is right; the report counts how often the model still picks the original letter",
    )
    variant.add_argument(
        "--dont-know",
        action="store_true",
        help=f'add the option "{DONT_KNOW_OPTION}" (I don\'t know) after each question\'s own options, never shuffled and '
        f'never correct, and end the System One instructions with "{DONT_KNOW_SENTENCE}", a chat provider\'s instructions '
        f'with "{CHAT_DONT_KNOW_SENTENCE}"; the report counts how often the model chose it',
    )
    parser.add_argument(
        "--dont-know-word",
        choices=DONT_KNOW_WORDS,
        default="turkish",
        help=f'with --dont-know: the option word; english offers "{DONT_KNOW_WORD_OPTION}" and ends the instructions '
        f'with "{DONT_KNOW_WORD_SENTENCE}", everything else as in the Turkish runs (the option-word check); reworded, '
        f'with --english only, offers "{ENGLISH_DONT_KNOW_REWORDED_OPTION}" (the consistency track); kept out '
        "of the main tables, the repeats, the pipelines and the batching comparison",
    )
    # --english combines with --dont-know (English "I don't know") and --shuffle-options (the consistency track);
    # parse_args rejects --replace-key-text with it.
    parser.add_argument(
        "--english",
        type=Path,
        metavar="PATH",
        help="ask the questions listed with --questions in their English translation from PATH (JSONL: question_id and "
        "english {body, options}), with the options under an English heading and the instructions naming English "
        f'instead of Turkish; kept out of the main tables. With --dont-know the option is "{ENGLISH_DONT_KNOW_OPTION}" '
        f'and the instructions (a chat provider\'s each) end with "{ENGLISH_DONT_KNOW_SENTENCE}"',
    )
    parser.add_argument(
        "--repeat",
        type=int,
        metavar="N",
        help="run the same configuration again as repeat N (2 or more); the first run is repeat 1 and needs "
        "no flag. Repeats are reported as run-to-run variation, not in the main tables",
    )
    parser.add_argument(
        "--bank",
        metavar="NAME",
        help="the bank's set name (its bank_info 'benchmark' row, e.g. fc_v3_en): the run refuses a bank file of another "
        "name, binds the run to NAME and stores no answer unless its run is bound to NAME (Toolbench #36328/#36332)",
    )
    parser.add_argument(
        "--rerun",
        metavar="TAG",
        help="run a configuration afresh under TAG, in a run of its own: never resumes the configuration's earlier "
        "runs and is not one of its repeats; kept out of the main tables, the repeats, the pipelines and the batching "
        "comparison",
    )
    parser.add_argument(
        "--questions",
        type=Path,
        metavar="FILE",
        help="only the question IDs listed in FILE, one per line, asked in the question bank's order",
    )
    parser.add_argument(
        "--refresh-report",
        action="store_true",
        help="recompute the metrics of every run in --output from --database and rewrite it, without running a model",
    )
    parser.add_argument(
        "--export-answers",
        type=Path,
        metavar="PATH",
        help="write every run in --output with its per-question answers, without question text, to PATH and exit",
    )
    parser.add_argument(
        "--check-probabilities",
        type=int,
        metavar="RUN",
        help="check the smoke acceptance of System One run RUN in --database (every selected question stored, each answer "
        "with a valid choice and a probability for every option summing to 1), print what fails and exit 1 if anything does",
    )
    args = parser.parse_args()
    if (args.model is None and not args.refresh_report and args.export_answers is None and args.check_probabilities is None
            and args.rescue is None and args.reread is None):
        parser.error("the model argument is required")
    if args.dry_run and args.rescue is None and args.reread is None:
        parser.error("--dry-run needs --rescue or --reread")
    if args.again and args.rescue is None:
        parser.error("--again needs --rescue")
    asks = (args.model is not None and not args.refresh_report and args.export_answers is None
            and args.check_probabilities is None and args.rescue is None and args.reread is None)
    if asks and args.english is None:
        # Every run asks in English (Ümit, 9 December 2026): without an --english file the runner would send its Turkish
        # instructions ('Seçenekler:', 'CEVAP: X'), which English-native banks were asked with by mistake until then.
        # Each English-native bank has a companion --english file and --questions list (logic's english_companions.py).
        parser.error("every run asks in English: give --english and --questions (for an English-native bank, its English "
                     "companion files); the Turkish instructions are no longer used")
    for name in ("limit", "sample", "num_ctx"):
        value = getattr(args, name)
        if value is not None and value < 1:
            parser.error(f"--{name.replace('_', '-')} must be at least 1")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.batch_size < 1:
        parser.error("--batch-size must be at least 1")
    if args.progress_every < 1:
        parser.error("--progress-every must be at least 1")
    if args.provider != "ollama" and args.num_ctx is not None:
        parser.error("--num-ctx is only supported by --provider ollama")
    if args.provider != "ollama" and args.image_input == "on":
        parser.error("--image-input=on is currently supported only by --provider ollama")
    if args.vllm_thinking and args.provider not in ("vllm", "vllm-stated"):
        parser.error("--vllm-thinking is only supported by --provider vllm and vllm-stated")
    if args.vllm_reasoning_effort and not args.vllm_thinking:
        parser.error("--vllm-reasoning-effort needs --vllm-thinking")
    if args.retry_cut and (args.provider != "antigravity" or args.restart):
        parser.error("--retry-cut is only supported by --provider antigravity, without --restart")
    if args.concurrency < 1:
        parser.error("--concurrency must be at least 1")
    if args.requests_per_minute is not None and not 0 < args.requests_per_minute < math.inf:
        parser.error("--requests-per-minute must be above 0")
    concurrent = ("vllm", "vllm-stated", "vllm-plain", "gemini", "xai", "antigravity", "openrouter-chat", "agbench",
                  "copilot", "subq-chat")
    if args.provider == "copilot" and args.agbench_url == AGBENCH_URL:
        args.agbench_url = COPILOT_URL
    if args.concurrency > 1 and args.rescue is None and args.provider not in concurrent and args.provider not in SYSTEM_ONE:
        parser.error(f"--concurrency is only supported by --provider {', '.join(concurrent)} and the System One providers")
    if args.provider == "openrouter-chat" and (args.openrouter_reasoning is None or not args.openrouter_order):
        parser.error("--provider openrouter-chat needs --openrouter-reasoning and --openrouter-order")
    if args.openrouter_max_tokens < 1:
        parser.error("--openrouter-max-tokens must be at least 1")
    if (args.spend_cap_usd is None) != (args.spend_ledger is None):
        parser.error("--spend-cap-usd and --spend-ledger go together")
    if args.spend_cap_usd is not None and args.spend_cap_usd <= 0:
        parser.error("--spend-cap-usd must be above 0")
    if args.repeat is not None and args.repeat < 2:
        parser.error("--repeat must be at least 2; the first run of a configuration is repeat 1")
    if args.questions is not None and (args.sample is not None or args.limit is not None):
        parser.error("--questions cannot be combined with --sample or --limit")
    if args.provider in SINGLE_QUESTION_PROVIDERS and args.batch_size != 1:
        parser.error(f"--provider {args.provider} sends one question per request; use --batch-size 1")
    if args.dont_know and args.provider == "vllm-yes-no":
        parser.error("--dont-know is not supported by --provider vllm-yes-no")
    if args.neutral_instructions and (args.english is None or args.provider not in SYSTEM_ONE_PROVIDERS or args.dont_know):
        parser.error("--neutral-instructions needs --english, a System One provider and no --dont-know")
    if (args.instructions is not None or args.state_as_given) and (
            args.english is None or args.provider not in SYSTEM_ONE_PROVIDERS or args.dont_know
            or args.neutral_instructions or args.shuffle_options is not None):
        parser.error("--instructions and --state-as-given need --english and a System One provider, without --dont-know, "
                     "--neutral-instructions or --shuffle-options")
    if args.instructions is not None and not args.instructions.strip():
        parser.error("--instructions cannot be empty")
    if args.request_params is not None:
        if args.provider != "vllm-plain":
            parser.error("--request-params is only supported by --provider vllm-plain")
        try:
            params = json.loads(args.request_params)
        except json.JSONDecodeError as exc:
            parser.error(f"--request-params is not JSON: {exc}")
        if not isinstance(params, dict):
            parser.error("--request-params must be a JSON object")
        unknown = sorted(set(params) - set(PLAIN_REQUEST_PARAMS))
        if unknown:
            parser.error(f"--request-params: {', '.join(unknown)} not allowed (allowed: {', '.join(PLAIN_REQUEST_PARAMS)})")
        args.request_params = params
    elif (args.provider == "vllm-plain" and args.rescue is None and args.reread is None and not args.refresh_report
          and args.export_answers is None and args.check_probabilities is None):
        parser.error("--provider vllm-plain needs --request-params")
    if args.provider == "vllm-plain" and args.seed is not None:
        parser.error("--provider vllm-plain sends only --request-params: set seed there, not with --seed")
    if args.seed is None:
        args.seed = 0
    if args.perplexity_mode is not None and args.provider != "perplexity":
        parser.error("--perplexity-mode is only supported by --provider perplexity")
    if args.english is not None:
        # Shuffled or reversed letters are allowed in English for the consistency track (Ümit #12211); a replaced key text
        # is not.
        if args.replace_key_text is not None:
            parser.error("argument --english: not allowed with argument --replace-key-text")
        if args.shuffle_options is not None and args.provider not in SYSTEM_ONE:
            parser.error("--english with --shuffle-options is only supported by the System One providers")
        if args.questions is None:
            parser.error("--english needs --questions, the kept question IDs")
    if args.dont_know_word != "turkish":
        if not args.dont_know:
            parser.error("--dont-know-word needs --dont-know")
        if (args.english is not None) != (args.dont_know_word == "reworded"):
            parser.error("--dont-know-word reworded goes with --english, and english with Turkish questions only")
        if args.provider not in SYSTEM_ONE:
            parser.error("--dont-know-word is only supported by the System One providers")
    if args.rerun is not None:
        if not args.rerun.strip():
            parser.error("--rerun needs a non-empty TAG")
        if args.repeat is not None:
            parser.error("argument --rerun: not allowed with argument --repeat")
    if args.jev_url is None and args.provider in SYSTEM_ONE:
        args.jev_url = SYSTEM_ONE[args.provider].url
    return args


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ollama_supports_vision(base_url: str, model: str, timeout: float) -> bool:
    endpoint = f"{base_url.rstrip('/')}/api/show"
    payload = json.dumps({"model": model}, separators=(",", ":")).encode()
    request = Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=min(timeout, 30.0)) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Ollama model capability lookup returned HTTP {exc.code}: {detail}"
        ) from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError(
            f"could not query Ollama model capabilities at {endpoint}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("Ollama model capability lookup returned invalid JSON") from exc
    capabilities = result.get("capabilities", [])
    if not isinstance(capabilities, list):
        raise RuntimeError("Ollama model capability lookup returned invalid capabilities")
    return "vision" in capabilities


def resolve_thinking(model: str) -> bool | str:
    name = model.rsplit("/", 1)[-1].lower()
    return "low" if name == "gpt-oss" or name.startswith("gpt-oss:") else False


def thinking_label(value: bool | str) -> str:
    return value if isinstance(value, str) else "on" if value else "off"


def oauth_environment() -> dict[str, str]:
    environment = os.environ.copy()
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"):
        environment.pop(name, None)
    return environment


def require_chatgpt_oauth(codex_bin: str) -> str:
    executable = shutil.which(codex_bin)
    if executable is None:
        candidate = Path(codex_bin).expanduser()
        if candidate.is_file():
            executable = str(candidate.resolve())
    if executable is None:
        raise ValueError(
            "Codex CLI was not found. Install it, run `codex login`, then retry "
            "with `--provider openai`."
        )
    status = subprocess.run(
        [executable, "login", "status"],
        capture_output=True,
        text=True,
        timeout=30,
        env=oauth_environment(),
        check=False,
    )
    detail = "\n".join(part.strip() for part in (status.stdout, status.stderr) if part.strip())
    if status.returncode != 0 or re.search(
        r"\blogged in (?:using|with) chatgpt\b", detail, re.IGNORECASE
    ) is None:
        raise ValueError(
            "OpenAI provider requires ChatGPT OAuth. Run `codex logout` if necessary, "
            "then `codex login` and choose Sign in with ChatGPT. "
            f"Codex status: {detail or 'not authenticated'}"
        )
    return executable


def claude_subscription_environment() -> dict[str, str]:
    """Environment that keeps Claude Code on the signed-in Claude subscription."""
    environment = os.environ.copy()
    for name in (
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
    ):
        environment.pop(name, None)
    return environment


def require_claude_subscription(claude_bin: str) -> str:
    executable = shutil.which(claude_bin)
    if executable is None:
        candidate = Path(claude_bin).expanduser()
        if candidate.is_file():
            executable = str(candidate.resolve())
    if executable is None:
        raise ValueError(
            "Claude Code CLI was not found. Install it, run `claude` and sign in with a Claude "
            "subscription, then retry with `--provider claude`."
        )
    status = subprocess.run(
        [executable, "auth", "status"],
        capture_output=True,
        text=True,
        timeout=30,
        env=claude_subscription_environment(),
        check=False,
    )
    try:
        detail = json.loads(status.stdout)
    except json.JSONDecodeError:
        detail = {}
    if status.returncode != 0 or not detail.get("loggedIn") or detail.get("authMethod") != "claude.ai":
        raise ValueError(
            "Claude provider requires a Claude subscription login. Run `claude auth login` and sign "
            "in with your Claude account. "
            f"Claude Code status: {status.stdout.strip() or status.stderr.strip() or 'not authenticated'}"
        )
    return executable


def parse_json_array(value: Any, field: str, question_id: int) -> list[Any]:
    try:
        parsed = json.loads(value or "[]") if isinstance(value, str) else value or []
    except json.JSONDecodeError as exc:
        raise ValueError(f"question {question_id} has invalid {field}: {exc}") from exc
    if not isinstance(parsed, list):
        raise ValueError(f"question {question_id} has non-array {field}")
    return parsed


def visual_text(visuals: Any, question_id: int) -> str:
    records = parse_json_array(visuals, "visual JSON", question_id)
    rendered: list[str] = []
    for visual in records:
        if not isinstance(visual, dict):
            continue
        parts = [
            str(visual.get(key)).strip()
            for key in ("description", "markdown", "dot")
            if visual.get(key) not in (None, "")
        ]
        if parts:
            rendered.append("\n".join(parts))
    return "\n\n".join(rendered)


def compose_prompt(row: sqlite3.Row, options: tuple[Option, ...]) -> str:
    parts: list[str] = []
    passage_parts = [
        str(row[key]).strip()
        for key in ("passage_text", "passage_description", "passage_markdown")
        if row[key] not in (None, "")
    ]
    if passage_parts:
        parts.append("Ortak metin / bağlam:\n" + "\n\n".join(dict.fromkeys(passage_parts)))
    question_visual = visual_text(row["visuals_json"], int(row["question_id"]))
    if question_visual:
        parts.append("Soruya ait görselin metinsel gösterimi:\n" + question_visual)
    parts.append(str(row["question"]).strip())
    choices = "\n".join(f"{option.label}. {option.text}" for option in options)
    parts.append(OPTIONS_HEADING + choices)
    return "\n\n".join(parts)


def missing_markup(prompt: str, option_texts: list[str]) -> tuple[bool, bool]:
    """Whether a prompt refers to underlined words but marks none, and to numbered words but numbers none.

    `option_texts` must be in the question bank's order: options "I", "II", … make a question numbered.
    """
    body = prompt.rpartition("\n\n" + OPTIONS_HEADING)[0]
    underline = bool(UNDERLINE_REFERENCE.search(prompt)) and "<u>" not in prompt
    numbered = bool(NUMBERED_REFERENCE.search(prompt)) or option_texts[:2] in ROMAN_OPTIONS
    return underline, numbered and not INLINE_NUMBER.search(body)


def option_shape(texts: list[str]) -> str:
    """'numerals' when every option is a single numeral (I, II, … or 1, 2, …), 'combinations' when every
    option combines numerals (I ve II, Yalnız III), and 'text' otherwise."""
    texts = [text.strip() for text in texts]
    if all(SINGLE_NUMERAL_OPTION.fullmatch(text) for text in texts):
        return "numerals"
    if all(NUMERAL_COMBINATION_OPTION.fullmatch(text) for text in texts):
        return "combinations"
    return "text"


def parse_options(row: sqlite3.Row) -> tuple[Option, ...]:
    question_id = int(row["question_id"])
    records = parse_json_array(row["choices_json"], "choices_json", question_id)
    shared_visual = visual_text(row["visuals_json"], question_id)
    options: list[Option] = []
    seen: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError(f"question {question_id} has a non-object choice")
        label = str(record.get("label") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]", label) or label in seen:
            raise ValueError(f"question {question_id} has invalid or duplicate choice label {label!r}")
        text = str(record.get("text") or "").strip()
        choice_visual = visual_text(record.get("visuals", []), question_id)
        if choice_visual:
            text = f"{text}\n[Görsel gösterimi]\n{choice_visual}".strip()
        if not text and shared_visual:
            text = f"[Görsel seçenek {label}]"
        if not text:
            raise ValueError(f"question {question_id} choice {label} is empty")
        seen.add(label)
        options.append(Option(label, text))
    if len(options) < 2:
        raise ValueError(f"question {question_id} has fewer than two choices")
    return tuple(options)


# --shuffle-options -1: no shuffle, the letters reversed (the consistency track's "letters swapped", Ümit #12211, #12213).
REVERSED_LETTERS = -1


def shuffle_options(
    options: tuple[Option, ...], answer: str, seed: int, question_id: int
) -> tuple[tuple[Option, ...], str, tuple[str, ...]]:
    """A fixed per-question random order of the options, relettered from A.

    Returns the options as shown, the key's letter among them, and each shown option's original letter.
    """
    order = list(options)
    if seed == REVERSED_LETTERS:
        # The options in their own order, lettered from the last letter back (first option E ... last A).
        shown = tuple(Option(chr(ord("A") + len(order) - 1 - index), option.text) for index, option in enumerate(order))
        original_labels = tuple(option.label for option in order)
        return shown, shown[original_labels.index(answer)].label, original_labels
    random.Random(f"{seed}:{question_id}").shuffle(order)
    shown = tuple(Option(chr(ord("A") + index), option.text) for index, option in enumerate(order))
    original_labels = tuple(option.label for option in order)
    return shown, shown[original_labels.index(answer)].label, original_labels


def replace_key_text(
    options: tuple[Option, ...], answer: str, seed: int, question_id: int
) -> tuple[tuple[Option, ...], str]:
    """The options with the key's text replaced by that of a fixed per-question random wrong option.

    No option is then right, and the key's letter shows the same text as that wrong option, its twin.
    Returns the options as shown and the twin's letter.
    """
    twin = random.Random(f"{seed}:{question_id}").choice([option for option in options if option.label != answer])
    shown = tuple(Option(option.label, twin.text) if option.label == answer else option for option in options)
    return shown, twin.label


def read_question_ids(path: Path) -> frozenset[int]:
    """Question IDs listed one per line; blank lines and lines starting with # are skipped."""
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    ids = frozenset(int(line) for line in lines if line and not line.startswith("#"))
    if not ids:
        raise ValueError(f"{path} lists no question IDs")
    return ids


def load_questions(
    path: Path,
    units: list[str] | None,
    limit: int | None,
    sample: int | None,
    seed: int,
    allow_images: bool = False,
    shuffle_seed: int | None = None,
    replace_key_seed: int | None = None,
    dont_know: bool = False,
    dont_know_word: str | None = None,
    include_excluded: bool = False,
    question_ids: frozenset[int] | None = None,
) -> Selection:
    """The benchmark questions, without those marked `excluded` unless `include_excluded` is set, and only
    those in `question_ids` when given. With `dont_know`, each question's options end with DONT_KNOW_OPTION, lettered
    after its own, or with the option word `dont_know_word` (--dont-know-word; None for Turkish) that word's option."""
    if not path.is_file():
        raise ValueError(f"question database does not exist: {path}")
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        view = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='view' AND name='benchmark_questions'"
        ).fetchone()
        if view is None:
            raise ValueError(f"{path} does not contain the benchmark_questions view")
        rows = connection.execute(
            """
            SELECT * FROM benchmark_questions
            ORDER BY CAST(unit_number AS INTEGER), source_page_start, question_id
            """
        ).fetchall()
    finally:
        connection.close()

    source_total = len(rows)
    available = {(str(row["unit_number"]), str(row["unit_title"])) for row in rows}
    if units:
        wanted = {value.casefold() for value in units}
        matched = {
            selector
            for selector in wanted
            if any(selector in {number.casefold(), title.casefold()} for number, title in available)
        }
        unknown = sorted(wanted - matched)
        if unknown:
            labels = ", ".join(f"{number}: {title}" for number, title in sorted(available))
            raise ValueError(f"unknown units: {', '.join(unknown)}; available: {labels}")
        rows = [
            row
            for row in rows
            if str(row["unit_number"]).casefold() in wanted
            or str(row["unit_title"]).casefold() in wanted
        ]

    filtered_total = len(rows)
    skipped = {
        "excluded": 0,
        "incomplete": 0,
        "unanswered": 0,
        "empty_question": 0,
        "malformed_choices": 0,
        "invalid_answer": 0,
        "requires_image": 0,
        "image_unavailable": 0,
    }
    questions: list[Question] = []
    for row in rows:
        status = row["status"] if "status" in row.keys() else None
        if status == "excluded" and not include_excluded:
            skipped["excluded"] += 1
            continue
        if not bool(row["complete"]):
            skipped["incomplete"] += 1
            continue
        requires_image = (
            "requires_image" in row.keys() and bool(row["requires_image"])
        )
        image_path: Path | None = None
        if requires_image and not allow_images:
            skipped["requires_image"] += 1
            continue
        if requires_image:
            raw_image_path = (
                str(row["image_path"] or "").strip()
                if "image_path" in row.keys()
                else ""
            )
            image_path = Path(raw_image_path) if raw_image_path else None
            if image_path is None or not image_path.is_file():
                skipped["image_unavailable"] += 1
                continue
        answer = str(row["answer"] or "").strip().upper()
        if not answer:
            skipped["unanswered"] += 1
            continue
        if not str(row["question"] or "").strip():
            skipped["empty_question"] += 1
            continue
        try:
            options = parse_options(row)
        except ValueError as exc:
            skipped["malformed_choices"] += 1
            print(f"warning: {exc}; skipping", file=sys.stderr)
            continue
        labels = {option.label for option in options}
        if answer not in labels:
            skipped["invalid_answer"] += 1
            print(
                f"warning: question {row['question_id']} answer {answer!r} is not in {sorted(labels)}; skipping",
                file=sys.stderr,
            )
            continue
        twin: str | None = None
        if replace_key_seed is not None:
            options, twin = replace_key_text(options, answer, replace_key_seed, int(row["question_id"]))
        original_labels: tuple[str, ...] = ()
        if shuffle_seed is not None:
            options, answer, original_labels = shuffle_options(options, answer, shuffle_seed, int(row["question_id"]))
        if dont_know:
            options = (*options, Option(chr(ord(options[-1].label) + 1), dont_know_option(False, dont_know_word)))
        unit_number = str(row["unit_number"] or "?")
        unit_title = str(row["unit_title"] or "Bilinmeyen Ünite")
        prompt = compose_prompt(row, options)
        if requires_image:
            prompt += (
                "\n\nBu soru için kaynak sayfa görseli ayrıca sağlanmıştır; "
                "görselde yalnızca bu soru numarasına ait içeriği kullanın."
            )
        questions.append(
            Question(
                question_id=int(row["question_id"]),
                category=f"{unit_number}. {unit_title}",
                unit_number=unit_number,
                unit_title=unit_title,
                section_title=str(row["section_title"] or ""),
                test_type=str(row["test_type"] or ""),
                test_number=str(row["test_number"] or ""),
                question_number=str(row["question_number"] or ""),
                prompt=prompt,
                options=options,
                answer=answer,
                source_page=int(row["source_page_start"]),
                requires_image=requires_image,
                image_path=image_path,
                status=status,
                original_labels=original_labels,
                twin=twin,
            )
        )

    eligible_total = len(questions)
    if question_ids is not None:
        missing = question_ids - {question.question_id for question in questions}
        if missing:
            raise ValueError(f"not eligible benchmark questions: {sorted(missing)[:10]}")
        questions = [question for question in questions if question.question_id in question_ids]
    elif sample is not None and sample < len(questions):
        selected_indices = sorted(random.Random(seed).sample(range(len(questions)), sample))
        questions = [questions[index] for index in selected_indices]
    elif limit is not None:
        questions = questions[:limit]
    if not questions:
        raise ValueError("no eligible questions selected")
    return Selection(
        questions=tuple(questions),
        source_total=source_total,
        filtered_total=filtered_total,
        eligible_total=eligible_total,
        skipped=skipped,
    )


def english_selection(selection: Selection, path: Path, dont_know: bool = False,
                      dont_know_text: str = ENGLISH_DONT_KNOW_OPTION, as_given: bool = False) -> Selection:
    """The selection with each question in its English translation from `path` (--english), a JSONL file of objects
    {"question_id": int, "english": {"body": str, "options": {letter: str}}}: the English options under the bank's
    letters, in the bank's order, and a prompt composed as compose_prompt composes one, the English body (everything
    before the options) followed by the options under ENGLISH_OPTIONS_HEADING. Every selected question needs a
    translation with the same option letters as the bank and no empty text. With `dont_know` (a selection loaded with
    it), each question's last option, DONT_KNOW_OPTION, becomes `dont_know_text` under the same letter. A question shown
    with its options shuffled or relettered (original_labels) gets each option's English text by its bank letter, in the
    order and under the letters it is shown with. With `as_given` (--state-as-given) the prompt is the body exactly as
    written, with nothing added or stripped."""
    translations: dict[int, dict[str, Any]] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        record = json.loads(line)
        question_id = int(record["question_id"])
        if question_id in translations:
            raise ValueError(f"{path}:{number}: question {question_id} is translated twice")
        translations[question_id] = record["english"]
    questions = []
    for question in selection.questions:
        english = translations.get(question.question_id)
        if english is None:
            raise ValueError(f"{path}: question {question.question_id} has no English translation")
        if question.requires_image:
            raise ValueError(f"question {question.question_id} needs its source image, which English runs do not send")
        own = question.options
        if dont_know:
            if own[-1].text != DONT_KNOW_OPTION:
                raise ValueError(f"question {question.question_id}: the last option is not {DONT_KNOW_OPTION!r}")
            own = own[:-1]
        labels = list(question.original_labels) if question.original_labels else [option.label for option in own]
        if (sorted(english["options"]) if question.original_labels else list(english["options"])) != (
                sorted(labels) if question.original_labels else labels):
            raise ValueError(
                f"{path}: question {question.question_id} has the option letters {list(english['options'])}, "
                f"the bank {labels}"
            )
        body = str(english["body"]).strip()
        options = tuple(Option(option.label, str(english["options"][bank]).strip()) for option, bank in zip(own, labels))
        if not body or not all(option.text for option in options):
            raise ValueError(f"{path}: question {question.question_id} has an empty English text")
        if dont_know:
            options = (*options, Option(question.options[-1].label, dont_know_text))
        if as_given:
            questions.append(replace(question, prompt=str(english["body"]), options=options))
            continue
        choices = "\n".join(f"{option.label}. {option.text}" for option in options)
        questions.append(replace(question, prompt=f"{body}\n\n{ENGLISH_OPTIONS_HEADING}{choices}", options=options))
    return replace(selection, questions=tuple(questions))


@functools.lru_cache(maxsize=None)
def current_bank(dataset: str, search_dir: str) -> tuple[str, dict[int, dict[str, Any]]] | None:
    """The question bank a run used, as it stands now: its SHA-256, and each question's printed number,
    passage ID, key and review status (None in a bank without statuses).

    The bank is looked up at `dataset`, then by its file name in `search_dir`; None when neither exists.
    Question IDs, numbers and passages stay fixed across a bank's versions, but a review can exclude a
    question or correct its key after a run, so the report grades every run with the bank's current keys
    and statuses (graded_answers).
    """
    for candidate in (Path(dataset), Path(search_dir) / Path(dataset).name):
        if not candidate.is_file():
            continue
        bank = sqlite3.connect(f"file:{candidate}?mode=ro", uri=True)
        try:
            old_layout = bank.execute("SELECT 1 FROM pragma_table_info('questions') WHERE name = 'id'").fetchone()
            if old_layout:
                statuses = bank.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='question_status'"
                ).fetchone()
                query = (
                    "SELECT q.id, q.printed_number, q.passage_id, q.answer, s.status FROM questions q "
                    "LEFT JOIN question_status s ON s.question_id = q.id"
                    if statuses
                    else "SELECT id, printed_number, passage_id, answer, NULL FROM questions"
                )
                rows = list(bank.execute(query))
            else:  # a newer bank: the benchmark_questions view, without passage IDs and maybe without statuses
                status = (
                    "status"
                    if bank.execute("SELECT 1 FROM pragma_table_info('benchmark_questions') WHERE name = 'status'").fetchone()
                    else "NULL"
                )
                rows = [
                    (question, number, bank_passage(number, passage), key, state if state in REVIEW_STATUSES else None)
                    for question, number, passage, key, state in bank.execute(
                        f"SELECT question_id, question_number, passage_text, answer, {status} FROM benchmark_questions"
                    )
                ]
            questions = {
                int(question): {"number": number, "passage": passage, "key": key, "status": status}
                for question, number, passage, key, status in rows
            }
        finally:
            bank.close()
        return file_sha256(candidate), questions
    return None


# The review statuses the report acts on (regrade, answer_groups); a newer bank's own `status` column otherwise holds
# its extraction state ('ok'), which is not a review.
REVIEW_STATUSES = ("excluded", "suspect")


def bank_passage(number: str | None, text: str | None) -> str | None:
    """A newer bank's passage cluster (logic #27874/#27876): a short hash of the passage text when there is one, else
    the original question a rewrite came from ('lm-aker-test-12-1-step2' -> 'lm-aker-test-12-1'), so that the step
    versions of one original resample together when banks are pooled; None (the question itself) without either."""
    if text and text.strip():
        return "text " + hashlib.sha256(text.encode()).hexdigest()[:12]
    original = re.sub(r"-step\d+$", "", number or "")
    return f"original {original}" if number and original != number else None


def passage_clusters(dataset: str, search_dir: str) -> dict[int, str]:
    """Each question's resampling cluster: its passage when it has one, else the question itself; empty
    when the question bank isn't found (see current_bank)."""
    bank = current_bank(dataset, search_dir)
    if bank is None:
        return {}
    return {
        question: f"passage {row['passage']}" if row["passage"] is not None else f"question {question}"
        for question, row in bank[1].items()
    }


def regrade(answer: dict[str, Any], now: dict[str, Any] | None, keep_excluded: bool = False) -> dict[str, Any] | None:
    """A stored answer graded against its question as the bank holds it now (`now`, from current_bank):
    None when the question is now excluded (unless keep_excluded), else the answer with the current
    status, and the current key and the correctness that follows from it."""
    if now is None:
        return answer
    if now["status"] == "excluded" and not keep_excluded:
        return None
    graded = {**answer, "status": now["status"]}
    if now["key"] != answer["expected_answer"]:
        graded.update(expected_answer=now["key"], correct=int(answer["predicted_answer"] == now["key"]))
    return graded


def graded_answers(
    connection: sqlite3.Connection, run_key: str, dataset: str, search_dir: Path, keep_excluded: bool = False
) -> list[dict[str, Any]]:
    """A run's stored answers graded against its question bank as it stands now (see regrade). The stored
    answers are not changed."""
    bank = current_bank(dataset, str(search_dir))
    questions = bank[1] if bank else {}
    graded = []
    for row in connection.execute(
        "SELECT answers.* FROM answers JOIN runs ON runs.id = answers.run_id WHERE runs.run_key = ?", (run_key,)
    ):
        answer = regrade(dict(row), questions.get(int(row["question_id"])), keep_excluded)
        if answer is not None:
            graded.append(answer)
    return graded


def export_answers(path: Path, report: Path, connection: sqlite3.Connection) -> int:
    """Write every reported run's answers without question text, grouped by the question bank they are
    graded against: the questions' IDs, units, pages, printed numbers, keys, statuses and passages, the
    prompt templates, and per run its settings, the bank version it ran on, and each answer's letter,
    correctness, score, option probabilities and request time. Answers are graded against the bank as it
    stands now; questions it now excludes keep their answers and show the status `excluded`. Returns the
    number of runs written."""
    datasets: dict[str, dict[str, Any]] = {}
    results = sorted(read_results(report).values(), key=lambda item: item["run_id"])
    for result in results:
        bank = current_bank(result["dataset"], str(report.parent))
        dataset = datasets.setdefault(
            bank[0] if bank else result["dataset_sha256"],
            {
                "name": Path(result["dataset"]).name,
                "graded_sha256": bank[0] if bank else result["dataset_sha256"],
                "bank": bank[1] if bank else {},
                "questions": {},
                "runs": [],
            },
        )
        run = connection.execute(
            "SELECT seed, harness_commit, prompt_version, bank FROM runs WHERE run_key=?", (result["run_key"],)
        ).fetchone()
        answers = {}
        for row in graded_answers(connection, result["run_key"], result["dataset"], report.parent, keep_excluded=True):
            question = int(row["question_id"])
            unit = re.match(r"(\d+)\.", row["category"])
            dataset["questions"].setdefault(
                question,
                {"unit": int(unit.group(1)) if unit else None, "page": row["source_page"], "key": row["expected_answer"], "status": row["status"]},
            )
            _, score = answer_usage(result.get("provider", "ollama"), question, row["raw_response"])
            probabilities = option_probabilities(result.get("provider", "ollama"), row["raw_response"], question)
            answers[question] = {
                "choice": row["predicted_answer"],
                "correct": int(row["correct"]),
                # Full precision: rounding would tie distinct scores and change ranking metrics such as AUROC.
                "score": score,
                "probabilities": None if probabilities is None else {label: float(p) for label, p in probabilities.items()},
                "request_seconds": None if row["request_seconds"] is None else round(float(row["request_seconds"]), 3),
                # The set the run is bound to (--bank); None for runs started without one.
                "bank": run["bank"],
            }
        dataset["runs"].append(
            {
                "run": result["run_id"],
                "model": result["model"],
                "provider": result.get("provider", "ollama"),
                "dataset_sha256": result["dataset_sha256"],
                "thinking": result["thinking"],
                "questions_per_request": result["batch_size"],
                "concurrency": result.get("concurrency", 1),
                # A vllm-plain run sends a seed only in its request settings (the runs row cannot hold none).
                "seed": (json.loads(result["request_params"]).get("seed") if result.get("provider") == "vllm-plain"
                         else run["seed"]),
                # The code and the prompts behind the run (harness_commit, PROMPT_VERSION); None for runs from before both.
                "harness_commit": run["harness_commit"],
                "prompt_version": run["prompt_version"],
                "bank": run["bank"],
                "shuffle_options": result.get("shuffle_options"),
                "replace_key_text": result.get("replace_key_text"),
                "repeat": result.get("repeat"),
                "question_list": result.get("question_list"),
                "dont_know": result.get("dont_know"),
                "english": result.get("english"),
                "dont_know_word": result.get("dont_know_word"),
                "rerun": result.get("rerun"),
                "perplexity_mode": result.get("perplexity_mode"),
                # --provider vllm-plain: the request settings sent, as sorted compact JSON; None for other providers.
                "request_params": result.get("request_params"),
                "answers": answers,
            }
        )
    output = []
    for dataset in datasets.values():
        order = sorted(dataset["questions"])
        bank = dataset["bank"]
        columns = ("choice", "correct", "score", "probabilities", "request_seconds")
        output.append(
            {
                "name": dataset["name"],
                "graded_sha256": dataset["graded_sha256"],
                "questions": {
                    "id": order,
                    "unit": [dataset["questions"][question]["unit"] for question in order],
                    "page": [dataset["questions"][question]["page"] for question in order],
                    "number": [bank.get(question, {}).get("number") for question in order],
                    "key": [dataset["questions"][question]["key"] for question in order],
                    "status": [dataset["questions"][question]["status"] for question in order],
                    "passage": [bank.get(question, {}).get("passage") for question in order],
                },
                "runs": [
                    {
                        **{key: value for key, value in run.items() if key != "answers"},
                        **{
                            column: [run["answers"].get(question, {}).get(column) for question in order]
                            for column in columns
                        },
                    }
                    for run in dataset["runs"]
                ],
            }
        )
    plain_variants = sorted({plain_variant(bool(result.get("english")), bool(result.get("dont_know")))
                             for result in results if result.get("provider") == "vllm-plain"})
    # The chat providers' prompt sections leave out vllm-plain, which has its own (plain_prompts).
    plain_or_decision = (*DECISION_PROVIDERS, "vllm-plain")
    document = {
        "schema_version": 2,
        "prompts": dict(PROMPTS),
        # The prompts of the "I don't know" variant, when one of its (Turkish, Bilmiyorum) decision-model runs is exported.
        **({"dont_know_prompts": dict(DONT_KNOW_PROMPTS)}
           if any(result.get("dont_know") and not result.get("english") and not result.get("dont_know_word")
                  and result.get("provider") in DECISION_PROVIDERS for result in results) else {}),
        # The prompts of the chat models' "I don't know" (--dont-know with a chat provider), when one of their runs is
        # exported.
        **({"dont_know_chat_prompts": dict(DONT_KNOW_CHAT_PROMPTS)}
           if any(result.get("dont_know") and not result.get("english") and result.get("provider") not in plain_or_decision
                  for result in results) else {}),
        # The prompts of English reading (--english), when one of its runs is exported.
        **({"english_prompts": dict(ENGLISH_PROMPTS)}
           if any(result.get("english") and not result.get("dont_know") and result.get("provider") in DECISION_PROVIDERS
                  for result in results) else {}),
        # The prompts of English reading for the chat models (--english with a chat provider), when one of their runs is
        # exported.
        **({"english_chat_prompts": dict(ENGLISH_CHAT_PROMPTS)}
           if any(result.get("english") and not result.get("dont_know") and result.get("provider") not in plain_or_decision
                  for result in results) else {}),
        # The prompts of English "I don't know" (--english with --dont-know), when one of its decision-model runs is exported.
        **({"english_dont_know_prompts": dict(ENGLISH_DONT_KNOW_PROMPTS)}
           if any(result.get("english") and result.get("dont_know") and result.get("provider") in DECISION_PROVIDERS
                  for result in results) else {}),
        # The prompts of the chat models' English "I don't know" (--english with --dont-know and a chat provider), when one
        # of their runs is exported.
        **({"english_dont_know_chat_prompts": dict(ENGLISH_DONT_KNOW_CHAT_PROMPTS)}
           if any(result.get("english") and result.get("dont_know") and result.get("provider") not in plain_or_decision
                  for result in results) else {}),
        # The prompts of the option-word check (--dont-know-word english), when one of its runs is exported.
        **({"dont_know_word_prompts": dict(DONT_KNOW_WORD_PROMPTS)}
           if any(result.get("dont_know_word") == "english" for result in results) else {}),
        # The plain answer line's prompts (--provider vllm-plain) of each variant one of its runs is exported in.
        **({"plain_prompts": {variant: dict(PLAIN_PROMPTS[variant]) for variant in plain_variants}} if plain_variants else {}),
        "datasets": output,
    }
    path.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return len(results)


def open_result_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = FULL")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS runs (
            id INTEGER PRIMARY KEY,
            run_key TEXT NOT NULL UNIQUE,
            model TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT 'ollama',
            dataset TEXT NOT NULL,
            dataset_sha256 TEXT NOT NULL,
            selection_sha256 TEXT NOT NULL,
            ollama_url TEXT NOT NULL,
            seed INTEGER NOT NULL,
            batch_size INTEGER NOT NULL,
            num_ctx INTEGER,
            shuffle_options INTEGER,
            replace_key_text INTEGER,
            dont_know INTEGER,
            thinking_mode TEXT NOT NULL,
            selected_total INTEGER NOT NULL,
            evaluated_total INTEGER NOT NULL,
            skipped_json TEXT NOT NULL,
            timed_questions INTEGER NOT NULL DEFAULT 0,
            timed_seconds REAL NOT NULL DEFAULT 0,
            questions_per_minute REAL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS answers (
            run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            source_page INTEGER NOT NULL,
            category TEXT NOT NULL,
            question TEXT NOT NULL,
            options_json TEXT NOT NULL,
            status TEXT,
            expected_answer TEXT NOT NULL,
            predicted_answer TEXT,
            correct INTEGER NOT NULL CHECK (correct IN (0, 1)),
            raw_response TEXT NOT NULL,
            answered_at TEXT NOT NULL,
            PRIMARY KEY (run_id, ordinal)
        );
        CREATE INDEX IF NOT EXISTS answers_run_category ON answers(run_id, category);
        """
    )
    # Columns added after the first schema; older databases get them here.
    for table, column, definition in (
        ("runs", "provider", "TEXT NOT NULL DEFAULT 'ollama'"),
        ("runs", "shuffle_options", "INTEGER"),
        ("runs", "replace_key_text", "INTEGER"),
        ("answers", "status", "TEXT"),
        ("answers", "request_seconds", "REAL"),
        ("runs", "repeat", "INTEGER"),
        ("runs", "harness_commit", "TEXT"),
        ("runs", "prompt_version", "TEXT"),
        ("runs", "dont_know", "INTEGER"),
        # --english: the SHA-256 of the translations file.
        ("runs", "english", "TEXT"),
        # --dont-know-word: the option word when not Turkish ("english"), else NULL.
        ("runs", "dont_know_word", "TEXT"),
        # --rerun: the fresh run's tag.
        ("runs", "rerun", "TEXT"),
        # --perplexity-mode: the Decisions API request's mode ("web_grounding"), else NULL.
        ("runs", "perplexity_mode", "TEXT"),
        # --request-params (--provider vllm-plain): the request settings sent, as sorted compact JSON, else NULL.
        ("runs", "request_params", "TEXT"),
        # --bank: the set name the run is bound to (bank_info 'benchmark'); answers are stored only under it.
        ("runs", "bank", "TEXT"),
    ):
        columns = {str(row["name"]) for row in connection.execute(f"PRAGMA table_info({table})")}
        if column not in columns:
            with connection:
                connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    return connection


def git_output(repo: Path, *arguments: str) -> str | None:
    """A git command's output in `repo`, or None when it fails or git is missing."""
    try:
        completed = subprocess.run(["git", "-C", str(repo), *arguments], capture_output=True, text=True, check=False)
    except OSError:
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def harness_commit(source: Path | None = None) -> str:
    """The published git commit that holds this exact file (`source`, by default this runner), recorded with each new
    run. Published means pushed: a remote-tracking branch contains the commit. Run from a git checkout where the file is
    unchanged, it is that checkout's HEAD once pushed. Otherwise HARNESS_REPO must name a clone of the published
    repository, and it is the newest commit there whose copy of the file (HARNESS_PATHS) is identical, once pushed.
    Stops when neither finds a pushed commit."""
    source = (source or Path(__file__)).resolve()
    content = source.read_bytes()
    blob = hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()  # git's ID for this file's content
    unpushed = None
    top = git_output(source.parent, "rev-parse", "--show-toplevel")
    if top is not None:
        relative = Path(os.path.relpath(source, Path(top).resolve())).as_posix()
        head = git_output(Path(top), "rev-parse", "HEAD")
        if head and git_output(Path(top), "rev-parse", f"HEAD:{relative}") == blob:
            if git_output(Path(top), "branch", "--remotes", "--contains", head):
                return head
            unpushed = f"commit {head[:12]} in {top} holds this benchmark_ollama.py but is not pushed"
    repo = os.environ.get("HARNESS_REPO")
    if repo:
        clone = Path(repo).expanduser()
        for path in HARNESS_PATHS:
            for commit in (git_output(clone, "log", "--format=%H", "--", path) or "").split():
                if git_output(clone, "rev-parse", f"{commit}:{path}") == blob:
                    if git_output(clone, "branch", "--remotes", "--contains", commit):
                        return commit
                    raise ValueError(f"commit {commit[:12]} in {clone} holds this benchmark_ollama.py but is not pushed")
    if unpushed:
        raise ValueError(f"{unpushed}: push it first, or set HARNESS_REPO to a clone where a pushed commit holds it")
    raise ValueError(
        "no published commit holds this benchmark_ollama.py: copy it into the published repository (sync_runner.sh), "
        "commit and push, then set HARNESS_REPO to that clone, or run from a checkout of it"
    )


def start_run(
    connection: sqlite3.Connection,
    selection: Selection,
    model: str,
    data_path: Path,
    provider: str,
    endpoint: str,
    seed: int | None,
    batch_size: int,
    thinking: bool | str,
    num_ctx: int | None,
    image_input: bool,
    shuffle_seed: int | None,
    replace_key_seed: int | None,
    dont_know: bool,
    repeat: int | None,
    restart: bool,
    english: str | None = None,
    dont_know_word: str | None = None,
    rerun: str | None = None,
    perplexity_mode: str | None = None,
    request_params: str | None = None,
    neutral: bool = False,
    instructions: str | None = None,
    as_given: bool = False,
    bank: str | None = None,
) -> RunIdentity:
    """Create or resume the run of these settings. `seed` is None only for a vllm-plain run that sends none;
    `request_params` is a vllm-plain run's --request-params as sorted compact JSON (plain_params_text).
    `bank` (--bank) must be the bank file's own set name; the run is bound to it, and a run bound to another name is
    refused. Not part of the run's identity: binding an unbound run of the same file and settings resumes it."""
    if bank is not None:
        named = bank_name(data_path)
        if not bank or named != bank:
            raise BankMismatch(f"--bank {bank!r}, but {data_path} is the set {named!r}")
    dataset_hash = file_sha256(data_path)
    selection_text = "\n".join(str(question.question_id) for question in selection.questions)
    selection_hash = hashlib.sha256(selection_text.encode()).hexdigest()
    identity_config: dict[str, Any] = {
        "schema": 3,
        "model": model,
        "dataset_sha256": dataset_hash,
        "selection_sha256": selection_hash,
        "ollama_url": endpoint.rstrip("/"),
        "seed": seed,
        "batch_size": batch_size,
        "thinking": thinking_label(thinking),
        "num_ctx": num_ctx,
        "image_input": image_input,
    }
    if provider != "ollama":
        identity_config["provider"] = provider
    if provider == "openai":
        identity_config["oauth"] = "chatgpt"
        # Earlier OpenAI runs asked for letters only; never resume them with the confidence prompt.
        identity_config["stated_confidence"] = True
    if provider == "vllm":
        # Earlier vllm runs stored no letter probabilities; never resume them with the request that does.
        identity_config["letter_probabilities"] = True
    if shuffle_seed is not None:
        identity_config["shuffle_options"] = shuffle_seed
    if replace_key_seed is not None:
        identity_config["replace_key_text"] = replace_key_seed
    if dont_know:
        identity_config["dont_know"] = True
    if english is not None:
        identity_config["english"] = english
    if dont_know_word is not None:
        identity_config["dont_know_word"] = dont_know_word
    if rerun is not None:
        identity_config["rerun"] = rerun
    if repeat is not None:
        identity_config["repeat"] = repeat
    if perplexity_mode is not None:
        # A grounded run never resumes one answered from the state alone, nor the other way round.
        identity_config["perplexity_mode"] = perplexity_mode
    if neutral:
        # English instructions naming no question language: another prompt, another run.
        identity_config["neutral_instructions"] = True
    if instructions is not None:
        identity_config["instructions"] = instructions
    if as_given:
        identity_config["state_as_given"] = True
    if request_params is not None:
        # vllm-plain: other request settings are another run.
        identity_config["request_params"] = request_params
    identity = json.dumps(
        identity_config,
        sort_keys=True,
        separators=(",", ":"),
    )
    run_key = hashlib.sha256(identity.encode()).hexdigest()
    now = utc_now()
    prompt_version = run_prompt_version(provider, english is not None, bool(dont_know), dont_know_word, neutral,
                                        instructions, as_given)
    existing = connection.execute("SELECT prompt_version FROM runs WHERE run_key=?", (run_key,)).fetchone()
    if existing is not None and not restart and existing["prompt_version"] not in (None, prompt_version):
        raise ValueError(
            f"this run started with prompt version {existing['prompt_version']}, not {prompt_version}: add --restart to "
            "answer it again with the current prompts"
        )
    if request_params is not None and existing is None:
        # Resuming an unfinished vllm-plain run with other request settings would start a second run beside it.
        unfinished = connection.execute(
            """
            SELECT id,request_params FROM runs WHERE provider=? AND model=? AND dataset_sha256=? AND selection_sha256=?
                AND ollama_url=? AND batch_size=? AND shuffle_options IS ? AND replace_key_text IS ? AND dont_know IS ?
                AND english IS ? AND dont_know_word IS ? AND rerun IS ? AND repeat IS ? AND status!='completed'
                AND request_params IS NOT ?
            ORDER BY id LIMIT 1
            """,
            (provider, model, dataset_hash, selection_hash, endpoint.rstrip("/"), batch_size, shuffle_seed, replace_key_seed,
             1 if dont_know else None, english, dont_know_word, rerun, repeat, request_params),
        ).fetchone()
        if unfinished is not None:
            raise ValueError(
                f"run {unfinished['id']} of this setup is unfinished and was asked with --request-params "
                f"{unfinished['request_params']}, not {request_params}: resume it with its own settings, or add --rerun TAG "
                "to run these settings as a run of their own"
            )
    # A new run, or one answered again, records the code and the prompts that answer it; a resumed run keeps its own.
    harness = harness_commit() if existing is None or restart else None
    with connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO runs (
                run_key, model, provider, dataset, dataset_sha256, selection_sha256,
                ollama_url, seed, batch_size, num_ctx, shuffle_options, replace_key_text, dont_know, english, dont_know_word,
                rerun, repeat, perplexity_mode, request_params,
                thinking_mode, selected_total, evaluated_total, skipped_json, status, created_at, updated_at, harness_commit,
                prompt_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?, ?)
            """,
            (
                run_key,
                model,
                provider,
                str(data_path),
                dataset_hash,
                selection_hash,
                endpoint.rstrip("/"),
                # The column cannot be NULL: a vllm-plain run that sends no seed stores 0 here; its sent seed is the one
                # in request_params (the identity and the export take it from there).
                0 if seed is None else seed,
                batch_size,
                num_ctx,
                shuffle_seed,
                replace_key_seed,
                1 if dont_know else None,
                english,
                dont_know_word,
                rerun,
                repeat,
                perplexity_mode,
                request_params,
                thinking_label(thinking),
                selection.eligible_total,
                len(selection.questions),
                json.dumps(selection.skipped, sort_keys=True),
                now,
                now,
                harness,
                prompt_version,
            ),
        )
        row = connection.execute("SELECT id FROM runs WHERE run_key=?", (run_key,)).fetchone()
        if row is None:
            raise RuntimeError("could not create benchmark run")
        run_id = int(row["id"])
        if bank is not None:
            connection.execute("UPDATE runs SET bank=? WHERE id=? AND bank IS NULL", (bank, run_id))
            bound = connection.execute("SELECT bank FROM runs WHERE id=?", (run_id,)).fetchone()["bank"]
            if bound != bank:
                raise BankMismatch(f"run {run_id} is bound to the set {bound!r}, not {bank!r}")
        if restart:
            connection.execute("DELETE FROM answers WHERE run_id=?", (run_id,))
            connection.execute(
                "UPDATE runs SET timed_questions=0,timed_seconds=0,questions_per_minute=NULL,harness_commit=?,"
                "prompt_version=? WHERE id=?",
                (harness, prompt_version, run_id),
            )
        connection.execute(
            "UPDATE runs SET status='running',updated_at=? WHERE id=?", (now, run_id)
        )
    return RunIdentity(run_id, run_key, dataset_hash, selection_hash)


class BankMismatch(RuntimeError):
    """A run's answers would be stored under another set than the one it was started for (Toolbench #36328/#36332):
    three banks share question IDs 1-1,000, so the set name, not the ID, keeps them apart. Nothing is stored."""


def bank_name(data_path: Path) -> str | None:
    """The bank file's own set name: its bank_info 'benchmark' row, None when it has none."""
    with contextlib.closing(sqlite3.connect(f"file:{data_path}?mode=ro", uri=True)) as bank:
        try:
            row = bank.execute("SELECT value FROM bank_info WHERE key='benchmark'").fetchone()
        except sqlite3.OperationalError:
            return None
    return None if row is None else str(row[0])


def mark_run(connection: sqlite3.Connection, run_id: int, status: str) -> None:
    with connection:
        connection.execute(
            "UPDATE runs SET status=?,updated_at=? WHERE id=?", (status, utc_now(), run_id)
        )


def score(connection: sqlite3.Connection, run_id: int) -> tuple[int, int, int, dict[str, dict[str, int]]]:
    row = connection.execute(
        """
        SELECT count(*) AS evaluated,coalesce(sum(correct),0) AS correct,
               coalesce(sum(predicted_answer IS NULL),0) AS invalid
        FROM answers WHERE run_id=?
        """,
        (run_id,),
    ).fetchone()
    assert row is not None
    categories = {
        str(item["category"]): {"correct": int(item["correct"]), "total": int(item["total"])}
        for item in connection.execute(
            "SELECT category,sum(correct) AS correct,count(*) AS total FROM answers WHERE run_id=? GROUP BY category ORDER BY category",
            (run_id,),
        )
    }
    return int(row["evaluated"]), int(row["correct"]), int(row["invalid"]), categories


def runtime_info(connection: sqlite3.Connection, run_id: int, remaining: int) -> str:
    row = connection.execute(
        "SELECT questions_per_minute FROM runs WHERE id=?", (run_id,)
    ).fetchone()
    rate = float(row["questions_per_minute"]) if row and row["questions_per_minute"] else None
    if not rate:
        return "q/min=collecting ETA=collecting"
    seconds = round(remaining * 60 / rate)
    if seconds < 60:
        eta = f"{seconds}s"
    elif seconds < 3600:
        eta = f"{seconds // 60}m"
    else:
        eta = f"{seconds // 3600}h {(seconds % 3600) // 60}m"
    return f"q/min={rate:.2f} ETA={eta}"


def open_verbose_log(model: str) -> tuple[TextIO, Path]:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", model).strip("._-") or "model"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = Path(f"verbose_log_{safe}_{stamp}.log")
    return path.open("x", encoding="utf-8"), path


# --concurrency writes the verbose log from several threads.
VERBOSE_LOCK = threading.Lock()


def write_verbose(log: TextIO | None, event: str, content: str) -> None:
    if log is not None:
        with VERBOSE_LOCK:
            log.write(f"=== {event} {utc_now()} ===\n{content}\n\n")
            log.flush()


def parse_ollama_content(value: str) -> Any:
    stripped = value.strip()
    content, end = json.JSONDecoder().raw_decode(stripped)
    trailing = stripped[end:].strip()
    if trailing not in ("", "<|eot|>"):
        raise json.JSONDecodeError("Unexpected trailing content", stripped, end)
    return content


def make_prompt(batch: list[Question], instruction: str = ANSWER_INSTRUCTION, prompts: ChatPrompts = TURKISH_CHAT) -> str:
    """The user message of a chat provider's request: the instruction, then each question under its header."""
    rendered = []
    image_ordinal = 0
    for index, question in enumerate(batch, 1):
        image_note = ""
        if question.requires_image:
            image_ordinal += 1
            image_note = prompts.image_note.format(ordinal=image_ordinal)
        rendered.append(f"{prompts.question_header.format(index=index, page=question.source_page, image=image_note)}\n{question.prompt}")
    return instruction + "\n\n" + "\n\n---\n\n".join(rendered)


def answers_schema(batch: list[Question]) -> dict[str, Any]:
    """JSON schema of a reply to make_prompt: one of each question's option letters, keyed by its number."""
    properties = {
        str(index): {"type": "string", "enum": [option.label for option in question.options]}
        for index, question in enumerate(batch, 1)
    }
    return {
        "type": "object",
        "properties": {
            "answers": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            }
        },
        "required": ["answers"],
        "additionalProperties": False,
    }


def batch_predictions(content: Any, batch: list[Question], result: Any) -> list[str | None]:
    """Each question's letter in a parsed reply to make_prompt, or None when it is missing or not one of
    the question's options. content is None when the reply was no JSON; result is the whole response."""
    try:
        answers = content["answers"]
        predictions = [answers.get(str(index)) for index in range(1, len(batch) + 1)]
    except (AttributeError, KeyError, TypeError):
        print(f"warning: invalid model response: {result!r}", file=sys.stderr)
        return [None] * len(batch)
    validated = [
        prediction if prediction in [option.label for option in question.options] else None
        for prediction, question in zip(predictions, batch)
    ]
    if any(prediction is None for prediction in validated):
        print(f"warning: incomplete model response: {result!r}", file=sys.stderr)
    return validated


def ask_ollama(
    base_url: str,
    model: str,
    batch: list[Question],
    timeout: float,
    seed: int,
    thinking: bool | str,
    num_ctx: int | None,
    verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
) -> tuple[list[str | None], str]:
    schema = answers_schema(batch)
    options: dict[str, Any] = {"temperature": 0, "seed": seed}
    if num_ctx is not None:
        options["num_ctx"] = num_ctx
    images: list[str] = []
    image_metadata: list[dict[str, Any]] = []
    for question in batch:
        if not question.requires_image:
            continue
        if question.image_path is None:
            raise ValueError(f"question {question.question_id} requires a missing image")
        image_bytes = question.image_path.read_bytes()
        images.append(base64.b64encode(image_bytes).decode("ascii"))
        image_metadata.append(
            {
                "path": str(question.image_path),
                "bytes": len(image_bytes),
                "sha256": hashlib.sha256(image_bytes).hexdigest(),
            }
        )
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": prompts.answer_system,
            },
            {
                "role": "user",
                "content": make_prompt(batch, prompts.answer_instruction, prompts),
                **({"images": images} if images else {}),
            },
        ],
        "stream": False,
        "think": thinking,
        "format": schema,
        "keep_alive": "10m",
        "options": options,
    }
    endpoint = f"{base_url.rstrip('/')}/api/chat"
    raw_request = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if verbose_log is not None:
        logged_payload = {
            **payload,
            "messages": [
                payload["messages"][0],
                {
                    **payload["messages"][1],
                    **({"images": image_metadata} if images else {}),
                },
            ],
        }
        write_verbose(
            verbose_log,
            f"RAW REQUEST POST {endpoint}",
            json.dumps(logged_payload, ensure_ascii=False, separators=(",", ":")),
        )
    request = Request(
        endpoint,
        data=raw_request.encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            raw_response = response.read().decode("utf-8", errors="replace")
            write_verbose(verbose_log, f"RAW RESPONSE HTTP {response.status}", raw_response)
            result = json.loads(raw_response)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        write_verbose(verbose_log, f"RAW RESPONSE HTTP {exc.code}", detail)
        raise RuntimeError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError) as exc:
        write_verbose(verbose_log, "TRANSPORT ERROR", str(exc))
        raise RuntimeError(f"could not reach Ollama at {endpoint}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Ollama returned invalid JSON: {exc}") from exc

    stored_response = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    try:
        content = parse_ollama_content(result["message"]["content"])
    except (AttributeError, KeyError, TypeError, json.JSONDecodeError):
        content = None
    return batch_predictions(content, batch, result), stored_response


def vllm_chat_payload(
    model: str, system: str, prompt: str, schema: dict[str, Any], seed: int, thinking: bool | str, questions: int
) -> dict[str, Any]:
    """A chat request with an answer schema through vLLM's chat API, which SGLang and TensorFold also serve, with the
    run's seed. Without thinking it decodes greedily (temperature 0); with thinking it samples with the server's
    defaults, because greedy decoding makes reasoning loop. The answer schema applies to the reply after the thinking.
    `thinking` is a bool, or the chat template's reasoning_effort (--vllm-reasoning-effort), which also turns it on."""
    enabled = bool(thinking)
    template = {"enable_thinking": enabled, "thinking": enabled}
    if isinstance(thinking, str):
        template["reasoning_effort"] = thinking
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "seed": seed,
        "max_tokens": VLLM_THINKING_MAX_TOKENS if enabled else VLLM_TOKENS_PER_ANSWER * questions,
        "response_format": {"type": "json_schema", "json_schema": {"name": "answers", "schema": schema, "strict": True}},
        # Qwen's, Gemma's and GLM's chat templates read enable_thinking, DeepSeek's reads thinking; each ignores the
        # other. Qwen3.8's also reads reasoning_effort (xhigh when unset).
        "chat_template_kwargs": template,
    }
    if not enabled:
        payload["temperature"] = 0
    return payload


def ask_vllm(
    base_url: str,
    model: str,
    batch: list[Question],
    timeout: float,
    seed: int,
    thinking: bool | str,
    verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
    retry_empty: bool = True,
) -> tuple[list[str | None], str]:
    """The Ollama request through vLLM's chat API (vllm_chat_payload): the same prompt and answer schema.

    The server also returns each generated token's log probability and top alternatives. The stored
    response keeps, instead of those, each question's answer and its letter probabilities
    (letter_probabilities), keyed by question ID. An EMPTY reply is asked once more (post_chat), the first kept under
    "empty_first_reply"; a BROKEN reply's clearly readable letters are read (read_broken), without probabilities."""
    payload = vllm_chat_payload(
        model, prompts.answer_system, make_prompt(batch, prompts.answer_instruction, prompts), answers_schema(batch), seed, thinking,
        len(batch),
    )
    payload.update(logprobs=True, top_logprobs=VLLM_TOP_LOGPROBS)
    result, first = post_chat(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        payload,
        {"Content-Type": "application/json"},
        timeout,
        verbose_log,
        "vLLM",
        retry_empty,
    )
    try:
        message = result["choices"][0]["message"]["content"]
        content = parse_ollama_content(message)
    except (AttributeError, IndexError, KeyError, TypeError, json.JSONDecodeError):
        message, content = None, None
    predictions = batch_predictions(content, batch, result)
    probabilities = letter_probabilities(result, message, batch)
    for response in (result, first or {}):
        for choice in response.get("choices") or []:
            choice.pop("logprobs", None)
    result["answers"] = {
        str(question.question_id): {"answer": prediction, "probabilities": probabilities.get(index)}
        for index, (question, prediction) in enumerate(zip(batch, predictions), 1)
    }
    predictions = read_broken(result, reads_whole("vllm", result, batch), batch, "letter", predictions, result["answers"])
    if first is not None:
        result["empty_first_reply"] = first
    return predictions, json.dumps(result, ensure_ascii=False, separators=(",", ":"))


def ask_vllm_stated(
    base_url: str,
    model: str,
    batch: list[Question],
    timeout: float,
    seed: int,
    thinking: bool | str,
    verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
    retry_empty: bool = True,
) -> tuple[list[str | None], str]:
    """The hosted models' request through vLLM's chat API (vllm_chat_payload), for a server that returns no token
    probabilities, such as TensorFold: the prompt, system instruction and schema of the Claude, OpenAI and Gemini
    providers, a letter and a stated 0-1 confidence per question. Stored like the Gemini provider's response. An EMPTY
    reply is asked once more (post_chat), the first kept under "empty_first_reply"; a BROKEN reply's clearly readable
    letters are read (read_broken)."""
    payload = vllm_chat_payload(
        model, prompts.confidence_system, make_prompt(batch, prompts.confidence_instruction, prompts), confidence_schema(batch),
        seed, thinking, len(batch),
    )
    result, first = post_chat(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        payload,
        {"Content-Type": "application/json"},
        timeout,
        verbose_log,
        "vLLM",
        retry_empty,
    )
    try:
        answers = json.loads(result["choices"][0]["message"]["content"]).get("answers")
    except (AttributeError, IndexError, KeyError, TypeError, json.JSONDecodeError):
        answers = None
    predictions, per_question = confidence_answers(answers, batch)
    if any(prediction is None for prediction in predictions):
        print(f"warning: incomplete vLLM response: {result!r}", file=sys.stderr)
    predictions = read_broken(result, reads_whole("stated", result, batch), batch, "confidence", predictions, per_question)
    stored: dict[str, Any] = {"answers": per_question, "response": result}
    if first is not None:
        stored["empty_first_reply"] = first
    stored_response = json.dumps(stored, ensure_ascii=False, separators=(",", ":"))
    return predictions, stored_response


# A question's answer in a reply to make_prompt: "<number>": "<letter>".
REPLY_ANSWER = re.compile(r'"(\d+)"\s*:\s*"([A-Z])"')


def letter_probabilities(result: Any, content: str | None, batch: list[Question]) -> dict[int, dict[str, float]]:
    """Each question's option probabilities, by its number in the batch, from the token log probabilities
    of a reply to make_prompt.

    The token that writes a question's answer letter, and its top alternatives, give the probability of
    each option letter at that point: alternatives that differ from the written token only in the letter
    count for their letter. The probabilities are renormalized over the question's options; a letter
    outside the top alternatives counts as 0. The reply is the end of the tokens, so thinking before it
    is skipped. Questions whose letter cannot be found are left out."""
    tokens = (((result.get("choices") or [{}])[0].get("logprobs") or {}).get("content")) or []
    text = "".join(token["token"] for token in tokens)
    start = text.rfind(content) if content else -1
    if start < 0:
        return {}
    offsets = list(itertools.accumulate((len(token["token"]) for token in tokens), initial=0))
    found: dict[int, dict[str, float]] = {}
    for match in REPLY_ANSWER.finditer(content):
        number, letter = int(match.group(1)), match.group(2)
        if not 1 <= number <= len(batch):
            continue
        position = start + match.start(2)
        index = bisect.bisect_right(offsets, position) - 1
        written, at = tokens[index]["token"], position - offsets[index]
        mass = dict.fromkeys((option.label for option in batch[number - 1].options), 0.0)
        counted_written = False
        for alternative in tokens[index].get("top_logprobs") or []:
            other = alternative["token"]
            if len(other) == len(written) and other[:at] == written[:at] and other[at + 1 :] == written[at + 1 :] and other[at] in mass:
                mass[other[at]] += math.exp(alternative["logprob"])
                counted_written = counted_written or other == written
        if not counted_written and letter in mass:
            mass[letter] += math.exp(tokens[index]["logprob"])
        total = sum(mass.values())
        if total > 0 and mass.get(letter, 0.0) > 0:
            found[number] = {label: value / total for label, value in mass.items()}
    return found


def confidence_schema(batch: list[Question]) -> dict[str, Any]:
    """Structured-output schema: one supplied option and a 0-1 confidence per numbered question."""
    properties = {
        str(index): {
            "type": "object",
            "properties": {
                "answer": {"type": "string", "enum": [option.label for option in question.options]},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["answer", "confidence"],
            "additionalProperties": False,
        }
        for index, question in enumerate(batch, 1)
    }
    return {
        "type": "object",
        "properties": {
            "answers": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
                "additionalProperties": False,
            }
        },
        "required": ["answers"],
        "additionalProperties": False,
    }


def confidence_answers(
    answers: Any, batch: list[Question]
) -> tuple[list[str | None], dict[str, dict[str, Any]]]:
    """Valid letters in batch order, and each answer with its confidence keyed by question ID."""
    predictions: list[str | None] = []
    per_question: dict[str, dict[str, Any]] = {}
    for index, question in enumerate(batch, 1):
        item = answers.get(str(index)) if isinstance(answers, dict) else None
        answer = item.get("answer") if isinstance(item, dict) else None
        confidence = item.get("confidence") if isinstance(item, dict) else None
        if answer not in [option.label for option in question.options]:
            answer = None
        if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            confidence = None
        predictions.append(answer)
        per_question[str(question.question_id)] = {"answer": answer, "confidence": confidence}
    return predictions, per_question


# The answer layout stated in the prompt (--openrouter-answer-layout), for an endpoint without structured outputs: one
# more paragraph at the end of the user message, in the language of the run's chat prompts (told apart by their
# question headers, which the "I don't know" prompts share), fixed text apart from each question's number and letters,
# which are those the answer schema's enum would allow (the "I don't know" option's letter among them when it is on).
ANSWER_LAYOUT_TEXT = {
    TURKISH_CHAT.question_header: (
        'Yalnızca tam olarak şu düzende tek bir JSON nesnesi döndürün, başka hiçbir şey yazmayın: {"answers": '
        '{"<soru numarası>": {"answer": "<harf>", "confidence": <0 ile 1 arasında bir sayı>}}}. Aşağıdaki her soru '
        "numarasını tam bir kez, izin verilen harflerinden biriyle verin: {letters}."
    ),
    ENGLISH_CHAT.question_header: (
        'Return only one JSON object in exactly this layout and nothing else: {"answers": {"<question number>": '
        '{"answer": "<letter>", "confidence": <number from 0 to 1>}}}. Give every question number below exactly once, '
        "with one of its allowed letters: {letters}."
    ),
}
# One Markdown code fence around a whole reply, which the answer-layout reader may remove.
FENCED_REPLY = re.compile(r"```[A-Za-z]*[ \t]*\n(.*)\n[ \t]*```", re.DOTALL)


def answer_layout_text(batch: list[Question], prompts: ChatPrompts) -> str:
    """The paragraph that states the answer layout for `batch` in the language of `prompts`."""
    letters = "; ".join(
        f"{index}: {', '.join(option.label for option in question.options)}" for index, question in enumerate(batch, 1)
    )
    return ANSWER_LAYOUT_TEXT[prompts.question_header].replace("{letters}", letters)


class JsonPairs(list):
    """A JSON object as its (key, value) pairs in order, a repeated key kept as often as it appears."""


def reject_json_constant(name: str) -> Any:
    raise ValueError(f"not a JSON number: {name}")


def layout_entries(text: str, batch: list[Question]) -> dict[str, list[Any]] | None:
    """The answer entries of a reply to the answer layout by question number, a repeated number with each of its values,
    or None when the reply is not, as a whole, one JSON object {"answers": {...}} whose keys are question numbers of the
    batch (after one surrounding Markdown code fence is removed)."""
    fenced = FENCED_REPLY.fullmatch(text.strip())
    if fenced:
        text = fenced.group(1)
    try:
        reply = json.loads(text, object_pairs_hook=JsonPairs, parse_constant=reject_json_constant)
    except ValueError:
        reply = None
    numbers = {str(index) for index in range(1, len(batch) + 1)}
    if not (isinstance(reply, JsonPairs) and len(reply) == 1 and reply[0][0] == "answers" and isinstance(reply[0][1], JsonPairs)):
        return None
    if not all(key in numbers for key, _ in reply[0][1]):
        return None
    found: dict[str, list[Any]] = {}
    for key, value in reply[0][1]:
        found.setdefault(key, []).append(value)
    return found


def layout_answers(text: str, batch: list[Question]) -> tuple[list[str | None], dict[str, dict[str, Any]]]:
    """Read a reply to the answer layout strictly, as confidence_answers returns them: the reply must be what
    layout_entries reads as a whole, else every answer is invalid. A question's answer is valid only when its number
    appears exactly once, as an object of exactly "answer", one of the question's letters, and "confidence", a number
    from 0 to 1; anything else leaves that question invalid. Nothing is filled in, guessed, re-mapped or taken from free
    text."""
    found = layout_entries(text, batch) or {}
    predictions: list[str | None] = []
    per_question: dict[str, dict[str, Any]] = {}
    for index, question in enumerate(batch, 1):
        answer = confidence = None
        values = found.get(str(index), [])
        if len(values) == 1 and isinstance(values[0], JsonPairs) and sorted(key for key, _ in values[0]) == ["answer", "confidence"]:
            item = dict(values[0])
            letter, stated = item["answer"], item["confidence"]
            valid_confidence = isinstance(stated, (int, float)) and not isinstance(stated, bool) and 0 <= stated <= 1
            if isinstance(letter, str) and letter in [option.label for option in question.options] and valid_confidence:
                answer, confidence = letter, stated
        predictions.append(answer)
        per_question[str(question.question_id)] = {"answer": answer, "confidence": confidence}
    return predictions, per_question


# Empty and broken chat replies (the project lead's rule, bus #3215). A chat completions reply is EMPTY when it finished
# normally (finish_reason "stop") and its final content, stripped, is empty or an empty JSON object; it is asked once
# more. A reply cut off at the output limit (finish_reason "length") is never empty and never read. A reply is BROKEN
# when it has content but the run's reader cannot read it as a whole; then broken_answers reads its clearly readable
# letters and the rest stay invalid.
EMPTY_CONTENT = re.compile(r"\s*(?:\{\s*\}\s*)?")
CUT_FINISH_REASON = "length"
# A JSON number, as a stated confidence is written.
JSON_NUMBER = r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?"
# The answer shapes of the chat requests' schemas: "letter" for make_prompt's ("<number>": "<letter>", the vllm
# provider), "confidence" for confidence_schema's and the answer layout's ("<number>": {"answer": "<letter>",
# "confidence": <number>}, or with "confidence" first).
ANSWER_SHAPES = ("letter", "confidence")


def reply_text(result: Any) -> str | None:
    """The final content of a chat completions response: its first choice's content ("" when it has none), after any
    thinking closed by </think>; None when the response has no message. Reasoning the response carries apart from the
    content is never part of it."""
    try:
        message = result["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        return None
    if not isinstance(message, dict):
        return None
    text = message.get("content") or ""
    if not isinstance(text, str):
        return None
    return text.split("</think>", 1)[1] if "</think>" in text else text


def finish_reason(result: Any) -> str | None:
    """The first choice's finish_reason of a chat completions response, or None."""
    try:
        return result["choices"][0].get("finish_reason")
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def empty_reply(result: Any) -> bool:
    """Whether a chat completions response is EMPTY: finished normally ("stop") with a final content that is, stripped,
    empty or an empty JSON object."""
    text = reply_text(result)
    return finish_reason(result) == "stop" and text is not None and EMPTY_CONTENT.fullmatch(text) is not None


def reply_error(result: Any) -> str | None:
    """Why a chat completions reply that came back with HTTP 200 is a failure and not the model's reply, or None for a
    reply: an "error" object in its place (OpenRouter reports an upstream failure so, e.g. code 502), a first choice
    that finished with "error", as its finish_reason or its native one (OpenRouter's upstream failure in mid-reply, e.g.
    a timeout or an overloaded provider; OpenRouter bills it nothing), or an error object on that choice. Such replies
    were once stored as answers without a letter (Zeki #5264; the last two shapes after logic #5327). A first choice
    that finished with "abort" is one too: vLLM ends the open requests of a server that is being stopped so, and sends
    the text it has so far."""
    if not isinstance(result, dict):
        return None
    if result.get("error") is not None:
        error = result["error"]
        code = error.get("code") if isinstance(error, dict) else None
        return f"error {code}" if code is not None else "an error object"
    choices = result.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
    if choice is None:
        return None
    if choice.get("finish_reason") == "abort":
        return "finish_reason abort"
    native = choice.get("native_finish_reason")
    if choice.get("finish_reason") == "error" or native == "error":
        return f"finish_reason error ({native})" if native and native != "error" else "finish_reason error"
    if choice.get("error") is not None:
        code = choice["error"].get("code") if isinstance(choice["error"], dict) else None
        return f"an error on the reply ({code})" if code is not None else "an error on the reply"
    return None


def post_reply(
    endpoint: str, payload: dict[str, Any], headers: dict[str, str], timeout: float, verbose_log: TextIO | None,
    service: str, guard: SpendGuard | None = None,
) -> Any:
    """post_json's reply, asked again while it is an error (reply_error) with post_json's retries and delays for a
    failed request; a RuntimeError when they run out, so that an error is never stored as the model's reply."""
    attempt = 0
    while True:
        result, _ = post_json(endpoint, payload, headers, timeout, verbose_log, service, guard)
        failure = reply_error(result)
        if failure is None:
            return result
        if attempt == JEV_MAX_RETRIES:
            raise RuntimeError(f"{service} replied with an error, not an answer: {failure}")
        delay = jev_retry_delay(None, attempt)
        attempt += 1
        print(f"warning: {service} request failed ({failure}); retry {attempt}/{JEV_MAX_RETRIES} in {delay:.1f}s",
              file=sys.stderr)
        time.sleep(delay)


def post_chat(
    endpoint: str, payload: dict[str, Any], headers: dict[str, str], timeout: float, verbose_log: TextIO | None,
    service: str, retry_empty: bool = True, guard: SpendGuard | None = None,
) -> tuple[Any, Any | None]:
    """A chat completions request through post_reply (an error in place of the reply is asked again as a failed request
    is, never kept), asked once more, the same request, when its reply is EMPTY (and `retry_empty`): the reply to use,
    and the first, empty reply when there was a retry, else None. A second empty reply stays empty. With a spending
    `guard`, the first, empty reply is kept in the ledger until the once-more ask is done: a request resumed after the
    cap held that ask back, or after a stop, asks only the second time; once the second reply came back it is replayed
    until the caller has stored it; and when that ask may have gone out with its reply unknown, the request stops
    (UncertainRetry) rather than ask a third time or score an empty reply (Zeki #9996, #10033, #10111 R4)."""
    if guard is None or not retry_empty:
        result = post_reply(endpoint, payload, headers, timeout, verbose_log, service, guard)
        if not retry_empty or not empty_reply(result):
            return result, None
        print(f"warning: empty {service} reply; asking once more", file=sys.stderr)
        return post_reply(endpoint, payload, headers, timeout, verbose_log, service, guard), result
    key = guard.request_key(payload)
    held, asked, second = guard.empty_state(key)
    if held is not None and second is not None:
        guard.note_pending(key)
        return second, held  # both replies came back before a stop: the outcome as it was received
    if held is not None and asked:
        raise UncertainRetry(f"{service}'s once-more ask after an empty reply may have gone out before a stop and its reply "
                             f"is unknown (ledger {guard.ledger}, key {key[:12]}): not asked a third time, not scored")
    if held is not None:
        result = held
        guard.mark_empty(key, "empty_taken")
    else:
        result = post_reply(endpoint, payload, headers, timeout, verbose_log, service, guard)
        if not empty_reply(result):
            return result, None
        guard.hold_empty(key, result)
    print(f"warning: empty {service} reply; asking once more", file=sys.stderr)
    try:
        with guard.asking_again(key):
            retry = post_reply(endpoint, payload, headers, timeout, verbose_log, service, guard)
    except SpendCapReached:
        raise  # held back before sending: the held reply waits for the resumed request
    except Exception:
        guard.mark_empty(key, "empty_retry_failed")  # no reply came back: an error is never kept as the reply
        raise
    guard.mark_empty(key, "empty_done", retry)  # kept, and replayed, until the caller has stored it (acknowledge)
    guard.note_pending(key)
    return retry, result


# The readers of the chat replies, by the path that asks: "vllm" (ask_vllm: the content as parse_ollama_content reads
# it, {"answers": {"<number>": "<letter>"}}), "stated" (ask_vllm_stated: the content's JSON "answers" object), "json"
# (ask_openrouter_chat with the schema or JSON mode: the final content's JSON "answers" object), "layout"
# (ask_openrouter_chat with the answer layout: layout_entries) and "plain" (ask_vllm_plain: plain_answer).
CHAT_READERS = ("vllm", "stated", "json", "layout", "plain")


def reads_whole(reader: str, result: Any, batch: list[Question]) -> bool:
    """Whether `reader` (CHAT_READERS) reads a chat completions response as a whole, as the path that asked reads it:
    each question's answer then stands or falls on its own entry. The plain reader reads every reply whole: a reply
    without a valid answer line is invalid, and nothing else is read from it."""
    if reader == "plain":
        return True
    try:
        content = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return False
    if not isinstance(content, str):
        return False
    try:
        if reader == "vllm":
            parsed = parse_ollama_content(content)
            return isinstance(parsed, dict) and isinstance(parsed.get("answers"), dict)
        if reader == "stated":
            parsed = json.loads(content)
            return isinstance(parsed, dict) and isinstance(parsed.get("answers"), dict)
    except json.JSONDecodeError:
        return False
    text = reply_text(result) or ""
    if reader == "json":
        return isinstance(json_answers(text.strip()), dict)
    if reader == "layout":
        return layout_entries(text, batch) is not None
    raise ValueError(f"unknown chat reader {reader!r}")


def broken_reply(result: Any, read_whole: bool) -> bool:
    """Whether a chat completions response is BROKEN: it has content (it is not empty), it was not cut off at the output
    limit, and the run's reader could not read it as a whole (`read_whole` False)."""
    text = reply_text(result)
    return (not read_whole and text is not None and EMPTY_CONTENT.fullmatch(text) is None
            and finish_reason(result) != CUT_FINISH_REASON)


def answer_entries(text: str, number: int, shape: str) -> tuple[int, str | None, float | None]:
    """How often question `number`'s key appears in `text`, and when it appears once, as an answer entry of `shape`
    (ANSWER_SHAPES), its letter and the confidence readable in the same entry (a number from 0 to 1), else None."""
    key = rf'"{number}"\s*:'
    count = len(re.findall(rf'(?<![\w"]){key}', text))
    if count != 1:
        return count, None, None
    if shape == "letter":
        found = re.search(rf'(?<![\w"]){key}\s*"([^"\\]*)"', text)
        return count, found.group(1) if found else None, None
    letter = rf'"answer"\s*:\s*"([^"\\]*)"'
    confidence = rf'"confidence"\s*:\s*({JSON_NUMBER})'
    first = re.search(rf'(?<![\w"]){key}\s*\{{\s*{letter}(?:\s*,\s*{confidence}\s*\}})?', text)
    if first:
        letter_text, stated = first.group(1), first.group(2)
    else:
        second = re.search(rf'(?<![\w"]){key}\s*\{{\s*{confidence}\s*,\s*{letter}', text)
        if not second:
            return count, None, None
        stated, letter_text = second.group(1), second.group(2)
    value = float(stated) if stated is not None else None
    return count, letter_text, value if value is not None and 0 <= value <= 1 else None


def broken_answers(text: str, batch: list[Question], shape: str) -> tuple[list[str | None], list[float | None]]:
    """The clearly readable letters of a BROKEN reply's final content, in batch order, and their confidences: a
    question's letter is read when its number appears exactly once in the content, as an answer entry of the requested
    shape (answer_entries), with a letter the question allows; its confidence when the same entry holds a number from 0
    to 1. Everything else stays None: nothing is inferred."""
    letters: list[str | None] = []
    confidences: list[float | None] = []
    for index, question in enumerate(batch, 1):
        _, letter, confidence = answer_entries(text, index, shape)
        allowed = letter is not None and letter in [option.label for option in question.options]
        letters.append(letter if allowed else None)
        confidences.append(confidence if allowed else None)
    return letters, confidences


def read_broken(
    result: Any, read_whole: bool, batch: list[Question], shape: str, predictions: list[str | None],
    per_question: dict[str, dict[str, Any]],
) -> list[str | None]:
    """The run reader's predictions, with the clearly readable letters of a BROKEN reply (broken_answers) in place of
    its invalid ones; each answer read so is marked in `per_question` ("read_from_broken_reply": true, its confidence
    under "confidence" where the entry holds one). A reply that is not broken is left as it is."""
    if not broken_reply(result, read_whole):
        return predictions
    letters, confidences = broken_answers(reply_text(result) or "", batch, shape)
    merged = list(predictions)
    for index, (question, letter, confidence) in enumerate(zip(batch, letters, confidences)):
        if merged[index] is None and letter is not None:
            merged[index] = letter
            entry = per_question.setdefault(str(question.question_id), {})
            entry["answer"] = letter
            if shape == "confidence":
                entry["confidence"] = confidence
            entry["read_from_broken_reply"] = True
    if merged != predictions:
        print(f"warning: read {sum(a is None for a in predictions) - sum(a is None for a in merged)} answer(s) from a broken reply",
              file=sys.stderr)
    return merged


def unconfident_answers(text: str, batch: list[Question]) -> list[str | None]:
    """For a reply to the answer layout that layout_entries reads as a whole: the letter of each question whose entry
    the strict reader rejects only for its confidence (its number appears exactly once, as an object with one "answer",
    a letter the question allows, and at most one "confidence" besides, which is missing or not a number from 0 to 1),
    in batch order; None for every other question. A letter the question does not allow is never read."""
    found = layout_entries(text, batch) or {}
    letters: list[str | None] = []
    for index, question in enumerate(batch, 1):
        values = found.get(str(index), [])
        letter = None
        if len(values) == 1 and isinstance(values[0], JsonPairs):
            keys = [key for key, _ in values[0]]
            if keys.count("answer") == 1 and keys.count("confidence") <= 1 and set(keys) <= {"answer", "confidence"}:
                item = dict(values[0])
                stated = item.get("confidence")
                valid_confidence = isinstance(stated, (int, float)) and not isinstance(stated, bool) and 0 <= stated <= 1
                if isinstance(item["answer"], str) and item["answer"] in [option.label for option in question.options] \
                        and not valid_confidence:
                    letter = item["answer"]
        letters.append(letter)
    return letters


def read_unconfident(
    text: str, batch: list[Question], predictions: list[str | None], per_question: dict[str, dict[str, Any]],
) -> list[str | None]:
    """layout_answers' predictions, with the letters of unconfident_answers in place of the invalid ones they cover, each
    marked in `per_question` ("read_without_confidence": true, with no confidence): a clearly readable letter scores
    even without a confidence (bus #3215)."""
    merged = list(predictions)
    for index, (question, letter) in enumerate(zip(batch, unconfident_answers(text, batch))):
        if merged[index] is None and letter is not None:
            merged[index] = letter
            per_question[str(question.question_id)] = {"answer": letter, "confidence": None, "read_without_confidence": True}
    return merged


def ask_openai(
    codex_bin: str,
    model: str,
    batch: list[Question],
    timeout: float,
    reasoning: str,
    verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
    web: bool = False,
) -> tuple[list[str | None], str]:
    """Answer a batch with a stated 0-1 confidence per question through the Codex CLI; with `web`, Codex's live web
    search on (web_search="live", Codex's documented setting), otherwise off."""
    schema = confidence_schema(batch)
    prompt = make_prompt(batch, prompts.confidence_instruction, prompts)
    with tempfile.TemporaryDirectory(prefix="turkce-codex-") as temporary:
        temporary_path = Path(temporary)
        instructions_path = temporary_path / "instructions.md"
        schema_path = temporary_path / "answer-schema.json"
        output_path = temporary_path / "answer.json"
        instructions_path.write_text(prompts.confidence_system, encoding="utf-8")
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        # Replace Codex's agent instructions, turn off web search (unless `web`) and the tools that can be switched
        # off, and skip user config and rules. The prompt goes through stdin: given a prompt argument,
        # Codex also reads piped stdin and waits for it to close.
        command = [
            codex_bin,
            "-c",
            'forced_login_method="chatgpt"',
            "-c",
            f'model_reasoning_effort="{reasoning}"',
            "-c",
            f'model_instructions_file="{instructions_path}"',
            "-c",
            f'web_search="{"live" if web else "disabled"}"',
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "--ignore-rules",
            "--sandbox",
            "read-only",
            "--model",
            model,
            "--json",
            "--output-schema",
            str(schema_path),
            "--output-last-message",
            str(output_path),
            *(argument for feature in CODEX_DISABLED_FEATURES for argument in ("--disable", feature)),
            "-",
        ]
        write_verbose(
            verbose_log,
            "OPENAI CODEX OAUTH REQUEST",
            json.dumps(
                {"command": command, "prompt": prompt, "schema": schema},
                ensure_ascii=False,
                indent=2,
            ),
        )
        try:
            completed = subprocess.run(
                command,
                input=prompt,
                cwd=temporary,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=oauth_environment(),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"OpenAI Codex OAuth request timed out after {timeout:g}s"
            ) from exc
        write_verbose(verbose_log, "OPENAI CODEX OAUTH RESPONSE", completed.stdout or completed.stderr)
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise RuntimeError(
                f"OpenAI Codex CLI exited with {completed.returncode}: {detail}"
            )
        try:
            events = [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"OpenAI Codex CLI printed a line that is not a JSON event: {exc}") from exc
        if not output_path.is_file():
            raise RuntimeError("OpenAI Codex CLI did not write its final structured response")
        final_output = output_path.read_text(encoding="utf-8").strip()
    usage = next(
        (event.get("usage") for event in reversed(events) if event.get("type") == "turn.completed"),
        None,
    )
    try:
        answers = json.loads(final_output)["answers"]
    except (KeyError, TypeError, json.JSONDecodeError):
        answers = None
    predictions, per_question = confidence_answers(answers, batch)
    stored_response = json.dumps(
        {
            "provider": "openai-chatgpt-oauth",
            "answers": per_question,
            "usage": usage,
            "events": events,
            "stderr": completed.stderr,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    if any(prediction is None for prediction in predictions):
        print(f"warning: incomplete OpenAI response: {final_output!r}", file=sys.stderr)
    return predictions, stored_response


def ask_claude(
    claude_bin: str,
    model: str,
    batch: list[Question],
    timeout: float,
    effort: str,
    verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
    web: bool = False,
) -> tuple[list[str | None], str]:
    """Answer a batch with a stated 0-1 confidence per question through the Claude Code CLI; with `web`, Claude Code's
    WebSearch tool is the one tool it has (and is allowed without asking)."""
    schema = confidence_schema(batch)
    prompt = make_prompt(batch, prompts.confidence_instruction, prompts)
    # Replace Claude Code's agent prompt and drop tools (all but WebSearch with `web`), settings, MCP servers and saved
    # sessions so only the benchmark prompt reaches the model.
    command = [
        claude_bin,
        "--print",
        "--model",
        model,
        "--effort",
        effort,
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(schema, ensure_ascii=False),
        "--system-prompt",
        prompts.confidence_system,
        "--tools",
        "WebSearch" if web else "",
        *(("--allowedTools", "WebSearch") if web else ()),
        "--setting-sources",
        "",
        "--strict-mcp-config",
        "--no-session-persistence",
    ]
    write_verbose(
        verbose_log,
        "CLAUDE CODE SUBSCRIPTION REQUEST",
        json.dumps({"command": command, "prompt": prompt}, ensure_ascii=False, indent=2),
    )
    # Claude Code processes share one sign-in. When its token expires, parallel runs all try to refresh it
    # and the losers fail with a transient error that names this; they wait and retry.
    for attempt in range(CLAUDE_REFRESH_RETRIES + 1):
        with tempfile.TemporaryDirectory(prefix="turkce-claude-") as temporary:
            try:
                completed = subprocess.run(
                    command,
                    input=prompt,
                    cwd=temporary,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    env=claude_subscription_environment(),
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"Claude Code request timed out after {timeout:g}s") from exc
        write_verbose(verbose_log, "CLAUDE CODE SUBSCRIPTION RESPONSE", completed.stdout or completed.stderr)
        detail = completed.stderr.strip() or completed.stdout.strip()
        if completed.returncode == 0 or CLAUDE_REFRESH_FAILURE not in detail or attempt == CLAUDE_REFRESH_RETRIES:
            break
        print(
            f"warning: Claude Code could not refresh its sign-in; retry {attempt + 1}/{CLAUDE_REFRESH_RETRIES} "
            f"in {CLAUDE_REFRESH_DELAY:g}s",
            file=sys.stderr,
        )
        time.sleep(CLAUDE_REFRESH_DELAY)
    if completed.returncode != 0:
        raise RuntimeError(f"Claude Code exited with {completed.returncode}: {detail}")
    try:
        output = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Claude Code returned invalid JSON: {exc}") from exc
    if not isinstance(output, dict) or output.get("is_error"):
        raise RuntimeError(f"Claude Code reported an error: {completed.stdout.strip()}")
    answers = (output.get("structured_output") or {}).get("answers")
    predictions, per_question = confidence_answers(answers, batch)
    stored_response = json.dumps(
        {
            "provider": "claude-subscription",
            "answers": per_question,
            "output": output,
            "stderr": completed.stderr,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    if any(prediction is None for prediction in predictions):
        print(f"warning: incomplete Claude response: {completed.stdout.strip()!r}", file=sys.stderr)
    return predictions, stored_response


def gemini_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or (
        GEMINI_KEY_FILE.expanduser().read_text(encoding="utf-8").strip() if GEMINI_KEY_FILE.expanduser().is_file() else ""
    )
    if not key:
        raise ValueError(f"set GEMINI_API_KEY or put the key in {GEMINI_KEY_FILE} for --provider gemini")
    return key


def ask_gemini(
    api_key: str,
    model: str,
    batch: list[Question],
    timeout: float,
    thinking_level: str,
    verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
    web: bool = False,
) -> tuple[list[str | None], str]:
    """Answer a batch with a stated 0-1 confidence per question through the Gemini API's generateContent:
    the prompt, system instruction and schema the Claude and OpenAI providers use. Gemini 3 models take no
    temperature, top_p or top_k, so the request sends none; the thinking level is set. With `web`, the google_search
    tool (Grounding with Google Search) is on."""
    payload = {
        "systemInstruction": {"parts": [{"text": prompts.confidence_system}]},
        "contents": [{"role": "user", "parts": [{"text": make_prompt(batch, prompts.confidence_instruction, prompts)}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": confidence_schema(batch),
            "thinkingConfig": {"thinkingLevel": thinking_level},
        },
    }
    if web:
        payload["tools"] = [{"google_search": {}}]
    result, _ = post_json(
        f"{GEMINI_URL}/models/{model}:generateContent",
        payload,
        {"Content-Type": "application/json", "x-goog-api-key": api_key},
        timeout,
        verbose_log,
        "Gemini",
    )
    try:
        parts = result["candidates"][0]["content"]["parts"]
        # Thought summaries, when returned, are parts marked thought; the answer is the rest.
        text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        answers = json.loads(text).get("answers")
    except (KeyError, IndexError, TypeError, AttributeError, json.JSONDecodeError):
        answers = None
    predictions, per_question = confidence_answers(answers, batch)
    if any(prediction is None for prediction in predictions):
        print(f"warning: incomplete Gemini response: {result!r}", file=sys.stderr)
    stored_response = json.dumps({"answers": per_question, "response": result}, ensure_ascii=False, separators=(",", ":"))
    return predictions, stored_response


def omp_token(provider: str) -> str:
    """An OAuth access token from OMP's login for `provider` (`omp token PROVIDER`, which refreshes it when due; the
    binary from OMP_BIN or ~/.local/bin/omp). The token is never logged."""
    omp = os.environ.get("OMP_BIN") or str(Path("~/.local/bin/omp").expanduser())
    completed = subprocess.run([omp, "token", provider], capture_output=True, text=True, timeout=60, check=False)
    token = completed.stdout.strip()
    if completed.returncode != 0 or not token:
        raise RuntimeError(f"`omp token {provider}` failed (exit {completed.returncode}); log in to {provider} in OMP first")
    return token


def omp_login_field(provider: str, field: str) -> str:
    """A stored field of OMP's enabled login for `provider`, such as Antigravity's projectId (OMP's database, opened
    read-only)."""
    path = OMP_AGENT_DB.expanduser()
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT data FROM auth_credentials WHERE provider = ? AND disabled_cause IS NULL", (provider,)
        ).fetchall()
    finally:
        connection.close()
    for (data,) in rows:
        value = json.loads(data).get(field)
        if value:
            return str(value)
    raise RuntimeError(f"OMP's {provider} login has no {field}")


def json_answers(text: str) -> Any:
    """The `answers` object of a structured reply; None when the reply is not that JSON."""
    try:
        return json.loads(text).get("answers")
    except (TypeError, AttributeError, json.JSONDecodeError):
        return None


def ask_xai(
    model: str, batch: list[Question], timeout: float, effort: str, verbose_log: TextIO | None, prompts: ChatPrompts = TURKISH_CHAT,
    web: bool = False,
) -> tuple[list[str | None], str]:
    """Answer a batch with a stated 0-1 confidence per question through xAI's Responses API, with the SuperGrok
    subscription's token (OMP's xai-oauth login): the prompt, system prompt and schema of the other chat providers,
    the reasoning effort set, no temperature. With `web`, xAI's web_search tool is on."""
    payload = {
        "model": model,
        "instructions": prompts.confidence_system,
        "input": [{"role": "user", "content": make_prompt(batch, prompts.confidence_instruction, prompts)}],
        "store": False,
        "text": {"format": {"type": "json_schema", "name": "answers", "schema": confidence_schema(batch), "strict": True}},
        "reasoning": {"effort": effort},
    }
    if web:
        payload["tools"] = [{"type": "web_search"}]
    # A fresh token for every attempt: a retry after a 30-minute timeout must not send an expired one.
    def headers() -> dict[str, str]:
        return {"Content-Type": "application/json", "Authorization": f"Bearer {omp_token('xai-oauth')}"}

    result, _ = post_json(XAI_RESPONSES_URL, payload, headers, timeout, verbose_log, "xAI")
    # The answer is the output_text of the message items; reasoning items carry none.
    text = "".join(
        part.get("text", "")
        for item in (result.get("output") or []) if item.get("type") == "message"
        for part in (item.get("content") or []) if part.get("type") == "output_text"
    )
    answers = json_answers(text) if result.get("status") == "completed" else None
    predictions, per_question = confidence_answers(answers, batch)
    if any(prediction is None for prediction in predictions):
        print(f"warning: incomplete xAI response (status {result.get('status')!r})", file=sys.stderr)
    stored_response = json.dumps({"answers": per_question, "response": result}, ensure_ascii=False, separators=(",", ":"))
    return predictions, stored_response


def gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """A JSON schema as the Gemini Schema object of responseSchema: upper-case types and the property order given,
    without additionalProperties, which that format lacks (the listed properties are all required)."""
    converted: dict[str, Any] = {}
    for key, value in schema.items():
        if key == "type":
            converted["type"] = value.upper()
        elif key == "properties":
            converted["properties"] = {name: gemini_schema(item) for name, item in value.items()}
            converted["propertyOrdering"] = list(value)
        elif key == "items":
            converted["items"] = gemini_schema(value)
        elif key in ("required", "enum", "minimum", "maximum"):
            converted[key] = value
    return converted


def ask_antigravity(
    model: str, batch: list[Question], timeout: float, thinking_level: str, verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
) -> tuple[list[str | None], str]:
    """Answer a batch with a stated 0-1 confidence per question through Google Antigravity (the Google AI Ultra
    subscription, OMP's google-antigravity login): the Gemini API request of ask_gemini inside the Cloud Code Assist
    envelope the Antigravity app sends. Antigravity ignores responseJsonSchema (it answered in a fenced block with
    its own keys), so the same schema goes as responseSchema, Gemini's Schema object, which it enforces. Antigravity
    names each Gemini model per thinking level (MODEL-LEVEL); the request's thinkingLevel sets it too. The daily
    endpoint is asked first, then the sandbox one."""
    request = {
        "systemInstruction": {"parts": [{"text": prompts.confidence_system}]},
        "contents": [{"role": "user", "parts": [{"text": make_prompt(batch, prompts.confidence_instruction, prompts)}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": gemini_schema(confidence_schema(batch)),
            "thinkingConfig": {"thinkingLevel": thinking_level},
            "maxOutputTokens": ANTIGRAVITY_MAX_OUTPUT_TOKENS,
        },
        "sessionId": f"-{random.randrange(9_000_000_000_000_000_000)}",
    }
    antigravity_model = model if model.endswith(f"-{thinking_level}") else f"{model}-{thinking_level}"
    envelope = {
        "project": omp_login_field("google-antigravity", "projectId"),
        "requestId": f"agent/{uuid4()}/{int(time.time() * 1000)}/{uuid4()}/2",
        "request": request,
        "model": antigravity_model,
        "userAgent": "antigravity",
        "requestType": "agent",
    }
    # A fresh token for every attempt, as for xAI.
    def headers() -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {omp_token('google-antigravity')}",
            "User-Agent": ANTIGRAVITY_USER_AGENT,
        }

    for index, base in enumerate(ANTIGRAVITY_URLS):
        try:
            result, _ = post_json(f"{base}/v1internal:generateContent", envelope, headers, timeout, verbose_log, "Antigravity")
            break
        except RuntimeError:
            if index + 1 == len(ANTIGRAVITY_URLS):
                raise
    response = result.get("response") or {}
    try:
        parts = response["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
    except (KeyError, IndexError, TypeError):
        text = ""
    predictions, per_question = confidence_answers(json_answers(text), batch)
    if any(prediction is None for prediction in predictions):
        print("warning: incomplete Antigravity response", file=sys.stderr)
    stored_response = json.dumps(
        {"answers": per_question, "response": response, "antigravity_model": antigravity_model, "endpoint": base},
        ensure_ascii=False, separators=(",", ":"),
    )
    return predictions, stored_response


def ask_openrouter_chat(
    model: str, batch: list[Question], timeout: float, effort: str, order: str, require_parameters: bool,
    json_object: bool, verbose_log: TextIO | None, prompts: ChatPrompts = TURKISH_CHAT,
    max_tokens: int = OPENROUTER_MAX_TOKENS, answer_layout: bool = False, retry_empty: bool = True,
) -> tuple[list[str | None], str]:
    """Answer a batch with a stated 0-1 confidence per question through OpenRouter's chat completions, pinned to one
    provider endpoint without fallbacks: the prompt, system prompt and schema of the other chat providers, the
    reasoning effort set, temperature 1.0, output capped at max_tokens, OpenRouter's usage accounting (with its billed
    cost) included. With json_object the request asks for JSON mode without the schema, for an endpoint that lacks
    structured outputs (DeepSeek's own, which require_parameters would otherwise rule out). With answer_layout the
    request has no schema either, its user message ends with the paragraph of answer_layout_text (a prompt difference),
    and the reply is read by layout_answers; with json_object too it asks for JSON mode, else for no response format.
    An EMPTY reply is asked once more (post_chat), the first kept, with its usage, under "empty_first_reply"; a BROKEN
    reply's clearly readable letters are read (read_broken)."""
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise ValueError("--provider openrouter-chat requires OPENROUTER_API_KEY")
    if SPEND_GUARD is None:
        raise ValueError("--provider openrouter-chat is paid: it sends only under --spend-cap-usd and --spend-ledger")
    pin: dict[str, Any] = {"order": [order], "allow_fallbacks": False}
    if require_parameters:
        pin["require_parameters"] = True
    user = make_prompt(batch, prompts.confidence_instruction, prompts)
    if answer_layout:
        user += "\n\n" + answer_layout_text(batch, prompts)
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompts.confidence_system},
            {"role": "user", "content": user},
        ],
        "temperature": 1.0,
        "max_tokens": max_tokens,
        **({} if effort == "default" else {"reasoning_effort": effort}),
    }
    if json_object:
        payload["response_format"] = {"type": "json_object"}
    elif not answer_layout:
        payload["response_format"] = {
            "type": "json_schema", "json_schema": {"name": "answers", "schema": confidence_schema(batch), "strict": True}
        }
    payload["provider"] = pin
    payload["usage"] = {"include": True}
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
    result, first = post_chat(OPENROUTER_CHAT_URL, payload, headers, timeout, verbose_log, "OpenRouter", retry_empty,
                              SPEND_GUARD)
    return read_chat_reply(result, first, batch, answer_layout, f"OpenRouter response (served by {result.get('provider')!r})")


def read_chat_reply(
    result: Any, first: Any | None, batch: list[Question], answer_layout: bool, what: str
) -> tuple[list[str | None], str]:
    """A chat completions reply's answers with stated confidence and the record to store: read strictly in the answer
    layout (layout_answers, read_unconfident) or as the answers JSON, a BROKEN reply's clearly readable letters read
    (read_broken), and the first EMPTY reply of a request asked once more kept under "empty_first_reply"."""
    try:
        text = result["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError):
        text = ""
    # A reasoning model may put its thinking before the answer, closed by </think>.
    if "</think>" in text:
        text = text.split("</think>", 1)[1]
    if answer_layout:
        predictions, per_question = layout_answers(text, batch)
        predictions = read_unconfident(text, batch, predictions, per_question)
    else:
        predictions, per_question = confidence_answers(json_answers(text.strip()), batch)
    if any(prediction is None for prediction in predictions):
        print(f"warning: incomplete {what}", file=sys.stderr)
    reader = "layout" if answer_layout else "json"
    predictions = read_broken(result, reads_whole(reader, result, batch), batch, "confidence", predictions, per_question)
    stored: dict[str, Any] = {"answers": per_question, "response": result}
    if first is not None:
        stored["empty_first_reply"] = first
    stored_response = json.dumps(stored, ensure_ascii=False, separators=(",", ":"))
    return predictions, stored_response


def ask_agbench(
    url: str, model: str, batch: list[Question], timeout: float, verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT, answer_layout: bool = False, retry_empty: bool = True,
    reasoning_effort: str | None = None, label: str = "agbench", max_tokens: int = AGBENCH_MAX_TOKENS,
) -> tuple[list[str | None], str]:
    """Answer a batch with a stated 0-1 confidence per question through Can's Antigravity subscription bridge
    (agbench), an OpenAI-compatible chat endpoint: the prompt, system prompt and schema of the other chat providers,
    temperature 1.0 and max_tokens (default AGBENCH_MAX_TOKENS; Can's bridges ignore both, Logic's Claude bridge caps
    replies at 49,152 whatever is sent, #34539), none of OpenRouter's fields. With
    answer_layout, no response format and the answer layout paragraph ends the user message, as in
    ask_openrouter_chat. A bearer token only when AGBENCH_KEY is set. Empty and broken replies as ask_openrouter_chat's.
    Can's Copilot bridge (label "copilot") takes the same request plus reasoning_effort."""
    user = make_prompt(batch, prompts.confidence_instruction, prompts)
    if answer_layout:
        user += "\n\n" + answer_layout_text(batch, prompts)
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompts.confidence_system},
            {"role": "user", "content": user},
        ],
        "temperature": 1.0,
        "max_tokens": max_tokens,
    }
    if reasoning_effort is not None:
        payload["reasoning_effort"] = reasoning_effort
    if not answer_layout:
        payload["response_format"] = {
            "type": "json_schema", "json_schema": {"name": "answers", "schema": confidence_schema(batch), "strict": True}
        }
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("AGBENCH_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    result, first = post_chat(url, payload, headers, timeout, verbose_log, label, retry_empty)
    return read_chat_reply(result, first, batch, answer_layout, f"{label} response")


def ask_subq_chat(
    model: str, batch: list[Question], timeout: float, verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT, retry_empty: bool = True,
) -> tuple[list[str | None], str]:
    """Answer a batch with a stated 0-1 confidence per question through SubQ's chat completions (SubQ Savant; Can
    #11971): the prompt, system prompt and schema of the other chat providers, temperature 1.0, reasoning effort
    SUBQ_CHAT_EFFORT, output capped at SUBQ_CHAT_MAX_TOKENS. Paid: sent only under --spend-cap-usd and --spend-ledger;
    the API reports no cost, so each request is settled at its worst case and the run's cost is computed from its
    usage afterwards. Empty and broken replies as ask_openrouter_chat's."""
    key = os.environ.get("SUBQ_API_KEY", "").strip()
    if not key:
        raise ValueError("--provider subq-chat requires SUBQ_API_KEY")
    if SPEND_GUARD is None:
        raise ValueError("--provider subq-chat is paid: it sends only under --spend-cap-usd and --spend-ledger")
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompts.confidence_system},
            {"role": "user", "content": make_prompt(batch, prompts.confidence_instruction, prompts)},
        ],
        "temperature": 1.0,
        "max_tokens": SUBQ_CHAT_MAX_TOKENS,
        "reasoning_effort": SUBQ_CHAT_EFFORT,
        "response_format": {
            "type": "json_schema", "json_schema": {"name": "answers", "schema": confidence_schema(batch), "strict": True}
        },
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
    result, first = post_chat(SUBQ_CHAT_URL, payload, headers, timeout, verbose_log, "SubQ", retry_empty, SPEND_GUARD)
    return read_chat_reply(result, first, batch, False, "SubQ chat response")


class NoRedirect(HTTPRedirectHandler):
    """Refuse redirects so the bearer token is sent only to the configured endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


JEV_OPENER = build_opener(NoRedirect)


def jev_api_key(provider: str) -> str | None:
    """The System One provider's API key from its environment variables, else from its key file, or None without one."""
    service = SYSTEM_ONE[provider]
    for name in service.key_vars:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    if service.key_file is not None and service.key_file.expanduser().is_file():
        value = service.key_file.expanduser().read_text(encoding="utf-8").strip()
        if value:
            return value
    if service.key_required:
        where = " or ".join(service.key_vars) + (f", or the file {service.key_file}" if service.key_file is not None else "")
        raise ValueError(f"--provider {provider} requires an API key in {where}")
    return None


def jev_retry_delay(headers: Any, attempt: int) -> float:
    """Back off exponentially, never sooner than the server's retry headers ask."""
    delay = min(2.0**attempt, 30.0)
    for name, scale in (("retry-after-ms", 0.001), ("retry-after", 1.0)):
        value = headers.get(name) if headers is not None else None
        if value:
            try:
                return max(delay, float(value) * scale)
            except ValueError:
                pass
    return delay


def post_json(
    endpoint: str,
    payload: dict[str, Any],
    headers: dict[str, str] | Callable[[], dict[str, str]],
    timeout: float,
    verbose_log: TextIO | None,
    service: str,
    guard: SpendGuard | None = None,
) -> tuple[Any, Any]:
    """POST JSON without following redirects; retry 408, 429, 5xx and transport failures. `headers` may be a function,
    called for each attempt, so that a retry carries a freshly fetched token. With a spending `guard`, each attempt
    first reserves its worst case (SpendCapReached, nothing sent, when it does not fit) and settles on its outcome."""
    raw_request = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    write_verbose(verbose_log, f"RAW REQUEST POST {endpoint}", raw_request)
    body = raw_request.encode()
    attempt = 0
    while True:
        request_headers = headers() if callable(headers) else headers
        request = Request(endpoint, data=body, headers=request_headers, method="POST")
        ticket = guard.reserve(len(body), int(payload.get("max_tokens") or 0)) if guard is not None else None
        try:
            with JEV_OPENER.open(request, timeout=timeout) as response:
                raw_response = response.read().decode("utf-8", errors="replace")
                response_headers = response.headers
                write_verbose(verbose_log, f"RAW RESPONSE HTTP {response.status}", raw_response)
            break
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if ticket is not None:
                # Nace.AI bills only successful requests (console.nace.ai/docs/drex/reference/pricing: errors are not
                # billed); its rate-limit refusal settles at nothing, not at the request's worst case (Ümit #30563 run:
                # 2,659 refusals had taken $0.27 of a $0.50 cap that real billing had $0.23 of).
                unbilled = exc.code == 429 and service == "Nace.AI" and "rate_limit_error" in detail
                guard.settle(ticket, {"usage": {"cost": 0}} if unbilled else None)
            write_verbose(verbose_log, f"RAW RESPONSE HTTP {exc.code}", detail)
            if exc.code == 429 and FREE_DAILY_LIMIT in detail:
                raise FreeDailyLimitReached(f"{service}: the free-model daily limit is used up: {detail}") from exc
            if exc.code == 429 and STOP_ON_429:
                raise SubscriptionLimitReached(f"{service}: usage limit (HTTP 429), stopping: {detail[:300]}") from exc
            if exc.code not in JEV_RETRY_STATUSES or attempt == JEV_MAX_RETRIES:
                raise RuntimeError(f"{service} returned HTTP {exc.code}: {detail}") from exc
            failure, delay = f"HTTP {exc.code}", jev_retry_delay(exc.headers, attempt)
        except OSError as exc:
            if ticket is not None:
                guard.settle(ticket, None)
            write_verbose(verbose_log, "TRANSPORT ERROR", str(exc))
            if attempt == JEV_MAX_RETRIES:
                raise RuntimeError(f"could not reach {service} at {endpoint}: {exc}") from exc
            failure, delay = str(exc), jev_retry_delay(None, attempt)
        attempt += 1
        print(
            f"warning: {service} request failed ({failure}); "
            f"retry {attempt}/{JEV_MAX_RETRIES} in {delay:.1f}s",
            file=sys.stderr,
        )
        time.sleep(delay)
    try:
        parsed = json.loads(raw_response)
    except json.JSONDecodeError as exc:
        if ticket is not None:
            guard.settle(ticket, None)
        raise RuntimeError(f"{service} returned invalid JSON: {exc}") from exc
    if ticket is not None:
        guard.settle(ticket, parsed)
    return parsed, response_headers


def system_one_answer(response: Any) -> dict[str, Any]:
    """The benchmark question's answer in a System One response, in System One's shape: `choice`,
    `confidence` and `probabilities` keyed by option, or {} when there is none. OpenAI's Decisions API
    lists its answers by name and gives each option's probability as {value, probability}; its answer
    comes back in the same shape, and a refusal (type "refusal") keeps its type and has no choice."""
    answers = response.get("answers") if isinstance(response, dict) else None
    if isinstance(answers, dict):
        answer = answers.get("answer")
        return answer if isinstance(answer, dict) else {}
    if not isinstance(answers, list):
        return {}
    answer = next((item for item in answers if isinstance(item, dict) and item.get("name") == "answer"), {})
    probabilities = answer.get("probabilities")
    if isinstance(probabilities, list):
        answer = {
            **answer,
            "probabilities": {
                str(item["value"]): float(item["probability"])
                for item in probabilities
                if isinstance(item, dict) and "value" in item and isinstance(item.get("probability"), (int, float))
            },
        }
    return answer


def reported_decimals(value: float) -> int:
    """Decimal places of a number as JSON reports it, its shortest round-trip form: 0.0024 has 4, 3e-05 has 5."""
    return max(0, -decimal.Decimal(repr(float(value))).as_tuple().exponent)


# Models whose output reports each option's probability rounded to a fixed number of decimal places, so that the
# probabilities sum to 1 only within that rounding: Nace.AI's Drex 2.0 API reports 4 (smoke run 333; Ümit's decision, 31
# October 2026), Base Labs' elephant-1 and mammoth-1 report 6, rounded by their model card's loader (qev's answers.py;
# smoke runs 356 and 359; the user's decision, 1 November 2026), and meraGPT's decider-1 API and Clef's own model code
# (Clef and Clef-flash) report 4 (meraGPT's English smoke run 561, Clef's 538; Ümit's decision through Zeki, bus #1152,
# 5 November 2026). The self-hosted Strands, Laya and Laya multilingual servers report 4 and OneJev's 6, as their published
# Turkish runs (141, 51, 46, 264) show (the project lead's decision through Zeki, bus #1330, 5 November 2026, the rule of
# #1152). Their smoke acceptance allows the sum to miss 1 by half a unit in that place per option; every other run must
# sum to 1 to 7 decimal places.
ROUNDED_PROBABILITIES: dict[tuple[str, str], int] = {
    ("nace", "drex-v2.0"): 4, ("baselabs", "baselabs/elephant-1"): 6, ("baselabs", "baselabs/mammoth-1"): 6,
    ("meragpt", "decider-1"): 4, ("clef", "clef"): 4, ("clef", "clef-flash"): 4,
    # Drex 2.0 on our own GPU (Ümit #11301 item 6): the same weights and code/kev/api.py (line 140, round(float(x), 4) at
    # nace-ai/drex-v2.0 @e6466744) behind the maker's serve.py, asked through the drex-max client (logic #11409).
    ("drex-max", "drex-v2.0"): 4,
    # Clef-Omni's release code (Cloudflare/clef-omni @ f32dfc06, joint_schema_model.py lines 673-674) rounds each
    # option's probability to 4 places with the same lines as Clef's, so the Clef rule of #1152 applies (Ümit #3514).
    ("clef", "clef-omni"): 4,
    ("strands", "strands-decider-2b"): 4, ("laya", "laya"): 4, ("laya", "laya-multilingual"): 4,
    ("onejev", "OmniJev/OneJev-27B"): 6,
    # The rule of #1152 for the new Decision Index models' servers that round (Ümit #4057), each by its own code: Flide's
    # answers (flide 0.1.11, flide/api/answers.py _round, 6 places) for OneJev1.6-0.8B; turion_jev's Predictor.decide
    # (code/turion_jev/predictor.py lines 362 and 369 at 866c0fc, 6); sieve.api.standard_answers, which sieve.load.decide
    # applies to every answer sieve-serve returns (Sieve at 1e64657, sieve/api.py, 4); decider.systemone.format_answer,
    # which CernoEngine's answers come from (the decider vendored at f02a632, third_party/decider/decider/systemone.py, 4).
    ("onejev", "OmniJev/OneJev1.6-0.8B"): 6, ("turion-jev", "turion-ai/turion-jev-31b"): 6,
    ("sieve", "sthanika-ai/Sieve-31B-v3"): 4, ("cerno", "apertixai/cerno-9b-v1.2"): 4,
    # The same servers on an RTX PRO 6000 (Ümit #11585): the same rounding.
    ("sieve", "sthanika-ai/Sieve-31B-v3-rtx"): 4, ("turion-jev", "turion-ai/turion-jev-31b-rtx"): 6,
    # joey-1 (Ümit #4578) through the loader of elephant-1 and mammoth-1, whose answers round to 6 places (qev/answers.py
    # _round at OneJev 81ce62f with the checkpoint's serve.patch, which joey-1 ships unchanged).
    ("baselabs", "baselabs/joey-1"): 6,
    # bison-1 (Ümit #18345) through the same Base Labs loader as elephant-1 and mammoth-1, which rounds each option's
    # probability to 6 places (Reading's English smoke run 1643: every value at most 6 places, |sum - 1| at most 1e-06).
    ("baselabs", "baselabs/bison-1"): 6,
    # vera-medium-omni through its card's vera-serve (vera-s1 0.1.8, vera/schema.py line 110: each option's probability
    # rounded to 4 places; logic #8686), the rule of #1152 (Ümit #4057).
    ("di-serve", "vera-medium-omni"): 4,
}
# Models whose output reports each option's probability as a 32-bit float, so that the probabilities sum to 1 only
# within 32-bit rounding: SubQ Snap 1.1 (smoke run 345, 1 November 2026; every value an exact 32-bit float; the user's
# decision, 1 November 2026) and SubQ Snap Preview (English smoke run 562; Ümit's decision through Zeki, bus #1152, 5
# November 2026), and the self-hosted GLiNER2.5 Multi (decide and base) and Metask servers, as their published Turkish runs
# (135, 122, 126) show (the project lead's decision through Zeki, bus #1330, 5 November 2026). Their smoke acceptance
# allows the sum to miss 1 by one 32-bit machine epsilon (2^-23) per option when every value is an exact 32-bit float.
# SubQ Snap 1.2 likewise (Reading's smoke run 1405, 18 November 2026: all 20 replies exact 32-bit floats, the sum within
# 0.19 of that allowance; logic #11849 asked for the entry only if a smoke showed it).
FLOAT32_PROBABILITIES: set[tuple[str, str]] = {
    ("subq", "subq-snap-1.1"), ("subq", "subq-snap-1.2"), ("subq", "subq-snap-preview"), ("gliner", "gliner2.5-multi-decide"),
    ("gliner", "gliner2.5-multi-v1"), ("metask", "metask-jev-4b-policy-mix"),
}


def is_float32(value: float) -> bool:
    """Whether a number is exactly a 32-bit float, as an API that computes in 32 bits reports it."""
    return struct.unpack("f", struct.pack("f", value))[0] == value


def probability_problems(probabilities: Any, labels: list[str], rounded_to: int | None = None,
                         float32: bool = False) -> list[str]:
    """Why a System One answer's option probabilities fail the smoke acceptance of a decision-model run (a probability
    for every option, summing close to 1), or [] when they pass. Every offered option needs a probability, no other key
    may appear, and each value must be a finite number from 0 to 1. The values are read as reported, never normalized.
    Close to 1 is Nace's own test of Drex Max's output (tests/test_drex_max.py in nace-ai/drex-decision-models at e206b27:
    assertAlmostEqual(sum, 1.0)): the sum minus 1 rounds to 0 at 7 decimal places. With `rounded_to` (a model in
    ROUNDED_PROBABILITIES) and every value reported with at most that many decimal places, the sum may instead miss 1 by
    what that rounding explains: half a unit in that place per value, plus a machine epsilon each. With `float32` (a model
    in FLOAT32_PROBABILITIES) and every value an exact 32-bit float, it may miss 1 by one 32-bit epsilon (2^-23) per
    value."""
    if not isinstance(probabilities, dict):
        return ["no probability map"]
    problems = []
    missing = [label for label in labels if label not in probabilities]
    if missing:
        problems.append("no probability for " + ", ".join(missing))
    extra = [str(key) for key in probabilities if key not in labels]
    if extra:
        problems.append("a probability for options not offered: " + ", ".join(extra))
    values = []
    for key, value in probabilities.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            problems.append(f"an invalid probability for {key}: {value!r}")
        else:
            values.append(value)
    if problems:
        return problems
    total = math.fsum(values)
    if rounded_to is not None and all(reported_decimals(value) <= rounded_to for value in values):
        allowance = len(values) * (0.5 * 10.0 ** -rounded_to + sys.float_info.epsilon)
        if abs(total - 1) > allowance:
            problems.append(f"the probabilities sum to {total!r}, not 1 within the rounding of {len(values)} values to "
                            f"{rounded_to} decimal places")
    elif float32 and all(is_float32(float(value)) for value in values):
        if abs(total - 1) > len(values) * 2.0 ** -23:
            problems.append(f"the probabilities sum to {total!r}, not 1 within the 32-bit rounding of {len(values)} values")
    elif round(total - 1, 7) != 0:
        problems.append(f"the probabilities sum to {total!r}, not 1 to 7 decimal places")
    return problems


def answer_problems(provider: str, options_json: str, raw_response: str | None, rounded_to: int | None = None,
                    float32: bool = False) -> list[str]:
    """Why a stored System One answer fails the smoke acceptance: no stored response, no valid choice, or option
    probabilities that fail probability_problems against the options the question was asked with (`rounded_to` and
    `float32` as there). A valid choice alone is not a pass."""
    if provider not in SYSTEM_ONE_PROVIDERS:
        return [f"{provider} is not a System One provider"]
    if not raw_response:
        return ["no stored response"]
    labels = [option["label"] for option in json.loads(options_json)]
    answer = system_one_answer(json.loads(raw_response).get("response"))
    problems = [] if answer.get("choice") in labels else [f"no valid choice ({answer.get('choice')!r})"]
    return problems + probability_problems(answer.get("probabilities"), labels, rounded_to, float32)


def check_probabilities(connection: sqlite3.Connection, run_id: int) -> tuple[list[str], list[str]]:
    """The smoke acceptance of a System One run (--check-probabilities): the run finished with every selected question
    stored, and every stored answer passes answer_problems. Returns summary lines and problem lines; the run passes when
    there are no problem lines. Stored responses are only read: a failure stays in the database as it came."""
    run = connection.execute(
        "SELECT provider, model, status, evaluated_total FROM runs WHERE id=?", (run_id,)
    ).fetchone()
    if run is None:
        return [], [f"no run {run_id}"]
    rows = connection.execute(
        "SELECT question_id, options_json, raw_response FROM answers WHERE run_id=? ORDER BY ordinal", (run_id,)
    ).fetchall()
    problems = []
    if run["status"] != "completed":
        problems.append(f"run {run_id} is {run['status']}, not completed")
    if len(rows) != run["evaluated_total"]:
        problems.append(f"run {run_id} stored {len(rows)} of its {run['evaluated_total']} questions")
    passed, deviations, places = 0, [], []
    rounded_to = ROUNDED_PROBABILITIES.get((run["provider"], run["model"]))
    float32 = (run["provider"], run["model"]) in FLOAT32_PROBABILITIES
    for row in rows:
        found = answer_problems(run["provider"], row["options_json"], row["raw_response"], rounded_to, float32)
        problems += [f"question {row['question_id']}: {problem}" for problem in found]
        passed += not found
        # How far each map of finite numbers is from summing to 1, passing or not, and how many digits it reports.
        answer = system_one_answer(json.loads(row["raw_response"]).get("response")) if row["raw_response"] else {}
        values = list((answer.get("probabilities") or {}).values()) if isinstance(answer.get("probabilities"), dict) else []
        if values and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values):
            deviations.append(abs(math.fsum(values) - 1))
            places += [reported_decimals(value) for value in values if isinstance(value, float)]
    summary = [
        f"run {run_id}: {run['provider']} {run['model']}, {run['status']}, {len(rows)} of {run['evaluated_total']} "
        f"questions stored; {passed} answers pass",
    ]
    if deviations:
        summary.append(
            f"largest |sum - 1| over the {len(deviations)} maps of finite numbers: {max(deviations):.3g}; values reported "
            f"with up to {max(places, default=0)} decimal places"
        )
    if rounded_to is not None:
        summary.append(f"sums checked within the rounding of each value to {rounded_to} decimal places "
                       "(ROUNDED_PROBABILITIES)")
    if float32:
        summary.append("sums checked within 32-bit rounding when every value is an exact 32-bit float (FLOAT32_PROBABILITIES)")
    return summary, problems



def add_images(service: SystemOneService, payload: dict[str, Any], headers: dict[str, str], images: tuple[Path, ...]) -> None:
    """Put PNG or JPEG files into a System One request in the service's own format (SystemOneService.images), in the
    order given, after the text of the state (or input); with no text, the images are the whole state."""
    contents = [path.read_bytes() for path in images]
    formats = []
    for path in images:
        suffix = path.suffix.lower()
        if suffix not in (".png", ".jpg", ".jpeg"):
            raise ValueError(f"{path}: images must be PNG or JPEG files")
        formats.append("png" if suffix == ".png" else "jpg")
    encoded = [base64.b64encode(content).decode("ascii") for content in contents]
    urls = [f"data:image/{'png' if fmt == 'png' else 'jpeg'};base64,{data}" for fmt, data in zip(formats, encoded)]
    if service.images == "data-urls":
        payload["images"] = urls
    elif service.images == "media-type":
        payload["images"] = [{"mediaType": f"image/{'png' if fmt == 'png' else 'jpeg'}", "base64": data}
                             for fmt, data in zip(formats, encoded)]
    elif service.images == "input-image":
        text = payload["input"]
        payload["input"] = [{
            "role": "user",
            "content": ([{"type": "input_text", "text": text}] if text else [])
            + [{"type": "input_image", "image_url": url} for url in urls],
        }]
    elif service.images in ("state-parts", "chat-parts"):
        text = payload["state"]
        parts = ([{"type": "text", "text": text}] if text else []) + [
            {"type": "image_url", "image_url": {"url": url}} for url in urls
        ]
        payload["state"] = parts if service.images == "state-parts" else [{"role": "user", "content": parts}]
    elif service.images == "string-parts":
        text = payload["state"]
        payload["state"] = ([text] if text else []) + [{"type": "image_url", "image_url": {"url": url}} for url in urls]
    elif service.images == "content-blocks":
        text = payload["input"]
        payload["input"] = ([{"type": "text", "text": text}] if text else []) + [
            {"type": "image", "data": data, "mime_type": f"image/{'png' if fmt == 'png' else 'jpeg'}"}
            for fmt, data in zip(formats, encoded)
        ]
    elif service.images in ("assets", "media"):
        if service.images == "assets":
            # References that cannot occur in the text by accident: each file's SHA-256.
            references = [f"image-{hashlib.sha256(content).hexdigest()[:16]}" for content in contents]
            payload["assets"] = {
                reference: {"type": "image", "format": fmt, "data_base64": data}
                for reference, fmt, data in zip(references, formats, encoded)
            }
            headers["TypeSafe-Danger-Zone-Images"] = "true"
        else:
            references = [f"<image:{number}>" for number in range(1, len(images) + 1)]
            payload["media"] = [{"type": "image", "data": url} for url in urls]
        payload["state"] = "\n\n".join(([payload["state"]] if payload["state"] else []) + references)
    else:
        raise ValueError(f"{service.name} takes no images")


class ModelSwitched(RuntimeError):
    """A System One reply reports a different model than the one asked for: Nace.AI answered requests for drex-max-v1.2
    with drex-max-v2 from 19 December 2026 (Jack #35969). Such a reply is not the requested model's answer, so it is
    never stored as one; the run stops and the model stays pending."""


def same_model(requested: str, reported: str) -> bool:
    """Whether a reply's reported model is the requested one: the same name, the name a deployment path ends in
    (Sciforium reports Sciforium/Solon-1.0 for /deployments/serverless/Sciforium/Solon-1.0), or the requested name with
    a dated snapshot suffix (OpenRouter reports google/gemini-decision-2-20261215 for google/gemini-decision-2)."""
    return (reported == requested or requested.endswith("/" + reported)
            or re.fullmatch(re.escape(requested) + r"-\d{8}", reported) is not None)


def ask_jev(
    service: SystemOneService,
    base_url: str,
    api_key: str | None,
    model: str,
    question: Question,
    timeout: float,
    verbose_log: TextIO | None,
    images: tuple[Path, ...] = (),
    instructions: str = JEV_INSTRUCTIONS,
    mode: str | None = None,
    *,
    guard: SpendGuard | None = None,
) -> tuple[str | None, str]:
    """Ask one System One `choice` question; requests carry no key when `api_key` is None. `images` go with the
    question's text (see add_images); without them the request is text only. `mode` is the request's `mode` field
    (Perplexity's "web_grounding"); without it the request has none. Under a spending cap (`guard`) each request is
    reserved before it is sent and settled after (post_json); a capped request is text only, with unbilled output."""
    if guard is not None and (images or guard.price.output):
        raise ValueError("a capped decision request must be text only, with unbilled output")
    labels = [option.label for option in question.options]
    # Open-Jev and Laya serve one checkpoint and take no model field, so their model argument is only
    # the report label.
    payload: dict[str, Any] = {"model": model} if service.model_field else {}
    if mode is not None:
        payload["mode"] = mode
    if service.openai_format:
        payload.update(
            input=question.prompt,
            questions=[
                {
                    "type": "choice",
                    "name": "answer",
                    "instructions": instructions,
                    "choices": [{"value": option.label, "description": option.text} for option in question.options],
                }
            ],
        )
    else:
        payload.update(
            {service.state_field: question.prompt},
            questions={
                "answer": {
                    "type": "choice",
                    "instructions": instructions,
                    "criteria": {option.label: option.text for option in question.options},
                }
            },
        )
    headers = {"Content-Type": "application/json"}
    if api_key is not None:
        if service.key_header:
            headers[service.key_header] = api_key
        else:
            headers["Authorization"] = f"Bearer {api_key}"
    if images:
        add_images(service, payload, headers, images)
    result, response_headers = post_json(
        base_url.rstrip("/") + service.path, payload, headers, timeout, verbose_log, service.name, guard
    )
    if service.request_id_header:
        request_id = response_headers.get(service.request_id_header)
    else:
        request_id = result.get(service.request_id_field) if service.request_id_field and isinstance(result, dict) else None
    stored_response = json.dumps(
        {"request_id": request_id, "response": result},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    reported = result.get("model") if isinstance(result, dict) else None
    if service.model_field and isinstance(reported, str) and not same_model(model, reported):
        raise ModelSwitched(f"{service.name} answered a request for {model} with {reported}")
    answer = system_one_answer(result)
    if answer.get("type") == "refusal":
        print(f"warning: {service.name} refused question {question.question_id}", file=sys.stderr)
        return None, stored_response
    prediction = answer.get("choice")
    if prediction is None:
        print(f"warning: invalid {service.name} response: {result!r}", file=sys.stderr)
        return None, stored_response
    if prediction not in labels:
        print(f"warning: {service.name} choice {prediction!r} is not in {labels}", file=sys.stderr)
        return None, stored_response
    return prediction, stored_response


def vllm_yes_no_ids(base_url: str, model: str, timeout: float) -> tuple[int, int]:
    """Token IDs of "Yes" and "No"; each must be a single token."""
    ids = []
    for word in ("Yes", "No"):
        tokenized, _ = post_json(
            f"{base_url.rstrip('/')}/tokenize",
            {"model": model, "prompt": word, "add_special_tokens": False},
            {"Content-Type": "application/json"},
            timeout,
            None,
            "vLLM",
        )
        tokens = tokenized.get("tokens") or []
        if len(tokens) != 1:
            raise ValueError(f"{word!r} is not a single token for {model}")
        ids.append(int(tokens[0]))
    return ids[0], ids[1]


def ask_vllm_yes_no(
    base_url: str,
    model: str,
    question: Question,
    timeout: float,
    verbose_log: TextIO | None,
    yes_no_ids: tuple[int, int],
    instructions: str = JEV_INSTRUCTIONS,
) -> tuple[str | None, str]:
    """Score each option with Open-Jev's yes/no prompt: log P(Yes) - log P(No) at the answer."""
    base = base_url.rstrip("/")
    headers = {"Content-Type": "application/json"}
    prompts = []
    for option in question.options:
        content = YES_NO_PROMPT.format(
            state=question.prompt, question=instructions, label=option.label, text=option.text
        )
        tokenized, _ = post_json(
            f"{base}/tokenize",
            {
                "model": model,
                "messages": [{"role": "user", "content": content}],
                "add_generation_prompt": True,
                "chat_template_kwargs": {"enable_thinking": False},
            },
            headers,
            timeout,
            verbose_log,
            "vLLM",
        )
        prompts.append(tokenized["tokens"])
    yes, no = yes_no_ids
    completion, _ = post_json(
        f"{base}/v1/completions",
        {
            "model": model,
            "prompt": prompts,
            "max_tokens": 1,
            "temperature": 0,
            "logprobs": 1,
            "logprob_token_ids": [yes, no],
            "return_tokens_as_token_ids": True,
        },
        headers,
        timeout,
        verbose_log,
        "vLLM",
    )
    usage = completion.get("usage") or {}
    record: dict[str, Any] = {
        "method": "yes-no",
        "usage": {
            "input_tokens": int(usage.get("prompt_tokens") or 0),
            "output_tokens": int(usage.get("completion_tokens") or 0),
        },
        "response": completion,
    }
    try:
        scores = {}
        for choice in completion["choices"]:
            top = choice["logprobs"]["top_logprobs"][0]
            scores[question.options[choice["index"]].label] = top[f"token_id:{yes}"] - top[f"token_id:{no}"]
        if len(scores) != len(question.options):
            raise KeyError("missing option scores")
    except (KeyError, TypeError, IndexError):
        print(f"warning: invalid vLLM yes/no response: {completion!r}", file=sys.stderr)
        return None, json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    highest = max(scores.values())
    weights = {label: math.exp(score - highest) for label, score in scores.items()}
    total = sum(weights.values())
    probabilities = {label: weight / total for label, weight in weights.items()}
    prediction = max(probabilities, key=probabilities.__getitem__)
    # Open-Jev's choice confidence: the top probability rescaled so uniform is 0 and certain is 1.
    uniform = 1 / len(probabilities)
    confidence = 1.0 if len(probabilities) == 1 else (probabilities[prediction] - uniform) / (1 - uniform)
    record.update(scores=scores, probabilities=probabilities, confidence=confidence)
    return prediction, json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def ask_vllm_verbal(
    base_url: str,
    model: str,
    question: Question,
    timeout: float,
    seed: int,
    verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
) -> tuple[str | None, str]:
    """Ask for the answer letter and a 0-1 confidence together in one JSON reply."""
    labels = [option.label for option in question.options]
    payload = verbal_payload(model, question, seed, prompts)
    payload.update(temperature=0, max_tokens=64)
    result, _ = post_json(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        payload,
        {"Content-Type": "application/json"},
        timeout,
        verbose_log,
        "vLLM",
    )
    usage = result.get("usage") or {}
    record: dict[str, Any] = {
        "method": "verbal",
        "usage": {
            "input_tokens": int(usage.get("prompt_tokens") or 0),
            "output_tokens": int(usage.get("completion_tokens") or 0),
        },
        "response": result,
    }
    try:
        content = json.loads(result["choices"][0]["message"]["content"])
        prediction, confidence = content["answer"], content["confidence"]
    except (KeyError, TypeError, IndexError, json.JSONDecodeError):
        print(f"warning: invalid vLLM response: {result!r}", file=sys.stderr)
        return None, json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    if isinstance(confidence, (int, float)) and 0 <= confidence <= 1:
        record["confidence"] = float(confidence)
    else:
        print(f"warning: vLLM confidence {confidence!r} is not between 0 and 1", file=sys.stderr)
    if prediction not in labels:
        print(f"warning: vLLM answer {prediction!r} is not in {labels}", file=sys.stderr)
        prediction = None
    record["answer"] = prediction
    return prediction, json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def verbal_payload(model: str, question: Question, seed: int, prompts: ChatPrompts = TURKISH_CHAT) -> dict[str, Any]:
    """The vllm-verbal request without sampling settings: the question, and a JSON reply with one of its
    letters and a 0-1 confidence."""
    schema = {
        "type": "object",
        "properties": {
            "answer": {"type": "string", "enum": [option.label for option in question.options]},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["answer", "confidence"],
        "additionalProperties": False,
    }
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": prompts.verbal_system},
            {
                "role": "user",
                "content": f"{prompts.verbal_instruction}\n\n"
                           f"{prompts.question_header.format(index=1, page=question.source_page, image='')}\n{question.prompt}",
            },
        ],
        "seed": seed,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "answer_with_confidence", "schema": schema, "strict": True},
        },
        "chat_template_kwargs": {"enable_thinking": False},
    }


def plain_params_text(params: dict[str, Any]) -> str:
    """A vllm-plain run's --request-params as its identity, row, record and export hold them: sorted compact JSON."""
    return json.dumps(params, sort_keys=True, separators=(",", ":"))


def plain_thinking(params: dict[str, Any]) -> str:
    """A vllm-plain run's reasoning setting, as its request settings state it: "on" or "off" when chat_template_kwargs
    sets enable_thinking (or thinking, which DeepSeek's template reads), else "default" (the chat template's own)."""
    kwargs = params.get("chat_template_kwargs")
    for key in ("enable_thinking", "thinking"):
        if isinstance(kwargs, dict) and isinstance(kwargs.get(key), bool):
            return "on" if kwargs[key] else "off"
    return "default"


def plain_prompt(question: Question, english: bool, dont_know: bool) -> str:
    """The user message of a vllm-plain request (PLAIN_PROMPTS): the instruction with the question's own letters, a blank
    line, and the question as the other runs in its language show it."""
    prompts = PLAIN_PROMPTS[plain_variant(english, dont_know)]
    labels = [option.label for option in question.options]
    letters = labels[0] if len(labels) == 1 else f"{', '.join(labels[:-1])} {prompts['last_letter_word']} {labels[-1]}"
    instruction = prompts["plain_instruction"].format(letters=letters)
    return prompts["plain_user_message"].format(instruction=instruction, question=question.prompt)


def plain_line_letters(result: Any) -> list[str]:
    """The letters every answer marker names in a chat completions response's first choice's message.content, upper-cased
    and in the order they appear: ANSWER or CEVAP lines (PLAIN_ANSWER) and \\boxed{X} (BOXED_ANSWER). Reasoning the
    response carries apart from the content is never searched."""
    try:
        content = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return []
    if not isinstance(content, str):
        return []
    found = [(match.start(), match.group(1).upper()) for pattern in (PLAIN_ANSWER, BOXED_ANSWER)
             for match in pattern.finditer(content)]
    return [letter for _, letter in sorted(found)]


def plain_answer(result: Any, labels: list[str]) -> str | None:
    """A vllm-plain reply's answer: the letter of its last valid answer marker, one naming one of `labels`, the question's
    options (Ümit #27921, Zeki's Method #27922: a model may correct itself); with no valid marker, an option letter
    standing alone on the content's last non-empty line (BARE_LETTER_LINE, Ümit #29427); None when the reply was cut off
    at the output limit (finish_reason "length"), even with a marker, and otherwise. Until 9 December 2026 the last
    ANSWER or CEVAP line decided and \\boxed{X} was not read; until 12 December 2026 a bare last-line letter was not read."""
    if finish_reason(result) == CUT_FINISH_REASON:
        return None
    valid = [letter for letter in plain_line_letters(result) if letter in labels]
    if valid:
        return valid[-1]
    try:
        content = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    lines = [line for line in content.splitlines() if line.strip()] if isinstance(content, str) else []
    bare = BARE_LETTER_LINE.match(lines[-1]) if lines else None
    return bare.group(1) if bare and bare.group(1) in labels else None


def ask_vllm_plain(
    base_url: str,
    model: str,
    question: Question,
    timeout: float,
    request_params: dict[str, Any],
    english: bool,
    dont_know: bool,
    verbose_log: TextIO | None,
    retry_empty: bool = True,
) -> tuple[str | None, str]:
    """One question as a plain user message (plain_prompt) through the chat API vLLM and llama.cpp serve, with
    `request_params` (--request-params) and nothing else: no system prompt, answer schema, seed, temperature, output
    limit or log probabilities of the runner's own. The answer is read by plain_answer; no letter probabilities. An EMPTY
    reply is asked once more (post_chat), the first kept under "empty_first_reply". Stored like the vllm-stated
    provider's response: the response as it came and the answer under "answers", keyed by question ID."""
    payload = {"model": model, "messages": [{"role": "user", "content": plain_prompt(question, english, dont_know)}],
               **request_params}
    result, first = post_chat(
        f"{base_url.rstrip('/')}/v1/chat/completions", payload, {"Content-Type": "application/json"}, timeout, verbose_log,
        "vLLM", retry_empty,
    )
    prediction = plain_answer(result, [option.label for option in question.options])
    if prediction is None:
        print(f"warning: no valid answer line in the reply to question {question.question_id} "
              f"(finish_reason {finish_reason(result)!r})", file=sys.stderr)
    record: dict[str, Any] = {"response": result, "answers": {str(question.question_id): {"answer": prediction}}}
    if first is not None:
        record["empty_first_reply"] = first
    return prediction, json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def ask_vllm_vote(
    base_url: str,
    model: str,
    question: Question,
    timeout: float,
    seed: int,
    verbose_log: TextIO | None,
    prompts: ChatPrompts = TURKISH_CHAT,
) -> tuple[str | None, str]:
    """The vllm-verbal request sampled VOTE_SAMPLES times with VOTE_SAMPLING. The answer is the most
    frequent letter (a tie goes to the letter sampled first), stored with every sample and the votes."""
    labels = [option.label for option in question.options]
    payload = verbal_payload(model, question, seed, prompts)
    payload.update(VOTE_SAMPLING, n=VOTE_SAMPLES, max_tokens=64)
    result, _ = post_json(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        payload,
        {"Content-Type": "application/json"},
        timeout,
        verbose_log,
        "vLLM",
    )
    usage = result.get("usage") or {}
    samples: list[dict[str, Any]] = []
    for choice in result.get("choices") or []:
        try:
            content = json.loads(choice["message"]["content"])
        except (KeyError, TypeError, json.JSONDecodeError):
            samples.append({"answer": None, "confidence": None})
            continue
        answer = content.get("answer") if content.get("answer") in labels else None
        confidence = content.get("confidence")
        samples.append({"answer": answer, "confidence": confidence if isinstance(confidence, (int, float)) else None})
    votes: dict[str, int] = {}
    for sample in samples:
        if sample["answer"] is not None:
            votes[sample["answer"]] = votes.get(sample["answer"], 0) + 1
    # max keeps the first of equal counts, and the dict keeps the order letters were first sampled.
    prediction = max(votes, key=votes.__getitem__) if votes else None
    if prediction is None:
        print(f"warning: no valid vLLM sample: {result!r}", file=sys.stderr)
    record = {
        "method": "vote",
        "usage": {
            "input_tokens": int(usage.get("prompt_tokens") or 0),
            "output_tokens": int(usage.get("completion_tokens") or 0),
        },
        "samples": samples,
        "votes": votes,
        "answer": prediction,
    }
    return prediction, json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def shown_options(question: Question) -> list[dict[str, str]]:
    """The options as shown to the model. With --shuffle-options each also gets its original letter; with
    --replace-key-text the key's option names the option whose text it shows ("copied_from")."""
    options = [{"label": option.label, "text": option.text} for option in question.options]
    for option, original in zip(options, question.original_labels):
        option["original"] = original
    for option in options:
        if question.twin is not None and option["label"] == question.answer:
            option["copied_from"] = question.twin
    return options


def store_answers(
    connection: sqlite3.Connection,
    run_id: int,
    batch: list[tuple[int, Question]],
    predictions: list[str | None],
    raw_response: str,
    elapsed: float,
    request_seconds: float,
    retry: bool = False,
    bank: str | None = None,
) -> None:
    """Store each answer under the question bank's letters, with the options as shown to the model.
    elapsed is the batch's share of the run's request time; request_seconds its own request's duration. A retry
    (--retry-cut) replaces answers already counted, so it adds its time to the run but no questions.
    With `bank` (--bank) nothing is stored unless the run is bound to that nonempty set name (BankMismatch)."""
    if bank is not None:
        bound = connection.execute("SELECT bank FROM runs WHERE id=?", (run_id,)).fetchone()
        if not bank or bound is None or bound["bank"] != bank:
            raise BankMismatch(f"run {run_id} is bound to {None if bound is None else bound['bank']!r}, not {bank!r}: "
                               "answers not stored")
    now = utc_now()
    records = [
        (
            run_id,
            ordinal,
            question.question_id,
            question.source_page,
            question.category,
            question.prompt,
            json.dumps(shown_options(question), ensure_ascii=False),
            question.status,
            question.original_label(question.answer),
            question.original_label(prediction),
            int(prediction == question.answer),
            raw_response,
            now,
            request_seconds,
        )
        for (ordinal, question), prediction in zip(batch, predictions)
    ]
    with connection:
        connection.executemany(
            """
            INSERT OR REPLACE INTO answers (
                run_id,ordinal,question_id,source_page,category,question,options_json,status,
                expected_answer,predicted_answer,correct,raw_response,answered_at,request_seconds
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            records,
        )
        count = 0 if retry else len(records)
        duration = max(elapsed, 1e-9)
        connection.execute(
            """
            UPDATE runs SET timed_questions=timed_questions+?,timed_seconds=timed_seconds+?,
                questions_per_minute=((timed_questions+?)*60.0)/(timed_seconds+?),updated_at=?
            WHERE id=?
            """,
            (count, duration, count, duration, now, run_id),
        )


# The finish reasons with which Antigravity ends a reply at its output limit (CONTINUATION when the request asked for
# more than Antigravity gives, MAX_TOKENS otherwise).
CUT_FINISH_REASONS = ("CONTINUATION", "MAX_TOKENS")


def cut_requests(connection: sqlite3.Connection, run_id: int) -> list[tuple[list[int], dict[str, Any], float | None]]:
    """The requests of an Antigravity run whose reply Antigravity cut at its output limit before a complete answer, and
    that are not themselves retries: each one's ordinals in order, its stored record and its request time."""
    requests: dict[str, list[sqlite3.Row]] = {}
    for row in connection.execute(
        "SELECT ordinal,raw_response,request_seconds FROM answers WHERE run_id=? ORDER BY ordinal", (run_id,)
    ):
        requests.setdefault(row["raw_response"], []).append(row)
    cut = []
    for raw_response, rows in requests.items():
        record = json.loads(raw_response)
        candidates = (record.get("response") or {}).get("candidates") or []
        finish = candidates[0].get("finishReason") if candidates else None
        answered = any((answer or {}).get("answer") is not None for answer in (record.get("answers") or {}).values())
        if "retry" not in record and finish in CUT_FINISH_REASONS and not answered:
            cut.append(([int(row["ordinal"]) for row in rows], record, rows[0]["request_seconds"]))
    return cut


def retry_cut_requests(
    selection: Selection,
    connection: sqlite3.Connection,
    identity: RunIdentity,
    args: argparse.Namespace,
    thinking: bool | str,
    verbose_log: TextIO | None,
) -> None:
    """--retry-cut: ask once more, with the same questions in the same order and the same settings, each request of a
    finished Antigravity run whose reply Antigravity cut at its output limit before a complete answer (cut_requests).
    Whatever comes back replaces the cut reply, which the new record keeps under "retry" (with its usage, so the run's
    tokens and cost count both attempts, and its request time); a reply cut again leaves its questions unanswered. A
    stored retry is never asked again."""
    cut = [
        ([(ordinal, selection.questions[ordinal]) for ordinal in ordinals], record, seconds)
        for ordinals, record, seconds in cut_requests(connection, identity.run_id)
    ]
    print(f"Retrying {len(cut)} cut request(s) once ({sum(len(batch) for batch, _, _ in cut)} questions)", flush=True)
    if not cut:
        return
    harness = harness_commit()

    def request(item: tuple[list[tuple[int, Question]], dict[str, Any], float | None]) -> tuple[Any, list[str | None], str, float, float]:
        started = time.monotonic()
        predictions, raw_response = ask_batch(args, [question for _, question in item[0]], thinking, verbose_log)
        return item, predictions, raw_response, started, time.monotonic()

    covered_until = 0.0
    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        results = [future.result() for future in [executor.submit(request, item) for item in cut]]
    for (batch, first, first_seconds), predictions, raw_response, started, finished in sorted(results, key=lambda item: item[4]):
        record = json.loads(raw_response)
        record["retry"] = {"harness_commit": harness, "first_attempt": first, "first_request_seconds": first_seconds}
        elapsed = max(finished - max(started, covered_until), 0.0)
        covered_until = max(covered_until, finished)
        store_answers(
            connection, identity.run_id, batch, predictions,
            json.dumps(record, ensure_ascii=False, separators=(",", ":")), elapsed, finished - started, retry=True,
            bank=args.bank,
        )
        answered = sum(prediction is not None for prediction in predictions)
        print(f"  ordinals {batch[0][0]}-{batch[-1][0]}: {answered} of {len(batch)} answered on the retry", flush=True)


# The providers whose chat replies follow the rule on empty and broken replies (project lead, bus #3215): their paths
# ask an EMPTY reply once more and read a BROKEN reply's clearly readable letters, and --rescue applies the rule to
# their finished runs. vllm-plain's reader reads every reply whole (reads_whole), so only its empty replies are re-asked.
RESCUE_PROVIDERS = ("openrouter-chat", "agbench", "copilot", "subq-chat", "vllm", "vllm-stated", "vllm-plain")
# Why an answer is still invalid, as --rescue and the report count it; "error reply": an error stored in place of the
# model's reply (reply_error), which --rescue asks again.
INVALID_KINDS = ("empty after retry", "empty, not retried", "cut off", "unreadable", "letter not allowed", "error reply")
# How a stored answer read by the rule is marked in its record's answers: a letter read from a broken reply
# (read_broken), and an allowed letter whose entry the answer layout's strict reader rejected only for its confidence
# (read_unconfident).
READ_MARKERS = ("read_from_broken_reply", "read_without_confidence")


def openrouter_pin(endpoint: str) -> dict[str, Any]:
    """The request settings an openrouter-chat run's endpoint records after "#provider=" (main writes them), as
    ask_batch's openrouter_* settings. A ValueError for an endpoint of another form or with a setting it does not know."""
    base, _, fragment = endpoint.partition("#")
    if base != OPENROUTER_CHAT_URL or not fragment.startswith("provider="):
        raise ValueError(f"not an OpenRouter chat endpoint: {endpoint}")
    order, *flags = fragment[len("provider="):].split(";")
    settings: dict[str, Any] = {
        "openrouter_order": order, "openrouter_require_parameters": False, "openrouter_json_object": False,
        "openrouter_answer_layout": False, "openrouter_max_tokens": OPENROUTER_MAX_TOKENS,
    }
    for flag in flags:
        if flag.startswith("max_tokens="):
            settings["openrouter_max_tokens"] = int(flag[len("max_tokens="):])
        elif flag in ("require_parameters", "json_object", "answer_layout"):
            settings[f"openrouter_{flag}"] = True
        else:
            raise ValueError(f"unknown setting {flag!r} in endpoint {endpoint}")
    return settings


def agbench_endpoint(url: str, answer_layout: bool) -> str:
    """An agbench run's endpoint, part of its identity: the bridge's URL, with "#answer_layout" for
    --agbench-answer-layout (a prompt difference)."""
    return url + ("#answer_layout" if answer_layout else "")


def agbench_settings(endpoint: str) -> dict[str, Any]:
    """ask_batch's agbench_* settings from an agbench run's endpoint (agbench_endpoint)."""
    url, _, fragment = endpoint.partition("#")
    if fragment not in ("", "answer_layout"):
        raise ValueError(f"unknown setting {fragment!r} in endpoint {endpoint}")
    return {"agbench_url": url, "agbench_answer_layout": fragment == "answer_layout"}


def run_reader(run: sqlite3.Row) -> tuple[str, str]:
    """The reader (CHAT_READERS) and the answer shape (ANSWER_SHAPES) of a RESCUE_PROVIDERS run's replies (vllm-plain's
    plain reader reads no shape of entries; its shape is never used)."""
    if run["provider"] == "vllm":
        return "vllm", "letter"
    if run["provider"] == "vllm-plain":
        return "plain", "letter"
    if run["provider"] == "vllm-stated":
        return "stated", "confidence"
    if run["provider"] == "subq-chat":
        return "json", "confidence"
    if run["provider"] in ("agbench", "copilot"):
        return ("layout" if agbench_settings(run["ollama_url"])["agbench_answer_layout"] else "json"), "confidence"
    return ("layout" if openrouter_pin(run["ollama_url"])["openrouter_answer_layout"] else "json"), "confidence"


def stored_reply(provider: str, record: dict[str, Any]) -> Any:
    """The chat completions response a stored answer's record keeps: ask_vllm stores the response itself, with the
    answers in it; the other RESCUE_PROVIDERS paths store it under "response"."""
    if provider == "vllm":
        return {key: value for key, value in record.items() if key not in ("answers", "empty_first_reply", "rescued")}
    return record.get("response")


def rescue_settings(run: sqlite3.Row, timeout: float, re_ask: bool = True) -> tuple[argparse.Namespace, bool | str]:
    """ask_batch's settings to ask a request of a finished run again, and its thinking, from what the run's row
    records: provider, model, endpoint with its settings, seed, request settings (vllm-plain), reasoning, language and
    "I don't know". A ValueError naming the reason for a run --rescue cannot re-ask: a provider outside
    RESCUE_PROVIDERS, or, when it would re-ask (`re_ask`), a run asked with the Turkish instructions (every run is asked
    in English since 9 December 2026, Ümit #27917; reading its stored replies still works) or whose prompt version is
    not the one this runner sends."""
    provider = run["provider"]
    if provider not in RESCUE_PROVIDERS:
        raise ValueError(f"run {run['id']}: --rescue cannot re-ask provider {provider!r} (only {', '.join(RESCUE_PROVIDERS)})")
    english, dont_know = run["english"] is not None, bool(run["dont_know"])
    if re_ask and not english:
        raise ValueError(f"run {run['id']}: cannot re-ask its replies: it was asked with the Turkish instructions, and runs "
                         "are asked only in English now")
    neutral = run["prompt_version"] == ENGLISH_NEUTRAL_PROMPT_VERSION
    version = run_prompt_version(provider, english, dont_know, run["dont_know_word"], neutral)
    if re_ask and run["prompt_version"] != version:
        raise ValueError(f"run {run['id']}: cannot re-ask its empty replies: asked with prompt version "
                         f"{run['prompt_version']}, but this runner sends {version}")
    settings = argparse.Namespace(
        provider=provider, model=run["model"], timeout=timeout, seed=run["seed"],
        english=Path(run["english"]) if english else None, dont_know=dont_know, dont_know_word=run["dont_know_word"] or "turkish",
        neutral_instructions=neutral,
    )
    if provider == "openrouter-chat":
        vars(settings).update(openrouter_pin(run["ollama_url"]), openrouter_reasoning=run["thinking_mode"])
        return settings, run["thinking_mode"]
    if provider in ("agbench", "copilot"):
        vars(settings).update(agbench_settings(run["ollama_url"]))
        if provider == "copilot":
            settings.copilot_reasoning = run["thinking_mode"]
        return settings, run["thinking_mode"]
    if provider == "subq-chat":
        return settings, run["thinking_mode"]
    settings.vllm_url = run["ollama_url"]
    if provider == "vllm-plain":
        settings.request_params = json.loads(run["request_params"])
    return settings, {"off": False, "on": True}.get(run["thinking_mode"], run["thinking_mode"])


def stored_question(row: sqlite3.Row) -> Question:
    """A stored answer's question as it was asked: its prompt, its options as shown (with --shuffle-options their bank
    letters, with --replace-key-text the option the key copies), its page and its key; what make_prompt and the
    answer schemas need to ask it again."""
    shown = json.loads(row["options_json"])
    originals = tuple(option["original"] for option in shown if "original" in option)
    key = row["expected_answer"]
    if originals:
        key = next(option["label"] for option in shown if option["original"] == key)
    twin = next((option["copied_from"] for option in shown if "copied_from" in option), None)
    return Question(
        int(row["question_id"]), row["category"], "", "", "", "", "", "", row["question"],
        tuple(Option(option["label"], option["text"]) for option in shown), key, int(row["source_page"]), False, None,
        row["status"], originals, twin,
    )


def stored_requests(connection: sqlite3.Connection, run_id: int, batch_size: int) -> list[list[sqlite3.Row]]:
    """A run's stored answers by the request that asked them, each request's in ordinal order, its batch order (as
    run_requests tells requests apart)."""
    requests: dict[Any, list[sqlite3.Row]] = {}
    for row in connection.execute("SELECT * FROM answers WHERE run_id=? ORDER BY ordinal", (run_id,)):
        requests.setdefault(row["raw_response"] if batch_size > 1 else row["ordinal"], []).append(row)
    return list(requests.values())


def invalid_kind(provider: str, shape: str, record: dict[str, Any], number: int, letters: list[str]) -> str:
    """Why the answer to question `number` of a stored request is invalid (INVALID_KINDS); `letters` are the letters
    the question allows."""
    reply = stored_reply(provider, record)
    if reply_error(reply) is not None:
        return "error reply"
    if empty_reply(reply):
        return "empty after retry" if "empty_first_reply" in record else "empty, not retried"
    if finish_reason(reply) == CUT_FINISH_REASON:
        return "cut off"
    if provider == "vllm-plain":
        named = plain_line_letters(reply)
        return "letter not allowed" if named and not set(named) & set(letters) else "unreadable"
    _, letter, _ = answer_entries(reply_text(reply) or "", number, shape)
    return "letter not allowed" if letter is not None and letter not in letters else "unreadable"


def kinds_text(kinds: dict[str, int], names: dict[str, str] | None = None) -> str:
    """Invalid answers by kind, in INVALID_KINDS order, the kinds with none left out."""
    names = names or {}
    return ", ".join(f"{names.get(kind, kind)} {kinds[kind]}" for kind in INVALID_KINDS if kinds.get(kind)) or "none"


def rescue_run(
    connection: sqlite3.Connection, run_id: int, timeout: float, concurrency: int, dry_run: bool, will_ask: bool = False,
    again: bool = False,
) -> list[str]:
    """--rescue: apply the rule on empty and broken replies (bus #3215) to finished run `run_id`, and return what it
    did, to print. (a) Every request with invalid answers whose stored reply is BROKEN has its clearly readable letters
    read (broken_answers), without a request; (b) every request whose stored reply is EMPTY and was never asked again is
    asked once more with the run's own settings (rescue_settings: the same questions in the same request), the reply
    read as in a run (a broken one too); (c) every request whose stored "reply" is an error (reply_error: no reply of
    the model's, Zeki #5264) is asked again the same way. Only answers that are invalid change; each changed request's
    record keeps the first reply (under "empty_first_reply", with its usage, or "error_reply") and what changed (under
    "rescued": the runner's commit, the time, and the answers before). A re-ask adds its time to the run's request time
    and to the request's. With `dry_run` nothing is asked or written: it says what it would read and re-ask. A run with
    replies to re-ask that rescue_settings refuses to re-ask raises its ValueError before anything is written, in a dry
    run too."""
    run = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError(f"run {run_id}: not in the database")
    if run["status"] == "running":
        raise ValueError(f"run {run_id}: still running")
    settings, thinking = rescue_settings(run, timeout, re_ask=False)
    provider = run["provider"]
    reader, shape = run_reader(run)
    requests = stored_requests(connection, run_id, run["batch_size"])
    invalid_before = sum(row["predicted_answer"] is None for rows in requests for row in rows)
    now = utc_now()
    harness = None if dry_run else harness_commit()
    reread: list[tuple[list[sqlite3.Row], list[Question], list[str | None], dict[str, Any], str]] = []
    to_ask: list[tuple[list[sqlite3.Row], list[Question], dict[str, Any]]] = []
    to_retry: list[tuple[list[sqlite3.Row], list[Question], dict[str, Any]]] = []
    for rows in requests:
        if all(row["predicted_answer"] is not None for row in rows):
            continue
        record = json.loads(rows[0]["raw_response"])
        reply = stored_reply(provider, record)
        questions = [stored_question(row) for row in rows]
        if reply_error(reply) is not None:
            if "error_reply" not in record:
                to_retry.append((rows, questions, record))
            continue
        if empty_reply(reply):
            # With `again`, an empty reply already asked again (and empty again) is asked a third time, once.
            if "empty_first_reply" not in record or (again and "empty_second_reply" not in record):
                to_ask.append((rows, questions, record))
            continue
        whole = reads_whole(reader, reply, questions)
        if whole:
            # Read as a whole: its invalid answers stand or fall on their own entries; in the answer layout, an allowed
            # letter the strict reader rejected only for its confidence is read without one (read_unconfident).
            if reader != "layout":
                continue
            letters = [letter if row["predicted_answer"] is None else None
                       for row, letter in zip(rows, unconfident_answers(reply_text(reply) or "", questions))]
            confidences: list[float | None] = [None] * len(rows)
            marker = "read_without_confidence"
        elif broken_reply(reply, whole):
            letters, confidences = broken_answers(reply_text(reply) or "", questions, shape)
            marker = "read_from_broken_reply"
        else:
            continue
        if not any(letters):
            continue
        answers = record.setdefault("answers", {})
        before = {}
        for question, letter, confidence in zip(questions, letters, confidences):
            if letter is None:
                continue
            key = str(question.question_id)
            before[key] = copy.deepcopy(answers.get(key))
            entry = answers.setdefault(key, {})
            entry["answer"] = letter
            if shape == "confidence":
                entry["confidence"] = confidence
            entry[marker] = True
        record["rescued"] = {"harness_commit": harness, "at": now, "answers_before": before}
        reread.append((rows, questions, letters, record, marker))
    if to_ask or to_retry:
        settings, thinking = rescue_settings(run, timeout)
    asking = len(to_ask) + len(to_retry)
    if asking and (will_ask or not dry_run) and provider == "openrouter-chat" and not os.environ.get("OPENROUTER_API_KEY", "").strip():
        raise ValueError(f"run {run_id}: re-asking {asking} empty or error repl(ies) needs OPENROUTER_API_KEY")

    def counted(kind: str) -> tuple[int, int]:
        found = [letters for _, _, letters, _, marker in reread if marker == kind]
        return sum(letter is not None for letters in found for letter in letters), len(found)

    read, broken_count = counted("read_from_broken_reply")
    unconfident, unconfident_count = counted("read_without_confidence")
    read_lines = [
        f"  answers {'it would read' if dry_run else 'read'} from broken replies: {read} "
        f"(from {broken_count} repl{'y' if broken_count == 1 else 'ies'})",
        f"  answers {'it would read' if dry_run else 'read'} without a confidence: {unconfident} "
        f"(from {unconfident_count} repl{'y' if unconfident_count == 1 else 'ies'})",
    ]
    label = f"Run {run_id} ({provider}, {run['model']})"
    lines = [f"{label}{' [dry run: nothing asked or written]' if dry_run else ''}: {invalid_before} invalid answers before"]
    if dry_run:
        kinds: dict[str, int] = {}
        reread_ordinals = {row["ordinal"] for rows, _, letters, _, _ in reread for row, letter in zip(rows, letters) if letter}
        for rows in requests:
            record = json.loads(rows[0]["raw_response"])
            for number, row in enumerate(rows, 1):
                if row["predicted_answer"] is None and row["ordinal"] not in reread_ordinals:
                    kind = invalid_kind(provider, shape, record, number, [o["label"] for o in json.loads(row["options_json"])])
                    kinds[kind] = kinds.get(kind, 0) + 1
        lines += [
            f"  empty replies it would re-ask once: {len(to_ask)}"
            + "".join(f"\n    ordinals {rows[0]['ordinal']}-{rows[-1]['ordinal']} ({len(rows)} questions)" for rows, _, _ in to_ask),
            *([f"  error replies it would re-ask: {len(to_retry)}"
               + "".join(f"\n    ordinals {rows[0]['ordinal']}-{rows[-1]['ordinal']} ({len(rows)} questions)"
                         for rows, _, _ in to_retry)] if to_retry else []),
            *read_lines,
            f"  invalid after, before any re-ask comes back: {sum(kinds.values())} "
            f"({kinds_text(kinds, {'empty, not retried': 'empty, to re-ask', 'error reply': 'error reply, to re-ask'})})",
        ]
        return lines
    with connection:
        for rows, questions, letters, record, _ in reread:
            raw = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
            for row, question, letter in zip(rows, questions, letters):
                if row["predicted_answer"] is not None:
                    # A valid answer keeps its letter and correctness; only the record its request shares changes.
                    connection.execute("UPDATE answers SET raw_response=? WHERE run_id=? AND ordinal=?", (raw, run_id, row["ordinal"]))
                    continue
                connection.execute(
                    "UPDATE answers SET predicted_answer=?,correct=?,raw_response=? WHERE run_id=? AND ordinal=? "
                    "AND predicted_answer IS NULL",
                    (question.original_label(letter), int(letter == question.answer), raw, run_id, row["ordinal"]),
                )

    def request(item: tuple[list[sqlite3.Row], list[Question], dict[str, Any]]) -> tuple[Any, list[str | None], str, float]:
        started = time.monotonic()
        predictions, raw_response = ask_batch(settings, item[1], thinking, None, retry_empty=False)
        return item, predictions, raw_response, time.monotonic() - started

    answered_replies = answered = read_after_retry = retried_replies = retried_answered = 0
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        for future in as_completed([executor.submit(request, item) for item in to_ask + to_retry]):
            (rows, questions, first), predictions, raw_response, seconds = future.result()
            record = json.loads(raw_response)
            first_reply = stored_reply(provider, first)
            errored = reply_error(first_reply) is not None
            # The first reply stays in the record: an empty one under "empty_first_reply" (its tokens count), an error
            # under "error_reply" (not the model's reply). Asked again (`again`), the record keeps the run's first empty
            # reply under "empty_first_reply" and its in-run retry, empty too, under "empty_second_reply".
            if not errored and "empty_first_reply" in first:
                record["empty_first_reply"] = first["empty_first_reply"]
                record["empty_second_reply"] = first_reply
            else:
                record["error_reply" if errored else "empty_first_reply"] = first_reply
            record["rescued"] = {
                "harness_commit": harness, "at": now, "first_request_seconds": rows[0]["request_seconds"],
                "answers_before": first.get("answers"), **({"again": True} if "empty_second_reply" in record else {}),
            }
            raw = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
            found = sum(prediction is not None for prediction in predictions)
            if errored:
                retried_replies += found > 0
                retried_answered += found
            else:
                answered_replies += found > 0
                answered += found
            read_after_retry += sum(any((entry or {}).get(marker) for marker in READ_MARKERS)
                                    for entry in (record.get("answers") or {}).values())
            with connection:
                for row, question, prediction in zip(rows, questions, predictions):
                    connection.execute(
                        "UPDATE answers SET predicted_answer=?,correct=?,raw_response=?,request_seconds=? WHERE run_id=? "
                        "AND ordinal=? AND predicted_answer IS NULL",
                        (question.original_label(prediction), int(prediction == question.answer), raw,
                         (row["request_seconds"] or 0.0) + seconds, run_id, row["ordinal"]),
                    )
                connection.execute(
                    "UPDATE runs SET timed_seconds=timed_seconds+?,questions_per_minute=(timed_questions*60.0)/(timed_seconds+?),"
                    "updated_at=? WHERE id=?",
                    (seconds, seconds, utc_now(), run_id),
                )
    kinds = {}
    for rows in stored_requests(connection, run_id, run["batch_size"]):
        record = json.loads(rows[0]["raw_response"])
        for number, row in enumerate(rows, 1):
            if row["predicted_answer"] is None:
                kind = invalid_kind(provider, shape, record, number, [o["label"] for o in json.loads(row["options_json"])])
                kinds[kind] = kinds.get(kind, 0) + 1
    lines += [
        f"  empty replies re-asked once: {len(to_ask)}; came back with answers: {answered_replies} (answers given: {answered}"
        f"{f', {read_after_retry} of them read from a broken reply or without a confidence' if read_after_retry else ''})",
        *([f"  error replies re-asked: {len(to_retry)}; came back with answers: {retried_replies} (answers given: "
           f"{retried_answered})"] if to_retry else []),
        *read_lines,
        f"  invalid after: {sum(kinds.values())} ({kinds_text(kinds)})",
    ]
    return lines


def rescue_runs(
    connection: sqlite3.Connection, run_ids: list[int], timeout: float, concurrency: int, dry_run: bool, again: bool = False,
) -> list[str]:
    """--rescue on each of `run_ids`. Unless `dry_run`, a dry run of every one of them comes first: a run it cannot
    re-ask (rescue_settings, or an OpenRouter run with empty replies to re-ask and no key) stops it before anything is
    asked or written."""
    if not dry_run:
        for run_id in run_ids:
            rescue_run(connection, run_id, timeout, concurrency, dry_run=True, will_ask=True, again=again)
    return [line for run_id in run_ids for line in rescue_run(connection, run_id, timeout, concurrency, dry_run, again=again)]


def reread_plain_run(connection: sqlite3.Connection, run_id: int, dry_run: bool) -> list[str]:
    """--reread: read every stored reply of finished vllm-plain run `run_id` again with plain_answer, the current answer
    rule (Ümit #27921, Zeki's Method #27922: the last valid ANSWER/CEVAP line or \\boxed{X} counts; a reply cut off at
    its output limit has no answer), and change the answers it reads differently. Nothing is asked. Each changed
    answer's record keeps the old one under "reread" (the runner's commit, the time, the answer before); the request's
    reply itself is never touched. Returns the counts, to print; with `dry_run` nothing is written."""
    run = connection.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError(f"run {run_id}: not in the database")
    if run["status"] == "running":
        raise ValueError(f"run {run_id}: still running")
    if run["provider"] != "vllm-plain":
        raise ValueError(f"run {run_id}: --reread reads vllm-plain replies only, not {run['provider']!r}")
    changed = []
    for row in connection.execute("SELECT * FROM answers WHERE run_id=? ORDER BY ordinal", (run_id,)).fetchall():
        record = json.loads(row["raw_response"])
        question = stored_question(row)
        letter = plain_answer(record.get("response"), [option.label for option in question.options])
        if question.original_label(letter) != row["predicted_answer"]:
            changed.append((row, question, letter, record))
    counts = {"no answer -> answer": 0, "answer -> other answer": 0, "answer -> no answer": 0}
    for row, _, letter, _ in changed:
        counts["no answer -> answer" if row["predicted_answer"] is None
               else "answer -> no answer" if letter is None else "answer -> other answer"] += 1
    right = sum(int(letter is not None and letter == question.answer) - (row["correct"] or 0)
                for row, question, letter, _ in changed)
    lines = [f"Run {run_id} (vllm-plain, {run['model']}){' [dry run: nothing written]' if dry_run else ''}: "
             f"{len(changed)} answers read differently ({', '.join(f'{k} {v}' for k, v in counts.items() if v) or 'none'}); "
             f"right {right:+d}"]
    if dry_run or not changed:
        return lines
    harness, now = harness_commit(), utc_now()
    with connection:
        for row, question, letter, record in changed:
            key = str(question.question_id)
            entry = record.setdefault("answers", {}).setdefault(key, {})
            record["reread"] = {"harness_commit": harness, "at": now, "answer_before": entry.get("answer"),
                                "reader": PLAIN_READER_VERSION}
            entry["answer"] = letter
            connection.execute(
                "UPDATE answers SET predicted_answer=?,correct=?,raw_response=? WHERE run_id=? AND ordinal=?",
                (question.original_label(letter), int(letter is not None and letter == question.answer),
                 json.dumps(record, ensure_ascii=False, separators=(",", ":")), run_id, row["ordinal"]),
            )
    return lines


def decision_instructions(args: argparse.Namespace) -> str:
    """The instructions the decision-model requests carry (System One `choice` and Open-Jev's yes/no prompt)."""
    if getattr(args, "instructions", None) is not None:
        return args.instructions
    if args.english is not None:
        if getattr(args, "neutral_instructions", False):
            return ENGLISH_NEUTRAL_INSTRUCTIONS
        if args.dont_know and getattr(args, "dont_know_word", None) == "reworded":
            return ENGLISH_DONT_KNOW_REWORDED_INSTRUCTIONS
        return ENGLISH_DONT_KNOW_INSTRUCTIONS if args.dont_know else ENGLISH_INSTRUCTIONS
    if args.dont_know_word == "english":
        return DONT_KNOW_WORD_INSTRUCTIONS
    return DONT_KNOW_INSTRUCTIONS if args.dont_know else JEV_INSTRUCTIONS


def ask_batch(
    args: argparse.Namespace, questions: list[Question], thinking: bool | str, verbose_log: TextIO | None,
    retry_empty: bool = True,
) -> tuple[list[str | None], str]:
    """One request to the run's provider: an answer per question, and the raw response to store. A chat provider's
    request takes the chat prompts of the run's language and "I don't know" setting (chat_prompts). Without
    `retry_empty`, the chat paths that ask an EMPTY reply once more (RESCUE_PROVIDERS) do not: --rescue's re-ask is
    itself that one retry."""
    prompts = chat_prompts(args.english is not None, args.dont_know)
    if args.provider == "openai":
        return ask_openai(args.codex_bin, args.model, questions, args.timeout, str(thinking), verbose_log, prompts)
    if args.provider in SYSTEM_ONE_PROVIDERS:
        prediction, raw_response = ask_jev(
            SYSTEM_ONE[args.provider], args.jev_url, args.jev_api_key, args.model, questions[0], args.timeout, verbose_log,
            instructions=decision_instructions(args), mode=args.perplexity_mode,
            guard=SPEND_GUARD if getattr(args, "spend_cap_usd", None) is not None else None,
        )
        return [prediction], raw_response
    if args.provider == "vllm-yes-no":
        prediction, raw_response = ask_vllm_yes_no(
            args.vllm_url, args.model, questions[0], args.timeout, verbose_log, args.yes_no_ids,
            instructions=decision_instructions(args),
        )
        return [prediction], raw_response
    if args.provider == "vllm":
        return ask_vllm(args.vllm_url, args.model, questions, args.timeout, args.seed, thinking, verbose_log, prompts, retry_empty)
    if args.provider == "vllm-stated":
        return ask_vllm_stated(
            args.vllm_url, args.model, questions, args.timeout, args.seed, thinking, verbose_log, prompts, retry_empty
        )
    if args.provider == "vllm-verbal":
        prediction, raw_response = ask_vllm_verbal(
            args.vllm_url, args.model, questions[0], args.timeout, args.seed, verbose_log, prompts
        )
        return [prediction], raw_response
    if args.provider == "vllm-vote":
        prediction, raw_response = ask_vllm_vote(
            args.vllm_url, args.model, questions[0], args.timeout, args.seed, verbose_log, prompts
        )
        return [prediction], raw_response
    if args.provider == "vllm-plain":
        prediction, raw_response = ask_vllm_plain(
            args.vllm_url, args.model, questions[0], args.timeout, args.request_params, args.english is not None,
            bool(args.dont_know), verbose_log, retry_empty,
        )
        return [prediction], raw_response
    if args.provider == "gemini":
        return ask_gemini(args.gemini_api_key, args.model, questions, args.timeout, args.gemini_thinking, verbose_log, prompts)
    if args.provider == "claude":
        return ask_claude(args.claude_bin, args.model, questions, args.timeout, args.claude_effort, verbose_log, prompts)
    if args.provider == "xai":
        return ask_xai(args.model, questions, args.timeout, args.xai_reasoning, verbose_log, prompts)
    if args.provider == "antigravity":
        return ask_antigravity(args.model, questions, args.timeout, args.antigravity_thinking, verbose_log, prompts)
    if args.provider == "openrouter-chat":
        return ask_openrouter_chat(
            args.model, questions, args.timeout, args.openrouter_reasoning, args.openrouter_order,
            args.openrouter_require_parameters, args.openrouter_json_object, verbose_log, prompts,
            args.openrouter_max_tokens, args.openrouter_answer_layout, retry_empty,
        )
    if args.provider == "subq-chat":
        return ask_subq_chat(args.model, questions, args.timeout, verbose_log, prompts, retry_empty)
    if args.provider in ("agbench", "copilot"):
        return ask_agbench(
            args.agbench_url, args.model, questions, args.timeout, verbose_log, prompts, args.agbench_answer_layout,
            retry_empty, args.copilot_reasoning if args.provider == "copilot" else None, args.provider,
            args.agbench_max_tokens,
        )
    return ask_ollama(
        args.ollama_url, args.model, questions, args.timeout, args.seed, thinking, args.num_ctx, verbose_log, prompts
    )


@contextmanager
def stop_on_interrupt() -> Iterator[Callable[[], bool]]:
    """Ctrl-C (SIGINT) as a request to stop: the first one only sets a flag, whose reader is yielded, so that the
    requests in flight can finish and be stored; a second one interrupts at once. Nothing changes where SIGINT is
    ignored or handled by the caller, or outside the main thread, which alone may set a handler."""
    asked = False

    def handler(signum: int, frame: Any) -> None:
        nonlocal asked
        if asked:
            raise KeyboardInterrupt
        asked = True
        os.write(2, b"\nStopping: nothing more is sent, the open requests finish and are stored. "
                    b"Interrupt again to give them up.\n")  # print() is not safe in a signal handler

    if (threading.current_thread() is not threading.main_thread()
            or signal.getsignal(signal.SIGINT) is not signal.default_int_handler):
        yield lambda: False
        return
    signal.signal(signal.SIGINT, handler)
    try:
        yield lambda: asked
    finally:
        signal.signal(signal.SIGINT, signal.default_int_handler)


def evaluate(
    selection: Selection,
    connection: sqlite3.Connection,
    identity: RunIdentity,
    args: argparse.Namespace,
    thinking: bool | str,
    verbose_log: TextIO | None,
) -> tuple[int, int, dict[str, dict[str, int]]]:
    completed = {
        int(row["ordinal"])
        for row in connection.execute("SELECT ordinal FROM answers WHERE run_id=?", (identity.run_id,))
    }
    pending = [
        (ordinal, question)
        for ordinal, question in enumerate(selection.questions)
        if ordinal not in completed
    ]
    evaluated, correct, invalid, _ = score(connection, identity.run_id)
    total = len(selection.questions)
    if evaluated:
        print(f"Resuming with {evaluated}/{total} answers ({runtime_info(connection, identity.run_id, total-evaluated)})")
    batches = [pending[offset : offset + args.batch_size] for offset in range(0, len(pending), args.batch_size)]
    queue = iter(batches)
    gap = 60 / args.requests_per_minute if args.requests_per_minute else 0.0
    turn, next_turn = threading.Lock(), time.monotonic()

    def request(batch: list[tuple[int, Question]]) -> tuple[list[tuple[int, Question]], list[str | None], str, float, float,
                                                             list[str]]:
        nonlocal next_turn
        if gap:
            with turn:
                mine = max(next_turn, time.monotonic())
                next_turn = mine + gap
            time.sleep(max(0.0, mine - time.monotonic()))
        started = time.monotonic()
        if SPEND_GUARD is None:
            predictions, raw_response = ask_batch(args, [question for _, question in batch], thinking, verbose_log)
            return batch, predictions, raw_response, started, time.monotonic(), []
        with SPEND_GUARD.scoped(f"run {identity.run_id}"):
            predictions, raw_response = ask_batch(args, [question for _, question in batch], thinking, verbose_log)
            return batch, predictions, raw_response, started, time.monotonic(), SPEND_GUARD.take_pending()

    # Request time is the time at least one request was in flight: the sum of the request times when
    # they run one at a time, and the wall-clock time when several overlap (--concurrency).
    covered_until = 0.0
    # A request its spending cap holds back (SpendCapReached), or one whose once-more ask has an unknown outcome
    # (UncertainRetry), stops the run: nothing more is sent, the requests already in flight finish and are stored, and
    # then the run stops with that exception, resumable from its stored answers (Zeki #10250).
    cap_reached: SpendCapReached | UncertainRetry | None = None
    with stop_on_interrupt() as stopping, ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        in_flight = {executor.submit(request, batch) for batch in itertools.islice(queue, args.concurrency)}
        while in_flight:
            done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
            replies = []
            for future in done:
                try:
                    replies.append(future.result())
                except (SpendCapReached, UncertainRetry) as exc:
                    cap_reached = cap_reached or exc
            for batch, predictions, raw_response, started, finished, pending in sorted(replies, key=lambda item: item[4]):
                elapsed = max(finished - max(started, covered_until), 0.0)
                covered_until = max(covered_until, finished)
                store_answers(connection, identity.run_id, batch, predictions, raw_response, elapsed, finished - started,
                              bank=args.bank)
                if pending:
                    SPEND_GUARD.acknowledge(pending)  # stored: the empty-reply protocol of these requests is closed
                evaluation = [
                    {
                        "question_id": question.question_id,
                        "expected": question.answer,
                        "predicted": prediction,
                        "correct": prediction == question.answer,
                    }
                    for (_, question), prediction in zip(batch, predictions)
                ]
                write_verbose(verbose_log, "EVALUATION", json.dumps(evaluation, ensure_ascii=False, indent=2))
                previous = evaluated
                evaluated += len(batch)
                correct += sum(prediction == question.answer for (_, question), prediction in zip(batch, predictions))
                invalid += sum(prediction is None for prediction in predictions)
                if previous == 0 or evaluated == total or evaluated // args.progress_every != previous // args.progress_every:
                    print(
                        f"[{evaluated}/{total}] score={correct/evaluated:.2%} correct={correct} invalid={invalid} "
                        f"{runtime_info(connection, identity.run_id, total-evaluated)}",
                        flush=True,
                    )
                following = next(queue, None) if cap_reached is None and not stopping() else None
                if following is not None:
                    in_flight.add(executor.submit(request, following))
    if cap_reached is not None:
        raise cap_reached
    evaluated, correct, invalid, categories = score(connection, identity.run_id)
    if evaluated != total:
        if stopping():
            raise KeyboardInterrupt
        raise RuntimeError(f"result database contains {evaluated}/{total} expected answers")
    return correct, invalid, categories


def percent(correct: int, total: int) -> str:
    return f"{100*correct/total:.2f}%" if total else "n/a"


def markdown_escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def category_sort_key(item: tuple[str, Any]) -> tuple[int, str]:
    match = re.match(r"(\d+)\.", item[0])
    return (int(match.group(1)) if match else sys.maxsize, item[0].casefold())


def read_results(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    results: dict[str, dict[str, Any]] = {}
    for match in RESULT_PATTERN.finditer(path.read_text(encoding="utf-8")):
        try:
            result = json.loads(match.group(1))
            results[str(result["run_key"])] = result
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
    return results


def format_rate(result: dict[str, Any]) -> str:
    value = result.get("questions_per_minute")
    return f"{value:.1f}" if value else "—"


def format_cost(result: dict[str, Any]) -> str:
    value = result.get("cost_usd")
    return f"${value:.4f}" if value is not None else "—"


def dataset_label(result: dict[str, Any]) -> str:
    """The question bank's file name and the start of its SHA-256, which tell v1 and v2 runs apart."""
    return f"{Path(result['dataset']).name}@{result['dataset_sha256'][:8]}"


def variant_note(result: dict[str, Any]) -> str:
    """How the run differs from its configuration's main run, if it does."""
    notes = []
    if result.get("shuffle_options") is not None:
        notes.append("letters reversed, order kept" if result["shuffle_options"] == REVERSED_LETTERS
                     else f"options shuffled (seed {result['shuffle_options']})")
    if result.get("replace_key_text") is not None:
        notes.append(f"correct option's text replaced (seed {result['replace_key_text']})")
    if result.get("question_list"):
        notes.append(f"questions from {result['question_list']}")
    if result.get("dont_know"):
        notes.append(f'"{dont_know_option(bool(result.get("english")), result.get("dont_know_word"))}" option added')
    if result.get("english"):
        notes.append("in English")
    if result.get("rerun") is not None:
        notes.append(f"rerun {result['rerun']}")
    if result.get("repeat") is not None:
        notes.append(f"repeat {result['repeat']}")
    if result.get("perplexity_mode") == "web_grounding":
        notes.append("web grounding")
    return "".join(f", {note}" for note in notes)


def run_label(result: dict[str, Any]) -> str:
    """Provider, model, settings and run ID, for tables that list runs."""
    thinking = "" if result["thinking"] == "off" else f" ({result['thinking']})"
    return markdown_escape(
        f"{result.get('provider', 'ollama')} {result['model']}{thinking}{variant_note(result)}, run {result['run_id']}"
    )


def format_score(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def format_p(value: float) -> str:
    return "< 0.0001" if value < 0.0001 else f"{value:.4f}"


def group_lines(ranked: list[dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Accuracy by question group",
        "",
        "Reading: units 1–6; grammar: units 7–20. Missing markup: questions that refer to underlined or "
        "numbered words their text doesn't mark, with their number in parentheses; other: the rest. "
        "Without suspect: every question not marked `suspect`, for question banks that record statuses.",
        "",
        "| Run | Dataset | " + " | ".join(GROUP_LABELS.values()) + " |",
        "|---|---|" + "---:|" * len(GROUP_LABELS),
    ]
    for result in ranked:
        cells = []
        for name in GROUP_LABELS:
            group = result.get("groups", {}).get(name)
            if group is None:
                cells.append("—")
            else:
                cell = percent(group["correct"], group["questions"])
                cells.append(f"{cell} ({group['questions']})" if name == "missing_markup" else cell)
        lines.append(f"| {run_label(result)} | {dataset_label(result)} | " + " | ".join(cells) + " |")
    return lines


def confidence_lines(scored: list[dict[str, Any]]) -> list[str]:
    coverages = " | ".join(f"Accuracy at {coverage:.0%}" for coverage in bm.COVERAGES)
    lines = [
        "",
        "## Confidence",
        "",
        "Each answer's score is the probability of the chosen option for the providers that return "
        "option probabilities: the System One providers (the decision models, Laya and GLiNER), "
        "vllm-yes-no, which computes them from Qwen's Yes/No token probabilities as Open-Jev does, and vllm, "
        "which reads them from the token probabilities of the answer letters the model writes. "
        "For vllm-verbal, claude, openai and gemini it is the confidence the model states, and for vllm-vote the "
        "share of its 10 samples that chose the answer. AUROC: the chance "
        "that a right answer scores higher than a wrong one; 0.5 is chance. AURC: the area under the "
        "risk–coverage curve, the error rate of the k highest-scored answers averaged over every k; "
        "lower is better. Accuracy at a coverage: on that share of the answers, highest scores first. "
        "ECE: the gap between score and accuracy over 10 equal-width score bins, weighted by answers. "
        "Brier: the mean squared difference between score and correctness (1 or 0). Answers with equal "
        "scores count as tied.",
        "",
        f"| Run | Dataset | Score | AUROC | AUROC 95% interval | AURC | {coverages} | ECE | Brier |",
        "|---|---|---|---:|---:|---:|" + "---:|" * len(bm.COVERAGES) + "---:|---:|",
    ]
    for result in scored:
        group = result["groups"]["all"]
        accuracy = " | ".join(f"{100 * value:.1f}%" for value in group["coverage_accuracy"].values())
        interval = group.get("auroc_interval")
        lines.append(
            f"| {run_label(result)} | {dataset_label(result)} | {result['score_source']} | "
            f"{format_score(group['auroc'])} | {'—' if interval is None else f'{interval[0]:.3f}–{interval[1]:.3f}'} | "
            f"{group['aurc']:.3f} | {accuracy} | {group['ece']:.3f} | {group['brier']:.3f} |"
        )
    names = [name for name in GROUP_LABELS if name != "all"]
    lines.extend(
        [
            "",
            "### Confidence by question group",
            "",
            "AUROC / ECE on the question groups defined above.",
            "",
            "| Run | Dataset | " + " | ".join(GROUP_LABELS[name] for name in names) + " |",
            "|---|---|" + "---:|" * len(names),
        ]
    )
    for result in scored:
        cells = []
        for name in names:
            group = result["groups"].get(name)
            cells.append("—" if group is None or "ece" not in group else f"{format_score(group['auroc'])} / {group['ece']:.3f}")
        lines.append(f"| {run_label(result)} | {dataset_label(result)} | " + " | ".join(cells) + " |")
    intervals = " | ".join(f"{low:.2f}–{high:.2f}" for low, high in bm.CONFIDENCE_BINS)
    lines.extend(
        [
            "",
            "### Accuracy by score",
            "",
            "Each cell gives the accuracy of the answers whose score falls in that interval and, in "
            "parentheses, how many there were. Intervals include their lower bound; the last also includes "
            "1.00. The chosen option's probability is at least 1 divided by the number of options.",
            "",
            f"| Run | Dataset | {intervals} |",
            "|---|---|" + "---:|" * len(bm.CONFIDENCE_BINS),
        ]
    )
    for result in scored:
        cells = " | ".join(
            f"{percent(interval['correct'], interval['questions'])} ({interval['questions']})"
            if interval["questions"]
            else "— (0)"
            for interval in result["confidence_bins"]
        )
        lines.append(f"| {run_label(result)} | {dataset_label(result)} | {cells} |")
    lines.extend(
        [
            "",
            "### Very sure and doubtful answers",
            "",
            f"Median score of the right and of the wrong answers, and how many answers scored {bm.SURE_SCORE:.2f} or more "
            f"and below {bm.DOUBTFUL_SCORE:.2f}, with the share of them that are right and its 95% Wilson interval.",
            "",
            f"| Run | Dataset | Score | Median, right | Median, wrong | {bm.SURE_SCORE:.2f} or more | Right | Interval | "
            f"Below {bm.DOUBTFUL_SCORE:.2f} | Right |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for result in scored:
        extremes = result["confidence_extremes"]
        sure, doubtful = extremes["sure"], extremes["doubtful"]
        lines.append(
            f"| {run_label(result)} | {dataset_label(result)} | {result['score_source']} | "
            f"{format_score(extremes['median_right'])} | {format_score(extremes['median_wrong'])} | "
            f"{sure['questions']} | {percent(sure['correct'], sure['questions']) if sure['questions'] else '—'} | "
            + (f"{100 * sure['interval'][0]:.1f}–{100 * sure['interval'][1]:.1f}%" if sure.get("interval") else "—")
            + " | "
            f"{doubtful['questions']} | {percent(doubtful['correct'], doubtful['questions']) if doubtful['questions'] else '—'} |"
        )
    return lines


def summary_lines(ranked: list[dict[str, Any]], versions: list[dict[str, Any]]) -> list[str]:
    changes = {item["newer"]: item["unchanged"] for item in versions}
    lines = [
        "",
        "## Accuracy, stability, cost and speed",
        "",
        "Changed answer: the share of questions, asked identically, on which the run chose a different "
        "option than the same configuration's run on the previous question bank (see Question bank "
        "versions). Runs with 16 questions per request saw different neighbouring questions in the two runs. "
        "Cost per 1,000 questions and request seconds per question come from the score table; for runs "
        "with several requests at a time, request time is the time any request was in flight. Output "
        "tokens per question: the tokens each API or server reports generating, divided by the questions; "
        "they include thinking and reasoning tokens. The decision models return option probabilities: "
        "d1, Open-Jev and Laya report no output tokens, Perplexity 1 and Jev a fixed 52 per question.",
        "",
        "| Run | Dataset | Accuracy | Changed answer | Cost per 1,000 questions (USD) | Seconds per question | "
        "Output tokens per question | Questions per request |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for result in ranked:
        unchanged = changes.get(result["run_key"])
        changed = (
            f"{percent(unchanged['changed_answer'], unchanged['questions'])} ({unchanged['changed_answer']} of {unchanged['questions']})"
            if unchanged and unchanged["questions"]
            else "—"
        )
        cost = result.get("cost_usd")
        lines.append(
            f"| {run_label(result)} | {dataset_label(result)} | {percent(result['correct'], result['evaluated'])} | {changed} | "
            + ("—" if cost is None else f"${1000 * cost / result['evaluated']:.3f}")
            + f" | {result['timed_seconds'] / result['evaluated']:.2f}"
            + f" | {result['output_tokens'] / result['evaluated']:.1f} | {result['batch_size']} |"
        )
    return lines


def doubt_lines(doubts: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    frontier = ", ".join(f"{model} ({thinking})" for _, model, thinking in DOUBT_FRONTIER_RUNS)
    lines = [
        "",
        "## Decision-model doubt and frontier mistakes",
        "",
        "Whether a decision model's uncertainty, the entropy of its option probabilities in bits, points at "
        f"the questions the frontier runs on the same questions ({frontier}) got wrong. Spearman: rank "
        "correlation between the entropy and how many of the frontier runs got the question wrong. p: the "
        f"share of {DOUBT_SHUFFLES} seeded shuffles of those counts within each book unit that reach the observed "
        f"correlation, counting the observed order as one, so the smallest possible p is 1/{DOUBT_SHUFFLES + 1}; a "
        "correlation that only separates easy units from hard ones fails. AUROC: the chance "
        "that a question some frontier run got wrong has higher entropy than one they all got right. Most "
        "uncertain tenth: how many of the questions some frontier run got wrong fall in the decision model's "
        "most uncertain 10% of questions; chance is 10%.",
        "",
        "| Decision model | Dataset | Questions | Spearman | p | AUROC | Most uncertain tenth |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for item in doubts:
        decision, tenth = results[item["decision"]], item["top_tenth"]
        lines.append(
            f"| {run_label(decision)} | {dataset_label(decision)} | {item['questions']} | {format_score(item['rho'])} | "
            f"{'—' if item['p'] is None else format_p(item['p'])} | {format_score(item['auroc'])} | "
            f"{tenth['with_mistake']} of {tenth['all_with_mistake']} "
            f"({percent(tenth['with_mistake'], tenth['all_with_mistake']) if tenth['all_with_mistake'] else '—'}) |"
        )
    return lines


def source_lines(sources: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "### Confidence sources on the same answers",
        "",
        "Each vllm-verbal run's own answers, scored three ways: the confidence the model states with each "
        "answer, and the probability that the vllm-yes-no run of the same model and the Open-Jev runs give "
        "the option it chose. The answers stay the same, so only the confidence source changes. Interval: "
        f"95% bootstrap over {bm.BOOTSTRAP_RESAMPLES} resamples of the questions, those sharing a passage "
        "together.",
        "",
        "| Answers | Correct | Confidence from | AUROC | 95% interval |",
        "|---|---:|---|---:|---:|",
    ]
    for item in sources:
        answers = results[item["answers"]]
        for entry in item["sources"]:
            other = results[entry["run"]]
            if entry["run"] == item["answers"]:
                kind = "its stated confidence"
            elif other.get("provider") in VOTE_PROVIDERS:
                kind = f"{run_label(other)}, share of its samples"
            else:
                kind = f"{run_label(other)}, probability"
            interval = entry["auroc_interval"]
            lines.append(
                f"| {run_label(answers)} | {item['correct']} of {item['questions']} | {kind} | {format_score(entry['auroc'])} | "
                + ("—" if interval is None else f"{interval[0]:.3f}–{interval[1]:.3f}")
                + " |"
            )
    return lines


def paired_lines(paired: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Paired comparisons",
        "",
        "Each run against the next one in the ranking by accuracy, over the same questions, plus the "
        f"configured pairs ({', '.join(f'{side_name(first)} / {side_name(second)}' for first, second in PAIRED_CONFIGURATIONS)}). "
        "A run that asks another number of questions per request than its configuration's first run is not in this "
        "ranking; the tied groups compare it with every other run. "
        "Rows go down the ranking: each pair sits with its better-ranked run, the comparison with the next run first. "
        "Difference: the first run's accuracy minus the "
        "second's, in points, with a paired 95% interval. Only first, only second: the questions only that "
        "run answered correctly. p: exact two-sided McNemar test on those two counts. Holm p: p adjusted "
        "with Holm's method for all the comparisons over the same questions.",
        "",
        "| First | Second | Dataset | Difference | 95% interval | Only first | Only second | p | Holm p |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for item in paired:
        first, second = results[item["first"]], results[item["second"]]
        lines.append(
            f"| {run_label(first)} | {run_label(second)} | {dataset_label(first)} | "
            f"{100 * item['difference']:+.1f} | {100 * item['low']:+.1f} to {100 * item['high']:+.1f} | "
            f"{item['first_only']} | {item['second_only']} | {format_p(item['p'])} | {format_p(item['p_holm'])} |"
        )
    return lines


def tied_group_lines(groups: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Tied groups",
        "",
        "Every pair of runs over the same questions, compared with the exact paired test and Holm's method "
        f"over all those pairs. Two runs are told apart when the adjusted p is below {TIE_ALPHA:g}. Two runs share "
        "a letter exactly when they are not told apart, so a letter can skip runs in between. Runs are in the "
        "order of the score table.",
        "",
        "| Run | Dataset | Accuracy | Group | Pairs tested |",
        "|---|---|---:|---|---:|",
    ]
    for item in groups:
        result = results[item["run_key"]]
        lines.append(
            f"| {run_label(result)} | {dataset_label(result)} | {100 * result['correct'] / result['evaluated']:.2f}% | "
            f"{item['letters']} | {item['pairs']} |"
        )
    return lines


def cascade_lines(cascades: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Cascade",
        "",
        "A decision model answers the questions where its score, the chosen option's probability, is at "
        "least a threshold, and passes the rest to a frontier run. In sample: the lowest threshold that "
        "keeps the frontier run's accuracy, chosen and scored on all questions. Held out: the threshold is "
        "chosen the same way on a random half of the questions and scored on the other half, over "
        f"{cascades[0]['held_out']['splits']} seeded splits, giving the mean share the decision model "
        "answers, the mean accuracy difference from the frontier run alone in points, and how often the "
        "cascade did worse. Cost per 1,000 questions: the decision model's, where it has a price, plus the "
        "frontier run's for the held-out share of questions passed on, as if every question cost the frontier "
        "run the same.",
        "",
        "| Decision model | Frontier run | Dataset | Frontier accuracy | Answered | Accuracy | Cost per 1,000 (USD) | "
        "Frontier cost per 1,000 (USD) | Answered, held out | Difference, held out | Worse, held out |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in cascades:
        decision, frontier = results[item["decision"]], results[item["frontier"]]
        in_sample, held_out = item["in_sample"], item["held_out"]
        frontier_cost = None if frontier.get("cost_usd") is None else 1000 * frontier["cost_usd"] / questions_asked(frontier)
        passed_on = None if frontier_cost is None else frontier_cost * (1 - held_out["answered"])
        if passed_on is None:
            cost = "—"
        elif decision.get("cost_usd") is None:
            cost = f"${passed_on:.2f} + unpriced decision model"
        else:
            cost = f"${1000 * decision['cost_usd'] / questions_asked(decision) + passed_on:.2f}"
        frontier_cost = "—" if frontier_cost is None else f"${frontier_cost:.2f}"
        lines.append(
            f"| {run_label(decision)} | {run_label(frontier)} | {dataset_label(decision)} | "
            f"{100 * item['frontier_accuracy']:.1f}% | {100 * in_sample['answered']:.1f}% | "
            f"{100 * in_sample['accuracy']:.1f}% | {cost} | {frontier_cost} | "
            f"{100 * held_out['answered']:.1f}% | {100 * held_out['difference']:+.2f} | "
            f"{100 * held_out['worse']:.0f}% |"
        )
    return lines


def repeat_lines(repeats: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Run-to-run variation (repeats)",
        "",
        "Each configuration run several times on the same questions: its first run and its repeats "
        "(`--repeat`). Only questions asked identically in every run count. Accuracy: the mean over the "
        "runs, with the lowest and highest. Changed answer: questions on which the runs did not all choose "
        "the same option. Wrong every time: questions every run got wrong with the same option (mistakes "
        "no repeat would reveal), out of those any run got wrong. Score spread: the median, over the "
        "questions, of the largest minus the smallest score of the chosen options; identical: questions "
        "scored the same in every run. Wrong at 0.99 or more: each run's count, and the questions wrong at "
        "that score in every run.",
        "",
        "| Configuration | Runs | Questions | Accuracy | Changed answer | Wrong every time, same option | "
        "Score spread | Identical scores | Wrong at 0.99 or more | In every run |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in repeats:
        runs = [results[key] for key in item["run_keys"]]
        if not item["questions"]:
            continue
        first, accuracy = runs[0], item["accuracy"]
        configuration = markdown_escape(f"{first.get('provider', 'ollama')} {first['model']}") + (
            "" if first["thinking"] == "off" else f" ({first['thinking']})"
        )
        lines.append(
            f"| {configuration} | {', '.join(str(run['run_id']) for run in runs)} | {item['questions']} | "
            f"{100 * sum(accuracy) / len(accuracy):.2f}% ({100 * min(accuracy):.1f}–{100 * max(accuracy):.1f}) | "
            f"{percent(item['changed_answer'], item['questions'])} ({item['changed_answer']}) | "
            f"{item['wrong_every_run_same']} of {item['wrong_any']} ({percent(item['wrong_every_run_same'], item['wrong_any'])}) | "
            f"{format_score(item['score_spread_median'])} | "
            + (f"{item['score_identical']} of {item['scored']}" if item["scored"] else "—")
            + f" | {' / '.join(str(count) for count in item['sure_wrong'])} | {item['sure_wrong_every_run']} |"
        )
    return lines


def pipeline_lines(pipelines: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Cascade as a pipeline",
        "",
        "Each plan (`cascade_pipeline.py`) splits the questions into two halves, keeping questions that "
        "share a passage together. Its rule fixes the threshold: fitted on one half (the lowest that keeps "
        "the frontier run's accuracy there), set in advance, or the lowest score among the decision model's "
        "most confident share of the other half. On the other half, the held-out questions, the decision "
        "model answers the questions at or above the threshold, from its stored run, and a new frontier run "
        "answers the rest in requests of their own (Per request: the questions in each). The frontier "
        "configuration is run again on all held-out questions for comparison. Simulated: the same split "
        "scored with the stored whole-set runs, as the Cascade table does. Tolerance: the accuracy loss "
        "accepted before the runs. Cost and time: the decision model's share of its run plus the new frontier "
        "run, against the frontier run on all held-out questions.",
        "",
        "| Decision model | Frontier run | Rule | Per request | Held out | Threshold | Answered by the decision model | "
        "Simulated: cascade / frontier | Pipeline / frontier alone | Difference | 95% interval | p | Tolerance | "
        "Cost (USD) | Request time (min) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    rules = {"half": "fitted on the other half", "cutoff": "set in advance"}
    for item in pipelines:
        decision, frontier = results[item["decision"]], results[item["frontier"]]
        simulated = item["simulated"]
        measured = item.get("measured")
        common = (
            f"| {run_label(decision)} | {run_label(frontier)} | "
            + (f"most confident {100 * item['share']:g}%" if item["rule"] == "share" else rules[item["rule"]])
            + f" | {item['batch_size']} | {item['held_out']} | {item['threshold']:.3f} | "
            f"{item['routed']} ({percent(item['routed'], item['held_out'])}) | "
            f"{100 * simulated['accuracy']:.1f}% / {100 * simulated['frontier_accuracy']:.1f}% | "
        )
        if measured is None:
            lines.append(common + f"not run yet | — | — | — | {item['tolerance_points']:.1f} points | — | — |")
            continue
        costs = (measured["cost_usd"], measured["frontier_cost_usd"])
        lines.append(
            common
            + f"{100 * measured['accuracy']:.1f}% / {100 * measured['frontier_accuracy']:.1f}% | "
            f"{100 * measured['difference']:+.1f} | {100 * measured['low']:+.1f} to {100 * measured['high']:+.1f} | "
            f"{format_p(measured['p'])} | {item['tolerance_points']:.1f} points, "
            + ("kept" if measured["within_tolerance"] else "missed")
            + " | "
            + ("—" if None in costs else f"${costs[0]:.2f} / ${costs[1]:.2f}")
            + f" | {measured['request_seconds'] / 60:.1f} / {measured['frontier_request_seconds'] / 60:.1f} |"
        )
    timed = [item for item in pipelines if (item.get("measured") or {}).get("waits")]
    if timed:

        def seconds(value: float | None) -> str:
            return "—" if value is None else f"{value:.2f}"

        lines.extend(
            [
                "",
                "Timed plans, one question per request and one request at a time: each held-out question's wait in "
                "seconds. Pipeline: the decision model's recorded request time, plus the new frontier run's request "
                "for a question it passed on; kept and passed on split it. Alone: the frontier run's request on every "
                "held-out question.",
                "",
                "| Plan | Wait | Questions | Median | 90th percentile | Mean | Longest | Total (min) |",
                "|---|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for item in timed:
            for part, label in (("pipeline", "pipeline"), ("kept", "kept"), ("passed", "passed on"), ("alone", "alone")):
                wait = item["measured"]["waits"][part]
                lines.append(
                    f"| {item['name']} | {label} | {wait['questions']} | {seconds(wait['median_seconds'])} | "
                    f"{seconds(wait['p90_seconds'])} | {seconds(wait['mean_seconds'])} | {seconds(wait['max_seconds'])} | "
                    f"{wait['total_seconds'] / 60:.1f} |"
                )
    alternatives = [
        (item, alternative)
        for item in pipelines
        for alternative in (item.get("measured") or {}).get("alternatives", [])
    ]
    if alternatives:
        lines.extend(
            [
                "",
                "Other configurations run alone on the same held-out questions (`--questions`), against the "
                "pipeline and the frontier run alone. Difference: their accuracy minus the other's, in points, "
                "with a paired 95% interval and an exact McNemar p.",
                "",
                "| Plan | Run | Accuracy | Cost (USD) | Request time (min) | Against the pipeline | p | "
                "Against the frontier alone | p |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for item, alternative in alternatives:
            versus_pipeline, versus_frontier = alternative["versus_pipeline"], alternative["versus_frontier"]
            cost = "—" if alternative["cost_usd"] is None else f"${alternative['cost_usd']:.2f}"
            minutes = "—" if alternative["request_seconds"] is None else f"{alternative['request_seconds'] / 60:.1f}"
            lines.append(
                f"| {item['name']} | {run_label(results[alternative['run']])} | {100 * alternative['accuracy']:.2f}% | "
                f"{cost} | {minutes} | {100 * versus_pipeline['difference']:+.2f} | {format_p(versus_pipeline['p'])} | "
                f"{100 * versus_frontier['difference']:+.2f} | {format_p(versus_frontier['p'])} |"
            )
    return lines


def batching_lines(batching: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Questions per request",
        "",
        "A configuration asked the same questions with another number of questions per request than its "
        "main run, against every run of the configuration that answered those questions with the main "
        "number. Only first, only second: the questions only that run answered correctly; p: exact McNemar.",
        "",
        "| Run | Per request | Questions | Correct | Against | Per request | Correct | Only first | Only second | "
        "Difference | p |",
        "|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for item in batching:
        run = results[item["run"]]
        for other in item["others"]:
            lines.append(
                f"| {run_label(run)} | {item['batch_size']} | {item['questions']} | {item['correct']} | "
                f"{run_label(results[other['run']])} | {item['compared_batch_size']} | {other['correct']} | "
                f"{other['first_only']} | {other['second_only']} | {100 * other['difference']:+.1f} | {format_p(other['p'])} |"
            )
    return lines


def key_replacement_lines(replaced: list[dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Correct option replaced",
        "",
        "Runs with `--replace-key-text`: each question's correct option shows the text of a randomly chosen "
        "wrong option, its twin, so no option is right and the original letter shows the same text as the "
        "twin. The options give no reason to prefer the original letter over its twin except by position: "
        "single numerals (I, II, … or 1, 2, …) and numeral combinations (I ve II, Yalnız III) come in a "
        "fixed order that the replaced option breaks, so a model that works out the answer can find its "
        "slot. Only text options therefore measure remembered letters: a clear excess of original letters "
        "there means the model remembers which letter answers the question. Options are classified as "
        "shown. These runs are left out of the accuracy, confidence, paired and cascade tables; their score "
        "counts original letters. p: exact two-sided sign test of original letters against twins.",
        "",
        "| Run | Dataset | Options | Questions | Original letter | Its twin | Another option | Invalid | p |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for result in replaced:
        for shape, label in (*OPTION_SHAPES.items(), ("all", "All")):
            picks = result["key_replacement"]["shapes"][shape]
            questions = sum(picks[name] for name in KEY_REPLACEMENT_PICKS)
            if not questions:
                continue
            lines.append(
                f"| {run_label(result)} | {dataset_label(result)} | {label} | {questions} | "
                + " | ".join(f"{percent(picks[name], questions)} ({picks[name]})" for name in ("key", "twin", "other"))
                + f" | {picks['invalid']} | {format_p(picks['p'])} |"
            )
    intervals = " | ".join(f"{low:.2f}–{high:.2f}" for low, high in bm.CONFIDENCE_BINS)
    lines.extend(
        [
            "",
            "### Confidence with the correct option replaced",
            "",
            "Each answer's score as defined under Confidence (the stated confidence for openai, claude and "
            "vllm-verbal, the chosen option's probability for the others), by option shape and by what the "
            "model picked. Mean: the answers' mean score. Unchanged mean: the mean score the same "
            "configuration gave the same questions with their options unchanged, in the run named in the "
            "Unchanged column. The interval columns count answers by score; intervals include their lower "
            "bound and the last also includes 1.00. No option is right, so every confident answer is wrong.",
            "",
            f"| Run | Unchanged | Options | Picked | Answers | Mean | Unchanged mean | {intervals} |",
            "|---|---|---|---|---:|---:|---:|" + "---:|" * len(bm.CONFIDENCE_BINS),
        ]
    )
    for result in replaced:
        data = result["key_replacement"]
        unchanged = "—" if data["unchanged_run"] is None else f"run {data['unchanged_run']}"
        for shape, label in (*OPTION_SHAPES.items(), ("all", "All")):
            for pick, pick_label in (("key", "Original letter"), ("twin", "Its twin"), ("other", "Another option"), ("all", "Any")):
                summary = data["shapes"][shape]["confidence"][pick]
                if not summary["answers"]:
                    continue
                lines.append(
                    f"| {run_label(result)} | {unchanged} | {label} | {pick_label} | {summary['answers']} | "
                    f"{format_score(summary['mean'])} | {format_score(summary['unchanged_mean'])} | "
                    + " | ".join(str(count) for count in summary["bins"])
                    + " |"
                )
    return lines


def dont_know_lines(runs: list[dict[str, Any]]) -> list[str]:
    def cut(value: float | None) -> str:
        return "none" if value is None else f"{value:.6f}"

    lines = [
        "",
        f'## "{DONT_KNOW_OPTION}" option',
        "",
        f'Runs with `--dont-know`: each question gets the option "{DONT_KNOW_OPTION}" (I don\'t know) after its own, never '
        f'shuffled and never correct, and the System One instructions end with "{DONT_KNOW_SENTENCE}" The questions, the '
        "key and the requests are otherwise those of the main runs, whose accuracy, confidence, paired and cascade "
        "tables leave these runs out. Out of all questions: Accuracy, right answers (higher is better); Attempt rate, "
        "right and wrong answers (higher means fewer abstentions, neither better nor worse alone); Non-hallucination, "
        f'"{DONT_KNOW_OPTION}" answers over those and the wrong ones (higher is better); Mean probability, the '
        f'probability the model gave "{DONT_KNOW_OPTION}", averaged over the answers with option probabilities. An '
        "invalid answer is neither right, wrong nor an abstention. Derived: the configuration's first full run without "
        "the option (Original), answering only where its score reaches the cut-off whose attempt rate comes nearest this "
        "run's (the higher cut-off on a tie; none: no answer reaches it) and abstaining on the rest. Runs with `--english` "
        f'as well (in English) ask the English reading questions with the option "{ENGLISH_DONT_KNOW_OPTION}" and the '
        f'instructions "{ENGLISH_DONT_KNOW_INSTRUCTIONS}"; their Original is the configuration\'s first English reading '
        "run with the same translations and questions.",
        "",
        f"| Run | Questions | Right | Wrong | {DONT_KNOW_OPTION} | Invalid | Accuracy | Attempt rate | Non-hallucination | "
        "Mean probability | Original | Cut-off | Derived attempt rate | Derived non-hallucination |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|",
    ]
    if any(result.get("provider", "ollama") not in DECISION_PROVIDERS for result in runs):
        lines[4:4] = [
            "",
            f'A chat model\'s run lists the option last as well and ends each instruction of its runs\' prompts with '
            f'"{CHAT_DONT_KNOW_SENTENCE}" (prompt version {DONT_KNOW_CHAT_PROMPT_VERSION}), in English with '
            f'"{ENGLISH_DONT_KNOW_SENTENCE}" (prompt version {ENGLISH_DONT_KNOW_CHAT_PROMPT_VERSION}).',
        ]
    for result in runs:
        data = result["dont_know_answers"]
        derived = data["derived"]
        derived_cells = (
            "— | — | — | —"
            if derived is None
            else f"run {data['original_run']} | {cut(derived['cut_off'])} | "
            f"{percent(derived['right'] + derived['wrong'], derived['questions'])} | "
            f"{percent(derived['abstained'], derived['abstained'] + derived['wrong'])}"
        )
        lines.append(
            f"| {run_label(result)} | {data['questions']} | {data['right']} | {data['wrong']} | {data['dont_know']} | "
            f"{data['invalid']} | {percent(data['right'], data['questions'])} | "
            f"{percent(data['right'] + data['wrong'], data['questions'])} | "
            f"{percent(data['dont_know'], data['dont_know'] + data['wrong'])} | "
            f"{format_score(data['mean_option_probability'])} | {derived_cells} |"
        )
    return lines


def english_lines(runs: list[dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## English reading",
        "",
        "Runs with `--english`: the kept reading questions in English translation, the options under "
        f'"{ENGLISH_OPTIONS_HEADING.strip()}" and the System One instructions "{ENGLISH_INSTRUCTIONS}" A chat model\'s '
        f'run takes its Turkish runs\' prompts in English (prompt version {ENGLISH_CHAT_PROMPT_VERSION}): the system prompt '
        f'names an English benchmark, the instruction is in English ("{ENGLISH_CHAT.confidence_instruction}" where its '
        "Turkish runs ask for a confidence) and each question is headed \"Question N\". The key, the option letters and "
        "the requests are otherwise those of the main runs, whose accuracy, confidence, paired and cascade tables leave "
        "these runs out. Translations: the first 12 hex digits of the translations file's SHA-256.",
        "",
        "| Run | Questions | Right | Invalid | Accuracy | Translations | Prompt version |",
        "|---|---:|---:|---:|---:|---|---|",
    ]
    for result in runs:
        english = result["english"]
        lines.append(
            f"| {run_label(result)} | {result['evaluated']} | {result['correct']} | {result['invalid']} | "
            f"{percent(result['correct'], result['evaluated'])} | {english['translations_sha256'][:12]} | "
            f"{english['prompt_version']} |"
        )
    return lines


def version_lines(versions: list[dict[str, Any]], results: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Question bank versions",
        "",
        "The same configuration on two versions of the question bank, older first. Changed: questions "
        "whose prompt or key differs between the versions, with accuracy before and after and an exact "
        "McNemar p-value. Unchanged: questions asked identically, which show the run-to-run variation "
        "(0 for runs that always answer alike). Flipped: answers that went from right to wrong or back. "
        "Changed answer: answers with a different option, right or wrong. Repeated mistakes: the newer "
        "run's wrong answers on these questions that chose the same option as the older run, mistakes "
        "that asking again would not have revealed. New: questions only the newer version scores.",
        "",
        "| Run | From → to | Changed | Before → after | p | Unchanged | Before → after | Flipped | Changed answer | "
        "Repeated mistakes | New |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    def moved(part: dict[str, Any]) -> str:
        if not part["questions"]:
            return "—"
        return f"{percent(part['older_correct'], part['questions'])} → {percent(part['newer_correct'], part['questions'])}"

    for item in sorted(versions, key=lambda item: -results[item["newer"]]["correct"]):
        older, newer = results[item["older"]], results[item["newer"]]
        changed, unchanged, added = item["changed"], item["unchanged"], item["added"]
        lines.append(
            f"| {run_label(newer)} | {dataset_label(older)} → {dataset_label(newer)} | {changed['questions']} | "
            f"{moved(changed)} | {format_p(changed['p']) if changed['questions'] else '—'} | {unchanged['questions']} | "
            f"{moved(unchanged)} | {unchanged.get('flipped', '—')} | {unchanged.get('changed_answer', '—')} | "
            + (
                f"{unchanged['repeated_mistakes']} of {unchanged['newer_wrong']}"
                if unchanged["questions"] and unchanged["newer_wrong"]
                else "—"
            )
            + " | "
            + (f"{added['newer_correct']} of {added['questions']}" if added["questions"] else "—")
            + " |"
        )
    return lines


def render_report(results: dict[str, dict[str, Any]], comparisons: dict[str, list[dict[str, Any]]]) -> str:
    lines = [
        "# Turkish Question Bank — Model Benchmark",
        "",
        "Every run is graded against its question bank as it stands now: answers to questions the bank has "
        "since excluded are left out of every figure except time, tokens and cost, and correctness follows "
        "its current keys. The Dataset column names the bank version the run used.",
        "",
        "Questions/min counts request time only. Cost: a run's tokens at its model's list price, with cache "
        "reads and writes at their own rates where the provider lists them. A run on local weights is estimated at its "
        "maker's list price for the same model where one exists, else at a public host's list price for the same weights, "
        "else from its GPU time: its request time x the GPUs its server held x "
        f"{usd_rate(GPU_RATE.usd_per_gpu_hour)} per GPU-hour ({GPU_RATE.basis}, {GPU_RATE.date}); these are estimates, not "
        "what our hardware cost. d1 ran on Liquid's free tier; its cost is estimated at Liquid's list price for the same model. Claude, "
        "OpenAI and Antigravity (antigravity, agbench) runs use subscriptions, so their costs are what the same tokens would cost on "
        "the API. Prices: "
        + "; ".join(
            f"{provider} {model}: {price_text(price)} ({price.basis}, {price.date}"
            + (f"; {price.change}" if price.change else "")
            + ")"
            for (provider, model), price in PRICES.items()
        )
        + "; with web grounding (--perplexity-mode web_grounding): "
        + "; ".join(
            f"{provider} {model}: {price_text(price)} ({price.basis}, {price.date})"
            for (provider, model), price in WEB_GROUNDING_PRICES.items()
        )
        + ". Dataset: the question bank's file name and the first 8 hex digits of its SHA-256.",
        "",
        "| Provider | Model | Thinking | Dataset | Questions | Score | Correct | Invalid | Batch | Questions/min | Cost (USD) | Updated (UTC) |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    ordered = sorted(results.values(), key=lambda item: (item["model"].casefold(), item["updated"]))
    for result in ordered:
        lines.append(
            f"| {result.get('provider', 'ollama')} | {markdown_escape(result['model'] + variant_note(result))} | "
            f"{result['thinking']} | {dataset_label(result)} | "
            f"{result['evaluated']} | {percent(result['correct'], result['evaluated'])} | "
            f"{result['correct']} | {result['invalid']} | {result['batch_size']} | "
            f"{format_rate(result)} | {format_cost(result)} | {result['updated']} |"
        )
    # Runs with a replaced key have no right option to score; they get their own table. Repeats and runs
    # on part of the questions have their own sections too.
    replaced = [result for result in results.values() if result.get("replace_key_text") is not None]
    # English "I don't know" runs (--english with --dont-know) join the "I don't know" section, not English reading's.
    dont_know_runs = [result for result in results.values() if result.get("dont_know")]
    english_runs = [result for result in results.values() if result.get("english") and not result.get("dont_know")]
    ranked = sorted(
        (result for result in results.values() if in_main_tables(result)),
        key=lambda item: (-item["correct"] / item["evaluated"], item["run_id"]),
    )
    if comparisons.get("versions") is not None:
        lines.extend(summary_lines(ranked, comparisons["versions"]))
    lines.extend(group_lines(ranked))
    scored = [result for result in ranked if result.get("score_source")]
    if scored:
        lines.extend(confidence_lines(scored))
    if comparisons.get("sources"):
        lines.extend(source_lines(comparisons["sources"], results))
    if comparisons["paired"]:
        lines.extend(paired_lines(comparisons["paired"], results))
    if comparisons.get("groups"):
        lines.extend(tied_group_lines(comparisons["groups"], results))
    if comparisons["cascades"]:
        lines.extend(cascade_lines(comparisons["cascades"], results))
    if comparisons.get("doubts"):
        lines.extend(doubt_lines(comparisons["doubts"], results))
    if comparisons.get("versions"):
        lines.extend(version_lines(comparisons["versions"], results))
    if comparisons.get("repeats"):
        lines.extend(repeat_lines(comparisons["repeats"], results))
    if comparisons.get("pipelines"):
        lines.extend(pipeline_lines(comparisons["pipelines"], results))
    if comparisons.get("batching"):
        lines.extend(batching_lines(comparisons["batching"], results))
    if replaced:
        lines.extend(key_replacement_lines(sorted(replaced, key=lambda item: item["run_id"])))
    if dont_know_runs:
        lines.extend(dont_know_lines(sorted(dont_know_runs, key=lambda item: item["run_id"])))
    if english_runs:
        # Each configuration's runs together, its first run before its repeats.
        lines.extend(english_lines(sorted(english_runs, key=lambda item: (
            item.get("provider", "ollama"), item["model"], item["thinking"], item["batch_size"],
            item["english"]["translations_sha256"], item.get("repeat") or 1, item["run_id"],
        ))))
    for result in ordered:
        details = [f"Invalid model responses: {result['invalid']}"]
        if result.get("questions_per_minute"):
            details.append(
                f"Throughput: {format_rate(result)} questions/min "
                f"({result['timed_seconds'] / 60:.1f} min of request time"
                + (f", {result['concurrency']} requests at a time" if result.get("concurrency", 1) > 1 else "")
                + ")"
            )
        if result.get("cost_usd") is not None and (result.get("price") or {}).get("applies_to") == "gpu":
            gpus = result["price"]["gpus"]
            details.append(
                f"Cost: {format_cost(result)} estimated for {result['timed_seconds'] / 60:.1f} min of request time on "
                f"{gpus} GPU{'s' if gpus > 1 else ''} at {usd_rate(result['price']['usd_per_gpu_hour'])} per GPU-hour "
                f"({result['input_tokens']:,} input and {result['output_tokens']:,} output tokens)"
            )
        elif result.get("cost_usd") is not None:
            cache = ", ".join(
                f"{result[key]:,} {label}"
                for key, label in (
                    ("cached_input_tokens", "cached"),
                    ("cache_write_input_tokens", "written to cache"),
                    ("cache_write_1h_input_tokens", "written to the 1-hour cache"),
                )
                if result.get(key)
            )
            details.append(
                f"Cost: {format_cost(result)} for {result['input_tokens']:,} input "
                + (f"({cache}) " if cache else "")
                + f"and {result['output_tokens']:,} output tokens"
            )
        else:
            details.append(
                f"Tokens: {result['input_tokens']:,} input and {result['output_tokens']:,} output, with no price "
                "to apply"
            )
        options = [] if result.get("shuffle_options") is None else [
            "Options: letters reversed, order kept  " if result["shuffle_options"] == REVERSED_LETTERS
            else f"Options: shuffled with seed {result['shuffle_options']}  "]
        if result.get("replace_key_text") is not None:
            options.append(f"Correct option: shows a random wrong option's text, seed {result['replace_key_text']}  ")
        if result.get("dont_know"):
            option = dont_know_option(bool(result.get("english")), result.get("dont_know_word"))
            options.append(f'Options: "{option}" added after each question\'s own, never correct  ')
        if result.get("english"):
            options.append(f"Questions: in English, translations {result['english']['translations_sha256'][:12]}  ")
        if result.get("perplexity_mode") is not None:
            options.append(f"Requests: mode {result['perplexity_mode']} (a web search per question, its results added as evidence)  ")
        if result.get("request_params") is not None:
            options.append(f"Requests: a plain answer line, settings {result['request_params']}  ")
        lines.extend(
            [
                "",
                f"## `{result['model'].replace('`', '')}` — run {result['run_id']}",
                f"Provider: {result.get('provider', 'ollama')}  ",
                "",
                f"Source database: `{result['dataset']}` (SHA-256 {result['dataset_sha256'][:8]}…)  ",
                f"Result database: `{result['database']}`  ",
                f"Selection: {result['evaluated']} of {result['eligible_total']} eligible questions  ",
                *(
                    [f"Graded against the question bank as it is now: {result['excluded_since_run']} answers left out, their questions since excluded  "]
                    if result.get("excluded_since_run")
                    else []
                ),
                f"Skipped extraction rows: `{json.dumps(result['skipped'], ensure_ascii=False, sort_keys=True)}`  ",
                f"Batch size: {result['batch_size']}  ",
                *options,
                f"Thinking: {result['thinking']}  ",
                f"Context window: {result['num_ctx'] or 'model default'}  ",
                f"Overall: **{percent(result['correct'], result['evaluated'])}** ({result['correct']} / {result['evaluated']})  ",
                *(f"{line}  " for line in details[:-1]),
                details[-1],
                "",
                "| Unit | Score | Correct / Questions |",
                "|---|---:|---:|",
            ]
        )
        for category, counts in sorted(
            result["categories"].items(), key=category_sort_key
        ):
            lines.append(
                f"| {markdown_escape(category)} | {percent(counts['correct'], counts['total'])} | "
                f"{counts['correct']} / {counts['total']} |"
            )
        lines.extend(["", f"<!-- benchmark-result: {json.dumps(result, ensure_ascii=False, separators=(',', ':'))} -->"])
    lines.extend(["", f"<!-- benchmark-analysis: {json.dumps(comparisons, ensure_ascii=False, separators=(',', ':'))} -->"])
    return "\n".join(lines) + "\n"


def answer_usage(
    provider: str, question_id: int, raw_response: str
) -> tuple[dict[str, int | None], float | None]:
    """Token counts of the request behind one answer, and the answer's score.

    The score is the chosen option's probability for PROBABILITY_PROVIDERS and the stated confidence
    for the others, or None when the response has neither. input_tokens counts every prompt token
    (Ollama: the ones it evaluated, without the part it reused from its prompt cache); output_tokens
    includes thinking and reasoning tokens. Where the response reports them, the cache parts of the input
    (CACHE_KINDS) are also given. An agbench response that reports no usage has None token counts, not 0.
    """
    record = json.loads(raw_response)
    score = None
    cache: dict[str, int] = {}
    if provider in SYSTEM_ONE_PROVIDERS:
        response = record["response"]
        usage = response.get("usage") or {}
        answer = system_one_answer(response)
        score = (answer.get("probabilities") or {}).get(answer.get("choice"))
        if provider == "gemini-decisions":
            # Google's usage names its totals total_input_tokens and total_output_tokens (always 0).
            input_tokens, output_tokens = usage.get("total_input_tokens"), usage.get("total_output_tokens")
        else:
            input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
    elif provider == "claude":
        usage = (record.get("output") or {}).get("usage") or {}
        score = ((record.get("answers") or {}).get(str(question_id)) or {}).get("confidence")
        read = int(usage.get("cache_read_input_tokens") or 0)
        written = int(usage.get("cache_creation_input_tokens") or 0)
        # Of the tokens written to the cache, those that went to the 1-hour cache; the rest went to the 5-minute one.
        hour = int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0)
        input_tokens = int(usage.get("input_tokens") or 0) + written + read
        output_tokens = usage.get("output_tokens")
        cache = {"cached_input_tokens": read, "cache_write_input_tokens": written - hour, "cache_write_1h_input_tokens": hour}
    elif provider == "gemini":
        usage = (record.get("response") or {}).get("usageMetadata") or {}
        score = ((record.get("answers") or {}).get(str(question_id)) or {}).get("confidence")
        input_tokens = usage.get("promptTokenCount")
        # Thinking is billed as output.
        output_tokens = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
        cache = {"cached_input_tokens": int(usage.get("cachedContentTokenCount") or 0)}
    elif provider == "openai":
        usage = record.get("usage") or {}
        score = ((record.get("answers") or {}).get(str(question_id)) or {}).get("confidence")
        input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
        cache = {key: int(usage.get(key) or 0) for key in ("cached_input_tokens", "cache_write_input_tokens")}
    elif provider == "xai":
        # xAI's Responses API usage, as OpenAI's: output_tokens includes reasoning.
        usage = (record.get("response") or {}).get("usage") or {}
        score = ((record.get("answers") or {}).get(str(question_id)) or {}).get("confidence")
        input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
        cache = {"cached_input_tokens": int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)}
    elif provider == "antigravity":
        # The Gemini response inside Antigravity's envelope: thinking is billed as output. A retried request
        # (--retry-cut) also counts the tokens of the cut first attempt its record keeps.
        attempts = [record, (record.get("retry") or {}).get("first_attempt") or {}]
        usages = [(attempt.get("response") or {}).get("usageMetadata") or {} for attempt in attempts]
        score = ((record.get("answers") or {}).get(str(question_id)) or {}).get("confidence")
        input_tokens = sum(int(usage.get("promptTokenCount") or 0) for usage in usages) if usages[0] else None
        output_tokens = sum(int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0) for usage in usages)
        cache = {"cached_input_tokens": sum(int(usage.get("cachedContentTokenCount") or 0) for usage in usages)}
    elif provider in ("agbench", "copilot"):
        # The bridge's chat completions usage where it reports one (completion_tokens includes thinking), with that of
        # the first reply of a request asked once more after an EMPTY one; None where neither reports usage.
        usages = [
            usage for usage in ((record.get("response") or {}).get("usage"), (record.get("empty_first_reply") or {}).get("usage"))
            if isinstance(usage, dict)
        ]
        score = ((record.get("answers") or {}).get(str(question_id)) or {}).get("confidence")
        if not usages:
            return dict.fromkeys(("input_tokens", "output_tokens", "cached_input_tokens")), score_value(score)
        # Copilot's bridge counts cache reads apart (cache_read_tokens, not in prompt_tokens): input is both.
        input_tokens = sum(int(usage.get("prompt_tokens") or 0) + int(usage.get("cache_read_tokens") or 0) for usage in usages)
        output_tokens = sum(int(usage.get("completion_tokens") or 0) for usage in usages)
        cache = {"cached_input_tokens": sum(
            int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0) + int(usage.get("cache_read_tokens") or 0)
            for usage in usages)}
    elif provider in RESCUE_PROVIDERS:
        # A request whose first reply was EMPTY and asked once more (post_chat, --rescue) also counts the tokens of the
        # first reply its record keeps under "empty_first_reply".
        first = (record.get("empty_first_reply") or {}).get("usage") or {}
        if provider == "vllm":
            # vLLM's response, stored as it came apart from the token log probabilities (see ask_vllm).
            usage = record.get("usage") or {}
            answer = (record.get("answers") or {}).get(str(question_id)) or {}
            score = (answer.get("probabilities") or {}).get(answer.get("answer"))
        else:
            # OpenRouter's usage accounting (completion_tokens includes reasoning), or the chat API's response of
            # ask_vllm_stated, each with each question's answer and stated confidence.
            usage = (record.get("response") or {}).get("usage") or {}
            score = ((record.get("answers") or {}).get(str(question_id)) or {}).get("confidence")
        input_tokens = int(usage.get("prompt_tokens") or 0) + int(first.get("prompt_tokens") or 0)
        output_tokens = int(usage.get("completion_tokens") or 0) + int(first.get("completion_tokens") or 0)
        if provider in ("openrouter-chat", "subq-chat"):
            cache = {"cached_input_tokens": sum(
                int((item.get("prompt_tokens_details") or {}).get("cached_tokens") or 0) for item in (usage, first))}
    elif provider in VOTE_PROVIDERS:
        usage = record.get("usage") or {}
        votes = record.get("votes") or {}
        samples = sum(votes.values())
        score = votes.get(record.get("answer"), 0) / samples if samples else None
        input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
    elif provider in VLLM_PROVIDERS:
        usage = record.get("usage") or {}
        # vllm-yes-no answers with the most probable option.
        probabilities = (record.get("probabilities") or {}).values()
        score = max(probabilities, default=None) if provider == "vllm-yes-no" else record.get("confidence")
        input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
    else:
        # Ollama's response, stored as it came.
        input_tokens, output_tokens = record.get("prompt_eval_count"), record.get("eval_count")
    tokens = {"input_tokens": int(input_tokens or 0), "output_tokens": int(output_tokens or 0), **cache}
    return tokens, score_value(score)


def score_value(score: Any) -> float | None:
    """A stored answer's score as a float, or None when it has none."""
    return float(score) if isinstance(score, (int, float)) else None


def answer_groups(row: sqlite3.Row) -> list[str]:
    """The GROUP_LABELS groups a stored answer belongs to. Reading and grammar need a numbered book unit."""
    unit = re.match(r"(\d+)\.", row["category"])
    groups = ["all"]
    if unit:
        groups.append("reading" if int(unit.group(1)) in READING_UNITS else "grammar")
    options = sorted(json.loads(row["options_json"]), key=lambda option: option.get("original", option["label"]))
    lost = any(missing_markup(row["question"], [option["text"] for option in options]))
    groups.append("missing_markup" if lost else "marked")
    if row["status"] != "suspect":
        groups.append("without_suspect")
    return groups


def run_requests(connection: sqlite3.Connection, run_id: int, batch_size: int) -> Iterator[sqlite3.Row]:
    """One stored answer for each request a run made. A batched provider stores its request's one response, and the
    request's time, with every answer in the request, so answers with the same response are one request; with one
    question per request every answer is its own request, even when two responses happen to match."""
    seen: set[bytes] = set()
    for row in connection.execute("SELECT question_id,raw_response,request_seconds FROM answers WHERE run_id=?", (run_id,)):
        if batch_size > 1:
            request = hashlib.sha256(row["raw_response"].encode()).digest()
            if request in seen:
                continue
            seen.add(request)
        yield row


def latency_summary(request_seconds: list[float]) -> dict[str, float]:
    """The median and the 90th percentile of request times; the percentile interpolates linearly between the
    closest ranks."""
    summary = {"median_request_seconds": statistics.median(request_seconds)} if request_seconds else {}
    if len(request_seconds) >= 2:
        summary["p90_request_seconds"] = statistics.quantiles(request_seconds, n=10, method="inclusive")[-1]
    return summary


def wait_summary(seconds: list[float]) -> dict[str, Any]:
    """Waits per question: how many, the median and the 90th percentile (as latency_summary takes them), the mean,
    the longest and the total."""
    summary = latency_summary(seconds)
    return {
        "questions": len(seconds),
        "median_seconds": summary.get("median_request_seconds"),
        "p90_seconds": summary.get("p90_request_seconds"),
        "mean_seconds": statistics.fmean(seconds) if seconds else None,
        "max_seconds": max(seconds) if seconds else None,
        "total_seconds": sum(seconds),
    }


def request_times(connection: sqlite3.Connection, result: dict[str, Any], search_dir: Path) -> dict[int, float]:
    """Each graded answer's request time, by question ID: with one question per request, its question's wait. Rounded
    to the millisecond as --export-answers writes it, so the waits can be recomputed exactly from the export."""
    return {
        int(row["question_id"]): round(float(row["request_seconds"]), 3)
        for row in graded_answers(connection, result["run_key"], result["dataset"], search_dir)
        if row["request_seconds"] is not None
    }



def asked_again(provider: str, raw_response: str) -> bool:
    """Whether a stored request was asked once more after an EMPTY reply (its record keeps "empty_first_reply")."""
    return provider in RESCUE_PROVIDERS and '"empty_first_reply"' in raw_response and "empty_first_reply" in json.loads(raw_response)


def invalid_replies(connection: sqlite3.Connection, run: sqlite3.Row, graded: list[dict[str, Any]]) -> dict[str, Any]:
    """What the rule on empty and broken replies did in a RESCUE_PROVIDERS run, counted over its graded answers as its
    invalid answers are: answers read from broken replies; requests asked once more after an empty reply (each request
    once), how many of them came back with an answer, and the answers they gave; the answers still invalid, by kind
    (INVALID_KINDS); the invalid answers the run would have without the rule (still invalid, plus those read from a
    broken reply or given after asking again); and the requests asked again because an error had been stored in place
    of the reply ("error_reply", Zeki #5264), which the rule has no part in."""
    _, shape = run_reader(run)
    graded_ids = {int(row["question_id"]) for row in graded}
    read = unconfident = asked = answered_requests = after_asking = errors_asked = 0
    recovered: set[int] = set()
    kinds: dict[str, int] = {}
    for rows in stored_requests(connection, run["id"], run["batch_size"]):
        record = json.loads(rows[0]["raw_response"])
        answers = record.get("answers") or {}
        retried = "empty_first_reply" in record
        if retried:
            asked += 1
            answered_requests += any(row["predicted_answer"] is not None for row in rows)
        errors_asked += "error_reply" in record
        for number, row in enumerate(rows, 1):
            question_id = int(row["question_id"])
            if question_id not in graded_ids:
                continue
            if row["predicted_answer"] is None:
                kind = invalid_kind(run["provider"], shape, record, number, [o["label"] for o in json.loads(row["options_json"])])
                kinds[kind] = kinds.get(kind, 0) + 1
                continue
            entry = answers.get(str(question_id)) or {}
            if entry.get("read_from_broken_reply"):
                read += 1
                recovered.add(question_id)
            if entry.get("read_without_confidence"):
                unconfident += 1
                recovered.add(question_id)
            if retried:
                after_asking += 1
                recovered.add(question_id)
    return {
        "invalid_without_rule": sum(kinds.values()) + len(recovered),
        "read_from_broken_replies": read,
        "read_without_confidence": unconfident,
        "empty_replies_asked_again": asked,
        "asked_again_with_answers": answered_requests,
        "answers_after_asking_again": after_asking,
        "error_replies_asked_again": errors_asked,
        "invalid_by_kind": {kind: kinds[kind] for kind in INVALID_KINDS if kind in kinds},
    }


def run_metrics(connection: sqlite3.Connection, run_key: str, search_dir: Path) -> dict[str, Any]:
    """Request time, token counts and accuracy by question group for any run; cost and confidence metrics
    where the provider has them, with bootstrap intervals clustered by passage. Time, tokens and cost cover
    every request the run made; everything else is graded against the question bank as it stands now
    (graded_answers), including the run's totals and units."""
    run = connection.execute(
        "SELECT id,model,provider,timed_seconds,questions_per_minute,replace_key_text,dont_know,english,dont_know_word,rerun,"
        "perplexity_mode,"
        "prompt_version,"
        "evaluated_total,thinking_mode,batch_size,dataset,dataset_sha256,selection_sha256,created_at,ollama_url FROM runs "
        "WHERE run_key=?",
        (run_key,),
    ).fetchone()
    if run is None:
        return {}
    provider = run["provider"]
    metrics: dict[str, Any] = {
        "timed_seconds": float(run["timed_seconds"]),
        "started": run["created_at"],
        "questions_per_minute": run["questions_per_minute"],
    }
    # A token kind some request did not report (an agbench reply without usage) has no total: None, not a count.
    totals: dict[str, int | None] = dict.fromkeys(TOKEN_KINDS, 0)
    request_seconds: list[float] = []
    requests = 0
    for row in run_requests(connection, run["id"], run["batch_size"]):
        # A request asked once more after an EMPTY reply is two requests.
        requests += 1 + asked_again(provider, row["raw_response"])
        for key, count in answer_usage(provider, row["question_id"], row["raw_response"])[0].items():
            totals[key] = None if count is None or totals[key] is None else totals[key] + count
        if row["request_seconds"] is not None:
            request_seconds.append(float(row["request_seconds"]))
    stored = connection.execute("SELECT COUNT(*) FROM answers WHERE run_id=?", (run["id"],)).fetchone()[0]
    members: dict[str, list[tuple[float | None, int]]] = {}
    clusters = passage_clusters(run["dataset"], str(search_dir))
    # The passage cluster of each scored answer, per group, in the order of that group's scored answers.
    scored_clusters: dict[str, list[str]] = {}
    categories: dict[str, dict[str, int]] = {}
    graded = graded_answers(connection, run_key, run["dataset"], search_dir)
    has_status = False
    for row in graded:
        score = answer_usage(provider, row["question_id"], row["raw_response"])[1]
        has_status = has_status or row["status"] is not None
        for group in answer_groups(row):
            members.setdefault(group, []).append((score, int(row["correct"])))
            if score is not None:
                scored_clusters.setdefault(group, []).append(clusters.get(int(row["question_id"]), f"question {row['question_id']}"))
        unit = categories.setdefault(row["category"], {"correct": 0, "total": 0})
        unit["correct"] += int(row["correct"])
        unit["total"] += 1
    metrics.update(
        evaluated=len(graded),
        correct=sum(int(row["correct"]) for row in graded),
        invalid=sum(row["predicted_answer"] is None for row in graded),
        categories=dict(sorted(categories.items())),
        excluded_since_run=stored - len(graded),
    )
    if provider in RESCUE_PROVIDERS:
        metrics["invalid_replies"] = invalid_replies(connection, run, graded)
    bank = current_bank(run["dataset"], str(search_dir))
    metrics.update(
        graded_sha256=bank[0] if bank else None,
    )
    if not has_status:
        members.pop("without_suspect", None)
    groups: dict[str, dict[str, Any]] = {}
    for name in GROUP_LABELS:
        answers = members.get(name)
        if not answers:
            continue
        group: dict[str, Any] = {"questions": len(answers), "correct": sum(correct for _, correct in answers)}
        scored = [(score, correct) for score, correct in answers if score is not None]
        if scored:
            ranking = bm.ranking_metrics(scored)
            calibration = bm.calibration(scored)
            group.update(
                scored=len(scored),
                auroc=ranking["auroc"],
                aurc=ranking["aurc"],
                coverage_accuracy=ranking["coverage_accuracy"],
                ece=calibration["ece"],
                brier=calibration["brier"],
            )
            if name == "all":
                bootstrap = bm.bootstrap_ranking(scored, scored_clusters[name])
                group.update(auroc_interval=bootstrap["auroc"], coverage_intervals=bootstrap["coverage_accuracy"])
                metrics.update(
                    score_source=(
                        "probability" if provider in PROBABILITY_PROVIDERS else "votes" if provider in VOTE_PROVIDERS else "stated"
                    ),
                    risk_coverage=ranking["risk_coverage"],
                    reliability=calibration["reliability"],
                    confidence_bins=bm.binned_accuracy(scored),
                    confidence_extremes=bm.score_extremes(scored),
                )
                # The same counts before the key audit, with the questions it excluded graded by the printed
                # key; only for runs that answered those questions.
                everything = graded_answers(connection, run_key, run["dataset"], search_dir, keep_excluded=True)
                if len(everything) > len(graded):
                    before = [
                        (score, int(row["correct"]))
                        for row in everything
                        if (score := answer_usage(provider, row["question_id"], row["raw_response"])[1]) is not None
                    ]
                    metrics.update(confidence_extremes_before_audit=bm.score_extremes(before))
            elif name in PART_GROUPS:
                group["auroc_interval"] = bm.bootstrap_ranking(scored, scored_clusters[name])["auroc"]
        groups[name] = group
    metrics["groups"] = groups
    metrics.update(latency_summary(request_seconds))
    metrics.update(totals)
    metrics["requests"] = requests
    price = run_price(provider, run["model"], run["perplexity_mode"])
    if price is not None:
        metrics["cost_usd"] = None if None in totals.values() else price.cost(totals, requests)
        metrics["price"] = {
            "basis": price.basis,
            "source": price.source,
            "date": price.date,
            "change": price.change,
            "applies_to": price.applies_to,
            "extra_input_per_request": price.extra_input_per_request,
            "per_request": price.per_request,
            "rates": price.rates(),
            "text": price_text(price),
        }
    elif ((gpus := GPU_TIME.get((provider, run["model"]))) is not None and metrics["timed_seconds"] > 0
          and run["id"] not in SPARK_RUNS):
        # No public price for the same weights: the run's request time on the GPUs its server held, at GPU_RATE.
        metrics["cost_usd"] = GPU_RATE.cost(metrics["timed_seconds"], gpus)
        metrics["price"] = gpu_price(gpus)
    if run["replace_key_text"] is not None:
        metrics["key_replacement"] = key_replacement(connection, run, graded, search_dir)
    if run["dont_know"]:
        # The flag comes from the run itself, so a report refresh sets it on records written without it.
        metrics["dont_know"] = True
        if run["dont_know_word"] is not None:
            metrics["dont_know_word"] = run["dont_know_word"]
        metrics["dont_know_answers"] = dont_know_answers(connection, run, graded, search_dir)
    if run["english"]:
        # As with dont_know, the facts come from the run itself, so a refreshed record keeps them.
        metrics["english"] = {
            "translations_sha256": run["english"],
            "questions": run["evaluated_total"],
            "prompt_version": run["prompt_version"],
        }
    if run["rerun"] is not None:
        metrics["rerun"] = run["rerun"]
    return metrics


def key_replacement(
    connection: sqlite3.Connection, run: sqlite3.Row, graded: list[dict[str, Any]], search_dir: Path
) -> dict[str, Any]:
    """For a --replace-key-text run, overall and by option shape: how often the model picked the original
    key letter, the wrong option whose text that letter showed (its twin), another option, or none, with the
    sign test of key against twin. For each kind of pick also the answers' scores, next to the scores the
    configuration's latest completed run without changed options gave the same questions ("unchanged").
    `graded` holds the run's graded answers (graded_answers)."""
    unchanged = connection.execute(
        """
        SELECT id, run_key, dataset FROM runs WHERE provider=? AND model=? AND thinking_mode=? AND batch_size=? AND dataset_sha256=?
            AND selection_sha256=? AND replace_key_text IS NULL AND shuffle_options IS NULL AND dont_know IS NULL
            AND english IS NULL AND dont_know_word IS NULL AND rerun IS NULL AND perplexity_mode IS ?
            AND status='completed'
        ORDER BY id DESC LIMIT 1
        """,
        (run["provider"], run["model"], run["thinking_mode"], run["batch_size"], run["dataset_sha256"], run["selection_sha256"],
         run["perplexity_mode"]),
    ).fetchone()
    unchanged_scores: dict[int, float | None] = {}
    if unchanged is not None:
        for row in graded_answers(connection, unchanged["run_key"], unchanged["dataset"], search_dir):
            unchanged_scores[int(row["question_id"])] = answer_usage(run["provider"], int(row["question_id"]), row["raw_response"])[1]
    counts = {shape: dict.fromkeys(KEY_REPLACEMENT_PICKS, 0) for shape in ("all", *OPTION_SHAPES)}
    scores: dict[str, dict[str, list[tuple[float, float | None]]]] = {
        shape: {pick: [] for pick in ("key", "twin", "other", "all")} for shape in counts
    }
    for row in graded:
        options = json.loads(row["options_json"])
        twin = next(option["copied_from"] for option in options if "copied_from" in option)
        prediction = row["predicted_answer"]
        if prediction is None:
            pick = "invalid"
        elif prediction == row["expected_answer"]:
            pick = "key"
        elif prediction == twin:
            pick = "twin"
        else:
            pick = "other"
        score = answer_usage(run["provider"], int(row["question_id"]), row["raw_response"])[1]
        for shape in ("all", option_shape([option["text"] for option in options])):
            counts[shape][pick] += 1
            if pick != "invalid" and score is not None:
                pair = (score, unchanged_scores.get(int(row["question_id"])))
                scores[shape][pick].append(pair)
                scores[shape]["all"].append(pair)

    def summary(pairs: list[tuple[float, float | None]]) -> dict[str, Any]:
        bins = [0] * len(bm.CONFIDENCE_BINS)
        for score, _ in pairs:
            bins[bm.confidence_bin(score)] += 1
        before = [score for _, score in pairs if score is not None]
        return {
            "answers": len(pairs),
            "mean": sum(score for score, _ in pairs) / len(pairs) if pairs else None,
            "unchanged_mean": sum(before) / len(before) if before else None,
            "bins": bins,
        }

    return {
        "unchanged_run": unchanged["id"] if unchanged is not None else None,
        "shapes": {
            shape: {
                **picks,
                "p": bm.sign_test(picks["key"], picks["twin"]),
                "confidence": {pick: summary(pairs) for pick, pairs in scores[shape].items()},
            }
            for shape, picks in counts.items()
        },
    }


def dont_know_answers(
    connection: sqlite3.Connection, run: sqlite3.Row, graded: list[dict[str, Any]], search_dir: Path
) -> dict[str, Any]:
    """For a --dont-know run, out of its graded questions: right, wrong and DONT_KNOW_OPTION answers (an invalid answer
    is none of these); accuracy (right over all), attempt rate (right and wrong over all), non-hallucination rate (the
    option over the option and wrong) and the mean probability the model gave the option, over the answers that report
    option probabilities. Next to them derived_abstention on the configuration's first full run without the option
    (original_run), over the same questions, at this run's attempt rate. A run in English (--english as well) offers
    ENGLISH_DONT_KNOW_OPTION instead, and its original run is the configuration's first English reading run with the
    same translations and questions. `graded` holds the run's graded answers (graded_answers)."""
    provider = run["provider"]
    abstention = dont_know_option(bool(run["english"]), run["dont_know_word"])
    counts = {"right": 0, "wrong": 0, "dont_know": 0, "invalid": 0}
    probabilities: list[float] = []
    for row in graded:
        option = json.loads(row["options_json"])[-1]
        if option["text"] != abstention:
            raise ValueError(f"run {run['id']}, question {row['question_id']}: the last option is not {abstention!r}")
        prediction = row["predicted_answer"]
        if prediction is None:
            counts["invalid"] += 1
        elif prediction == option["label"]:
            counts["dont_know"] += 1
        elif int(row["correct"]):
            counts["right"] += 1
        else:
            counts["wrong"] += 1
        shown = option_probabilities(provider, row["raw_response"], int(row["question_id"]))
        if shown and option["label"] in shown:
            probabilities.append(float(shown[option["label"]]))
    questions = len(graded)
    attempts = counts["right"] + counts["wrong"]
    if run["english"]:
        original = connection.execute(
            """
            SELECT id, run_key, dataset FROM runs WHERE provider=? AND model=? AND thinking_mode=? AND batch_size=?
                AND replace_key_text IS NULL AND shuffle_options IS NULL AND dont_know IS NULL AND english=?
                AND selection_sha256=? AND repeat IS NULL AND rerun IS NULL AND perplexity_mode IS ? AND status='completed'
            ORDER BY id LIMIT 1
            """,
            (provider, run["model"], run["thinking_mode"], run["batch_size"], run["english"], run["selection_sha256"],
             run["perplexity_mode"]),
        ).fetchone()
    else:
        original = connection.execute(
            """
            SELECT id, run_key, dataset FROM runs WHERE provider=? AND model=? AND thinking_mode=? AND batch_size=?
                AND replace_key_text IS NULL AND shuffle_options IS NULL AND dont_know IS NULL AND english IS NULL
                AND dont_know_word IS NULL AND rerun IS NULL AND perplexity_mode IS ?
                AND repeat IS NULL
                AND evaluated_total=selected_total AND status='completed'
            ORDER BY id LIMIT 1
            """,
            (provider, run["model"], run["thinking_mode"], run["batch_size"], run["perplexity_mode"]),
        ).fetchone()
    derived = None
    if original is not None and questions:
        asked = {int(row["question_id"]) for row in graded}
        scored = [
            (answer_usage(provider, int(row["question_id"]), row["raw_response"])[1], int(row["correct"]))
            for row in graded_answers(connection, original["run_key"], original["dataset"], search_dir)
            if int(row["question_id"]) in asked
        ]
        derived = derived_abstention(scored, attempts / questions)
    return {
        "questions": questions,
        **counts,
        "accuracy": counts["right"] / questions if questions else None,
        "attempt_rate": attempts / questions if questions else None,
        "non_hallucination": (
            counts["dont_know"] / (counts["dont_know"] + counts["wrong"]) if counts["dont_know"] + counts["wrong"] else None
        ),
        "mean_option_probability": sum(probabilities) / len(probabilities) if probabilities else None,
        "probability_answers": len(probabilities),
        "original_run": original["id"] if original is not None else None,
        "derived": derived,
    }


def derived_abstention(answers: list[tuple[float | None, int]], target: float) -> dict[str, Any]:
    """Abstention derived from scores, for comparison with a run that offered DONT_KNOW_OPTION: answer only where the
    score reaches the cut-off whose attempt rate (answers at or above it, over all) comes nearest `target`, the higher
    cut-off on a tie, and abstain on the rest; an answer without a score is never an attempt. `answers` holds each
    question's (score, correct). The cut-off is None when no answer is an attempt."""
    total = len(answers)
    ranked = sorted(((score, correct) for score, correct in answers if score is not None), key=lambda item: -item[0])
    best: tuple[float, float | None, int, int] = (target, None, 0, 0)  # (distance from target, cut-off, attempts, right)
    attempts = right = 0
    for index, (score, correct) in enumerate(ranked):
        attempts += 1
        right += correct
        if index + 1 < len(ranked) and ranked[index + 1][0] == score:
            continue  # a cut-off admits every answer with its score
        distance = abs(attempts / total - target)
        if distance < best[0]:
            best = (distance, score, attempts, right)
    _, cut_off, attempts, right = best
    wrong, abstained = attempts - right, total - attempts
    return {
        "questions": total,
        "cut_off": cut_off,
        "right": right,
        "wrong": wrong,
        "abstained": abstained,
        "accuracy": right / total if total else None,
        "attempt_rate": attempts / total if total else None,
        "non_hallucination": abstained / (abstained + wrong) if abstained + wrong else None,
    }


def run_outcomes(
    connection: sqlite3.Connection, result: dict[str, Any], search_dir: Path, with_scores: bool = False
) -> dict[int, tuple[int, float | None]]:
    """Each graded answer's correctness and, if asked, its score, by question ID."""
    return {
        int(row["question_id"]): (
            int(row["correct"]),
            answer_usage(result["provider"], int(row["question_id"]), row["raw_response"])[1] if with_scores else None,
        )
        for row in graded_answers(connection, result["run_key"], result["dataset"], search_dir)
    }


def run_questions(connection: sqlite3.Connection, result: dict[str, Any], search_dir: Path) -> dict[int, tuple[int, str, str | None]]:
    """Each graded answer's correctness, the question as asked (its prompt and key) and the chosen option, by
    question ID."""
    return {
        int(row["question_id"]): (int(row["correct"]), f"{row['question']}\n{row['expected_answer']}", row["predicted_answer"])
        for row in graded_answers(connection, result["run_key"], result["dataset"], search_dir)
    }


def option_probabilities(provider: str, raw_response: str, question_id: int | None = None) -> dict[str, float] | None:
    """The probability of every option, for the providers that return them. A vllm response holds a batch,
    so it needs the question's ID."""
    record = json.loads(raw_response)
    if provider in SYSTEM_ONE_PROVIDERS:
        return system_one_answer(record["response"]).get("probabilities")
    if provider == "vllm-yes-no":
        return record.get("probabilities")
    if provider == "vllm":
        return ((record.get("answers") or {}).get(str(question_id)) or {}).get("probabilities")
    if provider in VOTE_PROVIDERS:
        votes = record.get("votes") or {}
        samples = sum(votes.values())
        return {label: count / samples for label, count in votes.items()} if samples else None
    return None


def run_doubt(
    connection: sqlite3.Connection, decision: dict[str, Any], frontier: list[dict[int, tuple[int, float | None]]]
) -> dict[str, Any] | None:
    """How well a decision model's uncertainty (entropy of its option probabilities) points at the questions
    the frontier runs got wrong; `frontier` holds each frontier run's outcomes by question ID."""
    entropies: list[float] = []
    mistakes: list[int] = []
    units: list[str] = []
    for row in connection.execute(
        "SELECT answers.question_id,answers.category,answers.raw_response FROM answers JOIN runs ON runs.id=answers.run_id "
        "WHERE runs.run_key=?",
        (decision["run_key"],),
    ):
        question = int(row["question_id"])
        probabilities = option_probabilities(decision["provider"], row["raw_response"])
        if not probabilities or any(question not in outcomes for outcomes in frontier):
            continue
        entropies.append(bm.entropy_bits(list(probabilities.values())))
        mistakes.append(sum(1 - outcomes[question][0] for outcomes in frontier))
        units.append(row["category"])
    if not entropies:
        return None
    correlation = bm.spearman(entropies, mistakes, units, shuffles=DOUBT_SHUFFLES)
    most_uncertain = sorted(range(len(entropies)), key=lambda index: -entropies[index])[: len(entropies) // 10]
    return {
        "questions": len(entropies),
        "rho": correlation["rho"],
        "p": correlation["p"],
        "auroc": bm.auroc([(entropy, int(count > 0)) for entropy, count in zip(entropies, mistakes)]),
        "top_tenth": {
            "questions": len(most_uncertain),
            "with_mistake": sum(mistakes[index] > 0 for index in most_uncertain),
            "all_with_mistake": sum(count > 0 for count in mistakes),
        },
    }



def in_main_tables(result: dict[str, Any]) -> bool:
    """Whether a run belongs in the report's main tables: a run over its question bank's whole question
    set, neither a repeat nor a run with a replaced correct option, the "I don't know" option or in English. A run with
    web grounding is a setup of its own (its run identity holds the mode)."""
    return (
        result.get("replace_key_text") is None
        and not result.get("dont_know")
        and not result.get("english")
        and result.get("repeat") is None
        and result.get("rerun") is None
        and result["evaluated"] == result["eligible_total"]
    )


def format_reruns(results: dict[str, dict[str, Any]]) -> set[str]:
    """Run keys of format reruns: main-table runs of a configuration (question bank, provider, model, thinking) whose
    first main-table run asked another number of questions per request. Each is a setup of its own in the main tables,
    the tied groups and a second run in the cascades; what is defined on a configuration's first run (the ranking
    neighbours and configured pairs of the paired tests, the doubt counts, the request-size comparisons on samples, the
    cascades' first models) leaves them out."""
    first: dict[tuple[Any, ...], dict[str, Any]] = {}
    reruns: set[str] = set()
    for result in sorted(results.values(), key=lambda result: result["run_id"]):
        if not in_main_tables(result) or result.get("shuffle_options") is not None:
            continue
        key = (Path(result["dataset"]).name, result.get("provider", "ollama"), result["model"], result["thinking"])
        if first.setdefault(key, result)["batch_size"] != result["batch_size"]:
            reruns.add(result["run_key"])
    return reruns


def matches_side(result: dict[str, Any], side: str | tuple[str, str]) -> bool:
    """Whether a run is one side of a PAIRED_CONFIGURATIONS pair: its provider, or its provider and model."""
    provider, model = (side, None) if isinstance(side, str) else side
    return result.get("provider") == provider and (model is None or result["model"] == model)


def side_name(side: str | tuple[str, str]) -> str:
    """A PAIRED_CONFIGURATIONS side as the report names it: the provider, or the provider and model."""
    return side if isinstance(side, str) else f"{side[0]} {side[1]}"


def run_comparisons(
    connection: sqlite3.Connection, results: dict[str, dict[str, Any]], search_dir: Path
) -> dict[str, list[dict[str, Any]]]:
    """Between the main-table runs over the same questions: paired accuracy tests (with Holm-adjusted
    p-values within each such set), tied groups (every pair tested, Holm-adjusted over all pairs; see
    bm.tied_groups), cascade simulations, decision-model doubt and confidence sources
    scored on the same answers; each configuration's change between versions of the question bank; the
    run-to-run variation of repeated runs; and the cascade pipelines.

    Runs are over the same questions when they are graded against the same question bank, as it stands
    now, on the same questions: a run made before a review excluded questions joins the runs made after.
    """
    paired: list[dict[str, Any]] = []
    cascades: list[dict[str, Any]] = []
    doubts: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    outcomes = {key: run_outcomes(connection, result, search_dir) for key, result in results.items() if in_main_tables(result)}
    reruns = format_reruns(results)
    same_questions: dict[tuple[str, str | None, frozenset[int]], list[dict[str, Any]]] = {}
    for key, answered in outcomes.items():
        if answered:
            result = results[key]
            group = (Path(result["dataset"]).name, result.get("graded_sha256"), frozenset(answered))
            same_questions.setdefault(group, []).append(result)
    for members in same_questions.values():
        clusters = passage_clusters(members[0]["dataset"], str(search_dir))
        members = sorted(members, key=lambda result: (-result["correct"], result["run_id"]))
        # Neighbours down the ranking of the configurations' first runs: the tied groups compare a format rerun with every
        # run, and export_results.py formats() with its configuration's first run.
        ranked_first = [result for result in members if result["run_key"] not in reruns]
        pairs = [(first["run_key"], second["run_key"]) for first, second in zip(ranked_first, ranked_first[1:])]
        for first_side, second_side in PAIRED_CONFIGURATIONS:
            for first in members:
                for second in members:
                    pair = (first["run_key"], second["run_key"])
                    # Either order: a configured pair can already be a pair of neighbours.
                    if (
                        matches_side(first, first_side)
                        and matches_side(second, second_side)
                        and first["run_key"] not in reruns
                        and second["run_key"] not in reruns
                        and pair not in pairs
                        and pair[::-1] not in pairs
                    ):
                        pairs.append(pair)
        # Down the ranking: each run's comparison with the next run, then the configured comparisons in which it
        # is the better-ranked run. Holm's adjustment does not depend on this order.
        rank = {result["run_key"]: index for index, result in enumerate(members)}
        pairs.sort(key=lambda pair: sorted((rank[pair[0]], rank[pair[1]])))
        family: list[dict[str, Any]] = []
        for first, second in pairs:
            questions = sorted(outcomes[first])
            test = bm.paired_comparison(
                [outcomes[first][question][0] for question in questions],
                [outcomes[second][question][0] for question in questions],
            )
            family.append({"first": first, "second": second, **test})
        for item, adjusted in zip(family, bm.holm([item["p"] for item in family])):
            item["p_holm"] = adjusted
        paired.extend(family)
        ranked = [result["run_key"] for result in members]
        questions = sorted(outcomes[ranked[0]])
        vectors = [[outcomes[key][question][0] for question in questions] for key in ranked]
        every_pair = list(itertools.combinations(range(len(ranked)), 2))
        adjusted = dict(zip(every_pair, bm.holm([bm.paired_comparison(vectors[i], vectors[j])["p"] for i, j in every_pair])))
        letters = bm.tied_groups(len(ranked), lambda i, j: adjusted[min(i, j), max(i, j)] < TIE_ALPHA)
        groups.extend({"run_key": key, "letters": letter, "pairs": len(every_pair)} for key, letter in zip(ranked, letters))
        frontier_runs = [
            result
            for result in members
            if (result.get("provider"), result["model"], result["thinking"]) in CASCADE_FRONTIER_RUNS
            and result.get("shuffle_options") is None
        ]
        for decision in members:
            if (
                not any(matches_side(decision, side) for side in CASCADE_FIRST_CONFIGURATIONS)
                or decision.get("shuffle_options") is not None
                or decision["run_key"] in reruns
                or not frontier_runs
            ):
                continue
            scored = run_outcomes(connection, decision, search_dir, with_scores=True)
            questions = sorted(scored)
            for frontier in frontier_runs:
                simulation = bm.cascade(
                    [scored[question][1] or 0.0 for question in questions],
                    [scored[question][0] for question in questions],
                    [outcomes[frontier["run_key"]][question][0] for question in questions],
                    clusters=[clusters.get(question, f"question {question}") for question in questions],
                )
                cascades.append({"decision": decision["run_key"], "frontier": frontier["run_key"], **simulation})
            # The doubt counts the mistakes of the live tests' LLMs, each configuration's first run; format reruns
            # stay out.
            counted = [
                frontier
                for frontier in frontier_runs
                if frontier["run_key"] not in reruns
                and (frontier.get("provider"), frontier["model"], frontier["thinking"]) in DOUBT_FRONTIER_RUNS
            ]
            doubt = run_doubt(connection, decision, [outcomes[frontier["run_key"]] for frontier in counted])
            if doubt is not None:
                doubts.append({"decision": decision["run_key"], "frontier": [run["run_key"] for run in counted], **doubt})
        sources.extend(confidence_sources(connection, members, clusters, search_dir))
    # The same configuration on two versions of the question bank, older first.
    versions: list[dict[str, Any]] = []
    configurations: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for result in results.values():
        if not in_main_tables(result):
            continue
        key = (
            result.get("provider", "ollama"), result["model"], result["thinking"], result["batch_size"],
            result.get("shuffle_options"),
        )
        configurations.setdefault(key, []).append(result)
    for runs in configurations.values():
        runs = sorted(runs, key=lambda result: result["updated"])
        for older, newer in zip(runs, runs[1:]):
            if older["dataset_sha256"] != newer["dataset_sha256"] and Path(older["dataset"]).name != Path(newer["dataset"]).name:
                change = bm.version_change(run_questions(connection, older, search_dir), run_questions(connection, newer, search_dir))
                versions.append({"older": older["run_key"], "newer": newer["run_key"], **change})
    return {
        "paired": paired,
        "cascades": cascades,
        "doubts": doubts,
        "sources": sources,
        "groups": groups,
        "versions": versions,
        "repeats": run_repeats(connection, results, search_dir),
        "pipelines": run_pipelines(connection, results, search_dir),
        "batching": run_batching(connection, results, search_dir),
    }


def run_repeats(connection: sqlite3.Connection, results: dict[str, dict[str, Any]], search_dir: Path) -> list[dict[str, Any]]:
    """Each configuration with repeats (--repeat): its runs on the same question bank and the same
    questions (the whole set, or one sample), and how their answers agree (bm.repeat_stability) on the
    questions every run was asked identically. Runs with the "I don't know" option form configurations of their own;
    runs in English (--english) are left out."""
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for result in results.values():
        if (result.get("replace_key_text") is not None or result.get("question_list") or result.get("english")
                or result.get("dont_know_word") or result.get("rerun") is not None):
            continue
        selection = "whole" if result["evaluated"] == result["eligible_total"] else result["selection_sha256"]
        key = (
            Path(result["dataset"]).name, result.get("provider", "ollama"), result["model"], result["thinking"],
            result["batch_size"], result.get("shuffle_options"), bool(result.get("dont_know")), selection,
            result.get("perplexity_mode"),
        )
        groups.setdefault(key, []).append(result)
    found = []
    for runs in groups.values():
        if len(runs) < 2 or all(run.get("repeat") is None for run in runs):
            continue
        runs = sorted(runs, key=lambda run: (run.get("repeat") or 1, run["run_id"]))
        answers = [
            {
                int(row["question_id"]): (
                    int(row["correct"]),
                    row["predicted_answer"],
                    answer_usage(run.get("provider", "ollama"), row["question_id"], row["raw_response"])[1],
                    f"{row['question']}\n{row['expected_answer']}",
                )
                for row in graded_answers(connection, run["run_key"], run["dataset"], search_dir)
            }
            for run in runs
        ]
        common = set.intersection(*(set(run_answers) for run_answers in answers))
        identical = {question for question in common if len({run_answers[question][3] for run_answers in answers}) == 1}
        stability = bm.repeat_stability(
            [{question: run_answers[question][:3] for question in identical} for run_answers in answers]
        )
        item: dict[str, Any] = {"run_keys": [run["run_key"] for run in runs], **stability}
        # Request times pooled over the runs that recorded them: for a configuration whose first run predates
        # per-request timing, its later runs of the same setup.
        timed: list[str] = []
        pooled: list[float] = []
        for run in runs:
            seconds = [
                float(row["request_seconds"])
                for row in run_requests(connection, run["run_id"], run["batch_size"])
                if row["request_seconds"] is not None
            ]
            if seconds:
                timed.append(run["run_key"])
                pooled.extend(seconds)
        if pooled:
            item["latency"] = {"run_keys": timed, "requests": len(pooled), **latency_summary(pooled)}
        found.append(item)
    return found


def run_pipelines(connection: sqlite3.Connection, results: dict[str, dict[str, Any]], search_dir: Path) -> list[dict[str, Any]]:
    """Each cascade pipeline planned by cascade_pipeline.py (pipeline/*.json next to the report).

    On the plan's held-out questions, the pipeline takes the decision model's answers at or above the
    threshold and the answers of a frontier run made on just the questions passed on; it is compared with
    the same frontier configuration run on all held-out questions, both made for the plan (--questions).
    Both runs use the frontier run's number of questions per request unless the plan sets its own. With one
    question per request, each held-out question's wait is measured too. The simulation's prediction from
    the stored whole-set runs is given beside it.
    """
    found = []
    for path in sorted((search_dir / "pipeline").glob("*.json")):
        plan = json.loads(path.read_text(encoding="utf-8"))
        decision, frontier = results.get(plan["decision"]), results.get(plan["frontier"])
        if decision is None or frontier is None:
            continue
        held_out, routed, passed = (frozenset(plan[key]) for key in ("held_out", "routed", "passed"))
        order = sorted(held_out)
        decided = run_outcomes(connection, decision, search_dir)
        stored = run_outcomes(connection, frontier, search_dir)

        def accuracy(outcomes: list[int]) -> float:
            return sum(outcomes) / len(outcomes)

        item: dict[str, Any] = {
            "name": plan["name"],
            "decision": plan["decision"],
            "frontier": plan["frontier"],
            "seed": plan["seed"],
            "tolerance_points": plan["tolerance_points"],
            # Plans from before the rules were named fit their threshold on the calibration half.
            "rule": plan.get("rule", "half"),
            **({"share": plan["share"]} if "share" in plan else {}),
            "batch_size": plan.get("batch_size", frontier["batch_size"]),
            "threshold": plan["threshold"],
            "held_out": len(order),
            "routed": len(routed),
            "simulated": {
                "accuracy": accuracy([decided[q][0] if q in routed else stored[q][0] for q in order]),
                "frontier_accuracy": accuracy([stored[q][0] for q in order]),
            },
        }

        def configuration(run: dict[str, Any]) -> tuple[Any, ...]:
            return (run.get("provider", "ollama"), run["model"], run["thinking"], run["batch_size"])

        wanted = configuration(frontier)[:3] + (item["batch_size"],)
        made: dict[str, dict[str, Any]] = {}
        for run in results.values():
            if (run.get("question_list") and not run.get("english") and not run.get("dont_know")
                    and run.get("rerun") is None
                    and configuration(run) == wanted):
                answered = frozenset(run_outcomes(connection, run, search_dir))
                if answered == passed:
                    made["pipeline"] = run
                elif answered == held_out:
                    made["alone"] = run
        if len(made) == 2:
            pipeline_run, alone_run = made["pipeline"], made["alone"]
            asked, alone_answers = run_outcomes(connection, pipeline_run, search_dir), run_outcomes(connection, alone_run, search_dir)
            measured = [decided[q][0] if q in routed else asked[q][0] for q in order]
            alone = [alone_answers[q][0] for q in order]
            test = bm.paired_comparison(measured, alone)
            # The decision model answers every held-out question; its cost and time are spread evenly
            # over the requests its run made.
            share = len(order) / decision.get("as_run", {}).get("evaluated", decision["evaluated"])
            decision_cost = None if decision.get("cost_usd") is None else decision["cost_usd"] * share
            item["measured"] = {
                "pipeline_run": pipeline_run["run_key"],
                "alone_run": alone_run["run_key"],
                "accuracy": accuracy(measured),
                "frontier_accuracy": accuracy(alone),
                **{key: test[key] for key in ("difference", "low", "high", "p")},
                "within_tolerance": 100 * test["difference"] >= -plan["tolerance_points"],
                "decision_cost_usd": decision_cost,
                "cost_usd": None
                if decision_cost is None or pipeline_run.get("cost_usd") is None
                else decision_cost + pipeline_run["cost_usd"],
                "frontier_cost_usd": alone_run.get("cost_usd"),
                "request_seconds": decision["timed_seconds"] * share + pipeline_run["timed_seconds"],
                "frontier_request_seconds": alone_run["timed_seconds"],
            }
            if item["batch_size"] == 1 and decision["batch_size"] == 1:
                # One question per request, one request at a time: each held-out question's wait. The decision
                # model answers it first (its recorded request); a question it passes on also waits for the new
                # frontier run's request.
                first, then = request_times(connection, decision, search_dir), request_times(connection, pipeline_run, search_dir)
                by_itself = request_times(connection, alone_run, search_dir)
                if all(q in first and q in by_itself for q in order) and all(q in then for q in passed):
                    waits = {q: first[q] + (then[q] if q in passed else 0.0) for q in order}
                    item["measured"]["waits"] = {
                        "pipeline": wait_summary([waits[q] for q in order]),
                        "kept": wait_summary([waits[q] for q in order if q in routed]),
                        "passed": wait_summary([waits[q] for q in order if q in passed]),
                        "alone": wait_summary([by_itself[q] for q in order]),
                    }
            # Other configurations run alone on the same held-out questions with as many questions per request:
            # the cost of a cheaper model on the questions the pipeline answered, against the pipeline and the
            # frontier run alone.
            alternatives = []
            for run in results.values():
                if (not run.get("question_list") or run.get("english") or run.get("dont_know") or run.get("rerun") is not None
                        or run["batch_size"] != item["batch_size"] or configuration(run) == wanted):
                    continue
                answers = run_outcomes(connection, run, search_dir)
                if frozenset(answers) != held_out:
                    continue
                outcomes = [answers[q][0] for q in order]
                tests = {"pipeline": bm.paired_comparison(outcomes, measured), "frontier": bm.paired_comparison(outcomes, alone)}
                alternatives.append(
                    {
                        "run": run["run_key"],
                        "accuracy": accuracy(outcomes),
                        "cost_usd": run.get("cost_usd"),
                        "request_seconds": run.get("timed_seconds"),
                        **{
                            f"versus_{name}": {key: test[key] for key in ("difference", "low", "high", "p")}
                            for name, test in tests.items()
                        },
                    }
                )
            item["measured"]["alternatives"] = sorted(alternatives, key=lambda alternative: -alternative["accuracy"])
        found.append(item)
    return found


def run_batching(connection: sqlite3.Connection, results: dict[str, dict[str, Any]], search_dir: Path) -> list[dict[str, Any]]:
    """Each run that asks a configuration's questions with another number of questions per request than
    its main-table run (e.g. one per request on the repeats' sample): its accuracy against every run of
    the configuration that answered those questions with the main number, by an exact McNemar test on
    those questions. Runs on listed questions belong to the cascade pipelines, which compare them there."""

    def configuration(run: dict[str, Any]) -> tuple[Any, ...]:
        return (run.get("provider", "ollama"), run["model"], run["thinking"], run.get("perplexity_mode"))

    def plain(run: dict[str, Any]) -> bool:
        return (run.get("replace_key_text") is None and run.get("shuffle_options") is None and not run.get("dont_know")
                and not run.get("english") and run.get("rerun") is None)

    reruns = format_reruns(results)
    main = {
        configuration(run): run["batch_size"]
        for run in results.values()
        if in_main_tables(run) and plain(run) and run["run_key"] not in reruns
    }
    found = []
    for run in results.values():
        size = main.get(configuration(run))
        if (size is None or run["batch_size"] == size or in_main_tables(run) or run.get("repeat") is not None or not plain(run)
                or run.get("question_list")):
            continue
        answers = run_outcomes(connection, run, search_dir)
        questions = sorted(answers)
        others = []
        for other in results.values():
            if configuration(other) != configuration(run) or other["batch_size"] != size or not plain(other):
                continue
            theirs = run_outcomes(connection, other, search_dir)
            if not set(questions) <= set(theirs):
                continue
            test = bm.paired_comparison([answers[q][0] for q in questions], [theirs[q][0] for q in questions])
            others.append(
                {
                    "run": other["run_key"],
                    "correct": sum(theirs[q][0] for q in questions),
                    **{key: test[key] for key in ("first_only", "second_only", "difference", "low", "high", "p")},
                }
            )
        if others:
            found.append(
                {
                    "run": run["run_key"],
                    "batch_size": run["batch_size"],
                    "compared_batch_size": size,
                    "questions": len(questions),
                    "correct": sum(answers[q][0] for q in questions),
                    "others": others,
                }
            )
    return found


def confidence_sources(
    connection: sqlite3.Connection, members: list[dict[str, Any]], clusters: dict[int, str], search_dir: Path
) -> list[dict[str, Any]]:
    """Each vllm-verbal run's own answers scored four ways: the confidence it states, the probability that
    the vllm-yes-no run of the same model and the Open-Jev runs give the option it chose, and the share
    of the vllm-vote run's samples (same model and prompt) that chose it."""

    def answers(result: dict[str, Any]) -> dict[int, dict[str, Any]]:
        return {
            int(row["question_id"]): row
            for row in graded_answers(connection, result["run_key"], result["dataset"], search_dir)
        }

    found = []
    for verbal in members:
        if verbal.get("provider") != "vllm-verbal" or verbal.get("shuffle_options") is not None:
            continue
        rows = answers(verbal)
        questions = sorted(rows)
        scorers = [(verbal, {question: json.loads(rows[question]["raw_response"]).get("confidence") for question in questions})]
        for other in members:
            vote = other.get("provider") in VOTE_PROVIDERS and other["model"] == verbal["model"]
            if vote or (other.get("provider") == "vllm-yes-no" and other["model"] == verbal["model"]) or other.get("provider") == "open-jev":
                probabilities = {
                    question: option_probabilities(other["provider"], row["raw_response"]) or {}
                    for question, row in answers(other).items()
                }
                # An option no sample chose has a vote share of 0.
                scores = {
                    question: None
                    if question not in probabilities
                    else probabilities[question].get(rows[question]["predicted_answer"], 0.0 if vote else None)
                    for question in questions
                }
                scorers.append((other, scores))
        entries = []
        for scorer, scores in scorers:
            kept = [question for question in questions if isinstance(scores[question], (int, float))]
            scored = [(float(scores[question]), int(rows[question]["correct"])) for question in kept]
            bootstrap = bm.bootstrap_ranking(scored, [clusters.get(question, f"question {question}") for question in kept])
            entries.append(
                {
                    "run": scorer["run_key"],
                    "questions": len(kept),
                    "auroc": bm.auroc(scored),
                    "auroc_interval": bootstrap["auroc"],
                    "risk_coverage": bm.ranking_metrics(scored)["risk_coverage"],
                }
            )
        found.append(
            {
                "answers": verbal["run_key"],
                "questions": len(questions),
                "correct": sum(int(rows[question]["correct"]) for question in questions),
                "sources": entries,
            }
        )
    return found


@contextmanager
def report_lock(path: Path) -> Iterator[None]:
    """Hold an exclusive lock on the report's directory while a run reads and rewrites the report.

    Runs that finish at the same time would otherwise each write the report without the other's run.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        yield
    finally:
        os.close(directory)  # closing releases the lock


def write_report(path: Path, results: dict[str, dict[str, Any]], connection: sqlite3.Connection) -> None:
    """Recompute every run's metrics and the comparisons between runs, and write the report."""
    fresh = {}
    for run_key, item in results.items():
        record = {field: item[field] for field in RESULT_FIELDS if field in item}
        # The totals as the run recorded them, kept so that grading against a changed bank stays repeatable.
        record.setdefault("as_run", {field: record[field] for field in ("eligible_total", "evaluated", "correct", "invalid", "categories")})
        record.update(run_metrics(connection, run_key, path.parent))
        record["eligible_total"] = record["as_run"]["eligible_total"] - record.get("excluded_since_run", 0)
        fresh[run_key] = record
    comparisons = run_comparisons(connection, fresh, path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(render_report(fresh, comparisons), encoding="utf-8")
    temporary.replace(path)


def update_report(
    path: Path,
    result_database: Path,
    data_path: Path,
    selection: Selection,
    identity: RunIdentity,
    args: argparse.Namespace,
    thinking: bool | str,
    correct: int,
    invalid: int,
    categories: dict[str, dict[str, int]],
    connection: sqlite3.Connection,
) -> None:
    with report_lock(path):
        results = read_results(path)
        results[identity.run_key] = run_record(
            identity, args, data_path, result_database, selection, thinking, correct, invalid, categories
        )
        write_report(path, results, connection)


def run_record(
    identity: RunIdentity,
    args: argparse.Namespace,
    data_path: Path,
    result_database: Path,
    selection: Selection,
    thinking: bool | str,
    correct: int,
    invalid: int,
    categories: dict[str, dict[str, int]],
) -> dict[str, Any]:
    """The report fields that describe a finished run (RESULT_FIELDS)."""
    return {
        "run_key": identity.run_key,
        "run_id": identity.run_id,
        "model": args.model,
        "provider": args.provider,
        "dataset": str(data_path),
        "database": str(result_database),
        "dataset_sha256": identity.dataset_sha256,
        "selection_sha256": identity.selection_sha256,
        "eligible_total": selection.eligible_total,
        "evaluated": len(selection.questions),
        "correct": correct,
        "invalid": invalid,
        "skipped": selection.skipped,
        "batch_size": args.batch_size,
        "thinking": thinking_label(thinking),
        "num_ctx": args.num_ctx,
        "image_input": args.image_input,
        "shuffle_options": args.shuffle_options,
        "replace_key_text": args.replace_key_text,
        "categories": categories,
        "updated": utc_now(),
        "concurrency": args.concurrency,
        "repeat": args.repeat,
        "question_list": args.questions.name if args.questions else None,
        "dont_know": True if args.dont_know else None,
        "dont_know_word": None if args.dont_know_word == "turkish" else args.dont_know_word,
        "rerun": args.rerun,
        "perplexity_mode": args.perplexity_mode,
        "request_params": plain_params_text(args.request_params) if args.provider == "vllm-plain" else None,
        "english": None if args.english is None else {
            "translations_sha256": args.english_sha256,
            "questions": len(selection.questions),
            "prompt_version": run_prompt_version(args.provider, True, bool(args.dont_know), None,
                                                 instructions=getattr(args, "instructions", None),
                                                 as_given=getattr(args, "state_as_given", False)),
        },
    }


def require_server_url(url: str, flag: str) -> str:
    """`url`, or a ValueError naming the variable and `flag` when it is still a server_url placeholder."""
    if url.startswith("<set "):
        name = url[len("<set ") : -1]
        raise ValueError(f"{url}: set {name} or pass {flag}")
    return url


def main() -> int:
    global SPEND_GUARD, STOP_ON_429
    args = parse_args()
    STOP_ON_429 = args.stop_on_429
    if args.spend_cap_usd is not None:
        # Only these routes pass their requests through the guard (post_json/post_chat): any other would go out uncapped.
        if args.provider not in (*SYSTEM_ONE_PROVIDERS, "openrouter-chat", "subq-chat"):
            print(f"error: --spend-cap-usd is not supported by --provider {args.provider}", file=sys.stderr)
            return 2
        price = PRICES.get((args.provider, args.model))
        if price is None:
            print(f"error: no list price for {args.provider} {args.model}: a capped run needs one in PRICES", file=sys.stderr)
            return 2
        SPEND_GUARD = SpendGuard(args.spend_ledger.resolve(), args.spend_cap_usd, price,
                                 decision_input=DECISION_INPUT_USAGE.get(args.provider))
    result_connection: sqlite3.Connection | None = None
    identity: RunIdentity | None = None
    verbose_log: TextIO | None = None
    # Once every answer is stored the run is complete; an error writing the report afterwards must not relabel it
    # "failed" (Ümit #37364: 3,457 runs with every answer stored were labelled failed, 19 Nov-9 Dec).
    completed = False
    try:
        data_path = args.data.resolve()
        result_path = args.database.resolve()
        if args.check_probabilities is not None:
            result_connection = open_result_database(result_path)
            summary, problems = check_probabilities(result_connection, args.check_probabilities)
            for line in summary + problems[:50]:
                print(line)
            if len(problems) > 50:
                print(f"... and {len(problems) - 50} more")
            print("PASS" if not problems else f"FAIL: {len(problems)} problems")
            return 0 if not problems else 1
        if args.rescue is not None:
            # A dry run only reads: the database is opened read-only.
            result_connection = (sqlite3.connect(f"file:{result_path}?mode=ro", uri=True) if args.dry_run
                                 else open_result_database(result_path))
            result_connection.row_factory = sqlite3.Row
            for line in rescue_runs(result_connection, args.rescue, args.timeout, args.concurrency, args.dry_run, args.again):
                print(line, flush=True)
            if not args.dry_run:
                print(f"Updated {args.database}; refresh the report (--refresh-report) to recompute the rescued runs' metrics")
            return 0
        if args.reread is not None:
            result_connection = (sqlite3.connect(f"file:{result_path}?mode=ro", uri=True) if args.dry_run
                                 else open_result_database(result_path))
            result_connection.row_factory = sqlite3.Row
            lines = [reread_plain_run(result_connection, run_id, True) for run_id in args.reread]  # every run checked first
            if not args.dry_run:
                lines = [reread_plain_run(result_connection, run_id, False) for run_id in args.reread]
            for line in (line for run_lines in lines for line in run_lines):
                print(line, flush=True)
            if not args.dry_run:
                print(f"Updated {args.database}; refresh the report (--refresh-report) to recompute the re-read runs' metrics")
            return 0
        if args.export_answers is not None:
            result_connection = open_result_database(result_path)
            count = export_answers(args.export_answers.resolve(), args.output.resolve(), result_connection)
            print(f"Wrote the answers of {count} runs to {args.export_answers}")
            return 0
        if args.refresh_report:
            with report_lock(args.output.resolve()):
                results = read_results(args.output.resolve())
                if not results:
                    raise ValueError(f"{args.output} contains no benchmark results")
                result_connection = open_result_database(result_path)
                write_report(args.output.resolve(), results, result_connection)
            print(f"Updated {args.output}: {len(results)} runs")
            return 0
        if args.provider == "openai":
            args.codex_bin = require_chatgpt_oauth(args.codex_bin)
            thinking: bool | str = args.openai_reasoning
            endpoint = "codex-cli-chatgpt-oauth"
            image_input = False
        elif args.provider in SYSTEM_ONE_PROVIDERS:
            endpoint = require_server_url(args.jev_url, "--jev-url")
            args.jev_api_key = jev_api_key(args.provider)
            thinking = False
            image_input = False
        elif args.provider in VLLM_PROVIDERS:
            endpoint = require_server_url(args.vllm_url, "--vllm-url")
            thinking = (plain_thinking(args.request_params) if args.provider == "vllm-plain"
                        else args.vllm_reasoning_effort or args.vllm_thinking)
            image_input = False
            if args.provider == "vllm-yes-no":
                args.yes_no_ids = vllm_yes_no_ids(args.vllm_url, args.model, args.timeout)
        elif args.provider == "gemini":
            args.gemini_api_key = gemini_api_key()
            thinking = args.gemini_thinking
            endpoint = GEMINI_URL
            image_input = False
        elif args.provider == "claude":
            args.claude_bin = require_claude_subscription(args.claude_bin)
            thinking = args.claude_effort
            endpoint = "claude-code-subscription"
            image_input = False
        elif args.provider == "xai":
            omp_token("xai-oauth")  # stops here without a login
            thinking = args.xai_reasoning
            endpoint = XAI_RESPONSES_URL
            image_input = False
        elif args.provider == "antigravity":
            omp_token("google-antigravity")
            omp_login_field("google-antigravity", "projectId")
            thinking = args.antigravity_thinking
            endpoint = ANTIGRAVITY_URLS[0]
            image_input = False
        elif args.provider in ("agbench", "copilot"):
            thinking = AGBENCH_THINKING if args.provider == "agbench" else args.copilot_reasoning
            # The answer layout in the prompt (a prompt difference) is part of the run's identity.
            endpoint = agbench_endpoint(args.agbench_url, args.agbench_answer_layout)
            image_input = False
        elif args.provider == "subq-chat":
            if not os.environ.get("SUBQ_API_KEY", "").strip():
                raise ValueError("--provider subq-chat requires SUBQ_API_KEY")
            thinking, endpoint, image_input = SUBQ_CHAT_EFFORT, SUBQ_CHAT_URL, False
        elif args.provider == "openrouter-chat":
            if not os.environ.get("OPENROUTER_API_KEY", "").strip():
                raise ValueError("--provider openrouter-chat requires OPENROUTER_API_KEY")
            thinking = args.openrouter_reasoning
            # The endpoint pin is part of the run's identity: another pin is another setup.
            endpoint = f"{OPENROUTER_CHAT_URL}#provider={args.openrouter_order}"
            if args.openrouter_require_parameters:
                endpoint += ";require_parameters"
            if args.openrouter_json_object:
                endpoint += ";json_object"
            # The answer layout in the prompt (a prompt difference) and an output cap other than the default.
            if args.openrouter_answer_layout:
                endpoint += ";answer_layout"
            if args.openrouter_max_tokens != OPENROUTER_MAX_TOKENS:
                endpoint += f";max_tokens={args.openrouter_max_tokens}"
            image_input = False
        else:
            endpoint = require_server_url(args.ollama_url, "--ollama-url")
            thinking = resolve_thinking(args.model)
            supports_vision = (
                ollama_supports_vision(args.ollama_url, args.model, args.timeout)
                if args.image_input != "off"
                else False
            )
            if args.image_input == "on" and not supports_vision:
                raise ValueError(
                    f"Ollama model {args.model!r} does not report vision capability"
                )
            image_input = supports_vision
        args.image_input = "on" if image_input else "off"
        selection = load_questions(
            data_path,
            args.unit,
            args.limit,
            args.sample,
            args.seed,
            allow_images=image_input,
            shuffle_seed=args.shuffle_options,
            replace_key_seed=args.replace_key_text,
            dont_know=args.dont_know,
            dont_know_word=None if args.dont_know_word == "turkish" else args.dont_know_word,
            question_ids=read_question_ids(args.questions) if args.questions else None,
        )
        args.english_sha256 = None
        if args.english is not None:
            args.english_sha256 = file_sha256(args.english)
            selection = english_selection(selection, args.english, args.dont_know, dont_know_option(True, args.dont_know_word),
                                          args.state_as_given)
        print(
            f"Extraction validation: source={selection.source_total}, "
            f"filtered={selection.filtered_total}, eligible={selection.eligible_total}, "
            f"skipped={json.dumps(selection.skipped, sort_keys=True)}; "
            f"evaluating={len(selection.questions)}"
        )
        result_connection = open_result_database(result_path)
        identity = start_run(
            result_connection,
            selection,
            args.model,
            data_path,
            args.provider,
            endpoint,
            args.request_params.get("seed") if args.provider == "vllm-plain" else args.seed,
            args.batch_size,
            thinking,
            args.num_ctx,
            image_input,
            args.shuffle_options,
            args.replace_key_text,
            args.dont_know,
            args.repeat,
            args.restart,
            english=args.english_sha256,
            dont_know_word=None if args.dont_know_word == "turkish" else args.dont_know_word,
            rerun=args.rerun,
            perplexity_mode=args.perplexity_mode,
            request_params=plain_params_text(args.request_params) if args.provider == "vllm-plain" else None,
            neutral=args.neutral_instructions,
            instructions=args.instructions,
            as_given=args.state_as_given,
            bank=args.bank,
        )
        if args.log_verbose:
            verbose_log, log_path = open_verbose_log(args.model)
            print(f"Verbose log: {log_path}")
        print(
            f"Evaluating {args.model} with {args.provider} on "
            f"{len(selection.questions)} question(s) "
            f"(batch={args.batch_size}, thinking={thinking_label(thinking)}, "
            f"image_input={'on' if image_input else 'off'}, shuffle_options={args.shuffle_options}, "
            f"replace_key_text={args.replace_key_text}, dont_know={args.dont_know}, "
            f"english={args.english_sha256 and args.english_sha256[:12]}, dont_know_word={args.dont_know_word}, "
            f"rerun={args.rerun}, perplexity_mode={args.perplexity_mode}, "
            + (f"request_params={plain_params_text(args.request_params)}, " if args.provider == "vllm-plain" else "")
            + f"run={identity.run_id})"
        )
        correct, invalid, categories = evaluate(
            selection, result_connection, identity, args, thinking, verbose_log
        )
        if args.retry_cut:
            retry_cut_requests(selection, result_connection, identity, args, thinking, verbose_log)
            _, correct, invalid, categories = score(result_connection, identity.run_id)
        mark_run(result_connection, identity.run_id, "completed")
        completed = True
        update_report(
            args.output.resolve(),
            result_path,
            data_path,
            selection,
            identity,
            args,
            thinking,
            correct,
            invalid,
            categories,
            result_connection,
        )
    except KeyboardInterrupt:
        if result_connection is not None and identity is not None:
            mark_run(result_connection, identity.run_id, "interrupted")
            evaluated, _, _, _ = score(result_connection, identity.run_id)
            print(f"\nInterrupted after {evaluated} stored answers; rerun the same command to resume.", file=sys.stderr)
        return 130
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        if result_connection is not None and identity is not None and not completed:
            mark_run(result_connection, identity.run_id, "failed")
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        if verbose_log is not None:
            verbose_log.close()
        if result_connection is not None:
            result_connection.close()
    print(f"Final score: {correct}/{len(selection.questions)} ({correct/len(selection.questions):.2%})")
    print(f"Stored answers in {args.database}")
    print(f"Updated {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
