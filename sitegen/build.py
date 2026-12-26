#!/usr/bin/env python3
"""Slash Guide site generator, Calm design (live build, 2026-12-18; forked from sitegen_lib).

Reads the researched and tested data in work/research/ and writes a plain static site to
work/site-lib/ (never to site/). Re-runnable: drop new test files in work/research/
(out_openai*.json, out_claude_*.json) and run again; a prompt shows "Tested on" only for
models that actually ran and scored 4 or 5.

Run:  python3 sitegen_calm/build.py   ->  work/site-calm/
"""
import glob, html, json, os, re, shutil, subprocess, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "sitegen_calm"
ED = ROOT / "editions"
RS = ROOT / "work" / "research"
MOCK = ROOT / "work" / "library-mockup"
FINAL = ROOT / "work" / "site-calm"
OUT = ROOT / "work" / ".site-calm-building"   # built here, then swapped in, so a failed build never leaves a half site
OLD_ASSETS = ROOT / "site" / "assets"
SITE_URL = "https://slashguide.com"
DOMAIN = "slashguide.com"
SITEMAP = []
SHORT_JSON = Path(os.environ.get("SG_SHORT_TITLES", ROOT / "work" / "epic" / "calm-live" / "short_titles.json"))
TITLES = {}
sys.path[:0] = [str(ED), str(GEN)]

import beginners_data as BD  # noqa: E402
import knowledge_data as KD  # noqa: E402
import apps_data as AD  # noqa: E402
import shorts as SH  # noqa: E402
import shortcut as SC  # noqa: E402

e = lambda s: html.escape(str(s), quote=True)
ACR = {}
for d in (BD.ACRONYMS, KD.ACRONYMS, AD.ACRONYMS):
    ACR.update(d)

TOOLS = [("hark", "Hark"), ("chatgpt", "ChatGPT"), ("claude", "Claude"), ("copilot", "Copilot"), ("gemini", "Gemini")]
TAB_ORDER = ["chatgpt", "claude", "copilot", "gemini", "hark"]
TOOL_NAME = dict(TOOLS)
TOOL_LONG = {"chatgpt": "ChatGPT", "claude": "Claude", "copilot": "Microsoft Copilot", "gemini": "Google Gemini", "hark": "Hark"}
ED_LABEL = {"everyday": "Everyday", "work": "Work"}
USE_LABEL = {"everyday": "In everyday life", "work": "At work"}

# ---------------------------------------------------------------- data: AI prompts
AI = []
for i in range(1, 5):
    AI += json.loads((RS / f"out_ai_{i}.json").read_text())
for x in AI:
    x["slug"] = x["cmd"].lower()
    x["kind"] = "ai"

# ---------------------------------------------------------------- data: tests (re-runnable)
FAMILY = {"gemini": "Gemini", "openai": "ChatGPT", "claude": "Claude"}
TEST_LOG = []

def _fam(model):
    m = (model or "").lower()
    if "gemini" in m: return "gemini"
    if "claude" in m or "sonnet" in m or "haiku" in m or "opus" in m: return "claude"
    if "gpt" in m or "openai" in m or "chat-latest" in m or m.startswith("o"): return "openai"
    return None

def _day(p):
    return date.fromtimestamp(Path(p).stat().st_mtime).isoformat()

AI_DAY = max(_day(RS / f"out_ai_{i}.json") for i in range(1, 5))
for x in AI:
    x["tests"] = {}
    for t in x.get("test", []):          # later entries are retests and win
        f = _fam(t.get("model"))
        if f and t.get("ran") and t.get("score_1_to_5") is not None:
            x["tests"][f] = (int(t["score_1_to_5"]), t.get("date") or AI_DAY)

by_cmd = {}
for x in AI:
    by_cmd.setdefault(x["slug"], []).append(x)
SCORE_KEYS = ("score", "score_1_to_5", "openai_score", "chatgpt_score", "gpt_score", "claude_score")
for path in sorted(glob.glob(str(RS / "out_openai*.json")) + glob.glob(str(RS / "out_claude_*.json"))):
    fam = "openai" if "openai" in os.path.basename(path) else "claude"
    try:
        recs = json.loads(Path(path).read_text())
    except Exception as ex:
        TEST_LOG.append(f"{os.path.basename(path)}: unreadable ({ex})"); continue
    if isinstance(recs, dict):
        recs = recs.get("results") or recs.get("entries") or list(recs.values())
    # which edition does this file cover? (for the two commands that sit in both editions)
    eds = [by_cmd[r["cmd"].lower()][0]["edition"] for r in recs if isinstance(r, dict) and len(by_cmd.get(str(r.get("cmd", "")).lower(), [])) == 1]
    file_ed = max(set(eds), key=eds.count) if eds else None
    used = 0
    for r in recs:
        if not isinstance(r, dict): continue
        cands = by_cmd.get(str(r.get("cmd", "")).lower(), [])
        if not cands: continue
        ed = r.get("edition") or file_ed
        x = next((c for c in cands if c["edition"] == ed), cands[0])
        score = next((r[k] for k in SCORE_KEYS if isinstance(r.get(k), (int, float))), None)
        if score is None: continue
        f = _fam(r.get("model")) or fam
        x["tests"][f] = (int(score), r.get("date") or _day(path))
        if isinstance(r.get("gemini_recheck_score"), (int, float)):
            x["tests"]["gemini"] = (int(r["gemini_recheck_score"]), r.get("date") or _day(path))
        if r.get("prompt_edit") and r.get("new_prompt"):
            x["prompt"] = r["new_prompt"]
            if r.get("new_example"): x["example"] = r["new_example"]
            x.setdefault("changed", []).append(f"prompt, example: edited during {FAMILY[f]} test ({r.get('prompt_edit')})")
        used += 1
    TEST_LOG.append(f"{os.path.basename(path)}: {used} scored records used")

# ---------------------------------------------------------------- final prompts (one-rebuild swap)
# When work/research/final_prompts.json exists it wins: its prompt fields replace the researched ones and its
# per-model scores replace the scores above. Matched on (cmd, edition). Accepted score shapes:
#   {"scores": {"gemini": 5, "chatgpt": 4, "claude": 5}}  or  gemini_score / chatgpt_score / openai_score / claude_score
FINAL_JSON = Path(os.environ.get("SG_FINAL_PROMPTS", RS / "final_prompts.json"))
FINAL_FIELDS = ("does", "prompt", "example", "asks_ai", "give", "check", "needs", "fallback", "platform_notes", "sources")
FINAL_USED = 0
if FINAL_JSON.exists():
    try:
        recs = json.loads(FINAL_JSON.read_text())
        if isinstance(recs, dict):
            recs = recs.get("prompts") or recs.get("entries") or recs.get("results") or list(recs.values())
        fday = _day(FINAL_JSON)
        for r in recs:
            if not isinstance(r, dict) or not r.get("cmd"): continue
            cands = by_cmd.get(str(r["cmd"]).lower().lstrip("/"), [])
            x = next((c for c in cands if c["edition"] == r.get("edition")), cands[0] if len(cands) == 1 else None)
            if x is None: continue
            for k in FINAL_FIELDS:
                if r.get(k) not in (None, ""):
                    if k == "platform_notes" and not isinstance(r[k], dict): continue
                    x[k] = r[k]
            sc = dict(r.get("scores") or r.get("final_scores") or {})
            if isinstance(r.get("tested"), dict):
                sc.update({k: v for k, v in r["tested"].items() if isinstance(v, (int, float))})
            if isinstance(r.get("changed"), dict):
                x["final_changed"] = r["changed"].get("what") or []
            if isinstance(r.get("video"), dict):
                x["video"] = r["video"]
            for k in ("gemini_score", "chatgpt_score", "openai_score", "claude_score"):
                if isinstance(r.get(k), (int, float)): sc[k.replace("_score", "")] = r[k]
            fs = {}
            for k, v in sc.items():
                f = _fam(k) or ("openai" if k.lower() in ("chatgpt", "openai") else None)
                if f and isinstance(v, (int, float)):
                    fs[f] = (int(v), r.get("date") or fday)
            if fs:
                x["tests"] = fs
            FINAL_USED += 1
        TEST_LOG.append(f"final_prompts.json: {FINAL_USED} records applied")
    except Exception as ex:
        TEST_LOG.append(f"final_prompts.json: unreadable, kept research data ({ex})")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

def passed(x):
    return [f for f in ("gemini", "openai", "claude") if f in x["tests"] and x["tests"][f][0] >= 4]

def tested_line(x):
    ok = passed(x)
    if not ok: return ""
    day = max(x["tests"][f][1] for f in ok)
    names = [FAMILY[f] for f in ok]
    who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"Tested on {who}, {MONTHS[int(day[5:7]) - 1]} {day[:4]}"

# ---------------------------------------------------------------- data: app commands
APPS_RAW = json.loads((RS / "out_apps.json").read_text())
SKIP = {("Discord", "giphy"), ("Discord", "tableflip"), ("Discord", "shrug")}
REMOVED = {"giphy": "Discord no longer lists /giphy as one of its own built-in commands, so we took it out.",
           "tableflip": "Discord's own help pages no longer list /tableflip, so we took it out.",
           "tenor": "Discord's own help pages no longer list /tenor, so we took it out."}
APPV = json.loads((GEN / "apps_verified.json").read_text())
_VID = {"Slack": "slack", "Notion": "notion", "Discord": "discord", "Obsidian": "obsidian", "Microsoft Teams": "teams", "GitHub Copilot": "copilot"}
_BYID = {s["id"]: s for s in APPV["sections"]}
APP_META = {n: _BYID[i] for n, i in _VID.items()}
APP_ORDER = ["Slack", "Notion", "Discord", "Obsidian", "Microsoft Teams", "GitHub Copilot"]
APP_ID = {"Slack": "slack", "Notion": "notion", "Discord": "discord", "Obsidian": "obsidian", "Microsoft Teams": "teams", "GitHub Copilot": "github-copilot"}
APPS = []
for x in APPS_RAW:
    if x["verdict"] == "drop" or (x["app"], x["cmd"]) in SKIP:
        continue
    x = dict(x, slug=x["cmd"].lower(), kind="app")
    APPS.append(x)
