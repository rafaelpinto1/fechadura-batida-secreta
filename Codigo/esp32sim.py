"""ESP32 VIRTUAL: modelo de recursos + inferencia int8 reproduzida em software.

NAO e um emulador de instrucoes. Os numeros do chip abaixo sao PREMISSAS tiradas da folha de dados
e da pratica comum, dadas como FAIXAS (min, tipico, max) e variadas nas varreduras. Devem ser
substituidas por medidas no hardware real (contador de ciclos, medidor de corrente) quando existir.
"""
import math
from dataclasses import dataclass, field

import numpy as np
import torch

# ------------------------------- constantes (premissas) -------------------------------
CHIP = {
    "sram_total_kb": 520,
    "ram_livre_app_kb": {"min": 120, "tipico": 180, "max": 260},      # depois de Wi-Fi, FreeRTOS e pilha TLS
    "tls_pico_kb": {"min": 36, "tipico": 52, "max": 70},              # mbedTLS durante o handshake
    "flash_total_mb": 4,
    "flash_app_livre_kb": {"min": 600, "tipico": 1100, "max": 1500},
    "cpu_mhz": 240,
    "ciclos_por_mac_int8": {"min": 4, "tipico": 10, "max": 20},       # C puro sem SIMD (S3 com vetor e bem menor)
    "ciclos_por_butterfly_fft_float": {"min": 20, "tipico": 40, "max": 70},
    "adc_bits_nominal": 12, "adc_enob": {"min": 8.5, "tipico": 9.5, "max": 10.5},
    "adc_inl_lsb": {"min": 2, "tipico": 6, "max": 12},                # nao linearidade
    "adc_ruido_lsb_rms": {"min": 1.5, "tipico": 3.0, "max": 6.0},
    "adc_taxa_max_hz": 20000,
    "corrente_ma": {"cpu_240": 45, "wifi_tx": 240, "wifi_rx": 100, "modem_sleep": 22, "light_sleep": 0.8, "deep_sleep": 0.01,
                    "servo_pico": 450, "servo_movendo": 160},
    "nvs_ciclos_por_setor": 100000,
}


def pick(key, mode="tipico"):
    v = CHIP[key]
    return v[mode] if isinstance(v, dict) else v


# --------------------------------------- ADC ---------------------------------------
def adc_esp32(x, mode="tipico", rng=None, vref_ripple=0.0, bits=12, fs_full=None):
    """ADC do ESP32: quantizacao, ruido e nao linearidade (curva em S suave). x em unidades relativas (-1..1)."""
    rng = rng or np.random.default_rng(0)
    fs_full = fs_full or (np.abs(x).max() * 1.1 + 1e-12)
    lsb = 2 * fs_full / (2 ** bits)
    inl = pick("adc_inl_lsb", mode) * lsb
    noise = pick("adc_ruido_lsb_rms", mode) * lsb
    y = x + inl * np.sin(2 * np.pi * x / (2 * fs_full)) * 0.5            # nao linearidade
    y = y + rng.normal(0, noise, size=x.shape)
    if vref_ripple:
        y = y * (1 + vref_ripple * rng.normal(size=x.shape[-1]))
    return np.clip(np.round(y / lsb) * lsb, -fs_full, fs_full)


# ------------------------------- orcamento de RAM/Flash -------------------------------
@dataclass
class Pipeline:
    fs: float = 1000.0
    window: int = 200
    n_ch: int = 4
    feat_families: tuple = ("tempo", "bandas8", "centroide", "canais")
    model_params: int = 0
    model_peak_act: int = 0
    model_macs: int = 0
    n_templates: int = 1
    template_bytes: int = 0
    mqtt_tls: bool = True
    extra: dict = field(default_factory=dict)


def ram_budget(p: Pipeline, mode="tipico"):
    """Pico de RAM (bytes). Janela e buffers vivos ao mesmo tempo; o TLS NAO coincide com a inferencia se o
    firmware serializa as tarefas, mas aqui o pior caso soma os dois (flag 'concorrente')."""
    from features import family_cost
    adc_ring = p.fs * 0.5 * p.n_ch * 2                                        # 0,5 s de anel em int16
    window = p.window * p.n_ch * 2
    feat = max([family_cost(f, p.window, p.n_ch)[0] for f in p.feat_families] + [0])
    model = p.model_peak_act
    infer_peak = adc_ring + window + max(feat, model)
    tls = pick("tls_pico_kb", mode) * 1024 if p.mqtt_tls else 0
    return {"anel_adc": adc_ring, "janela": window, "feat": feat, "modelo_ativ": model, "pico_inferencia": infer_peak,
            "tls_handshake": tls, "pico_concorrente": infer_peak + tls,
            "livre_app": pick("ram_livre_app_kb", mode) * 1024}


def flash_budget(p: Pipeline, mode="tipico"):
    lut = 256 * 1 * 2                                                         # tabela da ativacao
    return {"pesos_int8": p.model_params, "templates": p.n_templates * p.template_bytes + lut,
            "livre_app": pick("flash_app_livre_kb", mode) * 1024}


# ------------------------------------ ciclos e tempo ------------------------------------
def cycles_inference(p: Pipeline, mode="tipico"):
    from features import family_cost
    cmac = pick("ciclos_por_mac_int8", mode)
    cfft = pick("ciclos_por_butterfly_fft_float", mode)
    feat_c = 0
    for f in p.feat_families:
        macs = family_cost(f, p.window, p.n_ch)[1]
        feat_c += macs * (cfft / 2 if f.startswith("bandas") or f == "centroide" else 4)
    return int(feat_c + p.model_macs * cmac)


def latency_ms(cycles):
    return cycles / (pick("cpu_mhz") * 1e3)


