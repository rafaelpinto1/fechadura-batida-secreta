"""POPULACAO SIMULADA (S): escala, parentes, tentativas e ritmo. Uso: py exp_populacao.py dados/pop10k_1000Hz.npz

Substitui exp_scale.py e exp_attacks.py no texto (01/12/2026). Correcoes em relacao a eles:
  - "mesma familia" comparava qualquer par de pessoas SEM familia (rotulo -1 igual), ou seja, pares aleatorios. Agora so
    pares que de fato pertencem a mesma familia, e os quase gemeos a parte;
  - "k tentativas" usava k pessoas diferentes, uma tentativa cada. Agora ha os dois casos: o MESMO impostor tentando k
    vezes (tentativas correlacionadas) e k pessoas diferentes;
  - a "repeticao de gravacao" saiu: com reproducao perfeita o resultado e 1 - FRR por construcao, e o resto era premissa.
O gerador (popgen.py) foi ancorado no EER entre pessoas reais gravadas no mesmo dia (0,26; ver exp_ocasiao.py), com
alpha = 1,6 e alpha_s = 1,0. Tudo aqui mede o que o gerador assume; nao e previsao independente.
"""
import json
import sys

import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

import popgen
import rhythm
from verify import eer_from_scores

d = np.load(sys.argv[1]); X = d["X"]; fam = d["fam"]; alpha = float(d["alpha"])
N0 = len(X)


def twins_of(n, alpha, seed=12345, a_size=0.55, p_family=0.18, fam_mean=3.0, w_family=0.7, p_twin=0.01):
    """Repete a sequencia de sorteios de popgen.sample_people_realistic so para recuperar quem e quase gemeo de quem."""
    rng = np.random.default_rng(seed)
    dd = len(popgen.MU0)
    rng.standard_normal((n, 1)); rng.standard_normal((n, dd))
    fam_ = -np.ones(n, dtype=int)
    idx = rng.permutation(n)[: int(n * p_family)]
    i = gid = 0
    while i < len(idx):
        sz = max(2, int(rng.poisson(fam_mean - 1)) + 1)
        fam_[idx[i:i + sz]] = gid; gid += 1; i += sz
    for g in range(gid):
        rng.standard_normal(dd)
    tw = rng.permutation(n)[: int(n * p_twin)]
    pairs = []
    for t in tw:
        src = int(rng.integers(0, n))
        if src != t:
            pairs.append((int(t), src))
    return fam_, pairs


fam_chk, twin_pairs = twins_of(N0, alpha)
assert np.array_equal(fam_chk, fam), "a sequencia de sorteios nao bate com a populacao salva"
ok = np.isfinite(X).all(axis=(1, 2, 3))
print(f"pessoas descartadas por instabilidade numerica do gerador: {(~ok).sum()} de {N0}")
orig = np.where(ok)[0]; X = X[ok]; fam = fam[ok]
N, S, K, D = X.shape
pos = {int(o): i for i, o in enumerate(orig)}
rng = np.random.default_rng(1)
perm = rng.permutation(N); tr, te = perm[:2000], perm[2000:]
Z = X[tr].reshape(-1, D); mu, sd = Z.mean(0), Z.std(0) + 1e-9
lda = LinearDiscriminantAnalysis(n_components=14, solver="eigen", shrinkage=0.3).fit((Z - mu) / sd, np.repeat(np.arange(len(tr)), S * K))
Y = lda.transform((X[te].reshape(-1, D) - mu) / sd).reshape(len(te), S, K, -1).astype(np.float32)
n = len(te); q = Y.shape[-1]
T = Y[:, :2].reshape(n, -1, q).mean(1)
te_pos = {int(p): i for i, p in enumerate(te)}
famt = fam[te]
G = np.linalg.norm(Y[:, 2:] - T[:, None, None], axis=-1)                    # n, 8 sessoes, 6 batidas (genuinas)
gen = G.ravel()
NI = 300
J = np.stack([rng.choice(np.delete(np.arange(n), i), NI, replace=False) for i in range(n)])
imp = np.stack([np.linalg.norm(Y[J[i], rng.integers(2, S, NI), rng.integers(0, K, NI)] - T[i], axis=-1) for i in range(n)])
eer, thr = eer_from_scores(gen, imp.ravel())
out = {"alpha": alpha, "alpha_s": float(d["alpha_s"]), "n_treino": len(tr), "n_teste": n, "eer": float(eer),
       "frr_no_limiar": float((gen > thr).mean()), "far_no_limiar": float((imp <= thr).mean())}