APPS.sort(key=lambda x: APP_ORDER.index(x["app"]))
SK = APPV["search_key"]

# ---------------------------------------------------------------- pages: slug -> uses
PAGES = {}
for x in AI + APPS:
    PAGES.setdefault(x["slug"], []).append(x)

SECTIONS = []  # (edition, section, [entries])
for x in AI:
    k = (x["edition"], x["section"])
    if not SECTIONS or (SECTIONS[-1][0], SECTIONS[-1][1]) != k:
        if any((s[0], s[1]) == k for s in SECTIONS):
            next(s for s in SECTIONS if (s[0], s[1]) == k)[2].append(x); continue
        SECTIONS.append((x["edition"], x["section"], []))
    SECTIONS[-1][2].append(x)
sec_id = lambda ed, s: "p-" + ed + "-" + re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

N_PROMPTS = len(AI)
N_APPS = len(APPS)
N_APPNAMES = len(APP_ORDER)
N_SKILLS = 1
N_TOPICS = len(SECTIONS)

# ---------------------------------------------------------------- icons (one stroke set)
def icon(name, size=18):
    p = {
        "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
        "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h8"/>',
        "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
        "download": '<path d="M12 4v11"/><path d="m7 10.5 5 5 5-5"/><path d="M5 20h14"/>',
        "arrow": '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
        "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
        "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
        "ext": '<path d="M14 5h5v5"/><path d="M19 5 10 14"/><path d="M18 14v4a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h4"/>',
        "slash": '<path d="M15.5 4 8.5 20"/>',
        "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18"/>',
        "app": '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M13.5 8 10.5 16"/>',
        "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
        "badge": '<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/>',
        "phone": '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 18h2"/>',
    }[name]
    return (f'<svg class="i i-{name}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{p}</svg>')

# ---------------------------------------------------------------- Calm data (short titles, real answers, guard, example values)
SHORT = {(r["cmd"], r["edition"]): r["title"] for r in json.loads(SHORT_JSON.read_text())}
CALM = {(r["cmd"], r["edition"]): r for r in json.loads((GEN / "calm_answers.json").read_text())}
CALM_LOG = []
for x in AI:
    k = (x["cmd"], x["edition"])
    x["title"] = SHORT.get(k) or x["does"].rstrip(".")
    if k not in SHORT: CALM_LOG.append(f"no short title for /{x['cmd']} ({x['edition']})")
    c = CALM.get(k)
    if not c: continue
    if c["prompt"] != x["prompt"] or c["example"] != x["example"]:
        CALM_LOG.append(f"/{x['cmd']} ({x['edition']}): prompt or example changed since make_answers.py ran; answer left out")
        continue
    for f in ("guard", "exv", "answer", "kept"):
        if f in c: x[f] = c[f]

GUARD_TOK = ("[blank]", "[need: what]")
TOPIC_ORDER = []
for x in AI:
    if x["section"] not in TOPIC_ORDER: TOPIC_ORDER.append(x["section"])
topic_id = lambda s: "t-" + re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

def ai_href(x, rel):
    """Each prompt row opens its own page; a slug shared by two prompts opens that prompt's own part of the page."""
    multi = len([u for u in PAGES[x["slug"]] if u["kind"] == "ai"]) > 1
    return f'{rel}{x["slug"]}/' + (f'#{x["edition"]}' if multi else "")

# ---------------------------------------------------------------- icons used by the Calm pages
I_COPY = '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>'
I_OK = '<svg class="ok" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'
I_BACK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>'
I_CHECK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.7 2.7L16 9.5"/></svg>'
I_CHEV = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>'

def copy_btn(text, label="Copy", cls="copy", show_label=True):
    return (f'<button class="{cls}" type="button" data-copy="{e(text)}">{icon("copy", 16)}{icon("check", 16)}'
            f'<span class="copy-l">{e(label)}</span></button>')

# ---------------------------------------------------------------- page shell (Calm, light only)
def page(title, desc, body, rel, path, cur="", crumbs=None, extra_ld=None, noindex=False, body_cls=""):
    url = SITE_URL + path
    assert title not in TITLES, f"duplicate title {title} ({path} and {TITLES[title]})"
    TITLES[title] = path
    if not noindex and path not in SITEMAP:
        SITEMAP.append(path)
    home = rel or "./"
    ld = []
    if crumbs:
        ld.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE_URL + p} for i, (n, p) in enumerate(crumbs)]})
    if extra_ld:
        ld.append(extra_ld)
    ld_html = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
{'<meta name="robots" content="noindex">' if noindex else ''}
<link rel="canonical" href="{url}">
<meta property="og:site_name" content="Slash Guide">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE_URL}/assets/cover-everyday.png">
<meta name="twitter:card" content="summary">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(desc)}">
<meta name="theme-color" content="#ffffff">
<script>document.documentElement.classList.add("js")</script>
<link rel="icon" href="{rel}assets/favicon.svg" type="image/svg+xml">
<link rel="preload" href="{rel}assets/fonts/inter-400.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{rel}assets/calm.css">
<script src="https://cdn.usefathom.com/script.js" data-site="RBNLUJFB" defer></script>
{ld_html}
</head>
<body{f' class="{body_cls}"' if body_cls else ''}>
<a class="skip" href="#main">Skip to content</a>
<div class="wrap">
<header class="top">
<a class="mark" href="{home}" aria-label="Slash Guide home"><b>/</b>Slash Guide</a>
<a class="otb" href="https://onetobetter.com" rel="noopener">A One to Better project</a>
</header>
</div>
<main id="main">
{body}
</main>
<div class="wrap">
<footer class="foot">
<nav class="fnav" aria-label="Site"><a href="{home}#prompts">All prompts</a><a href="{home}#apps">Slash commands in your apps</a><a href="{rel}skills/grill-me/">Grill me skill</a><a href="{rel}how-to-use/">How to use a prompt</a><a href="{rel}downloads/">Free PDFs</a></nav>
<p>Labels like /letter are just labels to help you find a prompt. They are not official commands in any AI tool. AI answers vary and can be wrong, so check what matters.</p>
<p>Visits are counted by Fathom, a privacy-first analytics tool that collects no personal data. No cookies, no ads.</p>
<p class="fine">Not affiliated with or endorsed by OpenAI, Anthropic, Google, Microsoft, GitHub, Slack, Notion, Discord, Obsidian or Hark; names are trademarks of their owners.</p>
<p><a href="https://onetobetter.com" rel="noopener">A One to Better project</a></p>
</footer>
</div>
<script src="{rel}assets/calm.js" defer></script>
</body>
</html>
"""

# ---------------------------------------------------------------- helpers kept for the guide pages
def works(tools, label="Works in"):
    return f'<div class="works">' + (f'<small>{label}</small>' if label else "") + "".join(f"<span>{e(t)}</span>" for t in tools) + "</div>"

def tabs(tid, items, label):
    """items: list of (key, tab label, panel html)."""
    if not items: return ""
    tl = "".join(f'<button role="tab" type="button" id="t-{tid}-{k}" data-tool="{k}" aria-controls="p-{tid}-{k}" aria-selected="{str(i == 0).lower()}"'
                 f'{"" if i == 0 else " tabindex=\"-1\""}>{e(n)}</button>' for i, (k, n, _) in enumerate(items))
    ps = "".join(f'<div class="panel" role="tabpanel" id="p-{tid}-{k}" aria-labelledby="t-{tid}-{k}" tabindex="0"{"" if i == 0 else " hidden"}>{h}</div>'
                 for i, (k, n, h) in enumerate(items))
    return f'<div class="tabs"><div class="tablist" role="tablist" aria-label="{e(label)}">{tl}</div>{ps}</div>'

def ol(steps):
    return '<ol class="steps">' + "".join(f"<li><div>{s}</div></li>" for s in steps) + "</ol>"

def path_html(*parts):
    return '<span class="path">' + '<i aria-hidden="true">›</i>'.join(e(p) for p in parts) + "</span>"

def crumb(rel, items):
    out = []
    for n, href in items:
        out.append(f'<a href="{href}">{e(n)}</a>' if href else f'<span aria-current="page">{e(n)}</span>')
    return '<nav class="crumb" aria-label="Breadcrumb">' + '<span class="sep" aria-hidden="true">/</span>'.join(out) + "</nav>"

def back(rel, label="All prompts", href=None):
    return f'<a class="back" href="{href or (rel or "./") + "#prompts"}">{I_BACK}{e(label)}</a>'

# ---------------------------------------------------------------- the prompt, rendered so it reads without JavaScript
def is_paste(t):
    return t.lower().startswith("[paste")

def blanks_html(s, prev_tail=""):
    """Port of the Calm v2 promptHTML: blanks hold their token text so the prompt reads without JavaScript;
    calm.js turns .blank into a typing field and .pblank into a paste box."""
    parts = re.split(r"(\[[^\]]+\])", s)
    out = ""
    for i, t in enumerate(parts):
        if i % 2 == 0:
            if i > 0 and is_paste(parts[i - 1]) and not re.search(r"\n\s*$", parts[i - 2] if i >= 2 else "") and t.startswith("."):
                out += '<span class="pdot">.</span>' + e(t[1:])
            else:
                out += e(t)
            continue
        before = parts[i - 1] if i >= 1 else ""
        if is_paste(t):
            block = 1 if re.search(r"\n\s*$", before) else 0
            dot = 1 if (not block and (parts[i + 1] if i + 1 < len(parts) else "").startswith(".")) else 0
            out += f'<span class="pblank" data-tok="{e(t)}" data-block="{block}" data-dot="{dot}">{e(t)}</span>'
        elif t not in GUARD_TOK and not t.startswith("[need:"):
            out += f'<span class="blank" data-tok="{e(t)}">{e(t)}</span>'
        else:
            out += e(t)
    return out

def prompt_body(x, uid):
    text, html_ = x["prompt"], ""
    ct = "/" + x["cmd"]
    if text.startswith(ct):
        html_ += f'<span class="cmd">{e(ct)}</span>'
        text = text[len(ct):]
    show_guard = x.get("guard") and x.get("answer") and x.get("kept", 0) > 0
    if show_guard and x["guard"] in text:
        a, _, b = text.partition(x["guard"])
        html_ += (blanks_html(a) + f'<span class="guard" data-ans="ans-{uid}">{blanks_html(x["guard"])}</span>' + blanks_html(b))
    else:
        html_ += blanks_html(text)
    return html_

def answer_html(lines):
    out = ""
    for l in lines:
        if l == "": out += '<p class="gap"></p>'
        elif l == "…": out += '<p class="more" aria-label="Part of the answer is left out here">…</p>'
        else: out += "<p>" + re.sub(r"\[[^\]]+\]", lambda m: f'<mark class="kept">{m.group(0)}</mark>', e(l)) + "</p>"
    return out

def toks(x):
    return [t for t in re.findall(r"\[[^\]]+\]", x["prompt"]) if t not in GUARD_TOK and not t.startswith("[need:")]

def row_html(x, rel, text=None):
    hay = " ".join([x["cmd"], x["title"], x["does"], x["section"], ACR.get(x["slug"], "")]).lower()
    return (f'<li data-q="{e(hay)}" data-sec="{topic_id(x["section"])}"><a href="{ai_href(x, rel)}">'
            f'<span class="c">/{e(x["cmd"])}</span><span class="d">{e(text or x["title"])}</span></a></li>')

# ---------------------------------------------------------------- keyboard shortcut step (calm v3)
SC_SRC = {"apple": "https://support.apple.com/en-us/104995",
          "apple_sync": "https://support.apple.com/guide/iphone/use-text-replacements-iph6d01d862/ios",
          "samsung": "https://www.samsung.com/us/support/answer/ANS10013525",
          "gboard": "https://support.google.com/gboard/answer/10742542"}
SC_REPORT = []

def path_steps(*parts):
    return " <i aria-hidden=\"true\">&gt;</i> ".join(f"<b>{e(p)}</b>" for p in parts)

def shortcut_step(x, uid, multi):
    text, status, notes = SC.convert(x["prompt"], x["cmd"])
    code = ";" + x["cmd"] + ("work" if multi and x["edition"] == "work" else "")
    SC_REPORT.append({"cmd": x["cmd"], "edition": x["edition"], "code": code, "status": status, "notes": notes,
                      "chars": len(text), "shortcut_text": text})
    sa = lambda k, label: f'<a href="{SC_SRC[k]}" rel="noopener">{label}</a>'
    m = re.search(r"At the end I give: (.*?)\. (?:Words in round brackets refer to these\. )?Here is my text:$", text)
    after_line = (f'<p class="kbd-after">After it appears, add: {e(m.group(1))}.</p>' if m else
                  '<p class="kbd-after">After it appears, paste or type your text.</p>')
    return f"""<details class="kbd" id="kbd-{uid}">
