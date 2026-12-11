"""TESTE FUNCIONAL com broker MQTT REAL (amqtt, em Python) e clientes paho: entrega, latencia, QoS1, retained, Last Will, assinatura/replay.
LIMITES: amqtt != Mosquitto; sem TLS e sem ACL de verdade nesta bancada (so loopback). Mede o protocolo, nao o desempenho do Mosquitto."""
import asyncio, json, time, threading, statistics
import paho.mqtt.client as mqtt
from amqtt.broker import Broker
from iotsim import make_key, sign, Verifier

PORT = 18831
CFG = {"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{PORT}"}}, "sys_interval": 0, "auth": {"allow-anonymous": True}}
res = {}

async def main():
    b = Broker(CFG); await b.start(); await asyncio.sleep(1)
    loop = asyncio.get_running_loop()
    def work():
        got, lat, ver = [], [], Verifier(); key = make_key("porta1"); st = {"ok": 0, "rej": 0}
        sub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, "backend")
        def on_msg(c, u, m):
            raw = m.payload
            if m.topic.endswith("/evento"):
                ok, why = ver.check(key, raw, time.time(), "porta1")
                st["ok" if ok else "rej"] += 1
                lat.append(time.time() - json.loads(raw.rsplit(b"|", 1)[0])["t"])
            got.append((m.topic, m.retain))
        sub.on_message = on_msg
        sub.on_connect = lambda c,u,f,rc,p=None: c.subscribe([("casa/porta/porta1/evento",1),("casa/porta/porta1/estado",1)])
        sub.connect("127.0.0.1", PORT); sub.loop_start(); time.sleep(1.5)
        dev = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, "porta1")
        dev.will_set("casa/porta/porta1/estado", "offline", qos=1, retain=True)
        dev.connect("127.0.0.1", PORT); dev.loop_start(); time.sleep(0.3)
        dev.publish("casa/porta/porta1/estado", "online", qos=1, retain=True)
        N = 500; t0 = time.time(); msgs = []
        for i in range(N):
            raw = sign(key, {"s": i + 1, "t": time.time(), "evt": "abertura"})
            msgs.append(raw); dev.publish("casa/porta/porta1/evento", raw, qos=1).wait_for_publish(5)
        time.sleep(3)
        res["publicadas"] = N; res["recebidas_evento"] = sum(1 for t, _ in got if t.endswith("/evento")); res["assinatura_ok"] = st["ok"]; res["rejeitadas"] = st["rej"]
        res["latencia_p50_ms"] = 1000*statistics.median(lat) if lat else None; res["latencia_p99_ms"] = 1000*sorted(lat)[int(0.99*len(lat))-1] if lat else None; res["vazao_msg_s"] = N / (time.time() - t0 - 3)
        for raw in msgs[:50]: dev.publish("casa/porta/porta1/evento", raw, qos=1)      # replay de 50 mensagens antigas
        time.sleep(2); res["replay_enviado"] = 50; res["rejeitadas_apos_replay"] = st["rej"]
        late = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, "novo"); seen = []
        late.on_message = lambda c, u, m: seen.append((m.topic, m.payload, m.retain)); late.connect("127.0.0.1", PORT); late.subscribe("casa/porta/porta1/estado", qos=1); late.loop_start(); time.sleep(1)
        res["retained_ao_assinar_depois"] = [(t, p.decode(), r) for t, p, r in seen]
        dev._sock.close() if dev._sock else None          # queda abrupta: o broker deve publicar o Last Will
        time.sleep(3)
        res["ultimo_estado_visto"] = [(t, p.decode()) for t, p, r in seen][-1:] 
        sub.loop_stop(); late.loop_stop()
    await loop.run_in_executor(None, work)
    await b.shutdown()

asyncio.run(main())
print(json.dumps(res, indent=1, default=str))
json.dump(res, open("resultados/exp_broker.json", "w"), indent=1, default=str)
