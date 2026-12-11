"""CALIBRACAO do gerador de pessoas contra os dados reais.

1) Bases RESIDUAIS: forma da batida real com a assinatura de pessoa/sessao removida
   (x/rms - media da sessao + media global), para nao vazar a identidade das 15 pessoas reais para as simuladas.
2) Componentes de variancia nos dados reais (por caracteristica, padronizada): pessoa, sessao (dentro da pessoa), batida (dentro da sessao).
3) Busca em grade de (alpha, alpha_s) para reproduzir as tres proporcoes; o EER NAO entra no ajuste.
4) Validacao: o EER previsto pelo gerador calibrado contra o EER real (mesmo algoritmo e protocolo).
"""
import json
import sys
import time

import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

import popgen
from sigutil import decimate_aa
from verify import eer_from_scores
from world import load_real_windows

W, FS = load_real_windows()
P, S, K, NCH, T = W.shape
ENR, TST = [0, 1], list(range(2, 10))
NP_ = 15


def norm_knock(w):
    w = w - w.mean(-1, keepdims=True)
    return w / (np.sqrt((w ** 2).mean()) + 1e-9)


def f_mel(w, fs, nb=16):
    edges = np.geomspace(8.0, fs / 2 * 0.95, nb + 1)
    out = []
    for c in range(w.shape[0]):
        sp = np.abs(np.fft.rfft(norm_knock(w[c:c + 1])[0] * np.hanning(w.shape[1]), n=512)) ** 2
        fr = np.fft.rfftfreq(512, 1 / fs)
        for b in range(nb):
            m = (fr >= edges[b]) & (fr < edges[b + 1])
            out.append(np.log(sp[m].sum() + 1e-6))
    e = np.log(np.sqrt((w ** 2).mean(axis=1)) + 1e-9)
    return np.concatenate([out, e - e.mean()])


def build(Wx, fs):
    return np.array([[[f_mel(Wx[p, s, k], fs) for k in range(Wx.shape[2])] for s in range(Wx.shape[1])] for p in range(Wx.shape[0])])


def varcomp(X):
    """Proporcoes (pessoa, sessao, batida) da variancia total, media sobre caracteristicas padronizadas."""
    Z = (X - X.reshape(-1, X.shape[-1]).mean(0)) / (X.reshape(-1, X.shape[-1]).std(0) + 1e-9)
    ps = Z.mean(axis=2)                          # p,s,d  medias por sessao
    pm = ps.mean(axis=1)                         # p,d    medias por pessoa
    v_within = ((Z - ps[:, :, None, :]) ** 2).mean(axis=(0, 1, 2))
    v_sess = ((ps - pm[:, None, :]) ** 2).mean(axis=(0, 1))
    v_pers = (pm ** 2).mean(axis=0)
    tot = v_within + v_sess + v_pers
    return np.array([np.mean(v_pers / tot), np.mean(v_sess / tot), np.mean(v_within / tot)])


def lda_eer(X, splits, n_comp=8):
    v = []
    d = X.shape[-1]
    for sp in splits:
        tr, te = sp[:10], sp[10:]
        Z = X[tr].reshape(-1, d)
        y = np.repeat(np.arange(len(tr)), X.shape[1] * X.shape[2])
        mu, sd = Z.mean(0), Z.std(0) + 1e-9
        lda = LinearDiscriminantAnalysis(n_components=min(n_comp, len(tr) - 1), solver="eigen", shrinkage=0.3).fit((Z - mu) / sd, y)
        Y = lda.transform((X[te].reshape(-1, d) - mu) / sd).reshape(len(te), X.shape[1], X.shape[2], -1)
        tm = Y[:, ENR].reshape(len(te), -1, Y.shape[-1]).mean(1)
        g, im = [], []
        for i in range(len(te)):
            g.append(np.linalg.norm(Y[i][TST].reshape(-1, Y.shape[-1]) - tm[i], axis=1))
            for j in range(len(te)):
                if j != i:
                    im.append(np.linalg.norm(Y[j][TST].reshape(-1, Y.shape[-1]) - tm[i], axis=1))
        v.append(eer_from_scores(np.concatenate(g), np.concatenate(im))[0])
    return float(np.mean(v)), float(np.std(v))


