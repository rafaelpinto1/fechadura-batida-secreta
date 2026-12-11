"""Gravacoes CONTINUAS reais de batidas (15 pessoas x 10 sessoes = 150 arquivos) da base de Hettstedt et al. 2026
(Zenodo 20408458, CC BY 4.0) e o INICIO real de cada batida.

Por que este arquivo existe (01/12/2026): a primeira extracao (extract_real.py de 13/11) procurava o pico a ate 120 ms da
marcacao de tempo dos autores. Em 13 das 150 gravacoes a marcacao fica cerca de 300 ms ANTES da batida (a marcacao indica
o comeco da janela de 1 s dos autores, nao o impacto), e nessas a janela recortada nao continha a batida: 129 das 1.500
janelas (8,6%) eram so fundo. Aqui o inicio de cada batida e achado no proprio sinal e depois casado com a marcacao.

Inicio de impacto: a energia (passa-banda causal de 20 a 220 Hz, soma dos modulos dos 4 canais) dos proximos 8 ms passa de
RATIO vezes a media dos 100 ms anteriores e de FRAC do pico tipico da gravacao; refratario de 150 ms.
Casamento: o primeiro inicio no intervalo [marcacao - 0,15 s, marcacao + 1,2 s]; se nao houver, o ponto de maior razao no
intervalo (uma batida dada sobre a cauda da anterior sobe menos de RATIO vezes).
Batidas nao anotadas (a pessoa bateu 11 ou 12 vezes): inicios sem marcacao e com pico de pelo menos metade do tipico.

Modificacoes em relacao aos arquivos originais: so os canais 1, 4, 6 e 8, menos a mediana de cada canal na gravacao.
Cache em dados/continuo_real.npz (fora do git, so pelo tamanho).
"""
import glob
import json
import os

import numpy as np
from scipy import signal

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "dados", "zenodo_20408458", "extraido", "smatable-data", "raw-data")
CACHE = os.path.join(HERE, "dados", "continuo_real.npz")
FS = 1000.0
CH = [1, 4, 6, 8]
NP_, NS, NK = 15, 10, 10
RATIO, FRAC, FAST_MS, SLOW_MS, GAP_MS, REFR_MS = 4.0, 0.10, 8, 100, 5, 150
SOS = signal.butter(4, [20 / (FS / 2), 220 / (FS / 2)], btype="band", output="sos")


def bandpass(x):
    """Passa-banda causal de 20 a 220 Hz (como rodaria no microcontrolador)."""
    return signal.sosfilt(SOS, x, axis=-1)


def envelope(x):
    """Energia: soma dos modulos dos canais (ja filtrados), media movel de 4 ms."""
    e = np.abs(x).sum(0)
    return np.convolve(e, np.ones(4) / 4, mode="same")


def fast_slow(e):
    """fast[t] = media de e nos proximos FAST_MS; slow[t] = media nos SLOW_MS anteriores (com folga de GAP_MS)."""
    n = len(e)
    c = np.concatenate([[0.0], np.cumsum(e)])
    i = np.arange(n)
    fast = (c[np.minimum(i + FAST_MS, n)] - c[i]) / FAST_MS
    a = np.maximum(i - SLOW_MS - GAP_MS, 0); b = np.maximum(i - GAP_MS, 0)
    slow = (c[b] - c[a]) / np.maximum(b - a, 1)
    return fast, slow


def typical_peak(e):
    pk, pr = signal.find_peaks(e, distance=1000, height=0)
    return float(np.median(np.sort(pr["peak_heights"])[-10:]))


def onsets(e, floor, ratio=RATIO, refractory_ms=REFR_MS):
    """Inicios de impacto na energia e: razao fast/slow > ratio e fast > floor; devolve indices (amostras)."""
    fast, slow = fast_slow(e)
    cand = np.where((fast > ratio * (slow + 1e-9)) & (fast > floor))[0]
    out, last = [], -10 ** 9
    for i in cand:
        if i - last > refractory_ms:
            out.append(i)
        last = i
    return np.array(out, dtype=int)


def env_band(x, lo, hi):
    """Energia em uma faixa qualquer: passa-banda causal [lo, hi] Hz, soma dos modulos dos canais, media movel de 4 ms."""
    sos = signal.butter(4, [lo / (FS / 2), hi / (FS / 2)], btype="band", output="sos")
    e = np.abs(signal.sosfilt(sos, x, axis=-1)).sum(0)
    return np.convolve(e, np.ones(4) / 4, mode="same")


def onsets_rule(e, floor, ratio=3.0, refractory_ms=100):
    """Regra de inicio do texto (Algoritmo 1): razao fast/slow > ratio e fast > floor; refratario fixo (nao prorrogavel)."""
    fast, slow = fast_slow(e)
    cand = np.where((fast > ratio * (slow + 1e-9)) & (fast > floor))[0]
    out, last = [], -10 ** 9
    for i in cand:
        if i - last > refractory_ms:
            out.append(i); last = i
    return np.array(out, dtype=int)


def _load_one(p, s):
    from pyxdf import load_xdf
    d = os.path.join(ROOT, f"sub-P{p+1:03d}", f"ses-S{s+1:03d}", "knock")
    f = glob.glob(os.path.join(d, "*.xdf"))[0]
    ev = np.array(json.load(open(os.path.join(d, "event_timestamps.json"))))
    streams, _ = load_xdf(f, dejitter_timestamps=True, synchronize_clocks=False)
    st = next(x for x in streams if np.asarray(x["time_series"]).ndim == 2 and np.asarray(x["time_series"]).shape[1] >= 9)
    X = np.asarray(st["time_series"], dtype=float)[:, CH]
    X = (X - np.median(X, axis=0)).T
    return X, ev


