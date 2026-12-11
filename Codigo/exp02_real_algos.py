"""EXPERIMENTO 02 (DADOS REAIS): melhorar o reconhecimento de pessoa, treinando em OUTRAS pessoas.

O exp01 mostrou EER ~0,37 com caracteristicas simples e modelo do dono. Aqui testamos:
  - caracteristicas v2 (forma de onda normalizada, log-mel/cepstro, razao entre canais, taxa baixa)
  - metrica aprendida em outras pessoas (LDA/PLDA simplificado) com particao DISJUNTA de pessoas
  - rede tiny com perda triplet (treinada nas pessoas de treino, avaliada nas de teste)
Protocolo: 15 pessoas -> treino (10) / teste (5), 20 divisoes aleatorias; cadastro nas sessoes 0-1 das pessoas de teste, teste nas 2-9.
"""
import json
import sys
import time

import numpy as np
import torch
from scipy import signal
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

import nets
from sigutil import decimate_aa
from verify import eer_from_scores
from world import load_real_windows

W, FS = load_real_windows()
P, S, K, NCH, T = W.shape
ENR, TST = [0, 1], list(range(2, 10))
NREP = int(sys.argv[1]) if len(sys.argv) > 1 else 20
torch.set_num_threads(4)


def norm_knock(w):
    w = w - w.mean(-1, keepdims=True)
    return w / (np.sqrt((w ** 2).mean()) + 1e-9)


def f_wave(w, fs, n=48, span_ms=150):
    """Forma de onda normalizada (energia total = 1) reamostrada em n pontos por canal nos primeiros span_ms."""
    m = int(span_ms * fs / 1000)
    x = norm_knock(w[:, :m])
    idx = np.linspace(0, x.shape[1] - 1, n).astype(int)
    return x[:, idx].ravel()


def f_mel(w, fs, nb=16, fmax=None):
    """Log da energia em nb bandas (escala log em frequencia) por canal + razoes entre canais."""
    fmax = fmax or fs / 2 * 0.95
    out = []
    edges = np.geomspace(8.0, fmax, nb + 1)
    for c in range(w.shape[0]):
        sp = np.abs(np.fft.rfft(norm_knock(w[c:c + 1])[0] * np.hanning(w.shape[1]), n=512)) ** 2
        fr = np.fft.rfftfreq(512, 1 / fs)
        for b in range(nb):
            m = (fr >= edges[b]) & (fr < edges[b + 1])
            out.append(np.log(sp[m].sum() + 1e-6))
    e = np.log(np.sqrt((w ** 2).mean(axis=1)) + 1e-9)
    return np.concatenate([out, e - e.mean()])


def f_both(w, fs):
    return np.concatenate([f_wave(w, fs), f_mel(w, fs)])


FEATS = {"onda48": f_wave, "log-mel16": f_mel, "onda48+mel16": f_both}


def build(Wx, fs, fn):
    return np.array([[[fn(Wx[p, s, k], fs) for k in range(K)] for s in range(S)] for p in range(P)])


def eer_lda(X, tr, te, n_comp):
    """X[p,s,k,d]. Ajusta PCA+LDA nas pessoas de treino (todas as batidas), projeta, e verifica nas pessoas de teste."""
    d = X.shape[-1]
    Z = X[tr].reshape(-1, d)
    y = np.repeat(np.arange(len(tr)), S * K)
    mu, sd = Z.mean(0), Z.std(0) + 1e-9
    lda = LinearDiscriminantAnalysis(n_components=min(n_comp, len(tr) - 1), solver="eigen", shrinkage=0.3)
    lda.fit((Z - mu) / sd, y)
    proj = lambda A: lda.transform((A.reshape(-1, d) - mu) / sd).reshape(A.shape[:-1] + (-1,))
    Y = proj(X[te])
    tmpl = Y[:, ENR].reshape(len(te), -1, Y.shape[-1]).mean(1)
    gen, imp = [], []
    for i in range(len(te)):
        pr = Y[i][TST].reshape(-1, Y.shape[-1])
        gen.append(np.linalg.norm(pr - tmpl[i], axis=1))
        for j in range(len(te)):
            if j != i:
                imp.append(np.linalg.norm(Y[j][TST].reshape(-1, Y.shape[-1]) - tmpl[i], axis=1))
    return eer_from_scores(np.concatenate(gen), np.concatenate(imp))[0]


