"""T1: sinal e conversor. Mede, por faixa de frequencia, quanto tempo a energia de uma batida isolada leva para cair a 50% e
a 10% do pico, a relacao sinal-ruido, a deteccao pela regra de inicio e os disparos repetidos na cauda; escolhe a faixa de
deteccao e gera tabela (CSV, Markdown, JSON) e figura (tons de cinza, fonte de 10 pt).

Entrada: o CSV da captura_serial.py (batidas ISOLADAS, com pelo menos 2,5 s entre elas; 10 ou mais).
Uso:
  py analisar_t1.py captura.csv [--saida prefixo] [--canal 1] [--isolamento-s 2.5]
  py analisar_t1.py --demo                 (gera e analisa um sinal SINTETICO)
O criterio de escolha e o de Codigo/exp_faixa_deteccao.py: entre as faixas que detectam >= 95% das batidas isoladas com no
maximo 0,1 disparo repetido por batida, a de menor tempo ate 10% (cauda curta = batidas seguidas nao se confundem).
"""
from __future__ import annotations

import argparse
import os
import sys
import warnings

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analise_comum as ac  # noqa: E402

JANELA_CAUDA_S = 4.0


def _atravessa(es: np.ndarray, ip: int, frac: float, pk: float, fs: float) -> float:
    b = np.where(es[ip:] < frac * pk)[0]
    return (b[0] + ip) * 1000.0 / fs if len(b) else float("nan")


def analisar(x: np.ndarray, fs: float, meta: dict | None = None, isolamento_s: float = 2.5, faixas=None) -> dict:
    """Devolve o dicionario de resultados (tambem usado pelos testes)."""
    faixas = [f for f in (faixas or ac.FAIXAS_T1) if f[1] < fs / 2]
    meta = meta or {}
    bits = int(meta.get("bits") or 12)
    saida: dict = {"fs": fs, "duracao_s": len(x) / fs, "origem": "SINTETICO" if meta.get("sintetico") else "captura",
                   "bits": bits}
    # nivel do conversor
    xs = np.asarray(x, dtype=float)
    saida["nivel_medio_contagens"] = float(np.median(xs))
    saida["ruido_rms_contagens"] = float(1.4826 * np.median(np.abs(xs - np.median(xs))))   # robusto (MAD): as batidas nao entram
    saida["fracao_saturada"] = float(np.mean((xs <= 0) | (xs >= 2 ** bits - 1))) if xs.min() >= 0 else None   # None: sinal com sinal (base publica)
    saida["lacunas_preenchidas"] = int(meta.get("lacunas_preenchidas", 0))
    saida["quadros_perdidos"] = meta.get("quadros_perdidos")

    # batidas isoladas, achadas na faixa larga
    lo_l, hi_l = (20, 450) if fs > 1000 else (20, min(450, int(fs / 2) - 1))
    e_larga = ac.envoltoria(xs, fs, lo_l, hi_l)
    todos = ac.inicios_regra(e_larga, fs, ac.piso_do_sinal(e_larga, fs))
    if len(todos) == 0:
        raise ValueError("nenhuma batida detectada na faixa larga; confira o sensor e o ganho")
    prox = np.append(todos[1:], len(xs) + int(10 * fs))
    iso = [(int(o), int(p)) for o, p in zip(todos, prox) if (p - o) / fs >= isolamento_s]
    usado = isolamento_s
    if len(iso) < 3:
        usado = 1.0
        iso = [(int(o), int(p)) for o, p in zip(todos, prox) if (p - o) / fs >= usado]
        saida["aviso"] = f"menos de 3 batidas com {isolamento_s} s de silencio; usado {usado} s (a cauda grave pode ser cortada)"
    saida["batidas_detectadas_faixa_larga"] = int(len(todos))
    saida["batidas_isoladas"] = len(iso)
    saida["isolamento_usado_s"] = usado
    if len(iso) < 3:
        raise ValueError("menos de 3 batidas isoladas: faca a captura com batidas espacadas")

    mascara = np.zeros(len(xs), bool)
    for o in todos:
        mascara[max(0, o - int(0.1 * fs)):o + int(JANELA_CAUDA_S * fs)] = True
    horas_fora = max(1e-9, float((~mascara).sum()) / fs / 3600.0)

    resultados, curvas = {}, {}
    t_curva = np.arange(int(3.0 * fs)) / fs
    for lo, hi in faixas:
        nome = f"{lo}-{hi}"
        e = ac.envoltoria(xs, fs, lo, hi)
        m50 = ac._ms(fs, 50)
        t50, t10, picos, cs = [], [], [], []
        for o, p in iso:
            fim = min(p - int(0.03 * fs), o + int(JANELA_CAUDA_S * fs))
            seg = e[o:fim]
            es = np.convolve(seg, np.ones(m50) / m50, mode="same")
            ip = int(np.argmax(es[:int(0.3 * fs)]))
            pk = float(es[ip])
            t50.append(_atravessa(es, ip, 0.5, pk, fs))
            t10.append(_atravessa(es, ip, 0.1, pk, fs))
            picos.append(float(seg[:int(0.3 * fs)].max()))
            c = es / pk
            cs.append(np.pad(c, (0, max(0, len(t_curva) - len(c))), constant_values=np.nan)[:len(t_curva)])
        fundo = float(np.median(e[~mascara])) if (~mascara).sum() > fs else float(np.percentile(e, 10))
        piso = ac.FRAC_PISO * float(np.median(picos))
        trg = ac.inicios_regra(e, fs, piso)
        det = rep = 0
        for o, p in iso:
            det += bool(np.any((trg >= o - 0.03 * fs) & (trg <= o + 0.1 * fs)))
            rep += int(np.sum((trg > o + 0.1 * fs) & (trg < min(p - 0.03 * fs, o + 2.5 * fs))))
        fora = trg[~mascara[np.minimum(trg, len(mascara) - 1)]] if len(trg) else trg
        resultados[nome] = {
            "faixa_hz": [lo, hi],
            "t50_ms": float(np.nanmedian(t50)), "t10_ms": float(np.nanmedian(t10)),
            "t10_p90_ms": float(np.nanpercentile(t10, 90)),
            "pico_mediano": float(np.median(picos)), "fundo_mediano": fundo,
            "snr_db": float(20 * np.log10(max(np.median(picos), 1e-9) / max(fundo, 1e-9))),
            "deteccao_isoladas": det / len(iso), "repetidos_por_batida": rep / len(iso),
            "falsos_por_hora": float(len(fora) / horas_fora),
        }
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            curvas[nome] = np.nanmedian(np.array(cs), axis=0)
    saida["faixas"] = resultados
    boas = [n for n, r in resultados.items() if r["deteccao_isoladas"] >= 0.95 and r["repetidos_por_batida"] <= 0.1]
    if boas:
        esc = min(boas, key=lambda n: resultados[n]["t10_ms"])
        saida["criterio"] = "menor t10 entre as faixas com deteccao >= 95% e <= 0,1 repetido por batida"
    else:
        esc = max(resultados, key=lambda n: resultados[n]["deteccao_isoladas"] - resultados[n]["repetidos_por_batida"])
        saida["criterio"] = "NENHUMA faixa atendeu o criterio; escolhida a de melhor (deteccao - repetidos): revise o sensor"
    saida["faixa_escolhida"] = esc
    saida["_curvas"] = curvas
    saida["_t_curva"] = t_curva
    return saida


