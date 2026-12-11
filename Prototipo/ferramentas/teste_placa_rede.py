"""Teste de ponta a ponta da placa com rede (firmware/fechadura, SENSOR_EXTERNO): envia pela serial os inicios das batidas
de ritmos escolhidos e registra as respostas. A decisao, a assinatura e a publicacao MQTT/TLS sao feitas pela placa.
Uso: py teste_placa_rede.py --porta COM6 [--seq N] --log evidencias/arquivo.log"""
import argparse, sys, time
import serial

ap = argparse.ArgumentParser(); ap.add_argument("--porta", default="COM6"); ap.add_argument("--seq", type=int, default=0)
ap.add_argument("--log", required=True); a = ap.parse_args()
s = serial.Serial(); s.port = a.porta; s.baudrate = 460800; s.dtr = False; s.rts = False; s.timeout = 0.3; s.open()
log = open(a.log, "a", encoding="utf-8")

def env(c, seg, nota=""):
    s.write(c.encode()); fim = time.time() + seg; out = b""
    while time.time() < fim:
        out += s.read(2000)
    t = out.decode("utf-8", "replace")
    linhas = [l for l in t.splitlines() if l.strip()]
    cab = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] >>> {c.strip()}" + (f"    ({nota})" if nota else "")
    for l in [cab] + ["    " + x for x in linhas]:
        print(l[:190]); log.write(l + "\n")
    log.flush(); return t

for _ in range(12):                                    # espera Wi-Fi, relogio e MQTT
    if "mqtt=conectado" in env("r", 4, "estado da rede"):
        break
else:
    sys.exit("a placa nao conectou ao broker")
if a.seq:
    env(f"q {a.seq}\n", 1, "sequencia acima da ultima aceita pelo servidor")
env("z", 1, "apaga o padrao")
env("g", 1.5, "pede cadastro")
env("b 0 400 800 1000 1200 1800\n", 3, "cadastro, execucao 1")
env("b 0 410 790 1010 1190 1810\n", 3, "cadastro, execucao 2")
env("b 0 395 805 990 1210 1790\n", 3, "cadastro, execucao 3")
env("b 0 405 800 1005 1195 1800\n", 8, "ritmo cadastrado: espera-se aceito")
env("b 0 380 820 1000 1230 1770\n", 8, "ritmo cadastrado com variacao de ate 30 ms: espera-se aceito")
env("b 0 300 600 900 1200 1500\n", 4, "6 batidas regulares: espera-se rejeitado pela distancia")
env("b 0 400 800 1000 1200\n", 4, "5 batidas: espera-se rejeitado pelo numero")
env("b 0 200 400 1000 1600 1800\n", 4, "outro ritmo de 6 batidas")
env("b 0 600 700 800 1400 1500\n", 4, "outro ritmo de 6 batidas")
env("b 0 300 600 900 1200 1500\n", 4, "5a rejeicao seguida: espera-se bloqueio")
env("b 0 405 800 1005 1195 1800\n", 4, "ritmo certo durante o bloqueio: espera-se bloqueado")
env("s", 2, "estado final")
s.close()