def eer_net(Wx, tr, te, act="relu", width=8, depth=3, emb=16, epochs=25, seed=0, fs_div=1):
    A = np.array([[[norm_knock(Wx[p, s, k]) for k in range(K)] for s in range(S)] for p in range(P)]).astype(np.float32)
    Xtr = torch.tensor(A[tr].reshape(len(tr), S * K, NCH, -1))
    torch.manual_seed(seed)
    m = nets.TinyEmbed(NCH, width=width, depth=depth, emb=emb, act=act)
    nets.triplet_train(m, Xtr, epochs=epochs, seed=seed)
    E = nets.embed_all(m, torch.tensor(A[te]))
    tmpl = E[:, ENR].reshape(len(te), -1, E.shape[-1]).mean(1)
    gen, imp = [], []
    for i in range(len(te)):
        pr = E[i][TST].reshape(-1, E.shape[-1])
        gen.append(np.linalg.norm(pr - tmpl[i], axis=1))
        for j in range(len(te)):
            if j != i:
                imp.append(np.linalg.norm(E[j][TST].reshape(-1, E.shape[-1]) - tmpl[i], axis=1))
    return eer_from_scores(np.concatenate(gen), np.concatenate(imp))[0], nets.count_cost(m, NCH, A.shape[-1])


def summarize(v):
    v = np.array(v)
    return {"eer": float(v.mean()), "dp": float(v.std()), "ic95": [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))], "n": len(v)}


def pr(name, r):
    print(f"  {name:44s} EER={r['eer']:.3f} +-{r['dp']:.3f}  IC95=[{r['ic95'][0]:.3f},{r['ic95'][1]:.3f}]  (n={r['n']})", flush=True)


out = {}
t0 = time.time()
splits = [np.random.default_rng(100 + r).permutation(P) for r in range(NREP)]
print(f"== A. Caracteristicas v2 + LDA aprendida em outras pessoas (treino 10 / teste 5, {NREP} divisoes) ==")
out["lda"] = {}
for rate in (1000, 500, 250, 125):
    f = int(1000 // rate)
    Wd = decimate_aa(W.astype(float), f) if f > 1 else W.astype(float)
    for name, fn in FEATS.items():
        X = build(Wd, FS / f, fn)
        for nc in (8, 14):
            v = [eer_lda(X, sp[:10], sp[10:], nc) for sp in splits]
            r = summarize(v); out["lda"][f"{rate}Hz_{name}_lda{nc}"] = r; pr(f"{rate}Hz {name} LDA{nc}", r)

print("\n== B. Rede tiny com triplet, treinada em outras pessoas (5 divisoes) ==")
out["rede"] = {}
for rate in (1000, 250, 125):
    f = int(1000 // rate)
    Wd = decimate_aa(W.astype(float), f) if f > 1 else W.astype(float)
    for act in ("relu", "pau"):
        vs, cost = [], None
        for sp in splits[:5]:
            e, cost = eer_net(Wd, sp[:10], sp[10:], act=act, seed=int(sp[0]))
            vs.append(e)
        r = summarize(vs); r["custo"] = cost; out["rede"][f"{rate}Hz_{act}"] = r
        pr(f"rede {rate}Hz {act} (params={cost['params']})", r)

json.dump(out, open("resultados/exp02_real_algos.json", "w", encoding="utf-8"), indent=1)
print(f"\ntotal {time.time()-t0:.0f}s -> resultados/exp02_real_algos.json")
