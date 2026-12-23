#!/usr/bin/env python3
"""
Curfs AI sulla TV: la riga accanto al titolo nel player.

Quando sulla TV si mette in pausa, l'app chiede a questo server una frase breve
(una riga, poche parole, con emoji e un colore) su cosa si sta guardando, si è
appena visto o sta per arrivare. La TV non può leggere i video né tenere una
chiave: il server sì. Come Curfs AI su iPhone/Mac raccoglie il contesto, ma
sapendo il punto ESATTO della pausa e avendo il file sotto mano:

- serie: TVmaze (cast, episodi) + trama vera di Wikipedia dell'episodio in
  corso e degli ultimi due visti; film: trama e cast da Wikipedia;
- i dialoghi dai sottotitoli del file, se ci sono (dall'inizio fino a poco dopo
  la pausa: per richiamare battute precise del passato);
- l'audio degli ultimi minuti prima della pausa e alcuni fotogrammi (Gemini è
  multimodale: sente e vede la scena anche dove non ci sono sottotitoli).

Poi lo chiede a Gemini Flash (chiave in ~/.config/curfs-ai/.env, mai nella
repo) e risponde con { text, emoji, color, style }.

    POST /moment  { path, kind, show, title, season, episode, episodeTitle, pos, dur, lang, previous }
    GET  /health

nginx dell'ingresso TV (:8092) inoltra /ai/ a 127.0.0.1:8097 (vedi
nginx-curfs-tv.conf). Solo libreria standard di Python + ffmpeg/ffprobe.
"""

import base64
import concurrent.futures as cf
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# ---------- configurazione

ENV_FILE = Path(os.environ.get("CURFS_AI_ENV", Path.home() / ".config/curfs-ai/.env"))


def load_env():
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()

MEDIA_ROOT = Path(os.environ.get("CURFS_MEDIA_ROOT", "/mnt/nextcloud_data/SC")).resolve()
PORT = int(os.environ.get("CURFS_AI_PORT", "8097"))
# Modelli provati in ordine: se uno è sovraccarico (503/429) o lento si passa al successivo.
MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_MODELS", os.environ.get("GEMINI_MODEL", "gemini-flash-latest") + ",gemini-3.6-flash,gemini-3.7-flash,gemini-flash-lite-latest"
).split(",") if m.strip()]
MODEL = MODELS[0]
CACHE_DIR = Path(os.environ.get("CURFS_AI_CACHE", Path.home() / ".cache/curfs-ai"))
CACHE_DIR.mkdir(parents=True, exist_ok=True)

AUDIO_SECONDS = 100   # audio prima della pausa
PAST_EPISODES = 200   # trame di Wikipedia degli episodi precedenti (materiale per i richiami): tutti
PAST_FULL = 10        # gli ultimi così interi, i più vecchi riassunti
UA = "CurfsTV/1.0 (https://mtre-consulting.it; info@mtre-consulting.it)"
LANG_NAMES = {"it": "Italian", "en": "English", "es": "Spanish", "fr": "French", "de": "German"}
LANG_ISO3 = {"it": "ita", "en": "eng", "es": "spa", "fr": "fre", "de": "ger"}


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, file=sys.stderr, flush=True)


def api_key():
    return os.environ.get("GEMINI_API_KEY", "").strip()


# ---------- rete

def get_json(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def normalized(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s.lower() if c.isalnum() and not unicodedata.combining(c))


def strip_year(s):
    return re.sub(r"\s*\((19|20)\d{2}\)\s*$", "", s or "").strip()


def year_in(s):
    m = re.search(r"\(((19|20)\d{2})\)\s*$", s or "")
    return m.group(1) if m else None


def plain(html):
    t = re.sub(r"<[^>]+>", "", html or "")
    for a, b in {"&amp;": "&", "&quot;": '"', "&#39;": "'", "&apos;": "'", "&lt;": "<", "&gt;": ">", "&nbsp;": " "}.items():
        t = t.replace(a, b)
    return t.strip()


# Cache su disco per i dati online (cambiano di rado): 7 giorni.
_mem = {}
_mem_lock = threading.Lock()


def cached(kind, key, fetch, ttl=7 * 86400):
    name = CACHE_DIR / f"{kind}-{normalized(key)[:120]}.json"
    with _mem_lock:
        if name in _mem:
            return _mem[name]
    try:
        if name.exists() and time.time() - name.stat().st_mtime < ttl:
            value = json.loads(name.read_text())
            with _mem_lock:
                _mem[name] = value
            return value
    except Exception:
        pass
    try:
        value = fetch()
    except Exception as e:  # errore di rete: non si ricorda
        log(f"{kind} {key}: {e}")
        return None
    name.write_text(json.dumps(value))
    with _mem_lock:
        _mem[name] = value
    return value


# ---------- TVmaze e Wikipedia (come ContentInfoService.swift)

def tvmaze_show(name):
    def fetch():
        q = urllib.parse.urlencode([("q", strip_year(name)), ("embed[]", "cast"), ("embed[]", "episodes")])
        try:
            s = get_json("https://api.tvmaze.com/singlesearch/shows?" + q)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            raise
        emb = s.get("_embedded") or {}
        return {
            "name": s.get("name") or name,
            "summary": plain(s.get("summary")),
            "cast": [f"{c['person']['name']} as {c['character']['name']}" for c in emb.get("cast") or []],
            "episodes": [
                {"season": e.get("season"), "number": e.get("number"), "name": e.get("name") or "",
                 "summary": plain(e.get("summary"))}
                for e in emb.get("episodes") or [] if e.get("season") is not None and e.get("number") is not None
            ],
        }
    return cached("show", name, fetch) or None


PLOT_SECTIONS = {"plot", "synopsis", "plot summary", "trama", "argumento", "sinopsis", "résumé", "handlung", "inhalt"}
CAST_SECTIONS = {"cast", "voice cast", "interpreti e personaggi", "doppiatori originali", "reparto", "distribution", "besetzung"}


def wiki(lang, **params):
    params.update(format="json", formatversion="2")
    return get_json(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params))


