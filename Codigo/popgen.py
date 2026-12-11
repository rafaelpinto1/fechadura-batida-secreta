"""Populacao simulada de pessoas a partir de batidas-base.

Cada PESSOA e um conjunto de parametros fisicos que transforma uma batida-base
(real, dos dados publicos, ou fisica artificial) em "a batida desta pessoa":
  - ressonancia propria (frequencia f, fator Q, ganho g)      -> espectro da mao + porta
  - taxa de amortecimento extra (dtau)                         -> quanto a batida dura
  - acoplamento por canal c[4]                                 -> posicao e tamanho da mao
  - amplitude media a                                          -> forca habitual
Variacao dentro da pessoa (cada batida): amplitude, jitter de f, deslocamento no tempo, ruido.
Variacao entre sessoes (deriva): deslocamento aleatorio pequeno dos parametros da pessoa.

'alpha' escala quanto as pessoas diferem entre si; e CALIBRADO para igualar o erro
medido nas 15 pessoas reais (ver exp02). Tudo aqui e SIMULACAO: o resultado mede o que a
simulacao assume, e so ganha valor quando comparado com os dados reais.
"""
import numpy as np
from scipy import signal

FS = 1000.0


def physics_base_knock(rng, n=200, n_ch=4, fs=FS):
    """Batida-base artificial (usada nos testes): senoide amortecida + ruido, 4 canais."""
    t = np.arange(n) / fs
    f0 = rng.uniform(60, 140)
    tau = rng.uniform(25, 60)
    base = np.exp(-tau * t) * np.sin(2 * np.pi * f0 * t)
    X = np.stack([base * rng.uniform(0.6, 1.0) for _ in range(n_ch)])
    return X + rng.normal(0, 0.01, X.shape)


class Person:
    __slots__ = ("logf", "logq", "gdb", "dtau", "logc", "loga")

    def __init__(self, logf, logq, gdb, dtau, logc, loga):
        self.logf, self.logq, self.gdb, self.dtau, self.logc, self.loga = logf, logq, gdb, dtau, logc, loga

    def shifted(self, d):
        """d: vetor de deslocamentos (mesma ordem de 'to_vec')."""
        v = self.to_vec() + d
        return Person.from_vec(v)

    def to_vec(self):
        return np.concatenate([[self.logf, self.logq, self.gdb, self.dtau, self.loga], self.logc])

    @staticmethod
    def from_vec(v):
        return Person(v[0], v[1], v[2], v[3], np.array(v[5:9]), v[4])


# desvio-padrao "base" (alpha = 1) de cada parametro entre pessoas, na ordem to_vec
SD0 = np.array([0.35, 0.25, 4.0, 6.0, 0.35, 0.25, 0.25, 0.25, 0.25])
MU0 = np.array([np.log(110.0), np.log(3.0), 6.0, 8.0, 0.0, 0.0, 0.0, 0.0, 0.0])


def sample_people(n, alpha, rng):
    V = MU0 + alpha * SD0 * rng.standard_normal((n, len(MU0)))
    V[:, 3] = np.clip(V[:, 3], 0.0, None)
    return [Person.from_vec(v) for v in V]


def render(base, person, rng, fs=FS, sd_amp=0.18, sd_f=0.04, max_shift=3, noise=0.015):
    """Uma batida desta pessoa, a partir da batida-base (n_ch, T)."""
    n_ch, T = base.shape
    f = np.exp(person.logf + rng.normal(0, sd_f))
    f = np.clip(f, 20.0, fs / 2 * 0.9)
    q = np.exp(person.logq)
    b, a = signal.iirpeak(f / (fs / 2), q)
    g = 10 ** (person.gdb / 20)
    t = np.arange(T) / fs
    env = np.exp(-person.dtau * t)
    amp = np.exp(person.loga + rng.normal(0, sd_amp))
    shift = int(rng.integers(-max_shift, max_shift + 1))
    out = np.empty_like(base)
    c = np.exp(person.logc)
    for ch in range(n_ch):
        y = base[ch] + g * signal.lfilter(b, a, base[ch])
        y = y * env * c[ch] * amp
        out[ch] = np.roll(y, shift)
    out += rng.normal(0, noise, out.shape) * (np.abs(out).max() + 1e-9)
    return out


def session_shifts(n_sessions, alpha_s, rng):
    """Deriva por sessao: desvio pequeno nos parametros (fracao 'alpha_s' do desvio entre pessoas)."""
    return alpha_s * SD0 * rng.standard_normal((n_sessions, len(MU0)))


def iter_dataset(n_people, n_sessions, n_knocks, bases, alpha, alpha_s=0.15, seed=0, fs=FS, **kw):
    """Gerador: produz (p, s, k, w) sem guardar tudo (para milhares de pessoas)."""
    rng = np.random.default_rng(seed)
    people = sample_people(n_people, alpha, rng)
    for p, per in enumerate(people):
        sh = session_shifts(n_sessions, alpha_s, rng)
        for s in range(n_sessions):
            ps = per.shifted(sh[s])
            for k in range(n_knocks):
                yield p, s, k, render(bases[rng.integers(len(bases))], ps, rng, fs=fs, **kw)


