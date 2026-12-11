"""REFERENCIA (BASELINE) NO RITMO: o limiar de nivel nos mesmos 720 ritmos montados do exp_faixa_deteccao.py.

O exp_faixa_deteccao.py so avaliava a regra de inicio nos ritmos de 6 batidas montados com batidas reais (a soma linear e
PREMISSA). Para a comparacao ficar na mesma base (Metodologia Cientifica, mc-09: a referencia tem de ser medida no mesmo
teste), este script aplica o limiar de nivel (mediana + k desvios absolutos medianos da energia de 20 a 220 Hz da
gravacao de origem; refratario de 150 ms; a mesma regra N(k) do exp_deteccao_real.py) aos mesmos ritmos: mesma semente,
mesma ordem de sorteio, mesmo criterio de acerto (as 6 batidas detectadas a ate 30 ms e nenhum disparo a mais).
"""
import json

import numpy as np

import realcont as RC

FS = RC.FS
K, NREP = 6, 6
KS = (6, 12)
recs = RC.load()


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


def trig_level(e, thr, refractory=150):
    above = e > thr
    on = np.where(above & ~np.concatenate([[False], above[:-1]]))[0]
    out, last = [], -10 ** 9
    for i in on:
        if i - last > refractory:
            out.append(i); last = i
    return np.array(out, dtype=int)


out = {}
for k in KS:
    rng = np.random.default_rng(3)                                   # a mesma semente do exp_faixa_deteccao.py
    ok = todas = nt = extras = 0
    for r in recs:
        if r["s"] in (0, 1):
            continue
        segs = segments(r)
        if len(segs) < K:
            continue
        e0 = RC.envelope(RC.bandpass(r["x"]))                        # energia de 20 a 220 Hz da gravacao de origem
        b = np.median(e0); mad = np.median(np.abs(e0 - b)) + 1e-12
        thr = b + k * 1.4826 * mad
        for _ in range(NREP):
            iv = np.maximum(rng.lognormal(np.log(0.35), 0.45, K - 1), 0.15)
            t0 = np.concatenate([[0.5], 0.5 + np.cumsum(iv)]); m = int((t0[-1] + 3.0) * FS)
            x = np.zeros((4, m))
            for t, j in zip(t0, rng.choice(len(segs), K, replace=False)):
                a = int(t * FS) - 100; bb = min(m, a + segs[j].shape[1]); x[:, a:bb] += segs[j][:, :bb - a]
            e = RC.envelope(RC.bandpass(x)); true = (t0 * FS).astype(int)
            d = trig_level(e, thr)
            hit = [np.any(np.abs(d - t) <= 30) for t in true]
            ex = sum(1 for v in d if not np.any(np.abs(true - v) <= 30))
            nt += 1; todas += all(hit); extras += ex; ok += all(hit) and ex == 0
    out[f"N_{k}"] = {"ritmo_tentativas_certas": ok / nt, "ritmo_todas_detectadas": todas / nt, "ritmo_extras_por_tentativa": extras / nt, "n_tentativas": nt}
    print(f"nivel k={k}: ritmos certos {ok / nt:.3f} | todas as 6 detectadas {todas / nt:.3f} | disparos a mais por ritmo {extras / nt:.2f} | n={nt}", flush=True)
json.dump(out, open("resultados/exp_ritmo_nivel.json", "w", encoding="utf-8"), indent=1)
print("-> resultados/exp_ritmo_nivel.json")