<summary>{I_CHEV}<span>Use this often? Make your phone type it for you.</span></summary>
<div class="kbd-in">
<p>Save this version once as a keyboard shortcut. Then type <code class="sc">{e(code)}</code> in any app and your phone writes the whole prompt. It ends with "Here is my text:", so you add your part after it.</p>
<p class="kbd-l">Shortcut version</p>
<div class="prompt sc-text" id="sct-{uid}">{e(text)}</div>
{after_line}
<div class="actions"><button type="button" class="sbtn" data-copy="{e(text)}">{I_COPY}{I_OK}<span class="copy-l">Copy shortcut version</span></button></div>
<p>Suggested shortcut: <code class="sc">{e(code)}</code>. Why not <code class="sc">/</code>? AI apps open their own menu when you type /.</p>
<h4>iPhone and iPad</h4>
<ol class="steps">
<li><div>Open {path_steps("Settings", "General", "Keyboard", "Text Replacement")}, then tap <b>+</b>.</div></li>
<li><div>Paste the shortcut version in <b>Phrase</b>.</div></li>
<li><div>Type <code class="sc">{e(code)}</code> in <b>Shortcut</b>, then tap <b>Save</b>.</div></li>
</ol>
<p class="kbd-n">Line breaks become spaces, which is fine for a prompt. {sa("apple", "Source: Apple")}</p>
<h4>Mac</h4>
<p class="kbd-n">The same Text Replacement syncs to your Mac through iCloud when both use the same Apple Account. {sa("apple_sync", "Source: Apple")}</p>
<h4>Samsung Keyboard</h4>
<ol class="steps">
<li><div>Open {path_steps("Settings", "General management", "Samsung Keyboard settings", "Text shortcuts")}, then tap <b>+</b>.</div></li>
<li><div>Type <code class="sc">{e(code)}</code> as the shortcut, paste the shortcut version as the expanded phrase, and tap <b>Add</b>.</div></li>
<li><div>Type <code class="sc">{e(code)}</code>, then tap the suggestion above the keyboard.</div></li>
</ol>
<p class="kbd-n">Menus vary by model. {sa("samsung", "Source: Samsung")}</p>
<h4>Gboard</h4>
<p class="kbd-n">Gboard's own shortcuts are too short to hold a full prompt. Pin it to your clipboard instead: copy the shortcut version, open the clipboard on Gboard, touch and hold the prompt, then tap <b>Pin</b>. {sa("gboard", "Source: Google")}</p>
</div>
</details>"""

def prompt_widget(x, rel, uid, multi):
    tk = toks(x)
    np_ = len([t for t in tk if is_paste(t)]); ni = len(tk) - np_
    hint = ("Paste your text into the box, and tap a red blank to type. Anything you leave empty is copied as it is." if np_ and ni else
            "Paste your text into the box, then copy the prompt." if np_ else
            "Tap a red blank and type. Any blank you leave empty is copied as it is." if ni else
            "Nothing to fill in. Copy it as it is.")
    show_guard = x.get("guard") and x.get("answer") and x.get("kept", 0) > 0
    tl = tested_line(x)
    ans = ""
    if x.get("answer"):
        ans = f"""<section class="sec" aria-labelledby="h-ans-{uid}">
<h{3 if multi else 2} id="h-ans-{uid}">What came back</h{3 if multi else 2}>
<div class="src"><p>A real answer from Claude, given the example details.</p><details><summary>{I_CHEV}See the example</summary><div class="exbox">{e(x['example'])}</div></details></div>
<div class="answer" id="ans-{uid}">{answer_html(x['answer'])}</div>
{'<p class="lesson"><span class="s" aria-hidden="true">/</span>You did not give it, so it left a blank.</p>' if x.get('kept', 0) > 0 else ''}
</section>"""
    else:
        ans = f"""<section class="sec" aria-labelledby="h-ex-{uid}">
<h{3 if multi else 2} id="h-ex-{uid}">A filled-in example</h{3 if multi else 2}>
<div class="exbox solo">{e(x['example'])}</div>
</section>"""
    chk = (f'<section class="sec" aria-labelledby="h-chk-{uid}"><h{3 if multi else 2} id="h-chk-{uid}">Before you send</h{3 if multi else 2}>'
           f'<p class="check">{I_CHECK}<span>{e(x["check"])}</span></p></section>') if x.get("check", "").strip() else ""
    notes = [(TOOL_LONG[k], x["platform_notes"][k]) for k in TAB_ORDER if x.get("platform_notes", {}).get(k)]
    tips = ""
    if notes:
        tips = (f'<details class="tips"><summary>{I_CHEV}Notes for your AI tool</summary><dl>'
                + "".join(f"<dt>{e(n)}</dt><dd>{e(v)}</dd>" for n, v in notes) + "</dl></details>")
    hn = 3 if multi else 2
    return f"""<div class="page-grid pw" data-uid="{uid}"{f' data-exv="{e(json.dumps(x["exv"], ensure_ascii=False))}"' if x.get('exv') else ''}>
