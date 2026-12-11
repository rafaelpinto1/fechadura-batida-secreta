"""DETECCAO DA BATIDA EM GRAVACOES CONTINUAS REAIS (R) + eventos de ruido simulados sobrepostos (S).

Substitui o exp_noise.py no texto. O exp_noise montava o fundo juntando blocos ociosos de 300 ms em ordem aleatoria; a
oscilacao lenta da mesa muda de fase em cada emenda e vira um degrau, e 85% a 92% dos "disparos do fundo" caiam a ate 10 ms
de uma emenda (artefato). Aqui os detectores rodam nas 150 gravacoes continuas originais, sem emendas.

Referencia: o inicio de cada batida vem de realcont.py (regra de inicio com razao 4 e piso de 10% do pico tipico da propria
gravacao, casada com as 1.500 marcacoes dos autores; 14 batidas nao anotadas tambem contam como batidas).
Detectores avaliados nas sessoes 3 a 10 (as sessoes 1 e 2 sao o "cadastro" e so servem para fixar o piso de cada pessoa):
  N(k)  nivel : energia de 20 a 220 Hz > mediana + k * DAM da energia da gravacao; refratario de 150 ms (regra da versao anterior);
  B(r)  inicio na faixa BAIXA (20 a 220 Hz): energia dos proximos 8 ms > r vezes a media dos 100 ms anteriores e > piso;
  A(r)  inicio na faixa ALTA (225 a 375 Hz), a regra final do texto (a batida decai em ~0,13 s nessa faixa; ver exp_faixa_deteccao.py).
           piso = 10% da mediana do pico de energia das batidas do cadastro da pessoa, na mesma faixa; refratario de 100 ms.
Medidas: batidas detectadas (disparo de 30 ms antes a 100 ms depois do inicio de referencia); disparos repetidos na cauda da
mesma batida (ate a proxima batida); disparos falsos no trecho silencioso antes da primeira batida de cada gravacao.
Limite: a referencia usa a mesma familia de regra que I(r); o que nao depende dela sao as marcacoes dos autores (cada uma das
1.500 teve exatamente um inicio casado) e as contagens de disparos fora das batidas.
Parte S: as mesmas gravacoes com eventos simulados somados (taxas por hora e niveis sao PREMISSAS, as mesmas do exp_noise).
"""
import json

import numpy as np

import noise as NZ
import realcont as RC

FS = RC.FS
ENR = (0, 1)
KS = (6, 8, 12, 20, 30)
RS = (2.0, 3.0, 4.0)
ALTA = (225, 375)
LEAD_A, LEAD_B = 500, 100            # ms: o trecho silencioso vai de LEAD_A ate LEAD_B antes da primeira batida


def trig_level(e, k, refractory=150):
    b = np.median(e); mad = np.median(np.abs(e - b)) + 1e-12
    above = e > b + k * 1.4826 * mad
    on = np.where(above & ~np.concatenate([[False], above[:-1]]))[0]
    out, last = [], -10 ** 9
    for i in on:
        if i - last > refractory:
            out.append(i); last = i
    return np.array(out, dtype=int)


def score(trg, starts, n):
    """starts: inicios de referencia (anotados + nao anotados), ordenados. Devolve dict de contagens."""
    starts = np.sort(starts)
    det = rep = 0
    for j, s in enumerate(starts):
        nxt = starts[j + 1] if j + 1 < len(starts) else n
        det += bool(np.any((trg >= s - 30) & (trg <= s + 100)))
        rep += int(np.sum((trg > s + 100) & (trg < min(nxt - 30, s + 2500))))
    lead_end = starts[0] - LEAD_B
    false_lead = [int(i) for i in trg if LEAD_A <= i < lead_end]
    lead_s = max(0, lead_end - LEAD_A) / FS
    return {"det": det, "rep": rep, "false_lead": false_lead, "lead_s": lead_s, "n": len(starts)}