def wiki_search(lang, query):
    r = wiki(lang, action="query", list="search", srsearch=query, srlimit="6")
    return [h["title"] for h in (r.get("query") or {}).get("search", [])]


def wiki_sections(lang, title):
    r = wiki(lang, action="query", prop="extracts", explaintext="1", exsectionformat="wiki", titles=title, redirects="1")
    pages = (r.get("query") or {}).get("pages") or []
    if not pages or pages[0].get("missing") or not pages[0].get("extract"):
        return {}
    out, heading, body = {}, None, []
    for line in pages[0]["extract"].split("\n"):
        s = line.strip()
        if s.startswith("==") and s.endswith("==") and not s.startswith("==="):
            if heading:
                out[heading] = "\n".join(body).strip()
            heading, body = s.strip("= ").lower(), []
        elif not s.startswith("==="):
            body.append(line)
    if heading:
        out[heading] = "\n".join(body).strip()
    return out


def strip_disambiguation(t):
    return re.sub(r"\s*\([^)]*\)\s*$", "", t)


def episode_plot(show, name):
    """Trama vera di un episodio dalla sua voce su Wikipedia inglese."""
    if not name:
        return None

    def fetch():
        hits = wiki_search("en", f"{name} {show} episode")
        target, show_key = normalized(name), normalized(show)
        for hit in hits:
            if normalized(strip_disambiguation(hit)) != target:
                continue
            note = re.search(r"\(([^)]*)\)\s*$", hit)
            if note and show_key not in normalized(note.group(1)) and "episode" not in normalized(note.group(1)):
                continue
            secs = wiki_sections("en", hit)
            plot = next((v for k, v in secs.items() if k in PLOT_SECTIONS and v), None)
            return {"plot": plot.replace("\n\n", "\n")} if plot else {}
        return {}
    v = cached("ep", f"{show}|{name}", fetch, ttl=60 * 86400)
    return (v or {}).get("plot")


def movie_info(title, lang):
    clean, year = strip_year(title), year_in(title)

    def fetch():
        langs = []
        for l in (lang, "it", "en"):
            if l not in langs:
                langs.append(l)
        for l in langs:
            hits = wiki_search(l, " ".join(x for x in (clean, year, "film") if x))
            want = normalized(clean)
            match = [h for h in hits if normalized(strip_disambiguation(h)) == want]
            page = next((h for h in match if year and year in h), None) or \
                next((h for h in match if "film" in h.lower()), None) or (match[0] if match else None)
            if not page:
                continue
            target = (l, page)
            if l != "en":
                r = wiki(l, action="query", prop="langlinks", lllang="en", titles=page, redirects="1")
                links = ((r.get("query") or {}).get("pages") or [{}])[0].get("langlinks") or []
                if links:
                    target = ("en", links[0]["title"])
            for tl, tp in ([target] + ([(l, page)] if target != (l, page) else [])):
                secs = wiki_sections(tl, tp)
                plot = next((v for k, v in secs.items() if k in PLOT_SECTIONS and v), None)
                if plot:
                    cast = next((v for k, v in secs.items() if k in CAST_SECTIONS), "")
                    return {"title": tp, "plot": plot, "cast": cast[:900]}
        return {}
    return cached("movie", f"{title}|{lang}", fetch) or None


# ---------- citazioni dalle wiki dei fan (Fandom, CC BY-SA)
#
# Le pagine episodio delle wiki di Fandom hanno una sezione "Quotes" con le battute esatte,
# chi le dice e a chi: materiale per i richiami ("X l'aveva detto a Y: «…»").
# Solo degli episodi GIÀ visti: quelle dell'episodio in corso sarebbero spoiler.

def fandom_api(wiki, **params):
    params.update(format="json")
    return get_json(f"https://{wiki}.fandom.com/api.php?" + urllib.parse.urlencode(params))


def fandom_wiki(show, sample):
    """Il sottodominio Fandom della serie ("gameofthrones"): si provano i nomi più probabili e vale
    quello che ha davvero la pagina di un episodio (`sample`)."""
    def fetch():
        words = [normalized(w) for w in re.split(r"[\s:\-–]+", strip_year(show)) if normalized(w)]
        core = [w for w in words if w not in ("the", "a", "of", "and")]
        tries = ["".join(words), "".join(core)]
        tries += ["".join(core[:n]) for n in range(len(core) - 1, 0, -1)]
        for w in dict.fromkeys(t for t in tries if len(t) > 3):
            try:
                hits = fandom_api(w, action="query", list="search", srsearch=sample, srlimit="5")
            except Exception:
                continue
            titles = [h["title"] for h in (hits.get("query") or {}).get("search", [])]
            if any(normalized(strip_disambiguation(t)) == normalized(sample) for t in titles):
                return {"wiki": w}
        return {}
    return (cached("fandom", show, fetch, ttl=60 * 86400) or {}).get("wiki")


def clean_wikitext(t):
    t = re.sub(r"<hr[^>]*>", "\n—\n", t)
    t = re.sub(r"<br\s*/?>", "\n", t)
    t = re.sub(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>|<[^>]+>", "", t, flags=re.S)
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\{\{[^}]*\}\}", "", t)
    t = t.replace("'''", "").replace("''", "")
    t = re.sub(r"^=+.*?=+\s*$", "", t, flags=re.M)
    return re.sub(r"\n{2,}", "\n", t).strip()


