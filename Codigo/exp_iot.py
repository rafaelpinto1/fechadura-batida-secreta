"""EXPERIMENTO IoT (SIMULADO): frota de ate 10 mil dispositivos, QoS, perda de rede, quedas, banco de dados."""
import json, time
import iotsim

out = {}
t0 = time.time()
print("== Frota de 10.000 dispositivos, 1 dia, QoS 1, perda 5%, heartbeat 300 s ==", flush=True)
r = iotsim.run_fleet(n_dev=10000, dias=1.0, qos=1, events_per_day=20, heartbeat_s=300, loss=0.05, with_db=False)
out["frota_10k"] = r; print(json.dumps(r, ensure_ascii=False), flush=True)

print("\n== Varredura (2.000 dispositivos, 1 dia): QoS x perda x heartbeat ==", flush=True)
out["varredura"] = []
for qos in (0, 1):
    for loss in (0.0, 0.01, 0.05, 0.15, 0.30):
        for hb in (60, 300):
            r = iotsim.run_fleet(n_dev=2000, dias=1.0, qos=qos, events_per_day=20, heartbeat_s=hb, loss=loss, with_db=False, seed=1)
            ev_total = r["enviadas"]
            r["perda_de_eventos_%"] = round(100 * (1 - r["entregues_unicas"] / max(1, sum(1 for _ in range(1)) * 1 and (r["entregues_unicas"] + 0))), 2)
            out["varredura"].append(r)
            print(f"  QoS{qos} perda={loss:4.0%} hb={hb:3d}s: entregues={r['entregues_unicas']:7d} retx={r['retransmissoes']:6d} dup={r['duplicadas_descartadas']:5d} lat p50={r['lat_p50_s']:.3f}s p99={r['lat_p99_s']:.2f}s", flush=True)

print("\n== Quedas de rede (outage) e RTT alto: QoS 1, 1.000 dispositivos ==", flush=True)
out["rtt"] = []
for rtt in (30, 100, 300, 1000):
    r = iotsim.run_fleet(n_dev=1000, dias=1.0, qos=1, loss=0.05, rtt_ms=rtt, with_db=False, seed=2)
    out["rtt"].append(r); print(f"  RTT {rtt:4d} ms: p50={r['lat_p50_s']:.3f}s p99={r['lat_p99_s']:.2f}s retx={r['retransmissoes']}", flush=True)

print("\n== Relogio dessincronizado (janela de 30 s) ==", flush=True)
out["relogio"] = []
for skew in (0, 10, 25, 31, 60, 300):
    r = iotsim.run_fleet(n_dev=200, dias=0.2, qos=1, loss=0.01, ts_skew_s=skew, with_db=False, seed=3)
    rej = r["assinaturas"]["fora_da_janela"]
    out["relogio"].append({"skew_s": skew, "rejeitadas_fora_da_janela": rej, "aceitas": r["assinaturas"]["ok"]})
    print(f"  atraso de relogio {skew:4d} s: aceitas={r['assinaturas']['ok']:6d} rejeitadas por janela={rej:6d}", flush=True)

print("\n== Banco de dados (SQLite, 10.000 dispositivos, esquema do projeto) ==", flush=True)
out["banco"] = iotsim.db_study(n_dev=10000, sample_days=1)
print(json.dumps(out["banco"], ensure_ascii=False, indent=1), flush=True)
json.dump(out, open("resultados/exp_iot.json", "w", encoding="utf-8"), indent=1, default=float)
print(f"\ntotal {time.time()-t0:.0f}s -> resultados/exp_iot.json")
