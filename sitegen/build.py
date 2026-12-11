#!/usr/bin/env python3
"""Slash Guide library site generator (preview build, 2026-12-11).

Reads the researched and tested data in work/research/ and writes a plain static site to
work/site-lib/ (never to site/). Re-runnable: drop new test files in work/research/
(out_openai*.json, out_claude_*.json) and run again; a prompt shows "Tested on" only for
models that actually ran and scored 4 or 5.

Run:  python3 sitegen_lib/build.py
"""
import glob, html, json, os, re, shutil, subprocess, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "sitegen_lib"
ED = ROOT / "editions"
RS = ROOT / "work" / "research"
MOCK = ROOT / "work" / "library-mockup"
FINAL = ROOT / "work" / "site-lib"
OUT = ROOT / "work" / ".site-lib-building"   # built here, then swapped in, so a failed build never leaves a half site
OLD_ASSETS = ROOT / "site" / "assets"
SITE_URL = "https://slashguide.com"
DOMAIN = "slashguide.com"
SITEMAP = []
TITLES = {}
sys.path[:0] = [str(ED), str(GEN)]

import beginners_data as BD  # noqa: E402
import knowledge_data as KD  # noqa: E402
import apps_data as AD  # noqa: E402
import shorts as SH  # noqa: E402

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

def copy_btn(text, label="Copy", cls="copy", show_label=True):
    return (f'<button class="{cls}" type="button" data-copy="{e(text)}">{icon("copy", 16)}{icon("check", 16)}'
            f'<span class="copy-l">{e(label)}</span></button>')

# ---------------------------------------------------------------- page shell
def page(title, desc, body, rel, path, cur="", crumbs=None, extra_ld=None, noindex=False):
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
    def nl(href, label, key):
        return f'<a href="{href}"{" aria-current=\"page\"" if cur == key else ""}>{label}</a>'
    links = (nl(home + "#prompts", "Prompts", "prompts") + nl(home + "#skills", "Skills / Specialties", "skills")
             + nl(home + "#apps", "App commands", "apps") + nl(rel + "how-to-use/#text-replacement", "Text shortcuts", "tx")
             + nl(rel + "how-to-use/", "How to use", "how"))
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
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#111112" media="(prefers-color-scheme: dark)">
<script>document.documentElement.classList.add("js");try{{var t=localStorage.getItem("sg-theme");if(t==="dark"||t==="light")document.documentElement.dataset.theme=t}}catch(e){{}}</script>
<link rel="icon" href="{rel}assets/favicon.svg" type="image/svg+xml">
<link rel="preload" href="{rel}assets/fonts/mono-600.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{rel}assets/style.css">
<script src="https://cdn.usefathom.com/script.js" data-site="RBNLUJFB" defer></script>
{ld_html}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="nav">
  <div class="wrap nav-in">
    <a class="logo" href="{home}" aria-label="Slash Guide home"><b>/</b>slashguide</a>
    <nav class="links" aria-label="Main">{links}</nav>
    <div class="nav-r">
      <a class="navbtn" href="{rel}downloads/">Free PDFs</a>
      <a class="ib" href="{home}#search" aria-label="Search the library">{icon('search', 20)}</a>
      <button class="ib theme" type="button" aria-label="Switch between light and dark mode">{icon('moon', 19)}{icon('sun', 19)}</button>
      <details class="menu"><summary class="ib" aria-label="Menu">{icon('menu', 22)}</summary>
        <nav class="menu-p" aria-label="Menu">{links}<a href="{rel}downloads/">Free PDFs</a></nav></details>
    </div>
  </div>
</header>
<main id="main">
{body}
</main>
<footer class="foot">
  <div class="wrap foot-in">
    <div>
      <a class="otb-wm" href="https://onetobetter.com" rel="noopener" aria-label="One to Better"><img class="otb-l" src="{rel}assets/otb-logo.png" width="40" height="40" alt=""><img class="otb-d" src="{rel}assets/otb-logo-dark.png" width="40" height="40" alt="" loading="lazy"><span aria-hidden="true">NE TO BETTER</span></a>
      <p class="otb-tag">In pursuit of small improvements, better thinking, and a richer life.</p>
      <a class="otb-proj" href="https://onetobetter.com" rel="noopener">A One to Better project</a>
    </div>
    <p class="fine">Free, copy-ready prompts and skills for AI chats, plus the slash commands built into everyday apps. AI answers vary and can be wrong, so check what matters. Not affiliated with or endorsed by OpenAI, Anthropic, Google, Microsoft, GitHub, Slack, Notion, Discord, Obsidian or Hark; names are trademarks of their owners. No ads, no cookies. Visits are counted by Fathom, a privacy-first analytics tool that collects no personal data.</p>
  </div>
