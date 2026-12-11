"""Testes T7 a T9 contra o servidor REAL (Mosquitto com TLS na 8883 + Node-RED + PostgreSQL), usando a porta de teste sim1.

Nao imprime senhas nem chaves. Uso (de dentro de Prototipo\\ferramentas):
    py -X utf8 teste_broker_real.py [--quantidade 30]
Grava o resultado em ..\\dados_pc\\teste_broker_real_<data>.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time

import paho.mqtt.client as mqtt

import protocolo as pr

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
CA = os.path.join(RAIZ, "servidor", "certs", "ca.crt")
PSQL = r"C:\Program Files\PostgreSQL\17\bin\psql.exe"


def config(porta_id: str):
    txt = open(os.path.join(RAIZ, "servidor", "saida", f"config_{porta_id}.h"), encoding="utf-8").read()
    pega = lambda nome: re.search(r'#define\s+' + nome + r'\s+"([^"]*)"', txt).group(1)
    return pega("MQTT_SERVIDOR"), int(re.search(r'#define\s+MQTT_PORTA\s+(\d+)', txt).group(1)), pega("MQTT_SENHA"), pega("CHAVE_HMAC_HEX")


def env_banco():
    d = {}
    for linha in open(os.path.join(RAIZ, "servidor", ".env"), encoding="utf-8"):
        if "=" in linha and not linha.startswith("#"):
            k, v = linha.strip().split("=", 1)
            d[k] = v
    return d


def sql(consulta: str) -> list[list[str]]:
    e = env_banco()
    amb = dict(os.environ, PGPASSWORD=e["POSTGRES_PASSWORD"], PGCLIENTENCODING="UTF8")
    r = subprocess.run([PSQL, "-h", "localhost", "-U", e["POSTGRES_USER"], "-d", e["POSTGRES_DB"], "-At", "-F", "|", "-c", consulta],
                       capture_output=True, text=True, env=amb, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(r.stderr)
    return [l.split("|") for l in r.stdout.strip().splitlines() if l]


def contagens() -> dict:
    ev = {f"{a}/{b}": int(c) for a, b, c in sql("select porta_id,resultado,count(*) from evento_acesso group by 1,2")}
    rej = {f"{a}/{b}": int(c) for a, b, c in sql("select coalesce(porta_id,'-'),motivo,count(*) from mensagem_rejeitada group by 1,2")}
    return {"evento": ev, "rejeitada": rej}


def tentar_conexao(servidor, porta, usuario, senha, tls=True, espera=6.0) -> str:
    """Devolve 'aceita' ou o motivo da recusa."""
    res = {"v": None}
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"teste-{int(time.time() * 1000) % 100000}", protocol=mqtt.MQTTv5)
    if usuario is not None:
        c.username_pw_set(usuario, senha)
    if tls:
        c.tls_set(ca_certs=CA, tls_version=ssl.PROTOCOL_TLS_CLIENT)
    c.on_connect = lambda cl, ud, fl, rc, pp=None: res.__setitem__("v", "aceita" if not rc.is_failure else f"recusada: {rc}")
    try:
        c.connect(servidor, porta, keepalive=20)
    except Exception as ex:                                   # noqa: BLE001
        return f"recusada: {type(ex).__name__}"
    c.loop_start()
    t0 = time.time()
    while res["v"] is None and time.time() - t0 < espera:
        time.sleep(0.1)
    c.loop_stop()
    try:
        c.disconnect()
    except Exception:                                         # noqa: BLE001
        pass
    return res["v"] or "sem resposta"


def teste_acl(servidor, porta, senha_sim, chave_sim) -> dict:
    """sim1 tenta publicar no topico de evento da porta1, publicar um comando e assinar topicos alheios."""
    saida = {}
    sub = {}
    pubs = {}
    pronto = {"ok": False}
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="sim1", protocol=mqtt.MQTTv5)
    c.username_pw_set("sim1", senha_sim)
    c.tls_set(ca_certs=CA, tls_version=ssl.PROTOCOL_TLS_CLIENT)
    c.on_connect = lambda cl, ud, fl, rc, pp=None: pronto.__setitem__("ok", not rc.is_failure)
    c.on_subscribe = lambda cl, ud, mid, rcs, pp=None: sub.__setitem__(mid, [str(x) for x in rcs])
    c.on_publish = lambda cl, ud, mid, rc, pp=None: pubs.__setitem__(mid, str(rc))
    c.connect(servidor, porta, keepalive=20)
    c.loop_start()
    t0 = time.time()
    while not pronto["ok"] and time.time() - t0 < 6:
        time.sleep(0.1)
    antes = contagens()
    agora = int(time.time())
    msg = pr.montar_evento(chave_sim, d="porta1", s=agora, e=agora, t=agora, o="batida", r="aceito", n=6, m=0.05, q=0)
    alvo = {"evento_de_outra_porta": pr.topico("porta1", "evento"), "comando_da_propria_porta": pr.topico("sim1", "comando"),
            "comando_de_outra_porta": pr.topico("porta1", "comando")}
    mids = {}
    for nome, top in alvo.items():
        mids[nome] = c.publish(top, msg, qos=1).mid
    smids = {}
    for nome, top in {"assinar_evento_de_outra_porta": pr.topico("porta1", "evento"), "assinar_tudo": "#"}.items():
        smids[nome] = c.subscribe(top, qos=1)[1]
    time.sleep(4)
    depois = contagens()
    c.loop_stop()
    c.disconnect()
    for nome in alvo:
        saida[nome] = pubs.get(mids[nome], "sem confirmacao")
    for nome, mid in smids.items():
        saida[nome] = sub.get(mid, ["sem resposta"])
    saida["banco_mudou"] = antes != depois
    return saida


def rodar_simulador(modo, quantidade, senha, chave_hex, servidor, porta, extra=()) -> dict:
    estado = os.path.join(RAIZ, "dados_pc", "estado_simulador_sim1.json")
    if not os.path.exists(estado):
        maior = sql("select coalesce(max(seq),0) from evento_acesso where porta_id='sim1'")[0][0]
        json.dump({"seq_gravado": int(maior) + 64, "ultimo_comando": 0}, open(estado, "w", encoding="utf-8"))
    antes = contagens()
    amb = dict(os.environ, FECHADURA_SENHA=senha, PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, "-u", "simulador_porta.py", "--servidor", servidor, "--porta-mqtt", str(porta), "--id", "sim1", "--chave", chave_hex,
           "--ca", CA, "--modo", modo, "--quantidade", str(quantidade), "--intervalo", "0.4", "--telemetria", "30",
           "--estado-arquivo", estado, *extra]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, env=amb, cwd=AQUI, encoding="utf-8")
    dur = time.time() - t0
    m = re.search(r"motivo esperado no servidor: (\{.*\})", r.stdout)
    esperado = eval(m.group(1)) if m else {}                  # noqa: S307 (saida do nosso proprio simulador)
    time.sleep(2)
    depois = contagens()
    dif = lambda a, b: {k: b.get(k, 0) - a.get(k, 0) for k in set(a) | set(b) if b.get(k, 0) - a.get(k, 0)}
    gravados = sum(v for k, v in dif(antes["evento"], depois["evento"]).items() if k.startswith("sim1/"))
    rejeitados = {k.split("/", 1)[1]: v for k, v in dif(antes["rejeitada"], depois["rejeitada"]).items()}
    return {"modo": modo, "segundos": round(dur, 1), "esperado_pelo_simulador": esperado, "gravados_no_banco": gravados,
            "rejeitados_no_banco": rejeitados, "erro": r.stderr.strip()[-300:]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--quantidade", type=int, default=30)
    p.add_argument("--porta", type=int, default=0, help="porta TLS do broker, se nao for a do config_sim1.h (ex.: 8885)")
    a = p.parse_args()
    servidor, porta, senha, chave_hex = config("sim1")
    porta = a.porta or porta
    chave = pr.chave_de_hex(chave_hex)
    res = {"quando": time.strftime("%Y-%m-%d %H:%M:%S"), "servidor_porta": porta}

    ip_rede = socket.gethostbyname(socket.gethostname())
    res["conexao"] = {
        "sem_usuario_tls": tentar_conexao(servidor, porta, None, None),
        "senha_errada_tls": tentar_conexao(servidor, porta, "sim1", "senha-errada"),
        "usuario_certo_tls": tentar_conexao(servidor, porta, "sim1", senha),
        "sem_tls_na_8883": tentar_conexao(servidor, porta, "sim1", senha, tls=False),
        "sem_tls_1883_pela_rede": tentar_conexao(servidor, 1883, "sim1", senha, tls=False),
    }
    print("conexao:", res["conexao"], flush=True)
    res["acl"] = teste_acl(servidor, porta, senha, chave)
    print("acl:", res["acl"], flush=True)
    res["mensagens"] = []
    for modo, extra in (("aleatorio", ()), ("repeticao", ()), ("adulterada", ()), ("relogio", ("--desvio-relogio", "120"))):
        r = rodar_simulador(modo, a.quantidade, senha, chave_hex, servidor, porta, extra)
        print(r, flush=True)
        res["mensagens"].append(r)
    res["banco_final"] = contagens()
    saida = os.path.join(RAIZ, "dados_pc", "teste_broker_real_" + time.strftime("%Y-%m-%d_%H%M%S") + ".json")
    json.dump(res, open(saida, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("gravado em", saida)


if __name__ == "__main__":
    main()
