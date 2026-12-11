"""ESCOLHA DA FAIXA DE DETECCAO (R + ritmo montado com batidas reais; a soma linear e PREMISSA).

Para cada faixa do passa-banda causal: (1) tempo de decaimento da energia da batida isolada; (2) deteccao das batidas
isoladas das sessoes 3 a 10 (detectadas e disparos repetidos na cauda); (3) deteccao de um ritmo de 6 batidas montado
somando batidas reais da mesma pessoa e sessao (intervalos log-normais, mediana 0,35 s, minimo 0,15 s).
Regra de inicio: energia dos proximos 8 ms > razao x media dos 100 ms anteriores e > piso (10% do pico tipico do cadastro,
medido na mesma faixa); refratario de 100 ms nao prorrogavel.
"""
import json

import numpy as np
from scipy import signal

import realcont as RC

FS = RC.FS
K, NREP = 6, 6
BANDS = [(20, 220), (100, 450), (150, 450), (225, 375), (300, 450)]
RATIOS = (2.0, 3.0, 4.0)
recs = RC.load()


def env_band(x, lo, hi):
    sos = signal.butter(4, [lo / (FS / 2), hi / (FS / 2)], btype="band", output="sos")
    e = np.abs(signal.sosfilt(sos, x, axis=-1)).sum(0)
    return np.convolve(e, np.ones(4) / 4, mode="same")


def onsets(e, floor, ratio, refr=100):
    fast, slow = RC.fast_slow(e)
    cand = np.where((fast > ratio * (slow + 1e-9)) & (fast > floor))[0]
    out, last = [], -10 ** 9
    for i in cand:
        if i - last > refr:
            out.append(i); last = i
    return np.array(out, dtype=int)


def segments(r):
    st = np.sort(np.concatenate([r["onsets"], r["extras"]])); n = r["x"].shape[1]
    out = []
    for o in r["onsets"]:
        nxt = st[st > o]; end = min(o + 2600, (nxt[0] - 100) if len(nxt) else n)
        if end - o < 900 or o < 100:
            continue
        seg = r["x"][:, o - 100:end].copy()
        fade = np.ones(seg.shape[1]); fade[-100:] = np.linspace(1, 0, 100); fade[:20] = np.linspace(0, 1, 20)
        out.append(seg * fade)
    return out


out = {}
for lo, hi in BANDS:
    name = f"{lo}-{hi}"
    E = [env_band(r["x"], lo, hi) for r in recs]
    floor = {p: 0.10 * float(np.median([E[i][o:o + 300].max() for i, r in enumerate(recs) if r["p"] == p and r["s"] in (0, 1) for o in r["onsets"]])) for p in range(RC.NP_)}
    # 1) decaimento
    t10, t50 = [], []
    for i, r in enumerate(recs):
        st = np.sort(np.concatenate([r["onsets"], r["extras"]]))
        for j, s in enumerate(st):
            nxt = st[j + 1] if j + 1 < len(st) else len(E[i])
            es = np.convolve(E[i][s:min(nxt, s + 4000)], np.ones(50) / 50, mode="same")
            ip = int(np.argmax(es[:300])); pk = es[ip]
            for frac, store in ((0.5, t50), (0.1, t10)):
                b = np.where(es[ip:] < frac * pk)[0]
                store.append(b[0] + ip if len(b) else np.nan)
    res = {"decai_a_50pct_ms": float(np.nanmedian(t50)), "decai_a_10pct_ms": float(np.nanmedian(t10)), "razoes": {}}
    for q in RATIOS:
        # 2) batidas isoladas, sessoes 3 a 10
        det = rep = n = 0
        for i, r in enumerate(recs):
            if r["s"] in (0, 1):
                continue
            st = np.sort(np.concatenate([r["onsets"], r["extras"]])); trg = onsets(E[i], floor[r["p"]], q)
            for j, s in enumerate(st):
                nxt = st[j + 1] if j + 1 < len(st) else len(E[i])
                det += bool(np.any((trg >= s - 30) & (trg <= s + 100))); rep += int(np.sum((trg > s + 100) & (trg < min(nxt - 30, s + 2500)))); n += 1
        # 3) ritmo montado
        rng = np.random.default_rng(3)
        ok = todas = nt = 0; extras = 0; err = []; por = {}
        for i, r in enumerate(recs):
            if r["s"] in (0, 1):
                continue
            segs = segments(r)
            if len(segs) < K:
                continue
            for _ in range(NREP):
                iv = np.maximum(rng.lognormal(np.log(0.35), 0.45, K - 1), 0.15)
                t0 = np.concatenate([[0.5], 0.5 + np.cumsum(iv)]); m = int((t0[-1] + 3.0) * FS)
                x = np.zeros((4, m))
                for t, j in zip(t0, rng.choice(len(segs), K, replace=False)):
                    a = int(t * FS) - 100; b = min(m, a + segs[j].shape[1]); x[:, a:b] += segs[j][:, :b - a]
                e = env_band(x, lo, hi); true = (t0 * FS).astype(int)
                d = onsets(e, floor[r["p"]], q)
                hit = [np.any(np.abs(d - t) <= 30) for t in true]
                ex = sum(1 for v in d if not np.any(np.abs(true - v) <= 30))
                nt += 1; todas += all(hit); extras += ex; ok += all(hit) and ex == 0
                if all(hit) and ex == 0:
                    dd = np.array([d[np.argmin(np.abs(d - t))] for t in true]); err += list(np.abs(np.diff(dd) - np.diff(true)))
                for k in range(1, K):
                    key = "ate_0.25" if iv[k - 1] < 0.25 else ("0.25_a_0.5" if iv[k - 1] < 0.5 else "acima_de_0.5")
                    v = por.setdefault(key, [0, 0]); v[0] += bool(hit[k]); v[1] += 1
        res["razoes"][str(q)] = {"isoladas_detectadas": det / n, "isoladas_repetidos_por_batida": rep / n, "ritmo_tentativas_certas": ok / nt,
                                 "ritmo_todas_detectadas": todas / nt, "ritmo_extras_por_tentativa": extras / nt,
                                 "ritmo_erro_intervalo_ms_mediana": float(np.median(err)) if err else None, "ritmo_erro_intervalo_ms_p95": float(np.percentile(err, 95)) if err else None,
                                 "ritmo_deteccao_por_intervalo": {k: v[0] / v[1] for k, v in por.items()}, "n_tentativas": nt}
        z = res["razoes"][str(q)]
        print(f"{name:8s} decai a 50%/10% em {res['decai_a_50pct_ms']:.0f}/{res['decai_a_10pct_ms']:.0f} ms | razao {q}: isoladas {z['isoladas_detectadas']:.3f} (rep {z['isoladas_repetidos_por_batida']:.3f}) | ritmo certo {z['ritmo_tentativas_certas']:.3f} todas {z['ritmo_todas_detectadas']:.3f} extras {z['ritmo_extras_por_tentativa']:.2f} erro {z['ritmo_erro_intervalo_ms_mediana']} ms | por intervalo {dict((k, round(v, 2)) for k, v in sorted(z['ritmo_deteccao_por_intervalo'].items()))}", flush=True)
    out[name] = res
json.dump(out, open("resultados/exp_faixa_deteccao.json", "w", encoding="utf-8"), indent=1)
print("-> resultados/exp_faixa_deteccao.json")
