"""Redes pequenas (TinyML) para embeddings de batida + custo analitico de memoria e tempo.

Ativacoes: relu | pau (Pade Activation Unit, versao segura de Molina et al. 2020).
O custo e um MODELO ANALITICO (nao e medida num ESP32).
"""
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F


class PAU(nn.Module):
    """Unidade de ativacao racional segura: P(x) / (1 + |b1 x + b2 x^2 + ...|). Inicia perto de leaky-ReLU."""

    def __init__(self, m=5, n=4):
        super().__init__()
        # coeficientes aproximam leaky-relu (valores de Molina et al. 2020, grau 5/4)
        a = torch.tensor([0.0229, 0.6003, 2.4261, 3.0522, 1.4820, 0.2523])[: m + 1]
        b = torch.tensor([1.1927, 4.4098, 0.9190, 0.5224])[:n]
        self.a = nn.Parameter(a.clone())
        self.b = nn.Parameter(b.clone())

    def forward(self, x):
        num = sum(self.a[i] * x ** i for i in range(len(self.a)))
        den = 1 + torch.abs(sum(self.b[j] * x ** (j + 1) for j in range(len(self.b))))
        return num / den


def make_act(name):
    return {"relu": nn.ReLU, "pau": PAU, "gelu": nn.GELU}[name]()


class DWBlock(nn.Module):
    def __init__(self, cin, cout, k, stride, act):
        super().__init__()
        self.dw = nn.Conv1d(cin, cin, k, stride, k // 2, groups=cin, bias=False)
        self.pw = nn.Conv1d(cin, cout, 1, bias=False)
        self.bn = nn.BatchNorm1d(cout)
        self.act = make_act(act)

    def forward(self, x):
        return self.act(self.bn(self.pw(self.dw(x))))


class TinyEmbed(nn.Module):
    """CNN 1-D separavel em profundidade -> embedding L2-normalizado."""

    def __init__(self, n_ch, width=8, depth=3, emb=16, k=5, act="relu"):
        super().__init__()
        layers, c = [], n_ch
        for i in range(depth):
            layers.append(DWBlock(c, width * (2 ** min(i, 2)), k, 2, act))
            c = width * (2 ** min(i, 2))
        self.body = nn.Sequential(*layers)
        self.head = nn.Linear(c, emb)

    def forward(self, x):
        h = self.body(x).mean(-1)
        return F.normalize(self.head(h), dim=-1)


def count_cost(model, n_ch, n_samples):
    """Parametros, bytes int8 de pesos, pico de ativacao (int8) e MACs, por inferencia."""
    params = sum(p.numel() for p in model.parameters())
    macs = 0
    peak = n_ch * n_samples
    L = n_samples
    c = n_ch
    for m in model.body:
        k = m.dw.kernel_size[0]
        s = m.dw.stride[0]
        Lout = (L + 2 * (k // 2) - k) // s + 1
        cout = m.pw.out_channels
        macs += c * k * Lout + c * cout * Lout
        # dois mapas vivos ao mesmo tempo (entrada e saida)
        peak = max(peak, c * L + c * Lout, c * Lout + cout * Lout)
        L, c = Lout, cout
    macs += c * model.head.out_features
    flash = params            # int8
    return {"params": int(params), "flash_bytes": int(flash), "ram_ativ_bytes": int(peak), "macs": int(macs)}


def est_latency_ms(macs, mhz=240.0, cycles_per_mac=6.0, act_cycles=0):
    """Latencia ESTIMADA: macs * ciclos/MAC / frequencia. cycles_per_mac e SUPOSICAO (int8 sem SIMD)."""
    return macs * cycles_per_mac / (mhz * 1e3) + act_cycles / (mhz * 1e3)


def triplet_train(model, Xw, epochs=30, lr=3e-3, batch=96, margin=0.3, seed=0, device="cpu"):
    """Xw: tensor (P, N, C, T) -> treina com triplet loss. Cada pessoa p tem N batidas de treino."""
    torch.manual_seed(seed)
    g = np.random.default_rng(seed)
    P, N = Xw.shape[:2]
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    model.train()
    for ep in range(epochs):
        steps = max(1, (P * N) // batch)
        for _ in range(steps):
            a_p = g.integers(0, P, batch)
            n_p = (a_p + g.integers(1, P, batch)) % P
            a_i = g.integers(0, N, batch); p_i = (a_i + g.integers(1, N, batch)) % N; n_i = g.integers(0, N, batch)
            A = Xw[a_p, a_i]; Pp = Xw[a_p, p_i]; Nn = Xw[n_p, n_i]
            ea, ep_, en = model(A), model(Pp), model(Nn)
            loss = F.relu((ea - ep_).pow(2).sum(-1) - (ea - en).pow(2).sum(-1) + margin).mean()
            opt.zero_grad(); loss.backward(); opt.step()
    model.eval()
    return model


@torch.no_grad()
def embed_all(model, Xw, bs=512):
    """Xw (..., C, T) -> (..., emb)"""
    shp = Xw.shape[:-2]
    flat = Xw.reshape(-1, *Xw.shape[-2:])
    out = []
    for i in range(0, len(flat), bs):
        out.append(model(flat[i:i + bs]))
    return torch.cat(out).reshape(*shp, -1).numpy()
