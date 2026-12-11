"""Gera ../autoteste_vetores.h: vetores de autoteste do nucleo (sinal sintetico -> inicios de batida -> intervalos -> decisao),
da assinatura HMAC, da verificacao de comando e do corpo do evento.

  py gerar_vetores.py           grava ../autoteste_vetores.h e imprime um resumo
  py gerar_vetores.py --checar  nao grava; sai com erro se o arquivo gravado difere do que seria gerado

Os valores esperados vem de modelo_ref.py (espelho do firmware) e de ferramentas/protocolo.py (referencia do contrato).
O firmware repete tudo no comando serial `t` e compara com tolerancia (ver modelo_ref.py).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import sys

import numpy as np
from scipy import signal

AQUI = os.path.dirname(os.path.abspath(__file__))
FERRAMENTAS = os.path.join(AQUI, "..", "..", "..", "ferramentas")
sys.path.insert(0, AQUI)
sys.path.insert(0, FERRAMENTAS)
import modelo_ref as m          # noqa: E402
import protocolo as proto       # noqa: E402

SAIDA = os.path.join(AQUI, "..", "autoteste_vetores.h")

# Parametros do gerador sintetico. TODOS novos (escolhidos so para o autoteste), nao vem do contrato.
SEED, RUIDO, AMP0, DECAI, COMP = 0x2545F491, 3, 400, 244, 200
PISO_PROV = 20.0          # theta do cadastro no autoteste (unidades do conversor); o do firmware real e PISO_PROVISORIO
DELTA = 0.12              # contrato
TOL_ONSET, TOL_MARGEM, TOL_PADRAO = 2, 0.01, 0.005

BASE = [600, 900, 1100, 1500, 1700, 2100]


def somar(base, desv):
    return [b + d for b, d in zip(base, desv)]


def escalar(base, f):
    return [int(round(base[0] + (t - base[0]) * f)) for t in base]


CADASTRO = [
    ("cad1", BASE),
    ("cad2", somar(BASE, [0, 4, -3, 5, -4, 3])),
    ("cad3", somar(BASE, [0, -5, 4, -3, 5, -4])),
]
TESTES = [
    ("igual_com_jitter", somar([700, 1000, 1200, 1600, 1800, 2200], [0, 6, -7, 4, -5, 8])),
    ("mais_lento_x1_25", escalar(BASE, 1.25)),
    ("mais_rapido_x0_8", escalar(BASE, 0.8)),
    ("ritmo_diferente", [600, 800, 1300, 1450, 2150, 2350]),
    ("cinco_batidas", [600, 900, 1100, 1500, 1700]),
    ("sete_batidas", BASE + [2500]),
    ("so_ruido", []),
]


def dur(ini):
    return (max(ini) if ini else 2500) + 1700


def c_str(b: bytes) -> str:
    return '"' + "".join(chr(c) if 32 <= c < 127 and chr(c) not in '"\\' else "\\x%02x" % c for c in b).replace("\\x", "\\x") + '"'


def c_str_seguro(b: bytes) -> str:
    # \x seguido de hexadecimal engole os digitos seguintes em C: usa octal de 3 digitos
    saida = []
    for c in b:
        ch = chr(c)
        if 32 <= c < 127 and ch not in '"\\':
            saida.append(ch)
        else:
            saida.append("\\%03o" % c)
    return '"' + "".join(saida) + '"'


def gerar() -> tuple[str, dict]:
    secoes = m.projetar_sos(m.LO_PADRAO, m.HI_PADRAO, m.FS)
    info = {}
    L = []
    P = L.append
    P("// autoteste_vetores.h -- GERADO por referencia/gerar_vetores.py. NAO EDITE (rode o script de novo).")
    P("// Valores esperados do modelo de referencia (modelo_ref.py) e de ferramentas/protocolo.py.")
    P("#pragma once")
    P("#include <stdint.h>")
    P("")
    P("#define AT_FS %d" % m.FS)
    P("#define AT_SEED 0x%08Xu" % SEED)
    P("#define AT_RUIDO %d" % RUIDO)
    P("#define AT_AMP0 %d" % AMP0)
    P("#define AT_DECAI_NUM %d      /* amp <- (amp*244)>>8 a cada amostra */" % DECAI)
    P("#define AT_COMP %d" % COMP)
    P("#define AT_PISO_PROV %.1ff" % PISO_PROV)
    P("#define AT_DELTA %.2f" % DELTA)
    P("#define AT_TOL_ONSET %d" % TOL_ONSET)
    P("#define AT_TOL_MARGEM %.3f" % TOL_MARGEM)
    P("#define AT_TOL_PADRAO %.3f" % TOL_PADRAO)
    P("")

    # ---- filtro: resposta em frequencia (scipy x espelho float32)
    freqs = [50, 100, 200, 225, 250, 300, 340, 375, 420, 500]
    sos_sp = signal.butter(4, [m.LO_PADRAO, m.HI_PADRAO], "bandpass", fs=m.FS, output="sos")
    w, h = signal.sosfreqz(sos_sp, worN=[2 * np.pi * f / m.FS for f in freqs])
    mags = [abs(x) for x in h]
    s32 = m.secoes_f32(secoes)
    mags32 = [m.magnitude(s32, f, m.FS) for f in freqs]
    mags64 = [m.magnitude(secoes, f, m.FS) for f in freqs]
    dev = max(abs(a - b) for a, b in zip(mags, mags32))
    info["dev_proj_vs_scipy_f64"] = max(abs(a - b) for a, b in zip(mags, mags64))
    info["dev_f32_vs_scipy"] = dev
    tol = max(4 * dev, 1e-4)
    P("#define AT_N_FREQ %d" % len(freqs))
    P("static const float AT_FREQ_HZ[AT_N_FREQ] = {%s};" % ", ".join("%.1ff" % f for f in freqs))
    P("static const double AT_MAG_SCIPY[AT_N_FREQ] = {%s};" % ", ".join("%.9g" % x for x in mags))
    P("#define AT_TOL_MAG %.3g" % tol)
    P("")

    # ---- casos de sinal
    P("struct AtCaso { const char* nome; uint8_t n_ini; uint16_t ini_ms[16]; uint16_t dur_ms; };")
    P("struct AtEsperado { uint8_t n; int32_t onset[16]; float pico[16]; };")
    casos = CADASTRO + TESTES
    P("#define AT_N_CAD %d" % len(CADASTRO))
    P("#define AT_N_TESTES %d" % len(TESTES))
    P("static const AtCaso AT_CASOS[%d] = {" % len(casos))
    for nome, ini in casos:
        P('  {"%s", %d, {%s}, %d},' % (nome, len(ini), ", ".join(str(x) for x in ini) or "0", dur(ini)))
    P("};")

    # cadastro (piso provisorio)
    exp = []
    for nome, ini in CADASTRO:
        on, pk = m.rodar_caso(secoes, PISO_PROV, SEED, RUIDO, AMP0, DECAI, COMP, ini, dur(ini))
        exp.append((on, pk))
    execs = [e[0] for e in exp]
    assert all(len(e) == len(BASE) for e in execs), [len(e) for e in execs]
    padrao = m.padrao_do_cadastro(execs)
    todos = [x for e in exp for x in e[1]]
    pico_tip = m.mediana(todos)
    theta = float(np.float32(m.PISO_FRACAO * pico_tip))
    info["padrao"] = padrao
    info["theta"] = theta
    info["pico_tipico"] = pico_tip
    # testes (piso do cadastro)
    exp_t = []
    for nome, ini in TESTES:
        on, pk = m.rodar_caso(secoes, theta, SEED, RUIDO, AMP0, DECAI, COMP, ini, dur(ini))
        exp_t.append((on, pk))
    todos_exp = exp + exp_t

    def linha_esp(on, pk):
        o = (on + [0] * 16)[:16]
        p = (pk + [0.0] * 16)[:16]
        return "  {%d, {%s}, {%s}}," % (len(on), ", ".join(str(x) for x in o), ", ".join("%.4ff" % x for x in p))

    P("static const AtEsperado AT_ESP[%d] = {" % len(casos))
    for on, pk in todos_exp:
        P(linha_esp(on, pk))
    P("};")
    P("")
    # cadastro esperado
    P("#define AT_K %d" % len(BASE))
    P("static const float AT_PADRAO[AT_K - 1] = {%s};" % ", ".join("%.6ff" % x for x in padrao))
    P("#define AT_THETA %.6ff" % theta)
    P("#define AT_PICO_TIPICO %.4ff" % pico_tip)
    P("")
    # decisoes esperadas dos testes
    P("struct AtDecisao { bool tem_margem; bool aceita; float margem; };")
    P("static const AtDecisao AT_DEC[AT_N_TESTES] = {")
    dec = []
    for (nome, ini), (on, pk) in zip(TESTES, exp_t):
        a, mg = m.decidir(on, padrao, DELTA)
        dec.append((nome, a, mg, len(on)))
        P("  {%s, %s, %.5ff}, /* %s */" % ("true" if mg is not None else "false", "true" if a else "false", mg if mg is not None else 0.0, nome))
    P("};")
    info["decisoes"] = dec
    P("")

    # ---- HMAC
    chave = bytes((i * 7 + 3) & 0xFF for i in range(32))
    msg = b'{"v":1,"d":"porta1","s":57,"e":1764500000,"c":"abrir","u":"familiar"}'
    P('#define AT_CHAVE_HEX "%s"' % chave.hex())
    P("static const char AT_HMAC_MSG[] = %s;" % c_str_seguro(msg))
    P('static const char AT_HMAC_ESP[] = "%s";' % hmac.new(chave, msg, hashlib.sha256).hexdigest())
    P("")

    # ---- verificacao de comando (ferramentas/protocolo.py e a referencia)
    AGORA = 1764500000
    def corpo(**kw):
        base = dict(d="porta1", s=57, e=AGORA, c="abrir", u="familiar")
        base.update(kw)
        return proto.montar_corpo_comando(**base)

    def msgassinada(c):
        return proto.assinar(chave, c)

    casos_cmd = []
    def add(nome, mensagem, agora=AGORA, ultimo=56):
        v = proto.verificar_comando(mensagem, chave, "porta1", agora if agora >= 0 else None, ultimo)
        casos_cmd.append((nome, mensagem, agora, ultimo, v.motivo))

    add("ok_abrir", msgassinada(corpo()))
    add("ok_cadastrar", msgassinada(corpo(c="cadastrar", s=58)), ultimo=57)
    mm = msgassinada(corpo())
    add("mac_errado", mm[:-1] + (b"0" if mm[-1:] != b"0" else b"1"))
    add("mac_maiusculo", mm[: mm.rfind(b"|") + 1] + mm[mm.rfind(b"|") + 1:].upper())
    add("sem_separador", corpo())
    add("mac_curto", mm[:-1])
    extra = corpo()[:-1] + b',"x":1}'
    add("campo_extra", msgassinada(extra))
    add("d_errado", msgassinada(proto.montar_corpo_comando(d="porta2", s=57, e=AGORA, c="abrir", u="familiar", conferir=False)))
    add("janela_31s", msgassinada(corpo(e=AGORA - 31)))
    add("janela_30s_ok", msgassinada(corpo(e=AGORA - 30)))
    add("repeticao", msgassinada(corpo()), ultimo=57)
    add("relogio_nao_sincronizado", msgassinada(corpo()), agora=-1)
    add("comando_desconhecido", msgassinada(proto.montar_corpo_comando(d="porta1", s=57, e=AGORA, c="apagar", u="familiar", conferir=False)))
    grande = msgassinada(corpo()) + b"x" * 520
    add("acima_de_512", grande)
    P("struct AtCmd { const char* nome; const char* msg; int64_t agora; uint32_t ultimo; const char* motivo; };")
    P("static const AtCmd AT_CMD[%d] = {" % len(casos_cmd))
    for nome, mensagem, agora, ultimo, motivo in casos_cmd:
        P('  {"%s", %s, %dLL, %du, "%s"},' % (nome, c_str_seguro(mensagem), agora, ultimo, motivo))
    P("};")
    P("#define AT_N_CMD %d" % len(casos_cmd))
    P("")

    # ---- corpo do evento
    AG_US = 100_000_000
    evs = [
        dict(s=1234, o="batida", r="aceito", n=6, m=0.043, idade_us=200_000),
        dict(s=1235, o="batida", r="rejeitado", n=6, m=-0.0004, idade_us=0),
        dict(s=57, o="painel", r="aceito", n=0, m=None, idade_us=7_000_000),
        dict(s=58, o="serial", r="cadastro", n=6, m=None, idade_us=1_500_000),
        dict(s=59, o="batida", r="bloqueado", n=3, m=None, idade_us=5_000_000),
        dict(s=4294967295, o="batida", r="rejeitado", n=5, m=None, idade_us=5_000_001),
        dict(s=60, o="batida", r="rejeitado", n=7, m=-0.2468, idade_us=12_345_678),
    ]
    P("struct AtEvento { uint32_t seq; uint8_t origem, resultado, n; bool tem_m; float m; int64_t idade_us; const char* corpo; const char* msg; };")
    P("#define AT_EV_AGORA_UNIX %dLL" % AGORA)
    ORI = {"batida": 0, "painel": 1, "serial": 2}
    RES = {"aceito": 0, "rejeitado": 1, "bloqueado": 2, "cadastro": 3}
    P("static const AtEvento AT_EV[%d] = {" % len(evs))
    for e in evs:
        idade = e["idade_us"]
        t = AGORA - idade // 1_000_000
        q = 1 if idade > 5_000_000 else 0
        mm = None if e["m"] is None else float(np.float32(e["m"]))
        corpo_b = proto.montar_corpo_evento(d="porta1", s=e["s"], e=AGORA, t=t, o=e["o"], r=e["r"], n=e["n"], m=mm, q=q, conferir=False)
        msg_b = proto.assinar(chave, corpo_b)
        P("  {%du, %d, %d, %d, %s, %.6ff, %dLL, %s, %s}," % (e["s"], ORI[e["o"]], RES[e["r"]], e["n"], "true" if e["m"] is not None else "false",
                                                              e["m"] if e["m"] is not None else 0.0, idade, c_str_seguro(corpo_b), c_str_seguro(msg_b)))
    P("};")
    P("#define AT_N_EV %d" % len(evs))
    info["casos_cmd"] = [(c[0], c[4]) for c in casos_cmd]
    return "\n".join(L) + "\n", info


def main():
    texto, info = gerar()
    if "--checar" in sys.argv:
        atual = open(SAIDA, encoding="utf-8").read() if os.path.exists(SAIDA) else ""
        if atual != texto:
            print("autoteste_vetores.h DIFERE do gerado")
            sys.exit(1)
        print("autoteste_vetores.h confere com o modelo")
        return
    with open(SAIDA, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)
    print("gravado", os.path.normpath(SAIDA))
    print("padrao:", [round(x, 4) for x in info["padrao"]])
    print("theta: %.3f  pico tipico: %.2f" % (info["theta"], info["pico_tipico"]))
    for nome, a, mg, n in info["decisoes"]:
        print("  %-18s n=%d aceita=%s margem=%s" % (nome, n, a, None if mg is None else round(mg, 4)))
    print("projeto vs scipy (float64): %.2e   float32 vs scipy: %.2e" % (info["dev_proj_vs_scipy_f64"], info["dev_f32_vs_scipy"]))
    print("verificacao de comando:", info["casos_cmd"])


if __name__ == "__main__":
    main()
