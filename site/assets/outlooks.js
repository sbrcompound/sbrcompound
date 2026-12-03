(function () {
  "use strict";
  const { h, month } = SBR;
  const box = document.getElementById("outlooks");
  SBR.json("/data/outlooks.json").then(d => {
    box.textContent = "";
    let year = null;
    d.items.forEach(o => {
      const y = o.month.slice(0, 4);
      if (y !== year) { year = y; box.appendChild(h("h2", { class: "outlook-year" }, y)); }
      const art = h("article", { class: "outlook-item", id: o.month });
      art.appendChild(h("h3", {}, month(o.month) + ": " + o.title));
      art.appendChild(h("p", {}, o.text));
      art.appendChild(h("p", { class: "small muted" },
        "Prices through " + month(o.data_through.prices) + ", trade through " + month(o.data_through.trade) + "." +
        (o.retroactive ? " Written December 2026 from data available at the time." : "")));
      box.appendChild(art);
    });
  }).catch(() => { box.innerHTML = "<p>The outlooks couldn't be loaded. Refresh to try again.</p>"; });
})();
