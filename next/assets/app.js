/* Slash Guide library (visual mock): copy buttons, tabs, search, the / key, light/dark toggle.
   No tracking here; visit counts come from Fathom in the page head. No cookies; the theme choice stays in localStorage. */
(function () {
  "use strict";
  var live = document.createElement("p");
  live.className = "vh"; live.setAttribute("aria-live", "polite"); live.setAttribute("role", "status");
  document.body.appendChild(live);

  // ---- copy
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
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-copy]");
    if (!b) return;
    ev.preventDefault();
    var t = b.getAttribute("data-copy");
    if (t.charAt(0) === "#") { var src = document.querySelector(t); t = src ? src.textContent : ""; }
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

  // ---- tabs (any .tabs block)
  document.querySelectorAll(".tabs").forEach(function (box) {
    var tabs = Array.prototype.slice.call(box.querySelectorAll("[role=tab]"));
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
    // open the tab the visitor last chose on any page (kept in this tab only)
    try {
      var pref = sessionStorage.getItem("sg-tool");
      var hit = pref && tabs.filter(function (t) { return t.getAttribute("data-tool") === pref; })[0];
      if (hit) sel(hit, false);
      tabs.forEach(function (t) { t.addEventListener("click", function () { var k = t.getAttribute("data-tool"); if (k) sessionStorage.setItem("sg-tool", k); }); });
    } catch (e) {}
  });

  // ---- "/" focuses search (home) or goes to it
  var q = document.getElementById("q");
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "/" || ev.metaKey || ev.ctrlKey || ev.altKey) return;
    var t = ev.target, tag = t && t.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || (t && t.isContentEditable)) return;
    ev.preventDefault();
    if (q) { q.focus(); q.select(); }
    else { var home = document.querySelector(".logo"); if (home) location.href = home.getAttribute("href") + "#search"; }
  });

  // ---- home: search the real index (prompts, the skill, app commands); topic tiles stay as the browse view
  if (!q) return;
  var idxEl = document.getElementById("sg-index");
  var IDX = idxEl ? JSON.parse(idxEl.textContent) : [];
  var rows = document.getElementById("rows"), box = document.getElementById("results");
  var topics = document.getElementById("topics"), result = document.getElementById("result");
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); }
  var CP = '<svg class="i i-copy" viewBox="0 0 32 32" aria-hidden="true"><use href="#s-copy"/></svg><svg class="i i-check" viewBox="0 0 32 32" aria-hidden="true"><use href="#s-check"/></svg>';
  function apply() {
    var raw = q.value.toLowerCase().trim(), slash = raw.charAt(0) === "/";
    var terms = raw.replace(/^\//, "").split(/\s+/).filter(Boolean);
    if (!terms.length) { box.hidden = true; topics.hidden = false; result.textContent = ""; rows.innerHTML = ""; return; }
    var hits = IDX.filter(function (r) {
      var c = r.c.toLowerCase().replace(/^\//, "");
      if (slash) return c.indexOf(terms.join("")) === 0;
      return terms.every(function (t) { return r.q.indexOf(t) > -1 || c.indexOf(t) > -1; });
    });
    hits.sort(function (a, b) {
      var t = terms[0], ac = a.c.toLowerCase().replace(/^\//, ""), bc = b.c.toLowerCase().replace(/^\//, "");
      return (bc === t) - (ac === t) || (bc.indexOf(t) === 0) - (ac.indexOf(t) === 0);
    });
    rows.innerHTML = hits.slice(0, 40).map(function (r) {
      return '<li class="row"><a class="row-a" href="' + esc(r.u) + '"><span class="cmd">' + esc(r.c) + '</span><span class="d">' + esc(r.d) + '</span><small>' + esc(r.t) + '</small></a>' +
        (r.p ? '<button class="copy" type="button" data-copy="' + esc(r.p) + '">' + CP + '<span class="copy-l">Copy</span></button>' : "") + "</li>";
    }).join("");
    box.hidden = !hits.length; topics.hidden = true;
    result.innerHTML = hits.length ? (hits.length === 1 ? "1 match" : hits.length + " matches") + (hits.length > 40 ? ", showing the first 40" : "")
      : 'Nothing matches that yet. Try a simpler word, like <button type="button" class="inl" data-try="email">email</button> or <button type="button" class="inl" data-try="recipe">recipe</button>.';
  }
  var timer;
  q.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(apply, 60); });
  q.addEventListener("keydown", function (ev) { if (ev.key === "Escape") { q.value = ""; apply(); } });
  result.addEventListener("click", function (ev) { var b = ev.target.closest("[data-try]"); if (b) { q.value = b.getAttribute("data-try"); apply(); q.focus(); } });
  var params = new URLSearchParams(location.search);
  if (params.get("q")) { q.value = params.get("q"); apply(); }
  if (location.hash === "#search") q.focus();
})();

/* light / dark toggle: follows the system until the visitor picks; choice kept in localStorage only */
(function () {
  var btn = document.querySelector(".theme"); if (!btn) return;
  var root = document.documentElement, mq = window.matchMedia("(prefers-color-scheme: dark)");
  function cur() { return root.dataset.theme || (mq.matches ? "dark" : "light"); }
  function sync() {
    var c = cur();
    btn.setAttribute("aria-label", c === "dark" ? "Switch to light mode" : "Switch to dark mode");
    document.querySelectorAll('meta[name="theme-color"]').forEach(function (m) { m.content = c === "dark" ? "#141414" : "#ffffff"; m.removeAttribute("media"); });
  }
  btn.addEventListener("click", function () { var n = cur() === "dark" ? "light" : "dark"; root.dataset.theme = n; try { localStorage.setItem("sg-theme", n); } catch (e) {} sync(); });
  if (mq.addEventListener) mq.addEventListener("change", sync);
  sync();
})();
