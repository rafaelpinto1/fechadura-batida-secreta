"""Exporta uma gravacao da base publica (Hettstedt et al. 2026, Zenodo 20408458, CC BY 4.0), ja em Codigo/dados/continuo_real.npz,
para o CSV + JSON de captura_serial.py, de modo que analisar_t1.py e analisar_t2.py rodem sobre um trecho REAL (mesa de
escritorio, 1 kHz, 4 sensores; aqui so o canal pedido). Nao baixa nada. Modificacao em relacao ao original: so o canal e o recorte.

  py exportar_trecho_base.py --gravacao 0 --saida trecho_base [--canal 0]
A gravacao e pessoa*10 + sessao (0 a 149). As marcacoes do JSON sao os inicios achados por Codigo/realcont.py (nao do prototipo).
"""
from __future__ import annotations

import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analise_comum as ac  # noqa: E402

NPZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "Codigo", "dados", "continuo_real.npz")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--gravacao", type=int, default=0)
    p.add_argument("--canal", type=int, default=0, help="0 a 3 (sensores 1, 4, 6 e 8 da base)")
    p.add_argument("--saida", default="trecho_base")
    p.add_argument("--npz", default=NPZ)
    a = p.parse_args()
    if not os.path.exists(a.npz):
        sys.exit(f"nao encontrei {a.npz}")
    d = np.load(a.npz)
    ini, fim = int(d["start"][a.gravacao]), int(d["start"][a.gravacao + 1])
    x = np.round(d["data"][a.canal, ini:fim]).astype(int) + 2048          # a base ja vem sem o nivel medio
    t_us = np.round(np.arange(len(x)) * 1000.0).astype(np.int64)
    ac.gravar_csv(a.saida + ".csv", t_us, x[None, :])
    ac.gravar_json(a.saida + ".json", {
        "fs": 1000, "canais": 1, "bits": 16, "sintetico": False, "material": "mesa de escritorio de aglomerado (base publica)",
        "quem_bateu": f"pessoa {a.gravacao // 10 + 1}, sessao {a.gravacao % 10 + 1}", "condicao": "base publica Zenodo 20408458, CC BY 4.0",
        "nota": "NAO e captura do prototipo; marcacoes de realcont.py", "verdade_inicios_s": [float(v) / 1000 for v in d["onsets"][a.gravacao]]})
    print(f"gravado {a.saida}.csv ({len(x)} amostras, {len(x) / 1000:.1f} s)")


if __name__ == "__main__":
    main()
