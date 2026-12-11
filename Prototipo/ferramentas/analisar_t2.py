"""T2: deteccao e ritmo. Aplica a regra de inicio a uma captura com varias tentativas do mesmo ritmo (separadas por mais de 1,5 s
de silencio), conta as batidas por tentativa, a fracao de tentativas segmentadas corretamente (n = K e, se houver verdade, cada
inicio a menos de 30 ms do real), os intervalos normalizados, a dispersao entre tentativas e, havendo padrao, a decisao de
../PROTOCOLO.md 6.2 (distancia euclidiana <= delta), a margem e a EER (se houver uma captura de impostores).

Uso:
  py analisar_t2.py captura.csv --k 6 [--faixa 225 375] [--padrao auto|0.1,0.2,...] [--delta 0.12] [--impostor outra.csv] [--saida prefixo]
  py analisar_t2.py --demo                 (gera e analisa um sinal SINTETICO)
  --padrao auto : as 3 primeiras tentativas com K batidas fazem o cadastro (padrao = media), as demais sao testadas.
O sinal e levado a 1 kHz antes (como no firmware). Reaproveita protocolo.py (decidir, padrao_do_cadastro).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analise_comum as ac  # noqa: E402
import protocolo as pr  # noqa: E402

TOL_VERDADE_S = 0.030


def tentativas_do_sinal(x: np.ndarray, fs: float, faixa=ac.FAIXA_FIRMWARE, razao: float = ac.RAZAO):
    """(lista de arrays de inicios em segundos por tentativa, piso usado)."""
    x1, fs1 = ac.para_taxa_alvo(x, fs)
    e = ac.envoltoria(x1, fs1, faixa[0], faixa[1])
    piso = ac.piso_do_sinal(e, fs1)
    inicios = ac.inicios_regra(e, fs1, piso, razao) / fs1
    return ac.segmentar_tentativas(inicios), piso


def _casa_verdade(grupo: np.ndarray, verdade: np.ndarray) -> bool:
    return len(grupo) == len(verdade) and bool(np.all(np.abs(grupo - verdade) <= TOL_VERDADE_S))


def _atribuir_verdade(tent, verdades_s):
    """Cada tentativa detectada e comparada com a verdade de mesmo inicio aproximado (a mais proxima do primeiro inicio)."""
    ver = [np.asarray(v, float) for v in verdades_s]
    comeco = np.array([v[0] for v in ver])
    saida = []
    for g in tent:
        j = int(np.argmin(np.abs(comeco - g[0])))
        saida.append(j if abs(comeco[j] - g[0]) < 0.5 else None)
    return saida


def eer(genuinas: np.ndarray, impostoras: np.ndarray, n_gen: int, n_imp: int) -> dict:
    """genuinas/impostoras: distancias das tentativas com n = K; as demais tentativas (n != K) entram como rejeitadas
    (n_gen e n_imp sao os totais, incluindo elas)."""
    if n_gen == 0 or n_imp == 0:
        return {"eer": None}
    ths = np.unique(np.concatenate([genuinas, impostoras, [0.0]]))
    melhor = None
    for th in ths:
        frr = 1.0 - np.sum(genuinas <= th) / n_gen
        far = np.sum(impostoras <= th) / n_imp
        if melhor is None or abs(frr - far) < melhor[0]:
            melhor = (abs(frr - far), (frr + far) / 2, th, frr, far)
    return {"eer": float(melhor[1]), "limiar": float(melhor[2]), "frr": float(melhor[3]), "far": float(melhor[4])}


def analisar(x: np.ndarray, fs: float, k: int, meta: dict | None = None, faixa=ac.FAIXA_FIRMWARE, padrao=None,
             delta: float = pr.DELTA_PADRAO, x_imp: np.ndarray | None = None, fs_imp: float | None = None) -> dict:
    meta = meta or {}
    if k < 2:
        raise ValueError("K tem de ser pelo menos 2 (o padrao tem K - 1 intervalos)")
    tent, piso = tentativas_do_sinal(x, fs, faixa)
    n_por = [len(g) for g in tent]
    res: dict = {"origem": "SINTETICO" if meta.get("sintetico") else "captura", "fs": fs, "k_esperado": k, "faixa_hz": list(faixa),
                 "tentativas": len(tent), "piso_theta": piso,
                 "histograma_batidas": {str(n): int(c) for n, c in sorted(zip(*np.unique(n_por, return_counts=True)))}}
    ok_n = [g for g in tent if len(g) == k]
    res["tentativas_com_k_batidas"] = len(ok_n)
    res["fracao_com_k_batidas"] = len(ok_n) / len(tent) if tent else 0.0
    # verdade (so quando o JSON a traz: dado sintetico ou marcado a mao)
    ver = meta.get("verdade_tentativas_s")
    if ver:
        idx = _atribuir_verdade(tent, ver)
        certas = sum(1 for g, j in zip(tent, idx) if j is not None and _casa_verdade(g, np.asarray(ver[j], float)))
        res["verdade_tentativas"] = len(ver)
        res["segmentadas_corretamente"] = certas
        res["fracao_segmentadas_corretamente"] = certas / len(ver)
        erros = []
        for g, j in zip(tent, idx):
            if j is not None and len(g) == len(ver[j]):
                erros += list(np.abs(np.diff(g) - np.diff(np.asarray(ver[j], float))) * 1000)
        res["erro_intervalo_ms_mediana"] = float(np.median(erros)) if erros else None
        res["erro_intervalo_ms_p95"] = float(np.percentile(erros, 95)) if erros else None
    # intervalos normalizados
    vetores = [np.array(ac_norm(g)) for g in ok_n]
    res["_vetores"] = vetores
    if vetores:
        V = np.array(vetores)
        media = V.mean(0)
        res["intervalos_medios_norm"] = [float(v) for v in media]
        res["desvio_por_intervalo_norm"] = [float(v) for v in V.std(0, ddof=1)] if len(V) > 1 else None
        d_media = np.linalg.norm(V - media, axis=1)
        res["dispersao_dist_media_ao_padrao_medio"] = float(d_media.mean())
        res["dispersao_dist_p95"] = float(np.percentile(d_media, 95))
        dur = np.array([g[-1] - g[0] for g in ok_n])
        res["duracao_s_media"] = float(dur.mean())
        res["duracao_cv"] = float(dur.std(ddof=1) / dur.mean()) if len(dur) > 1 else None
    # decisao
    teste = ok_n
    pad = None
    if padrao == "auto":
        if len(ok_n) >= pr.EXECUCOES_CADASTRO + 1 and pr.K_MIN <= k <= pr.K_MAX:
            pad = pr.padrao_do_cadastro(ok_n[:pr.EXECUCOES_CADASTRO])
            res["padrao_origem"] = "cadastro com as 3 primeiras tentativas com K batidas"
            teste = ok_n[pr.EXECUCOES_CADASTRO:]
    elif padrao is not None:
        pad = list(padrao)
        res["padrao_origem"] = "informado"
    res["_padrao"] = pad
    res["delta"] = delta
    res["_dist_genuinas"] = np.zeros(0)
    if pad is not None:
        dist, marg = [], []
        for g in teste:
            a, m = pr.decidir(g, pad, delta)
            dist.append(delta - m)
            marg.append(m)
        dist, marg = np.array(dist), np.array(marg)
        res["padrao"] = [float(v) for v in pad]
        res["tentativas_testadas"] = len(teste)
        res["aceitas_com_delta"] = int(np.sum(marg >= 0))
        res["frr_com_delta"] = float(1 - np.mean(marg >= 0)) if len(marg) else None
        res["margem_media"] = float(marg.mean()) if len(marg) else None
        res["margem_minima"] = float(marg.min()) if len(marg) else None
        res["_dist_genuinas"] = dist
        # genuinas totais = tentativas da mesma pessoa depois do cadastro, mesmo as com n != K (rejeitadas)
        n_gen = len(tent) - (pr.EXECUCOES_CADASTRO if padrao == "auto" else 0)
        res["_n_genuinas"] = n_gen
        if x_imp is not None:
            ti, _ = tentativas_do_sinal(x_imp, fs_imp or fs, faixa)
            d_imp = []
            for g in ti:
                if len(g) == len(pad) + 1:
                    a, m = pr.decidir(g, pad, delta)
                    d_imp.append(delta - m)
            d_imp = np.array(d_imp)
            res["impostoras_tentativas"] = len(ti)
            res["_dist_impostoras"] = d_imp
            res["far_com_delta"] = float(np.sum(d_imp <= delta) / len(ti)) if len(ti) else None
            res["eer"] = eer(dist, d_imp, n_gen, len(ti))
        else:
            res["eer"] = {"eer": None, "motivo": "sem captura de impostores (--impostor)"}
    return res


def ac_norm(g):
    return pr.intervalos_normalizados(list(g))


def tabela_md(r: dict) -> str:
    L = []
    if r["origem"] == "SINTETICO":
        L.append("> RESULTADO DE DADO SINTETICO (gerado por script): serve para testar a ferramenta, nao e medida do prototipo.\n")
    L.append(f"Faixa {r['faixa_hz'][0]}-{r['faixa_hz'][1]} Hz, K esperado = {r['k_esperado']}, piso theta = {r['piso_theta']:.2f}. "
             f"{r['tentativas']} tentativas detectadas.\n")
    L.append("| Batidas na tentativa | Tentativas |\n|---:|---:|")
    for n, c in r["histograma_batidas"].items():
        L.append(f"| {n} | {c} |")
    L.append(f"\nTentativas com exatamente {r['k_esperado']} batidas: {r['tentativas_com_k_batidas']} de {r['tentativas']} "
             f"({100 * r['fracao_com_k_batidas']:.1f}%).")
    if "fracao_segmentadas_corretamente" in r:
        L.append(f"Segmentadas corretamente (n certo e cada inicio a menos de 30 ms do real): {r['segmentadas_corretamente']} de "
                 f"{r['verdade_tentativas']} ({100 * r['fracao_segmentadas_corretamente']:.1f}%). Erro do intervalo: mediana "
                 f"{r['erro_intervalo_ms_mediana']:.1f} ms, p95 {r['erro_intervalo_ms_p95']:.1f} ms.")
    if "intervalos_medios_norm" in r:
        L.append("\n| Intervalo | Medio (norm.) | Desvio (norm.) |\n|---:|---:|---:|")
        ds = r["desvio_por_intervalo_norm"] or [float("nan")] * len(r["intervalos_medios_norm"])
        for i, (m, d) in enumerate(zip(r["intervalos_medios_norm"], ds), 1):
            L.append(f"| {i} | {m:.3f} | {d:.3f} |")
        L.append(f"\nDispersao: distancia media ao padrao medio {r['dispersao_dist_media_ao_padrao_medio']:.3f} "
                 f"(p95 {r['dispersao_dist_p95']:.3f}); duracao media {r['duracao_s_media']:.2f} s"
                 + (f", CV {100 * r['duracao_cv']:.1f}%." if r.get("duracao_cv") is not None else "."))
    if "tentativas_testadas" in r:
        L.append(f"\nDecisao com delta = {r['delta']}: {r['aceitas_com_delta']} de {r['tentativas_testadas']} tentativas testadas aceitas "
                 f"(FRR entre as com K batidas {100 * r['frr_com_delta']:.1f}%); margem media {r['margem_media']:.3f}, minima "
                 f"{r['margem_minima']:.3f}.")
        if r.get("eer", {}).get("eer") is not None:
            e = r["eer"]
            L.append(f"Impostoras: {r['impostoras_tentativas']} tentativas; FAR com delta {100 * r['far_com_delta']:.1f}%. "
                     f"EER = {100 * e['eer']:.1f}% (limiar {e['limiar']:.3f}).")
        else:
            L.append(f"EER: nao calculada ({r.get('eer', {}).get('motivo', 'sem padrao')}).")
    return "\n".join(L) + "\n"


def figura(r: dict, caminho: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.labelsize": 10, "legend.fontsize": 10, "xtick.labelsize": 10, "ytick.labelsize": 10})
    tem_dist = len(r["_dist_genuinas"]) > 0
    fig, ax = plt.subplots(1, 3 if tem_dist else 2, figsize=(7.4 if tem_dist else 6.4, 2.9))
    h = r["histograma_batidas"]
    xs = sorted(int(n) for n in h)
    ax[0].bar(range(len(xs)), [h[str(n)] for n in xs], color=["0.25" if n == r["k_esperado"] else "0.75" for n in xs], edgecolor="0")
    ax[0].set_xticks(range(len(xs)))
    ax[0].set_xticklabels(xs)
    ax[0].set_xlabel("Batidas detectadas por tentativa")
    ax[0].set_ylabel("Tentativas")
    ax[0].set_title("(a) Contagem", fontsize=10)
    V = r["_vetores"]
    if V:
        for v in V:
            ax[1].plot(range(1, len(v) + 1), v, "o", color="0.7", ms=3)
        ax[1].plot(range(1, len(V[0]) + 1), np.mean(V, axis=0), "-s", color="0.0", ms=4, lw=1.2, label="media")
        ax[1].legend(frameon=False)
    ax[1].set_xlabel("Intervalo (ordem)")
    ax[1].set_ylabel("Intervalo / duracao total")
    ax[1].set_title("(b) Intervalos", fontsize=10)
    if tem_dist:
        d = r["_dist_genuinas"]
        lim = max(float(d.max()), r["delta"]) * 1.5
        di = r.get("_dist_impostoras")
        if di is not None and len(di):
            lim = max(lim, float(np.percentile(di, 90)))
        bins = np.linspace(0, lim, 20)
        ax[2].hist(d, bins=bins, color="0.25", edgecolor="0", label="do dono")
        if di is not None and len(di):
            ax[2].hist(np.clip(di, 0, lim), bins=bins, color="0.8", edgecolor="0.3", alpha=0.9, label="impostor")
        ax[2].axvline(r["delta"], color="0", ls="--", lw=1)
        ax[2].set_xlabel("Distancia ao padrao")
        ax[2].set_ylabel("Tentativas")
        ax[2].legend(frameon=False)
        ax[2].set_title("(c) Decisao", fontsize=10)
    if r["origem"] == "SINTETICO":
        fig.text(0.5, 0.005, "DADOS SINTETICOS (teste da ferramenta)", ha="center", fontsize=10, color="0.3")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(caminho, dpi=200)
    plt.close(fig)


def salvar(r: dict, prefixo: str) -> list[str]:
    limpo = {k: v for k, v in r.items() if not k.startswith("_")}
    with open(prefixo + "_t2.json", "w", encoding="utf-8") as f:
        json.dump(limpo, f, ensure_ascii=False, indent=2)
    with open(prefixo + "_t2.md", "w", encoding="utf-8") as f:
        f.write(tabela_md(r))
    figura(r, prefixo + "_t2.png")
    return [prefixo + s for s in ("_t2.json", "_t2.md", "_t2.png")]


PADRAO_DEMO = [0.12, 0.24, 0.08, 0.30, 0.26]          # 6 batidas
PADRAO_IMPOSTOR = [0.28, 0.10, 0.22, 0.10, 0.30]


def _gerar_ritmos(fs, padrao, n, rng, jitter, prefixo, quem):
    import captura_serial as cs
    inst, tent = [], []
    t = 1.5
    for _ in range(n):
        dur = rng.uniform(1.6, 2.2)
        p = np.array(padrao) * (1 + rng.normal(0, jitter, len(padrao)))
        p = p / p.sum()
        ti = ac.instantes_de_ritmo(p, t, dur)
        tent.append(ti)
        t = ti[-1] + rng.uniform(2.0, 3.0)
    x = ac.sinal_sintetico(fs, [s for ti in tent for s in ti], t + 2.0, rng)
    dec = cs.DecodificadorCaptura()
    dec.alimentar(cs.codificar_captura(fs, x[None, :]))
    cs.salvar(dec, prefixo, {"sintetico": True, "material": "SINTETICO", "quem_bateu": quem, "verdade_tentativas_s": tent})
    return prefixo + ".csv"


def demo_arquivos(prefixo: str):
    rng = np.random.default_rng(5)
    dono = _gerar_ritmos(4000, PADRAO_DEMO, 25, rng, 0.04, prefixo, "dono (sintetico)")
    imp = _gerar_ritmos(4000, PADRAO_IMPOSTOR, 25, rng, 0.04, prefixo + "_impostor", "impostor (sintetico)")
    return dono, imp


def main() -> None:
    p = argparse.ArgumentParser(description="T2: deteccao e ritmo.")
    p.add_argument("csv", nargs="?")
    p.add_argument("--k", type=int, default=6)
    p.add_argument("--faixa", type=float, nargs=2, default=list(ac.FAIXA_FIRMWARE), metavar=("LO", "HI"))
    p.add_argument("--padrao", help="'auto' ou lista de K-1 intervalos normalizados separados por virgula")
    p.add_argument("--delta", type=float, default=pr.DELTA_PADRAO)
    p.add_argument("--impostor")
    p.add_argument("--canal", type=int, default=1)
    p.add_argument("--saida")
    p.add_argument("--demo", action="store_true")
    a = p.parse_args()
    imp_csv = a.impostor
    if a.demo:
        prefixo = a.saida or "demo_t2"
        os.makedirs(os.path.dirname(os.path.abspath(prefixo)), exist_ok=True)
        csv_, imp_csv = demo_arquivos(prefixo)
        a.padrao = a.padrao or "auto"
        a.k = 6
    elif a.csv:
        csv_ = a.csv
        prefixo = a.saida or os.path.splitext(a.csv)[0]
    else:
        p.error("informe o CSV ou --demo")
    padrao = a.padrao
    if padrao and padrao != "auto":
        padrao = [float(v) for v in padrao.split(",")]
    meta, x, fs = ac.ler_captura(csv_, a.canal)
    x_imp = fs_imp = None
    if imp_csv:
        _, x_imp, fs_imp = ac.ler_captura(imp_csv, a.canal)
    r = analisar(x, fs, a.k, meta, tuple(a.faixa), padrao, a.delta, x_imp, fs_imp)
    print(tabela_md(r))
    for f in salvar(r, prefixo):
        print("gravado", f)


if __name__ == "__main__":
    main()