</footer>
<script src="{rel}assets/app.js" defer></script>
</body>
</html>
"""

def prompt_html(t):
    head, sp, tail = t.partition(" ")
    out = (f'<span class="cmd">{e(head)}</span>' if head.startswith("/") else e(head)) + (" " if sp else "")
    for k, part in enumerate(re.split(r"(\[[^\]]+\])", tail)):
        out += f'<mark class="ph">{e(part)}</mark>' if k % 2 else e(part)
    return out.replace("\n", "<br>")

def cmd_h1(cmd):
    c = cmd if cmd.startswith("/") else "/" + cmd
    return f'<span class="sl">/</span>{e(c[1:])}'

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

# ---------------------------------------------------------------- text shortcut band
PHONE_ROWS = [("tldr", "Summarize this text"), ("eli5", "Explain this simply"), ("bluf", "Rewrite so the main point"), ("grill", "Before you write anything")]

def tx_band_home():
    rows = "".join(f'<div class="ph-row"><span>{e(t)}…</span><b>/{s}</b></div>' for s, t in PHONE_ROWS)
    tl = next(x for x in AI if x["slug"] == "tldr")
    exp = tl["prompt"].split(" ", 1)[1]
    exp = exp[:110].rsplit(" ", 1)[0] + "…"
    return f"""<section class="blk" id="text" aria-labelledby="tx-h"><div class="wrap"><div class="tx">
<div>
<h2 id="tx-h">Never hunt for a prompt again.</h2>
<p>Your iPhone, iPad and Mac already have text replacement built in. Save a prompt once, type its short word in any app, and the full prompt appears.</p>
<ol class="steps">
<li><div>On iPhone, open Settings, General, Keyboard, Text Replacement and tap the plus sign.</div></li>
<li><div>Paste the full prompt as the Phrase. Type the short word, like /tldr, as the Shortcut.</div></li>
<li><div>Type /tldr and a space in ChatGPT, Claude, Copilot, Gemini or Hark. The full prompt appears.</div></li>
</ol>
<div class="txbtns"><a class="btn p" href="how-to-use/#iphone">iPhone steps</a><a class="btn" href="how-to-use/#mac">Mac steps</a><a class="btn" href="how-to-use/#android">Android and Windows</a></div>
</div>
<div class="phone" aria-hidden="true">
<div class="ph-t">9:41</div>
<div class="ph-h">Text Replacement</div>
<div class="ph-rows">{rows}</div>
<div class="typing">In ChatGPT you type <em>/tldr</em><div class="exp">{e(exp)}</div></div>
</div>
</div></div></section>"""

def tx_band_item(rel, short, text, phrase_preview):
    return f"""<section id="shortcut" aria-labelledby="sc-h"><div class="tx sm">
<div>
<h2 id="sc-h">Type {e(short)} instead</h2>
<p>Save the prompt once as a text shortcut. Then typing {e(short)} and a space writes the whole prompt for you, in any app.</p>
<ol class="steps">
<li><div>Tap Copy the phrase below. It is the prompt without the slash word.</div></li>
<li><div>iPhone: Settings › General › Keyboard › Text Replacement › +. Mac: System Settings › Keyboard › Text Replacements.</div></li>
<li><div>Paste it as the Phrase. Type <b>{e(short)}</b> as the Shortcut.</div></li>
</ol>
<div class="txbtns">{copy_btn(text.split(" ", 1)[1] if text.startswith("/") and " " in text else text, "Copy the phrase", "btn p")}<a class="btn" href="{rel}how-to-use/#text-replacement">Android and Windows</a></div>
</div>
<div class="kb" aria-hidden="true">
<div class="lab2">Text Replacement</div>
<div class="f"><small>Phrase</small>{e(phrase_preview)}</div>
<div class="f"><small>Shortcut</small><b>{e(short)}</b></div>
</div>
</div></section>"""

# ---------------------------------------------------------------- home
SHOW = 4

def rows_html(xs, fn, label):
    out = "".join(fn(x).replace('<li class="row"', '<li class="row x"', 1) if i >= SHOW else fn(x) for i, x in enumerate(xs))
    btn = (f'<button class="grp-more" type="button" aria-expanded="false">Show all {len(xs)} {e(label)}</button>' if len(xs) > SHOW else "")
    return f'<ul class="rows">{out}</ul>{btn}'

def row_ai(x):
    acr = ACR.get(x["slug"], "")
    tips = "".join(f'<span class="tip" data-t="{k}"><b>{TOOL_NAME[k]} tip:</b> {e(v)}</span>' for k, v in x["platform_notes"].items() if v)
    hay = " ".join([x["cmd"], x["does"], x["section"], ED_LABEL[x["edition"]], acr, x["asks_ai"], " ".join(x["give"]), "prompt"]).lower()
    return (f'<li class="row" data-q="{e(hay)}" data-tools="hark chatgpt claude copilot gemini"><a class="row-a" href="{x["slug"]}/">'
            f'<span class="cmd">/{e(x["cmd"])}</span><span class="d">{e(x["does"])}</span>{tips}</a>'
            f'{copy_btn(x["prompt"], "Copy")}</li>')

def row_app(x):
    acr = ACR.get(x["slug"], "")
    hay = " ".join([x["cmd"], x["does"], x["app"], acr, x["syntax"], "app command"]).lower()
    return (f'<li class="row" data-q="{e(hay)}" data-tools=""><a class="row-a" href="{x["slug"]}/">'
            f'<span class="cmd">/{e(x["cmd"])}</span><span class="d">{e(x["does"])}</span></a>'
            f'{copy_btn(x["syntax"], "Copy")}</li>')

def home():
    tl = next(x for x in AI if x["slug"] == "tldr")
    rem = next(x for x in APPS if x["slug"] == "remind")
    allt = [n for _, n in TOOLS]
    chips = '<button class="chip" type="button" data-tool="all" aria-pressed="true">All tools</button>' + "".join(
        f'<button class="chip" type="button" data-tool="{k}" aria-pressed="false">{n}</button>' for k, n in TOOLS)

    prompts = ""
    for ed, sname, xs in SECTIONS:
        prompts += (f'<div class="grp" id="{sec_id(ed, sname)}"><h3 class="grp-h">{e(sname)}<span class="ed">{ED_LABEL[ed]}</span></h3>'
                    + rows_html(xs, row_ai, sname + " prompts") + "</div>")
    apps = ""
    for a in APP_ORDER:
        xs = [x for x in APPS if x["app"] == a]
        meta = APP_META[a]
        note = meta.get("prereq") or ""
        if a == "GitHub Copilot":
            note = "This is GitHub Copilot, the coding assistant, not Microsoft Copilot. " + note.replace(" This is GitHub Copilot, not Microsoft Copilot.", "")
        apps += (f'<div class="grp" id="app-{APP_ID[a]}"><h3 class="grp-h">{e(a)}<a href="{e(meta["source"])}" rel="noopener">Official list {icon("ext", 14)}</a></h3>'
                 + (f'<p class="grp-n">{e(note)}</p>' if note else "")
                 + rows_html(xs, row_app, a + " commands") + "</div>")

    gm_hay = "grill me skill specialty interview questions before writing claude chatgpt copilot gemini hark skill.md"
    body = f"""
