"""Comandos do painel ate a placa, e comandos invalidos recusados PELA PLACA.
1. envia "abrir" pela API do painel (usuario morador) e le a resposta da placa na serial;
2. republica o mesmo comando (repeticao), um comando com o corpo alterado (MAC) e um comando assinado com horario
   10 min atras (janela), com a conta de servico do servidor, e le os contadores de rejeicao da placa.
Nao imprime senhas nem chaves. Uso: py -X utf8 teste_comando_placa.py --porta COM6 --mqtt 8885 --log arquivo.log"""
import argparse, base64, json, os, ssl, sys, threading, time, urllib.request
import paho.mqtt.client as mqtt
import serial
import protocolo as pr

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); SRV = os.path.join(RAIZ, "servidor")
CA = os.path.join(SRV, "certs", "ca.crt")
ap = argparse.ArgumentParser(); ap.add_argument("--porta", default="COM6"); ap.add_argument("--mqtt", type=int, default=8885)
ap.add_argument("--servidor", default="192.168.0.21"); ap.add_argument("--log", required=True); a = ap.parse_args()
log = open(a.log, "a", encoding="utf-8")
def diz(*t):
    l = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] " + " ".join(str(x) for x in t); print(l[:200]); log.write(l + "\n"); log.flush()

s = serial.Serial(); s.port = a.porta; s.baudrate = 460800; s.dtr = False; s.rts = False; s.timeout = 0.3; s.open()
def env(c, seg, nota):
    s.write(c.encode()); fim = time.time() + seg; out = b""
    while time.time() < fim: out += s.read(2000)
    t = out.decode("utf-8", "replace"); diz(">>> serial", repr(c), f"({nota})")
    for l in t.splitlines():
        if l.strip(): diz("    " + l)
    return t

cred = json.load(open(os.path.join(SRV, "nodered", "flows_cred.json"), encoding="utf-8"))["mqtt_broker_fechadura"]
chave = pr.chave_de_hex(json.load(open(os.path.join(SRV, "nodered", "segredos", "chaves.json"), encoding="utf-8"))["porta1"])
vistos = []
c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"teste-cmd-{int(time.time()) % 10000}", protocol=mqtt.MQTTv5)
c.username_pw_set(cred["user"], cred["password"]); c.tls_set(ca_certs=CA, tls_version=ssl.PROTOCOL_TLS_CLIENT)
c.on_message = lambda cl, ud, m: vistos.append(bytes(m.payload))
c.connect(a.servidor, a.mqtt, 30); c.loop_start(); time.sleep(1.5); c.subscribe(pr.topico("porta1", "comando"), qos=1); time.sleep(1)

env("r", 2, "contadores antes")

senha = [l.split(":", 1)[1].strip() for l in open(os.path.join(SRV, "saida", "senhas_iniciais.txt"), encoding="utf-8") if l.startswith("morador:")][0]
req = urllib.request.Request(f"https://{a.servidor}:1880/api/comando", data=json.dumps({"porta": "porta1", "tipo": "abrir"}).encode(), method="POST",
                             headers={"Content-Type": "application/json", "X-Requested-With": "fechadura",
                                      "Authorization": "Basic " + base64.b64encode(f"morador:{senha}".encode()).decode()})
t0 = time.time()
resp = urllib.request.urlopen(req, context=ssl.create_default_context(cafile=CA), timeout=10).read().decode()
diz("POST /api/comando (usuario morador, tipo abrir) ->", resp)
env("", 7, "resposta da placa ao comando do painel")
seq_painel = json.loads(resp)["seq"]
agora = int(time.time())
rep = pr.montar_comando(chave, d="porta1", s=seq_painel, e=agora, c="abrir", u="morador")
c.publish(pr.topico("porta1", "comando"), rep, qos=1); diz(f"publicado comando bem assinado com s={seq_painel}, ja usado (repeticao)")
env("", 3, "placa")
bom = pr.montar_comando(chave, d="porta1", s=agora, e=agora, c="abrir", u="morador")
alt = bom.replace(b"morador", b"moradoX", 1)
c.publish(pr.topico("porta1", "comando"), alt, qos=1); diz("publicado comando com o corpo alterado depois de assinado (MAC nao confere)")
env("", 3, "placa")
agora = int(time.time())
velho = pr.montar_comando(chave, d="porta1", s=agora + 1, e=agora - 600, c="abrir", u="morador")
c.publish(pr.topico("porta1", "comando"), velho, qos=1); diz("publicado comando bem assinado com horario de 10 min atras")
env("", 3, "placa")
env("r", 2, "contadores depois")
c.loop_stop(); c.disconnect(); s.close()