def label(X, ev):
    """Devolve (inicio de cada uma das 10 batidas anotadas, inicios nao anotados, como foi casada cada marcacao)."""
    e = envelope(bandpass(X))
    P = typical_peak(e)
    on = onsets(e, FRAC * P)
    fast, slow = fast_slow(e)
    matched, how, used = [], [], set()
    for t in ev:
        a, b = int((t - 0.15) * FS), int((t + 1.2) * FS)
        cand = [i for i in on if a <= i <= b and i not in used]
        if cand:
            matched.append(cand[0]); used.add(cand[0]); how.append(0)
        else:                                                   # batida sobre a cauda da anterior: maior razao no intervalo
            a, b = max(a, 0), min(b, len(e) - 1)
            r = np.where(fast[a:b] > 0.05 * P, fast[a:b] / (slow[a:b] + 1e-9), 0.0)
            matched.append(a + int(np.argmax(r))); how.append(1)
    extras = [i for i in on if i not in used and e[i:i + 300].max() >= 0.5 * P and np.min(np.abs(np.array(matched) - i)) > 800]
    return np.array(matched, dtype=int), np.array(extras, dtype=int), np.array(how, dtype=int)


def build_cache():
    data, start, marks, ons, hows, ex_idx, ex_rec = [], [0], [], [], [], [], []
    for p in range(NP_):
        for s in range(NS):
            X, ev = _load_one(p, s)
            on, extras, how = label(X, ev)
            data.append(X.astype(np.float32)); start.append(start[-1] + X.shape[1])
            marks.append(np.round(ev * FS).astype(int)); ons.append(on); hows.append(how)
            ex_idx += list(extras); ex_rec += [p * NS + s] * len(extras)
        print(f"pessoa {p+1:02d} ok", flush=True)
    np.savez_compressed(CACHE, data=np.concatenate(data, axis=1), start=np.array(start), marks=np.array(marks), onsets=np.array(ons),
                        how=np.array(hows), extra_idx=np.array(ex_idx, dtype=int), extra_rec=np.array(ex_rec, dtype=int))


def load():
    """Lista de dicts por gravacao: p, s, x (4, n) em contagens, onsets (10,), marks (10,), extras (inicios nao anotados)."""
    if not os.path.exists(CACHE) or "onsets" not in np.load(CACHE).files:
        build_cache()
    d = np.load(CACHE)
    data, start = d["data"], d["start"]
    out = []
    for i in range(NP_ * NS):
        out.append({"p": i // NS, "s": i % NS, "x": data[:, start[i]:start[i + 1]].astype(np.float64), "onsets": d["onsets"][i],
                    "marks": d["marks"][i], "how": d["how"][i], "extras": d["extra_idx"][d["extra_rec"] == i]})
    return out


def knock_mask(n, starts, pre_ms=100, post_ms=2500):
    """Verdadeiro de pre_ms antes a post_ms depois de cada inicio de batida (o decaimento na mesa dura mais de 1 s)."""
    b = np.zeros(n, bool)
    for i in starts:
        b[max(0, i - pre_ms):i + post_ms] = True
    return b


if __name__ == "__main__":
    build_cache()
    recs = load()
    dur = np.array([r["x"].shape[1] / FS for r in recs])
    off = np.concatenate([(r["onsets"] - r["marks"]) / FS for r in recs])
    how = np.concatenate([r["how"] for r in recs])
    nex = sum(len(r["extras"]) for r in recs)
    print(f"{len(recs)} gravacoes | duracao total {dur.sum()/60:.1f} min (min {dur.min():.1f} s, mediana {np.median(dur):.1f} s, max {dur.max():.1f} s)")
    print(f"inicio - marcacao (s): p1 {np.percentile(off,1):.3f} | mediana {np.median(off):.3f} | p99 {np.percentile(off,99):.3f} | max {off.max():.3f}")
    print(f"batidas cuja marcacao fica a mais de 120 ms do inicio: {(np.abs(off) > 0.12).sum()} de {len(off)} ({100*np.mean(np.abs(off) > 0.12):.1f}%)")
    late = [(r['p'] + 1, r['s'] + 1) for r in recs if np.median((r['onsets'] - r['marks']) / FS) > 0.12]
    print(f"gravacoes com a marcacao ~300 ms antes da batida: {len(late)} -> {late}")
    print(f"marcacoes casadas pelo criterio relaxado (batida sobre a cauda da anterior): {int(how.sum())}")
    print(f"batidas nao anotadas tratadas como batidas: {nex}")
    gaps = np.concatenate([np.diff(np.sort(np.concatenate([r['onsets'], r['extras']]))) / FS for r in recs])
    print(f"intervalo entre batidas consecutivas (s): min {gaps.min():.2f} | mediana {np.median(gaps):.2f} | max {gaps.max():.2f}")
    lead = np.array([min(r["onsets"].min(), (r["extras"].min() if len(r["extras"]) else 10**9)) / FS for r in recs])
    print(f"trecho antes da primeira batida (s): mediana {np.median(lead):.2f} | total {lead.sum()/60:.1f} min")
