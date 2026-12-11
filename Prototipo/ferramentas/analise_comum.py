"""Funcoes comuns da captura e da analise (T1 e T2). So numpy e scipy; nada abre porta serial nem rede.

A regra de inicio e a mesma de ../../Codigo/realcont.py (onsets_rule) e do Algoritmo 1 do texto: a energia dos proximos
8 ms passa de RAZAO vezes a media dos 100 ms anteriores (com folga de 5 ms) e do piso; refratario de 100 ms. As janelas sao
dadas em milissegundos e convertidas para a taxa do sinal, entao o mesmo codigo serve a 1 kHz e a 4 kHz.
"""
from __future__ import annotations

import csv
import json
import os

import numpy as np
from scipy import signal

FS_ALVO = 1000.0                      # taxa do firmware (PROTOCOLO.md 6.1)
FAST_MS, SLOW_MS, GAP_MS, REFR_MS, MA_MS = 8, 100, 5, 100, 4
RAZAO = 3.0
FRAC_PISO = 0.10
FIM_TENTATIVA_S = 1.5
BATIDAS_MAX = 16
FAIXAS_T1 = [(20, 220), (100, 450), (150, 450), (225, 375), (300, 450)]   # as de Codigo/exp_faixa_deteccao.py
FAIXA_FIRMWARE = (225, 375)


# ---------------------------------------------------------------------------------------------------------------------
# Arquivos da captura: CSV (t_us, ch1, ...) + JSON de metadados com o mesmo nome
# ---------------------------------------------------------------------------------------------------------------------
def gravar_csv(caminho: str, t_us: np.ndarray, canais: np.ndarray) -> None:
    """canais: matriz (C, n) de inteiros."""
    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["t_us"] + [f"ch{i + 1}" for i in range(canais.shape[0])])
        for k in range(len(t_us)):
            w.writerow([int(t_us[k])] + [int(c[k]) for c in canais])


def gravar_json(caminho: str, meta: dict) -> None:
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def ler_captura(caminho_csv: str, canal: int = 1) -> tuple[dict, np.ndarray, float]:
    """Le o CSV e o JSON irmao. Devolve (metadados, x, fs) com x em contagens do conversor, em grade UNIFORME.

    Quadros perdidos (saltos em t_us) viram trechos preenchidos por interpolacao linear; meta["lacunas_preenchidas"]
    conta as amostras preenchidas.
    """
    meta = {}
    j = os.path.splitext(caminho_csv)[0] + ".json"
    if os.path.exists(j):
        with open(j, encoding="utf-8") as f:
            meta = json.load(f)
    dados = np.genfromtxt(caminho_csv, delimiter=",", skip_header=1)
    if dados.ndim == 1:
        dados = dados[None, :]
    t = dados[:, 0] * 1e-6
    if not 1 <= canal < dados.shape[1]:
        raise ValueError(f"canal {canal} nao existe no arquivo")
    y = dados[:, canal]
    fs = float(meta.get("fs") or (len(t) - 1) / (t[-1] - t[0]))
    n = int(round((t[-1] - t[0]) * fs)) + 1
    grade = t[0] + np.arange(n) / fs
    if n != len(t) or np.max(np.abs(np.diff(t) - 1.0 / fs)) > 0.5 / fs:
        meta["lacunas_preenchidas"] = int(max(0, n - len(t)))
        y = np.interp(grade, t, y)
    return meta, np.asarray(y, dtype=float), fs


# ---------------------------------------------------------------------------------------------------------------------
# Envoltoria e regra de inicio
# ---------------------------------------------------------------------------------------------------------------------
def _ms(fs: float, ms: float) -> int:
    return max(1, int(round(ms * fs / 1000.0)))


def remover_nivel(x: np.ndarray) -> np.ndarray:
    return np.asarray(x, dtype=float) - np.median(x)


def envoltoria(x: np.ndarray, fs: float, lo: float, hi: float) -> np.ndarray:
    """Passa-faixa Butterworth de ordem 4 (causal), modulo, media movel de 4 ms (causal)."""
    if hi >= fs / 2:
        raise ValueError(f"faixa {lo}-{hi} Hz nao cabe em fs = {fs:g} Hz")
    sos = signal.butter(4, [lo / (fs / 2), hi / (fs / 2)], btype="band", output="sos")
    e = np.abs(signal.sosfilt(sos, remover_nivel(x)))
    m = _ms(fs, MA_MS)
    return np.convolve(e, np.ones(m) / m)[: len(e)]


