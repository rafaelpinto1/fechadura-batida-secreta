# APOSENTADO em 01/12/2026: o fundo era montado com blocos de 300 ms e as emendas geravam os 'falsos disparos'. Use exp_deteccao_real.py.
"""EXPERIMENTO RUIDO EXTERNO (SIMULADO sobre batidas e ruido de fundo REAIS).

Fluxo continuo = ruido ocioso REAL do laboratorio (dos .xdf) + eventos de ruido SIMULADOS (noise.py) em niveis e taxas por hora
de um dia comum. Batidas REAIS sao inseridas para medir quantas o detector perde.
Detectores: D1 energia; D2 passa-banda + energia; D3 D2 + porta de forma (subida rapida, decaimento, dispersao entre canais);
D4 regressao logistica sobre a forma, treinada com ruido de sementes diferentes das do teste.
Taxas por hora e niveis sao PREMISSAS do simulador (faixas), nao medidas de um predio real.
"""
import json
import time

import numpy as np
from scipy import signal
from sklearn.linear_model import LogisticRegression

import noise as NZ
from world import load_real_windows

W, FS = load_real_windows()
RUIDO = np.load("dados/janelas_reais.npz")["ruido"]
SC = float(np.median(np.abs(W).max(-1)))                 # pico tipico de uma batida real (contagens) -> 1.0
KN = (W / SC).reshape(-1, 4, W.shape[-1]).astype(np.float64)
IDLE = (RUIDO / SC).astype(np.float64)
rng = np.random.default_rng(0)
print(f"escala do pico da batida = {SC:.0f} contagens | ruido ocioso real: rms={np.sqrt((IDLE**2).mean()):.2e} (relativo ao pico da batida) = {20*np.log10(np.sqrt((IDLE**2).mean())):.1f} dB")

# por hora, nivel efetivo no piezo (dB re pico da batida): (taxa/h, nivel_min, nivel_max, dur_min_s, dur_max_s)
DIA = {
    "caminhao": (2, -34, -14, 6, 14), "onibus_carro": (20, -38, -18, 3, 6), "crianca_grito": (3, -40, -24, 1, 3),
    "crianca_choro": (1, -40, -26, 2, 4), "voz_conversa": (6, -42, -28, 3, 8), "porta_batendo": (3, -28, -6, 0.5, 1.0),
    "passos": (15, -34, -12, 2, 5), "geladeira_60Hz": (4, -40, -26, 3, 8), "rede_eletrica": (0.0, -44, -34, 3, 3),
    "vento_chuva": (1, -40, -24, 5, 15), "obra_britadeira": (0.5, -30, -12, 5, 15), "musica_grave": (1, -36, -20, 4, 10),
    "vizinho_bate_parede": (4, -32, -14, 1.5, 3), "raspagem_animal": (1, -34, -20, 1.5, 3), "wifi_adc": (0.0, -46, -38, 3, 3),
}


def idle_stream(n_s):
    n = int(n_s * FS)
    parts, tot = [], 0
    while tot < n:
        b = IDLE[rng.integers(len(IDLE))]
        parts.append(b); tot += b.shape[1]
    return np.concatenate(parts, axis=1)[:, :n]


def bp(x, lo=20, hi=220):
    sos = signal.butter(4, [lo / (FS / 2), hi / (FS / 2)], btype="band", output="sos")
    return signal.sosfiltfilt(sos, x, axis=-1)


def envelope(x):
    e = np.abs(x).sum(0)
    k = int(0.004 * FS)
    return np.convolve(e, np.ones(k) / k, mode="same")


def triggers(env, k, refractory=0.15):
    b = np.median(env); mad = np.median(np.abs(env - b)) + 1e-12
    thr = b + k * 1.4826 * mad
    above = env > thr
    on = np.where(above & ~np.concatenate([[False], above[:-1]]))[0]
    out, last = [], -10 ** 9
    for i in on:
        if i - last > refractory * FS:
            out.append(i); last = i
    return np.array(out, dtype=int)


