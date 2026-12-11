/* Slash Guide library: copy buttons, tabs, search + tool filter, the / key, light/dark toggle.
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

  // ---- show all rows in a group
  document.querySelectorAll(".grp-more").forEach(function (b) {
    var g = b.closest(".grp"), lab = b.textContent;
    b.addEventListener("click", function () {
      var open = g.classList.toggle("open");
      b.setAttribute("aria-expanded", String(open));
      b.textContent = open ? "Show fewer" : lab;
      if (open) { var f = g.querySelector(".row.x .row-a"); if (f) f.focus(); }
    });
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

  // ---- home: search + tool filter
  if (!q) return;
  var items = Array.prototype.slice.call(document.querySelectorAll("[data-q]"));
  var chips = Array.prototype.slice.call(document.querySelectorAll(".chip[data-tool]"));
  var count = document.getElementById("count"), empty = document.getElementById("empty");
  var tool = "all";
  items.forEach(function (r) { r._q = r.getAttribute("data-q"); r._t = (r.getAttribute("data-tools") || "").split(" "); });

  function apply() {
    var terms = q.value.toLowerCase().replace(/^\//, "").trim().split(/\s+/).filter(Boolean);
    var n = 0;
    items.forEach(function (r) {
      var ok = (tool === "all" || r._t.indexOf(tool) > -1) && terms.every(function (t) { return r._q.indexOf(t) > -1; });
      r.hidden = !ok; if (ok) n++;
    });
    document.querySelectorAll(".grp").forEach(function (g) { g.hidden = !g.querySelector("[data-q]:not([hidden])"); });
    document.querySelectorAll(".shelf").forEach(function (s) {
      var c = s.querySelectorAll("[data-q]:not([hidden])").length;
      s.hidden = c === 0;
      var sc = s.querySelector(".shelf-n"); if (sc) sc.textContent = c;
    });
    var filtered = terms.length || tool !== "all";
    document.body.classList.toggle("filtering", !!filtered);
    count.hidden = !filtered;
    count.textContent = n === 1 ? "1 match" : n + " matches";
    empty.hidden = n > 0;
  }
  var timer;
  q.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(apply, 60); });
  q.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") { ev.preventDefault(); var f = document.querySelector(".shelf:not([hidden])"); if (f) f.scrollIntoView(); }
    if (ev.key === "Escape") { q.value = ""; apply(); }
  });
  chips.forEach(function (c) {
    c.addEventListener("click", function () {
      tool = c.getAttribute("data-tool");
      chips.forEach(function (x) { x.setAttribute("aria-pressed", String(x === c)); });
      if (tool === "all") document.body.removeAttribute("data-tool"); else document.body.setAttribute("data-tool", tool);
      apply();
    });
  });
  document.querySelectorAll("[data-try]").forEach(function (b) {
    b.addEventListener("click", function () { q.value = b.getAttribute("data-try"); apply(); q.focus(); });
  });
  var params = new URLSearchParams(location.search);
  if (params.get("q")) q.value = params.get("q");
  apply();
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
    document.querySelectorAll('meta[name="theme-color"]').forEach(function (m) { m.content = c === "dark" ? "#111112" : "#ffffff"; m.removeAttribute("media"); });
  }
  btn.addEventListener("click", function () { var n = cur() === "dark" ? "light" : "dark"; root.dataset.theme = n; try { localStorage.setItem("sg-theme", n); } catch (e) {} sync(); });
  if (mq.addEventListener) mq.addEventListener("change", sync);
  sync();
})();