def tabela_md(res: dict) -> str:
    linhas = []
    if res["origem"] == "SINTETICO":
        linhas.append("> RESULTADO DE DADO SINTETICO (gerado por script): serve para testar a ferramenta, nao e medida do prototipo.\n")
    linhas.append(f"fs = {res['fs']:g} Hz, duracao {res['duracao_s']:.1f} s, {res['batidas_isoladas']} batidas isoladas "
                  f"(silencio minimo {res['isolamento_usado_s']} s). Nivel medio {res['nivel_medio_contagens']:.0f}, ruido (MAD) "
                  f"{res['ruido_rms_contagens']:.1f} contagens, saturacao "
                  + (f"{100 * res['fracao_saturada']:.3f}%.\n" if res["fracao_saturada"] is not None
                     else "nao avaliada (valores negativos).\n"))
    linhas.append("| Faixa (Hz) | t50 (ms) | t10 (ms) | SNR (dB) | Detecta (%) | Repetidos/batida | Falsos/hora |")
    linhas.append("|---|---:|---:|---:|---:|---:|---:|")
    for n, r in res["faixas"].items():
        marca = " **(escolhida)**" if n == res["faixa_escolhida"] else ""
        linhas.append(f"| {n}{marca} | {r['t50_ms']:.0f} | {r['t10_ms']:.0f} | {r['snr_db']:.1f} | "
                      f"{100 * r['deteccao_isoladas']:.1f} | {r['repetidos_por_batida']:.2f} | {r['falsos_por_hora']:.1f} |")
    linhas.append(f"\nCriterio: {res['criterio']}. Faixa de deteccao: **{res['faixa_escolhida']} Hz** "
                  f"(a do firmware, por padrao, e {ac.FAIXA_FIRMWARE[0]}-{ac.FAIXA_FIRMWARE[1]} Hz).")
    if res.get("aviso"):
        linhas.append(f"\nAviso: {res['aviso']}")
    return "\n".join(linhas) + "\n"