def shape_feats(x, i):
    """Forma ao redor do gatilho i (x ja filtrado): [subida_ms, razao_cauda, dispersao_canais, razao_baixa/alta]."""
    a, b = max(0, i - 15), min(x.shape[1], i + 200)
    w = x[:, a:b]
    if w.shape[1] < 100:
        return None
    e = np.abs(w).sum(0); k = 4
    e = np.convolve(e, np.ones(k) / k, mode="same")
    pk = int(np.argmax(e)); pv = e[pk] + 1e-12
    lo20 = np.argmax(e[:pk + 1] > 0.2 * pv) if pk > 0 else 0
    rise = (pk - lo20) / FS * 1000
    tail = e[pk + 100:pk + 190].mean() / pv if pk + 190 <= len(e) else 1.0
    ch = np.sqrt((w ** 2).mean(1)) + 1e-12
    disp = np.std(np.log(ch))
    sp = np.abs(np.fft.rfft(w, axis=1)).sum(0); fr = np.fft.rfftfreq(w.shape[1], 1 / FS)
    lowhigh = np.log((sp[(fr > 20) & (fr < 80)].sum() + 1e-9) / (sp[(fr >= 80) & (fr < 250)].sum() + 1e-9))
    return np.array([rise, tail, disp, lowhigh, np.log(pv)])


def detect(x, method, k, gate=None, clf=None):
    xf = bp(x) if method != "D1" else x
    idx = triggers(envelope(xf), k)
    if method in ("D1", "D2"):
        return idx
    keep = []
    for i in idx:
        f = shape_feats(xf, i)
        if f is None:
            continue
        if method == "D3":
            if f[0] <= gate["rise"] and f[1] <= gate["tail"] and f[2] >= gate["disp"]:
                keep.append(i)
        elif method == "D4":
            if clf.predict_proba(f[None, :4])[0, 1] > gate:
                keep.append(i)
    return np.array(keep, dtype=int)


def render_day(hours, seed, with_knocks=0):
    """Fluxo de 'hours' horas com ruido ocioso real + eventos simulados; devolve (x, lista de eventos [(tipo, inicio, fim)])."""
    r = np.random.default_rng(seed)
    n = int(hours * 3600 * FS)
    x = idle_stream(hours * 3600)
    ev = []
    for kind, (rate, lmin, lmax, dmin, dmax) in DIA.items():
        n_ev = r.poisson(rate * hours) if rate > 0 else (1 if kind in ("rede_eletrica", "wifi_adc") else 0)
        for _ in range(n_ev):
            d = r.uniform(dmin, dmax); t0 = r.uniform(0, hours * 3600 - d - 1)
            if kind in ("rede_eletrica", "wifi_adc"):
                d = min(hours * 3600 - 2, 600.0); t0 = 1.0
            seg = NZ.render_noise(kind, d, r.uniform(lmin, lmax), 4, r, antialias=True, fs_out=FS)
            a = int(t0 * FS); b = min(n, a + seg.shape[1])
            x[:, a:b] += seg[:, :b - a]
            ev.append((kind, a, b))
    return x, ev


# ---------------- calibrar a porta de forma e treinar D4 ----------------
tr_feats, tr_y = [], []
for q in range(300):
    kn = KN[rng.integers(len(KN))]
    base = idle_stream(3.0); base[:, 1000:1000 + kn.shape[1]] += kn
    f = shape_feats(bp(base), 1000 + 40)
    if f is not None:
        tr_feats.append(f); tr_y.append(1)
