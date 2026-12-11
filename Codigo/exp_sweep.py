"""VARREDURA EXAUSTIVA (DADOS REAIS, 15 pessoas): taxa x bits do ADC x canais x janela, EER com LDA aprendida em outras pessoas.
Custo de RAM por analise (anel 0,5 s + janela, int16). Fronteira de Pareto EER x RAM por busca exaustiva (nao por mochila)."""
import itertools, json, numpy as np
from calibrate import W, FS, NP_, build, lda_eer, ENR, TST
from sigutil import decimate_aa

splits = [np.random.default_rng(100 + r).permutation(NP_) for r in range(10)]
def quant(x, bits):
    pk = np.abs(x).max(axis=(-1, -2), keepdims=True) + 1e-9
    q = 2 ** (bits - 1) - 1
    return np.round(x / pk * q) / q * pk
res = []
for div, bits, nch, win in itertools.product((1, 2, 4, 8, 16), (4, 6, 8, 10, 12), (1, 2, 4), (60, 120, 240)):
    Wd = W[..., :win, ][..., :int(win * FS / 1000)] if False else W[..., :int(60 + win)]   # 60 ms antes + 'win' ms apos o pico
    Wd = quant(Wd[:, :, :, :nch].astype(float), bits)
    if div > 1: Wd = decimate_aa(Wd, div)
    X = build(Wd, FS / div)
    e, dp = lda_eer(X, splits)
    n_s = Wd.shape[-1]
    ram = int(0.5 * (FS / div) * nch * 2 + n_s * nch * 2)
    res.append(dict(rate=int(FS / div), bits=bits, canais=nch, janela_ms=win, eer=e, dp=dp, ram_bytes=ram))
    print(f"{int(FS/div):5d}Hz {bits:2d}b {nch}ch {win:3d}ms  EER={e:.3f}+-{dp:.3f}  RAM={ram}B", flush=True)
# Pareto exaustivo
par = [r for r in res if not any((o["eer"] <= r["eer"] and o["ram_bytes"] <= r["ram_bytes"]) and (o["eer"] < r["eer"] or o["ram_bytes"] < r["ram_bytes"]) for o in res)]
par.sort(key=lambda r: r["ram_bytes"])
print("\nPARETO (EER x RAM):"); [print(" ", r) for r in par]
json.dump(dict(todos=res, pareto=par), open("resultados/exp_sweep.json", "w"), indent=1, default=float)
