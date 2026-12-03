"""Turn data/raw/* into the small JSON files the website reads (site/data/).

Run: python -m pipelines.build
Only published, public numbers go into site/data. Missing inputs become nulls,
and the site shows "Data pending" for them rather than inventing a value.
"""
import datetime as _dt
import os
import re
import statistics

from marketdata import months as M
from marketdata import census, store

from .run import RAW, ROOT, load_config, raw

SITE_DATA = os.path.join(ROOT, "site", "data")
UNIT_NAMES = {"LB": "lb", "NO": "tire", "T": "metric ton", "X": None}
# The site shows everything in pounds. Census and the World Bank report kilograms, so weights
# are converted here, once, and every per-unit price downstream comes out in $/lb.
LB_PER_KG = 2.20462262


def pct(a, b):
    return None if a is None or not b else round((a / b - 1) * 100, 2)


def monthly_block(series, keep=36):
    ms = sorted(series)
    if not ms:
        return None
    last = ms[-1]
    prev = series.get(M.add(last, -1))
    return {
        "latest": {"month": last, "value": series[last]},
        "change_pct": pct(series[last], prev),
        "series": [[m, round(series[m], 4)] for m in ms[-keep:]],
    }


def daily_block(series, keep=365):
    ds = sorted(series)
    if not ds:
        return None
    last = ds[-1]
    target = (_dt.date.fromisoformat(last) - _dt.timedelta(days=30)).isoformat()
    earlier = [d for d in ds if d <= target]
    base = series[earlier[-1]] if earlier else None
    return {
        "latest": {"date": last, "value": series[last]},
        "change_30d_pct": pct(series[last], base),
        "series": [[d, round(series[d], 4)] for d in ds[-keep:]],
    }


def combine(line):
    """Sum several Census codes into one line, month by month (only months every code reports)."""
    parts = [store.load(raw(os.path.join("trade", f"{census.file_key(c)}_{line['flow']}.json"))) for c in line["codes"]]
    if not all(parts):
        return None, None
    unit = parts[0].get("unit")
    common = set(parts[0]["months"])
    for p in parts[1:]:
        common &= set(p["months"])
    out = {}
    for m in common:
        rec = {"value": 0.0, "qty": 0.0, "countries": {}}
        for p in parts:
            src = p["months"][m]
            rec["value"] += src["value"]
            rec["qty"] += src["qty"]
            for code, c in src.get("countries", {}).items():
                tgt = rec["countries"].setdefault(code, {"name": c["name"], "value": 0.0, "qty": 0.0})
                tgt["value"] += c["value"]
                tgt["qty"] += c["qty"]
        out[m] = rec
    if unit == "KG":
        for rec in out.values():
            rec["qty"] *= LB_PER_KG
            for c in rec["countries"].values():
                c["qty"] *= LB_PER_KG
        unit = "LB"
    return out, unit


def grade_split(data, ms, bands):
    """Estimate cured vs uncured within one lumped code from the price each destination paid.

    Census reports value and weight per country per month; scrap bought at a high price per lb
    is almost always uncured compound, low-price scrap is cured crumb and buffings. Country-months
    above the misreport ceiling are left out (usually other goods filed under the code)."""
    cut_lo, cut_hi, ceiling = bands["cured_below"], bands["uncured_above"], bands["exclude_above"]
    out = []
    for m in ms:
        rec = {"month": m}
        for k in ("cured", "mixed", "uncured"):
            rec[k] = {"qty": 0.0, "value": 0.0}
        for c in data[m]["countries"].values():
            if c["qty"] <= 0:
                continue
            u = c["value"] / c["qty"]
            if u >= ceiling:
                continue
            k = "cured" if u < cut_lo else "uncured" if u >= cut_hi else "mixed"
            rec[k]["qty"] += c["qty"]
            rec[k]["value"] += c["value"]
        for k in ("cured", "mixed", "uncured"):
            q = rec[k]["qty"]
            rec[k]["unit_value"] = round(rec[k]["value"] / q, 4) if q else None
        out.append(rec)
    return {"bands": bands, "months": out}