def figura(res: dict, caminho: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.labelsize": 10, "legend.fontsize": 10, "xtick.labelsize": 10, "ytick.labelsize": 10,
                         "font.family": "sans-serif"})
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw={"width_ratios": [1.5, 1]})
    cinzas = ["0.35", "0.5", "0.62", "0.72", "0.8"]
    estilos = ["-", "--", "-.", ":", "-"]
    for k, (n, c) in enumerate(res["_curvas"].items()):
        esc = n == res["faixa_escolhida"]
        ax[0].plot(res["_t_curva"], c, color="0.0" if esc else cinzas[k % 5], ls="-" if esc else estilos[k % 5],
                   lw=2.2 if esc else 1.3, label=f"{n} Hz" + (" (escolhida)" if esc else ""))
    ax[0].axhline(0.1, color="0.5", lw=0.8)
    ax[0].text(2.95, 0.115, "10%", ha="right", va="bottom", color="0.3")
    ax[0].set_xlim(0, 3)
    ax[0].set_ylim(0, 1.05)
    ax[0].set_xlabel("Tempo desde o inicio da batida (s)")
    ax[0].set_ylabel("Energia / pico (fracao)")
    ax[0].legend(frameon=False, loc="upper right")
    ax[0].set_title("(a) Decaimento por faixa", fontsize=10)
    nomes = list(res["faixas"])
    t10 = [res["faixas"][n]["t10_ms"] / 1000.0 for n in nomes]
    barras = ax[1].barh(range(len(nomes)), t10, color=["0.25" if n == res["faixa_escolhida"] else "0.75" for n in nomes],
                        edgecolor="0.0", hatch=None)
    ax[1].set_yticks(range(len(nomes)))
    ax[1].set_yticklabels(nomes)
    ax[1].invert_yaxis()
    ax[1].set_xlabel("Tempo ate 10% do pico (s)")
    ax[1].set_ylabel("Faixa (Hz)")
    ax[1].set_title("(b) Cauda da batida", fontsize=10)
    for b, v in zip(barras, t10):
        ax[1].text(v, b.get_y() + b.get_height() / 2, f" {v:.2f}", va="center", fontsize=10)
    ax[1].set_xlim(0, max(t10) * 1.25)
    if res["origem"] == "SINTETICO":
        fig.text(0.5, 0.005, "DADOS SINTETICOS (teste da ferramenta)", ha="center", fontsize=10, color="0.3")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(caminho, dpi=200)
    plt.close(fig)


def salvar(res: dict, prefixo: str) -> list[str]:
    import json
    limpo = {k: v for k, v in res.items() if not k.startswith("_")}
    with open(prefixo + "_t1.json", "w", encoding="utf-8") as f:
        json.dump(limpo, f, ensure_ascii=False, indent=2)
    with open(prefixo + "_t1.md", "w", encoding="utf-8") as f:
        f.write(tabela_md(res))
    import csv
    with open(prefixo + "_t1_tabela.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["faixa_hz", "t50_ms", "t10_ms", "snr_db", "deteccao_isoladas", "repetidos_por_batida", "falsos_por_hora"])
        for n, r in res["faixas"].items():
            w.writerow([n, f"{r['t50_ms']:.1f}", f"{r['t10_ms']:.1f}", f"{r['snr_db']:.2f}", f"{r['deteccao_isoladas']:.3f}",
                        f"{r['repetidos_por_batida']:.3f}", f"{r['falsos_por_hora']:.2f}"])
    figura(res, prefixo + "_t1.png")
    return [prefixo + s for s in ("_t1.json", "_t1.md", "_t1_tabela.csv", "_t1.png")]


def demo_arquivos(prefixo: str) -> str:
    """Gera uma captura SINTETICA de batidas isoladas (via codificador e decodificador da serial) e devolve o prefixo."""
    import captura_serial as cs
    rng = np.random.default_rng(11)
    fs = 4000
    inst = [1.0 + 3.6 * k for k in range(12)]
    x = ac.sinal_sintetico(fs, inst, 1.0 + 3.6 * 12, rng)
    dec = cs.DecodificadorCaptura()
    dec.alimentar(cs.codificar_captura(fs, x[None, :], omitir=(150,)))
    cs.salvar(dec, prefixo, {"sintetico": True, "material": "SINTETICO", "verdade_s": inst})
    return prefixo


def main() -> None:
    p = argparse.ArgumentParser(description="T1: sinal e ADC.")
    p.add_argument("csv", nargs="?")
    p.add_argument("--saida")
    p.add_argument("--canal", type=int, default=1)
    p.add_argument("--isolamento-s", type=float, default=2.5)
    p.add_argument("--demo", action="store_true")
    a = p.parse_args()
    if a.demo:
        prefixo = a.saida or "demo_t1"
        os.makedirs(os.path.dirname(os.path.abspath(prefixo)), exist_ok=True)
        csv_ = demo_arquivos(prefixo) + ".csv"
    elif a.csv:
        csv_ = a.csv
        prefixo = a.saida or os.path.splitext(a.csv)[0]
    else:
        p.error("informe o CSV ou --demo")
    meta, x, fs = ac.ler_captura(csv_, a.canal)
    res = analisar(x, fs, meta, a.isolamento_s)
    print(tabela_md(res))
    for f in salvar(res, prefixo):
        print("gravado", f)


if __name__ == "__main__":
    main()
