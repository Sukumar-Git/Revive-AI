(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var rupees = function (n) { return "₹" + Math.round(n || 0).toLocaleString("en-IN"); };

  function toast(msg) {
    var t = $("#toast"); if (!t) return;
    t.textContent = msg; t.classList.add("on");
    clearTimeout(toast.h); toast.h = setTimeout(function () { t.classList.remove("on"); }, 3200);
  }

  /* theme */
  var tb = $("#theme");
  if (tb) tb.addEventListener("click", function () {
    var d = document.documentElement, next = d.dataset.theme === "dark" ? "light" : "dark";
    d.dataset.theme = next; try { localStorage.setItem("theme", next); } catch (e) {}
  });

  /* hero stamp thud */
  var slip = $("#slip");
  if (slip && !reduce) slip.classList.add("shake");

  /* count-up numbers */
  function countUp(el, to) {
    var money = el.dataset.money, from = +el.dataset.count || 0;
    el.dataset.count = to;
    var fmt = function (v) { return money ? rupees(v) : Math.round(v); };
    if (reduce || from === to) { el.textContent = fmt(to); return; }
    var t0 = performance.now(), dur = 900;
    (function step(t) {
      var p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(from + (to - from) * e);
      if (p < 1) requestAnimationFrame(step);
    })(t0);
  }
  $$("[data-count]").forEach(function (el) { var to = +el.dataset.count; el.dataset.count = 0; countUp(el, to); });

  /* charts (plain SVG) */
  var NS = "http://www.w3.org/2000/svg";
  function drawWeeks(weeks) {
    var box = $("#chart-weeks"); if (!box) return;
    var W = 560, H = 230, pad = 26, max = Math.max.apply(null, weeks.map(function (w) { return w.value; }).concat([1]));
    var bw = (W - pad * 2) / weeks.length, s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Money revived per week">';
    s += '<line x1="' + pad + '" x2="' + (W - pad) + '" y1="' + (H - 30) + '" y2="' + (H - 30) + '" stroke="var(--ink)" stroke-width="2"/>';
    weeks.forEach(function (w, i) {
      var h = Math.max(w.value ? 3 : 0, (H - 80) * w.value / max), x = pad + i * bw + bw * 0.16, y = H - 30 - h, last = i === weeks.length - 1;
      s += '<rect x="' + x + '" y="' + y + '" width="' + bw * 0.68 + '" height="' + h + '" rx="3" fill="' + (last ? "var(--gold)" : "var(--blue)") + '" stroke="var(--ink)" stroke-width="2"' +
        (reduce ? "" : ' style="transform-origin:' + (x + bw * 0.34) + "px " + (H - 30) + 'px;animation:grow .7s ' + (i * 0.06) + 's both"') + "/>";
      if (w.value) s += '<text class="val" x="' + (x + bw * 0.34) + '" y="' + (y - 6) + '" text-anchor="middle">' + rupees(w.value) + "</text>";
      s += '<text x="' + (x + bw * 0.34) + '" y="' + (H - 12) + '" text-anchor="middle">' + w.label + "</text>";
    });
    box.innerHTML = s + "</svg>";
  }
  var st = document.createElement("style"); st.textContent = "@keyframes grow{from{transform:scaleY(0)}}"; document.head.appendChild(st);
  var cd = $("#chart-data");
  if (cd) { var d = JSON.parse(cd.textContent); drawWeeks(d.weeks); }

  function refresh(j) {
    if (!j) return;
    var s = j.stats;
    if (s) { countUp($("#st-revived"), s.revived); $("#st-won").textContent = s.won; countUp($("#st-pending"), s.pending);
      countUp($("#st-waiting"), s.waiting); countUp($("#st-dead"), s.dead); if ($("#st-owed")) countUp($("#st-owed"), s.owed); }
    if (j.weeks) drawWeeks(j.weeks);
  }

  /* coin burst */
  function coins(el) {
    if (reduce) return;
    var r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    for (var i = 0; i < 14; i++) {
      var c = document.createElement("div"); c.className = "coin"; c.style.left = x + "px"; c.style.top = y + "px";
      var a = Math.random() * Math.PI * 2, d = 60 + Math.random() * 90;
      c.style.setProperty("--dx", Math.cos(a) * d + "px"); c.style.setProperty("--dy", Math.sin(a) * d - 40 + "px");
      document.body.appendChild(c); setTimeout(function (n) { n.remove(); }.bind(null, c), 950);
    }
  }
  function emptyCheck() {
    var left = $$("#act-list .act:not(.gone)").length; $("#act-empty").hidden = left > 0;
  }

  /* Sold / Skip without reloading */
  $$("form.js-act").forEach(function (f) {
    f.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var card = f.closest(".act"), btn = $("button", f); btn.disabled = true;
      fetch(f.action, { method: "POST", headers: { "X-Requested-With": "fetch" } }).then(function (r) { return r.json(); }).then(function (j) {
        if (!j.ok) { toast("That one was already done."); card.classList.add("gone"); emptyCheck(); return; }
        if (j.status === "won") {
          var s = document.createElement("div"); s.className = "stamp stamp-done"; s.textContent = "REVIVED " + rupees(j.value);
          card.appendChild(s); coins(btn); toast(rupees(j.value) + " revived");
        } else toast("Skipped");
        setTimeout(function () { card.classList.add("won"); setTimeout(function () { card.classList.add("gone"); emptyCheck(); }, 420); }, j.status === "won" && !reduce ? 1100 : 50);
        refresh(j);
      }).catch(function () { btn.disabled = false; toast("Could not save. Check your internet and try again."); });
    });
  });

  /* customer replied */
  $$("form.js-reply").forEach(function (f) {
    f.addEventListener("submit", function (ev) {
      ev.preventDefault(); var b = $("button", f); b.disabled = true;
      fetch(f.action, { method: "POST", headers: { "X-Requested-With": "fetch" } }).then(function (r) { return r.json(); }).then(function (j) {
        if (j.ok) { b.textContent = "Replied ✓"; toast("Noted: the customer replied"); } else { b.disabled = false; }
      });
    });
  });
  /* confirm before deleting */
  $$("form.del").forEach(function (f) {
    f.addEventListener("submit", function (ev) { if (!confirm("Delete this? This cannot be undone.")) ev.preventDefault(); });
  });

  /* dashboard tabs (the address bar remembers the tab, so Back and redirects land right) */
  var TABS = { today: "today", actions: "today", udhaar: "udhaar", ledger: "ledger", sales: "ledger",
               stock: "ledger", requests: "ledger", progress: "progress" };
  function showTab() {
    if (!$(".tabbar")) return;
    var want = TABS[location.hash.slice(1)] || "today";
    $$(".tabpanel").forEach(function (p) { p.hidden = p.dataset.panel !== want; });
    $$(".tabbar a").forEach(function (a) { a.setAttribute("aria-selected", a.dataset.tab === want); });
    if (want === "ledger") { var h = location.hash.slice(1); var b = $('.tab[data-l="' + h + '"]'); if (b) b.click(); }
  }
  $$(".tabbar a").forEach(function (a) {
    a.addEventListener("click", function (e) { e.preventDefault(); history.replaceState(null, "", "#" + a.dataset.tab); showTab(); scrollTo(0, 0); });
  });
  addEventListener("hashchange", showTab); showTab();

  /* filter actions */
  $$(".tab[data-f]").forEach(function (b) {
    b.addEventListener("click", function () {
      $$(".tab[data-f]").forEach(function (x) { x.setAttribute("aria-pressed", x === b); });
      $$("#act-list .act").forEach(function (a) { a.hidden = b.dataset.f !== "all" && a.dataset.kind !== b.dataset.f; });
    });
  });

  /* ledger tabs + search */
  var cur = "stock";
  function ledger() {
    $$(".table[data-l]").forEach(function (t) { t.hidden = t.dataset.l !== cur; });
    var q = ($("#lsearch").value || "").toLowerCase();
    $$(".table[data-l=" + cur + "] tr").forEach(function (tr, i) { if (i) tr.hidden = q && tr.textContent.toLowerCase().indexOf(q) < 0; });
    $("#csv").href = "/export/" + cur + ".csv";
  }
  $$(".tab[data-l]").forEach(function (b) {
    b.addEventListener("click", function () { cur = b.dataset.l; $$(".tab[data-l]").forEach(function (x) { x.setAttribute("aria-pressed", x === b); }); ledger(); });
  });
  if ($("#lsearch")) $("#lsearch").addEventListener("input", ledger);

  /* demo simulator */
  $$("[data-sim]").forEach(function (b) {
    b.addEventListener("click", function (ev) {
      ev.preventDefault();
      b.style.pointerEvents = "none";
      fetch("/demo/simulate/" + b.dataset.sim, { method: "POST" }).then(function (r) { return r.json(); }).then(function (j) {
        toast(j.message || "Done"); setTimeout(function () { location.hash = "today"; location.reload(); }, 1200);
      }).catch(function () { b.style.pointerEvents = ""; toast("Could not do that. Try again."); });
    });
  });
})();
