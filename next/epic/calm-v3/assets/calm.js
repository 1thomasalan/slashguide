/* Slash Guide, Calm design (live 2026-12-18): prompt blanks and paste boxes, copy, search and topics, tabs, the / key.
   No tracking here; visit counts come from Fathom in the page head. No cookies, no localStorage. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var esc = function (s) { return s.replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  var RM = matchMedia("(prefers-reduced-motion: reduce)");

  var live = document.createElement("p");
  live.className = "vh"; live.setAttribute("aria-live", "polite"); live.setAttribute("role", "status");
  document.body.appendChild(live);

  function copyText(t) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(t);
    return new Promise(function (ok, fail) {
      var ta = document.createElement("textarea");
      ta.value = t; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy") ? ok() : fail(); } catch (e) { fail(e); }
      document.body.removeChild(ta);
    });
  }

  // ---- plain copy buttons (app commands, guide pages)
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-copy]");
    if (!b) return;
    ev.preventDefault();
    var t = b.getAttribute("data-copy");
    var l = b.querySelector(".copy-l"), old = l ? l.textContent : "";
    copyText(t).then(function () {
      b.classList.add("done"); if (l) l.textContent = "Copied";
      live.textContent = "Copied to your clipboard";
      clearTimeout(b._t);
      b._t = setTimeout(function () { b.classList.remove("done"); if (l) l.textContent = old; }, 1800);
    }, function () {
      if (l) l.textContent = "Select and copy";
      live.textContent = "Copy did not work here. Select the text and copy it.";
    });
  });

  // ---- tabs (guide pages); the tool picked stays for this browser tab only
  $$(".tabs").forEach(function (box) {
    var tabs = $$("[role=tab]", box);
    function sel(t, focus) {
      tabs.forEach(function (x) {
        var on = x === t;
        x.setAttribute("aria-selected", String(on)); x.tabIndex = on ? 0 : -1;
        document.getElementById(x.getAttribute("aria-controls")).hidden = !on;
      });
      if (focus) t.focus();
    }
    tabs.forEach(function (t, i) {
      t.addEventListener("click", function () { sel(t, false); });
      t.addEventListener("keydown", function (e) {
        var n = null;
        if (e.key === "ArrowRight") n = tabs[(i + 1) % tabs.length];
        if (e.key === "ArrowLeft") n = tabs[(i - 1 + tabs.length) % tabs.length];
        if (e.key === "Home") n = tabs[0];
        if (e.key === "End") n = tabs[tabs.length - 1];
        if (n) { e.preventDefault(); sel(n, true); }
      });
    });
    try {
      var pref = sessionStorage.getItem("sg-tool");
      var hit = pref && tabs.filter(function (t) { return t.getAttribute("data-tool") === pref; })[0];
      if (hit) sel(hit, false);
      tabs.forEach(function (t) { t.addEventListener("click", function () { var k = t.getAttribute("data-tool"); if (k) sessionStorage.setItem("sg-tool", k); }); });
    } catch (e) {}
  });

  // ---- "/" focuses search on the home page, or goes there
  var q = document.getElementById("q");
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "/" || ev.metaKey || ev.ctrlKey || ev.altKey) return;
    var t = ev.target, tag = t && t.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || (t && t.isContentEditable)) return;
    ev.preventDefault();
    if (q) { q.focus(); q.select(); }
    else { var home = $(".mark"); if (home) location.href = home.getAttribute("href") + "#search"; }
  });

  // ---- home: open an app group when the address points at it
  function openApp() {
    var h = location.hash.slice(1);
    if (!h) return;
    var d = document.getElementById(h);
    if (d && d.tagName === "DETAILS") { d.open = true; d.scrollIntoView(); }
  }
  addEventListener("hashchange", openApp); openApp();

  // ---- home: search and topics
  if (q) {
    var rows = $$("#list li[data-q]").map(function (li) {
      var a = $("a", li);
      return { li: li, q: li.getAttribute("data-q"), sec: li.getAttribute("data-sec"), href: a.getAttribute("href"),
               c: $(".c", li).textContent.replace(/^\//, ""), d: $(".d", li).textContent };
    });
    var groups = $$("#list .group"), chips = $$("#chips .chip"), sbox = $("#search");
    var list = $("#list"), res = $("#results"), empty = $("#empty"), status = $("#status");
    var topic = "all";
    var hl = function (text, term) {
      if (!term) return esc(text);
      var i = text.toLowerCase().indexOf(term);
      if (i < 0) return esc(text);
      return esc(text.slice(0, i)) + "<mark>" + esc(text.slice(i, i + term.length)) + "</mark>" + esc(text.slice(i + term.length));
    };
    var tick = function (el) { if (RM.matches) return; el.classList.remove("tick"); void el.offsetWidth; el.classList.add("tick"); };
    var apply = function (anim) {
      var term = q.value.trim().toLowerCase().replace(/^\/+/, "");
      var words = term.split(/\s+/).filter(Boolean);
      sbox.classList.toggle("has", !!q.value);
      document.body.classList.toggle("searching", !!term);
      var ps = rows.filter(function (r) { return (topic === "all" || r.sec === topic) && words.every(function (w) { return r.q.indexOf(w) > -1; }); });
      if (term) {
        var rank = function (r) { return r.c.indexOf(term) === 0 ? 0 : r.c.indexOf(term) > -1 ? 1 : 2; };
        ps = ps.map(function (r, i) { return [rank(r), i, r]; }).sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; }).map(function (x) { return x[2]; });
        res.innerHTML = '<div class="group"><ul class="rows">' + ps.map(function (r) {
          return '<li><a href="' + r.href + '"><span class="c">/' + hl(r.c, term) + '</span><span class="d">' + hl(r.d, term) + "</span></a></li>";
        }).join("") + "</ul></div>";
        list.hidden = true; res.hidden = !ps.length;
        if (anim) tick(res);
      } else {
        res.hidden = true; res.innerHTML = ""; list.hidden = false;
        rows.forEach(function (r) { r.li.hidden = !(topic === "all" || r.sec === topic); });
        groups.forEach(function (g) { g.hidden = !(topic === "all" || g.getAttribute("data-sec") === topic); });
        if (anim) tick(list);
      }
      empty.hidden = ps.length > 0;
      if (!ps.length) list.hidden = true;
      var n = ps.length, tname = topic === "all" ? "" : $('#chips .chip[data-sec="' + topic + '"]').textContent;
      status.textContent = term || topic !== "all" ? (n === 1 ? "1 prompt" : n + " prompts") + (term ? " match" : " in " + tname) : "Grouped by topic";
    };
    var setTopic = function (t) {
      topic = t;
      chips.forEach(function (c) { c.setAttribute("aria-pressed", String(c.getAttribute("data-sec") === t)); });
    };
    chips.forEach(function (c) { c.addEventListener("click", function () { setTopic(c.getAttribute("data-sec")); apply(true); }); });
    q.addEventListener("input", function () { apply(true); });
    q.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { q.value = ""; apply(true); }
      if (e.key === "Enter") { var a = $("#results a") || (!list.hidden && $("#list li:not([hidden]) a")); if (a && q.value.trim()) { e.preventDefault(); location.href = a.getAttribute("href"); } }
    });
    $("#clr").addEventListener("click", function () { q.value = ""; apply(true); q.focus(); });
    $("#reset").addEventListener("click", function () { q.value = ""; setTopic("all"); apply(true); q.focus(); });
    var params = new URLSearchParams(location.search);
    if (params.get("q")) q.value = params.get("q");
    // a topic link from a prompt page (/#p-everyday-write-it-for-me) also picks that topic
    var g0 = location.hash && document.getElementById(location.hash.slice(1));
    if (g0 && g0.classList.contains("group")) setTopic(g0.getAttribute("data-sec"));
    apply(false);
    if (location.hash === "#search") q.focus();
  }

  // ---- prompt pages: blanks, paste boxes, copy, fill in the example, guard sentence
  $$(".pw").forEach(function (pw) {
    var box = $(".prompt", pw);
    var exv = null;
    try { exv = JSON.parse(pw.getAttribute("data-exv") || "null"); } catch (e) {}
    $$(".pdot", box).forEach(function (d) { d.remove(); });
    $$(".pblank", box).forEach(function (s) {
      var tok = s.getAttribute("data-tok"), lab = tok.slice(1, -1);
      var t = document.createElement("textarea");
      t.className = "paste"; t.rows = 3; t.spellcheck = false;
      t.setAttribute("aria-label", "Paste box: " + lab);
      t.placeholder = lab.charAt(0).toUpperCase() + lab.slice(1);
      t.dataset.tok = tok; t.dataset.block = s.getAttribute("data-block"); t.dataset.dot = s.getAttribute("data-dot");
      s.replaceWith(t);
    });
    $$(".blank", box).forEach(function (b) {
      var tok = b.getAttribute("data-tok");
      b.textContent = ""; b.setAttribute("contenteditable", "true"); b.setAttribute("role", "textbox");
      b.setAttribute("aria-label", "Blank: " + tok.slice(1, -1)); b.setAttribute("data-ph", tok); b.spellcheck = false;
    });
    var all = $$(".blank,.paste", box), pastes = $$(".paste", box), blanks = $$(".blank", box);
    var val = function (el) { return el.tagName === "TEXTAREA" ? el.value : el.textContent; };
    var clearb = $(".clearb", pw), copy = $(".cbtn", pw), copyT = $(".cbtn-t", pw), liveP = $(".live", pw), fx = $(".fillex", pw);
    var syncClear = function () { if (clearb) clearb.hidden = !all.some(function (b) { return val(b).trim(); }); };
    var grow = function (t) { t.style.height = "auto"; t.style.height = (t.scrollHeight + 3) + "px"; };
    var settle = function (b) { if (RM.matches) return; b.classList.remove("settle"); void b.offsetWidth; b.classList.add("settle"); };
    pastes.forEach(function (t) {
      t.addEventListener("input", function () { grow(t); t.classList.toggle("filled", !!t.value.trim()); syncClear(); });
      grow(t);
    });
    blanks.forEach(function (b) {
      b.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); var k = all.indexOf(b); (all[k + 1] || copy).focus(); } });
      b.addEventListener("paste", function (e) { e.preventDefault(); var t = (e.clipboardData || window.clipboardData).getData("text").replace(/\s+/g, " "); document.execCommand("insertText", false, t); });
      b.addEventListener("input", function () { if (!b.textContent) b.innerHTML = ""; syncClear(); });
      b.addEventListener("blur", function () {
        var t = b.textContent.trim();
        if (!t) { b.innerHTML = ""; b.classList.remove("filled"); return; }
        if (!b.classList.contains("filled")) { b.classList.add("filled"); settle(b); }
      });
    });
    var promptText = function () {
      // Prompt words are joined with single spaces. Pasted text keeps its own line breaks.
      // An inline paste box is copied inside quotes, the way the tested examples were written.
      var out = "";
      (function walk(parent) {
        parent.childNodes.forEach(function (n) {
          if (n.nodeType === 3) { out += n.nodeValue.replace(/\s+/g, " "); return; }
          if (n.nodeType !== 1) return;
          if (n.classList.contains("paste")) {
            var t = n.value.replace(/\r/g, "").trim();
            if (!t) { out += n.dataset.tok + (n.dataset.dot === "1" ? "." : ""); return; }
            if (n.dataset.block === "1") out = out.replace(/ +$/, "") + "\n" + t + "\n";
            else out += '"' + t.replace(/^"([\s\S]*)"$/, "$1") + '"';
            return;
          }
          if (n.classList.contains("blank")) { var v = n.textContent.replace(/\s+/g, " ").trim(); out += v || n.dataset.tok; return; }
          walk(n);
        });
      })(box);
      return out.replace(/ *\n */g, "\n").replace(/ {2,}/g, " ").trim();
    };
    pw._text = promptText;
    var tmr;
    copy.addEventListener("click", function () {
      var t = promptText();
      copyText(t).then(function () { done(true); }, function () { done(false); });
      function done(ok) {
        copy.classList.add("done"); copyT.textContent = ok ? "Copied" : "Select and copy";
        liveP.textContent = ok ? "Prompt copied. Paste it into your AI chat." : "Copy did not work here. Select the prompt text and copy it.";
        clearTimeout(tmr); tmr = setTimeout(function () { copy.classList.remove("done"); copyT.textContent = "Copy prompt"; }, 2200);
      }
    });
    if (fx && exv) fx.addEventListener("click", function () {
      all.forEach(function (b, i) {
        if (b.tagName === "TEXTAREA") { b.value = exv[i] || ""; grow(b); b.classList.toggle("filled", !!b.value); return; }
        b.textContent = exv[i] || ""; b.classList.toggle("filled", !!b.textContent); if (b.textContent) settle(b);
      });
      syncClear();
    });
    if (clearb) clearb.addEventListener("click", function () {
      all.forEach(function (b) { if (b.tagName === "TEXTAREA") { b.value = ""; grow(b); } else b.innerHTML = ""; b.classList.remove("filled"); });
      syncClear(); if (all[0]) all[0].focus();
    });
    var g = $(".guard", box);
    if (g) {
      var ans = document.getElementById(g.getAttribute("data-ans"));
      g.setAttribute("role", "button"); g.tabIndex = 0; g.setAttribute("aria-pressed", "false");
      g.setAttribute("aria-controls", g.getAttribute("data-ans"));
      g.setAttribute("aria-label", "Show what this sentence did in the real answer");
      g.addEventListener("click", function (e) {
        if (e.target.closest(".blank")) return;
        var on = g.getAttribute("aria-pressed") !== "true";
        g.setAttribute("aria-pressed", String(on));
        if (!ans) return;
        ans.classList.toggle("lit", on);
        if (on) { var r = ans.getBoundingClientRect(); if (r.top > innerHeight - 80 || r.bottom < 0) ans.scrollIntoView({ behavior: RM.matches ? "auto" : "smooth", block: "center" }); }
      });
      g.addEventListener("keydown", function (e) { if ((e.key === "Enter" || e.key === " ") && !e.target.closest(".blank")) { e.preventDefault(); g.click(); } });
    }
  });
})();
