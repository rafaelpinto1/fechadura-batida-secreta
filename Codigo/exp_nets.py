"""EXPERIMENTO REDES (SIMULADO): ReLU x ativacao racional (PAU), tamanho da rede, int8, custo.

Treina embeddings tiny com triplet loss numa populacao simulada de treino e mede a
verificacao em pessoas NUNCA vistas (populacao de teste disjunta). Varias sementes.
Uso: py exp_nets.py [alpha] [n_treino] [n_teste]
"""
import json
import sys
import time

import numpy as np
import torch

import nets
from popgen import make_dataset
from verify import eer_from_scores
from world import get_bases

alpha = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
N_TR = int(sys.argv[2]) if len(sys.argv) > 2 else 300
N_TE = int(sys.argv[3]) if len(sys.argv) > 3 else 150
S, K = 6, 10          # sessoes e batidas por sessao
SEEDS = (0, 1, 2)
bases, src = get_bases()
print(f"bases: {src} | alpha={alpha} | treino={N_TR} pessoas, teste={N_TE} pessoas (disjuntas)")


def norm_w(W):
    W = W - W.mean(-1, keepdims=True)
    return W / (np.abs(W).max(axis=(-2, -1), keepdims=True) + 1e-9)


def fake_quant_int8(model):
    """Quantizacao simulada de pesos (por tensor, simetrica). Nao quantiza ativacoes: limite otimista."""
    with torch.no_grad():
        for p in model.parameters():
            m = p.abs().max()
            if m > 0:
                sc = m / 127
                p.copy_(torch.round(p / sc) * sc)


def eval_verif(model, Wte):
    """Cadastro: media dos embeddings das sessoes 0-1; teste: sessoes 2+. EER global (impostor = outras pessoas)."""
    E = nets.embed_all(model, torch.tensor(norm_w(Wte)))       # P,S,K,emb
    P = E.shape[0]
    tmpl = E[:, :2].reshape(P, -1, E.shape[-1]).mean(1)
    tmpl /= np.linalg.norm(tmpl, axis=-1, keepdims=True)
    probes = E[:, 2:].reshape(P, -1, E.shape[-1])
    sims = np.einsum("pnd,qd->pnq", probes, tmpl)               # similaridade
    dist = 1 - sims
    idx = np.arange(P)
    gen = dist[idx, :, idx].ravel()
    mask = np.ones((P, P), bool); np.fill_diagonal(mask, False)
    imp = np.concatenate([dist[p, :, mask[p]].ravel() for p in range(P)])
    return eer_from_scores(gen, imp)[0]


t0 = time.time()
Wtr, _ = make_dataset(N_TR, S, K, bases, alpha, seed=100)
Wte, _ = make_dataset(N_TE, S, K, bases, alpha, seed=200)
Xtr = torch.tensor(norm_w(Wtr[:, :, :, :, :]).reshape(N_TR, S * K, *Wtr.shape[-2:]))
print(f"dados prontos em {time.time()-t0:.0f}s | janela {Wtr.shape[-2:]}")

grid = []
for act in ("relu", "pau"):
    for width in (4, 8, 16):
        for depth in (2, 3):
            for emb in (8, 16):
                grid.append((act, width, depth, emb))

rows = []
for (act, width, depth, emb) in grid:
    errs, errs_q = [], []
    for sd in SEEDS:
        torch.manual_seed(sd)
        m = nets.TinyEmbed(Wtr.shape[-2], width=width, depth=depth, emb=emb, act=act)
        nets.triplet_train(m, Xtr, epochs=12, seed=sd)
        errs.append(eval_verif(m, Wte))
        fake_quant_int8(m)
        errs_q.append(eval_verif(m, Wte))
    c = nets.count_cost(m, Wtr.shape[-2], Wtr.shape[-1])
    rows.append({"ativacao": act, "largura": width, "profundidade": depth, "emb": emb, **c,
                 "lat_ms_estimada": round(nets.est_latency_ms(c["macs"]), 3),
                 "eer_float": float(np.mean(errs)), "eer_float_dp": float(np.std(errs)),
                 "eer_int8": float(np.mean(errs_q)), "eer_int8_dp": float(np.std(errs_q))})
    print(f"{act:5s} w={width:2d} d={depth} emb={emb:2d} | params={c['params']:5d} flash={c['flash_bytes']:5d}B ram={c['ram_ativ_bytes']:5d}B macs={c['macs']:7d} | EER float {np.mean(errs):.3f}±{np.std(errs):.3f}  int8 {np.mean(errs_q):.3f}", flush=True)

json.dump({"alpha": alpha, "n_treino": N_TR, "n_teste": N_TE, "fonte_bases": src, "sementes": list(SEEDS), "resultados": rows},
          open("resultados/nets_alpha%.2f_real.json" % alpha if src == "real" else "resultados/nets_alpha%.2f_artificial.json" % alpha, "w", encoding="utf-8"), indent=1)
print(f"total {time.time()-t0:.0f}s")