<div class="left">
<section class="sec" aria-labelledby="h-prompt-{uid}">
<h{hn} id="h-prompt-{uid}">Your prompt</h{hn}>
<p class="hint js-only">{hint}</p>
<p class="hint no-js">Copy the prompt below and replace each word in [brackets] with your own details.</p>
<div class="prompt">{prompt_body(x, uid)}</div>
{'<p class="ghint js-only">Tap the dotted sentence to see what it did in a real answer.</p>' if show_guard else ''}
<div class="actions js-only">
<button type="button" class="cbtn">{I_COPY}{I_OK}<span class="cbtn-t">Copy prompt</span></button>
{'<button type="button" class="link fillex">Fill in the example</button>' if x.get('exv') else ''}
<button type="button" class="link clearb" hidden>{'Clear my text' if np_ else 'Clear blanks'}</button>
</div>
<p class="vh live" aria-live="polite"></p>
{f'<p class="tested">{e(tl)}</p>' if tl else ''}
{shortcut_step(x, uid, multi)}
{tips}
</section>
</div>
<div class="right">
{ans}
{chk}
</div>
</div>"""

# ---------------------------------------------------------------- home
JOBS = [("Fix what you wrote", "Paste your own text and get it back corrected, shorter, or in the right tone.", "proofread", ["shorter", "tone", "warmer", "formal", "bluf", "plainlanguage"]),
        ("Explain it to me", "Ask about a topic, a word, or a confusing letter, and get it in plain English.", "explain", ["eli5", "jargon", "quizme", "define"]),
        ("Show me how", "Get steps for your own device or problem, one at a time if you like.", "stepbystep", ["techhelp", "fixit", "settings"])]

def ai_by(cmd):
    return next(x for x in AI if x["cmd"] == cmd)

# Hero copy (calm v3, live 2026-12-26); see work/epic/calm-v3/plan.md
HERO_H1 = "Prompt shortcuts for everyday jobs."
HERO_SUB = (f"{N_PROMPTS} tested prompts for ChatGPT, Claude, Gemini and Copilot. "
            "Copy one, add your text, paste it.")

def home():
    rel = ""
    jobs = ""
    for i, (h, s, f, rs) in enumerate(JOBS):
        fx = ai_by(f)
        jobs += (f'<section class="job" aria-labelledby="job{i}"><h2 id="job{i}">{e(h)}</h2><p class="js">{e(s)}</p>'
                 f'<a class="feat" href="{ai_href(fx, rel)}"><span class="c">/{e(fx["cmd"])}</span><span class="t">{e(fx["title"])}</span><span class="d">{e(fx["does"])}</span></a>'
                 f'<ul class="rows jrows">' + "".join(f'<li><a href="{ai_href(ai_by(c), rel)}"><span class="c">/{e(c)}</span><span class="d">{e(ai_by(c)["title"])}</span></a></li>' for c in rs) + "</ul></section>")
    chips = '<button class="chip" type="button" data-sec="all" aria-pressed="true">All</button>' + "".join(
        f'<button class="chip" type="button" data-sec="{topic_id(s)}" aria-pressed="false">{e(s)}</button>' for s in TOPIC_ORDER)
    groups = ""
    for ed, sname, xs in SECTIONS:
        groups += (f'<section class="group" id="{sec_id(ed, sname)}" data-sec="{topic_id(sname)}"><h3>{e(sname)}</h3><ul class="rows">'
                   + "".join(row_html(x, rel) for x in xs) + "</ul></section>")
    apps = ""
    for a in APP_ORDER:
        xs = [x for x in APPS if x["app"] == a]
        meta = APP_META[a]
        note = "This is GitHub Copilot, the coding assistant, not Microsoft Copilot." if a == "GitHub Copilot" else ""
        apps += (f'<details class="appg" id="app-{APP_ID[a]}"><summary>{I_CHEV}<span class="an">{e(a)}</span><span class="ac">{len(xs)} commands</span></summary>'
                 + (f'<p class="grp-n">{e(note)}</p>' if note else "")
                 + '<ul class="rows">' + "".join(
                     f'<li><a href="{x["slug"]}/"><span class="c">/{e(x["cmd"])}</span><span class="d">{e(x["does"].split(". ")[0].rstrip("."))}</span></a></li>' for x in xs)
                 + f'</ul><p class="grp-src"><a href="{e(meta["source"])}" rel="noopener">{e(a)}\'s own list of commands</a></p></details>')
    body = f"""<div class="wrap">
<section class="hero">
<div class="lead">
<h1 class="line">{HERO_H1}</h1>
<p class="sub">{HERO_SUB}</p>
</div>
<form class="search" id="search" role="search" onsubmit="return false">
<span class="sl" aria-hidden="true">/</span>
<label class="vh" for="q">Search prompts by task or name</label>
<input id="q" type="search" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="go" placeholder="What do you need help with?">
<button class="clear" id="clr" type="button" aria-label="Clear search"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
</form>
<figure class="pdemo" id="demo" aria-labelledby="demo-cap">
<p class="dhead"><span class="dc">/proofread</span><span class="dt">Fix spelling and grammar</span></p>
<div class="ba">
<p class="dl">You wrote</p>
<p class="before">Had a <span class="x">grate</span> time at the lake this <span class="x">weekend, the</span> kids caught <span class="x">there</span> first <span class="x">fish and</span> we <span class="x">didnt</span> want to leave!</p>
<p class="dl">What came back</p>
<p class="after">Had a <b>great</b> time at the lake this <b>weekend. The</b> kids caught <b>their</b> first <b>fish, and</b> we <b>didn't</b> want to leave!</p>
</div>
<div class="dfoot">
<figcaption id="demo-cap">A real answer from Claude, trimmed to the fixed line.</figcaption>
<a class="rbtn" href="proofread/">Use <span class="k">/proofread</span></a>
</div>
</figure>
<script>(function(){{var d=document.getElementById('demo');if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;d.classList.add('pre');var x=d.querySelectorAll('.x');x.forEach(function(e,i){{e.style.transitionDelay=(i*120)+'ms'}});setTimeout(function(){{d.classList.remove('pre');d.querySelector('.after').style.transitionDelay='650ms'}},350)}})();</script>
<p class="cite">Most writing help people ask AI for is fixing their own text, not writing from scratch. <a href="https://www.nber.org/papers/w34255" rel="noopener">Source: National Bureau of Economic Research (NBER), 2025</a></p>
</section>
<div class="jobs" id="jobs">{jobs}</div>
<p class="cite-m">Most writing help people ask AI for is fixing their own text, not writing from scratch. <a href="https://www.nber.org/papers/w34255" rel="noopener">Source: National Bureau of Economic Research (NBER), 2025</a></p>
<h2 class="libhead" id="prompts">All {N_PROMPTS} prompts</h2>
<section class="lib libgrid" aria-labelledby="prompts">
<div class="chips js-only" id="chips" role="group" aria-label="Topics">{chips}</div>
<div>
<p class="status" id="status" aria-live="polite">Grouped by topic</p>
<div class="list" id="list">{groups}</div>
<div class="results" id="results" hidden></div>
<div class="empty" id="empty" hidden><p>Nothing matches that. Try a shorter word, or <button type="button" id="reset">show every prompt</button>.</p></div>
</div>
</section>
<section class="extra" id="apps" aria-labelledby="apps-h">
<h2 class="libhead" id="apps-h">Slash commands in your apps</h2>
<p class="sub">These are different: real commands built into Slack, Notion, Discord, Obsidian, Microsoft Teams and GitHub Copilot, checked against each app's own help pages. Type them in the app's message box or editor.</p>
<div class="appgs">{apps}</div>
<p class="sub alsokey">On a website? Press the / key on YouTube, GitHub or Gmail to jump to search. <a href="search-key/">How the / key works</a></p>
</section>
<section class="extra" id="skills" aria-labelledby="more-h">
<h2 class="libhead" id="more-h">More from Slash Guide</h2>
<ul class="rows morel">
<li><a href="skills/grill-me/"><span class="c">Grill me</span><span class="d">A skill that has the AI interview you, one question at a time, before it writes anything</span></a></li>
<li><a href="how-to-use/"><span class="c">How to use</span><span class="d">Paste a prompt in any AI tool, avoid the / menu, and make ;tldr type the whole prompt</span></a></li>
<li><a href="downloads/"><span class="c">Free PDFs</span><span class="d">Every prompt in a printable Portable Document Format (PDF) file, no email needed</span></a></li>
</ul>
</section>
</div>"""
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": "Slash Guide", "url": SITE_URL + "/",
          "potentialAction": {"@type": "SearchAction", "target": SITE_URL + "/?q={search_term_string}", "query-input": "required name=search_term_string"}}
    return page("Slash Guide: prompt shortcuts for everyday jobs",
                f"{N_PROMPTS} tested prompts for ChatGPT, Claude, Gemini and Copilot. Copy one, add your text, paste it. Fix what you wrote, get things explained, and get step-by-step help.",
                body, "", "/", "", None, ld, body_cls="home")

# ---------------------------------------------------------------- prompt and app command pages
MULTI_H1 = {"reply": "Reply to a message or an email", "prosandcons": "Weigh the pros and cons"}

def app_block(x, rel, lvl):
    h = f"h{lvl}"
    meta = APP_META[x["app"]]
    pre = f'<p class="note"><b>Before you start:</b> {e(meta["prereq"])}</p>' if meta.get("prereq") else ""
    srcs = "".join(f'<li><a href="{e(u)}" rel="noopener">{e(re.sub(r"^https?://", "", u))}</a></li>' for u in x["sources"])
    pd = (f'<section class="sec"><{h}>Is it different on phone or desktop?</{h}><p>{e(x["platform_differences"])}</p></section>'
          if x.get("platform_differences") else "")
    return f"""<div class="page-grid">
