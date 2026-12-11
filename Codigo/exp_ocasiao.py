"""PESSOA x OCASIAO DE GRAVACAO na base publica (R).

Fatos lidos dos cabecalhos dos arquivos .xdf (campo datetime): as 10 "sessoes" de batida de cada pessoa foram gravadas em
sequencia, em 8 a 10 minutos; pessoas diferentes foram gravadas em horarios ou dias diferentes (27/10 a 05/11/2025).
Logo (a) cadastro e teste sao do mesmo dia e (b) "pessoa" se confunde com "ocasiao".

Analise par a par: para cada par (vitima i, impostor j), a LDA e aprendida nas outras 13 pessoas; EER do par = batidas de
teste de i contra as de j, ambas comparadas ao modelo de i. Media dos pares gravados no MESMO DIA contra pares de DIAS
DIFERENTES, para as batidas e para janelas so de fundo (antes da primeira batida). Se o fundo separa pares de dias diferentes
mas nao os do mesmo dia, e as batidas separam os dois grupos, a separacao das batidas nao se explica so pelo dia.
"""
import json

import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

from calibrate import f_mel
from verify import eer_from_scores

Z = np.load("dados/janelas_reais.npz")
W, RU, FS = Z["W"].astype(float), Z["ruido"].astype(float), float(Z["fs"])
P, S, K = W.shape[:3]
ENR, TST = [0, 1], list(range(2, 10))
datas = json.load(open("resultados/_datas_gravacoes.json"))
dia = {}; hora = {}; dur = {}
for p, s, dt, *_ in datas:
    if s == 1:
        dia[p - 1] = dt[:10]; hora[p - 1] = int(dt[11:13]) * 60 + int(dt[14:16])
    if s == 10:
        dur[p - 1] = (int(dt[11:13]) * 60 + int(dt[14:16])) - hora[p - 1]
print("dia de cada pessoa:", {p + 1: dia[p] for p in range(P)})
print("minutos entre a 1a e a 10a sessao de batida:", {p + 1: dur[p] for p in range(P)})


def feats(A):
    F = np.full(A.shape[:3] + (68,), np.nan)
    for p in range(A.shape[0]):
        for s in range(A.shape[1]):
            for j in range(A.shape[2]):
                if np.isfinite(A[p, s, j]).all():
                    F[p, s, j] = f_mel(A[p, s, j], FS)
    return F


def pairwise(F):
    d = F.shape[-1]
    E = np.full((P, P), np.nan)
    for i in range(P):
        for j in range(i + 1, P):
            tr = [q for q in range(P) if q not in (i, j)]
            Zf = F[tr].reshape(-1, d); y = np.repeat(np.arange(len(tr)), F.shape[1] * F.shape[2]); ok = np.isfinite(Zf).all(1)
            mu, sd = Zf[ok].mean(0), Zf[ok].std(0) + 1e-9
            lda = LinearDiscriminantAnalysis(n_components=min(14, len(tr) - 1), solver="eigen", shrinkage=0.3).fit((Zf[ok] - mu) / sd, y[ok])
            Y = {}
            for q in (i, j):
                A = F[q].reshape(-1, d); m = np.isfinite(A).all(1)
                T = np.full((len(A), lda.transform(((A[m] - mu) / sd)[:1]).shape[1]), np.nan); T[m] = lda.transform((A[m] - mu) / sd)
                Y[q] = T.reshape(F.shape[1], F.shape[2], -1)
            for a, b in ((i, j), (j, i)):
                tm = np.nanmean(Y[a][ENR].reshape(-1, Y[a].shape[-1]), axis=0)
                g = Y[a][TST].reshape(-1, Y[a].shape[-1]); g = np.linalg.norm(g[np.isfinite(g).all(1)] - tm, axis=1)
                im = Y[b][TST].reshape(-1, Y[b].shape[-1]); im = np.linalg.norm(im[np.isfinite(im).all(1)] - tm, axis=1)
                E[a, b] = eer_from_scores(g, im)[0]
    return E


