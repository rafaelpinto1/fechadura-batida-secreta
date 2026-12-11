"""Mapa sistematico em base aberta: Semantic Scholar (API de busca em lote, titulo + resumo).
Uso: python s2_map.py NOME "CADEIA" [anos]. Salva NOME.json (cadeia, data, total, controles e trabalhos)."""
import json, sys, time, urllib.request, urllib.parse, urllib.error
UA = {"User-Agent": "academic-literature-map/1.0"}
CONTROLES = {"HandKey": "10.1109/tmc.2022.3216868", "Fingerbeat": "10.1109/tmc.2024.3368331", "TapSongs": "10.1145/1622176.1622194",
             "RhyAuth": "10.1109/infocom.2015.7218660", "Yang2022": "10.1109/tmc.2021.3057083", "VibWrite": "10.1145/3133956.3133964",
             "HandPass": "10.1109/jiot.2023.3264274", "mmRhythm": "10.1109/milcom64451.2025.11310664",
             "HarshaVardhini": "10.51583/ijltemas.2025.140500077", "Barsha": "10.1109/wiecon-ece48653.2019.9019945",
             "TapMeIn": "10.1016/j.cose.2018.07.001", "BadSounds": "10.1007/978-3-319-26823-1_7"}
F = "title,year,venue,externalIds,citationCount,abstract,publicationTypes,openAccessPdf,authors"
def get(url):
    for t in range(6):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120))
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(5 * (t + 1)); continue
            raise
    raise SystemExit("muitas tentativas")
def run(nome, q, anos="2015-2026"):
    base = "https://api.semanticscholar.org/graph/v1/paper/search/bulk?query=" + urllib.parse.quote(q) + (f"&year={anos}" if anos else "") + "&fields=" + F
    out, token, total = [], None, None
    while True:
        d = get(base + (f"&token={token}" if token else ""))
        total = d.get("total"); out += d.get("data", []); token = d.get("token")
        if not token: break
        time.sleep(1.1)
    dois = {((p.get("externalIds") or {}).get("DOI") or "").lower() for p in out}
    ctrl = {k: (v in dois) for k, v in CONTROLES.items()}
    json.dump({"base": "Semantic Scholar (graph/v1/paper/search/bulk, titulo+resumo)", "cadeia": q, "anos": anos,
               "data": time.strftime("%Y-%m-%d"), "total": total, "controles": ctrl, "trabalhos": out},
              open(nome + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{nome}: total={total} | controles {sum(ctrl.values())}/{len(ctrl)} | faltam {[k for k,v in ctrl.items() if not v]}")
if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "2015-2026")
