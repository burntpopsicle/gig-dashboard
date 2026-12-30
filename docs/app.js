/* Gig Radar — static dashboard for geospatial gig leads. No dependencies. */
(function () {
  "use strict";

  var DATA_URL = "data/jobs.json";
  var LS_STATUS = "gr_status_v1";
  var LS_LAST_VISIT = "gr_last_visit";
  var LS_SORT = "gr_sort_v1";
  var TAG_FILTERS = { gis: "GIS", survey: "Survey / Civil", lidar: "LiDAR / UAS", env: "Environmental", energy: "Energy / Utilities", cad: "CAD / BIM" };
  var STRONG_FIT = 24;

  var state = {
    jobs: [],
    meta: {},
    filter: "all",
    query: "",
    sort: "match",
    statuses: {},
    newThreshold: null,
    loadedAt: null,
    loadError: null
  };

  function $(id) { return document.getElementById(id); }

  function readJSON(key, fallback) {
    try {
      var raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (e) { return fallback; }
  }
  function writeJSON(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* storage blocked */ }
  }
  function readRaw(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function writeRaw(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* ignore */ }
  }

  function statusOf(job) {
    var s = state.statuses[job.id];
    return s && s.status ? s.status : null;
  }

  function timeOf(iso) {
    var t = Date.parse(iso || "");
    return isNaN(t) ? 0 : t;
  }

  function isNew(job) {
    if (!job.active) return false;
    var st = statusOf(job);
    if (st === "applied" || st === "skipped") return false;
    return timeOf(job.first_seen) > state.newThreshold;
  }

  function isStrongFit(job) {
    return job.active && !job.degree_required && (job.match || 0) >= STRONG_FIT;
  }

  function relativeDate(isoDate) {
    if (!isoDate) return "";
    var d = new Date(isoDate + "T00:00:00");
    if (isNaN(d.getTime())) return isoDate;
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function daysAgo(isoDate) {
    if (!isoDate) return null;
    var d = Date.parse(isoDate + "T00:00:00");
    if (isNaN(d)) return null;
    return Math.floor((Date.now() - d) / 86400000);
  }

  function postedLabel(job) {
    var days = daysAgo(job.posted);
    if (days === null) return "";
    if (days <= 0) return "Posted today";
    if (days === 1) return "Posted yesterday";
    if (days < 14) return "Posted " + days + "d ago";
    if (days < 60) return "Posted " + Math.round(days / 7) + "w ago";
    return "Posted " + relativeDate(job.posted);
  }

  function updatedLabel(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return "";
    var diffMin = Math.round((Date.now() - d.getTime()) / 60000);
    if (diffMin < 2) return "just now";
    if (diffMin < 60) return diffMin + " min ago";
    var h = Math.round(diffMin / 60);
    if (h < 24) return h + "h ago";
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  }

  function payDisplay(job) {
    if (job.pay_text) return job.pay_text.replace(/\s*USD\s*/i, " ").replace(/\s+/g, " ").trim();
    if (job.pay_max) return "$" + job.pay_max + (job.pay_unit ? "/" + job.pay_unit : "");
    return "Pay not listed";
  }

  function shortenHours(h) {
    if (!h) return "";
    var s = String(h).replace(/\s+/g, " ").trim();
    if (/^not listed$/i.test(s)) return "";
    s = s.replace(/^Approximately\s+/i, "~").replace(/^About\s+/i, "~");
    s = s.replace(/\s*hours?\s*(a|per)\s*week/i, " hrs/wk").replace(/\s*a week/i, "/wk");
    if (s.length > 34) s = s.slice(0, 33).trim() + "…";
    return s;
  }

  function haystack(job) {
    return [
      job.title, job.summary, job.pay_text, job.hours, job.location_scope, (job.tags || []).join(" "),
      (job.work || []).join(" "), (job.requirements || []).join(" "), (job.preferred || []).join(" ")
    ].join(" \n ").toLowerCase();
  }

  function matchesFilter(job, filter) {
    var st = statusOf(job);
    if (filter === "archived") return !job.active;
    if (!job.active) return false;
    switch (filter) {
      case "all": return st !== "skipped";
      case "new": return isNew(job);
      case "top": return isStrongFit(job) && st !== "skipped";
      case "nodegree": return !job.degree_required && st !== "skipped";
      case "usonly": return job.location_scope === "US only" && st !== "skipped";
      case "saved": return st === "saved";
      case "applied": return st === "applied";
      case "skipped": return st === "skipped" || job.archived_skipped === true;
      default:
        if (TAG_FILTERS[filter]) return (job.tags || []).indexOf(TAG_FILTERS[filter]) !== -1 && st !== "skipped";
        return st !== "skipped";
    }
  }

  function matchesQuery(job, query) {
    if (!query) return true;
    var hay = job._hay || (job._hay = haystack(job));
    return query.toLowerCase().split(/\s+/).filter(Boolean).every(function (term) { return hay.indexOf(term) !== -1; });
  }

  function sortJobs(list, sort) {
    function payVal(j) { return j.pay_max == null ? -1 : j.pay_max; }
    return list.slice().sort(function (a, b) {
      if (sort === "new") {
        var d = timeOf(b.first_seen) - timeOf(a.first_seen);
        return d || (b.match || 0) - (a.match || 0);
      }
      if (sort === "posted") {
        return String(b.posted || "").localeCompare(String(a.posted || "")) || (b.match || 0) - (a.match || 0);
      }
      if (sort === "pay") {
        return payVal(b) - payVal(a) || (b.match || 0) - (a.match || 0);
      }
      return (b.match || 0) - (a.match || 0) || String(b.posted || "").localeCompare(String(a.posted || "")) || timeOf(b.first_seen) - timeOf(a.first_seen);
    });
  }

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "text") node.textContent = attrs[k];
        else if (k === "class") node.className = attrs[k];
        else if (k === "dataset") Object.keys(attrs.dataset).forEach(function (dk) { node.dataset[dk] = attrs.dataset[dk]; });
        else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) node.setAttribute(k, attrs[k] === true ? "" : attrs[k]);
      });
    }
    (children || []).forEach(function (c) {
      if (c == null) return;
      node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return node;
  }

  function badge(text, cls) { return el("span", { class: "badge " + cls, text: text }); }

  function statusButton(job, status, symbol, label, title) {
    var active = statusOf(job) === status;
    return el("button", {
      class: "sbtn" + (active ? " on" : ""),
      type: "button",
      "aria-pressed": active ? "true" : "false",
      "aria-label": title,
      title: title,
      dataset: { status: status, id: job.id }
    }, [
      el("span", { "aria-hidden": "true", text: symbol }),
      el("span", { class: "lbl", text: label })
    ]);
  }

  function buildDetails(job) {
    var kids = [];
    if (job.work && job.work.length) {
      kids.push(el("h4", { text: "The work" }));
      kids.push(el("ul", null, job.work.map(function (w) { return el("li", { text: w }); })));
    }
    if (job.requirements && job.requirements.length) {
      kids.push(el("h4", { text: "Pay & requirements" }));
      kids.push(el("ul", null, job.requirements.map(function (w) { return el("li", { text: w }); })));
    }
    if (job.preferred && job.preferred.length) {
      kids.push(el("h4", { text: "Preferred / helpful" }));
      kids.push(el("ul", null, job.preferred.map(function (w) { return el("li", { text: w }); })));
    }
    if (job.how_to_apply && job.how_to_apply.length) {
      kids.push(el("h4", { text: "How to apply" }));
      kids.push(el("p", { text: job.how_to_apply.join(" ") }));
    }
    var metaBits = [];
    metaBits.push((job.apply_hint || "Open listing to apply") + ".");
    metaBits.push("Posted " + (job.posted || "?") + (job.valid_through ? " · listed until " + job.valid_through : "") + ".");
    metaBits.push("First seen " + (job.first_seen ? new Date(job.first_seen).toLocaleDateString() : "?") + " · source: " + (job.source || "OpenTrain AI") + ".");
    if (job.company && job.source && job.company.toLowerCase() !== job.source.toLowerCase()) metaBits.push("Company: " + job.company + ".");
    if (job.also_sources && job.also_sources.length) metaBits.push("Also listed on " + job.also_sources.join(", ") + ".");
    if (job.source_carried) metaBits.push("Source couldn't be re-checked on the latest automated refresh" + (job.last_seen ? " (last confirmed " + new Date(job.last_seen).toLocaleString() + ")" : "") + ".");
    if (job.countries_count > 1) metaBits.push("Open to " + job.countries_count + " countries (includes the U.S.).");
    if (job.engagement) metaBits.push("Engagement: " + job.engagement + ".");
    kids.push(el("p", { class: "detail-meta", text: metaBits.join(" ") }));
    if (!kids.length) return null;
    return el("details", { class: "more" }, [
      el("summary", { text: "Details, requirements & how to apply" }),
      el("div", null, kids)
    ]);
  }

  function renderCard(job) {
    var st = statusOf(job);
    var classes = ["card"];
    if (isNew(job)) classes.push("is-new");
    if (st) classes.push("st-" + st);
    if (!job.active) classes.push("archived");

    var badges = [];
    if (!job.active) badges.push(badge("Archived", "arch"));
    if (isNew(job)) badges.push(badge("NEW", "new"));
    if (job.active && isStrongFit(job)) badges.push(badge("Strong fit", "fit"));
    if (job.active && job.degree_required) badges.push(badge("Degree required", "deg"));
    if (st === "applied") badges.push(badge("Applied", "applied"));
    if (st === "saved") badges.push(badge("Saved", "saved"));

    var payText = payDisplay(job);
    var payNode = el("span", { class: "pay" + (/not listed/i.test(payText) ? " na" : ""), text: payText });

    var metaBits = [];
    var hrs = shortenHours(job.hours);
    if (hrs) metaBits.push(hrs);
    if (job.location_scope) metaBits.push(job.location_scope);
    var pl = postedLabel(job);
    if (pl) metaBits.push(pl);

    var tags = [];
    if (job.source) tags.push(el("span", { class: "tag src", text: "via " + job.source }));
    tags = tags.concat((job.tags || []).map(function (t) { return el("span", { class: "tag", text: t }); }));
    if (job.active && !job.degree_required) tags.push(el("span", { class: "tag", text: "No degree needed" }));
    if (job.no_ai_experience_needed) tags.push(el("span", { class: "tag", text: "No AI experience needed" }));
    if (job.python_mentioned) tags.push(el("span", { class: "tag", text: "Python mentioned" }));

    var titleLink = el("a", { href: job.url, target: "_blank", rel: "noopener noreferrer", text: job.title });
    var applyLink = el("a", { class: "apply", href: job.url, target: "_blank", rel: "noopener noreferrer" }, ["View & apply ↗"]);

    var actions = el("div", { class: "actions" }, [
      applyLink,
      statusButton(job, "saved", "☆", "Save", "Save for later"),
      statusButton(job, "applied", "✓", "Applied", "Mark as applied"),
      statusButton(job, "skipped", "✕", "Skip", "Skip / hide this lead")
    ]);

    var card = el("article", { class: classes.join(" "), dataset: { id: job.id } }, [
      badges.length ? el("div", { class: "card-top" }, badges) : null,
      el("h2", null, [titleLink]),
      el("div", { class: "payrow" }, [payNode, el("span", { class: "meta", text: metaBits.join(" · ") })]),
      job.summary ? el("p", { class: "summary", text: job.summary }) : null,
      tags.length ? el("div", { class: "tags" }, tags) : null,
      actions,
      buildDetails(job)
    ]);
    card.className = classes.join(" ");
    return card;
  }

  function getFilteredJobs() {
    var q = state.query.trim();
    var list = state.jobs.filter(function (j) { return matchesFilter(j, state.filter) && matchesQuery(j, q); });
    return sortJobs(list, state.sort);
  }

  function renderList() {
    var listEl = $("list");
    var emptyEl = $("empty");
    var jobs = getFilteredJobs();
    listEl.textContent = "";
    jobs.forEach(function (j) { listEl.appendChild(renderCard(j)); });
    emptyEl.hidden = jobs.length !== 0;
    var label = jobs.length + " lead" + (jobs.length === 1 ? "" : "s");
    if (state.filter === "archived") label += " · archived";
    $("result-count").textContent = label;
  }

  function renderStats() {
    var active = state.jobs.filter(function (j) { return j.active; });
    var newCt = active.filter(isNew).length;
    var topCt = active.filter(function (j) { return isStrongFit(j); }).length;
    var savedCt = state.jobs.filter(function (j) { return statusOf(j) === "saved"; }).length;
    var appliedCt = state.jobs.filter(function (j) { return statusOf(j) === "applied"; }).length;
    $("stat-new").textContent = newCt;
    $("stat-top").textContent = topCt;
    $("stat-saved").textContent = savedCt;
    $("stat-applied").textContent = appliedCt;
  }

  function renderHeader() {
    var m = state.meta || {};
    $("updated").textContent = state.loadError
      ? "Couldn't load data — pull to reload"
      : (m.active_count || 0) + " active leads · updated " + updatedLabel(m.generated_at);
    var metaLine = [];
    if (m.generated_at) metaLine.push("Last data refresh: " + new Date(m.generated_at).toLocaleString());
    if (m.active_count != null) metaLine.push(m.active_count + " active leads (" + (m.new_count || 0) + " new in latest run)");
    $("meta-line").textContent = metaLine.join(" · ");
  }

  function setFilter(filter) {
    state.filter = filter;
    var chips = document.querySelectorAll("#chips .chip");
    Array.prototype.forEach.call(chips, function (c) {
      c.classList.toggle("active", c.dataset.filter === filter);
    });
    renderList();
    var chipsEl = $("chips");
    var active = chipsEl.querySelector(".chip.active");
    if (active && chipsEl.scrollTo) {
      var left = active.offsetLeft - chipsEl.clientWidth / 2 + active.clientWidth / 2;
      try { chipsEl.scrollTo({ left: Math.max(0, left), behavior: "smooth" }); } catch (e) { /* older browsers */ }
    }
  }

  function setStatus(id, status) {
    var cur = state.statuses[id];
    if (cur && cur.status === status) {
      delete state.statuses[id];
    } else {
      state.statuses[id] = { status: status, at: new Date().toISOString() };
    }
    writeJSON(LS_STATUS, state.statuses);
    renderStats();
    renderList();
  }

  function loadData() {
    return fetch(DATA_URL + "?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (data) {
        state.jobs = Array.isArray(data.jobs) ? data.jobs : [];
        state.meta = data.meta || {};
        state.loadedAt = new Date();
        state.loadError = null;
        // "New since last visit" threshold: previous visit, or last 72h on first visit.
        var prev = readRaw(LS_LAST_VISIT);
        var prevMs = prev ? Date.parse(prev) : 0;
        state.newThreshold = prevMs && !isNaN(prevMs) ? prevMs : Date.now() - 72 * 3600 * 1000;
        renderHeader();
        renderStats();
        renderList();
        // Remember this visit for next time (after computing the threshold).
        writeRaw(LS_LAST_VISIT, new Date().toISOString());
      })
      .catch(function (err) {
        state.loadError = String(err);
        $("updated").textContent = "Couldn't load leads — check connection";
        if (!state.jobs.length) {
          $("list").textContent = "";
          $("empty").hidden = false;
          $("empty").querySelector("p:nth-child(2)") && ($("empty").querySelector("p:nth-child(2)").textContent = "Couldn't load lead data.");
        }
      });
  }

  function bind() {
    state.statuses = readJSON(LS_STATUS, {}) || {};
    state.sort = readRaw(LS_SORT) || "match";
    $("sort").value = state.sort;

    $("refresh").addEventListener("click", function (ev) {
      ev.preventDefault();
      $("updated").textContent = "Refreshing…";
      loadData();
    });

    $("search").addEventListener("input", function (ev) {
      state.query = ev.target.value || "";
      $("search-clear").hidden = !state.query;
      renderList();
    });
    $("search-clear").addEventListener("click", function () {
      $("search").value = "";
      state.query = "";
      $("search-clear").hidden = true;
      renderList();
      $("search").focus();
    });

    $("sort").addEventListener("change", function (ev) {
      state.sort = ev.target.value;
      writeRaw(LS_SORT, state.sort);
      renderList();
    });

    $("chips").addEventListener("click", function (ev) {
      var chip = ev.target.closest(".chip");
      if (chip) setFilter(chip.dataset.filter);
    });

    document.querySelector(".stats").addEventListener("click", function (ev) {
      var btn = ev.target.closest(".stat");
      if (btn && btn.dataset.jump) setFilter(btn.dataset.jump);
    });

    $("list").addEventListener("click", function (ev) {
      var btn = ev.target.closest(".sbtn");
      if (!btn) return;
      setStatus(btn.dataset.id, btn.dataset.status);
    });

    // Re-check for a fresh scrape when returning to a backgrounded tab.
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible" && state.loadedAt && Date.now() - state.loadedAt.getTime() > 10 * 60 * 1000) {
        loadData();
      }
    });
  }

  bind();
  loadData();
})();