print(f"teste em {n} pessoas (LDA aprendida em {len(tr)}): EER = {eer:.3f}")

# pontos de operacao
out["operacao"] = {}
for qf in (0.01, 0.05, 0.10):
    out["operacao"][f"FAR_com_FRR_{qf:g}"] = float((imp <= np.quantile(gen, 1 - qf)).mean())
for qa in (0.01, 0.001):
    out["operacao"][f"FRR_com_FAR_{qa:g}"] = float((gen > np.quantile(imp.ravel(), qa)).mean())
print("pontos de operacao:", {k: round(v, 3) for k, v in out["operacao"].items()})

# EER por tamanho do grupo de teste (verificacao 1:1: nao deve depender de N; serve de checagem)
out["por_tamanho"] = {}
for m in (5, 15, 50, 150, 500, 1500, n):
    es = []
    for _ in range(20 if m <= 150 else (5 if m < n else 1)):
        sub = rng.choice(n, m, replace=False)
        g = G[sub].ravel()
        im = np.concatenate([np.linalg.norm(Y[rng.choice(sub[sub != i], min(NI, m - 1)), rng.integers(2, S, min(NI, m - 1)), rng.integers(0, K, min(NI, m - 1))] - T[i], axis=-1) for i in sub])
        es.append(eer_from_scores(g, im)[0])
    out["por_tamanho"][str(m)] = {"eer": float(np.mean(es)), "dp": float(np.std(es))}
    print(f"  {m:5d} pessoas de teste: EER = {np.mean(es):.3f} (dp {np.std(es):.3f})", flush=True)

# parentes de verdade e quase gemeos (no limiar global do EER)
fam_scores = []
for g in np.unique(famt[famt >= 0]):
    mem = np.where(famt == g)[0]
    for i in mem:
        for j in mem:
            if i != j:
                fam_scores.append(np.linalg.norm(Y[j, 2:].reshape(-1, q) - T[i], axis=-1))
tw_scores = []
for t, s in twin_pairs:
    if t in pos and s in pos and pos[t] in te_pos and pos[s] in te_pos:
        a, b = te_pos[pos[t]], te_pos[pos[s]]
        tw_scores += [np.linalg.norm(Y[b, 2:].reshape(-1, q) - T[a], axis=-1), np.linalg.norm(Y[a, 2:].reshape(-1, q) - T[b], axis=-1)]
out["parentes"] = {"far_mesma_familia": float((np.concatenate(fam_scores) <= thr).mean()), "pares_ordenados_familia": len(fam_scores),
                   "far_quase_gemeos": float((np.concatenate(tw_scores) <= thr).mean()) if tw_scores else None, "pares_ordenados_gemeos": len(tw_scores)}
print("parentes:", out["parentes"])

# o mais parecido entre M candidatos (pior caso): FAR por batida no limiar do EER
out["mais_parecido_entre_M"] = {}
for M in (1, 10, 100, 1000, n - 1):
    hits = []
    for i in range(0, n, 4):
        js = rng.choice(np.delete(np.arange(n), i), M, replace=False)
        best = js[np.argmin(np.linalg.norm(T[js] - T[i], axis=1))]
        hits.append((np.linalg.norm(Y[best, 2:].reshape(-1, q) - T[i], axis=-1) <= thr).mean())
    out["mais_parecido_entre_M"][str(M)] = float(np.mean(hits))
    print(f"  o mais parecido entre {M:5d} candidatos: FAR por batida = {np.mean(hits):.3f}", flush=True)

