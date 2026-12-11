"""SIMULACAO DO SISTEMA IoT: rede, MQTT (QoS 0/1/2), assinatura HMAC, banco de dados.

Escala: milhares de dispositivos em tempo simulado (simpy). O banco e SQLite real (mede insercoes e consultas
na maquina atual: NAO e o PostgreSQL do projeto; os tempos so valem como ordem de grandeza).
Latencias, perdas e tempos de TLS sao PREMISSAS (faixas) e variadas nas varreduras.
"""
import hashlib
import hmac
import json
import os
import random
import sqlite3
import struct
import time

import numpy as np
import simpy

# ------------------------------- mensagens assinadas -------------------------------


def make_key(device_id, master=b"segredo-mestre-de-teste"):
    return hashlib.sha256(master + str(device_id).encode()).digest()


def sign(key, payload: dict) -> bytes:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    mac = hmac.new(key, body, hashlib.sha256).digest()[:16]
    return body + b"|" + mac.hex().encode()


class Verifier:
    """Verificador com defesas INDEPENDENTES: use_mac (assinatura), use_seq (sequencia crescente), use_time (janela de relogio)."""

    def __init__(self, ts_window_s=30, use_mac=True, use_seq=True, use_time=True):
        self.last_seq = {}
        self.win, self.use_mac, self.use_seq, self.use_time = ts_window_s, use_mac, use_seq, use_time
        self.stats = {"ok": 0, "mac_invalido": 0, "repetida": 0, "fora_da_janela": 0}

    def check(self, key, raw: bytes, now_s: float, device_id):
        try:
            body, mac_hex = raw.rsplit(b"|", 1)
        except ValueError:
            self.stats["mac_invalido"] += 1
            return False, "formato"
        if self.use_mac:
            good = hmac.new(key, body, hashlib.sha256).digest()[:16].hex().encode()
            if not hmac.compare_digest(good, mac_hex):
                self.stats["mac_invalido"] += 1
                return False, "mac"
        p = json.loads(body)
        if self.use_time and abs(p["t"] - now_s) > self.win:
            self.stats["fora_da_janela"] += 1
            return False, "janela"
        if self.use_seq:
            if p["s"] <= self.last_seq.get(device_id, -1):
                self.stats["repetida"] += 1
                return False, "repeticao"
            self.last_seq[device_id] = p["s"]
        self.stats["ok"] += 1
        return True, "ok"


# --------------------------------- rede e broker ---------------------------------
class Net:
    """Latencia (log-normal), perda e quedas do enlace Wi-Fi + internet. Tudo em segundos."""

    def __init__(self, rtt_ms=60, jitter=0.6, loss=0.01, outage_per_day=0.5, outage_mean_s=120, rng=None):
        self.mu = np.log(rtt_ms / 2000)           # ida = RTT/2
        self.jitter, self.loss = jitter, loss
        self.outage_rate = outage_per_day / 86400
        self.outage_mean = outage_mean_s
        self.rng = rng or np.random.default_rng(0)

    def delay(self):
        return float(self.rng.lognormal(self.mu, self.jitter))

    def lost(self):
        return self.rng.random() < self.loss


TLS_HANDSHAKE_S = {"rsa2048": (1.0, 1.8, 3.0), "ecdsa256": (0.45, 0.9, 1.6)}      # min, tipico, max no ESP32