def episode_quotes(show, name, sample=None):
    if not name:
        return None
    wiki = fandom_wiki(show, sample or name)
    if not wiki:
        return None

    def fetch():
        hits = fandom_api(wiki, action="query", list="search", srsearch=name, srlimit="8")
        titles = [h["title"] for h in (hits.get("query") or {}).get("search", [])]
        want = normalized(name)
        pages = [t for t in titles if normalized(strip_disambiguation(t)) == want]
        pages += [f"{name} (episode)", f"{name} (TV series)", f"{name} (TV Series)"]
        # La prima pagina che ha davvero le citazioni (un titolo può essere anche altro: uno spin-off…).
        for page in list(dict.fromkeys(pages))[:5]:
            try:
                secs = fandom_api(wiki, action="parse", page=page, prop="sections", redirects="1")
            except Exception:
                continue
            idx = next((x["index"] for x in (secs.get("parse") or {}).get("sections", [])
                        if x["line"].strip().lower() in ("quotes", "memorable quotes")), None)
            if idx:
                r = fandom_api(wiki, action="parse", page=page, prop="wikitext", section=idx, redirects="1")
                return {"quotes": clean_wikitext((r.get("parse") or {}).get("wikitext", {}).get("*", ""))}
        return {}
    v = cached("quotes", f"{show}|{name}", fetch, ttl=60 * 86400)
    return (v or {}).get("quotes")


# ---------- dal file video (ffmpeg)

def media_file(rel):
    p = (MEDIA_ROOT / rel).resolve()
    if MEDIA_ROOT not in p.parents or not p.is_file():
        raise ValueError("file non trovato")
    return p


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=index,codec_type,codec_name,nb_frames:stream_tags=language,title:stream_disposition=forced",
         "-of", "json", str(path)], capture_output=True, text=True, timeout=20).stdout
    return json.loads(out or "{}").get("streams", [])


TEXT_SUBS = ("mov_text", "subrip", "ass", "ssa", "webvtt")


def subtitle_tracks(streams):
    """Tracce per il menu della TV. "Forzati" (solo cartelli e parti in lingua straniera): spesso il
    file non lo dice, ma hanno molte meno battute dell'altra traccia nella stessa lingua."""
    subs = [s for s in streams if s.get("codec_type") == "subtitle" and s.get("codec_name") in TEXT_SUBS]
    lang = lambda s: (s.get("tags") or {}).get("language", "")
    count = lambda s: int(s.get("nb_frames") or 0)
    longest = {}
    for s in subs:
        longest[lang(s)] = max(longest.get(lang(s), 0), count(s))
    return [{
        "index": s["index"], "lang": lang(s),
        "forced": bool((s.get("disposition") or {}).get("forced")
                       or "forced" in ((s.get("tags") or {}).get("title") or "").lower()
                       or 0 < count(s) < longest[lang(s)] * 0.4),
    } for s in subs]


def subtitle_cues(path, index):
    """[[inizio, fine, testo], ...] di una traccia, in cache finché il file non cambia."""
    st = path.stat()
    key = hashlib.sha1(f"{path}|{st.st_mtime}|{st.st_size}|{index}".encode()).hexdigest()
    cache = CACHE_DIR / f"cues-{key}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    out = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", f"0:{index}", "-f", "srt", "pipe:"],
                         capture_output=True, text=True, errors="replace", timeout=80, check=True).stdout
    sec = lambda h, m, s, ms: int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
    cues = []
    marks = list(re.finditer(r"^\d+\n(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+).*$", out, re.M))
    for i, m in enumerate(marks):
        body = out[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(out)]
        body = re.sub(r"</?(?:i|b|u|s|font)\b[^>]*>|\{\\[^}]*\}", "", body).replace("\\h", " ")
        body = "\n".join(r.strip() for r in body.split("\n") if r.strip())
        if body:
            cues.append([sec(*m.groups()[:4]), sec(*m.groups()[4:]), body])
    cues.sort(key=lambda c: c[0])
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(cues, ensure_ascii=False))
    tmp.replace(cache)
    return cues


def srt_lines(text):
    lines = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        parts = block.strip().split("\n")
        for i, row in enumerate(parts):
            m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->", row)
            if m:
                h, mi, s, ms = map(int, m.groups())
                body = " ".join(parts[i + 1:])
                body = re.sub(r"<[^>]+>|\{[^}]*\}", "", body).strip()
                if body:
                    lines.append((h * 3600 + mi * 60 + s + ms / 1000, body))
                break
    return lines


def subtitles(path, streams, lang):
    """Battute (tempo, testo) della traccia migliore: lingua della TV, poi inglese, poi la prima."""
    subs = [s for s in streams if s.get("codec_type") == "subtitle" and s.get("codec_name") in TEXT_SUBS]
    if not subs:
        return [], None
    def score(s):
        l = (s.get("tags") or {}).get("language", "")
        title = ((s.get("tags") or {}).get("title") or "").lower()
        forced = "forced" in title
        return (l == LANG_ISO3.get(lang), l == "eng", not forced)
    best = max(subs, key=score)
    st = path.stat()
    cache = CACHE_DIR / f"subs-{normalized(str(path))[-100:]}-{best['index']}-{int(st.st_mtime)}-{st.st_size}.json"
    if cache.exists():
        return json.loads(cache.read_text()), (best.get("tags") or {}).get("language")
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:{best['index']}", "-f", "srt", "pipe:"],
                         capture_output=True, text=True, timeout=90).stdout
    lines = srt_lines(out)
    cache.write_text(json.dumps(lines))
    return lines, (best.get("tags") or {}).get("language")


def audio_clip(path, streams, pos, lang):
    """Gli ultimi AUDIO_SECONDS prima della pausa: mono, 16 kHz, Opus leggero (~20 kbps)."""
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    if not audios:
        return None
    pick = next((i for i, s in enumerate(audios) if (s.get("tags") or {}).get("language") == LANG_ISO3.get(lang)), 0)
    start = max(0, pos - AUDIO_SECONDS)
    length = pos - start
    if length < 5:
        return None
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.2f}", "-i", str(path), "-t", f"{length:.2f}",
                        "-map", f"0:a:{pick}", "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "20k",
                        "-f", "ogg", "pipe:"], capture_output=True, timeout=60)
    return r.stdout or None