def trade_line(line):
    data, unit = combine(line)
    if not data:
        return None, None
    ms = sorted(data)
    last = ms[-1]
    # Census gives no quantity at the 6-digit level (tires): track dollar value instead.
    key = "qty" if any(data[m]["qty"] > 0 for m in ms) else "value"
    prior = [data[m][key] for m in M.span(M.add(last, -12), M.add(last, -1)) if m in data]
    avg12 = statistics.fmean(prior) if len(prior) >= 6 else None
    uv_unit = UNIT_NAMES.get(unit, (unit or "").lower() or None)

    def uv(rec):
        return round(rec["value"] / rec["qty"], 4) if rec["qty"] > 0 and uv_unit else None

    summary = {
        "id": line["id"], "label": line["label"], "hts": line["hts"], "flow": line["flow"],
        "unit": uv_unit, "latest_month": last, "qty": data[last]["qty"], "value": data[last]["value"],
        "measure": key, "qty_vs_12m_pct": pct(data[last][key], avg12), "unit_value": uv(data[last]),
        "spark": [[m, data[m][key]] for m in ms[-24:]],
    }
    total = data[last]["value"] or 1
    total_qty = data[last]["qty"] or 0
    detail = {
        **{k: summary[k] for k in ("id", "label", "hts", "flow", "unit", "latest_month")},
        "months": [{"month": m, "qty": data[m]["qty"], "value": data[m]["value"], "unit_value": uv(data[m])} for m in ms],
        "countries": sorted(
            [{"name": c["name"], "value": c["value"], "qty": c["qty"], "share_pct": round(c["value"] / total * 100, 1),
              "qty_share_pct": round(c["qty"] / total_qty * 100, 1) if total_qty > 0 and c["qty"] > 0 else None}
             for c in data[last]["countries"].values()],
            key=lambda c: -c["value"])[:10],
    }
    if line.get("grade_bands"):
        detail["grades"] = grade_split(data, ms, line["grade_bands"])
    if line.get("ports"):
        ports = store.load(raw(os.path.join("trade", f"ports_{line['ports']}_{line['flow']}.json")))
        pm = (ports or {}).get("months", {})
        if pm:
            recent = sorted(pm)[-3:]
            tot = {}
            for m in recent:
                for name, v in pm[m].items():
                    tot[name] = tot.get(name, 0.0) + v
            all_v = sum(tot.values()) or 1
            detail["ports"] = {
                "months": [recent[0], recent[-1]],
                "rows": [{"name": re.sub(r", ([A-Za-z]{2})$", lambda m: ", " + m.group(1).upper(), n), "value": v, "share_pct": round(v / all_v * 100, 1)}
                         for n, v in sorted(tot.items(), key=lambda kv: -kv[1])[:10]],
            }
    return summary, detail


def scrap_factor(cfg):
    """Cured and uncured scrap export value per lb, three-month averages.

    Within 4004, cured and uncured are split by the price each destination paid (see
    grade_split); the middle band is left out. Uncured scrap is also often filed under the
    compound codes (4005/4006), where Census can't tell it from new compound, so country-months
    of those codes priced like scrap are added to uncured."""
    line = cfg["trade_groups"][0]["lines"][0]
    data, unit = combine(line)
    if not data or unit != "LB" or not line.get("grade_bands"):
        return None
    ms = sorted(data)
    grades = {r["month"]: r for r in grade_split(data, ms, line["grade_bands"])["months"]}
    for r in grades.values():
        r["uncured_4004"] = dict(r["uncured"])

    extra = line.get("uncured_in_compound")
    if extra:
        by_id = {l["id"]: l for g in cfg["trade_groups"] for l in g["lines"]}
        lo, hi = extra["above"], extra["below"]
        for lid in extra["lines"]:
            cdata, cunit = combine(by_id[lid])
            if not cdata or cunit != "LB":
                continue
            for m, rec in cdata.items():
                if m not in grades:
                    continue
                for c in rec["countries"].values():
                    if c["qty"] > 0 and lo <= c["value"] / c["qty"] < hi:
                        grades[m]["uncured"]["qty"] += c["qty"]
                        grades[m]["uncured"]["value"] += c["value"]
    last = ms[-1]

    def sum3(kind, end):
        win = M.span(M.add(end, -2), end)
        if not all(m in grades for m in win):
            return None, None
        q = sum(grades[m][kind]["qty"] for m in win)
        v = sum(grades[m][kind]["value"] for m in win)
        return (v / q if q else None), q

    out = {"month": last}
    for kind in ("cured", "uncured"):
        now, q = sum3(kind, last)
        year_ago, _ = sum3(kind, M.add(last, -12))
        out[kind] = None if now is None else {
            "value": round(now, 4), "unit": "$/lb", "month": last,
            "qty_3m_lb": round(q), "change_yoy_pct": pct(now, year_ago)}
    if out["uncured"]:
        _, q4004 = sum3("uncured_4004", last)
        out["uncured"]["qty_3m_lb_4004"] = round(q4004 or 0)
    return out