<div class="left">
<section class="sec"><{h}>How do I type it?</{h}>
<p class="hint">Words in [brackets] are yours to fill in. Leave out the brackets.</p>
<div class="prompt mono">{e(x['syntax'])}</div>
<div class="actions">{copy_btn(x['syntax'], 'Copy command', 'cbtn')}</div>
</section>
<section class="sec"><{h}>Example</{h}><div class="exbox solo mono">{e(x['example'])}</div><div class="actions">{copy_btn(x['example'], 'Copy example', 'link')}</div></section>
</div>
<div class="right">
<section class="sec"><{h}>Where do I type it?</{h}><p>{e(x['where'])}</p>{pre}</section>
<section class="sec"><{h}>What are the limits?</{h}><p>{e(x['limits'])}</p></section>
{pd}
<section class="sec"><{h}>Where is this from?</{h}><p>A real command built into {e(x['app'])}, checked against its own help pages on 2026-12-11.</p><ul class="srcl">{srcs}</ul></section>
</div>
</div>"""

def more_rows(rows_html_, heading):
    return f'<section class="sec more pend" aria-label="{e(heading)}"><h2>{e(heading)}</h2><ul class="rows">{rows_html_}</ul></section>'

def related_ai(x, n=4):
    xs = next(s[2] for s in SECTIONS if (s[0], s[1]) == (x["edition"], x["section"]))
    i = xs.index(x)
    return (xs[i + 1:] + xs[:i])[:n]

def item_page(slug, uses):
    rel = "../"
    first = uses[0]
    cmd = "/" + first["cmd"]
    acr = ACR.get(slug, "")
    ai_uses = [u for u in uses if u["kind"] == "ai"]
    app_uses = [u for u in uses if u["kind"] == "app"]
    if ai_uses:
        a0 = ai_uses[0]
        multi = len(ai_uses) > 1
        h1 = MULTI_H1.get(slug) if multi else a0["title"]
        dek = "" if multi else f'<p class="dek">{e(a0["does"])}</p>'
        topic = '<p class="topics">' + "".join(dict.fromkeys(f'<a class="topic" href="../#{sec_id(u["edition"], u["section"])}">{e(u["section"])}</a>' for u in ai_uses)) + "</p>"
        main = ""
        for u in ai_uses:
            uid = f'{slug}-{u["edition"]}'
            if multi:
                main += (f'<section class="usehead" id="{u["edition"]}" aria-labelledby="uh-{uid}"><p class="label sm">{e(USE_LABEL[u["edition"]])}</p>'
                         f'<h2 id="uh-{uid}">{e(u["title"])}</h2><p class="dek">{e(u["does"])}</p></section>')
            main += prompt_widget(u, rel, uid, multi)
        for u in app_uses:
            main += (f'<section class="usehead" id="app" aria-labelledby="uh-app"><p class="label sm">Also a command in {e(u["app"])}</p>'
                     f'<h2 id="uh-app">{e(cmd)} in {e(u["app"])}</h2><p class="dek">{e(u["does"])}</p></section>' + app_block(u, rel, 3))
        rels = related_ai(a0)
        more = more_rows("".join(row_html(r, rel) for r in rels), f"More in {a0['section']}")
        more += f'<p class="moreall"><a href="../#{sec_id(a0["edition"], a0["section"])}">All {e(a0["section"])} prompts</a></p>'
        head = f"""<header class="phead">
<p class="label">{e(cmd)}{f' <span class="acr">{e(acr)}</span>' if acr else ''}</p>
<h1>{e(h1)}</h1>
{dek}
{topic}
</header>"""
        body = f'<div class="wrap ppage">{back(rel)}{head}{main}{more}</div>'
        acr_t = f" ({acr})" if acr else ""
        title = f"{h1} ({cmd}) · Slash Guide"
        does = " ".join(u["does"] for u in ai_uses)
        desc = f"{cmd}{acr_t}: {does} A tested, copy-ready AI prompt: fill in the blanks, copy it, and see a real answer."
        crumbs_ld = [("Slash Guide", "/"), ("Prompts", "/#prompts"), (cmd, f"/{slug}/")]
        body_cls = "prompt-page"
    else:
        a = first["app"]
        sib = [x for x in APPS if x["app"] == a]
        i = sib.index(first)
        rels = (sib[i + 1:] + sib[:i])[:4]
        rows = "".join(f'<li><a href="../{r["slug"]}/"><span class="c">/{e(r["cmd"])}</span><span class="d">{e(r["does"].split(". ")[0].rstrip("."))}</span></a></li>' for r in rels)
        apps_s = " and ".join(dict.fromkeys(u["app"] for u in uses))
        main = ""
        for u in uses:
            if len(uses) > 1:
                main += f'<section class="usehead"><p class="label sm">In {e(u["app"])}</p><h2>{e(cmd)} in {e(u["app"])}</h2><p class="dek">{e(u["does"])}</p></section>'
            main += app_block(u, rel, 3 if len(uses) > 1 else 2)
        head = f"""<header class="phead">
<p class="label">{e(apps_s)} command</p>
<h1 class="mono-h">{e(cmd)}{f' <span class="acr">{e(acr)}</span>' if acr else ''}</h1>
{'' if len(uses) > 1 else f'<p class="dek">{e(first["does"])}</p>'}
<a class="topic" href="../#app-{APP_ID[a]}">All {e(a)} commands</a>
</header>"""
        more = more_rows(rows, f"More in {a}")
        body = f'<div class="wrap ppage">{back(rel, "All app commands", "../#apps")}{head}{main}{more}</div>'
        acr_t = f" ({acr})" if acr else ""
        title = f"{cmd} in {apps_s}{acr_t}: {first['does'].split('. ')[0].rstrip('.')} | Slash Guide"
        desc = f"How to use {cmd} in {apps_s}: syntax, where to type it, limits and an example, checked against the official help pages."
        crumbs_ld = [("Slash Guide", "/"), ("App commands", "/#apps"), (cmd, f"/{slug}/")]
        body_cls = "app-page"
    if len(desc) > 300: desc = desc[:297].rsplit(" ", 1)[0] + "…"
    return page(title, desc, body, rel, f"/{slug}/", "", crumbs_ld, body_cls=body_cls)

# ---------------------------------------------------------------- search-key (the / key on websites)
def search_key_page():
    rel = "../"
    wk = "".join(f"<li>{e(w)}</li>" for w in SK["works"] if w != "Slash Guide") + "<li>Slash Guide (this site)</li>"
    srcs = "".join(f'<a href="{e(u)}" rel="noopener">{e(re.sub(r"^https?://", "", u))}</a>' for u in SK["sources"])
    body = f"""<div class="wrap">
{crumb(rel, [("Library", "../"), ("App commands", "../#apps"), ("The / key", None)])}
<header class="head"><div>
<h1>The <span class="m red">/</span> key</h1>
<p class="lede">{e(SK['does'])}</p>
{works(["YouTube", "GitHub", "Gmail"], "Works on")}
</div>
<div class="side-acts"><a class="btn p" href="../#search">Try it here: press / {icon("arrow", 16)}</a><a class="btn" href="../#apps">All app commands {icon("arrow", 16)}</a></div>
</header>
<div class="body"><article class="main">
<section><h2>How do I use it?</h2><p>{e(SK['add'])}</p><div class="callout"><p><b>Example:</b> {e(SK['example'])}</p></div></section>
<section><h2>Where does it work?</h2><ul class="give">{wk}</ul><p class="ptip">On a computer, in your web browser. It is a key you press, not a command you type into a box.</p></section>
<section><h2>Where is this from?</h2><div class="srcs">{srcs}</div></section>
</article>
<aside class="side"><div class="sbox"><h2>At a glance</h2><dl class="glance"><dt>Type</dt><dd>Keyboard shortcut</dd><dt>Works on</dt><dd>Computer browsers</dd><dt>Cost</dt><dd>Free</dd></dl></div></aside>
</div></div>"""
    return page("The / key: jump to search on YouTube, GitHub and Gmail | Slash Guide",
                "Press / on YouTube, GitHub, Gmail and Slash Guide to jump straight to the search box, no mouse needed.",
                body, rel, "/search-key/", "apps", [("Library", "/"), ("App commands", "/#apps"), ("The / key", "/search-key/")])

# ---------------------------------------------------------------- grill me
GM_SKILL = (MOCK / "grill-me" / "SKILL.md").read_text().strip() + "\n"
GM_PROMPT = ("Before you write anything, interview me one question at a time. With each question, give your best guess so I can just say yes. "
             "Start with who it's for, what matters most, and what I need back, then the details. When you could explain the plan back to me, "
             "sum it up in five lines or fewer and ask, \"Shall I start?\" Don't write the finished piece until I say yes.")
SRC = {
    "claude": "https://support.claude.com/en/articles/12512180-using-skills-in-claude",
    "chatgpt": "https://help.openai.com/en/articles/20001066-skills-in-chatgpt",
    "copilot": "https://support.microsoft.com/en-us/microsoft-365-copilot/create-edit-skills-copilot",
    "ghcopilot": "https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills",
    "gemini": "https://support.google.com/gemini/answer/17094296",
    "gems": "https://support.google.com/gemini/answer/18560919",
    "matt": "https://github.com/mattpocock/skills",
}

def grill_me():
    rel = "../../"
    fm, _, rest = GM_SKILL.partition("---\n")[2].partition("---\n")
    skill_html = f'<span class="fm">---\n{e(fm)}---</span>\n{e(rest)}'
    t_claude = f"""<span class="plan">Free, Pro, Max, Ultra, Team and Enterprise plans</span>
{ol([f"Turn on file creation: {path_html('Settings', 'Capabilities', 'Code execution and file creation')} (newer layout: Create and edit files).",
     '<a class="inl" href="grill-me.zip" download>Download the .zip for Claude</a>. Claude wants the folder zipped, with SKILL.md inside.',
     f"Open {path_html('Plugins', 'Add', 'Upload plugin')} and pick the .zip. Older layout: {path_html('Customize', 'Skills', '+', 'Create skill', 'Upload a skill')}.",
     'Start a new chat and type "grill me".'])}
<p class="note">Enterprise: an owner must turn on skills first. Team: on by default, but an owner can turn off uploads. Source: <a href="{SRC['claude']}" rel="noopener">Use skills in Claude</a>.</p>"""
    t_chatgpt = f"""<span class="plan">Business, Enterprise, Healthcare and Edu plans</span>
{ol([f"In the sidebar, open {path_html('Plugins', 'Skills')}.",
     f'Select {path_html("Add", "Upload from your computer")} and pick <a class="inl" href="SKILL.md" download>SKILL.md</a>.',
     'ChatGPT scans it first. Then type "grill me". ChatGPT uses the skill when it fits.'])}
<p class="note">If Upload is missing, ask your workspace admin. On Free, Go, Plus or Pro? Use the text shortcut below, or paste the skill text into the chat. Source: <a href="{SRC['chatgpt']}" rel="noopener">Skills in ChatGPT</a>.</p>"""
    t_copilot = f"""<span class="plan">Microsoft Copilot (Premium)</span>
{ol([f"In Microsoft Copilot, open {path_html('Home')}, right-click {path_html('Agents')} and choose {path_html('More agents')}.",
     f'From the {path_html("Add")} menu, choose {path_html("Upload skill")} and pick <a class="inl" href="SKILL.md" download>SKILL.md</a> (the .zip works too).',
     'Check the name and description, then save. Type "grill me", or pick the skill yourself.'])}