def frame(path, t):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.2f}", "-i", str(path), "-frames:v", "1",
                        "-vf", "scale=768:-2", "-q:v", "4", "-f", "image2", "-c:v", "mjpeg", "pipe:"],
                       capture_output=True, timeout=40)
    return r.stdout or None


def fmt(sec):
    sec = int(max(0, sec))
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ---------- la richiesta a Gemini

SCHEMA = {
    "type": "OBJECT",
    "propertyOrdering": ["scene", "facts", "candidates", "emoji", "color", "style"],
    "properties": {
        "scene": {"type": "STRING", "description": "Step 1. Who is in the scene and who speaks in the last 60 s (from AUDIO/FRAMES/DIALOGUE), with 2-4 key lines you clearly heard, word for word in the original language, each with its speaker. Only names you are sure of, else 'unclear'."},
        "facts": {"type": "STRING", "description": "Step 2. 4-8 facts copied from the CONTEXT texts (any previous episode, from season 1 on, and this episode so far) about the characters in this scene: what they did, said, swore, lost, who they met, with episode codes. Look far back too: the best callbacks link to old seasons. Only things that happened BEFORE the pause. Never facts from memory."},
        "candidates": {
            "type": "ARRAY", "minItems": 3, "maxItems": 3,
            "description": "Step 3. Three different lines, each of a different type.",
            "items": {
                "type": "OBJECT",
                "propertyOrdering": ["type", "based_on", "line"],
                "properties": {
                    "type": {"type": "STRING", "enum": ["callback", "promise", "irony", "missed_detail", "bigger_picture"]},
                    "based_on": {"type": "STRING", "description": "The exact fact from Step 2 this line relies on, with the episode code (e.g. 'S2E4: Walt tells Skyler he is the one who knocks')."},
                    "line": {"type": "STRING", "description": "The line itself in the viewer's language, max 65 characters, no emoji."},
                },
                "required": ["type", "based_on", "line"],
            },
        },
        "emoji": {"type": "STRING", "description": "1 or 2 emoji that fit the moment"},
        "color": {"type": "STRING", "description": "Hex color like #ff4d4d that fits the mood"},
        "style": {"type": "STRING", "enum": ["color", "underline", "highlight"]},
    },
    "required": ["scene", "facts", "candidates", "emoji", "color", "style"],
}


def instructions(lang_name):
    return f"""You are Curfs AI, living inside the TV player of Curfs. The viewer has just pressed PAUSE.
Next to the title on screen goes ONE short line (max 65 characters, one line) that makes a fan smile, nod or get chills.
It is NEVER a description of the scene: the viewer is watching it. ("Frodo carries the Ring", "Walt cooks in the lab", "X goes to Y's room" are all useless.)

WORK IN STEPS (the output fields are in this order on purpose):
1. scene: who is on screen and who speaks right before the pause. If the paused frame shows opening titles or end credits (names scrolling, black screen with text), write exactly "CREDITS" and nothing else useful is needed.
2. facts: copy from the CONTEXT texts the facts about THESE characters that already happened: things they said, swore, did, lost, met before, also seasons ago. This is your ONLY material: a line built on something that is not in the texts (or in the key lines you heard) will be thrown away.
3. candidates: three lines, each a different type, each built on ONE fact from step 2 (write it in based_on):
   - callback: a line someone said earlier that now hits differently, with WHO said it ("X l'aveva detto a Y: «…»"). Look for it in the MEMORABLE QUOTES first: exact words, faithfully translated.
   - promise: an oath, a prophecy or a fear from before that matters in this moment.
   - irony: what the viewer knows and the characters don't, or a past choice coming back.
   - missed_detail: a detail that is easy to miss and changes how the scene reads (who a minor character is, why an object or a name matters).
   - bigger_picture: the other threat or stake that is still out there while this happens.
   A good line connects THIS moment to the PAST, in few words, and a fan can verify it.

THE LINE (applies to each candidate):
- {lang_name}, casual, like a friend on the couch who knows the story so far by heart. Max 65 characters. No emoji, no hashtags.
- Quotation marks « » ONLY around words that appear in the CONTEXT (dialogue, plots, what you hear in the AUDIO), translated faithfully, always with who said them. Anything else is told in your own words WITHOUT « » ("Olenna le aveva detto di essere un drago", not "Olenna: «Fidati del tuo istinto»"). Never invent words someone said.
- No ambiguous pronouns: "le aveva detto", "lui", "lei" only if it is obvious who; otherwise use the name ("X l'aveva detto a Y").
- Every name with the right deed: never attach one character's words or actions to another. If unsure who is who, don't name them.
- Minor characters get a 2-word hint the first time ("Gollum (la creatura)", "Saul (l'avvocato)"); the protagonists (roughly the first 8 names of the cast list in the CONTEXT) don't.
- ONLY THE PAST: nothing about what is about to happen. No hints of a coming romance, kiss, death, betrayal, fight, reveal or victory; for two characters not already a couple, no romantic or intimate words at all. Never imply a prophecy or a promise WILL come true.
- Do not repeat the PREVIOUS LINES shown to this viewer.
Tone examples (other works, never copy): "Walt aveva detto «Io sono quello che bussa». Ora bussano a lui" · "Gandalf l'aveva promesso: né in ritardo né in anticipo" · "Mentre tutti guardano Hogwarts, il Ministero è già caduto"

emoji: 1-2 that really fit (⚔️🐉🔥❄️💀👑🗡️🕯️💔🍷🌕🏹 ...). color: a bright hex color for the mood (icy blue for the dead, blood red for battle, gold for crowns). style: "underline" for callbacks and quotes, "highlight" for big moments, "color" for atmosphere.
"""