def residual_bases():
    A = np.array([[[W[p, s, k] / (np.sqrt((W[p, s, k] ** 2).mean()) + 1e-9) for k in range(K)] for s in range(S)] for p in range(P)])
    A = A - A.mean(-1, keepdims=True)
    sm = A.mean(axis=2, keepdims=True)                 # media da sessao
    gm = A.mean(axis=(0, 1, 2), keepdims=True)         # media global
    R = A - sm + gm
    R = R.reshape(-1, NCH, T)
    R = R / (np.abs(R).max(axis=(1, 2), keepdims=True) + 1e-9)
    return R.astype(np.float32)


def synth(alpha, alpha_s, seed, fs_div, bases, n=NP_, **kw):
    rng = np.random.default_rng(seed)
    people, _ = popgen.sample_people_realistic(n, alpha, rng)
    Wn = np.empty((n, S, K, NCH, T), dtype=np.float32)
    for p, per in enumerate(people):
        sh = popgen.session_shifts(S, alpha_s, rng)
        for s in range(S):
            ps = per.shifted(sh[s])
            for k in range(K):
                Wn[p, s, k] = popgen.render(bases[rng.integers(len(bases))], ps, rng, **kw)
    if fs_div > 1:
        Wn = decimate_aa(Wn.astype(float), fs_div)
    return build(Wn, FS / fs_div)


if __name__ == "__main__":
    t0 = time.time()
    R = residual_bases()
    np.save("dados/bases_residuais.npy", R)
    bases = list(R)
    out = {}
    real = {}
    splits = [np.random.default_rng(100 + r).permutation(NP_) for r in range(20)]
    for div, name in ((1, "1000Hz"), (8, "125Hz")):
        Wd = decimate_aa(W.astype(float), div) if div > 1 else W.astype(float)
        Xr = build(Wd, FS / div)
        real[name] = {"varcomp": varcomp(Xr).tolist(), "eer": lda_eer(Xr, splits)}
        print(f"REAL {name}: variancia pessoa/sessao/batida = {np.round(varcomp(Xr),3)} | EER LDA = {real[name]['eer'][0]:.3f} +-{real[name]['eer'][1]:.3f}", flush=True)
    out["real"] = real

    # grade: (alpha, alpha_s); ajuste so nas proporcoes de variancia (ambas as taxas)
    best, grid = None, []
    for alpha in (0.15, 0.25, 0.4, 0.6, 0.9):
        for alpha_s in (0.1, 0.25, 0.5, 0.8, 1.2):
            loss, vcs = 0.0, {}
            for div, name in ((1, "1000Hz"), (8, "125Hz")):
                vs = np.mean([varcomp(synth(alpha, alpha_s, sd, div, bases)) for sd in range(2)], axis=0)
                vcs[name] = vs.tolist()
                loss += float(np.sum((np.log(vs + 1e-6) - np.log(np.array(real[name]["varcomp"]) + 1e-6)) ** 2))
            grid.append({"alpha": alpha, "alpha_s": alpha_s, "loss": loss, "varcomp": vcs})
            if best is None or loss < best["loss"]:
                best = grid[-1]
            print(f"  alpha={alpha:4.2f} alpha_s={alpha_s:4.2f}: perda={loss:.3f}", flush=True)
    out["grade"] = grid
    out["melhor"] = best
    print("\nMELHOR:", best["alpha"], best["alpha_s"], "perda", round(best["loss"], 3))

    # validacao: EER previsto (nao usado no ajuste) x EER real
    val = {}
    for div, name in ((1, "1000Hz"), (8, "125Hz")):
        e = [lda_eer(synth(best["alpha"], best["alpha_s"], 50 + sd, div, bases), splits[:10]) for sd in range(3)]
        val[name] = {"eer_sintetico": float(np.mean([x[0] for x in e])), "dp": float(np.mean([x[1] for x in e])), "eer_real": real[name]["eer"][0]}
        print(f"VALIDACAO {name}: EER sintetico (calibrado so em variancia) = {val[name]['eer_sintetico']:.3f}  |  EER real = {val[name]['eer_real']:.3f}", flush=True)
    out["validacao"] = val
    json.dump(out, open("resultados/calibracao.json", "w", encoding="utf-8"), indent=1, default=float)
    print(f"\ntotal {time.time()-t0:.0f}s -> resultados/calibracao.json")
