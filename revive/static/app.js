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

  /* ROI calculator */
  if ($("#calc")) {
    var g = function (i) { return +$("#c" + i).value; };
    var calc = function () {
      for (var i = 1; i <= 5; i++) $("#o" + i).textContent = i === 2 || i === 4 || i === 5 ? g(i).toLocaleString("en-IN") : g(i);
      var a = g(1) * 0.25 * g(2), b = g(3) * 0.4 * g(4), c = g(5) * 0.15;
      $("#r1").textContent = rupees(a); $("#r2").textContent = rupees(b); $("#r3").textContent = rupees(c);
      $("#rt").textContent = rupees(a + b + c);
    };
    $$("#calc input[type=range]").forEach(function (el) { el.addEventListener("input", calc); });
    calc();
  }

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
  function drawKinds(k) {
    var box = $("#chart-kinds"); if (!box) return;
    var parts = [["service", "var(--blue)"], ["lost", "var(--gold)"], ["dead", "var(--red)"]], tot = parts.reduce(function (a, p) { return a + (k[p[0]] || 0); }, 0);
    var R = 70, C = 2 * Math.PI * R, off = 0, s = '<svg viewBox="0 0 220 200" role="img" aria-label="Share by source"><g transform="rotate(-90 110 100)">';
    if (!tot) s += '<circle cx="110" cy="100" r="' + R + '" fill="none" stroke="var(--line)" stroke-width="30"/>';
    parts.forEach(function (p) {
      var len = tot ? C * (k[p[0]] || 0) / tot : 0; if (!len) return;
      s += '<circle cx="110" cy="100" r="' + R + '" fill="none" stroke="' + p[1] + '" stroke-width="30" stroke-dasharray="' + len + " " + (C - len) + '" stroke-dashoffset="' + (-off) + '"/>'; off += len;
    });
    s += '</g><text class="val" x="110" y="98" text-anchor="middle" style="font-size:20px;font-family:var(--f-display)">' + rupees(tot) + '</text><text x="110" y="118" text-anchor="middle">total won</text></svg>';
    box.innerHTML = s;
  }
  var st = document.createElement("style"); st.textContent = "@keyframes grow{from{transform:scaleY(0)}}"; document.head.appendChild(st);
  var cd = $("#chart-data");
  if (cd) { var d = JSON.parse(cd.textContent); drawWeeks(d.weeks); drawKinds(d.kinds); }

  function refresh(j) {
    if (!j) return;
    var s = j.stats;
    if (s) { countUp($("#st-revived"), s.revived); $("#st-won").textContent = s.won; countUp($("#st-pending"), s.pending);
      countUp($("#st-waiting"), s.waiting); countUp($("#st-dead"), s.dead);  }
    if (j.weeks) drawWeeks(j.weeks); if (j.kinds) drawKinds(j.kinds);
    if (j.feed && $("#feed")) {
      var ic = { sale: "🧾", request: "🎯", stock: "📦", win: "💰" };
      $("#feed").innerHTML = j.feed.map(function (f) { return "<li><span>" + ic[f.kind] + "</span><span></span><small>" + f.when + "</small></li>"; }).join("");
      $$("#feed li").forEach(function (li, i) { li.children[1].textContent = j.feed[i].text; });
    }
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

  /* language: English / Telugu / Hindi for the main labels */
  var T = {
    te: { nav_actions: "చర్యలు", nav_lists: "జాబితాలు", find: "ఇప్పుడే డబ్బు వెతుకు", msgs: "పంపాల్సిన సందేశాలు", add: "జోడించండి",
          revived: "తిరిగి వచ్చిన డబ్బు", waiting: "వేచి ఉన్న చర్యలు", owed: "వసూలు చేయాల్సిన ఉధార్", dead: "అమ్ముడుపోని స్టాక్", lists: "మీ జాబితాలు",
          cust: "వేచి ఉన్న కస్టమర్లు" },
    hi: { nav_actions: "कार्य", nav_lists: "सूचियाँ", find: "अभी पैसा खोजें", msgs: "भेजने वाले संदेश", add: "जोड़ें",
          revived: "वापस मिला पैसा", waiting: "इंतज़ार में कार्य", owed: "वसूलने वाला उधार", dead: "न बिका स्टॉक", lists: "आपकी सूचियाँ",
          cust: "इंतज़ार में ग्राहक" }
  };
  var map = { "#actions h2": "msgs", ".stat.big > span": "revived", "#st-pending": null };
  var lb = $("#lang");
  if (lb) {
    var langs = ["en", "te", "hi"], labels = { en: "EN", te: "తె", hi: "हि" }, cur2 = "en";
    try { cur2 = localStorage.getItem("lang") || "en"; } catch (e) {}
    var sel = [["#actions h2", "msgs"], [".stat.big > span", "revived"], ["#st-pending", null], [".dash-head .btn", "find"], ["aside .panel:first-child h2", "add"],
               ["#ledger h2", "lists"], ["[data-i=nav_actions]", "nav_actions"], ["[data-i=nav_lists]", "nav_lists"]];
    var orig = {};
    var applyLang = function () {
      lb.textContent = labels[cur2];
      sel.forEach(function (p) {
        if (!p[1]) return; var el = $(p[0]); if (!el) return;
        if (!(p[0] in orig)) orig[p[0]] = el.textContent;
        el.textContent = cur2 === "en" ? orig[p[0]] : T[cur2][p[1]];
      });
      var st = [["#st-pending", "waiting"], ["#st-waiting", "cust"], ["#st-owed", "owed"], ["#st-dead", "dead"]];
      st.forEach(function (p) { var el = $(p[0]); if (!el) return; var sp = el.parentNode.firstElementChild; var k = "s" + p[0];
        if (!(k in orig)) orig[k] = sp.textContent; sp.textContent = cur2 === "en" ? orig[k] : T[cur2][p[1]]; });
    };
    lb.addEventListener("click", function () {
      cur2 = langs[(langs.indexOf(cur2) + 1) % 3]; try { localStorage.setItem("lang", cur2); } catch (e) {} applyLang();
    });
    applyLang();
  }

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
        toast(j.message || "Done"); setTimeout(function () { location.href = "/#actions"; location.reload(); }, 1400);
      }).catch(function () { b.style.pointerEvents = ""; toast("Could not do that. Try again."); });
    });
  });
})();
