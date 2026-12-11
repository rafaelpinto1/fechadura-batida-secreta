"""ANCORAGEM do gerador de pessoas (versao de 01/12/2026). Substitui a calibracao por proporcoes de variancia.

Por que mudou: a base publica confunde a pessoa com o dia da gravacao (exp_ocasiao.py). A proporcao de variancia "entre
pessoas" de toda a base inclui o efeito do dia, e um gerador calibrado nela seria otimista. Aqui a escala do gerador e
ANCORADA em dois alvos medidos com o dia controlado:
  1) EER entre pessoas gravadas no mesmo dia (media par a par de exp_ocasiao.json), reproduzido com 15 pessoas simuladas e o
     protocolo usual (LDA aprendida em 10, teste em 5);
  2) razao entre a variancia de sessao e a de batida, medida dentro dos grupos de pessoas do mesmo dia.
O EER entra no ajuste: o gerador REPRODUZ esse numero por construcao e nao serve para preve-lo.
Saida: resultados/calibracao2.json (grade, alvos e ponto escolhido).
"""
import json
import warnings

import numpy as np

from calibrate import FS, NP_, W, build, lda_eer, synth, varcomp

warnings.filterwarnings("ignore")


def varcomp_dia(X, groups):
    """Proporcoes (pessoa, sessao, batida) com a pessoa medida DENTRO do dia (media da pessoa menos a media do grupo)."""
    Z = (X - X.reshape(-1, X.shape[-1]).mean(0)) / (X.reshape(-1, X.shape[-1]).std(0) + 1e-9)
    ps = Z.mean(axis=2); pm = ps.mean(axis=1)
    vp = vs = vw = 0.0; n = 0
    for g in groups:
        gm = pm[g].mean(0)
        vp = vp + ((pm[g] - gm) ** 2).sum(0) * len(g) / (len(g) - 1)
        vs = vs + ((ps[g] - pm[g][:, None, :]) ** 2).mean(1).sum(0)
        vw = vw + ((Z[g] - ps[g][:, :, None, :]) ** 2).mean(axis=(1, 2)).sum(0)
        n += len(g)
    tot = (vp + vs + vw) / n
    return np.array([np.mean(vp / n / tot), np.mean(vs / n / tot), np.mean(vw / n / tot)])


if __name__ == "__main__":
    bases = list(np.load("dados/bases_residuais.npy"))
    datas = json.load(open("resultados/_datas_gravacoes.json"))
    dia = {p - 1: dt[:10] for p, s, dt in datas if s == 1}
    grupos = {}
    for p, d in dia.items():
        grupos.setdefault(d, []).append(p)
    G = [g for g in grupos.values() if len(g) >= 2]
    vc_real = varcomp_dia(build(W.astype(float), FS), G)
    alvo_eer = json.load(open("resultados/exp_ocasiao.json", encoding="utf-8"))["batidas"]["mesmo_dia"]
    alvo_razao = float(vc_real[1] / vc_real[2])
    print(f"alvos: EER entre pessoas do mesmo dia = {alvo_eer:.3f} | variancia sessao/batida dentro do dia = {alvo_razao:.2f} (proporcoes {np.round(vc_real, 3)})")
    splits = [np.random.default_rng(100 + r).permutation(NP_) for r in range(10)]
    grid, best = [], None
    for alpha_s in (0.7, 1.0, 1.3):
        for alpha in (0.9, 1.2, 1.6, 2.0):
            es, vc = [], []
            for sd in range(4):
                X = synth(alpha, alpha_s, 50 + sd, 1, bases)
                if np.isfinite(X).all():
                    es.append(lda_eer(X, splits)[0]); vc.append(varcomp(X))
            if not es:
                continue
            v = np.mean(vc, 0); e = float(np.mean(es)); rz = float(v[1] / v[2])
            loss = ((e - alvo_eer) / 0.03) ** 2 + ((rz - alvo_razao) / 0.15) ** 2
            grid.append(dict(alpha=alpha, alpha_s=alpha_s, eer=e, razao_sessao_batida=rz, perda=float(loss), n_sementes=len(es)))
            if best is None or loss < best["perda"]:
                best = grid[-1]
            print(f"alpha={alpha} alpha_s={alpha_s}: EER {e:.3f} | sessao/batida {rz:.2f} | perda {loss:.2f}", flush=True)
    print("ESCOLHIDO:", best)
    json.dump(dict(alvo_eer_mesmo_dia=alvo_eer, alvo_razao_sessao_batida=alvo_razao, proporcoes_reais_dentro_do_dia=vc_real.tolist(), grade=grid, escolhido=best),
              open("resultados/calibracao2.json", "w", encoding="utf-8"), indent=1)
