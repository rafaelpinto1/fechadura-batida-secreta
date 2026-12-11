"""EXPERIMENTO 01 (DADOS REAIS, 15 pessoas): identificar/verificar a pessoa pela batida.

Dados: Hettstedt et al. 2026, Zenodo 20408458 (CC BY 4.0). Tarefa nova para a base: autenticacao por pessoa.
Protocolo: cadastro nas sessoes 0-1 (20 batidas), teste nas sessoes 2-9 (80 batidas); pessoas de validacao (limiar) e
de teste DISJUNTAS; 30 divisoes aleatorias de pessoas; IC95% = percentis das 30 divisoes.
Varreduras: familias de caracteristicas, taxa de amostragem (com e sem anti-aliasing), resolucao do ADC, janela, canais,
numero de batidas de cadastro, numero de batidas por tentativa, deriva entre sessoes.
"""
import json
import sys
import time

import numpy as np

import verify
from features import extract
from sigutil import decimate_aa, decimate_naive
from world import load_real_windows

W, FS = load_real_windows()                       # (15,10,10,4,300)
P, S, K, NCH, T = W.shape
ENR, TST = [0, 1], list(range(2, 10))
FAM = ("tempo", "bandas8", "centroide", "canais")
R = 30
out = {}


def feats(Wx, fs, fam):
    X = np.empty((P, S, K, 0))
    rows = []
    for p in range(P):
        for s in range(S):
            for k in range(K):
                rows.append(extract(Wx[p, s, k], fs, fam))
    return np.array(rows).reshape(P, S, K, -1)


def run(X, enr=ENR, tst=TST, k_enroll=None):
    eers, frr, far = [], [], []
    for r in range(R):
        e = verify.evaluate(X, enr, tst, k_enroll=k_enroll, rng=np.random.default_rng(r), boot=1, max_imp_persons=14)
        eers.append(e["eer_teste"]); frr.append(e["frr_no_limiar_val"]); far.append(e["far_no_limiar_val"])
    lo, hi = np.percentile(eers, [2.5, 97.5])
    return {"eer": float(np.mean(eers)), "ic95": [float(lo), float(hi)], "frr_val": float(np.mean(frr)), "far_val": float(np.mean(far)),
            "ident": float(verify.identification_accuracy(X, enr, tst))}


def show(name, r):
    print(f"  {name:38s} EER={r['eer']:.3f} IC95=[{r['ic95'][0]:.3f},{r['ic95'][1]:.3f}]  FRR@val={r['frr_val']:.3f} FAR@val={r['far_val']:.3f}  ident(15)={r['ident']:.3f}", flush=True)


t0 = time.time()
print("== 1. Linha de base e familias de caracteristicas (1 kHz, 300 ms, 4 canais) ==")
out["familias"] = {}
for fam in [("tempo",), ("bandas8",), ("bandas16",), ("centroide",), ("canais",), ("tempo", "bandas8"), ("tempo", "bandas8", "canais"), FAM, ("tempo", "bandas16", "centroide", "canais")]:
    r = run(feats(W, FS, fam)); out["familias"]["+".join(fam)] = r; show("+".join(fam), r)

print("\n== 2. Taxa de amostragem: com anti-aliasing x sem ==")
out["taxa"] = {}
for f in (1, 2, 4, 8):
    for aa in (True, False):
        if f == 1 and not aa:
            continue
        Wd = (decimate_aa if aa else decimate_naive)(W.astype(float), f) if f > 1 else W.astype(float)
        r = run(feats(Wd, FS / f, FAM)); key = f"{int(FS/f)}Hz_{'aa' if aa else 'sem_filtro'}"
        out["taxa"][key] = r; show(key, r)

print("\n== 3. Resolucao do ADC (18 bits nativos; reduzida com ruido de LSB do ESP32) ==")
out["adc"] = {}
from sigutil import adc
rng = np.random.default_rng(0)
FSR = 131072.0
for bits in (18, 12, 10, 8, 6, 4):
    Wq = adc(W.astype(float), bits=bits, full_scale=FSR, noise_lsb=3.0 if bits <= 12 else 0.0, rng=rng) if bits < 18 else W.astype(float)
    r = run(feats(Wq, FS, FAM)); out["adc"][f"{bits}bits"] = r; show(f"{bits} bits", r)

print("\n== 4. Janela temporal (tempo apos o pico, a partir do inicio da janela) ==")
out["janela"] = {}
for win in (60, 100, 150, 200, 300):
    r = run(feats(W[..., :win], FS, FAM)); out["janela"][f"{win}ms"] = r; show(f"{win} ms", r)

print("\n== 5. Numero de canais (sensores) ==")
out["canais"] = {}
for chs in ([0], [1], [0, 1], [0, 1, 2], [0, 1, 2, 3]):
    r = run(feats(W[:, :, :, chs, :], FS, ("tempo", "bandas8", "centroide") + (("canais",) if len(chs) > 1 else ())))
    out["canais"][str(chs)] = r; show(f"canais {chs}", r)

print("\n== 6. Numero de batidas de cadastro (k_enroll) ==")
X = feats(W, FS, FAM)
out["cadastro"] = {}
for k in (1, 2, 3, 5, 10, 20):
    r = run(X, k_enroll=k); out["cadastro"][str(k)] = r; show(f"{k} batidas no cadastro", r)

print("\n== 7. Deriva: cadastro em sessoes 0-1, teste por sessao ==")
out["deriva"] = {}
for s in range(2, 10):
    r = run(X, tst=[s]); out["deriva"][f"sessao{s}"] = r; show(f"teste so na sessao {s}", r)
print("   (cadastro em outras sessoes)")
for enr in ([0, 1], [4, 5], [8, 9], [0, 3, 6, 9]):
    r = run(X, enr=enr, tst=[s for s in range(10) if s not in enr]); out["deriva"]["cad" + str(enr)] = r; show(f"cadastro {enr}", r)

print("\n== 8. Batidas por tentativa (media das distancias de k batidas da mesma sessao) ==")
# usa distancia por batida ja calculada: simula 'tentativa' com k batidas consecutivas da mesma sessao
out["tentativa"] = {}
sig = verify._within_sigma(X, ENR)
tmpl = {p: X[p][ENR].reshape(-1, X.shape[-1]).mean(0) for p in range(P)}
for kk in (1, 2, 3, 5, 8):
    gen_all, imp_all = [], []
    for p in range(P):
        for s in TST:
            blk = X[p, s]
            for a in range(0, K - kk + 1, kk):
                gen_all.append(np.sqrt((((blk[a:a + kk] - tmpl[p]) / sig) ** 2).mean(1)).mean())
        for q in range(P):
            if q == p:
                continue
            for s in TST:
                blk = X[q, s]
                for a in range(0, K - kk + 1, kk):
                    imp_all.append(np.sqrt((((blk[a:a + kk] - tmpl[p]) / sig) ** 2).mean(1)).mean())
    e, _ = verify.eer_from_scores(gen_all, imp_all)
    out["tentativa"][str(kk)] = {"eer": float(e), "n_gen": len(gen_all), "n_imp": len(imp_all)}
    print(f"  k={kk} batidas por tentativa: EER={e:.4f}  (genuinas={len(gen_all)}, impostoras={len(imp_all)})", flush=True)

json.dump(out, open("resultados/exp01_real.json", "w", encoding="utf-8"), indent=1)
print(f"\ntotal {time.time()-t0:.0f}s -> resultados/exp01_real.json")