out = {"dia": {str(p + 1): dia[p] for p in range(P)}, "minutos_entre_sessao_1_e_10": {str(p + 1): dur[p] for p in range(P)}}
same = np.array([[dia[i] == dia[j] and i != j for j in range(P)] for i in range(P)])
diff = np.array([[dia[i] != dia[j] for j in range(P)] for i in range(P)])
print(f"pares ordenados no mesmo dia: {int(same.sum())} | em dias diferentes: {int(diff.sum())}")
for name, A in (("batidas", W), ("fundo", RU)):
    E = pairwise(feats(A))
    r = {"mesmo_dia": float(np.nanmean(E[same])), "dias_diferentes": float(np.nanmean(E[diff])), "todos": float(np.nanmean(E[~np.eye(P, dtype=bool)])),
         "mesmo_dia_mediana": float(np.nanmedian(E[same])), "dias_diferentes_mediana": float(np.nanmedian(E[diff])),
         "mesmo_dia_pares_com_EER_acima_de_0.3": float(np.mean(E[same] > 0.3)), "dias_diferentes_pares_com_EER_acima_de_0.3": float(np.mean(E[diff] > 0.3)),
         "matriz": np.round(E, 3).tolist()}
    out[name] = r
    print(f"{name:8s}: EER medio par a par | mesmo dia {r['mesmo_dia']:.3f} (mediana {r['mesmo_dia_mediana']:.3f}) | dias diferentes {r['dias_diferentes']:.3f} (mediana {r['dias_diferentes_mediana']:.3f}) | todos {r['todos']:.3f} | pares com EER > 0,3: {r['mesmo_dia_pares_com_EER_acima_de_0.3']:.2f} x {r['dias_diferentes_pares_com_EER_acima_de_0.3']:.2f}", flush=True)
# Teste de permutacao do efeito do dia: as pessoas sao reatribuidas ao acaso aos grupos de dia (mesmos tamanhos) e a
# diferenca entre a media dos pares do mesmo dia e a dos pares de dias diferentes e recalculada. O valor-p e a fracao das
# permutacoes com diferenca igual ou maior que a observada (os pares compartilham pessoas, por isso nao se usa um teste
# que suponha pares independentes).
def perm_test(E, n_perm=10000, seed=0):
    rng = np.random.default_rng(seed)
    lab = np.array([dia[i] for i in range(P)])
    off = ~np.eye(P, dtype=bool)
    def stat(l):
        sm = (l[:, None] == l[None, :]) & off
        return np.nanmean(E[sm]) - np.nanmean(E[~sm & off])
    obs = stat(lab)
    cnt = sum(stat(rng.permutation(lab)) >= obs for _ in range(n_perm))
    return float(obs), float((cnt + 1) / (n_perm + 1))


for name in ("batidas", "fundo"):
    E = np.array(out[name]["matriz"], dtype=float)
    obs, pv = perm_test(E)
    out[name]["diferenca_mesmo_dia_menos_dias_diferentes"] = obs; out[name]["valor_p_permutacao"] = pv
    print(f"{name}: diferenca observada {obs:.3f} | valor-p (10.000 permutacoes das pessoas entre os dias) = {pv:.4f}", flush=True)

# So as bandas altas (a partir de 150 Hz), onde a batida decai em ~0,2 s e um ritmo nao se sobrepoe: ha identidade ali?
edges = np.geomspace(8.0, FS / 2 * 0.95, 17)
alta = [c * 16 + k for c in range(4) for k in range(16) if edges[k] >= 150.0]
Fk = feats(W)
for name, cols in (("batidas_bandas_a_partir_de_150Hz", alta), ("batidas_bandas_ate_150Hz", [c for c in range(64) if c not in alta] + list(range(64, 68)))):
    E = pairwise(Fk[..., cols])
    out[name] = {"mesmo_dia": float(np.nanmean(E[same])), "dias_diferentes": float(np.nanmean(E[diff])), "n_caracteristicas": len(cols)}
    print(f"{name}: EER medio par a par | mesmo dia {out[name]['mesmo_dia']:.3f} | dias diferentes {out[name]['dias_diferentes']:.3f} ({len(cols)} caracteristicas)", flush=True)
json.dump(out, open("resultados/exp_ocasiao.json", "w", encoding="utf-8"), indent=1)
print("-> resultados/exp_ocasiao.json")