<section class="hero"><div class="wrap">
<h1>Copy it once. Type <span>/tldr</span> forever.</h1>
<p class="lede">Free artificial intelligence (AI) prompts and skills for Hark, ChatGPT, Claude, Copilot and Gemini, plus the slash commands built into apps like Slack and Notion. Copy what you need, or save it as a text shortcut on your phone or computer.</p>
<form class="search" id="search" role="search" onsubmit="return false">
<label class="vh" for="q">Search the library</label>
<span class="k" aria-hidden="true">/</span>
<input id="q" type="search" autocomplete="off" spellcheck="false" placeholder="Search, like email or recipe">
<kbd title="Press / to search">/</kbd>
</form>
<div class="filt"><p class="filt-l" id="filt-l">Show what works in</p><div class="chips" role="group" aria-labelledby="filt-l">{chips}</div></div>
<p class="count" id="count" aria-live="polite" hidden></p>
<p class="empty" id="empty" hidden>Nothing matches that yet. Try a simpler word, like <button type="button" data-try="email">email</button> or <button type="button" data-try="recipe">recipe</button>.</p>
</div></section>

<section class="blk" aria-labelledby="kinds-h"><div class="wrap">
<h2 id="kinds-h">What's in the library?</h2>
<p class="h2s">Three kinds of things, each one ready to copy or download.</p>
<div class="types">
<a class="type" href="#prompts"><span class="ic">{icon('slash', 22)}</span><h3>Prompts</h3><p>Short words like /tldr and /eli5 that stand for a full prompt. Copy, paste, done.</p><p class="n">{N_PROMPTS} prompts in {N_TOPICS} topics</p></a>
<a class="type" href="#skills"><span class="ic">{icon('spark', 22)}</span><h3>Skills / Specialties</h3><p>Instruction files you install once. Claude, ChatGPT, Copilot and Gemini call them skills; Hark calls them specialties.</p><p class="n">{N_SKILLS} skill, SKILL.md download</p></a>
<a class="type" href="#apps"><span class="ic">{icon('app', 22)}</span><h3>App slash commands</h3><p>The real commands built into Slack, Notion, Discord, Obsidian, Teams and GitHub Copilot.</p><p class="n">{N_APPS} commands in {N_APPNAMES} apps</p></a>
</div></div></section>

<section class="blk" aria-labelledby="start-h" style="padding-top:8px"><div class="wrap">
<h2 id="start-h">Where should I start?</h2>
<p class="h2s">One of each. Every item shows which tools it works in.</p>
<div class="cards">
<article class="card"><p class="tag">{icon('slash', 16)} Prompt</p><h3><a href="tldr/"><span class="m">/tldr</span> Too Long; Didn't Read</a></h3><p>{e(tl['does'])}</p>{works(allt, "")}<div class="acts">{copy_btn(tl['prompt'], 'Copy prompt', 'btn p')}<a class="btn" href="tldr/">See example</a></div></article>
<article class="card"><p class="tag">{icon('spark', 16)} Skill / Specialty</p><h3><a href="skills/grill-me/">Grill me</a></h3><p>Has the AI interview you, one question at a time, before it writes anything.</p>{works(["Claude", "ChatGPT", "Copilot", "Gemini", "Hark"], "")}<div class="acts"><a class="btn p" href="skills/grill-me/SKILL.md" download>{icon('download', 16)} Download .md</a><a class="btn" href="skills/grill-me/#install">How to install</a></div></article>
<article class="card"><p class="tag">{icon('app', 16)} Slack command</p><h3><a href="remind/"><span class="m">/remind</span> in Slack</a></h3><p>{e(rem['does'].split('. ')[0])}.</p>{works(["Slack"], "")}<div class="acts">{copy_btn(rem['syntax'], 'Copy', 'btn p')}<a class="btn" href="remind/">See limits</a></div></article>
</div></div></section>