def run_fleet(n_dev=1000, dias=1.0, qos=1, events_per_day=20, heartbeat_s=300, loss=0.01, rtt_ms=60,
              outage_per_day=0.5, broker_capacity_msg_s=5000, seed=0, retry_s=4.0, max_retry=4, with_db=True, ts_skew_s=0.0):
    """Simula a frota. Cada dispositivo publica 'evento' (Poisson) e 'estado' (heartbeat). O assinante valida a assinatura e grava no banco."""
    rng = np.random.default_rng(seed)
    env = simpy.Environment()
    net = Net(rtt_ms=rtt_ms, loss=loss, outage_per_day=outage_per_day, rng=rng)
    broker = simpy.Resource(env, capacity=max(1, int(broker_capacity_msg_s * 0.002)))      # ~2 ms de servico por mensagem
    ver = Verifier()
    keys = {d: make_key(d) for d in range(n_dev)}
    lat, delivered, dup, sent, retx = [], [0], [0], [0], [0]
    seen = {}
    db = sqlite3.connect(":memory:") if with_db else None
    if db:
        db.executescript("""CREATE TABLE eventos(id INTEGER PRIMARY KEY, dispositivo INT, ts REAL, seq INT, evento TEXT, score REAL, margem REAL, n_batidas INT, rssi INT);
                            CREATE INDEX ix_ev_disp_ts ON eventos(dispositivo, ts);
                            CREATE TABLE estado(dispositivo INT PRIMARY KEY, ts REAL, online INT);""")
    db_cost = [0.0]
    t_end = dias * 86400

    def link_up(dev):
        return True

    def deliver(dev, payload, t_send, qos_level):
        # um envio: ida com perda e atraso; broker; assinante; confirmacao (QoS>0)
        tries = 0
        while True:
            sent[0] += 1
            tries += 1
            if not net.lost():
                yield env.timeout(net.delay())
                with broker.request() as rq:
                    yield rq
                    yield env.timeout(0.002)
                ok, why = ver.check(keys[dev], payload, env.now + ts_skew_s, dev)
                key = (dev, json.loads(payload.rsplit(b"|", 1)[0])["s"])
                if key in seen:
                    dup[0] += 1
                elif ok:
                    seen[key] = env.now
                    delivered[0] += 1
                    lat.append(env.now - t_send)
                    if db:
                        p = json.loads(payload.rsplit(b"|", 1)[0])
                        t0 = time.perf_counter()
                        db.execute("INSERT INTO eventos(dispositivo,ts,seq,evento,score,margem,n_batidas,rssi) VALUES (?,?,?,?,?,?,?,?)",
                                   (dev, p["t"], p["s"], p["e"], p["sc"], p["m"], p["n"], p["r"]))
                        db_cost[0] += time.perf_counter() - t0
                if qos_level == 0:
                    return
                if not net.lost():
                    yield env.timeout(net.delay())
                    return                                                         # confirmacao chegou
            if qos_level == 0 or tries > max_retry:
                return
            retx[0] += 1
            yield env.timeout(retry_s)

    def device(dev):
        seq = 0
        nxt_hb = rng.uniform(0, heartbeat_s)
        nxt_ev = rng.exponential(86400 / events_per_day)
        while env.now < t_end:
            t_next = min(nxt_hb, nxt_ev)
            yield env.timeout(max(0.0, t_next - env.now))
            kind = "estado" if t_next == nxt_hb else "evento"
            seq += 1
            p = {"d": dev, "s": seq, "t": round(env.now, 3), "e": kind if kind == "estado" else rng.choice(["aceito", "rejeitado", "bloqueado"], p=[0.8, 0.18, 0.02]),
                 "sc": round(float(rng.normal(1.0, 0.3)), 3), "m": round(float(rng.normal(0.4, 0.2)), 3), "n": int(rng.integers(3, 8)), "r": int(rng.normal(-60, 8))}
            raw = sign(keys[dev], p)
            env.process(deliver(dev, raw, env.now, qos))
            if t_next == nxt_hb:
                nxt_hb += heartbeat_s
            else:
                nxt_ev += rng.exponential(86400 / events_per_day)

    for d in range(n_dev):
        env.process(device(d))
    t0 = time.perf_counter()
    env.run(until=t_end)
    wall = time.perf_counter() - t0
    out = {"dispositivos": n_dev, "dias": dias, "qos": qos, "perda": loss, "rtt_ms": rtt_ms, "heartbeat_s": heartbeat_s,
           "enviadas": sent[0], "entregues_unicas": delivered[0], "duplicadas_descartadas": dup[0], "retransmissoes": retx[0],
           "lat_p50_s": float(np.percentile(lat, 50)) if lat else None, "lat_p99_s": float(np.percentile(lat, 99)) if lat else None,
           "assinaturas": ver.stats, "tempo_real_s": round(wall, 1)}
    if db:
        n = db.execute("SELECT COUNT(*) FROM eventos").fetchone()[0]
        out["linhas_banco"] = n
        out["db_ms_por_insercao"] = round(db_cost[0] / max(n, 1) * 1000, 4)
    return out


# --------------------------------- ataques ao protocolo ---------------------------------
def protocol_attacks(seed=0, n=1000):
    """Fracao de mensagens de atacante aceitas, por configuracao de defesa: nenhuma, so MAC, MAC+sequencia, MAC+sequencia+janela."""
    rng = random.Random(seed)
    key, other = make_key(7), make_key(8)
    now = 1000.0
    body = lambda s_, t_, e: {"d": 7, "s": s_, "t": t_, "e": e, "sc": 1.0, "m": 0.4, "n": 5, "r": -60}
    good = [sign(key, body(i + 1, now + i, "aceito")) for i in range(10)]
    old = sign(key, body(999, now - 3600, "aceito"))
    base = sign(key, body(50, now + 20, "rejeitado"))
    forge = lambda i: json.dumps(body(100 + i, now + 20, "aceito"), separators=(",", ":"), sort_keys=True).encode() + b"|" + bytes(rng.getrandbits(8) for _ in range(16)).hex().encode()
    attacks = {
        "repeticao_de_mensagem_boa": lambda i: good[3],
        "forja_sem_a_chave": forge,
        "adulteracao_rejeitado_para_aceito": lambda i: base.replace(b"rejeitado", b"aceito"),
        "valida_antiga_reenviada_1h_depois": lambda i: old,
        "chave_de_outro_dispositivo": lambda i: sign(other, body(2000 + i, now + 20, "aceito")),
    }
    cfgs = {"sem_defesa": dict(use_mac=False, use_seq=False, use_time=False), "so_MAC": dict(use_mac=True, use_seq=False, use_time=False),
            "MAC+sequencia": dict(use_mac=True, use_seq=True, use_time=False), "MAC+sequencia+janela": dict(use_mac=True, use_seq=True, use_time=True)}
    res = {}
    for cname, c in cfgs.items():
        res[cname] = {}
        for aname, mk in attacks.items():
            v = Verifier(30, **c)
            for i, g in enumerate(good):
                v.check(key, g, now + i, 7)
            ok = sum(bool(v.check(key, mk(i), now + 20, 7)[0]) for i in range(n))
            res[cname][aname] = ok / n
    res["forca_bruta_MAC_128bits_prob_por_tentativa"] = 2.0 ** -128
    return res