def adc_headroom(p: Pipeline, cycles):
    """Folga em tempo real: o processamento de uma batida tem que terminar antes de a proxima janela encher.
    Retorna (tempo_ms, janela_ms, folga)."""
    t = latency_ms(cycles)
    jan = p.window / p.fs * 1000
    return t, jan, (jan - t) / jan


# ------------------------------------ energia e bateria ------------------------------------
def energy_day(knocks_per_day=20, listening="modem_sleep", uses_wifi_always=True, telemetry_per_day=60,
               infer_ms=5.0, servo_s=1.0, mode="tipico"):
    """mAh por dia. 'listening': 'always_on' (CPU+ADC o tempo todo), 'modem_sleep', 'light_sleep', 'wake_on_knock' (deep sleep + gatilho analogico)."""
    ma = CHIP["corrente_ma"]
    base = {"always_on": ma["cpu_240"] + 5, "modem_sleep": ma["modem_sleep"], "light_sleep": ma["light_sleep"] + 0.2,
            "wake_on_knock": ma["deep_sleep"] + 0.02}[listening]
    base_mah = base * 24
    wake_s = 0.6 if listening in ("wake_on_knock", "light_sleep") else 0.0      # tempo para acordar, ler a batida e decidir
    inf_mah = knocks_per_day * ((infer_ms / 1000 + wake_s) * ma["cpu_240"]) / 3600
    servo_mah = knocks_per_day * 0.5 * (servo_s * ma["servo_movendo"] + 0.15 * ma["servo_pico"]) / 3600
    tx_mah = telemetry_per_day * (0.12 * ma["wifi_tx"]) / 3600 * (1 if not uses_wifi_always else 1)
    if listening in ("wake_on_knock", "light_sleep"):
        tx_mah += telemetry_per_day * 2.5 * 90 / 3600                       # reconectar ao Wi-Fi + TLS a cada evento
    return base_mah + inf_mah + servo_mah + tx_mah


def battery_life_days(mah_day, battery_mah=2600, derate=0.8):
    return battery_mah * derate / max(mah_day, 1e-9)


# ------------------------------------ desgaste da flash (NVS) ------------------------------------
def flash_wear_years(updates_per_day, sectors=2, mode="tipico"):
    """Anos ate esgotar os ciclos de escrita, com NVS espalhando as escritas em 'sectors' setores."""
    return pick("nvs_ciclos_por_setor") * sectors / max(updates_per_day, 1e-9) / 365


# ------------------------------------ int8 reproduzido em software ------------------------------------
def _quant_sym(t, axis=None):
    m = t.abs().max() if axis is None else t.abs().amax(dim=axis, keepdim=True)
    sc = (m / 127).clamp_min(1e-12)
    return torch.round(t / sc).clamp(-127, 127), sc


@torch.no_grad()
def int8_forward(model, x, act_samples=None):
    """Reproduz a inferencia do TinyEmbed com pesos e ativacoes int8 e acumulador int32 (aritmetica inteira).
    Ativacoes: escala por camada calibrada em 'act_samples' (ou no proprio lote). A ativacao PAU vira tabela de 256 entradas.
    Devolve o embedding normalizado. Pequenas diferencas para o chip real: arredondamento e requantizacao exatos."""
    import torch.nn.functional as F
    model.eval()
    calib = act_samples if act_samples is not None else x
    h_f, h_q = calib, x
    # escala da entrada
    s_in = (calib.abs().max() / 127).clamp_min(1e-12)
    hq = torch.round(h_q / s_in).clamp(-127, 127)
    h_float = calib
    for blk in model.body:
        # float de referencia para calibrar a escala de saida
        yf = blk.act(blk.bn(blk.pw(blk.dw(h_float))))
        s_out = (yf.abs().max() / 127).clamp_min(1e-12)
        # pesos int8 (por canal de saida)
        dwq, s_dw = _quant_sym(blk.dw.weight, axis=(1, 2))
        pwq, s_pw = _quant_sym(blk.pw.weight, axis=(1, 2))
        # int32: depthwise
        acc = F.conv1d(hq, dwq, None, stride=blk.dw.stride, padding=blk.dw.padding, groups=blk.dw.groups)
        acc = acc.float() * (s_in * s_dw.view(1, -1, 1))                      # volta a real so para o requantizador
        mid_s = (acc.abs().max() / 127).clamp_min(1e-12)
        midq = torch.round(acc / mid_s).clamp(-127, 127)
        acc2 = F.conv1d(midq, pwq, None)
        real = acc2.float() * (mid_s * s_pw.view(1, -1, 1))
        # BatchNorm dobrada (inferencia): escala e deslocamento por canal
        g = blk.bn.weight / torch.sqrt(blk.bn.running_var + blk.bn.eps)
        real = real * g.view(1, -1, 1) + (blk.bn.bias - blk.bn.running_mean * g).view(1, -1, 1)
        # ativacao via tabela de 256 entradas sobre o dominio int8
        idx = torch.round(real / s_out).clamp(-127, 127)
        lut_in = torch.arange(-128, 128, dtype=torch.float32) * s_out
        lut = blk.act(lut_in.view(1, 1, -1)).view(-1)
        yq = torch.round(lut[(idx.long() + 128)] / s_out).clamp(-127, 127)
        hq, s_in, h_float = yq.float(), s_out, yf
    pooled = (hq.float() * s_in).mean(-1)
    hq2 = torch.round(pooled / (pooled.abs().max() / 127).clamp_min(1e-12))
    wq, sw = _quant_sym(model.head.weight, axis=1)
    out = (hq2 @ wq.t()) * (pooled.abs().max() / 127).clamp_min(1e-12) * sw.view(1, -1) + model.head.bias
    return torch.nn.functional.normalize(out.float(), dim=-1)
