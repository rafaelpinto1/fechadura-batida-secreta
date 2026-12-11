"""TESTES DE VALIDADE COM OS DADOS REAIS (R): o que o EER da vibracao esta medindo?

1) Confusao pessoa x ocasiao de gravacao. O artigo da base nao diz que as 10 sessoes de cada pessoa foram em dias diferentes.
   Se cada pessoa gravou tudo de uma vez, "pessoa" se confunde com "condicao daquele dia" (ruido do ambiente, estado da mesa).
   Teste: rodar O MESMO protocolo (mesmas caracteristicas, LDA em outras pessoas, cadastro nas sessoes 1-2, teste nas 3-10) em
   janelas SEM batida, tiradas do trecho silencioso antes da primeira batida de cada gravacao. Se o fundo sozinho "reconhecer"
   a pessoa (EER bem abaixo de 0,5), parte do EER das batidas pode vir da ocasiao, e nao de quem bate.
2) De onde vem a identidade no pipeline com LDA: todas as caracteristicas, so o espectro por canal, so a razao entre canais,
   e o espectro sem as bandas abaixo de 20 Hz (onde fica a oscilacao lenta da mesa).
3) Modelo so do usuario (sem LDA, sem outras pessoas): caracteristicas padronizadas pelo desvio do PROPRIO cadastro.
"""
import json

import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

from calibrate import f_mel
from sigutil import decimate_aa
from verify import eer_from_scores

Z = np.load("dados/janelas_reais.npz")
W, RU, FS = Z["W"].astype(float), Z["ruido"].astype(float), float(Z["fs"])
P, S, K = W.shape[:3]
ENR, TST = [0, 1], list(range(2, 10))
NREP = 20
splits = [np.random.default_rng(100 + r).permutation(P) for r in range(NREP)]
out = {}


def feats(A, fs):
    """A[p,s,j,ch,T] (pode ter NaN em janelas ausentes) -> F[p,s,j,d] com NaN nas ausentes."""
    F = np.full(A.shape[:3] + (68,), np.nan)
    for p in range(A.shape[0]):
        for s in range(A.shape[1]):
            for j in range(A.shape[2]):
                if np.isfinite(A[p, s, j]).all():
                    F[p, s, j] = f_mel(A[p, s, j], fs)
    return F


def eer_lda(F, cols=None, n_comp=14):
    """Mesmo protocolo do exp02, tolerando janelas ausentes. Devolve (media, dp, [p2.5, p97.5]) do EER nas divisoes."""
    X = F if cols is None else F[..., cols]
    d = X.shape[-1]
    v = []
    for sp in splits:
        tr, te = sp[:10], sp[10:]
        Ztr = X[tr].reshape(len(tr), -1, d)
        y = np.repeat(np.arange(len(tr)), Ztr.shape[1])
        Zf = Ztr.reshape(-1, d); ok = np.isfinite(Zf).all(1)
        mu, sd = Zf[ok].mean(0), Zf[ok].std(0) + 1e-9
        lda = LinearDiscriminantAnalysis(n_components=min(n_comp, len(tr) - 1, d), solver="eigen", shrinkage=0.3).fit((Zf[ok] - mu) / sd, y[ok])
        gen, imp = [], []
        proj = {}
        for i in te:
            A = X[i].reshape(S, -1, d)
            Y = np.full(A.shape[:2] + (lda.scalings_.shape[1] if False else min(n_comp, len(tr) - 1, d),), np.nan)
            m = np.isfinite(A).all(-1)
            Y[m] = lda.transform((A[m] - mu) / sd)
            proj[i] = Y
        for i in te:
            tm = np.nanmean(proj[i][ENR].reshape(-1, proj[i].shape[-1]), axis=0)
            for j in te:
                T = proj[j][TST].reshape(-1, proj[j].shape[-1]); T = T[np.isfinite(T).all(1)]
                dist = np.linalg.norm(T - tm, axis=1)
                (gen if j == i else imp).append(dist)
        v.append(eer_from_scores(np.concatenate(gen), np.concatenate(imp))[0])
    v = np.array(v)
    return {"eer": float(v.mean()), "dp": float(v.std()), "faixa": [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]}