<section class="shelf" id="prompts" aria-labelledby="pr-h"><div class="wrap">
<div class="shelf-h"><h2 id="pr-h">Prompts</h2><p class="count"><span class="shelf-n">{N_PROMPTS}</span> prompts</p></div>
<p class="h2s">Each one works in Hark, ChatGPT, Claude, Copilot and Gemini. The slash word is a label, not a built-in command: the full prompt does the work. Pick a tool above to see its tips.</p>
{prompts}
</div></section>

<section class="shelf" id="skills" aria-labelledby="sk-h"><div class="wrap">
<div class="shelf-h"><h2 id="sk-h">Skills / Specialties</h2><p class="count"><span class="shelf-n">{N_SKILLS}</span> skill</p></div>
<p class="h2s">Install a skill once and the AI follows it whenever it fits. Hark calls these specialties.</p>
<div class="grp"><ul class="rows">
<li class="row" data-q="{gm_hay}" data-tools="hark chatgpt claude copilot gemini"><a class="row-a" href="skills/grill-me/"><span class="cmd">Grill me</span><span class="d">The AI interviews you, one question at a time, before it writes anything.</span></a><a class="copy" href="skills/grill-me/SKILL.md" download>{icon('download', 16)}<span class="copy-l">SKILL.md</span></a></li>
</ul></div>
</div></section>

<section class="shelf" id="apps" aria-labelledby="ap-h"><div class="wrap">
<div class="shelf-h"><h2 id="ap-h">App slash commands</h2><p class="count"><span class="shelf-n">{N_APPS}</span> commands</p></div>
<p class="h2s">Real commands built into each app, checked against the app's own help pages. Type them in the app's message box or editor.</p>
{apps}
<p class="alsokey">On a website? Press the / key on YouTube, GitHub or Gmail to jump to search. <a href="search-key/">How the / key works</a></p>
</div></section>

{tx_band_home()}

<section class="blk" aria-labelledby="what-h"><div class="wrap two">
<div class="qa">
<h2 id="what-h">What is a slash shortcut?</h2>
<p class="h2s" style="margin-bottom:0">A short word, like /tldr, that stands for a full prompt.</p>
<h3>Is /tldr a built-in command?</h3>
<p>No. No AI app has a built-in /tldr. The slash word is a label that helps you remember the prompt. Paste the full prompt, or set up a text shortcut so typing /tldr writes it for you.</p>
<h3>Why does a menu pop up when I type /?</h3>
<p>ChatGPT, Claude, Copilot at work and Gemini use the slash for their own menus. The safest fix is to paste the whole prompt instead of typing the slash first. <a class="inl" href="how-to-use/#slash-menu">More on the slash menu</a></p>
</div>
<div class="qa">
<h3 style="margin-top:6px">Which AI tools does it work in?</h3>
<p>Every prompt works in Hark, ChatGPT, Claude, Microsoft Copilot and Google Gemini. Where a tool needs something different, the prompt's page says so.</p>
<h3>Are the prompts tested?</h3>
<p>Each prompt was checked by hand, and most were run on a real AI model. A prompt's page shows which models it was tested on, and only lists a model when the answer was good.</p>
<h3>How do I save a prompt to reuse?</h3>
<p>Each AI tool has its own way, from Projects to skills. <a class="inl" href="how-to-use/#save">See the steps for your tool</a></p>
</div>
</div></section>

<section class="blk"><div class="wrap"><div class="pdfs">
<div><h2>Free PDF editions</h2><p>Every prompt in a printable Portable Document Format (PDF) file. Print them, pin them by your desk, share them with your team. No email needed.</p>
<a class="btn p" href="downloads/">{icon('download', 18)} Get the free PDFs</a></div>
<div class="covers" aria-hidden="true"><img src="assets/cover-everyday.png" width="300" height="388" alt=""><img src="assets/cover-work.png" width="300" height="388" alt=""></div>
</div></div></section>
"""
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": "Slash Guide", "url": SITE_URL + "/",
          "potentialAction": {"@type": "SearchAction", "target": SITE_URL + "/?q={search_term_string}", "query-input": "required name=search_term_string"}}
    return page("Slash Guide: free AI prompts, skills and app slash commands",
                f"{N_PROMPTS} free, tested AI prompts and a skill for Hark, ChatGPT, Claude, Copilot and Gemini, plus {N_APPS} slash commands for Slack, Notion, Discord, Obsidian, Teams and GitHub Copilot.",
                body, "", "/", "", None, ld)

# ---------------------------------------------------------------- AI prompt use block
def ai_use(x, lvl, rel):
    h = f"h{lvl}"
    cls = ' class="sh"' if lvl == 3 else ""
    slug = x["slug"]
    give = "".join(f"<li>{e(g)}</li>" for g in x["give"])
    needs = ""
    if x.get("needs"):
        needs = f'<div class="callout"><p><b>You need:</b> {e(x["needs"])}</p>' + (f'<p>{e(x["fallback"])}</p>' if x.get("fallback") else "") + "</div>"
    notes = [(k, TOOL_LONG[k], f'<p>{e(x["platform_notes"][k])}</p>') for k in TAB_ORDER if x["platform_notes"].get(k)]
    uid = f'{slug}-{x["edition"]}'
    if notes:
        tips = (f'<section><{h}{cls}>Does it work differently in my AI tool?</{h}>'
                f'<p class="h2s">Only where a tool needs something extra. Everywhere else, paste the prompt and send.</p>'
                + tabs(uid, notes, "Tips by AI tool")
                + f'<p class="howlink">New to this? <a href="{rel}how-to-use/">How to use a prompt in any AI tool</a></p></section>')
    else:
        tips = (f'<section><{h}{cls}>Does it work differently in my AI tool?</{h}>'
                f'<p>No. Paste it into Hark, ChatGPT, Claude, Copilot or Gemini and send. Answers vary a little by tool.</p>'
                f'<p class="howlink">New to this? <a href="{rel}how-to-use/">How to use a prompt in any AI tool</a></p></section>')
    srcs = ""
    if x.get("sources"):
        srcs = (f'<section><{h}{cls}>Where do the tool tips come from?</{h}><div class="srcs">'
                + "".join(f'<a href="{e(u)}" rel="noopener">{e(re.sub(r"^https?://", "", u))}</a>' for u in x["sources"]) + "</div></section>")
    return f"""<section><{h}{cls}>What does it do?</{h}><p>{e(x['asks_ai'])}</p></section>
