"""Extracao de caracteristicas de uma batida (janela multicanal) e seu custo.

Cada familia de caracteristicas tem um custo analitico (bytes de RAM de pico e MACs)
usado no estudo de fronteira memoria x erro. O custo e um MODELO, nao uma medida.
"""
import numpy as np


def _env(x, k):
    return np.convolve(np.abs(x), np.ones(k) / k, mode="same")


def feat_time(w, fs):
    """Dominio do tempo, por canal: pico, rms, tempo do pico, constante de decaimento, duracao."""
    out = []
    for c in range(w.shape[0]):
        x = w[c]
        k = max(1, int(0.003 * fs))
        e = _env(x, k) + 1e-9
        ip = int(np.argmax(e))
        peak = e[ip]
        rms = np.sqrt(np.mean(x ** 2) + 1e-18)
        # constante de decaimento: inclinacao do log-envelope depois do pico
        seg = np.log(e[ip: ip + int(0.12 * fs)] + 1e-9)
        t = np.arange(len(seg)) / fs
        tau = -np.polyfit(t, seg, 1)[0] if len(seg) > 4 else 0.0
        dur = np.sum(e > 0.2 * peak) / fs
        out += [np.log(peak + 1e-9), np.log(rms + 1e-9), ip / fs, np.clip(tau, 0, 400), dur]
    return np.array(out)


def feat_bands(w, fs, nb=8, lo=5.0, hi=None):
    """Energia (log) em nb faixas de frequencia, por canal, via FFT."""
    hi = hi or fs / 2 * 0.95
    edges = np.linspace(lo, hi, nb + 1)
    out = []
    for c in range(w.shape[0]):
        sp = np.abs(np.fft.rfft(w[c] * np.hanning(w.shape[1]))) ** 2
        fr = np.fft.rfftfreq(w.shape[1], 1 / fs)
        tot = sp.sum() + 1e-18
        for b in range(nb):
            m = (fr >= edges[b]) & (fr < edges[b + 1])
            out.append(np.log(sp[m].sum() / tot + 1e-9))
    return np.array(out)


def feat_centroid(w, fs):
    out = []
    for c in range(w.shape[0]):
        sp = np.abs(np.fft.rfft(w[c] * np.hanning(w.shape[1])))
        fr = np.fft.rfftfreq(w.shape[1], 1 / fs)
        cen = (fr * sp).sum() / (sp.sum() + 1e-12)
        spread = np.sqrt(((fr - cen) ** 2 * sp).sum() / (sp.sum() + 1e-12))
        out += [cen, spread]
    return np.array(out)


def feat_xchan(w):
    """Razoes de energia entre canais (acoplamento/posicao)."""
    e = np.log(np.sqrt((w ** 2).mean(axis=1)) + 1e-9)
    return e - e.mean()


FAMILIES = {
    "tempo": lambda w, fs: feat_time(w, fs),
    "bandas4": lambda w, fs: feat_bands(w, fs, 4),
    "bandas8": lambda w, fs: feat_bands(w, fs, 8),
    "bandas16": lambda w, fs: feat_bands(w, fs, 16),
    "centroide": lambda w, fs: feat_centroid(w, fs),
    "canais": lambda w, fs: feat_xchan(w),
}


def extract(w, fs, families):
    return np.concatenate([FAMILIES[f](w, fs) for f in families])


def family_cost(name, n_samples, n_ch):
    """Custo analitico por caracteristica: (RAM_pico_bytes, MACs). float32 = 4 bytes.

    RAM de pico = janela (n_samples*n_ch*2 bytes int16) e buffers de trabalho da familia.
    """
    win = n_samples * n_ch * 2
    if name == "tempo":
        return n_ch * (n_samples * 4), n_ch * n_samples * 6
    if name.startswith("bandas"):
        nb = int(name[6:])
        # FFT in-place real de n_samples pontos (4 bytes) + acumuladores
        return n_ch * (n_samples * 4 + nb * 4), n_ch * int(n_samples * np.log2(max(n_samples, 2)) * 2)
    if name == "centroide":
        return n_ch * (n_samples * 4), n_ch * int(n_samples * np.log2(max(n_samples, 2)) * 2)
    if name == "canais":
        return n_ch * 4, n_ch * n_samples * 2
    return win, 0
