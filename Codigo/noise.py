"""Biblioteca de RUIDO EXTERNO (SIMULADO) que chega ao piezo da porta.

Tudo e gerado em taxa alta (FS_HI = 4 kHz) e so depois reduzido a 1 kHz, com ou sem filtro
anti-aliasing, para que o efeito de aliasing apareca de verdade (voz e grito tem energia acima de 500 Hz).
Os canais recebem ruido em MODO COMUM (a porta inteira vibra) com ganhos diferentes por canal;
batidas sao locais, entao a razao entre canais e uma pista para separar batida de ruido.

Niveis sao dados em dB RELATIVOS ao pico tipico de uma batida (SNR = -nivel). Todos os espectros e
duracoes sao parametros de modelo (suposicoes), citados em cada funcao.
"""
import numpy as np
from scipy import signal

FS_HI = 4000.0


def _lp(x, fc, fs=FS_HI, order=4):
    sos = signal.butter(order, fc / (fs / 2), btype="low", output="sos")
    return signal.sosfilt(sos, x)


def _bp(x, lo, hi, fs=FS_HI, order=4):
    sos = signal.butter(order, [lo / (fs / 2), min(hi, fs / 2 * 0.98) / (fs / 2)], btype="band", output="sos")
    return signal.sosfilt(sos, x)


def _env(T, rng, kind="hann"):
    return signal.windows.hann(T)


def caminhao(T, rng):
    """Caminhao passando: ronco 8-40 Hz + harmonicos do motor (25-35 Hz), envelope longo."""
    t = np.arange(T) / FS_HI
    n = _bp(rng.normal(size=T), 8, 40)
    f0 = rng.uniform(22, 35)
    eng = sum(np.sin(2 * np.pi * f0 * h * t + rng.uniform(0, 6.28)) / h for h in (1, 2, 3))
    return (n * 0.6 + eng * 0.4) * signal.windows.hann(T)


def onibus_carro(T, rng):
    t = np.arange(T) / FS_HI
    n = _bp(rng.normal(size=T), 10, 70)
    return n * np.exp(-((t - t.mean()) ** 2) / (2 * (T / FS_HI / 5) ** 2))


def crianca_grito(T, rng):
    """Grito: f0 700-1100 Hz com harmonicos e rajadas (energia acima de 500 Hz: alias se sem filtro)."""
    t = np.arange(T) / FS_HI
    f0 = rng.uniform(700, 1100) * (1 + 0.05 * np.sin(2 * np.pi * rng.uniform(4, 7) * t))
    ph = 2 * np.pi * np.cumsum(f0) / FS_HI
    x = sum(np.sin(h * ph) / h for h in (1, 2, 3)) + 0.3 * _bp(rng.normal(size=T), 1000, 1900)
    gate = (np.sin(2 * np.pi * rng.uniform(1.5, 3) * t) > -0.3).astype(float)
    return x * np.convolve(gate, np.ones(40) / 40, "same")


def crianca_choro(T, rng):
    """Choro: f0 350-550 Hz com vibrato, soluços de 0,6-1,2 s."""
    t = np.arange(T) / FS_HI
    f0 = rng.uniform(350, 550) * (1 + 0.08 * np.sin(2 * np.pi * rng.uniform(5, 8) * t))
    ph = 2 * np.pi * np.cumsum(f0) / FS_HI
    x = sum(np.sin(h * ph) / h for h in (1, 2, 3, 4))
    gate = np.clip(np.sin(2 * np.pi * rng.uniform(0.8, 1.6) * t), 0, 1)
    return x * gate


def voz_conversa(T, rng):
    """Voz: f0 100-220 Hz, formantes, modulacao silabica 3-5 Hz."""
    t = np.arange(T) / FS_HI
    f0 = rng.uniform(100, 220) * (1 + 0.1 * np.sin(2 * np.pi * rng.uniform(0.3, 0.8) * t))
    ph = 2 * np.pi * np.cumsum(f0) / FS_HI
    src = sum(np.sin(h * ph) / h for h in range(1, 12))
    x = _bp(src, 300, 800) + 0.5 * _bp(src, 1200, 1800)
    syl = 0.5 * (1 + np.sin(2 * np.pi * rng.uniform(3, 5) * t + rng.uniform(0, 6.28)))
    return x * syl