<section><{h}{cls}>The full prompt</{h}>
<div class="box"><div class="fbar"><span>Copy, paste, then fill in the <mark class="ph">[brackets]</mark></span><div class="mini">{copy_btn(x['prompt'], 'Copy prompt')}</div></div>
<p class="ptext">{prompt_html(x['prompt'])}</p></div></section>
<section><{h}{cls}>What should I give it?</{h}><ul class="give">{give}</ul>{needs}</section>
<section><{h}{cls}>What does a filled-in example look like?</{h}>
<div class="box"><div class="fbar"><span>Example</span><div class="mini">{copy_btn(x['example'], 'Copy example')}</div></div>
<p class="ptext">{prompt_html(x['example'])}</p></div></section>
{tips}
<section><{h}{cls}>What should I check?</{h}><div class="callout chk"><p>{e(x['check'])}</p></div></section>
{srcs}"""

def app_use(x, lvl, rel):
    h = f"h{lvl}"
    cls = ' class="sh"' if lvl == 3 else ""
    meta = APP_META[x["app"]]
    pre = ""
    if meta.get("prereq"):
        pre = f'<div class="callout"><p><b>Before you start:</b> {e(meta["prereq"])}</p></div>'
    srcs = "".join(f'<a href="{e(u)}" rel="noopener">{e(re.sub(r"^https?://", "", u))}</a>' for u in x["sources"])
    pd = (f'<section><{h}{cls}>Is it different on phone or desktop?</{h}><p>{e(x["platform_differences"])}</p></section>'
          if x.get("platform_differences") else "")
    return f"""<section><{h}{cls}>How do I type it?</{h}>
