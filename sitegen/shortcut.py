"""Shortcut-ready prompt versions for keyboard Text Replacement (calm v3 preview, 2026-12-18).

A keyboard shortcut drops the whole prompt in at once and leaves the cursor at the end, so the
shortcut version must have nothing to fill in mid-sentence. Rules:
  1. Drop the leading "/cmd" label (typing / in ChatGPT, Claude or Gemini opens their own menu).
  2. Paste boxes ([paste ...], [attach ...], [upload ...]) move to the end as "Here is my text:".
  3. A blank that ends a sentence after a colon ("...example): [topic].") or a short "Label: [x]."
     sentence, or a "Label:\\n[x]" block, is removed and its label becomes a plain cue at the end.
  4. Number defaults like [5] become plain numbers.
  5. Tokens that tell the AI what to write for missing facts ([blank], [need: what], [unclear]...) stay.
  6. Any other mid-sentence blank becomes a round-bracket reference, listed at the end. These are
     reported as "references" (did not convert cleanly).
  7. Line breaks become spaces (iPhone flattens them anyway).
Output always ends with "Here is my text:".
"""
import re

AI_TOK = {"[blank]", "[blanks]", "[add a fact here]", "[add your point here]", "[add]", "[need info]", "[unclear]", "[your answer]"}
PASTE_RE = re.compile(r"^\[(paste|attach|upload)\b", re.I)


def kind(tok):
    if tok in AI_TOK or tok.lower().startswith("[need:"):
        return "ai"
    if re.fullmatch(r"\[\d+\]", tok):
        return "default"
    if PASTE_RE.match(tok):
        return "paste"
    return "fill"


def _cue_label(tok):
    lab = tok[1:-1].strip()
    lab = re.sub(r"^(paste|attach|upload)\s+(the\s+|your\s+|my\s+|a\s+)?", "", lab, flags=re.I)
    return lab


VERBS = {"make", "help", "play", "break", "compare", "build", "explain", "check", "rewrite", "translate", "summarize",
         "give", "write", "here", "here's", "turn", "tell", "list", "suggest", "plan", "review", "read", "draft", "create",
         "find", "fix", "change", "sort", "look", "show", "rank", "score", "do", "run", "use", "i", "i'm", "i've"}


def _is_label(lab):
    w = lab.split()
    if not w or len(w) > 6 or w[0].lower() in VERBS:
        return False
    return not ({"this", "these", "me"} & {x.lower() for x in w})


def _lc(s):
    return s if s.startswith(("I ", "I'")) or re.match(r"[A-Z]{2}", s) else s[:1].lower() + s[1:]


