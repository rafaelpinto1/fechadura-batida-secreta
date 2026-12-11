"""Triagem do mapa sistematico (17/11/2026). Entrada: os 3 JSON do Semantic Scholar. Saida: triagem_final.json e a tabela no LEIAME.
Etapa 1 (automatica): titulo com termo de entrada (knock, tap, rhythm, vibrat, touch, finger, hand, piezo, accelerometer)
                      E termo de seguranca (auth, unlock, password, identif, verif, access, lock, keyless, biometr, login, secur).
Etapa 2 (manual, titulo + resumo quando a base tem): inclui autenticacao/identificacao de pessoa por batida, toque, ritmo ou vibracao
  mecanica, e biometria/vibracao em microcontrolador. Exclui: 'port knocking' (rede), digitacao (keystroke), ritmos fisiologicos
  (ECG, circadiano, respiracao), voz, e trabalhos fora de computacao. Os indices abaixo sao os da lista ordenada por citacoes."""
import json, re
U, src = {}, {}
for f in ("M1_batida_porta_iot", "M2_mcu_biometria", "M3_ritmo_batida"):
    for p in json.load(open(f + ".json", encoding="utf-8"))["trabalhos"]:
        k = p.get("paperId") or p["title"]; U.setdefault(k, p); src.setdefault(k, set()).add(f[:2])
A = re.compile(r"knock|tap\b|tapping|taps\b|rhythm|vibrat|touch|finger|hand|piezo|acceleromet", re.I)
B = re.compile(r"auth|unlock|password|identif|verif|access|lock|keyless|biometr|login|secur", re.I)
etapa1 = sorted([(k, p) for k, p in U.items() if A.search(p["title"] or "") and B.search(p["title"] or "")], key=lambda x: -(x[1].get("citationCount") or 0))
GRUPOS = {
 "A_acesso_fisico_por_batida_ou_ritmo": [26, 43, 59, 68, 71, 78, 85, 86, 95, 124],
 "B_vibracao_como_biometria": [2, 4, 9, 16, 19, 23, 28, 46, 54, 76, 77, 90, 92, 93],
 "C_autenticacao_por_ritmo": [3, 6, 11, 12, 27, 30, 31, 33, 44, 45, 47, 49, 67, 69, 70, 75, 94, 97, 99, 109, 120, 121, 129, 135],
 "D_ataques": [36],
 "E_biometria_ou_vibracao_em_microcontrolador": [87, 91],
}
EXTRA_M2 = {"E_biometria_ou_vibracao_em_microcontrolador": ["A NAS-Based TinyML for Secure Authentication Detection on SAGVN-Enabled Consumer Edge Devices"]}
LIDOS = {"VibWrite", "Your song your way", "HandKey", "Data-Augmentation-Enabled Continuous", "Enabling Finger-Touch-Based", "Knock, Knock. Who",
         "Bad Sounds Good Sounds", "mmRhythm", "Patternized Secret Knock", "Integration of Voice Recognition and Knock Code", "Unlock A Device with Pressure"}
CONTROLES = json.load(open("M1_batida_porta_iot.json", encoding="utf-8"))["controles"].keys()
out = {"etapa1": len(etapa1), "uniao": len(U), "grupos": {}}
inc = 0
for g, idx in GRUPOS.items():
    L = []
    for i in idx:
        p = etapa1[i][1]
        L.append({"titulo": p["title"], "ano": p["year"], "veiculo": p.get("venue"), "doi": (p.get("externalIds") or {}).get("DOI"),
                  "citacoes": p.get("citationCount"), "lido": any(s.lower() in p["title"].lower() for s in LIDOS), "mapas": sorted(src[etapa1[i][0]])})
    for t in EXTRA_M2.get(g, []):
        p = next(q for q in U.values() if q["title"] == t)
        L.append({"titulo": p["title"], "ano": p["year"], "veiculo": p.get("venue"), "doi": (p.get("externalIds") or {}).get("DOI"),
                  "citacoes": p.get("citationCount"), "lido": False, "mapas": ["M2"]})
    out["grupos"][g] = L; inc += len(L)
out["incluidos"] = inc
out["lidos_entre_incluidos"] = sum(x["lido"] for L in out["grupos"].values() for x in L)
json.dump(out, open("triagem_final.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("uniao", len(U), "| etapa 1", len(etapa1), "| incluidos", inc, "| lidos", out["lidos_entre_incluidos"])
for g, L in out["grupos"].items(): print(g, len(L), "lidos:", sum(x["lido"] for x in L))
