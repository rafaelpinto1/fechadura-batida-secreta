"""Modelo de referencia do nucleo do firmware (fechadura.ino), sem hardware.

Replica, passo a passo e na mesma aritmetica (filtro em float32, somas correntes e decisao em float64), o que o firmware faz:
  filtro.cpp     projeto Butterworth passa-faixa de ordem 4 em 4 biquads, DF2T em float32, estado inicial em regime
  deteccao.cpp   envoltoria (media movel de 4), janelas rapida (8) e lenta (100) com folga de 5, regra de inicio
  decisao.cpp    intervalos normalizados, distancia euclidiana, margem, padrao do cadastro, mediana
  autoteste.cpp  gerador de sinal sintetico inteiro (xorshift32 + rajadas de 250 Hz com decaimento inteiro)

Diferencas esperadas entre o firmware e este modelo: o compilador do firmware pode fundir multiplicar-somar (FMA) em float,
o que muda o ultimo bit de alguns valores de float32. Por isso o autoteste compara instantes de inicio com tolerancia de
+-2 amostras e margens com +-0,01, e nao bit a bit.

Referencias: Codigo/realcont.py (onsets_rule), ferramentas/protocolo.py (decidir, padrao_do_cadastro), PROTOCOLO.md Secao 6.
"""
from __future__ import annotations

import cmath
import math
from typing import Sequence

import numpy as np

# --- parametros do contrato (iguais a parametros.h) ---------------------------------------------------------------------
FS = 1000
N_MA, N_JR, N_FOLGA, N_JL = 4, 8, 5, 100
N_BUF = N_JR + N_FOLGA + N_JL            # 113
RHO = 3.0
EPS = 1e-9
N_REFRATARIO = 100
N_PICO_JAN = 300
K_MIN, K_MAX = 4, 16
PISO_FRACAO = 0.10
LO_PADRAO, HI_PADRAO = 225.0, 375.0
F32 = np.float32


# --- filtro -----------------------------------------------------------------------------------------------------------
def projetar_sos(lo: float, hi: float, fs: float, n: int = 4):
    """Mesma conta de FiltroBanda::projetar. Devolve lista de (b0, b1, b2, a1, a2) em float64."""
    wlo = 2 * fs * math.tan(math.pi * lo / fs)
    whi = 2 * fs * math.tan(math.pi * hi / fs)
    bw = whi - wlo
    wo = math.sqrt(wlo * whi)
    zs = []
    for k in range(n):
        ang = math.pi * (2 * k + n + 1) / (2.0 * n)
        p = complex(math.cos(ang), math.sin(ang))
        q = p * (bw / 2)
        r = cmath.sqrt(q * q - complex(wo * wo, 0))
        for bp in (q + r, q - r):
            z = (2 * fs + bp) / (2 * fs - bp)
            if z.imag > 0 and len(zs) < n:
                zs.append(z)
    assert len(zs) == n
    zs.sort(key=abs)
    w0 = 2 * math.atan(wo / (2 * fs))
    secoes = []
    for z in zs:
        a1, a2 = -2 * z.real, abs(z) ** 2
        e1, e2 = cmath.exp(-1j * w0), cmath.exp(-2j * w0)
        g = abs(1 + a1 * e1 + a2 * e2) / abs(1 - e2)
        secoes.append((g, 0.0, -g, a1, a2))
    return secoes


def secoes_f32(secoes):
    return [tuple(F32(v) for v in s) for s in secoes]


def magnitude(secoes, f: float, fs: float) -> float:
    w = 2 * math.pi * f / fs
    e1, e2 = cmath.exp(-1j * w), cmath.exp(-2j * w)
    m = 1.0
    for b0, b1, b2, a1, a2 in secoes:
        m *= abs(float(b0) + float(b1) * e1 + float(b2) * e2) / abs(1 + float(a1) * e1 + float(a2) * e2)
    return m


class Filtro:
    def __init__(self, secoes):
        self.s = secoes_f32(secoes)
        self.z1 = [F32(0)] * len(self.s)
        self.z2 = [F32(0)] * len(self.s)
        self.primeira = True

    def processar(self, x: float):
        x = F32(x)
        if self.primeira:
            self.primeira = False
            b0, b1, b2, a1, a2 = self.s[0]
            self.z1[0] = (b1 + b2) * x
            self.z2[0] = b2 * x
            for i in range(1, len(self.s)):
                self.z1[i] = F32(0)
                self.z2[i] = F32(0)
        v = x
        for i, (b0, b1, b2, a1, a2) in enumerate(self.s):
            y = b0 * v + self.z1[i]
            self.z1[i] = b1 * v - a1 * y + self.z2[i]
            self.z2[i] = b2 * v - a2 * y
            v = y
        return v