def plot_until(plot, pos, dur):
    """La trama fino alla pausa (in proporzione al minutaggio, senza anticipo: con +10% anticipava
    Jaime e Brienne insieme prima che succedesse). Il seguito il modello non lo deve conoscere."""
    if not dur:
        return ""
    fraction = max(0.0, min(1.0, pos / dur - 0.03))  # un po' prima: la proporzione è approssimata
    cut = plot[:int(len(plot) * fraction)]
    end = max(cut.rfind(". "), cut.rfind(".\n"), cut.rfind("\n"))
    cut = cut[:end + 1] if end > 0 else cut
    return ("…" + cut[-6000:]) if len(cut) > 6000 else cut


def build_context(req, info, only=None):
    """`only`: codici "S3E5" degli episodi passati da includere (per il redattore), interi."""
    pos, dur = float(req["pos"]), float(req.get("dur") or 0)
    parts = []
    where = f"The viewer paused at {fmt(pos)}" + (f" of {fmt(dur)} ({pos / dur * 100:.0f}% in)." if dur else ".")
    if req.get("kind") == "episode":
        show = info.get("show") or {}
        s, e = req.get("season"), req.get("episode")
        ep = next((x for x in show.get("episodes", []) if x["season"] == s and x["number"] == e), None)
        parts.append(f"TV series: {show.get('name') or req.get('show')}. Season {s}, episode {e} \"{(ep or {}).get('name') or req.get('episodeTitle') or ''}\". {where}")
        if show.get("summary"):
            parts.append("About the series: " + show["summary"][:600])
        if show.get("cast"):
            parts.append("Characters (actor as character): " + "; ".join(show["cast"][:20]))
        before = [x for x in show.get("episodes", []) if (x["season"], x["number"]) < (s, e)][-PAST_EPISODES:]
        if before:
            parts.append("PREVIOUS EPISODES (full plots: your material for callbacks):")
            for n, x in enumerate(before):
                k = f"S{x['season']}E{x['number']}"
                if only is not None and k not in only:
                    continue
                plot = info.get("plots", {}).get(k)
                limit = 2500 if only is not None or n >= len(before) - PAST_FULL else 600
                parts.append(f"{k} \"{x['name']}\": " + (plot[:limit] if plot else x["summary"][:350]))
        quotes = info.get("quotes") or {}
        if quotes:
            parts.append("MEMORABLE QUOTES OF PREVIOUS EPISODES (exact words from the fan wiki, with who says them "
                         "and to whom: the best material for callbacks; translate faithfully):")
            keys = [f"S{x['season']}E{x['number']}" for x in before if f"S{x['season']}E{x['number']}" in quotes]
            if only is not None:
                keys = [k for k in keys if k in only]
            for n, k in enumerate(keys):
                limit = 3000 if only is not None else 1500 if n >= len(keys) - 10 else 450
                parts.append(f"{k}: " + quotes[k][:limit].replace("\n", " / "))
        if info.get("current_plot"):
            plot = plot_until(info["current_plot"], pos, dur)
            if plot:
                parts.append("THIS EPISODE SO FAR (plot up to about the pause; approximate, the last sentence may be just "
                             "after it: never use it): " + plot)
        elif ep and ep.get("summary"):
            parts.append("THIS EPISODE (short teaser): " + ep["summary"][:500])
    else:
        m = info.get("movie") or {}
        parts.append(f"Film: {m.get('title') or req.get('title')}. {where}")
        if m.get("cast"):
            parts.append("Cast: " + m["cast"])
        if m.get("plot"):
            plot = plot_until(m["plot"], pos, dur)
            if plot:
                parts.append("STORY SO FAR (plot up to about the pause; approximate, the last sentence may be just after "
                             "it: never use it): " + plot)

    subs = info.get("subs") or []
    if subs:
        said = [(t, x) for t, x in subs if t <= pos + 2]
        text, budget = [], 24000  # dialoghi dall'inizio, gli ultimi se sono troppi
        for t, x in reversed(said):
            row = f"[{fmt(t)}] {x}"
            budget -= len(row) + 1
            if budget < 0:
                break
            text.append(row)
        if text:
            parts.append(f"DIALOGUE SO FAR (subtitles, {info.get('subs_lang') or '?'}; most recent last; the pause is at {fmt(pos)}):")
            parts.extend(reversed(text))
    prev = [p for p in (req.get("previous") or []) if isinstance(p, str)][-6:]
    if prev:
        parts.append("PREVIOUS LINES already shown to this viewer (do not repeat): " + " | ".join(prev))
    return "\n".join(parts)


