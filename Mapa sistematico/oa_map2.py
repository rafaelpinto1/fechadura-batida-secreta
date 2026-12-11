"""Mapa sistematico em base aberta (OpenAlex), com cadeias divididas.
O OpenAlex limita buscas com mais de 5 operadores booleanos e reduz as palavras ao radical (knock cobre knocking); a cadeia completa e dividida em sub-buscas
(faceta A OU ... E um termo da faceta B), os resultados sao unidos por DOI/ID e a faceta C e aplicada
localmente no titulo + resumo. Tudo e salvo para reproduzir. Uso: python oa_map2.py"""
import json, re, time, urllib.request, urllib.parse
UA = {"User-Agent": "academic-literature-map/1.0"}
ANOS = "2015-2026"
CONTROLES = {"HandKey": "10.1109/tmc.2022.3216868", "Fingerbeat": "10.1109/tmc.2024.3368331", "TapSongs": "10.1145/1622176.1622194",
             "RhyAuth": "10.1109/infocom.2015.7218660", "Yang2022": "10.1109/tmc.2021.3057083", "VibWrite": "10.1145/3133956.3133964",
             "HandPass": "10.1109/jiot.2023.3264274", "mmRhythm": "10.1109/milcom64451.2025.11310664",
             "HarshaVardhini": "10.51583/ijltemas.2025.140500077", "Barsha": "10.1109/wiecon-ece48653.2019.9019945"}
MAPAS = {
  "M1_batida_autenticacao": {
     "A": '(knock OR tap OR rhythm OR vibration)',
     "B": ["authentication", "unlock", "keyless", '"access control"'],
     "C": r"\b(door|lock|locks|iot|internet of things|smart home|microcontroller|embedded|wearable|smartphone|smartwatch|mobile)\b"},
  "M2_mcu_biometria": {
     "A": '(TinyML OR "tiny machine learning" OR microcontroller)',
     "B": ["authentication", "biometric", '"user identification"', "verification"],
     "C": r"\b(vibration|vibrations|accelerometer|piezo\w*|tap|tapping|knock\w*|time series|time-series|gesture)\b"},
}
def abstract(inv):
    if not inv: return ""
    pos = {}
    for w, ps in inv.items():
        for p in ps: pos[p] = w
    return " ".join(pos[i] for i in sorted(pos))
def fetch(q):
    out, cursor, total = [], "*", None
    while cursor:
        url = ("https://api.openalex.org/works?filter=title_and_abstract.search:" + urllib.parse.quote(q) +
               ",publication_year:" + ANOS + "&per-page=50&cursor=" + urllib.parse.quote(cursor))
        for tent in range(5):
            try:
                r = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90)); break
            except Exception as e:
                time.sleep(5 * (tent + 1))
        else:
            raise SystemExit("falhou: " + q)
        total = r["meta"]["count"]
        for w in r["results"]:
            src = (w.get("primary_location") or {}).get("source") or {}
            out.append({"id": w["id"], "titulo": w.get("title") or "", "ano": w.get("publication_year"), "veiculo": src.get("display_name"),
                        "tipo": w.get("type"), "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower(),
                        "citacoes": w.get("cited_by_count"), "oa_url": (w.get("best_oa_location") or {}).get("pdf_url"),
                        "resumo": abstract(w.get("abstract_inverted_index"))})
        cursor = r["meta"].get("next_cursor") if r["results"] else None
        time.sleep(1.2)
    return total, out
rel = {"data": time.strftime("%Y-%m-%d"), "base": "OpenAlex (api.openalex.org), campo titulo+resumo", "anos": ANOS, "mapas": {}}
for nome, m in MAPAS.items():
    uniao, sub = {}, []
    for b in m["B"]:
        q = m["A"] + " AND " + b
        tot, res = fetch(q); sub.append({"cadeia": q, "resultados": tot})
        for w in res: uniao.setdefault(w["id"], w)
        print(nome, q, "->", tot, flush=True)
    C = re.compile(m["C"], re.I)
    final = [w for w in uniao.values() if C.search(w["titulo"] + " " + w["resumo"])]
    dois = {w["doi"] for w in final}; dois_u = {w["doi"] for w in uniao.values()}
    ctrl = {k: ("final" if v in dois else ("so_uniao" if v in dois_u else "ausente")) for k, v in CONTROLES.items()}
    rel["mapas"][nome] = {"faceta_A": m["A"], "faceta_B": m["B"], "faceta_C_local": m["C"], "sub_buscas": sub,
                          "uniao": len(uniao), "apos_faceta_C": len(final), "controles": ctrl}
    json.dump(final, open(nome + "_trabalhos.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(nome, "uniao", len(uniao), "-> com faceta C", len(final), "| controles:", ctrl, flush=True)
json.dump(rel, open("mapa_openalex_resumo.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