def rapida_lenta(e: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """fast[t] = media de e nos proximos 8 ms; slow[t] = media nos 100 ms anteriores a uma folga de 5 ms (como realcont)."""
    n = len(e)
    c = np.concatenate([[0.0], np.cumsum(e)])
    i = np.arange(n)
    fa, sl, gp = _ms(fs, FAST_MS), _ms(fs, SLOW_MS), _ms(fs, GAP_MS)
    fast = (c[np.minimum(i + fa, n)] - c[i]) / fa
    a = np.maximum(i - sl - gp, 0)
    b = np.maximum(i - gp, 0)
    slow = (c[b] - c[a]) / np.maximum(b - a, 1)
    return fast, slow


def inicios_regra(e: np.ndarray, fs: float, piso: float, razao: float = RAZAO, refr_ms: float = REFR_MS) -> np.ndarray:
    """Indices (amostras) dos inicios de batida. Mesma regra de realcont.onsets_rule."""
    fast, slow = rapida_lenta(e, fs)
    cand = np.where((fast > razao * (slow + 1e-9)) & (fast > piso))[0]
    saida, ultimo, refr = [], -10 ** 9, _ms(fs, refr_ms)
    for i in cand:
        if i - ultimo > refr:
            saida.append(i)
            ultimo = i
    return np.array(saida, dtype=int)


def pico_tipico(e: np.ndarray, fs: float) -> float:
    """Mediana dos picos da envoltoria nas batidas (300 ms apos cada inicio), em duas passadas: a primeira com um piso
    provisorio de 5% do maximo; a segunda so le os picos. Equivale ao 'pico tipico do cadastro' da Secao 6.1."""
    prov = inicios_regra(e, fs, 0.05 * float(np.max(e)))
    if len(prov) == 0:
        return float(np.max(e))
    w = _ms(fs, 300)
    return float(np.median([e[i:i + w].max() for i in prov]))


def piso_do_sinal(e: np.ndarray, fs: float, frac: float = FRAC_PISO) -> float:
    return frac * pico_tipico(e, fs)


def para_taxa_alvo(x: np.ndarray, fs: float, alvo: float = FS_ALVO) -> tuple[np.ndarray, float]:
    """Leva o sinal a 1 kHz (como o firmware) por reamostragem polifasica com filtro antialiasing."""
    if abs(fs - alvo) < 1e-6:
        return np.asarray(x, dtype=float), fs
    from math import gcd
    up, down = int(round(alvo)), int(round(fs))
    g = gcd(up, down)
    return signal.resample_poly(remover_nivel(x), up // g, down // g), alvo


def segmentar_tentativas(inicios_s: np.ndarray, fim_s: float = FIM_TENTATIVA_S, maximo: int = BATIDAS_MAX) -> list[np.ndarray]:
    """Parte os inicios em tentativas: a tentativa acaba com fim_s de silencio ou com 16 batidas (Secao 6.1)."""
    grupos, atual = [], []
    for t in inicios_s:
        if atual and (t - atual[-1] > fim_s or len(atual) >= maximo):
            grupos.append(np.array(atual))
            atual = []
        atual.append(float(t))
    if atual:
        grupos.append(np.array(atual))
    return grupos


# ---------------------------------------------------------------------------------------------------------------------
# Sinal sintetico (SOMENTE para testes e --demo; nada disto e dado real)
# ---------------------------------------------------------------------------------------------------------------------
# Modos de uma "mesa": (frequencia Hz, constante de tempo s, amplitude em contagens). O 10% de cada modo e ln(10)*tau:
# 0,60 s -> 1,38 s e 0,056 s -> 0,13 s, parecidos com os valores medidos na base publica (1,41 s e 0,13 s).
MODOS_SINTETICOS = [(80.0, 0.60, 260.0), (140.0, 0.30, 180.0), (300.0, 0.056, 320.0), (340.0, 0.050, 260.0)]


def sinal_sintetico(fs: float, instantes_s, duracao_s: float, rng: np.random.Generator, ruido: float = 3.0,
                    bits: int = 12) -> np.ndarray:
    """Sinal de ADC (inteiros) com uma batida em cada instante: soma de senoides amortecidas + ruido + zumbido de 60 Hz."""
    n = int(duracao_s * fs)
    t = np.arange(n) / fs
    x = np.full(n, 2 ** (bits - 1), dtype=float)
    for ti in instantes_s:
        a = int(ti * fs)
        if a >= n:
            continue
        tau_t = t[a:] - t[a]
        ganho = rng.uniform(0.8, 1.2)
        for f, tau, amp in MODOS_SINTETICOS:
            x[a:] += ganho * amp * np.sin(2 * np.pi * f * tau_t + rng.uniform(0, 2 * np.pi)) * np.exp(-tau_t / tau) * \
                     np.minimum(1.0, tau_t / 0.002)
    x += rng.normal(0.0, ruido, n) + 2.0 * np.sin(2 * np.pi * 60.0 * t)
    return np.clip(np.round(x), 0, 2 ** bits - 1).astype(int)


def instantes_de_ritmo(padrao_norm, inicio_s: float, duracao_s: float) -> list[float]:
    """Instantes de uma execucao de um ritmo (K-1 intervalos normalizados que somam 1) que dura duracao_s."""
    t = [inicio_s]
    for p in padrao_norm:
        t.append(t[-1] + p * duracao_s)
    return t