def make_dataset(n_people, n_sessions, n_knocks, bases, alpha, alpha_s=0.15, seed=0, fs=FS, **kw):
    """Devolve (W[p,s,k,ch,T], pessoas). Use so para populacoes que cabem na memoria."""
    n_ch, T = bases[0].shape
    W = np.empty((n_people, n_sessions, n_knocks, n_ch, T), dtype=np.float32)
    for p, s, k, w in iter_dataset(n_people, n_sessions, n_knocks, bases, alpha, alpha_s, seed, fs, **kw):
        W[p, s, k] = w
    rng = np.random.default_rng(seed)
    return W, sample_people(n_people, alpha, rng)


# ---------------------------------------------------------------------------
# Populacao REALISTA: correlacao entre parametros, familias e quase-gemeos
# ---------------------------------------------------------------------------
# carregamentos do "tamanho da mao" (latente z) em cada parametro (ordem de to_vec):
# mao maior -> frequencia menor, Q maior, ganho maior, mais amortecimento, mais forca, mais acoplamento
LOAD = np.array([-0.8, 0.4, 0.5, 0.3, 0.6, 0.5, 0.5, 0.5, 0.5])


def sample_people_realistic(n, alpha, rng, a_size=0.55, p_family=0.18, fam_mean=3.0, w_family=0.7, p_twin=0.01, w_twin=0.96):
    """Gera n pessoas com: (1) fator comum 'tamanho da mao' (correlaciona parametros),
    (2) familias (p_family das pessoas pertencem a grupos de ~fam_mean que compartilham w_family da variancia),
    (3) quase-gemeos (p_twin das pessoas copiam outra com w_twin da variancia)."""
    d = len(MU0)
    z = rng.standard_normal((n, 1))
    eps = rng.standard_normal((n, d))
    core = a_size * LOAD * z + np.sqrt(1 - (a_size * LOAD) ** 2) * eps          # variancia ~ 1 por parametro
    # familias
    fam = -np.ones(n, dtype=int)
    idx = rng.permutation(n)[: int(n * p_family)]
    i = 0
    gid = 0
    while i < len(idx):
        sz = max(2, int(rng.poisson(fam_mean - 1)) + 1)
        grp = idx[i:i + sz]
        fam[grp] = gid
        gid += 1
        i += sz
    for g in range(gid):
        mem = np.where(fam == g)[0]
        shared = rng.standard_normal(d)
        core[mem] = np.sqrt(w_family) * shared + np.sqrt(1 - w_family) * core[mem]
    # gemeos: copia quase total de outra pessoa
    tw = rng.permutation(n)[: int(n * p_twin)]
    for t in tw:
        src = int(rng.integers(0, n))
        if src != t:
            core[t] = np.sqrt(w_twin) * core[src] + np.sqrt(1 - w_twin) * core[t]
    V = MU0 + alpha * SD0 * core
    V[:, 3] = np.clip(V[:, 3], 0.0, None)
    return [Person.from_vec(v) for v in V], fam


def _work(args):
    """Trabalho de um processo: gera e extrai caracteristicas de um bloco de pessoas."""
    (p0, p1, people_vecs, n_sessions, n_knocks, bases, seed, fam, alpha_s, kw, fs, fs_out, win) = args
    from features import extract
    from sigutil import decimate_aa
    rng = np.random.default_rng(seed)
    out = None
    for ip, v in enumerate(people_vecs):
        per = Person.from_vec(v)
        sh = session_shifts(n_sessions, alpha_s, rng)
        for s in range(n_sessions):
            ps = per.shifted(sh[s])
            for k in range(n_knocks):
                w = render(bases[rng.integers(len(bases))], ps, rng, fs=fs, **kw)
                if fs_out != fs:
                    w = decimate_aa(w, int(round(fs / fs_out)))
                if win is not None:
                    w = w[:, :win]
                f = extract(w, fs_out, fam)
                if out is None:
                    out = np.empty((len(people_vecs), n_sessions, n_knocks, len(f)), dtype=np.float32)
                out[ip, s, k] = f
    return p0, out


def build_features(people, n_sessions, n_knocks, bases, fam, alpha_s=0.15, seed=0, fs=FS, fs_out=None, win=None, workers=8, **kw):
    """X[p,s,k,d] em paralelo. 'fs_out' < fs reduz a taxa COM anti-aliasing; 'win' corta a janela (amostras)."""
    from concurrent.futures import ProcessPoolExecutor
    fs_out = fs_out or fs
    vecs = [p.to_vec() for p in people]
    n = len(vecs)
    chunk = max(1, n // (workers * 4))
    jobs = []
    for i, p0 in enumerate(range(0, n, chunk)):
        jobs.append((p0, min(n, p0 + chunk), vecs[p0:p0 + chunk], n_sessions, n_knocks, bases, seed * 100003 + i, fam, alpha_s, kw, fs, fs_out, win))
    X = None
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for p0, blk in ex.map(_work, jobs):
            if X is None:
                X = np.empty((n, n_sessions, n_knocks, blk.shape[-1]), dtype=np.float32)
            X[p0:p0 + blk.shape[0]] = blk
    return X