def build():
    cfg = load_config()
    wb = store.load(raw("worldbank.json"), {})
    oil = store.load(raw("oil.json"), {})
    status = store.load(raw("status.json"), {})

    rubber = {k: monthly_block({m: v / LB_PER_KG for m, v in wb.get(k, {}).get("months", {}).items()})
              for k in ("tsr20", "rss3")}
    oil_out = {k: daily_block(oil.get(k, {})) for k in ("brent", "wti")}
    # Import value per lb, as a 3-month rolling average, used as a monthly price line where no
    # free published price exists (carbon black, E-SBR, S-SBR, polybutadiene).
    def import_uv(file_key):
        ms = (store.load(raw(os.path.join("trade", f"{file_key}_imports.json"))) or {}).get("months", {})
        out = {}
        for m in ms:
            win = [ms.get(M.add(m, -k)) for k in range(3)]
            if all(w and w.get("qty") for w in win):
                out[m] = sum(w["value"] for w in win) / (sum(w["qty"] for w in win) * LB_PER_KG)
        return out
    fillers_out = {"carbon_black": monthly_block(import_uv("2803000010"))}
    for k, fk in (("esbr", "4002190015"), ("ssbr", "4002190016"), ("br", "4002200000")):
        rubber[k] = monthly_block(import_uv(fk))
    diesel = store.load(raw("diesel.json"), {})
    diesel_out = {k: daily_block(diesel.get(k, {}), keep=160) for k in ("us", "lower_atlantic", "gulf_coast")}
    fx_out = {}
    for cur, meta in cfg["fx"].items():
        blk = daily_block(store.load(raw(f"fx_{cur}.json"), {}))
        if blk:
            # A currency that buys more dollars than 30 days ago has strengthened.
            ch = blk["change_30d_pct"]
            blk["strength_30d_pct"] = None if ch is None else round((1 / (1 + ch / 100) - 1) * 100, 2)
        fx_out[cur] = dict(blk or {}, country=meta["country"]) if blk else {"country": meta["country"]}

    groups, latest_months = [], []
    os.makedirs(os.path.join(SITE_DATA, "trade"), exist_ok=True)
    for g in cfg["trade_groups"]:
        rows = []
        for line in g["lines"]:
            summary, detail = trade_line(line)
            if summary:
                rows.append(summary)
                latest_months.append(summary["latest_month"])
                store.save(os.path.join(SITE_DATA, "trade", f"{line['id']}.json"), detail)
            else:
                rows.append({k: line[k] for k in ("id", "label", "hts", "flow")})
        groups.append({"name": g["name"], "note": g.get("note"), "lines": rows})

    items = store.load(raw("news.json"), [])
    cutoff = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=30)).isoformat()[:19]
    policy = [i for i in items if i["category"] == "Trade policy" and (i.get("published") or "") >= cutoff]

    dashboard = {
        "generated": store.now_iso(),
        "jobs": {k: {"ok": v.get("ok"), "at": v.get("at") if v.get("ok") else v.get("last_ok")} for k, v in status.items()},
        "rubber": rubber,
        "oil": oil_out,
        "diesel": diesel_out,
        "fillers": fillers_out,
        "fx": fx_out,
        "trade": {"asof_month": max(latest_months) if latest_months else None, "groups": groups},
        "factors": {
            "scrap": scrap_factor(cfg),
            "virgin": rubber["tsr20"] and {"value": rubber["tsr20"]["latest"]["value"], "unit": "$/lb",
                                           "month": rubber["tsr20"]["latest"]["month"], "change_pct": rubber["tsr20"]["change_pct"]},
            "energy": oil_out["brent"] and {"value": oil_out["brent"]["latest"]["value"], "unit": "$/bbl",
                                             "date": oil_out["brent"]["latest"]["date"], "change_30d_pct": oil_out["brent"]["change_30d_pct"],
                                             "diesel": diesel_out["us"] and {"value": diesel_out["us"]["latest"]["value"], "date": diesel_out["us"]["latest"]["date"],
                                                                             "change_30d_pct": diesel_out["us"]["change_30d_pct"]}},
            "policy": {"count_30d": len(policy), "latest": policy[:2]} if items else None,
        },
    }
    store.save(os.path.join(SITE_DATA, "dashboard.json"), dashboard)
    store.save(os.path.join(SITE_DATA, "news.json"), {"generated": dashboard["generated"], "items": items[:150]})
    outlooks(SITE_DATA)
    return dashboard


def outlooks(site_data):
    """Monthly written outlooks live in data/outlooks/YYYY-MM.json (one file each, kept in the repo).
    The site gets the full archive and the latest one for the home page."""
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "outlooks")
    recs = []
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if f.endswith(".json"):
            recs.append(store.load(os.path.join(folder, f)))
    recs.sort(key=lambda r: r["month"], reverse=True)
    store.save(os.path.join(site_data, "outlooks.json"), {"items": recs})
    store.save(os.path.join(site_data, "outlook.json"),
               dict(recs[0], status="published") if recs else {"status": "pending"})


if __name__ == "__main__":
    build()