# tentativas: mesmo impostor (k sessoes diferentes dele) x k pessoas diferentes; por batida (m=1) e por tentativa de 6 batidas (m=6)
out["tentativas"] = {}
G6 = G.mean(-1)                                                                # n, 8  (tentativa = as 6 batidas de uma sessao)
sub = rng.choice(n, 3000, replace=False)
I6 = np.stack([np.linalg.norm(Y[J[i][:60], 2:] - T[i], axis=-1).mean(-1) for i in sub])          # 3000, 60 impostores, 8 sessoes
I1 = np.stack([np.linalg.norm(Y[J[i][:60], 2:, 0] - T[i], axis=-1) for i in sub])                # idem, uma batida por sessao
for m, gg, II in ((1, G[sub][:, :, 0].ravel(), I1), (6, G6[sub].ravel(), I6)):
    e_m, thr_m = eer_from_scores(gg, II[:, :, 0].ravel())
    for lname, t in (("limiar_EER", thr_m), ("limiar_FRR10", np.quantile(gg, 0.90))):
        row = {"eer": float(e_m), "frr": float((gg > t).mean())}
        for k in (1, 3, 5, 8):
            row[f"mesmo_impostor_k{k}"] = float((II[:, :, :k].min(-1) <= t).mean())               # k sessoes do mesmo impostor
            row[f"pessoas_diferentes_k{k}"] = float((II[:, :k, 0].min(-1) <= t).mean())            # k impostores, uma tentativa cada
        out["tentativas"][f"m{m}_{lname}"] = row
        print(f"  m={m} {lname}: EER {e_m:.3f} FRR {row['frr']:.3f} | mesmo impostor k=1,3,5,8: " + " ".join(f"{row[f'mesmo_impostor_k{k}']:.3f}" for k in (1, 3, 5, 8))
              + " | pessoas diferentes: " + " ".join(f"{row[f'pessoas_diferentes_k{k}']:.3f}" for k in (1, 3, 5, 8)), flush=True)

# ritmo (modelo de rhythm.py: tudo premissa) e fusao sob independencia
out["ritmo"] = {}
gv, iv = G6.ravel(), I6[:, :, 0].ravel()                                          # vibracao por tentativa de 6 batidas
fz = lambda a, g_: (a - g_.mean()) / g_.std()
for sd_att in (0.0, 0.05, 0.1, 0.2, 0.4):
    g, ze, inf = rhythm.attempts(3000, 6, 1, sd_att, np.random.default_rng(7))
    e_ze, t_ze = eer_from_scores(g, ze); e_inf = eer_from_scores(g, inf)[0]
    m_ = min(len(g), len(gv), len(iv))
    gF = fz(g[:m_], g) + fz(rng.choice(gv, m_), gv)
    iF = fz(inf[:m_], g) + fz(rng.choice(iv, m_), gv)
    out["ritmo"][str(sd_att)] = {"eer_ingenuo": float(e_ze), "eer_ouvinte": float(e_inf), "far_ouvinte_no_limiar_do_ingenuo": float((inf <= t_ze).mean()),
                                 "eer_fusao_ouvinte_independencia": float(eer_from_scores(gF, iF)[0])}
    r = out["ritmo"][str(sd_att)]
    print(f"  ritmo, erro do ouvinte {sd_att}: EER ingenuo {r['eer_ingenuo']:.3f} | ouvinte {r['eer_ouvinte']:.3f} | FAR do ouvinte no limiar do ingenuo {r['far_ouvinte_no_limiar_do_ingenuo']:.3f} | fusao (independencia) {r['eer_fusao_ouvinte_independencia']:.3f}", flush=True)
json.dump(out, open("resultados/exp_populacao.json", "w", encoding="utf-8"), indent=1, default=float)
print("-> resultados/exp_populacao.json")