# --- detector ---------------------------------------------------------------------------------------------------------
class Detector:
    def __init__(self, secoes, theta: float):
        self.filtro = Filtro(secoes)
        self.theta = float(F32(theta))          # o firmware guarda theta como float e compara em double
        self.ma = [F32(0)] * N_MA
        self.ma_pos = 0
        self.ma_soma = 0.0
        self.anel = [F32(0)] * N_BUF
        self.cab = 0
        self.n = 0
        self.soma_a = 0.0
        self.soma_b = 0.0
        self.e = F32(0)
        self.a = 0.0
        self.b = 0.0
        self.cheio = False
        self.ultimo = -10 ** 9

    def processar(self, raw: int, idx: int):
        """Devolve o instante de inicio (idx - 8) ou None."""
        y = self.filtro.processar(raw)
        ab = F32(abs(y))
        self.ma_soma += float(ab) - float(self.ma[self.ma_pos])
        self.ma[self.ma_pos] = ab
        self.ma_pos = (self.ma_pos + 1) % N_MA
        e = F32(self.ma_soma / N_MA)
        self.e = e
        nova = (self.cab + 1) % N_BUF
        sai_b = float(self.anel[nova])
        self.anel[nova] = e
        self.cab = nova
        self.n += 1
        lag = lambda k: float(self.anel[(self.cab - k) % N_BUF])
        self.soma_a += float(e) - lag(N_JR)
        self.soma_b += lag(N_JR + N_FOLGA) - sai_b
        self.a = self.soma_a / N_JR
        self.b = self.soma_b / N_JL
        if self.n >= N_BUF:
            self.cheio = True
        if self.cheio and self.a > RHO * (self.b + EPS) and self.a > self.theta and (idx - self.ultimo) > N_REFRATARIO:
            self.ultimo = idx
            return idx - N_JR
        return None


# --- gerador de sinal sintetico (inteiro, identico ao do firmware) ---------------------------------------------------
TOM = (0, 1, 0, -1)          # tom de fs/4 = 250 Hz, dentro da faixa 225 a 375 Hz


class Gerador:
    def __init__(self, seed: int, ruido: int, amp0: int, decai_num: int, comp: int, inicios_ms: Sequence[int]):
        self.x = seed & 0xFFFFFFFF
        self.ruido = ruido
        self.ini = [int(m) * FS // 1000 for m in inicios_ms]
        self.amp = []
        a = amp0
        for _ in range(comp):
            self.amp.append(a)
            a = (a * decai_num) >> 8
        self.comp = comp
        self.i = 0

    def proximo(self) -> int:
        x = self.x
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.x = x
        v = 2048 + (x % (2 * self.ruido + 1)) - self.ruido
        for s in self.ini:
            j = self.i - s
            if 0 <= j < self.comp:
                v += self.amp[j] * TOM[j & 3]
        self.i += 1
        return max(0, min(4095, v))


def rodar_caso(secoes, theta: float, seed, ruido, amp0, decai, comp, inicios_ms, dur_ms):
    """Roda o detector sobre o caso. Devolve (inicios idx-8, picos) como o nucleo: pico = max de e na janela de 300
    amostras a partir do inicio, cortada pelo proximo inicio."""
    g = Gerador(seed, ruido, amp0, decai, comp, inicios_ms)
    d = Detector(secoes, theta)
    inicios, picos = [], []
    for i in range(dur_ms * FS // 1000):
        idx = i + 1
        on = d.processar(g.proximo(), idx)
        e = float(d.e)
        if on is not None and len(inicios) < 16:
            inicios.append(on)
            picos.append(e)
        if inicios and (idx - inicios[-1]) < N_PICO_JAN and e > picos[-1]:
            picos[-1] = e
    return inicios, picos


# --- decisao ----------------------------------------------------------------------------------------------------------
def intervalos(t: Sequence[int]):
    tot = float(t[-1]) - float(t[0])
    return [(float(b) - float(a)) / tot for a, b in zip(t[:-1], t[1:])]


def distancia(r, p) -> float:
    return math.sqrt(sum((x - float(y)) ** 2 for x, y in zip(r, p)))


def padrao_do_cadastro(execs):
    k = len(execs[0])
    vs = [intervalos(e) for e in execs]
    return [float(F32(sum(v[i] for v in vs) / len(vs))) for i in range(k - 1)]


def mediana(v):
    v = sorted(float(F32(x)) for x in v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def decidir(inicios, p, delta):
    if len(inicios) != len(p) + 1:
        return None, None
    d = distancia(intervalos(inicios), p)
    return d <= delta, delta - d
