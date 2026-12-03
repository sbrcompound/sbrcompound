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

# UN Comtrade public preview allows one period per call: walk month by month, gently
REPORTERS = {"764": "Thailand", "699": "India", "792": "Turkey", "156": "China", "704": "Vietnam",
             "458": "Malaysia", "360": "Indonesia", "484": "Mexico"}
FROM = os.environ.get("COMTRADE_FROM", "202301")
months = [f"{y}{m:02d}" for y in (2023, 2024, 2025, 2026) for m in range(1, 13) if FROM <= f"{y}{m:02d}" <= "202609"]
if os.environ.get("SKIP_COMTRADE"):
    months = []
for per in months:
    for code, name in REPORTERS.items():
        params = {"reporterCode": code, "period": per, "cmdCode": "4004,4005", "flowCode": "M", "partnerCode": "0,842"}
        url = "https://comtradeapi.un.org/public/v1/preview/C/M/HS?" + urllib.parse.urlencode(params, safe=",")
        for attempt in range(4):
            try:
                rows = get(url).get("data") or []
                slim = [[r["cmdCode"], r["partnerCode"], r.get("netWgt"), r.get("primaryValue")] for r in rows
                        if r.get("customsCode") in (None, "C00") and r.get("motCode") in (None, 0) and r.get("partner2Code") in (None, 0)]
                print("CT", name, per, json.dumps(slim)); break
            except urllib.error.HTTPError as e:
                if e.code == 429: time.sleep(10 * (attempt + 1)); continue
                print("CT", name, per, "HTTP", e.code); break
            except Exception as e:
                print("CT", name, per, type(e).__name__); time.sleep(5)
        time.sleep(2.5)

json.dump(OUT, open("probe_out.json", "w"))
print("FREDJSON " + json.dumps({k: v["obs"] for k, v in OUT["fred"].items()}))
print("errors:", len(OUT["errors"]))