<div class="box"><div class="fbar"><span>{e(x['app'])} syntax</span><div class="mini">{copy_btn(x['syntax'], 'Copy')}</div></div>
<p class="ptext m">{e(x['syntax'])}</p></div>
<p class="ptip">Words in [brackets] are yours to fill in. Leave out the brackets.</p></section>
<section><{h}{cls}>Where do I type it?</{h}><p>{e(x['where'])}</p>{pre}</section>
<section><{h}{cls}>Example</{h}>
<div class="box"><div class="fbar"><span>Example</span><div class="mini">{copy_btn(x['example'], 'Copy example')}</div></div>
<p class="ptext m">{e(x['example'])}</p></div></section>
<section><{h}{cls}>What are the limits?</{h}><p>{e(x['limits'])}</p></section>
{pd}
<section><{h}{cls}>Where is this from?</{h}><p>A real command built into {e(x['app'])}, checked against its own help pages on 2026-12-11.</p><div class="srcs" style="margin-top:10px">{srcs}</div></section>"""

def related_ai(x, n=4):
    xs = next(s[2] for s in SECTIONS if (s[0], s[1]) == (x["edition"], x["section"]))
    i = xs.index(x)
    return (xs[i + 1:] + xs[:i])[:n]

def item_page(slug, uses):
    rel = "../"
    first = uses[0]
    multi = len(uses) > 1
    cmd = "/" + first["cmd"]
    acr = ACR.get(slug, "")
    ai_uses = [u for u in uses if u["kind"] == "ai"]
    app_uses = [u for u in uses if u["kind"] == "app"]
    # header
    if first["kind"] == "ai":
        crumbs_v = [("Library", "../"), ("Prompts", "../#prompts"), (first["section"], f"../#{sec_id(first['edition'], first['section'])}"), (cmd, None)]
        crumbs_ld = [("Library", "/"), ("Prompts", "/#prompts"), (cmd, f"/{slug}/")]
        tl = " · ".join(dict.fromkeys(t for t in (tested_line(u) for u in ai_uses) if t))
        tested = f'<p class="tested">{icon("badge", 18)}{e(tl)}</p>' if tl else ""
        wk = works([n for _, n in TOOLS]) + (works([u["app"] for u in app_uses], "Also a command in") if app_uses else "")
        acts = (copy_btn(first["prompt"], "Copy prompt", "btn p")
                + f'<a class="btn" href="#shortcut">Save as text shortcut <kbd>{e(cmd)}</kbd></a>'
                + f'<a class="btn" href="../how-to-use/">How to use a prompt {icon("arrow", 16)}</a>')
        lede = first["does"]
    else:
        a = first["app"]
        crumbs_v = [("Library", "../"), ("App commands", "../#apps"), (a, f"../#app-{APP_ID[a]}"), (cmd, None)]
        crumbs_ld = [("Library", "/"), ("App commands", "/#apps"), (cmd, f"/{slug}/")]
        tested = ""
        wk = works([u["app"] for u in uses], "Built into")
        acts = (copy_btn(first["syntax"], "Copy command", "btn p")
                + f'<a class="btn" href="{e(first["sources"][0])}" rel="noopener">{e(a)} help page {icon("ext", 16)}</a>'
                + f'<a class="btn" href="../#app-{APP_ID[a]}">All {e(a)} commands {icon("arrow", 16)}</a>')
        lede = first["does"]
    # main
    main = ""
    for u in uses:
        if multi:
            lab = USE_LABEL[u["edition"]] if u["kind"] == "ai" else f"In {u['app']}"
            if u["kind"] == "ai" and len(ai_uses) == 1:
                lab = "As an AI prompt"
            main += f'<h2 class="use-h">{e(lab)}</h2>'
            if u is not first:
                main += f'<p class="lede" style="margin:-8px 0 24px">{e(u["does"])}</p>'
        main += ai_use(u, 3 if multi else 2, rel) if u["kind"] == "ai" else app_use(u, 3 if multi else 2, rel)
    if ai_uses:
        p0 = ai_uses[0]["prompt"]
        prev = p0.split(" ", 1)[1] if " " in p0 else p0
        main += tx_band_item(rel, cmd, p0, prev[:70].rsplit(" ", 1)[0] + "…")
    # aside
    if first["kind"] == "ai":
        tl_short = "Not yet" if not any(tested_line(u) for u in ai_uses) else ", ".join(dict.fromkeys(FAMILY[f] for u in ai_uses for f in passed(u)))
        glance = (f'<dt>Type</dt><dd>Prompt</dd><dt>Topic</dt><dd>{e(first["section"])}</dd>'
                  f'<dt>Edition</dt><dd>{" and ".join(dict.fromkeys(ED_LABEL[u["edition"]] for u in ai_uses))}</dd>'
                  f'<dt>Text shortcut</dt><dd><span class="m">{e(cmd)}</span></dd><dt>Tested on</dt><dd>{e(tl_short)}</dd><dt>Cost</dt><dd>Free</dd>')
        rels = related_ai(first)
        rel_html = "".join(f'<a class="rel" href="../{r["slug"]}/"><b>/{e(r["cmd"])}</b><small>{e(r["does"])}</small></a>' for r in rels)
        more = f'<a class="more" href="../#{sec_id(first["edition"], first["section"])}">All {e(first["section"])} prompts {icon("arrow", 16)}</a>'
        honest = ('<p class="credit">The slash word is a label, not a built-in command. The full prompt does the work, '
                  'and answers vary by tool. <a href="../how-to-use/#slash-menu">Why a menu may pop up</a></p>')
        side_h = f"More {e(first['section'].lower())} prompts" if False else f"More in {e(first['section'])}"
    else:
        a = first["app"]
        glance = (f'<dt>Type</dt><dd>Built-in command</dd><dt>App</dt><dd>{" and ".join(dict.fromkeys(e(u["app"]) for u in uses))}</dd>'
                  f'<dt>Checked</dt><dd>2026-12-11</dd><dt>Cost</dt><dd>Free with the app</dd>')
        sib = [x for x in APPS if x["app"] == a]
        i = sib.index(first)
        rels = (sib[i + 1:] + sib[:i])[:4]
        rel_html = "".join(f'<a class="rel" href="../{r["slug"]}/"><b>/{e(r["cmd"])}</b><small>{e(r["does"].split(". ")[0].rstrip("."))}.</small></a>' for r in rels)
        more = f'<a class="more" href="../#app-{APP_ID[a]}">All {e(a)} commands {icon("arrow", 16)}</a>'
        honest = ""
        side_h = f"More in {e(a)}"
    acr_html = f'<p class="acr-l">{e(acr)}</p>' if acr else ""
    body = f"""<div class="wrap">
{crumb(rel, crumbs_v)}
<header class="head">
<div>
<h1 class="m">{cmd_h1(cmd)}</h1>
{acr_html}
<p class="lede">{e(lede)}</p>
{wk}
{tested}
</div>
<div class="side-acts">{acts}</div>
</header>
<div class="body">
<article class="main">{main}</article>
<aside class="side">
<div class="sbox"><h2>At a glance</h2><dl class="glance">{glance}</dl></div>
<div class="sbox"><h2>{side_h}</h2>{rel_html}{more}</div>
{honest}
</aside>
</div></div>"""
    # title + description
    acr_t = f" ({acr})" if acr else ""
    if first["kind"] == "ai":
        title = f"{cmd}{acr_t}: {first['does'].rstrip('.')} | Slash Guide"
        desc = f"{cmd}{acr_t}: {first['does']} Free copy-ready AI prompt with an example and tips for ChatGPT, Claude, Copilot, Gemini and Hark."
    else:
        apps_s = " and ".join(dict.fromkeys(u["app"] for u in uses))
        title = f"{cmd} in {apps_s}{acr_t}: {first['does'].split('. ')[0].rstrip('.')} | Slash Guide"
        desc = f"How to use {cmd} in {apps_s}: syntax, where to type it, limits and an example, checked against the official help pages."
    if len(desc) > 300: desc = desc[:297].rsplit(" ", 1)[0] + "…"
    return page(title, desc, body, rel, f"/{slug}/", "prompts" if first["kind"] == "ai" else "apps", crumbs_ld)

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
<a class="btn" href="#shortcut">Add as text shortcut <kbd>/grill</kbd></a>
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
<h2>No install? Type /grill.</h2>
<p>Works in any AI chat. Save it once on your iPhone or Mac and it expands to the full prompt.</p>
<ol class="steps">
<li><div>Tap <b>Copy prompt</b>.</div></li>
<li><div>iPhone: Settings › General › Keyboard › Text Replacement › +. Mac: System Settings › Keyboard › Text Replacements.</div></li>
<li><div>Paste it as the Phrase. Type <b>/grill</b> as the Shortcut.</div></li>
</ol>
<div class="txbtns">{copy_btn(GM_PROMPT, "Copy prompt", "btn p")}<a class="btn" href="{rel}how-to-use/#text-replacement">Android and Windows</a></div>
</div>
<div class="kb" aria-hidden="true"><div class="lab2">Text Replacement</div><div class="f"><small>Phrase</small>Before you write anything, interview me one question at a time…</div><div class="f"><small>Shortcut</small><b>/grill</b></div></div>
</div></section>
<section>
<h2>What's in the skill?</h2>
<p class="h2s">Plain instructions. Read it before you install it, like any skill.</p>
<div class="box"><div class="fbar"><code>grill-me/SKILL.md</code><div class="mini">{copy_btn(GM_SKILL, "Copy")}<a class="copy" href="SKILL.md" download>{icon("download", 16)}<span class="copy-l">Download</span></a></div></div>
<pre>{skill_html}</pre></div>
</section>
</article>
<aside class="side">
<div class="sbox"><h2>At a glance</h2><dl class="glance"><dt>Type</dt><dd>Skill / Specialty</dd><dt>Text shortcut</dt><dd><span class="m">/grill</span></dd><dt>File</dt><dd>SKILL.md, under 1 KB</dd><dt>Best for</dt><dd>Emails, plans, briefs</dd><dt>Cost</dt><dd>Free</dd></dl></div>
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
    mac_steps = [e(s) for s in mac["steps"]]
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
<p class="lede">A shortcut like /tldr is not a button inside an artificial intelligence (AI) app. It is a short word that stands for a full prompt. Paste the full prompt, or set up your phone or computer so typing /tldr writes it for you.</p>
<nav class="toc" aria-label="On this page"><a href="#paste">Paste and run</a><a href="#slash-menu">The / menu</a><a href="#save">Save to reuse</a><a href="#text-replacement">Text shortcuts</a></nav>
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
{ol(["Keep typing, or press Space.", "Don't press Enter while a menu item is highlighted. Enter may pick the item instead of sending.", "Using a text shortcut? Type /tldr and a space, then check the box shows the full prompt before you send.", "If a tool keeps grabbing the slash, paste the prompt from a notes app."])}
<p class="note">Sources: {", ".join(f'<a href="{e(u)}" rel="noopener">{e(re.sub(r"^https?://", "", u).split("/")[0] + " (" + u.rstrip("/").split("/")[-1].split("?")[0].replace(".md", "").replace("-", " ")[:40] + ")")}</a>' for u in sm_src)}</p>
</section>
<section id="save" aria-labelledby="save-h">
<h2 id="save-h">How do I save a prompt to reuse it?</h2>
<p class="h2s">Each tool has its own way. Plans are only named where the company's help page names them.</p>
{save_tabs}
</section>
<section id="text-replacement" aria-labelledby="tr-h">
<h2 id="tr-h">How do I make /tldr type the whole prompt?</h2>
<p class="h2s">Use your device's text replacement. Save the prompt once, then type its short word in any app.</p>
<div class="dev">
<div id="iphone"><h3>iPhone and iPad</h3>{ol([e(s) for s in ip['steps']])}
<p class="note">To sync to your other Apple devices, turn on iCloud Drive and use the same Apple Account. Apple doesn't state a length limit or whether line breaks are kept, so test long prompts. {src_a(ip['source'], 'Apple: Use text replacements')}</p></div>
<div id="mac"><h3>Mac</h3>{ol(mac_steps)}
<p class="note">Apple says text replacement doesn't work in every app. Turn off "Use smart quotes and dashes" if your prompt has two hyphens in a row. {src_a((mac.get('sources') or [mac.get('source', '')])[0], 'Apple: Replace text on Mac')}</p></div>
<div id="android"><h3>Android (Gboard)</h3>
<p><b>Google's own way: pin the prompt to your clipboard.</b></p>{ol([e(s) for s in pin.get('steps', [])])}
<p class="note">{src_a(pin.get('source', ''), 'Google: Gboard clipboard')}</p>
<p style="margin-top:18px"><b>A shortcut that types it for you.</b></p><span class="pending">Not on Google's current help pages. Check on your phone</span>
{ol([e(s) for s in andr_steps])}</div>
<div id="windows"><h3>Windows</h3>
<p>Windows has no built-in text replacement for every app. The official option is to pin prompts in clipboard history.</p>
{ol([e(s) for s in win['clipboard_history']['steps']])}
<p class="note">Clipboard history keeps 25 recent items, and pinned items stay after a restart. Word and Outlook AutoCorrect can also expand text, but only up to 255 characters, which is too short for most prompts. {src_a(win['clipboard_history']['source'], 'Microsoft: Using the clipboard')}</p></div>
</div>
</section>
<p class="note" style="margin-top:40px">Checked against each company's help pages on {e(PL['checked'])}.</p>
</div></div>"""
    return page("How to use an AI prompt in ChatGPT, Claude, Copilot, Gemini and Hark | Slash Guide",
                "Step-by-step: paste and run a prompt, avoid the / menu, save a prompt to reuse, and make /tldr type the full prompt on iPhone, Mac, Android and Windows.",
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
    body = """<div class="wrap nf"><h1>/404</h1><p>That page isn't here. The shortcut may have a different name now.</p>
<a class="btn p" id="home" href="/">Search the library</a></div>"""
    return page("Page not found | Slash Guide", "This page is not on Slash Guide. Search the library of AI prompts, skills and app commands.",
                body, "/", "/404.html", "", None, None, noindex=True)

def removed(slug, why):
    body = f"""<div class="wrap nf"><h1>/{e(slug)}</h1><p>{e(why)}</p>
<a class="btn p" href="../#app-discord">See the Discord commands</a></div>"""
    return page(f"/{slug} was removed | Slash Guide", f"/{slug} is no longer listed as a built-in Discord command.", body, "../", f"/{slug}/", "apps", None, None, noindex=True)

def renamed(old, new):
    links = " or ".join(f'<a class="inl" href="../{n}/">/{n}</a>' for n in new)
    body = f'<div class="wrap nf"><h1>/{e(old)}</h1><p>This shortcut now has clearer names: {links}.</p></div>'
    return page(f"/{old} has new names | Slash Guide", f"/{old} is now " + ", ".join("/" + n for n in new) + ".", body, "../", f"/{old}/", "", None, None, noindex=True)

def redirect_stub(new):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Moved to /{new} | Slash Guide</title>'
            f'<meta http-equiv="refresh" content="0; url=../{new}/"><link rel="canonical" href="{SITE_URL}/{new}/">'
            f'<meta name="robots" content="noindex"><script src="https://cdn.usefathom.com/script.js" data-site="RBNLUJFB" defer></script></head>'
            f'<body><p>This shortcut is now <a href="../{new}/">/{new}</a>.</p></body></html>')

