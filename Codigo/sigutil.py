"""Utilitarios de sinal para batidas (piezo, 1 kHz nos dados publicos).

Tudo aqui e usado igual nos dados reais e nos simulados.
"""
import numpy as np
from scipy import signal


def bandpass(x, fs, lo, hi, order=4):
    nyq = fs / 2
    hi = min(hi, nyq * 0.95)
    sos = signal.butter(order, [lo / nyq, hi / nyq], btype="band", output="sos")
    return signal.sosfiltfilt(sos, x, axis=-1)


def decimate_aa(x, factor):
    """Reduz a taxa por 'factor' COM filtro anti-aliasing (passa-baixa antes)."""
    if factor == 1:
        return x
    return signal.decimate(x, factor, ftype="iir", zero_phase=True, axis=-1)


def decimate_naive(x, factor):
    """Reduz a taxa SEM filtro (so pega 1 a cada 'factor'): provoca aliasing."""
    return x[..., ::factor]


def adc(x, bits=12, full_scale=None, noise_lsb=0.0, rng=None):
    """Modelo simples de ADC: ruido em LSB + quantizacao uniforme de 'bits' bits."""
    if full_scale is None:
        full_scale = np.max(np.abs(x)) * 1.05 + 1e-12
    lsb = 2 * full_scale / (2 ** bits)
    y = x.copy()
    if noise_lsb > 0:
        rng = rng or np.random.default_rng(0)
        y = y + rng.normal(0, noise_lsb * lsb, size=y.shape)
    y = np.clip(np.round(y / lsb) * lsb, -full_scale, full_scale)
    return y


def detect_knocks(x, fs, thr_k=6.0, refractory_s=0.12, win=0.5):
    """Detector por energia: devolve indices de inicio. x = 1-D (soma dos canais)."""
    env = np.abs(x)
    k = max(1, int(0.004 * fs))
    env = np.convolve(env, np.ones(k) / k, mode="same")
    base = np.median(env)
    mad = np.median(np.abs(env - base)) + 1e-12
    thr = base + thr_k * 1.4826 * mad
    idx, i, n = [], 0, len(env)
    gap = int(refractory_s * fs)
    while i < n:
        if env[i] > thr:
            idx.append(i)
            i += gap
        else:
            i += 1
    return np.array(idx, dtype=int)


def cut_window(x, start, n_before, n_after):
    """Recorta [start-n_before, start+n_after) com zero-padding nas bordas."""
    n = x.shape[-1]
    lo, hi = start - n_before, start + n_after
    out = np.zeros(x.shape[:-1] + (n_after + n_before,), dtype=float)
    a, b = max(lo, 0), min(hi, n)
    out[..., a - lo:b - lo] = x[..., a:b]
    return out