recs = RC.load()
for r in recs:
    r["e"] = RC.envelope(RC.bandpass(r["x"]))
    r["eA"] = RC.env_band(r["x"], *ALTA)
    r["starts"] = np.sort(np.concatenate([r["onsets"], r["extras"]]))

# piso por pessoa a partir do cadastro (sessoes 1 e 2): 10% da mediana do pico de energia das batidas
floor, floorA = {}, {}
for p in range(RC.NP_):
    floor[p] = 0.10 * float(np.median([r["e"][o:o + 300].max() for r in recs if r["p"] == p and r["s"] in ENR for o in r["onsets"]]))
    floorA[p] = 0.10 * float(np.median([r["eA"][o:o + 300].max() for r in recs if r["p"] == p and r["s"] in ENR for o in r["onsets"]]))
SC = float(np.median([np.abs(r["x"][:, o - 60:o + 240]).max(-1) for r in recs for o in r["onsets"]]))   # pico tipico por canal (contagens)
test = [r for r in recs if r["s"] not in ENR]
out = {"n_gravacoes_teste": len(test), "pico_tipico_contagens": SC}

# ----------------------------------------------------------------------------------------------------------------
# 0. Caracterizacao (R): decaimento da batida e nivel do fundo
# ----------------------------------------------------------------------------------------------------------------
t10, t50, lead_rms, lead_rms_full, low_frac = [], [], [], [], []
for r in recs:
    e = r["e"]; st = r["starts"]
    for j, s in enumerate(st):
        nxt = st[j + 1] if j + 1 < len(st) else len(e)
        seg = e[s:min(nxt, s + 4000)]
        es = np.convolve(seg, np.ones(50) / 50, mode="same")           # media de 50 ms, para tirar a ondulacao
        pk = es[:300].max()
        for frac, store in ((0.5, t50), (0.1, t10)):
            below = np.where(es[int(np.argmax(es[:300])):] < frac * pk)[0]
            store.append(below[0] + int(np.argmax(es[:300])) if len(below) else np.nan)
    a, b = LEAD_A, st[0] - LEAD_B
    if b - a > 300:
        xb = RC.bandpass(r["x"])[:, a:b]
        lead_rms.append(np.sqrt((xb ** 2).mean())); lead_rms_full.append(np.sqrt((r["x"][:, a:b] ** 2).mean()))
t10, t50 = np.array(t10), np.array(t50)
out["caracterizacao"] = {
    "decaimento_ate_50pct_ms": {"mediana": float(np.nanmedian(t50)), "p25": float(np.nanpercentile(t50, 25)), "p75": float(np.nanpercentile(t50, 75))},
    "decaimento_ate_10pct_ms": {"mediana": float(np.nanmedian(t10)), "p25": float(np.nanpercentile(t10, 25)), "p75": float(np.nanpercentile(t10, 75)),
                                 "fracao_que_nao_chega_a_10pct_antes_da_proxima": float(np.mean(np.isnan(t10)))},
    "fundo_silencioso_rms_20_220Hz_dB_re_pico": float(20 * np.log10(np.sqrt(np.mean(np.square(lead_rms))) / SC)),
    "fundo_silencioso_rms_banda_inteira_dB_re_pico": float(20 * np.log10(np.sqrt(np.mean(np.square(lead_rms_full))) / SC)),
    "intervalo_mediano_entre_batidas_s": float(np.median(np.concatenate([np.diff(r["starts"]) for r in recs])) / FS),
}
print("CARACTERIZACAO (R):", json.dumps(out["caracterizacao"], indent=1))
tot_on = sum(len(RC.onsets(r["e"], RC.FRAC * RC.typical_peak(r["e"]))) for r in recs)
out["rotulagem"] = {"inicios_achados_pela_regra_de_referencia": int(tot_on), "anotados": 1500, "nao_anotados": int(sum(len(r["extras"]) for r in recs)),
                    "casados_pelo_criterio_relaxado": int(sum(int(r["how"].sum()) for r in recs)), "duracao_total_min": float(sum(len(r["e"]) for r in recs) / FS / 60)}
