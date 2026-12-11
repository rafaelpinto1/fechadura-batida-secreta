"""Gera as figuras de dados do texto a partir do laboratorio (Codigo/ e Codigo/resultados). Rode antes de compilar.

Regras seguidas (Metodologia Cientifica, mc-07, e comentario da Profa. Helga no TF):
  - fonte das figuras igual a menor fonte do texto (10 pt, a das legendas e tabelas): as figuras sao geradas na largura final
    (15 cm) com Times de 10 pt, a mesma familia do texto;
  - sem grade nem moldura; tons de cinza, usados do mesmo modo nas duas figuras;
  - dados discretos em barras ou marcadores, sem linha ligando pontos;
  - legenda fora da area dos dados; eixos com nome e unidade; virgula decimal.

fig_sinal.png    (R) envoltoria de tres batidas reais em duas faixas e as deteccoes das duas regras. Precisa da base publica
                 baixada (Codigo/dados, fora do git); se ela nao estiver na maquina, a figura existente e mantida.
fig_vibracao.png (R) (a) EER (%) no protocolo usual e par a par, janelas com batida e so de fundo; (b) aceitacao de um impostor
                 com 1, 3 e 5 tentativas, pares do mesmo dia e de dias diferentes.
"""
import json
import os
import sys

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker

AQUI = os.path.dirname(os.path.abspath(__file__))
COD = os.path.join(AQUI, "..", "Codigo")
R = os.path.join(COD, "resultados")
LARG = 15 / 2.54                                   # largura do texto no modelo da SBC (15 cm), em polegadas
ESC, MED, CLA = "0.15", "0.45", "0.78"            # tons de cinza: escuro, medio e claro
ROT = 10                                           # rotulos de valor sobre as barras
plt.rcParams.update({"font.family": "serif", "font.serif": ["Times New Roman", "Nimbus Roman", "DejaVu Serif"], "font.size": 10, "axes.labelsize": 10, "xtick.labelsize": 10, "ytick.labelsize": 10,
                     "legend.fontsize": 10, "axes.titlesize": 10, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6})


def virgula(v, _):
    return f"{v:g}".replace(".", ",")


# ------------------------------------------------------------------ fig_sinal (R)
if os.path.exists(os.path.join(COD, "dados", "continuo_real.npz")):
    sys.path.insert(0, COD)
    import realcont as RC

    r = RC.load()[10 * 10 + 4]                                   # participante 11, sessao 5 (gravacao tipica)
    eB = RC.envelope(RC.bandpass(r["x"])); eA = RC.env_band(r["x"], 225, 375)
    a, b = r["onsets"][2] - 1000, r["onsets"][4] + 2000
    t = (np.arange(a, b) - a) / 1000
    base = np.median(eB); mad = np.median(np.abs(eB - base)); thr = base + 6 * 1.4826 * mad
    acima = eB > thr
    niv, ult = [], -10 ** 9
    for i in np.where(acima & ~np.concatenate([[False], acima[:-1]]))[0]:
        if i - ult > 150:
            niv.append(i); ult = i
    piso = 0.10 * np.median([eA[o:o + 300].max() for o in r["onsets"]])
    ini = RC.onsets_rule(eA, piso, 3.0)
    fig, ax = plt.subplots(figsize=(LARG, 1.3))
    ax.plot(t, eB[a:b] / eB[a:b].max(), lw=0.7, color=MED, label="20 a 220 Hz")
    ax.plot(t, eA[a:b] / eA[a:b].max(), lw=0.9, color=ESC, label="225 a 375 Hz")
    ax.plot([(i - a) / 1000 for i in niv if a <= i < b], [1.10] * sum(a <= i < b for i in niv), "v", mfc="white", mec=MED, ms=6, mew=1.0,
            label="limiar de nível")
    ax.plot([(i - a) / 1000 for i in ini if a <= i < b], [1.24] * sum(a <= i < b for i in ini), "v", color=ESC, ms=6,
            label="regra de início")
    ax.set_ylim(0, 1.32); ax.set_xlim(0, t[-1]); ax.set_yticks([0, 1.0])
    ax.set_xlabel("tempo (s)"); ax.set_ylabel("envoltória")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=4, frameon=False, handlelength=1.6, columnspacing=1.5, handletextpad=0.5, borderaxespad=0.2)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(virgula)); ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(virgula))
    plt.tight_layout(pad=0.4); plt.savefig(os.path.join(AQUI, "fig_sinal.png"), dpi=300); plt.close()
    print("fig_sinal.png gerada")
