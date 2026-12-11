"""Le a data e a hora de cada gravacao de batidas nos cabecalhos .xdf da base publica (campo datetime do arquivo)
e grava resultados/_datas_gravacoes.json como lista de [pessoa, sessao, datetime]. Usado por exp_ocasiao.py e
exp_tentativas_real.py para separar pares de pessoas gravadas no mesmo dia e em dias diferentes.
So a data e a hora sao guardadas (nenhum outro campo do cabecalho)."""
import glob
import json
import os

from pyxdf import load_xdf

import realcont as RC

rows = []
for p in range(RC.NP_):
    for s in range(RC.NS):
        d = os.path.join(RC.ROOT, f"sub-P{p+1:03d}", f"ses-S{s+1:03d}", "knock")
        _, hdr = load_xdf(glob.glob(os.path.join(d, "*.xdf"))[0], dejitter_timestamps=True, synchronize_clocks=False)
        rows.append([p + 1, s + 1, hdr["info"]["datetime"][0]])
json.dump(rows, open("resultados/_datas_gravacoes.json", "w"), indent=0)
dias = sorted({r[2][:10] for r in rows})
print(len(rows), "gravacoes |", len(dias), "dias:", dias)