<p class="note">Not on Copilot Chat (Basic). Source: <a href="{SRC['copilot']}" rel="noopener">Create and edit skills with Copilot</a>.<br>GitHub Copilot (the coding assistant): save it as <code class="c">~/.copilot/skills/grill-me/SKILL.md</code>, then type /grill-me. Check your plan. Source: <a href="{SRC['ghcopilot']}" rel="noopener">Add skills to Copilot CLI</a>.</p>"""
    t_gemini = f"""<span class="plan">Personal Google account, age 18 or over</span>
{ol([f"Open gemini.google.com or the Gemini app on a Mac. Uploading works only there, not on phones.",
     f"In the sidebar, open {path_html('Customize', 'Skills')}. If you don't see Customize, click More first.",
     f'Click {path_html("Create", "Upload")} and pick <a class="inl" href="SKILL.md" download>SKILL.md</a> (the .zip works too). Review it, then click Create.',
     'Type / and choose grill-me, or just say "grill me".'])}
<p class="note">Work or school account? Skills are coming; use the text shortcut below for now. Google is replacing Gems with skills. Sources: <a href="{SRC['gemini']}" rel="noopener">Create and manage skills for Gemini Apps</a>, <a href="{SRC['gems']}" rel="noopener">From Gems to skills</a>.</p>"""
    t_hark = f"""<span class="plan n">Hark calls skills specialties</span>
{ol(['Tap <b>Copy the skill</b> above.', 'Paste it into a Hark chat and say: "Save this as a specialty called Grill me."', 'Next time, just say "grill me" before you ask for anything.'])}
<p class="note">Hark does not publish step-by-step help for specialties yet, so these are the steps we use.</p>"""
    tab_html = tabs("gm", [("claude", "Claude", t_claude), ("chatgpt", "ChatGPT", t_chatgpt), ("copilot", "Copilot", t_copilot),
                           ("gemini", "Gemini", t_gemini), ("hark", "Hark", t_hark)], "Install steps by AI tool")
    pairs = ""
    for s in ("assumptions", "devilsadvocate", "critique"):
        x = next(x for x in AI if x["slug"] == s)
        pairs += f'<a class="rel" href="{rel}{s}/"><b>/{s}</b><small>{e(x["does"])}</small></a>'
    body = f"""<div class="wrap">
{crumb(rel, [("Library", rel), ("Skills / Specialties", rel + "#skills"), ("Grill me", None)])}
<header class="head">
<div>
<h1>Grill me</h1>
<p class="lede">The AI interviews you, one question at a time, before it writes anything. You get a better first draft because it knows what you actually need.</p>
{works(["Claude", "ChatGPT", "Copilot", "Gemini", "Hark"])}
</div>
<div class="side-acts">
{copy_btn(GM_SKILL, "Copy the skill", "btn p")}
<a class="btn" href="#shortcut">Add as text shortcut <kbd>;grill</kbd></a>
<a class="btn" href="SKILL.md" download>Download .md <kbd>SKILL.md</kbd></a>
</div>
</header>
<div class="body">
<article class="main">
<section>
<h2>What does it look like?</h2>
<p class="h2s">You ask for something. Before writing, it asks what it needs to know, with its best guess so you can just say yes.</p>
<div class="demo" role="img" aria-label="Example chat: you ask for a welcome email, the AI asks who it is for and what readers should do, with a best guess each time.">
<p class="who r">You</p>
<p class="b you">Grill me. I want to write a welcome email for new customers.</p>
<p class="who">AI</p>
<p class="b ai"><span class="q">1. Who is it for: first-time buyers, or people who signed up but haven't bought yet?</span><span class="guess"><b>My guess:</b> first-time buyers, right after their first order.</span></p>
<p class="b you">Yes, first-time buyers.</p>
<p class="b ai"><span class="q">2. What's the one thing they should do after reading it?</span><span class="guess"><b>My guess:</b> save your contact details and know how to reach you.</span></p>
</div>
<div class="pts">
<p class="pt"><b>One at a time</b>No wall of twenty questions. Each answer shapes the next.</p>
<p class="pt"><b>Its best guess first</b>Say "yes" to move fast, or correct it.</p>
<p class="pt"><b>You say when to start</b>It sums up the plan and waits for your go.</p>
</div>
</section>
<section id="install">
<h2>How do I install it?</h2>
<p class="h2s">Pick your AI tool. Steps come from each company's help pages, checked 2026-12-11.</p>
{tab_html}
</section>
<section id="shortcut"><div class="tx sm">
<div>
<h2>No install? Type ;grill.</h2>
<p>Works in any AI chat. Save it once on your iPhone or Mac and it expands to the full prompt.</p>
<ol class="steps">
<li><div>Tap <b>Copy prompt</b>.</div></li>
<li><div>iPhone: Settings › General › Keyboard › Text Replacement › +. Mac: System Settings › Keyboard › Text Replacements.</div></li>
<li><div>Paste it as the Phrase. Type <b>;grill</b> as the Shortcut.</div></li>
</ol>
<div class="txbtns">{copy_btn(GM_PROMPT, "Copy prompt", "btn p")}<a class="btn" href="{rel}how-to-use/#text-replacement">Android and Windows</a></div>
</div>
<div class="kb" aria-hidden="true"><div class="lab2">Text Replacement</div><div class="f"><small>Phrase</small>Before you write anything, interview me one question at a time…</div><div class="f"><small>Shortcut</small><b>;grill</b></div></div>
</div></section>
<section>
<h2>What's in the skill?</h2>
<p class="h2s">Plain instructions. Read it before you install it, like any skill.</p>
<div class="box"><div class="fbar"><code>grill-me/SKILL.md</code><div class="mini">{copy_btn(GM_SKILL, "Copy")}<a class="copy" href="SKILL.md" download>{icon("download", 16)}<span class="copy-l">Download</span></a></div></div>
<pre>{skill_html}</pre></div>
</section>
</article>
<aside class="side">
<div class="sbox"><h2>At a glance</h2><dl class="glance"><dt>Type</dt><dd>Skill / Specialty</dd><dt>Text shortcut</dt><dd><span class="m">;grill</span></dd><dt>File</dt><dd>SKILL.md, under 1 KB</dd><dt>Best for</dt><dd>Emails, plans, briefs</dd><dt>Cost</dt><dd>Free</dd></dl></div>
<div class="sbox"><h2>Pairs well with</h2>{pairs}</div>
<p class="credit">Our plain-English version of an idea from Matt Pocock's open <a href="{SRC['matt']}" rel="noopener">grill-me skill</a> (MIT license).</p>
</aside>
</div></div>"""
    return page("Grill me: a skill that interviews you before AI writes anything | Slash Guide",
                "Grill me is a free skill (Hark calls it a specialty) that has the AI ask you questions, one at a time, before it writes anything. Install steps for Claude, ChatGPT, Copilot, Gemini and Hark.",
                body, rel, "/skills/grill-me/", "skills",
                [("Library", "/"), ("Skills / Specialties", "/#skills"), ("Grill me", "/skills/grill-me/")])

# ---------------------------------------------------------------- how to use
PL = json.loads((RS / "out_platforms.json").read_text())

def how_to_use():
    rel = "../"
    sv = PL["save_to_reuse"]
    def src_a(u, label="Source"):
        return f'<a href="{e(u)}" rel="noopener">{label}</a>' if u else ""
    # 1 paste
    paste_tabs = tabs("paste", [(k, TOOL_LONG[k], f"<p>{e(PL['paste_and_run']['notes'][k])}</p>") for k in TAB_ORDER], "Notes by AI tool")
    # 3 save
    def chatgpt_panel():
        ci, pj = sv["chatgpt"][0], sv["chatgpt"][1]
        return f"""<h3>Save it in a Project</h3><span class="plan n">Check your plan: OpenAI says Projects depend on plan</span>
{ol([e(s) for s in pj['steps']])}
<p class="note">Project instructions apply only to chats inside that project. {src_a(pj['source'], 'Projects in ChatGPT')}</p>
<h3>Or add it to custom instructions</h3><span class="plan">All plans. Up to 1,500 characters on Free and Go, 5,000 on paid plans</span>
{ol([e(s) for s in ci['steps_web']])}
<p class="note">Custom instructions apply to every chat, so they suit a standing rule more than a one-off task. On iPhone and Android: Settings › Customize ChatGPT. {src_a(ci['source'], 'Custom instructions')}</p>
<p class="note">Skills in ChatGPT are listed for Business, Enterprise, Healthcare and Edu plans ({src_a(SRC['chatgpt'], 'Skills in ChatGPT')}). Custom GPTs are being retired, so we don't suggest building one ({src_a(sv['chatgpt'][3]['source'], 'OpenAI retirement page')}).</p>"""
    def claude_panel():
        ins, pj, sk = sv["claude"]
        return f"""<h3>Save it in a Project</h3><span class="plan n">Free accounts get up to 5 projects. Check your plan</span>
{ol([e(s) for s in pj['steps']])}
<p class="note">These steps are for classic projects. Claude's help pages disagree on whether project instructions need a paid plan. {src_a(pj['source'], 'Create and manage projects')}</p>
<h3>Or save it as a skill</h3><span class="plan">Free, Pro, Max, Ultra, Team and Enterprise plans</span>
{ol([e(s) for s in sk['steps']])}
<p class="note">A skill is a folder with a SKILL.md file. See <a href="../skills/grill-me/">Grill me</a> for a ready-made one. {src_a(sk['source'], 'Use skills in Claude')}</p>"""
    def copilot_panel():
        sp, ci, pg = sv["copilot"]
        return f"""<h3>Save the prompt</h3><span class="plan n">Documented for work or school accounts. Personal accounts: check your plan</span>
{ol([e(s) for s in sp['steps']])}
<p class="note">{src_a(sp['source'], 'Save your favorite prompts')}</p>
<h3>Or add custom instructions</h3>
{ol([e(s) for s in ci['steps']])}
<p class="note">Custom instructions apply to every chat. {src_a(ci['source'], 'Customize how Copilot responds')}</p>"""
    def gemini_panel():
        items = sv["gemini"]
        sk = next(i for i in items if "kill" in i["feature"])
        ins = next((i for i in items if "nstruction" in i["feature"]), None)
        out = f"""<h3>Save it as a skill</h3><span class="plan">Personal Google account, age 18 or over</span>
{ol([e(s) for s in sk['steps']])}
<p class="note">Google is replacing Gems with skills: Gems on personal accounts are removed on 2026-12-17 and turned into skills for you. Work and school accounts get skills later. {src_a(SRC['gemini'], 'Create and manage skills')}, {src_a(SRC['gems'], 'From Gems to skills')}</p>"""
        if ins:
            out += f"""<h3>Or add instructions for every chat</h3>{ol([e(s) for s in ins['steps']])}<p class="note">{src_a(ins['source'], 'Instructions for Gemini')}</p>"""
        return out
    def hark_panel():
        h = sv["hark"][0]
        return f"""<h3>Save it as a specialty</h3><span class="pending">Steps not yet confirmed by Hark's help pages</span>
{ol([e(s) for s in h['steps']])}
<p class="note">Hark calls skills specialties. Hark says every feature is in every plan. {src_a(h['source'], 'Using Hark')}</p>"""
    save_tabs = tabs("save", [("chatgpt", "ChatGPT", chatgpt_panel()), ("claude", "Claude", claude_panel()), ("copilot", "Microsoft Copilot", copilot_panel()),
                              ("gemini", "Google Gemini", gemini_panel()), ("hark", "Hark", hark_panel())], "Save steps by AI tool")
    tr = PL["text_replacement"]
    ip, mac = tr["iphone"], tr["mac"]
    andr, win = tr.get("android_gboard") or tr.get("android") or {}, tr["windows"]
    semi = lambda t: t.replace("/tldr", ";tldr")   # keyboard shortcuts start with ; not / (AI apps open a menu on /)
    mac_steps = [e(semi(s)) for s in mac["steps"]]
    menu = PL["slash_menu"]
    sm_rows = [("ChatGPT", "Opens a menu of actions for the chat (web) or app commands (desktop)."),
               ("Claude", "Opens a menu of options, commands and your skills."),
               ("Microsoft Copilot", "At work or school: opens a menu to pick a file, person, meeting or email."),
               ("Google Gemini", "Opens your skills list. Google says this is moving to @."),
               ("Hark", "No slash menu is documented.")]
    sm_tbl = '<table class="tbl"><thead><tr><th scope="col">Tool</th><th scope="col">What typing / does</th></tr></thead><tbody>' + "".join(
        f"<tr><td>{e(a)}</td><td>{e(b)}</td></tr>" for a, b in sm_rows) + "</tbody></table>"
    sm_src = sorted({u for k in ("chatgpt", "claude", "copilot", "gemini") for u in menu[k].get("sources", [])})
    andr_steps = andr.get("steps", [])
    pin = andr.get("official_alternative", {})
    body = f"""<div class="wrap">
{crumb(rel, [("Library", "../"), ("How to use", None)])}
<header class="head" style="grid-template-columns:1fr"><div>
<h1>How to use a prompt in any AI tool</h1>
<p class="lede">A label like /tldr is not a button inside an artificial intelligence (AI) app. It is a short name for a full prompt. Paste the full prompt, or set up your phone or computer so typing ;tldr writes it for you.</p>
<nav class="toc" aria-label="On this page"><a href="#paste">Paste and run</a><a href="#slash-menu">The / menu</a><a href="#save">Save to reuse</a><a href="#text-replacement">Keyboard shortcuts</a></nav>
</div></header>
<div class="guide">
<section id="paste" aria-labelledby="paste-h">
<h2 id="paste-h">How do I paste and run a prompt?</h2>
<p class="h2s">The same five steps in every tool.</p>
{ol([e(s) for s in PL['paste_and_run']['steps']])}
<h3 style="margin:28px 0 12px">Notes for your tool</h3>
{paste_tabs}
</section>
<section id="slash-menu" aria-labelledby="sm-h">
<h2 id="sm-h">Why does a menu pop up when I type /?</h2>
<p class="h2s">Most AI tools use the slash for their own menu. None of those menus hold Slash Guide shortcuts.</p>
<div class="callout"><span class="pending">Tip still being tested on every tool</span>
<p><b>Paste the whole prompt. Don't type the slash first.</b> When the full prompt goes in at once, no menu gets in the way.</p></div>
{sm_tbl}
<h3 style="margin:26px 0 10px">If a menu still opens</h3>
{ol(["Keep typing, or press Space.", "Don't press Enter while a menu item is highlighted. Enter may pick the item instead of sending.", "Using a keyboard shortcut? Start it with ; instead of /, for example ;tldr, so the menu never opens.", "If a tool keeps grabbing the slash, paste the prompt from a notes app."])}
<p class="note">Sources: {", ".join(f'<a href="{e(u)}" rel="noopener">{e(re.sub(r"^https?://", "", u).split("/")[0] + " (" + u.rstrip("/").split("/")[-1].split("?")[0].replace(".md", "").replace("-", " ")[:40] + ")")}</a>' for u in sm_src)}</p>
</section>
<section id="save" aria-labelledby="save-h">
<h2 id="save-h">How do I save a prompt to reuse it?</h2>
<p class="h2s">Each tool has its own way. Plans are only named where the company's help page names them.</p>
{save_tabs}
</section>
<section id="text-replacement" aria-labelledby="tr-h">
<h2 id="tr-h">How do I make my phone type a whole prompt?</h2>
<p class="h2s">Use your keyboard's text replacement. Save the prompt once, then type its short code in any app. Start the code with ; rather than /, because AI apps open their own menu when you type /.</p>
<p>Every prompt page has a <b>shortcut version</b> under "Use this often?". It ends with "Here is my text:", so nothing needs filling in mid-sentence after it appears.</p>
<div class="dev">
<div id="iphone"><h3>iPhone and iPad</h3>{ol([e(semi(s)) for s in ip['steps']])}
<p class="note">Line breaks in the prompt become spaces. To sync to your other Apple devices, turn on iCloud Drive and use the same Apple Account. {src_a('https://support.apple.com/en-us/104995', 'Apple: Text Replacement')}, {src_a(ip['source'], 'Apple: sync')}</p></div>
<div id="mac"><h3>Mac</h3>{ol(mac_steps)}
<p class="note">Apple says text replacement doesn't work in every app. Turn off "Use smart quotes and dashes" if your prompt has two hyphens in a row. {src_a((mac.get('sources') or [mac.get('source', '')])[0], 'Apple: Replace text on Mac')}</p></div>
<div id="samsung"><h3>Samsung Keyboard</h3>
{ol(["Open Settings, General management, Samsung Keyboard settings, Text shortcuts.", "Tap +.", "Type ;tldr as the shortcut and paste the full prompt as the expanded phrase, then tap Add.", "Type ;tldr and tap the suggestion above the keyboard."])}
<p class="note">Menus vary by model; older phones list it under Language and input. {src_a('https://www.samsung.com/us/support/answer/ANS10013525', 'Samsung: Text shortcuts')}</p></div>
<div id="android"><h3>Android (Gboard)</h3>
<p>Gboard's own shortcuts are too short to hold a full prompt. <b>Pin the prompt to your clipboard instead.</b></p>{ol([e(s) for s in pin.get('steps', [])])}
<p class="note">{src_a(pin.get('source', ''), 'Google: Gboard clipboard')}</p></div>
<div id="windows"><h3>Windows</h3>
<p>Windows has no built-in text replacement for every app. The official option is to pin prompts in clipboard history.</p>
{ol([e(s) for s in win['clipboard_history']['steps']])}
<p class="note">Clipboard history keeps 25 recent items, and pinned items stay after a restart. Word and Outlook AutoCorrect can also expand text, but only up to 255 characters, which is too short for most prompts. {src_a(win['clipboard_history']['source'], 'Microsoft: Using the clipboard')}</p></div>
</div>
</section>
<p class="note" style="margin-top:40px">Checked against each company's help pages on {e(PL['checked'])}.</p>
</div></div>"""
    return page("How to use an AI prompt in ChatGPT, Claude, Copilot, Gemini and Hark | Slash Guide",
                "Step-by-step: paste and run a prompt, avoid the / menu, save a prompt to reuse, and make ;tldr type the full prompt on iPhone, Mac, Samsung, Android and Windows.",
                body, rel, "/how-to-use/", "how", [("Library", "/"), ("How to use", "/how-to-use/")])