rng_tr = np.random.default_rng(777)
for kind, (rate, lmin, lmax, dmin, dmax) in DIA.items():
    for q in range(60):
        seg = NZ.render_noise(kind, 3.0, rng_tr.uniform(lmin, lmax) + 12, 4, rng_tr, True, FS)     # +12 dB: treina com ruido mais forte, que e o dificil
        base = idle_stream(3.0) + seg
        env = envelope(bp(base)); idx = triggers(env, 6)
        for i in idx[:2]:
            f = shape_feats(bp(base), i)
            if f is not None:
                tr_feats.append(f); tr_y.append(0)
tr_feats, tr_y = np.array(tr_feats), np.array(tr_y)
fk = tr_feats[tr_y == 1]
GATE = {"rise": float(np.percentile(fk[:, 0], 95)), "tail": float(np.percentile(fk[:, 1], 95)), "disp": float(np.percentile(fk[:, 2], 5))}
clf = LogisticRegression(max_iter=2000, class_weight="balanced").fit((tr_feats[:, :4] - tr_feats[:, :4].mean(0)) / (tr_feats[:, :4].std(0) + 1e-9), tr_y)
mu4, sd4 = tr_feats[:, :4].mean(0), tr_feats[:, :4].std(0) + 1e-9
class Wrap:
    def predict_proba(self, f): return clf.predict_proba((f - mu4) / sd4)
print(f"porta de forma (percentis das batidas reais): {GATE} | treino D4: {int(tr_y.sum())} batidas, {int((1-tr_y).sum())} candidatos de ruido")

HOURS = 1.0
x_test, events = render_day(HOURS, seed=2024)
print(f"fluxo de teste: {HOURS} h, {len(events)} eventos de ruido simulados")
# sondas: batidas reais inseridas em pontos livres do fluxo (para recall)
probe_idx, probe_ok = [], []
x_with = x_test.copy()
occ = np.zeros(x_with.shape[1], bool)
for _, a, b in events:
    occ[a:b] = True
rr = np.random.default_rng(5)
placed = 0
while placed < 200:
    kn = KN[rr.integers(len(KN))]; t = int(rr.uniform(5, HOURS * 3600 - 5) * FS)
    if occ[t - 500:t + 1000].any():
        continue
    x_with[:, t:t + kn.shape[1]] += kn; occ[t - 500:t + 1000] = True
    probe_idx.append(t + int(np.argmax(np.abs(kn).sum(0)))); placed += 1
probe_idx = np.array(probe_idx)

results = {}
print(f"\n{'detector':8s} {'k':>3s} | {'falsos disparos/h':>18s} | {'batidas reais detectadas (recall)':>34s} | contribuicao dos falsos por tipo (top 4)")
for method in ("D1", "D2", "D3", "D4"):
    for k in (4, 6, 8, 12, 20):
        g = GATE if method == "D3" else (0.5 if method == "D4" else None)
        det_n = detect(x_test, method, k, g, Wrap())
        det_w = detect(x_with, method, k, g, Wrap())
        fp = len(det_n) / HOURS
        rec = np.mean([np.any(np.abs(det_w - p) < int(0.08 * FS)) for p in probe_idx])
        # atribuicao dos falsos disparos ao tipo de evento mais proximo
        cnt = {}
        for i in det_n:
            lab = "fundo"
            for kind, a, b in events:
                if a - 300 <= i <= b + 300:
                    lab = kind; break
            cnt[lab] = cnt.get(lab, 0) + 1
        top = ", ".join(f"{a}:{b}" for a, b in sorted(cnt.items(), key=lambda t: -t[1])[:4])
        results[f"{method}_k{k}"] = {"falsos_por_hora": fp, "recall": float(rec), "por_tipo": cnt}
        print(f"{method:8s} {k:3d} | {fp:18.1f} | {rec:34.3f} | {top}", flush=True)

json.dump({"gate": GATE, "hours": HOURS, "n_eventos": len(events), "resultados": results, "premissas_dia": {k: list(v) for k, v in DIA.items()}},
          open("resultados/exp_noise.json", "w", encoding="utf-8"), indent=1, default=float)
print("-> resultados/exp_noise.json")
