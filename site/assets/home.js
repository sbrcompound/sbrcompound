(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const { h, num, month, day, change, wt, pr, wu } = SBR;

  function pending(li, text) {
    const v = li.querySelector(".val");
    v.innerHTML = "";
    v.appendChild(h("span", { class: "pending" }, text || "Data pending"));
  }

  function value(li, n, unit) {
    const v = li.querySelector(".val");
    v.textContent = n;
    if (unit) v.appendChild(h("small", {}, unit));
  }

  function context(li, text, pct, suffix) {
    const p = li.querySelector(".ctx");
    p.textContent = text + " ";
    const s = h("span");
    change(s, pct, suffix);
    p.appendChild(s);
  }

  // Reads market-recycle's stream indexes and shows the first one (green tires and fabric friction).
  function renderIndex(rec) {
    const ix = rec && rec.indexes && rec.indexes[0];
    const v = $("index-value"), meta = $("index-meta");
    meta.textContent = "";
    const link = h("a", { href: "https://market-recycle.com/" }, "Published by market-recycle.com");
    if (!ix || !ix.latest) {
      $("index-name").textContent = "Uncured Rubber Scrap Indexes";
      v.className = "index-value pending";
      v.textContent = "First value publishes when the methodology takes effect.";
      meta.appendChild(link);
      return;
    }
    $("index-name").textContent = ix.name + (rec.status === "provisional" ? " (provisional)" : "");
    v.className = "index-value";
    v.textContent = ix.latest.value.toFixed(1);
    meta.appendChild(document.createTextNode(month(ix.latest.month) + " · "));
    const c = h("span", { class: ix.latest.change_pct >= 0 ? "up" : "down" },
      ix.latest.change_pct === null ? "first value" :
      (ix.latest.change_pct >= 0 ? "▲ " : "▼ ") + Math.abs(ix.latest.change_pct).toFixed(1) + "% on the month");
    meta.append(c, h("br"));
    if (ix.latest_quarter) meta.append(document.createTextNode("Q" + ix.latest_quarter[0].split("-Q")[1] + " " + ix.latest_quarter[0].split("-")[0] + " settlement value: " + ix.latest_quarter[1].toFixed(1)), h("br"));
    meta.append(document.createTextNode("Indicative reference, not a quote or offer."), h("br"));
    meta.appendChild(link);
  }

  function renderOutlook(o) {
    const p = $("outlook-text");
    p.textContent = "";
    if (o && o.status === "published" && o.text) {
      p.className = "outlook-text";
      if (o.title) p.appendChild(h("strong", { class: "outlook-title" }, o.title + ". "));
      p.appendChild(document.createTextNode(o.text));
      const more = h("span", { class: "asof" }, " Outlook for " + month(o.month) + ". ");
      more.appendChild(h("a", { href: "/outlooks.html" }, "All outlooks"));
      p.appendChild(more);
    } else {
      p.className = "outlook-text pending";
      p.textContent = "A written outlook publishes each month alongside the index.";
    }
  }

  function renderFactors(d) {
    const f = d.factors || {};
    const li = k => document.querySelector(`[data-f="${k}"]`);

    [["uncured", "scrap-uncured"], ["cured", "scrap-cured"]].forEach(([k, id]) => {
      const g = f.scrap && f.scrap[k];
      if (!g) return pending(li(id));
      value(li(id), "$" + num(pr(g.value), 3), "/" + wu);
      const m = lb => (wt(lb) / 1e6).toFixed(1);
      const label = wu === "kg" ? " million kg" : " million lbs";
      let text = "Three months to " + month(g.month) + ", " + m(g.qty_3m_lb) + label;
      if (g.qty_3m_lb_4004 !== undefined) text += " (" + m(g.qty_3m_lb_4004) + " million under the scrap code, " + m(g.qty_3m_lb - g.qty_3m_lb_4004) + " million under compound codes)";
      context(li(id), text + ".", g.change_yoy_pct, "vs a year earlier");
    });

    if (f.virgin) {
      value(li("virgin"), "$" + num(pr(f.virgin.value)), "/" + wu);
      context(li("virgin"), "TSR20, " + month(f.virgin.month) + ".", f.virgin.change_pct, "on the month");
    } else pending(li("virgin"));

    const rows = li("currencies").querySelector(".fx-rows");
    rows.innerHTML = "";
    const fx = Object.entries(d.fx || {}).filter(([, v]) => v.latest);
    if (fx.length) {
      const avg = fx.reduce((s, [, v]) => s + (v.strength_30d_pct || 0), 0) / fx.length;
      value(li("currencies"), avg >= 0 ? "Stronger" : "Weaker");
      fx.forEach(([code, v]) => {
        const row = h("div");
        row.append(h("dt", {}, v.country), change(h("dd"), v.strength_30d_pct));
        rows.appendChild(row);
      });
      rows.appendChild(Object.assign(h("p", { class: "ctx small" }, "Average move against the dollar over 30 days. Up means the currency buys more dollars, which makes U.S. scrap cheaper for buyers there."), { style: "grid-column:1/-1;margin:4px 0 0" }));
    } else pending(li("currencies"));

    if (f.energy) {
      value(li("energy"), "$" + num(f.energy.value), "/bbl");
      context(li("energy"), "Brent crude, " + day(f.energy.date) + ".", f.energy.change_30d_pct, "over 30 days");
      if (f.energy.diesel) {
        const p = li("energy").querySelector(".ctx");
        if (p) {
          const line = h("span", { class: "ctx-line" });
          line.append("Diesel (U.S. average), which affects freight cost, " + day(f.energy.diesel.date) + ": ",
            h("strong", {}, "$" + f.energy.diesel.value.toFixed(3) + "/gal"), " ");
          const s = h("span");
          change(s, f.energy.diesel.change_30d_pct, "over 30 days");
          line.appendChild(s);
          p.appendChild(line);
        }
      }
    } else pending(li("energy"));

    if (f.policy) {
      value(li("policy"), String(f.policy.count_30d), f.policy.count_30d === 1 ? "headline" : "headlines");
      const p = li("policy").querySelector(".ctx");
      p.textContent = "";
      if (f.policy.latest.length) {
        p.append("Latest: ");
        const a = h("a", { href: f.policy.latest[0].url, rel: "noopener", target: "_blank" }, f.policy.latest[0].title);
        p.append(a, " (" + f.policy.latest[0].source + ")");
      } else p.textContent = "No tariff or trade headlines in industry news in the last 30 days.";
    } else pending(li("policy"));

    const dates = [f.energy && day(f.energy.date), f.virgin && "rubber " + month(f.virgin.month), d.trade && d.trade.asof_month && "trade " + month(d.trade.asof_month)].filter(Boolean);
    $("asof").textContent = dates.length ? "Latest data: " + dates.join(" · ") : "Data is being collected. Figures appear here as each public source reports.";
  }

  SBR.json("/data/dashboard.json").then(renderFactors).catch(() => {
    $("asof").textContent = "The market data couldn't be loaded. Check your connection and refresh.";
    document.querySelectorAll(".factor").forEach(li => pending(li, "Unavailable"));
  });
  SBR.json("/data/outlook.json").then(renderOutlook).catch(() => renderOutlook(null));
  SBR.json(SBR.config.indexUrl).then(renderIndex).catch(() => {
    $("index-value").className = "index-value pending";
    $("index-value").textContent = "The index couldn't be loaded right now.";
    $("index-meta").textContent = "";
    $("index-meta").appendChild(h("a", { href: "https://market-recycle.com/" }, "See market-recycle.com"));
  });
})();