def llms_txt():
    L = ["# Slash Guide", "",
         f"> Free, copy-ready AI prompts ({N_PROMPTS}) and skills for Hark, ChatGPT, Claude, Microsoft Copilot and Google Gemini, plus {N_APPS} built-in slash commands for Slack, Notion, Discord, Obsidian, Microsoft Teams and GitHub Copilot. A One to Better project.", "",
         "AI slash shortcuts such as /tldr are labels for a full prompt, not built-in commands of any AI app. Each prompt page has the full prompt, an example, what to give it, what to check, and tool-specific tips. App command pages are checked against each app's official help pages.", "",
         "## Guides", f"- [How to use a prompt in any AI tool]({SITE_URL}/how-to-use/): paste and run, the / menu, saving prompts, text replacement on iPhone, Mac, Android and Windows",
         f"- [Grill me skill]({SITE_URL}/skills/grill-me/): a SKILL.md that makes the AI interview you before writing; install steps for Claude, ChatGPT, Copilot, Gemini and Hark",
         f"- [Free PDF editions]({SITE_URL}/downloads/)", "", "## Prompts"]
    seen = set()
    for x in AI:
        if x["slug"] in seen: continue
        seen.add(x["slug"])
        L.append(f"- [/{x['cmd']}]({SITE_URL}/{x['slug']}/): {x['does']}")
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
    shutil.copy(GEN / "style.css", a / "style.css")
    shutil.copy(GEN / "app.js", a / "app.js")
    g = OUT / "skills" / "grill-me"; g.mkdir(parents=True, exist_ok=True)
    (g / "SKILL.md").write_text(GM_SKILL)
    shutil.copy(MOCK / "grill-me.zip", g / "grill-me.zip")

def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)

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
    write(OUT / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n")
    write(OUT / "llms.txt", llms_txt())
    write(OUT / "sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
          + "".join(f"  <url><loc>{SITE_URL}{p}</loc><lastmod>{date.today().isoformat()}</lastmod></url>\n" for p in SITEMAP) + "</urlset>\n")
    if FINAL.exists():
        shutil.rmtree(FINAL)
    OUT.rename(FINAL)
    n_tested = sum(1 for x in AI if tested_line(x))
    print(f"built {len(PAGES)} item pages ({len({x['slug'] for x in AI})} prompt pages, {N_APPS} app commands), {len(SITEMAP)} sitemap URLs -> {FINAL}")
    print(f"prompts with a Tested line: {n_tested}/{N_PROMPTS}; test files: " + "; ".join(TEST_LOG))

if __name__ == "__main__":
    main()