print("ROTULAGEM:", out["rotulagem"])

# ----------------------------------------------------------------------------------------------------------------
# R. Detectores nas gravacoes reais (sessoes 3 a 10)
# ----------------------------------------------------------------------------------------------------------------
def run(recset, events_of=None, tag=""):
    res = {}
    dets = [("N", k) for k in KS] + [("B", r_) for r_ in RS] + [("A", r_) for r_ in RS]
    acc = {d: {"det": 0, "rep": 0, "fl": 0, "lead": 0.0, "n": 0, "cnt": {}} for d in dets}
    for r in recset:
        e, eA, n, st = r["e"], r["eA"], len(r["e"]), r["starts"]
        ev = r.get("events", [])
        for d in dets:
            trg = trig_level(e, d[1]) if d[0] == "N" else (RC.onsets_rule(e, floor[r["p"]], d[1]) if d[0] == "B" else RC.onsets_rule(eA, floorA[r["p"]], d[1]))
            sc = score(trg, st, n)
            a = acc[d]; a["det"] += sc["det"]; a["rep"] += sc["rep"]; a["fl"] += len(sc["false_lead"]); a["lead"] += sc["lead_s"]; a["n"] += sc["n"]
            # disparos fora das batidas em TODA a gravacao (inclui a cauda): usado na parte S para atribuir aos eventos simulados
            for i in trg:
                if np.any((st - 30 <= i) & (i <= st + 100)):
                    continue
                lab = None
                for kind, a0, b0 in ev:
                    if a0 - 50 <= i <= b0 + 300:
                        lab = kind; break
                if lab:
                    a["cnt"][lab] = a["cnt"].get(lab, 0) + 1
    for d, a in acc.items():
        res[f"{d[0]}_{d[1]}"] = {"batidas_detectadas": a["det"] / a["n"], "repetidos_por_batida": a["rep"] / a["n"],
                                  "falsos_no_silencio": a["fl"], "silencio_min": a["lead"] / 60,
                                  "falsos_no_silencio_por_hora": a["fl"] / (a["lead"] / 3600), "em_eventos": a["cnt"]}
    return res


print(f"\n== R. Gravacoes reais, sessoes 3 a 10 ({len(test)} arquivos) ==")
out["real"] = run(test)
print(f"{'detector':10s} | {'batidas detectadas':>18s} | {'repetidos/batida':>16s} | {'falsos no silencio':>18s}")
for k, v in out["real"].items():
    print(f"{k:10s} | {v['batidas_detectadas']:18.4f} | {v['repetidos_por_batida']:16.3f} | {v['falsos_no_silencio']:5d} em {v['silencio_min']:.1f} min ({v['falsos_no_silencio_por_hora']:.1f}/h)", flush=True)

