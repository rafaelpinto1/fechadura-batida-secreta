# APOSENTADO em 01/12/2026: 'mesma familia' comparava pares sem familia (rotulo -1). Use exp_populacao.py.
"""EER em funcao do numero de pessoas, com populacao simulada calibrada. Uso: py exp_scale.py cache.npz saida.json
Protocolo: LDA treinada em Ntr pessoas de treino; teste em pessoas DISJUNTAS; cadastro nas sessoes 0-1; teste nas 2..S-1.
Impostores: aleatorios (zero-effort), mesma familia, quase-gemeos (maior similaridade de modelo), e o 'melhor vizinho' (pior caso)."""
import sys, json, numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from verify import eer_from_scores

d = np.load(sys.argv[1]); X = d["X"]; fam = d["fam"]
ok = np.isfinite(X).all(axis=(1,2,3)); print(f"pessoas com instabilidade numerica descartadas: {(~ok).sum()} de {len(ok)}"); X = X[ok]; fam = fam[ok]
N, S, K, D = X.shape
rng = np.random.default_rng(0)
out = {"alpha": float(d["alpha"]), "alpha_s": float(d["alpha_s"]), "div": int(d["div"]), "N": N, "niveis": {}}

def run(n_tr, n_te, nimp=300):
    perm = rng.permutation(N); tr, te = perm[:n_tr], perm[n_tr:n_tr + n_te]
    Z = X[tr].reshape(-1, D); y = np.repeat(np.arange(n_tr), S * K)
    mu, sd = Z.mean(0), Z.std(0) + 1e-9
    lda = LinearDiscriminantAnalysis(n_components=min(14, n_tr - 1), solver="eigen", shrinkage=0.3).fit((Z - mu) / sd, y)
    Y = lda.transform((X[te].reshape(-1, D) - mu) / sd).reshape(n_te, S, K, -1)
    T = Y[:, :2].reshape(n_te, -1, Y.shape[-1]).mean(1)
    G = np.linalg.norm(Y[:, 2:] - T[:, None, None, :], axis=-1).reshape(n_te, -1)       # n_te x (S-2)*K
    gen = G.ravel()
    imp, imp_fam, imp_nn = [], [], []
    idx = np.arange(n_te)
    for i in range(n_te):
        js = rng.choice(idx[idx != i], size=min(nimp, n_te - 1), replace=False)
        kk = rng.integers(2, S, len(js)); kb = rng.integers(0, K, len(js))
        imp.append(np.linalg.norm(Y[js, kk, kb] - T[i], axis=-1))
        same = [j for j in js if fam[te[j]] == fam[te[i]]]
        if same:
            imp_fam.append(np.linalg.norm(Y[same, 3, 0] - T[i], axis=-1))
        # pior caso: impostor com modelo mais proximo (de toda a populacao de teste); usa todas as suas batidas de teste
        dm = np.linalg.norm(T - T[i], axis=1); dm[i] = 1e9
        j = int(np.argmin(dm)); imp_nn.append(np.linalg.norm(Y[j, 2:].reshape(-1, Y.shape[-1]) - T[i], axis=-1))
    imp = np.concatenate(imp)
    eer, thr = eer_from_scores(gen, imp)
    r = {"n_treino": n_tr, "n_teste": n_te, "eer": float(eer)}
    r["frr_no_limiar"] = float((gen > thr).mean())
    if imp_fam: r["far_mesma_familia"] = float((np.concatenate(imp_fam) <= thr).mean()); r["n_pares_familia"] = int(sum(len(a) for a in imp_fam))
    r["far_vizinho_mais_proximo"] = float((np.concatenate(imp_nn) <= thr).mean())
    # FAR a FRR fixa de 1%, 5%
    for q in (0.01, 0.05):
        t = np.quantile(gen, 1 - q); r[f"far_em_frr{int(q*100)}pct"] = float((imp <= t).mean())
    return r

tr_n = min(2000, N // 3)
for n_te in [5, 15, 50, 150, 500, 1500, 3000, N - tr_n]:
    if n_te + tr_n > N: continue
    reps = [run(tr_n, n_te) for _ in range(3 if n_te < 1500 else 1)]
    r = {k: float(np.mean([x[k] for x in reps if k in x])) for k in reps[0] if isinstance(reps[0][k], float)}
    r["n_teste"] = n_te; r["rep"] = len(reps)
    out["niveis"][str(n_te)] = r
    print(f"teste={n_te:5d} (treino {tr_n}) EER={r['eer']:.3f} FRR@lim={r['frr_no_limiar']:.3f} FAR fam={r.get('far_mesma_familia',float('nan')):.3f} FAR vizinho={r['far_vizinho_mais_proximo']:.3f} FAR@FRR1%={r['far_em_frr1pct']:.3f}", flush=True)
json.dump(out, open(sys.argv[2], "w"), indent=1)
