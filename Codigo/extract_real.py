"""Extrai as 1.500 batidas REAIS (15 pessoas x 10 sessoes x 10 batidas) da base de Hettstedt et al. 2026 (Zenodo 20408458, CC BY 4.0).

VERSAO 2 (01/12/2026). A versao de 13/11 procurava o pico a ate 120 ms da marcacao dos autores; em 13 gravacoes a marcacao fica
~300 ms antes da batida e 130 janelas (8,7%) nao continham a batida. Agora o INICIO de cada batida vem de realcont.py (achado no
sinal e casado com a marcacao) e a janela e alinhada ao inicio, como o dispositivo faria: PRE ms antes e POST ms depois do disparo.

Saidas (ignoradas pelo git):
  dados/janelas_reais.npz : W[p,s,k,ch,T] em contagens (menos a mediana da gravacao), fs, desloc = inicio - marcacao (s),
                            ruido[p,s,j,ch,T] = janelas do trecho ANTES da primeira batida de cada gravacao (fundo real, sem batida)
  dados/bases_reais.npy   : batidas normalizadas (max = 1, media zero)
Modificacoes nos dados: canais 1, 4, 6 e 8; menos a mediana por canal; recorte em janelas de 300 ms.
"""
import os

import numpy as np

import realcont as RC

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados")
FS = RC.FS
PRE, POST = 60, 240            # ms antes e depois do inicio da batida
NP, NS, NK = RC.NP_, RC.NS, RC.NK
NJ = 6                         # janelas de fundo por gravacao (antes da primeira batida)

recs = RC.load()
W = np.zeros((NP, NS, NK, 4, PRE + POST), dtype=np.float32)
desloc = np.zeros((NP, NS, NK))
ruido = np.full((NP, NS, NJ, 4, PRE + POST), np.nan, dtype=np.float32)
for r in recs:
    p, s, x = r["p"], r["s"], r["x"]
    for k, on in enumerate(r["onsets"]):
        a, b = on - PRE, on + POST
        seg = np.zeros((4, PRE + POST))
        aa, bb = max(a, 0), min(b, x.shape[1])
        seg[:, aa - a:bb - a] = x[:, aa:bb]
        W[p, s, k] = seg
        desloc[p, s, k] = (on - r["marks"][k]) / FS
    first = int(min(r["onsets"].min(), r["extras"].min() if len(r["extras"]) else 10 ** 9))
    lo, hi = 300, first - 200                      # descarta o comeco da gravacao e os 200 ms antes da primeira batida
    n_fit = max(0, (hi - lo) // (PRE + POST))
    for j in range(min(NJ, n_fit)):
        a = lo + int(round(j * (hi - lo - (PRE + POST)) / max(1, min(NJ, n_fit) - 1))) if min(NJ, n_fit) > 1 else lo
        ruido[p, s, j] = x[:, a:a + PRE + POST]

np.savez_compressed(os.path.join(OUT, "janelas_reais.npz"), W=W, fs=FS, shift=desloc, ruido=ruido)
B = W.reshape(-1, 4, PRE + POST).astype(np.float64)
B = B - B.mean(-1, keepdims=True)
B = B / (np.abs(B).max(axis=(1, 2), keepdims=True) + 1e-9)
np.save(os.path.join(OUT, "bases_reais.npy"), B.astype(np.float32))
print("W", W.shape, "| ruido", ruido.shape, "| janelas de fundo validas:", int(np.isfinite(ruido[..., 0, 0]).sum()), "de", NP * NS * NJ)
print("inicio - marcacao (ms): mediana %.0f | p99 %.0f | fora de +-120 ms: %d de %d" % (np.median(desloc) * 1e3, np.percentile(desloc, 99) * 1e3, (np.abs(desloc) > 0.12).sum(), desloc.size))
pk = np.abs(W).max(-1)
print("pico por canal (contagens): mediana", np.round(np.median(pk, axis=(0, 1, 2)), 0), "| batidas com pico abaixo de 10% da mediana:", int((pk.max(-1) < 0.1 * np.median(pk.max(-1))).sum()))