# ----------------------------------------------------------------------------------------------------------------
# S. Mesmas gravacoes + eventos simulados (taxas por hora e niveis em dB re pico da batida: PREMISSAS)
# ----------------------------------------------------------------------------------------------------------------
DIA = {
    "caminhao": (2, -34, -14, 6, 14), "onibus_carro": (20, -38, -18, 3, 6), "crianca_grito": (3, -40, -24, 1, 3),
    "crianca_choro": (1, -40, -26, 2, 4), "voz_conversa": (6, -42, -28, 3, 8), "porta_batendo": (3, -28, -6, 0.5, 1.0),
    "passos": (15, -34, -12, 2, 5), "geladeira_60Hz": (4, -40, -26, 3, 8), "vento_chuva": (1, -40, -24, 5, 15),
    "obra_britadeira": (0.5, -30, -12, 5, 15), "musica_grave": (1, -36, -20, 4, 10),
    "vizinho_bate_parede": (4, -32, -14, 1.5, 3), "raspagem_animal": (1, -34, -20, 1.5, 3),
}
CONTINUOS = {"rede_eletrica": (-44, -34), "wifi_adc": (-46, -38)}     # presentes em 1/6 das gravacoes, do inicio ao fim
REPS = 20
BOOST = 20                                                            # cada gravacao recebe BOOST vezes a taxa (sao so ~30 s); as taxas por hora sao corrigidas depois
tot = {}
n_ev, horas = {}, 0.0
for rep in range(REPS):
    rng = np.random.default_rng(1000 + rep)
    sims = []
    for r in test:
        x = r["x"].copy(); n = x.shape[1]; dur = n / FS
        events = []
        for kind, (rate, lmin, lmax, dmin, dmax) in DIA.items():
            for _ in range(rng.poisson(BOOST * rate * dur / 3600)):
                d = min(rng.uniform(dmin, dmax), dur - 1.0)
                t0 = rng.uniform(0, dur - d - 0.5)
                seg = NZ.render_noise(kind, d, rng.uniform(lmin, lmax), 4, rng, antialias=True, fs_out=FS) * SC
                a = int(t0 * FS); b = min(n, a + seg.shape[1])
                x[:, a:b] += seg[:, :b - a]; events.append((kind, a, b)); n_ev[kind] = n_ev.get(kind, 0) + 1
        for kind, (lmin, lmax) in CONTINUOS.items():
            if rng.random() < 1 / 6:
                seg = NZ.render_noise(kind, dur, rng.uniform(lmin, lmax), 4, rng, antialias=True, fs_out=FS) * SC
                b = min(n, seg.shape[1]); x[:, :b] += seg[:, :b]; events.append((kind, 0, b)); n_ev[kind] = n_ev.get(kind, 0) + 1
        sims.append({"p": r["p"], "s": r["s"], "e": RC.envelope(RC.bandpass(x)), "eA": RC.env_band(x, *ALTA), "starts": r["starts"], "events": events})
        horas += dur / 3600
    res = run(sims)
    for k, v in res.items():
        t = tot.setdefault(k, {"det": [], "rep": [], "cnt": {}})
        t["det"].append(v["batidas_detectadas"]); t["rep"].append(v["repetidos_por_batida"])
        for kk, c in v["em_eventos"].items():
            t["cnt"][kk] = t["cnt"].get(kk, 0) + c
out["simulado"] = {}
print(f"\n== S. Gravacoes reais + eventos simulados ({REPS} sorteios, taxa x{BOOST}; {sum(n_ev.values())} eventos) ==")
print(f"{'detector':10s} | {'batidas detectadas':>18s} | {'repetidos/batida':>16s} | disparos por evento simulado (por tipo)")
for k, t in tot.items():
    por_evento = {kk: c / n_ev[kk] for kk, c in t["cnt"].items()}
    # disparos por hora de uso real = soma_tipos (disparos por evento) x (eventos por hora da premissa)
    por_hora = sum(por_evento.get(kk, 0.0) * DIA[kk][0] for kk in DIA)
    out["simulado"][k] = {"batidas_detectadas": float(np.mean(t["det"])), "repetidos_por_batida": float(np.mean(t["rep"])),
                          "disparos_por_evento": por_evento, "disparos_por_hora_com_as_taxas_da_premissa": por_hora}
    top = ", ".join(f"{kk}:{v:.2f}" for kk, v in sorted(por_evento.items(), key=lambda q: -q[1])[:5])
    print(f"{k:10s} | {np.mean(t['det']):18.4f} | {np.mean(t['rep']):16.3f} | {por_hora:6.1f}/h | {top}", flush=True)
out["simulado_eventos_sorteados"] = n_ev
out["premissas_dia"] = {k: list(v) for k, v in DIA.items()}
out["premissas_continuos"] = {k: list(v) for k, v in CONTINUOS.items()}
json.dump(out, open("resultados/exp_deteccao_real.json", "w", encoding="utf-8"), indent=1, default=float)
print("-> resultados/exp_deteccao_real.json")
