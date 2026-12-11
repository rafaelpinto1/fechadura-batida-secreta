"""Fonte unica de batidas-base e de dados: real (se existir) ou fisica artificial."""
import os
import numpy as np
from popgen import physics_base_knock

HERE = os.path.dirname(os.path.abspath(__file__))
REAL_BASES = os.path.join(HERE, "dados", "bases_reais.npy")
REAL_X = os.path.join(HERE, "dados", "janelas_reais.npz")


def get_bases(n=60, seed=0):
    """Batidas-base (n_ch, T). Usa as REAIS quando existem; senao fisica artificial (so para testes)."""
    if os.path.exists(REAL_BASES):
        B = np.load(REAL_BASES)
        return list(B), "real"
    rng = np.random.default_rng(seed)
    return [physics_base_knock(rng) for _ in range(n)], "artificial"


def load_real_windows():
    """W[p, s, k, ch, T] das batidas REAIS (15 pessoas). Disponivel depois da etapa de extracao."""
    d = np.load(REAL_X)
    return d["W"], float(d["fs"])
