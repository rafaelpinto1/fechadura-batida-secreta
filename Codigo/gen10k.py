"""Gera a populacao simulada (ate 10.000 pessoas) com o gerador calibrado nos dados reais e salva X[p,s,k,d] (log-mel16+energias).
Uso: py gen10k.py N alpha alpha_s fs_div saida.npz [nsess] [nknock]
SIMULADO: so mede o que o gerador assume. Bases = batidas reais RESIDUAIS (sem identidade das 15 pessoas)."""
import sys, time
import numpy as np
from concurrent.futures import ProcessPoolExecutor
import popgen
from calibrate import f_mel
from sigutil import decimate_aa

FS = 1000.0
R = np.load("dados/bases_residuais.npy")

def work(a):
    vecs, S, K, alpha_s, seed, fs_div = a
    rng = np.random.default_rng(seed)
    out = np.empty((len(vecs), S, K, 68), np.float32)
    for i, v in enumerate(vecs):
        per = popgen.Person.from_vec(v)
        sh = popgen.session_shifts(S, alpha_s, rng)
        for s in range(S):
            ps = per.shifted(sh[s])
            W = np.stack([popgen.render(R[rng.integers(len(R))], ps, rng) for _ in range(K)])
            if fs_div > 1:
                W = decimate_aa(W.astype(float), fs_div)
            for k in range(K):
                out[i, s, k] = f_mel(W[k], FS / fs_div)
    return out

if __name__ == "__main__":
    N = int(sys.argv[1]); alpha = float(sys.argv[2]); alpha_s = float(sys.argv[3]); div = int(sys.argv[4]); path = sys.argv[5]
    S = int(sys.argv[6]) if len(sys.argv) > 6 else 10; K = int(sys.argv[7]) if len(sys.argv) > 7 else 6
    rng = np.random.default_rng(12345)
    people, fam = popgen.sample_people_realistic(N, alpha, rng)
    vecs = [p.to_vec() for p in people]
    t0 = time.time(); ch = 25
    jobs = [(vecs[i:i + ch], S, K, alpha_s, 1000 + i, div) for i in range(0, N, ch)]
    with ProcessPoolExecutor(max_workers=6) as ex:
        X = np.concatenate(list(ex.map(work, jobs)))
    np.savez_compressed(path, X=X, fam=np.asarray(fam), alpha=alpha, alpha_s=alpha_s, div=div)
    print(f"N={N} alpha={alpha} alpha_s={alpha_s} div={div} X={X.shape} {time.time()-t0:.0f}s -> {path}")