def ask_gemini(req, info, audio, frames, feedback=None):
    lang = req.get("lang") or "it"
    lang_name = LANG_NAMES.get(lang, "English")
    content = [{"text": "CONTEXT\n" + build_context(req, info)}]
    if audio:
        content.append({"text": f"AUDIO of the last {AUDIO_SECONDS} seconds before the pause (ends exactly at the pause):"})
        content.append({"inline_data": {"mime_type": "audio/ogg", "data": base64.b64encode(audio).decode()}})
    for label, data in frames:
        if data:
            content.append({"text": label})
            content.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(data).decode()}})
    if feedback:
        content.append({"text": "THE EDITOR REJECTED THESE LINES (do not repeat them or their mistakes):\n" + feedback})
    content.append({"text": f"Now write the line for the moment at {fmt(float(req['pos']))}, in {lang_name}."})
    body = {
        "system_instruction": {"parts": [{"text": instructions(lang_name)}]},
        "contents": [{"role": "user", "parts": content}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA, "temperature": 1.0},
        "safetySettings": [{"category": c, "threshold": "BLOCK_NONE"} for c in (
            "HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH",
            "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT")],
    }
    # Gara: i Flash "grandi" (più precisi) in fila, e intanto l'ultimo della lista (Lite, veloce)
    # come paracadute. Vince il grande se risponde entro PRIMARY_WAIT, sennò si usa Lite.
    primary, backup = MODELS[:-1] or MODELS, MODELS[-1]
    started = time.time()
    big = _pool.submit(call_chain, primary, body, started + PRIMARY_DEADLINE)
    small = _pool.submit(call_chain, [backup], body, started + 40) if backup not in primary else None
    try:
        if small and all(_bench.get(m, 0) > time.time() for m in primary):
            raise RuntimeError("tutti i modelli principali in panchina")
        return big.result(timeout=PRIMARY_WAIT)
    except cf.TimeoutError:
        pass
    except Exception as e:
        if not small:
            raise
        log("modelli principali:", e)
    if small:
        try:
            return small.result(timeout=max(1, started + 42 - time.time()))
        except Exception as e:
            log("paracadute:", e)
    return big.result(timeout=max(1, started + PRIMARY_DEADLINE + 2 - time.time()))


THINKING = os.environ.get("CURFS_AI_THINKING", "medium")
PRIMARY_WAIT = float(os.environ.get("CURFS_AI_PRIMARY_WAIT", "10"))
PRIMARY_DEADLINE = 40


# Modelli in panchina dopo un 429 (quota gratuita: 20 richieste al giorno per modello Flash),
# fino a quando Google dice di riprovare: niente secondi persi ad aspettarli.
_bench = {}


def call_chain(models, body, deadline):
    last = None
    for model in models:
        if _bench.get(model, 0) > time.time():
            last = f"{model}: in panchina (quota)"
            continue
        left = deadline - time.time()
        if left < 3:
            break
        try:
            return call_model(model, body, timeout=min(20, left))
        except urllib.error.HTTPError as e:
            raw = e.read()
            last = f"{model}: HTTP {e.code} {raw[:160]!r}"
            if e.code == 429:
                m = re.search(rb'"retryDelay":\s*"(\d+)', raw)
                wait = int(m.group(1)) if m else 60
                if wait <= 20 and deadline - time.time() > wait + 5:
                    log(f"{model}: limite al minuto, riprovo tra {wait} s")
                    time.sleep(wait + 1)
                    try:
                        return call_model(model, body, timeout=min(20, deadline - time.time()))
                    except Exception as e2:
                        last = f"{model}: {e2}"
                        log(last)
                        continue
                _bench[model] = time.time() + min(wait, 86400)
                last = f"{model}: quota finita, in panchina per {wait // 60} min"
            log(last)
            if e.code in (401, 403):
                break  # chiave sbagliata: inutile riprovare
        except Exception as e:
            last = f"{model}: {e}"
            if "timed out" in str(e):
                _bench[model] = time.time() + 600  # sovraccarico: per 10 minuti non lo si aspetta
                last += " (in panchina 10 min)"
            log(last)
    raise RuntimeError(last or "gemini")


def call_model(model, body, timeout):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    # Ragionamento al minimo: per una riga non serve e fa perdere secondi. Se il modello
    # non conosce il parametro (400) si riprova senza.
    fast = dict(body, generationConfig=dict(body["generationConfig"], thinkingConfig={"thinkingLevel": THINKING}))
    for payload in (fast, body):
        r = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                   headers={"Content-Type": "application/json", "x-goog-api-key": api_key()})
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                out = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 400 and payload is fast:
                continue
            raise
        text = "".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"] if not p.get("thought"))
        result = json.loads(text)
        result["model"] = model
        return result
    raise RuntimeError(f"{model}: richiesta rifiutata")


REVIEW_SCHEMA = {
    "type": "OBJECT",
    "propertyOrdering": ["checks", "pick"],
    "properties": {
        "checks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "propertyOrdering": ["i", "evidence", "problems", "valid", "score"],
                "properties": {
                    "i": {"type": "INTEGER"},
                    "evidence": {"type": "STRING", "description": "Quote the sentence of the TEXTS that proves the fact the line relies on, or 'not found'."},
                    "problems": {"type": "STRING", "description": "Every rule it breaks, or 'none'."},
                    "valid": {"type": "BOOLEAN"},
                    "score": {"type": "INTEGER", "description": "1-10: how much a fan would love it (cleverness, connection between now and the past)."},
                },
                "required": ["i", "evidence", "problems", "valid", "score"],
            },
        },
        "pick": {"type": "INTEGER", "description": "Index of the best VALID line, or -1 if none is valid."},
    },
    "required": ["checks", "pick"],
}


class Rejected(Exception):
    def __init__(self, feedback):
        super().__init__("scartate")
        self.feedback = feedback