# ---------------------------------------------------------------- downloads
def downloads():
    eds = []
    gdir = RS / "editions_final" if (RS / "editions_final" / "guide_everyday.json").exists() else ED
    GUIDE = {"everyday": json.loads((gdir / "guide_everyday.json").read_text()), "work": json.loads((gdir / "guide_work.json").read_text())}
    for mod, slug, pdf in ((BD, "everyday", "slash-guide-everyday.pdf"), (KD, "work", "slash-guide-work.pdf")):
        size = (ED / pdf).stat().st_size
        info = subprocess.run(["pdfinfo", str(ED / pdf)], capture_output=True, text=True).stdout
        npages = next((l.split()[-1] for l in info.splitlines() if l.startswith("Pages:")), "")
        secs = "".join(f"<li>{e(g['name'])}</li>" for g in GUIDE[slug])
        n = sum(len(g["entries"]) for g in GUIDE[slug])
        eds.append(f"""<article class="ed-card">
<img src="../assets/cover-{slug}.png" width="300" height="388" alt="Cover of the {e(mod.EDITION['name'])}" loading="lazy">
<div><h2>{e(mod.EDITION['name'])}</h2>
<p class="ed-meta">{n} prompts · {npages} pages · PDF, {round(size / 1024)} KB · US Letter</p>
<p class="lbl">Inside</p><ul class="ed-secs">{secs}</ul>
<a class="btn p" href="{pdf}" download>{icon('download', 18)} Download</a></div>
</article>""")
    body = f"""<div class="wrap" style="padding-bottom:64px">
{crumb('../', [("Library", "../"), ("Free PDFs", None)])}
<header class="head" style="grid-template-columns:1fr"><div>
<h1>Free PDF editions</h1>
<p class="lede">Every prompt with what to give it and what to check, laid out to print as a Portable Document Format (PDF) file. No email, no sign-up. Share them with anyone.</p>
</div></header>
<div class="eds">{''.join(eds)}</div>
<p class="note" style="margin-top:28px">The website has the newest wording and tool tips. These are prompts, not official features of any AI product. Answers vary and can be wrong. Never paste confidential data, and follow your employer's AI policy.</p>
</div>"""
    return page("Free PDF editions | Slash Guide",
                "Download the Slash Guide Everyday and Work editions: copy-ready AI prompts, free to print and share.",
                body, "../", "/downloads/", "", [("Library", "/"), ("Free PDFs", "/downloads/")])

