# APOSENTADO em 01/12/2026: 'k tentativas' eram k pessoas diferentes; a repeticao de gravacao era 1 - FRR por construcao. Use exp_populacao.py.
"""SUITE DE ATAQUES (SIMULADA). Uso: py exp_attacks.py cache.npz saida.json
Vibracao: LDA treinada em 2000 pessoas, teste em pessoas disjuntas. Ritmo: modelo de rhythm.py (premissas de execucao e percepcao).
Ataques: zero-effort; k tentativas (bloqueio); vizinho mais proximo; repeticao de gravacao com fidelidade f; ritmo informado (ouviu a batida);
fusao ritmo+vibracao sob independencia (SUPOSICAO: a correlacao real entre ritmo e vibracao e desconhecida)."""
import sys, json, numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from verify import eer_from_scores
import rhythm

d = np.load(sys.argv[1]); X = d["X"]
ok = np.isfinite(X).all(axis=(1,2,3)); print(f"descartadas por instabilidade numerica: {(~ok).sum()} de {len(ok)}"); X = X[ok]; N, S, K, D = X.shape
rng = np.random.default_rng(1)
perm = rng.permutation(N); tr, te = perm[:2000], perm[2000:min(N, 5000)]
Z = X[tr].reshape(-1, D); mu, sd = Z.mean(0), Z.std(0) + 1e-9
lda = LinearDiscriminantAnalysis(n_components=14, solver="eigen", shrinkage=0.3).fit((Z - mu) / sd, np.repeat(np.arange(len(tr)), S * K))
Y = lda.transform((X[te].reshape(-1, D) - mu) / sd).reshape(len(te), S, K, -1)
n = len(te); T = Y[:, :2].reshape(n, -1, Y.shape[-1]).mean(1)
gen = np.linalg.norm(Y[:, 2:] - T[:, None, None], axis=-1).reshape(n, -1)
imp = np.stack([np.linalg.norm(Y[rng.integers(0, n, 400), rng.integers(2, S, 400), rng.integers(0, K, 400)] - T[i], axis=-1) for i in range(n)])
eer, thr = eer_from_scores(gen.ravel(), imp.ravel())
out = {"n_teste": n, "eer_vibracao": float(eer), "far_zero_effort": float((imp <= thr).mean()), "frr": float((gen > thr).mean())}
print(f"vibracao: EER={eer:.3f} FAR zero-effort={out['far_zero_effort']:.4f} FRR={out['frr']:.3f}")

# k tentativas: atacante aleatorio, melhor de m tentativas (bloqueio apos m)
out["k_tentativas"] = {}
for m in (1, 3, 5, 10, 50, 500):
    out["k_tentativas"][m] = float((imp[:, :m].min(axis=1) <= thr).mean()); print(f"  melhor de {m:3d} tentativas: FAR={out['k_tentativas'][m]:.4f}")

# atacante que escolhe, entre M candidatos, o que mais se parece com a vitima (ex.: parente/colega com mesma mao)
out["melhor_de_M_atacantes"] = {}
for M in (1, 10, 100, 1000):
    hits = []
    for i in range(0, n, 3):
        js = rng.integers(0, n, M); js = js[js != i]
        best = js[np.argmin(np.linalg.norm(T[js] - T[i], axis=1))]
        hits.append((np.linalg.norm(Y[best, 2:].reshape(-1, Y.shape[-1]) - T[i], axis=-1) <= thr).mean())
    out["melhor_de_M_atacantes"][M] = float(np.mean(hits)); print(f"  melhor entre {M:4d} candidatos (FAR por batida): {out['melhor_de_M_atacantes'][M]:.4f}")

# repeticao de gravacao: a batida do dono reproduzida com fidelidade f (ruido proporcional ao desvio dentro da pessoa)
wsd = (Y[:, 2:] - Y[:, 2:].mean(axis=(1, 2), keepdims=True)).reshape(-1, Y.shape[-1]).std(0)
out["replay"] = {}
for f in (0.0, 0.25, 0.5, 1.0, 2.0, 4.0):
    a = Y[:, 2:3, 0] + rng.normal(0, 1, (n, 1, Y.shape[-1])) * wsd * f
    out["replay"][f] = float((np.linalg.norm(a - T[:, None], axis=-1) <= thr).mean()); print(f"  replay fidelidade-ruido {f}: FAR={out['replay'][f]:.4f}")

# ritmo
out["ritmo"] = {}
for sd_att in (0.0, 0.05, 0.1, 0.2, 0.4):
    g, ze, inf = rhythm.attempts(3000, 6, 1, sd_att, np.random.default_rng(7))
    e_ze = eer_from_scores(g, ze)[0]; e_inf = eer_from_scores(g, inf)[0]
    t = eer_from_scores(g, ze)[1]
    r = {"eer_zero_effort": float(e_ze), "eer_informado": float(e_inf), "far_informado_no_limiar_ze": float((inf <= t).mean())}
    # fusao: z-score da distancia de cada modalidade pelo desvio dos genuinos; soma; atacante informado de ritmo tem vibracao de impostor aleatorio
    gv = gen.ravel(); iv = imp.ravel()
    fz = lambda a, g_: (a - g_.mean()) / g_.std()
    m = min(len(g), len(gv))
    gF = fz(g[:m], g) + fz(rng.choice(gv, m), gv)
    iF = fz(inf[:m], g) + fz(rng.choice(iv, m), gv)
    e_f = eer_from_scores(gF, iF)[0]
    r["eer_fusao_ritmo_informado+vibracao_aleatoria"] = float(e_f)
    out["ritmo"][sd_att] = r
    print(f"  ritmo sd_att={sd_att}: EER zero-effort={e_ze:.3f} informado={e_inf:.3f} | fusao (independencia) informado={e_f:.4f}")
json.dump(out, open(sys.argv[2], "w"), indent=1, default=float)