def review(req, info, r):
    """Il redattore: verifica ogni candidata contro gli stessi testi (fatto presente e giusto, nomi
    giusti, niente cronaca, niente futuro) e sceglie la migliore tra quelle valide. Se nessuna
    regge, niente frase: meglio niente che una sbagliata."""
    cands = [c for c in (r.get("candidates") or []) if isinstance(c, dict) and c.get("line")]
    if not cands:
        raise RuntimeError("nessuna candidata")
    cited = set()
    for c in cands:
        cited.update(f"S{a}E{b}" for a, b in re.findall(r"S(\d+)\s*E(\d+)", str(c.get("based_on", "")), re.I))
    # Troppo lunghe per la riga della TV: fuori subito (si vedrebbero tagliate).
    long = [c for c in cands if len(c["line"]) > 70]
    cands = [c for c in cands if len(c["line"]) <= 70]
    if not cands:
        raise Rejected("\n".join(f"- {c['line']} → too long ({len(c['line'])} characters, max 65)" for c in long))
    listing = "\n".join(f"[{i}] ({c.get('type')}) {c['line']}\n    based on: {c.get('based_on', '')}" for i, c in enumerate(cands))
    prompt = f"""You are the strict editor of Curfs AI. A viewer paused the video; a writer proposed lines to show next to the title.

TEXTS (the only source of truth: the previous episodes the lines rely on and this episode up to the pause; everything here happened before the pause, except possibly the last sentence of THIS EPISODE SO FAR):
{build_context(req, info, only=cited)}

THE SCENE AT THE PAUSE (noted by the writer from audio and frames): {r.get("scene", "")}

CANDIDATE LINES:
{listing}

For each candidate, check ALL of these; it is valid only if it passes every one:
1. FACT: the fact in "based on" is really in the TEXTS (quote the sentence in evidence), and the line states it correctly: right character, right words, right deed. Words inside « » must be in the TEXTS or among the key lines of the scene note, faithfully translated: otherwise invalid. THE SPEAKER: the character the line says spoke must be exactly the one who says those words in the TEXTS (in the quotes the speaker is the name before the colon), and the listener too if named; wrong speaker = invalid. A "bigger_picture" line needs no quote but its stake must be true at this point of the story. Mixing up characters = invalid.
2. CONNECTED: it is about the characters or the situation of THIS scene.
3. NOT A DESCRIPTION: it does not just say what is happening on screen.
4. PAST ONLY: no hint of anything that has not happened yet by the pause (romance, kiss, death, betrayal, fight, reveal, victory); for two characters not already a couple, no romantic or intimate words; never implies a prophecy/promise will come true.
5. CLEAR: makes sense on its own to a fan, with no pronoun ("le", "lui", "lei") whose person is not obvious; a quote says who said it; a minor character has a short hint in parentheses; max 65 characters.
Then score the valid ones (1-10) and pick the best valid one, or -1 if none is valid. Be strict: a wrong line on the TV is worse than no line."""
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": REVIEW_SCHEMA, "temperature": 0.2},
    }
    try:
        out = call_chain(MODELS[-1:], body, time.time() + 35)
    except Exception as e:  # redattore irraggiungibile: niente frase non controllata
        raise RuntimeError(f"controllo non riuscito: {e}")
    checks = {c.get("i"): c for c in out.get("checks") or [] if isinstance(c, dict)}
    for i, c in enumerate(cands):
        ch = checks.get(i, {})
        log(f"  [{i}] {'OK' if ch.get('valid') else 'NO'} {ch.get('score', '-')}/10 {c['line']} · "
            f"{' '.join(str(ch.get('problems', '')).split())[:140]}")
    valid = [i for i in range(len(cands)) if checks.get(i, {}).get("valid")]
    pick = out.get("pick")
    if pick not in valid:
        pick = max(valid, key=lambda i: checks[i].get("score") or 0) if valid else None
    if pick is None:
        raise Rejected("\n".join(f"- {c['line']} → {' '.join(str(checks.get(i, {}).get('problems', '')).split())[:200]}"
                                  for i, c in enumerate(cands)))
    return dict(r, text=cands[pick]["line"], kind=cands[pick].get("type"))


def clean_result(r):
    text = " ".join(str(r.get("text", "")).split()).strip().replace("“", '"').replace("”", '"')
    # Le emoji vanno nel loro campo, non nella frase.
    text = " ".join(re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]", "", text).split())
    if len(text) > 1 and text[0] == text[-1] == '"' and text.count('"') == 2:
        text = text[1:-1]  # tutta la frase tra virgolette: si tolgono
    # Citazioni: virgolette dritte diventano « », e quelle spaiate si chiudono.
    n = 0
    def _q(m):
        nonlocal n
        n += 1
        return "«" if n % 2 else "»"
    text = re.sub(r'"', _q, text)
    if text.count("«") < text.count("»"):
        text = "«" + text
    elif text.count("«") > text.count("»"):
        text = text.replace("«", "", 1) if text.startswith("«") and "»" not in text else text + "»"
    if len(text) > 75:
        cut = text[:72].rsplit(" ", 1)[0].rstrip(",.;:–-")
        text = cut + "…"
    emoji = "".join(str(r.get("emoji", "")).split())[:16]
    color = str(r.get("color", "")).strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = "#b388ff"
    style = r.get("style") if r.get("style") in ("color", "underline", "highlight") else "color"
    if r.get("scene"):
        log("  scena:", " ".join(str(r["scene"]).split())[:300])
    if r.get("facts"):
        log("  fatti:", " ".join(str(r["facts"]).split())[:400])
    return {"text": text, "emoji": emoji, "color": color, "style": style, "model": r.get("model")}


# ---------- risposta

_recent = {}          # path -> [(pos, risultato)]: due TV/ricarica sullo stesso punto non chiamano due volte
_recent_lock = threading.Lock()
_gate = threading.Semaphore(2)
_pool = cf.ThreadPoolExecutor(max_workers=16)


def moment(req):
    if not api_key():
        return 503, {"error": "no_key"}
    path = media_file(str(req["path"]))
    pos = float(req["pos"])
    with _recent_lock:
        for p, res in _recent.get(str(path), []):
            if abs(p - pos) < 60:
                return 200, dict(res, cached=True)
    t0 = time.time()
    info, audio, frames = gather(req, path, pos)
    t1 = time.time()
    with _gate:
        # Due giri al massimo: se il redattore scarta tutto, lo scrittore riprova sapendo perché.
        feedback = None
        for attempt in range(2):
            raw = ask_gemini(req, info, audio, frames, feedback)
            if str(raw.get("scene", "")).strip().upper().startswith("CREDITS"):
                log(f"{req.get('path')} @ {fmt(pos)}: titoli, niente frase")
                return 200, {"text": "", "skip": "credits"}
            try:
                raw = review(req, info, raw)
                break
            except Rejected as e:
                log(f"  giro {attempt + 1}: tutte scartate")
                feedback = (feedback + "\n" if feedback else "") + e.feedback
        else:
            raise RuntimeError("nessuna frase ha passato il controllo")
        result = clean_result(raw)
    log(f"{req.get('path')} @ {fmt(pos)}: contesto {t1 - t0:.1f}s, gemini {time.time() - t1:.1f}s "
        f"(subs {len(info.get('subs') or [])}, audio {len(audio or b'') // 1024} KB, frames {sum(1 for _, d in frames if d)}) "
        f"→ {result['emoji']} {result['text']} [{result['style']} {result['color']}]")
    with _recent_lock:
        lst = _recent.setdefault(str(path), [])
        lst.append((pos, result))
        del lst[:-20]
    return 200, result