# ---------------------------------------------------------------- small pages
def not_found():
    body = """<div class="wrap nf"><p class="label">/404</p><h1>That page isn't here</h1><p class="dek">The shortcut may have a different name now. Search the prompts to find it.</p>
<a class="rbtn" id="home" href="/#search">Search the prompts</a></div>"""
    return page("Page not found | Slash Guide", "This page is not on Slash Guide. Search the library of AI prompts, skills and app commands.",
                body, "/", "/404.html", "", None, None, noindex=True)

def removed(slug, why):
    body = f"""<div class="wrap nf"><p class="label">/{e(slug)}</p><h1>This command was removed</h1><p class="dek">{e(why)}</p>
<a class="rbtn" href="../#app-discord">See the Discord commands</a></div>"""
    return page(f"/{slug} was removed | Slash Guide", f"/{slug} is no longer listed as a built-in Discord command.", body, "../", f"/{slug}/", "apps", None, None, noindex=True)

def renamed(old, new):
    links = " or ".join(f'<a href="../{n}/">/{n}</a>' for n in new)
    body = f'<div class="wrap nf"><p class="label">/{e(old)}</p><h1>This shortcut has new names</h1><p class="dek">Try {links}.</p></div>'
    return page(f"/{old} has new names | Slash Guide", f"/{old} is now " + ", ".join("/" + n for n in new) + ".", body, "../", f"/{old}/", "", None, None, noindex=True)

def redirect_stub(new):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Moved to /{new} | Slash Guide</title>'
            f'<meta http-equiv="refresh" content="0; url=../{new}/"><link rel="canonical" href="{SITE_URL}/{new}/">'
            f'<meta name="robots" content="noindex"><script src="https://cdn.usefathom.com/script.js" data-site="RBNLUJFB" defer></script></head>'
            f'<body><p>This shortcut is now <a href="../{new}/">/{new}</a>.</p></body></html>')

def llms_txt():
    L = ["# Slash Guide", "",
         f"> Free, tested AI prompts ({N_PROMPTS}) and a skill for Hark, ChatGPT, Claude, Microsoft Copilot and Google Gemini, plus {N_APPS} built-in slash commands for Slack, Notion, Discord, Obsidian, Microsoft Teams and GitHub Copilot. A One to Better project.", "",
         "AI slash shortcuts such as /tldr are labels for a full prompt, not built-in commands of any AI app. Each prompt page has the full prompt with blanks to fill in, a real answer from a test run where one exists, and what to check before you send. App command pages are checked against each app's official help pages.", "",
         "## Guides", f"- [How to use a prompt in any AI tool]({SITE_URL}/how-to-use/): paste and run, the / menu, saving prompts, text replacement on iPhone, Mac, Android and Windows",
         f"- [Grill me skill]({SITE_URL}/skills/grill-me/): a SKILL.md that makes the AI interview you before writing; install steps for Claude, ChatGPT, Copilot, Gemini and Hark",
         f"- [Free PDF editions]({SITE_URL}/downloads/)", "", "## Prompts"]
    seen = set()
    for x in AI:
        if x["slug"] in seen: continue
        seen.add(x["slug"])
        us = [u for u in PAGES[x["slug"]] if u["kind"] == "ai"]
        L.append(f"- [/{x['cmd']}: {MULTI_H1.get(x['slug'], x['title'])}]({SITE_URL}/{x['slug']}/): " + " ".join(u["does"] for u in us))
    L += ["", "## App slash commands"]
    for x in APPS:
        if x["slug"] in seen: continue
        seen.add(x["slug"])
        L.append(f"- [/{x['cmd']} ({x['app']})]({SITE_URL}/{x['slug']}/): {x['does'].split('. ')[0].rstrip('.')}.")
    L.append(f"- [The / key]({SITE_URL}/search-key/): press / on YouTube, GitHub or Gmail to jump to search.")
    return "\n".join(L) + "\n"

# ---------------------------------------------------------------- assets
def assets():
    a = OUT / "assets"
    (a / "fonts").mkdir(parents=True, exist_ok=True)
    for f in ("inter-400", "inter-600", "inter-700", "mono-400", "mono-600"):
        src = OLD_ASSETS / "fonts" / f"{f}.woff2"
        if src.exists():
            shutil.copy(src, a / "fonts" / src.name)
        else:
            from fontTools.ttLib import TTFont
            t = TTFont(ED / "fonts" / f"{f}.ttf"); t.flavor = "woff2"; t.save(a / "fonts" / f"{f}.woff2")
    for f in ("otb-logo.png", "otb-logo-dark.png", "cover-everyday.png", "cover-work.png", "favicon.svg"):
        shutil.copy(OLD_ASSETS / f, a / f)
    for pdf in ("slash-guide-everyday.pdf", "slash-guide-work.pdf"):
        shutil.copy(ED / pdf, OUT / "downloads" / pdf)
    shutil.copy(GEN / "calm.css", a / "calm.css")
    shutil.copy(GEN / "calm.js", a / "calm.js")
    g = OUT / "skills" / "grill-me"; g.mkdir(parents=True, exist_ok=True)
    (g / "SKILL.md").write_text(GM_SKILL)
    shutil.copy(MOCK / "grill-me.zip", g / "grill-me.zip")

def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)

ROBOTS = f"User-agent: *\nAllow: /\nDisallow: /next/\nSitemap: {SITE_URL}/sitemap.xml\n"

def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "downloads").mkdir(parents=True)
    assets()
    write(OUT / "index.html", home())
    write(OUT / "downloads" / "index.html", downloads())
    write(OUT / "how-to-use" / "index.html", how_to_use())
    write(OUT / "skills" / "grill-me" / "index.html", grill_me())
    write(OUT / "skills" / "index.html", '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Skills / Specialties | Slash Guide</title>'
          f'<meta http-equiv="refresh" content="0; url=../#skills"><link rel="canonical" href="{SITE_URL}/"><meta name="robots" content="noindex">'
          '<script src="https://cdn.usefathom.com/script.js" data-site="RBNLUJFB" defer></script></head>'
          '<body><p>Skills now live in the <a href="../#skills">library</a>. Try <a href="grill-me/">Grill me</a>.</p></body></html>')
    for slug, uses in PAGES.items():
        write(OUT / slug / "index.html", item_page(slug, uses))
    write(OUT / "search-key" / "index.html", search_key_page())
    reds = json.loads((ED / "guide_redirects.json").read_text())
    reds["questions"] = ["questionstoask", "meetingquestions"]
    for old, new in reds.items():
        if old in PAGES: continue
        if isinstance(new, list):
            new = [n for n in new if n in PAGES]
            write(OUT / old / "index.html", renamed(old, new) if len(new) > 1 else redirect_stub(new[0]))
        elif new in PAGES:
            write(OUT / old / "index.html", redirect_stub(new))
    for slug, why in REMOVED.items():
        if slug not in PAGES:
            write(OUT / slug / "index.html", removed(slug, why))
    write(OUT / "404.html", not_found())
    write(OUT / ".nojekyll", "")
    write(OUT / "CNAME", DOMAIN + "\n")
    write(OUT / "robots.txt", ROBOTS)
    write(OUT / "llms.txt", llms_txt())
    write(OUT / "sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "".join(f"  <url><loc>{SITE_URL}{p}</loc><lastmod>{date.today().isoformat()}</lastmod></url>\n" for p in SITEMAP) + "</urlset>\n")
    if FINAL.exists():
        shutil.rmtree(FINAL)
    OUT.rename(FINAL)
    n_ans = sum(1 for x in AI if x.get("answer"))
    print(f"built {len(PAGES)} item pages ({len({x['slug'] for x in AI})} prompt pages, {N_APPS} app commands), {len(SITEMAP)} sitemap URLs -> {FINAL}")
    print(f"prompts with a real answer: {n_ans}/{N_PROMPTS}; short titles: {sum(1 for x in AI if (x['cmd'], x['edition']) in SHORT)}/{N_PROMPTS}")
    for l in CALM_LOG: print("note:", l)
    rep = ROOT / "work" / "epic" / "calm-v3" / "shortcut_versions_live.json"
    rep.write_text(json.dumps(SC_REPORT, indent=1, ensure_ascii=False))
    from collections import Counter
    print("shortcut versions:", dict(Counter(r["status"] for r in SC_REPORT)), "->", rep)

if __name__ == "__main__":
    main()
