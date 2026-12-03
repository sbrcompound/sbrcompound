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

# UN Comtrade public preview: try a few request shapes and report the error text
def tryq(params):
    url = "https://comtradeapi.un.org/public/v1/preview/C/M/HS?" + urllib.parse.urlencode(params, safe=",")
    try:
        d = get(url); return len(d.get("data") or []), d
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}: {e.read()[:200]!r}", None
for params in ({"reporterCode": "764", "period": "202401", "cmdCode": "4004", "flowCode": "M"},
               {"reporterCode": "764", "period": "202401,202402,202403", "cmdCode": "4004", "flowCode": "M", "partnerCode": "842"},
               {"reporterCode": "764", "period": "202401", "cmdCode": "4004,4005", "flowCode": "M", "partnerCode": "0,842"}):
    n, d = tryq(params); print("COMTRADE", params, "->", n)
    if d and d.get("data"): print("COMTRADE_ROW", json.dumps(d["data"][0])[:600])
    time.sleep(8)

json.dump(OUT, open("probe_out.json", "w"))
print("FREDJSON " + json.dumps({k: v["obs"] for k, v in OUT["fred"].items()}))
print("errors:", len(OUT["errors"]))