def gather(req, path, pos):
    """Tutto il contesto in parallelo: dati online, sottotitoli, audio, fotogrammi."""
    lang = req.get("lang") or "it"
    streams = probe(path)

    jobs = {
        "subs": _pool.submit(subtitles, path, streams, lang),
        "audio": _pool.submit(audio_clip, path, streams, pos, lang),
        "frames": [(label, _pool.submit(frame, path, pos - back)) for back, label in (
            (60, "FRAME 1 minute before the pause:"), (20, "FRAME 20 s before the pause:"), (0, "FRAME AT THE PAUSE (what is on screen now):")) if pos - back >= 0],
    }
    info = {}
    if req.get("kind") == "episode":
        show = tvmaze_show(req.get("show") or "")
        info["show"] = show
        if show:
            s, e = req.get("season"), req.get("episode")
            eps = show.get("episodes", [])
            cur = next((x for x in eps if x["season"] == s and x["number"] == e), None)
            before = [x for x in eps if (x["season"], x["number"]) < (s, e)][-PAST_EPISODES:]
            plots = {f"S{x['season']}E{x['number']}": _pool.submit(episode_plot, show["name"], x["name"]) for x in before}
            if before:
                fandom_wiki(show["name"], before[-1]["name"])  # una volta, prima delle richieste in parallelo
            quotes = {f"S{x['season']}E{x['number']}": _pool.submit(episode_quotes, show["name"], x["name"]) for x in before}
            curp = _pool.submit(episode_plot, show["name"], cur["name"]) if cur else None
            info["plots"] = {k: f.result() for k, f in plots.items() if f.result()}
            info["quotes"] = {}
            for k, f in quotes.items():
                try:
                    if f.result():
                        info["quotes"][k] = f.result()
                except Exception as e:
                    log("citazioni", k, e)
            info["current_plot"] = curp.result() if curp else None
    else:
        info["movie"] = movie_info(req.get("title") or "", lang)
    try:
        info["subs"], info["subs_lang"] = jobs["subs"].result()
    except Exception as e:
        log("sottotitoli:", e)
    try:
        audio = jobs["audio"].result()
    except Exception as e:
        log("audio:", e)
        audio = None
    frames = []
    for label, f in jobs["frames"]:
        try:
            frames.append((label, f.result()))
        except Exception as e:
            log("fotogramma:", e)
    return info, audio, frames


class Handler(BaseHTTPRequestHandler):
    server_version = "CurfsAI/1.0"

    def reply(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/").endswith("health"):
            return self.reply(200, {"ok": True, "key": bool(api_key()), "models": MODELS})
        url = urllib.parse.urlsplit(self.path)
        if url.path.rstrip("/").endswith("subs"):
            return self.subs(urllib.parse.parse_qs(url.query))
        self.reply(404, {"error": "not_found"})

    def subs(self, q):
        """Sottotitoli dentro il file (il browser della TV non li legge): /subs?path=…[&track=N].
        Non passa da Gemini: funziona anche senza chiave."""
        try:
            path = media_file(q.get("path", [""])[0])
            tracks = subtitle_tracks(probe(path))
            if "track" not in q:
                return self.reply(200, {"tracks": tracks})
            index = int(q["track"][0])
            if index not in [x["index"] for x in tracks]:
                raise ValueError("traccia non trovata")
            self.reply(200, {"cues": subtitle_cues(path, index)})
        except ValueError as e:
            self.reply(400, {"error": str(e)})
        except Exception as e:
            log("sottotitoli:", repr(e))
            self.reply(502, {"error": "subs_failed"})

    def do_POST(self):
        if not self.path.rstrip("/").endswith("moment"):
            return self.reply(404, {"error": "not_found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 64 * 1024:
                return self.reply(413, {"error": "too_big"})
            req = json.loads(self.rfile.read(n) or b"{}")
            code, obj = moment(req)
            self.reply(code, obj)
        except ValueError as e:
            self.reply(400, {"error": str(e)})
        except Exception as e:
            log("errore:", repr(e))
            self.reply(502, {"error": "ai_failed"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    if "--context" in sys.argv:  # mostra il contesto che andrebbe a Gemini, senza chiamarlo
        req = json.loads(sys.argv[sys.argv.index("--context") + 1])
        t0 = time.time()
        info, audio, frames = gather(req, media_file(req["path"]), float(req["pos"]))
        print(build_context(req, info))
        print(f"\n--- {time.time() - t0:.1f}s · audio {len(audio or b'') // 1024} KB · fotogrammi {[len(d or b'') for _, d in frames]}")
        sys.exit()
    if "--test" in sys.argv:  # python3 curfs-ai.py --test '<json>' : prova senza HTTP
        print(json.dumps(moment(json.loads(sys.argv[sys.argv.index("--test") + 1]))[1], ensure_ascii=False, indent=2))
        sys.exit()
    log(f"Curfs AI su 127.0.0.1:{PORT}, modello {MODEL}, chiave {'presente' if api_key() else 'MANCANTE'}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
