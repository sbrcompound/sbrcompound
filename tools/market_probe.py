"""One-off pull of public series that may explain individual scrap streams.
Writes probe_out.json (uploaded as a workflow artifact). Never prints keys.
Run in CI: python -m tools.market_probe"""
import json, os, time, urllib.parse, urllib.request, urllib.error

FRED_KEY = os.environ.get("FRED_API_KEY", "")
OUT = {"fred": {}, "comtrade": {}, "errors": []}

def get(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": "sbrcompound-probe/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())

# Producer prices: ferrous scrap (steel friction, bead wire), rubber products, tires, carbon black
FRED = {"WPU1012": "PPI iron and steel scrap", "WPU101211": "PPI No. 1 heavy melting steel scrap",
        "WPU0711": "PPI tires, tubes, tread", "WPU0712": "PPI other rubber products",
        "WPU07110223": "PPI truck and bus tires", "WPU0613": "PPI carbon black (if available)",
        "PCU326211326211": "PPI tire manufacturing", "IPG3262S": "Industrial production, rubber products"}
for sid, name in FRED.items():
    try:
        q = urllib.parse.urlencode({"series_id": sid, "api_key": FRED_KEY, "file_type": "json", "observation_start": "2022-01-01"})
        d = get("https://api.stlouisfed.org/fred/series/observations?" + q)
        OUT["fred"][sid] = {"name": name, "obs": {o["date"][:7]: float(o["value"]) for o in d["observations"] if o["value"] != "."}}
        print(sid, len(OUT["fred"][sid]["obs"]))
    except Exception as e:
        OUT["errors"].append(f"FRED {sid}: {type(e).__name__} {str(e)[:100]}"); print("FRED fail", sid, e.__class__.__name__)

# UN Comtrade public preview: monthly imports of rubber waste (4004) and compound (4005)
REPORTERS = {"764": "Thailand", "699": "India", "792": "Turkey", "156": "China", "704": "Vietnam",
             "458": "Malaysia", "360": "Indonesia", "586": "Pakistan", "484": "Mexico", "410": "Korea"}
for code, name in REPORTERS.items():
    for year in (2023, 2024, 2025, 2026):
        periods = ",".join(f"{year}{m:02d}" for m in range(1, 13))
        q = urllib.parse.urlencode({"reporterCode": code, "period": periods, "cmdCode": "4004,4005", "flowCode": "M",
                                    "partnerCode": "0,842", "includeDesc": "false"}, safe=",")
        try:
            d = get("https://comtradeapi.un.org/public/v1/preview/C/M/HS?" + q)
            rows = d.get("data") or []
            for r in rows:
                k = f"{name}|{r['cmdCode']}|{'US' if str(r['partnerCode']) == '842' else 'World'}"
                OUT["comtrade"].setdefault(k, {})[str(r["period"])] = {"kg": r.get("netWgt"), "usd": r.get("primaryValue") or r.get("cifvalue")}
            print(name, year, len(rows), d.get("error") or "")
        except urllib.error.HTTPError as e:
            OUT["errors"].append(f"Comtrade {name} {year}: HTTP {e.code}"); print(name, year, "HTTP", e.code)
        except Exception as e:
            OUT["errors"].append(f"Comtrade {name} {year}: {type(e).__name__}"); print(name, year, type(e).__name__)
        time.sleep(1.5)

json.dump(OUT, open("probe_out.json", "w"))
print("errors:", len(OUT["errors"]))