else:
    print("fig_sinal.png mantida (base publica nao esta nesta maquina)")

# ------------------------------------------------------------------ fig_vibracao (R)
oc = json.load(open(os.path.join(R, "exp_ocasiao.json"), encoding="utf-8"))
va = json.load(open(os.path.join(R, "exp_validade_real.json"), encoding="utf-8"))
tr = json.load(open(os.path.join(R, "exp_tentativas_real.json"), encoding="utf-8"))


def rotulos(ax, xs, vs, dy):
    for x, v in zip(xs, vs):
        ax.text(x, v + dy, f"{v:.0f}", ha="center", va="bottom", fontsize=ROT)


fig, ax = plt.subplots(1, 2, figsize=(LARG, 1.8), gridspec_kw={"width_ratios": [1.3, 1]})
x = np.arange(3); w = 0.36
bat = [100 * va["confusao"]["1000Hz_batidas"]["eer"], 100 * oc["batidas"]["dias_diferentes"], 100 * oc["batidas"]["mesmo_dia"]]
fun = [100 * va["confusao"]["1000Hz_fundo"]["eer"], 100 * oc["fundo"]["dias_diferentes"], 100 * oc["fundo"]["mesmo_dia"]]
ax[0].bar(x - w / 2, bat, w, color=ESC, label="janelas com batida")
ax[0].bar(x + w / 2, fun, w, color=CLA, edgecolor=ESC, linewidth=0.5, hatch="///", label="janelas só com ruído de fundo")
rotulos(ax[0], x - w / 2, bat, 0.6); rotulos(ax[0], x + w / 2, fun, 0.6)
ax[0].set_xticks(x); ax[0].set_xticklabels(["qualquer dia", "outro dia", "mesmo dia"])
ax[0].set_xlim(-0.6, 2.6); ax[0].set_ylim(0, 45); ax[0].set_yticks([0, 10, 20, 30, 40]); ax[0].set_ylabel("EER (%)")
ax[0].set_xlabel("(a) dia de gravação do impostor")
ax[0].legend(loc="lower left", bbox_to_anchor=(-0.02, 1.0), ncol=1, frameon=False, handlelength=1.4, borderaxespad=0.2, labelspacing=0.3)

ks = [1, 3, 5]; t10 = tr["FRR_alvo_10pct"]
md = [100 * t10["mesmo dia_m6"][f"k{k}"]["media"] for k in ks]; dd = [100 * t10["dias diferentes_m6"][f"k{k}"]["media"] for k in ks]
ax[1].bar(x - w / 2, md, w, color=ESC, label="impostor do mesmo dia")
ax[1].bar(x + w / 2, dd, w, color="white", edgecolor=ESC, linewidth=0.7, label="impostor de outro dia")
rotulos(ax[1], x - w / 2, md, 1.0); rotulos(ax[1], x + w / 2, dd, 1.0)
ax[1].set_xticks(x); ax[1].set_xticklabels([str(k) for k in ks]); ax[1].set_xlim(-0.6, 2.6); ax[1].set_ylim(0, 80)
ax[1].set_yticks([0, 20, 40, 60, 80]); ax[1].set_ylabel("impostores aceitos (%)")
ax[1].set_xlabel("(b) número de tentativas")
ax[1].legend(loc="lower left", bbox_to_anchor=(-0.02, 1.0), ncol=1, frameon=False, handlelength=1.4, borderaxespad=0.2, labelspacing=0.3)
plt.tight_layout(pad=0.4, w_pad=2.0); plt.savefig(os.path.join(AQUI, "fig_vibracao.png"), dpi=300); plt.close()
print("fig_vibracao.png gerada")