def show(name, r):
    print(f"  {name:62s} EER={r['eer']:.3f} +-{r['dp']:.3f}  faixa=[{r['faixa'][0]:.3f},{r['faixa'][1]:.3f}]", flush=True)


print("== 1. Confusao pessoa x ocasiao: mesmo protocolo em janelas SEM batida (antes da primeira batida de cada gravacao) ==")
print(f"   janelas de fundo validas: {int(np.isfinite(RU[..., 0, 0]).sum())} de {RU.shape[0] * RU.shape[1] * RU.shape[2]}")
out["confusao"] = {}
for rate in (1000, 250):
    f = int(1000 // rate)
    Wd = decimate_aa(W, f) if f > 1 else W
    Rd = np.full(RU.shape[:4] + (Wd.shape[-1],), np.nan)
    m = np.isfinite(RU).all(axis=(-1, -2))
    Rd[m] = decimate_aa(RU[m], f) if f > 1 else RU[m]
    Fk, Fb = feats(Wd, FS / f), feats(Rd, FS / f)
    r = eer_lda(Fk); out["confusao"][f"{rate}Hz_batidas"] = r; show(f"{rate} Hz, batidas (referencia)", r)
    r = eer_lda(Fb); out["confusao"][f"{rate}Hz_fundo"] = r; show(f"{rate} Hz, so fundo, todas as caracteristicas", r)
    r = eer_lda(Fb, cols=list(range(64))); out["confusao"][f"{rate}Hz_fundo_espectro"] = r; show(f"{rate} Hz, so fundo, so espectro por canal", r)
    r = eer_lda(Fb, cols=list(range(64, 68))); out["confusao"][f"{rate}Hz_fundo_canais"] = r; show(f"{rate} Hz, so fundo, so razao entre canais", r)
    if rate == 1000:
        F1k = Fk

print("\n== 2. De onde vem a identidade no pipeline com LDA (1 kHz, batidas) ==")
edges = np.geomspace(8.0, FS / 2 * 0.95, 17)
hi = [c * 16 + b for c in range(4) for b in range(16) if edges[b] >= 20.0]           # bandas que comecam em 20 Hz ou mais
lo = [c * 16 + b for c in range(4) for b in range(16) if edges[b + 1] <= 60.0]       # bandas ate 60 Hz
out["ablacao_lda"] = {}
for name, cols in (("todas (espectro + razao entre canais)", None), ("so espectro por canal (64)", list(range(64))), ("so razao entre canais (4)", list(range(64, 68))),
                   (f"espectro so das bandas >= 20 Hz ({len(hi)}) + razao", hi + list(range(64, 68))), (f"espectro so das bandas ate 60 Hz ({len(lo)}) + razao", lo + list(range(64, 68))),
                   ("1 canal: espectro do canal 1 (16)", list(range(16))), ("2 canais: espectro dos canais 1 e 2 + razao entre eles (aprox.)", list(range(32)))):
    r = eer_lda(F1k, cols=cols); out["ablacao_lda"][name] = r; show(name, r)

print("\n== 3. Modelo so do usuario (sem outras pessoas): distancia padronizada pelo desvio do PROPRIO cadastro ==")
out["so_usuario"] = {}
for rate in (1000, 250, 125):
    f = int(1000 // rate)
    Wd = decimate_aa(W, f) if f > 1 else W
    F = feats(Wd, FS / f)
    v = []
    for sp in splits:
        te = sp[10:]
        gen, imp = [], []
        for i in te:
            E = F[i][ENR].reshape(-1, 68); tm, sg = E.mean(0), E.std(0) + 1e-6
            for j in te:
                dist = np.sqrt((((F[j][TST].reshape(-1, 68) - tm) / sg) ** 2).mean(1))
                (gen if j == i else imp).append(dist)
        v.append(eer_from_scores(np.concatenate(gen), np.concatenate(imp))[0])
    v = np.array(v); r = {"eer": float(v.mean()), "dp": float(v.std()), "faixa": [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]}
    out["so_usuario"][f"{rate}Hz"] = r; show(f"{rate} Hz, log-mel16 + razao, media e desvio do proprio cadastro (20 batidas)", r)

json.dump(out, open("resultados/exp_validade_real.json", "w", encoding="utf-8"), indent=1)
print("-> resultados/exp_validade_real.json")