def convert(prompt, cmd):
    """Return (text, status, notes). status: clean | cues | references."""
    t = prompt
    lead = "/" + cmd
    if t.startswith(lead):
        t = t[len(lead):].lstrip()
    toks = re.findall(r"\[[^\]]+\]", t)
    user = [k for k in toks if kind(k) in ("paste", "fill")]
    pastes = [k for k in toks if kind(k) == "paste"]
    notes, cues, refs = [], [], False
    if len(pastes) > 1:
        notes.append(f"{len(pastes)} paste boxes; they become cues at the end")

    # 3f. "Today is [date]." becomes a cue
    m = re.search(r"(^|(?<=[.!?])\s+|\n)Today is (\[date(?:, with the year)?\])\.(?=\s|$)", t)
    if m:
        t = t[:m.start()] + m.group(1) + t[m.end():]
        cues.append("today's date")
    # 4. defaults
    t = re.sub(r"\[(\d+)\]", r"\1", t)

    occ = []
    for tok in user:
        occ.append(tok)
    for tok in occ:
        if tok not in t:
            continue
        k = kind(tok)
        q = re.escape(tok)
        single_paste = (k == "paste" and len(pastes) == 1)
        # 3a. "Label:\n[tok]" block (its own line)
        m = re.search(r"(?:^|\n)\s*([A-Za-z][^\n:\[\]]{0,40}):[ \t]*\n[ \t]*" + q + r"[ \t]*(?=\n|$)", t)
        if m:
            label = m.group(1).strip()
            t = t[:m.start()] + "\n" + t[m.end():]
            if not single_paste:
                cues.append(label if k == "paste" else f"{_lc(label)} ({_cue_label(tok)})" if label.lower() not in _cue_label(tok).lower() else _cue_label(tok))
            continue
        # 3b. short "Label: [tok]." sentence (six words or fewer before the colon)
        m = re.search(r"(^|(?<=[.!?])\s+|\n)([A-Za-z][^.!?\n:\[\]]{0,60}): " + q + r"(?:\.(?=\s|$)|(?=\n|$))", t)
        if m and _is_label(m.group(2)):
            label = m.group(2).strip()
            t = t[:m.start()] + m.group(1) + t[m.end():]
            if not single_paste:
                cl = _cue_label(tok)
                cues.append(f"{_lc(label)} ({cl})" if label.lower() not in cl.lower() else cl)
            continue
        # 3c. "...: [tok]." ending a sentence
        m = re.search(r":\s*" + q + r"(?=\s*(?:[.!?]|\n|$))", t)
        if m:
            t = t[:m.start()] + t[m.end():]
            if not single_paste:
                cues.append(_cue_label(tok))
            continue
        # 3d. the token alone as its own sentence or line
        m = re.search(r"(^|(?<=[.!?])(?<![Vv]s\.)[ \t]+|\n)" + q + r"(?:\.?(?=\n|$)|\.(?=\s))", t)
        if m:
            t = t[:m.start()] + m.group(1) + t[m.end():]
            if not single_paste:
                cues.append(_cue_label(tok))
            continue
        # 3e. a paste box at the end of a line
        if k == "paste":
            m = re.search(r"[ \t]*" + q + r"[ \t]*(?=\n|$)", t)
            if m:
                t = t[:m.start()] + t[m.end():]
                if not single_paste:
                    cues.append(_cue_label(tok))
                continue
        # 6. reference in round brackets
        refs = True
        if k == "paste":
            t = t.replace(tok, "my text (at the end)" if single_paste else f"({_cue_label(tok)})", 1)
            if not single_paste:
                cues.append(_cue_label(tok))
        else:
            t = t.replace(tok, f"({_cue_label(tok)})", 1)
            cues.append(_cue_label(tok))
    # 7. flatten
    t = re.sub(r"\s*\n\s*", "\n", t.strip())
    lines = [l.strip() for l in t.split("\n") if l.strip()]
    out = ""
    for l in lines:
        if out and out[-1] not in ".!?:":
            out += "."
        out += (" " if out else "") + l
    out = re.sub(r"\s+([.,;:])", r"\1", out)
    out = re.sub(r"\.{2,}", ".", out)
    out = re.sub(r":\.", ".", out)
    out = re.sub(r" {2,}", " ", out).strip()
    if out and out[-1] == ":":
        out = out[:-1].rstrip() + "."
    if out and out[-1] not in ".!?":
        out += "."
    body = out
    tail = []
    if cues:
        tail.append("At the end I give: " + "; ".join(dict.fromkeys(cues)) + ".")
    if refs:
        tail.append("Words in round brackets refer to these.")
    tail.append("Here is my text:")
    out = out + " " + " ".join(tail)
    if refs:
        status = "references"
        notes.append("mid-sentence blanks kept as round-bracket references: " + ", ".join(
            _cue_label(k) for k in dict.fromkeys(user) if f"({_cue_label(k)})" in body or (kind(k) == "paste" and "my text (at the end)" in body)))
    elif cues:
        status = "cues"
    else:
        status = "clean"
    if any(_cue_label(k).lower().startswith("e.g.") for k in user):
        notes.append("a cue is only an example (starts 'e.g.'), so it reads oddly at the end")
    if len(out) > 2000:
        notes.append(f"{len(out)} characters, over the ~2,000 iPhone limit")
    return out, status, notes
