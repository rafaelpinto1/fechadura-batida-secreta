"""TENTATIVAS COM OS DADOS REAIS (R): o que um impostor consegue com 1, 3 e 5 tentativas?

Par a par (vitima i, impostor j): a LDA e aprendida nas outras 13 pessoas; o modelo de i vem das sessoes 1 e 2 (20 batidas).
Uma tentativa = m batidas da mesma sessao (m = 1 ou 6); pontuacao = media das distancias ao modelo (como no Algoritmo 1).
Limiar de cada vitima: o que rejeita FRR_ALVO das tentativas dela mesma nas sessoes 3 a 10 (escolhido no proprio teste: otimista).
Impostor: k tentativas, cada uma em uma sessao diferente dele; aceito se alguma passar.
Os pares sao separados em MESMO DIA de gravacao (controla o efeito do dia) e DIAS DIFERENTES.
Tambem: EER por tentativa (m = 1, 2, 3, 6) com todos os pares de cada grupo juntos.
"""
import json

import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis

from calibrate import f_mel
from verify import eer_from_scores

Z = np.load("dados/janelas_reais.npz")
W, FS = Z["W"].astype(float), float(Z["fs"])
P, S, K = W.shape[:3]
ENR, TST = [0, 1], list(range(2, 10))
datas = json.load(open("resultados/_datas_gravacoes.json"))
dia = {p - 1: dt[:10] for p, s, dt, *_ in datas if s == 1}
F = np.array([[[f_mel(W[p, s, k], FS) for k in range(K)] for s in range(S)] for p in range(P)])
rng = np.random.default_rng(0)
NDRAW = 300
out = {}


def attempt_scores(D, m, n):
    """D[s, k] = distancia de cada batida de teste ao modelo. Sorteia n tentativas: sessao aleatoria, m batidas dela."""
    ss = rng.integers(0, D.shape[0], n)
    return np.array([D[s, rng.choice(D.shape[1], m, replace=False)].mean() for s in ss]), ss


def k_attempts(D, m, k, thr, n):
    """Fracao de n ensaios em que alguma de k tentativas (sessoes diferentes) passa no limiar."""
    ok = 0
    for _ in range(n):
        ss = rng.choice(D.shape[0], k, replace=False)
        ok += any(D[s, rng.choice(D.shape[1], m, replace=False)].mean() <= thr for s in ss)
    return ok / n


pairs = {}
for i in range(P):
    for j in range(i + 1, P):
        tr = [q for q in range(P) if q not in (i, j)]
        Zf = F[tr].reshape(-1, 68); y = np.repeat(np.arange(len(tr)), S * K)
        mu, sd = Zf.mean(0), Zf.std(0) + 1e-9
        lda = LinearDiscriminantAnalysis(n_components=min(14, len(tr) - 1), solver="eigen", shrinkage=0.3).fit((Zf - mu) / sd, y)
        Y = {q: lda.transform((F[q].reshape(-1, 68) - mu) / sd).reshape(S, K, -1) for q in (i, j)}
        for a, b in ((i, j), (j, i)):
            tm = Y[a][ENR].reshape(-1, Y[a].shape[-1]).mean(0)
            pairs[(a, b)] = (np.linalg.norm(Y[a][TST] - tm, axis=-1), np.linalg.norm(Y[b][TST] - tm, axis=-1))   # (genuinas[s,k], impostoras[s,k])
same = [pq for pq in pairs if dia[pq[0]] == dia[pq[1]]]
diff = [pq for pq in pairs if dia[pq[0]] != dia[pq[1]]]
print(f"pares ordenados: mesmo dia {len(same)} | dias diferentes {len(diff)}")

for frr_alvo in (0.10, 0.05):
    key = f"FRR_alvo_{int(frr_alvo * 100)}pct"
    out[key] = {}
    print(f"\n== Limiar por vitima com FRR alvo de {frr_alvo:.0%} ==")
    print(f"{'grupo':16s} {'m':>2s} | FAR com k = 1, 3, 5 tentativas (media dos pares) | pares com FAR(k=5) > 50%")
    for gname, group in (("mesmo dia", same), ("dias diferentes", diff)):
        for m in (1, 6):
            far = {1: [], 3: [], 5: []}
            for pq in group:
                G, I = pairs[pq]
                g, _ = attempt_scores(G, m, NDRAW)
                thr = np.quantile(g, 1 - frr_alvo)
                for k in far:
                    far[k].append(k_attempts(I, m, k, thr, NDRAW))
            r = {f"k{k}": {"media": float(np.mean(v)), "mediana": float(np.median(v)), "max": float(np.max(v))} for k, v in far.items()}
            r["pares_com_FAR_k5_acima_de_50pct"] = float(np.mean(np.array(far[5]) > 0.5))
            out[key][f"{gname}_m{m}"] = r
            print(f"{gname:16s} {m:2d} | {r['k1']['media']:.3f}  {r['k3']['media']:.3f}  {r['k5']['media']:.3f} (medianas {r['k1']['mediana']:.2f} {r['k3']['mediana']:.2f} {r['k5']['mediana']:.2f}) | {r['pares_com_FAR_k5_acima_de_50pct']:.2f}", flush=True)

print("\n== EER por tentativa, todos os pares do grupo juntos (limiar unico) ==")
out["eer_por_tentativa"] = {}
for gname, group in (("mesmo dia", same), ("dias diferentes", diff), ("todos", list(pairs))):
    row = {}
    for m in (1, 2, 3, 6):
        g = np.concatenate([attempt_scores(pairs[pq][0], m, 120)[0] for pq in group])
        im = np.concatenate([attempt_scores(pairs[pq][1], m, 120)[0] for pq in group])
        row[f"m{m}"] = float(eer_from_scores(g, im)[0])
    out["eer_por_tentativa"][gname] = row
    print(f"  {gname:16s}: " + " | ".join(f"m={m[1:]}: {v:.3f}" for m, v in row.items()), flush=True)

json.dump(out, open("resultados/exp_tentativas_real.json", "w", encoding="utf-8"), indent=1)
print("-> resultados/exp_tentativas_real.json")