# ---------------------------------- banco de dados ----------------------------------
def db_study(n_dev=10000, events_per_day=20, heartbeat_s=300, dias=365, sample_days=2, seed=0):
    """Esquema do projeto em SQLite: crescimento ao longo de um ano (extrapolado de uma amostra) e latencia de consultas do painel."""
    rng = np.random.default_rng(seed)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados", "db_teste.sqlite")
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    db.executescript("""PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
        CREATE TABLE dispositivos(id INTEGER PRIMARY KEY, nome TEXT, porta TEXT, criado REAL);
        CREATE TABLE eventos(id INTEGER PRIMARY KEY, dispositivo INT, ts REAL, seq INT, evento TEXT, score REAL, margem REAL, n_batidas INT, rssi INT,
                             FOREIGN KEY(dispositivo) REFERENCES dispositivos(id));
        CREATE INDEX ix_ev_disp_ts ON eventos(dispositivo, ts);
        CREATE INDEX ix_ev_ts ON eventos(ts);
        CREATE TABLE alertas(id INTEGER PRIMARY KEY, dispositivo INT, ts REAL, tipo TEXT);
        CREATE TABLE comandos(id INTEGER PRIMARY KEY, dispositivo INT, ts REAL, tipo TEXT, nonce INT, status TEXT);""")
    db.executemany("INSERT INTO dispositivos VALUES (?,?,?,?)", [(d, f"disp{d}", f"porta{d}", 0.0) for d in range(n_dev)])
    per_day = n_dev * (events_per_day + 86400 // heartbeat_s)
    rows = []
    t0 = time.perf_counter()
    cnt = 0
    for day in range(sample_days):
        for d in range(0, n_dev, 1):
            ne = events_per_day + 86400 // heartbeat_s
            ts = day * 86400 + np.sort(rng.uniform(0, 86400, ne))
            ev = rng.choice(["aceito", "rejeitado", "bloqueado", "estado"], ne, p=[0.05, 0.01, 0.001, 0.939])
            sc = rng.normal(1, 0.3, ne); mg = rng.normal(0.4, 0.2, ne)
            rows.extend((d, float(ts[i]), cnt + i, ev[i], float(sc[i]), float(mg[i]), 5, -60) for i in range(ne))
            cnt += ne
            if len(rows) > 200000:
                db.executemany("INSERT INTO eventos(dispositivo,ts,seq,evento,score,margem,n_batidas,rssi) VALUES (?,?,?,?,?,?,?,?)", rows); rows = []
    if rows:
        db.executemany("INSERT INTO eventos(dispositivo,ts,seq,evento,score,margem,n_batidas,rssi) VALUES (?,?,?,?,?,?,?,?)", rows)
    db.commit()
    t_ins = time.perf_counter() - t0
    n_rows = db.execute("SELECT COUNT(*) FROM eventos").fetchone()[0]
    size_mb = os.path.getsize(path) / 1e6
    q = {}
    def timeit(name, sql, args=()):
        t = time.perf_counter(); r = db.execute(sql, args).fetchall(); q[name] = {"ms": round((time.perf_counter() - t) * 1000, 2), "linhas": len(r)}
    t_last = sample_days * 86400
    timeit("ultimos_20_eventos_de_1_porta", "SELECT * FROM eventos WHERE dispositivo=? ORDER BY ts DESC LIMIT 20", (123,))
    timeit("falhas_ultimas_24h_todas_as_portas", "SELECT dispositivo, COUNT(*) FROM eventos WHERE evento='rejeitado' AND ts>? GROUP BY dispositivo", (t_last - 86400,))
    timeit("margem_media_por_dia_1_porta (deriva)", "SELECT CAST(ts/86400 AS INT) d, AVG(margem) FROM eventos WHERE dispositivo=? AND evento IN ('aceito','rejeitado') GROUP BY d", (456,))
    timeit("portas_sem_sinal_ha_1h", "SELECT dispositivo FROM eventos GROUP BY dispositivo HAVING MAX(ts) < ?", (t_last - 3600,))
    timeit("contagem_total", "SELECT COUNT(*) FROM eventos")
    ano_linhas = n_rows / sample_days * dias
    return {"dispositivos": n_dev, "linhas_amostra": n_rows, "mb_amostra": round(size_mb, 1), "insercao_linhas_por_s": int(n_rows / t_ins),
            "mb_por_dia": round(size_mb / sample_days, 1), "gb_por_ano": round(size_mb / sample_days * dias / 1000, 1), "linhas_por_ano": int(ano_linhas), "consultas": q}