def porta_batendo(T, rng):
    """Porta (propria ou vizinha) batendo: impulso forte de baixa frequencia que decai rapido. PARECE batida."""
    t = np.arange(T) / FS_HI
    f = rng.uniform(25, 70)
    x = np.sin(2 * np.pi * f * t) * np.exp(-rng.uniform(8, 20) * t)
    pos = int(rng.integers(0, max(1, T // 3)))
    out = np.zeros(T); out[pos:] = x[: T - pos]
    return out


def passos(T, rng):
    """Passos proximos: impactos de 20-80 Hz a 1,6-2,2 Hz."""
    t = np.arange(T) / FS_HI
    out = np.zeros(T)
    step = int(FS_HI / rng.uniform(1.6, 2.2))
    for i in range(int(rng.integers(0, step)), T, step):
        seg = min(400, T - i)
        out[i:i + seg] += np.sin(2 * np.pi * rng.uniform(20, 80) * t[:seg]) * np.exp(-rng.uniform(15, 40) * t[:seg]) * rng.uniform(0.5, 1)
    return out


def geladeira_hum(T, rng):
    """Compressor + rede eletrica 60 Hz e harmonicos (Brasil), rajadas periodicas."""
    t = np.arange(T) / FS_HI
    hum = sum(np.sin(2 * np.pi * 60 * h * t + rng.uniform(0, 6.28)) / h for h in (1, 2, 3, 5))
    gate = (np.sin(2 * np.pi * rng.uniform(0.05, 0.2) * t) > 0).astype(float)
    return hum * np.convolve(gate, np.ones(400) / 400, "same")


def rede_eletrica(T, rng):
    t = np.arange(T) / FS_HI
    return sum(np.sin(2 * np.pi * 60 * h * t + rng.uniform(0, 6.28)) / h for h in (1, 2, 3))


def vento_chuva(T, rng):
    """Vento (ruido rosa lento) + chuva (gotas Poisson)."""
    w = _lp(rng.normal(size=T), 50)
    drops = np.zeros(T)
    for i in np.where(rng.random(T) < 0.004)[0]:
        seg = min(60, T - i)
        drops[i:i + seg] += rng.uniform(0.3, 1.0) * np.exp(-np.arange(seg) / 8.0)
    return 0.6 * w / (w.std() + 1e-9) + 0.4 * drops


def obra_britadeira(T, rng):
    """Britadeira: impactos 20-30 Hz com harmonicos fortes."""
    t = np.arange(T) / FS_HI
    f = rng.uniform(18, 30)
    saw = signal.sawtooth(2 * np.pi * f * t, 0.1)
    return _bp(saw, 10, 400) * rng.uniform(0.8, 1.2)


def musica_grave(T, rng):
    t = np.arange(T) / FS_HI
    bpm = rng.uniform(90, 140) / 60
    kick = np.exp(-((t * bpm) % 1) * 12) * np.sin(2 * np.pi * rng.uniform(45, 90) * t)
    return kick


def vizinho_bate_parede(T, rng):
    """Batidas de OUTRA estrutura (parede vizinha): chegam atenuadas, mais graves, com razao entre canais invertida."""
    t = np.arange(T) / FS_HI
    out = np.zeros(T)
    for pos in sorted(rng.integers(0, max(1, T - 300), size=int(rng.integers(2, 5)))):
        seg = min(300, T - pos)
        out[pos:pos + seg] += np.sin(2 * np.pi * rng.uniform(40, 110) * t[:seg]) * np.exp(-rng.uniform(15, 35) * t[:seg])
    return out


def raspagem_animal(T, rng):
    """Gato/cachorro raspando: muitos impactos curtos de alta frequencia relativa."""
    out = np.zeros(T)
    for i in np.where(rng.random(T) < 0.01)[0]:
        seg = min(40, T - i)
        out[i:i + seg] += rng.uniform(0.2, 0.8) * np.exp(-np.arange(seg) / 5.0) * np.sign(rng.normal())
    return _bp(out, 100, 1500)


def wifi_adc(T, rng):
    """Rajadas de corrente do radio (beacon a cada ~102 ms) que ondulam a tensao de referencia do ADC."""
    out = np.zeros(T)
    step = int(0.1024 * FS_HI)
    for i in range(int(rng.integers(0, step)), T, step):
        seg = min(40, T - i)
        out[i:i + seg] += np.exp(-np.arange(seg) / 6.0) * rng.uniform(0.6, 1.0)
    return out


NOISES = {
    "caminhao": caminhao, "onibus_carro": onibus_carro, "crianca_grito": crianca_grito,
    "crianca_choro": crianca_choro, "voz_conversa": voz_conversa, "porta_batendo": porta_batendo,
    "passos": passos, "geladeira_60Hz": geladeira_hum, "rede_eletrica": rede_eletrica,
    "vento_chuva": vento_chuva, "obra_britadeira": obra_britadeira, "musica_grave": musica_grave,
    "vizinho_bate_parede": vizinho_bate_parede, "raspagem_animal": raspagem_animal, "wifi_adc": wifi_adc,
}

# acoplamento do ar para a estrutura: ruido AEREO entra na porta com forte atenuacao; o ESTRUTURAL (caminhao, passos, porta) entra direto.
# valor = ganho relativo (dB) antes de aplicar o nivel pedido; so serve para ordenar tipos.
COUPLING_DB = {"crianca_grito": -14, "crianca_choro": -12, "voz_conversa": -18, "vento_chuva": -8, "musica_grave": -6,
               "caminhao": 0, "onibus_carro": 0, "passos": 0, "porta_batendo": 0, "vizinho_bate_parede": -6,
               "obra_britadeira": 0, "geladeira_60Hz": -4, "rede_eletrica": -10, "raspagem_animal": -3, "wifi_adc": -20}


def render_noise(kind, dur_s, level_db, n_ch=4, rng=None, antialias=True, fs_out=1000.0, chan_gain_sd=0.3):
    """Ruido (n_ch, dur_s*fs_out) com pico = 10**(level_db/20) (batida tipica = 1.0).
    level_db e o nivel do ruido em relacao ao pico da batida, JA incluindo o acoplamento."""
    rng = rng or np.random.default_rng()
    T = int(dur_s * FS_HI)
    base = NOISES[kind](T, rng)
    base = base / (np.abs(base).max() + 1e-12)
    g = np.exp(rng.normal(0, chan_gain_sd, n_ch)); g /= g.max()
    X = base[None, :] * g[:, None] * 10 ** (level_db / 20)
    f = int(FS_HI / fs_out)
    if antialias:
        return signal.decimate(X, f, ftype="iir", zero_phase=True, axis=-1)
    return X[:, ::f]


def ambient_stream(dur_s, fs=1000.0, n_ch=4, rng=None, base_db=-38.0, events=None, antialias=True):
    """Fluxo continuo: ruido de fundo + eventos (lista de (tipo, inicio_s, duracao_s, nivel_db))."""
    rng = rng or np.random.default_rng()
    n = int(dur_s * fs)
    x = rng.normal(0, 10 ** (base_db / 20) / 3, (n_ch, n))
    labels = []
    for kind, t0, d, lvl in (events or []):
        seg = render_noise(kind, d, lvl, n_ch, rng, antialias, fs)
        a = int(t0 * fs); b = min(n, a + seg.shape[1])
        x[:, a:b] += seg[:, : b - a]
        labels.append((kind, t0, d, lvl))
    return x, labels
