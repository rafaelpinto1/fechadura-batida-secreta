"""EXPERIMENTO ESP32 VIRTUAL: RAM, Flash, ciclos, folga de tempo real, energia, bateria, desgaste, e int8 bit-a-bit.
Premissas do chip em esp32sim.CHIP (faixas min/tipico/max). NAO sao medidas."""
import json
import numpy as np
import torch
import esp32sim as E
import nets

out = {"premissas": {k: v for k, v in E.CHIP.items()}}
rows = []
print(f"{'pipeline':44s} {'RAM pico KB':>11s} {'+TLS KB':>8s} {'livre KB':>8s} | {'Flash B':>8s} | {'ms (min/tip/max)':>20s} {'folga':>6s} | cabe?")
for fs, win in ((1000, 300), (500, 150), (250, 75), (125, 38)):
    for fam, mp, ma, mm, label in (
        (("tempo", "bandas8", "centroide", "canais"), 0, 0, 0, "caracteristicas"),
        (("bandas8",), 0, 0, 0, "so bandas8"),
        ((), 1452, 1200, 28912, "rede tiny w8 d3 (1,4 mil params)"),
        ((), 4148, 2400, 94224, "rede tiny w16 d3 (4,1 mil params)")):
        p = E.Pipeline(fs=fs, window=win, n_ch=4, feat_families=fam, model_params=mp, model_peak_act=ma, model_macs=mm, n_templates=1, template_bytes=64)
        ram = E.ram_budget(p); fl = E.flash_budget(p)
        cyc = {m: E.cycles_inference(p, m) for m in ("min", "tipico", "max")}
        ms = {m: E.latency_ms(c) for m, c in cyc.items()}
        t, jan, folga = E.adc_headroom(p, cyc["tipico"])
        fits = ram["pico_concorrente"] <= ram["livre_app"] and (fl["pesos_int8"] + fl["templates"]) <= fl["livre_app"]
        r = {"pipeline": f"{fs}Hz {win}amostras {label}", "ram_pico_B": ram["pico_inferencia"], "ram_com_tls_B": ram["pico_concorrente"], "ram_livre_B": ram["livre_app"],
             "flash_B": fl["pesos_int8"] + fl["templates"], "ms": ms, "folga_tempo_real": round(folga, 3), "cabe": bool(fits)}
        rows.append(r)
        print(f"{r['pipeline']:44s} {ram['pico_inferencia']/1024:11.1f} {ram['pico_concorrente']/1024:8.1f} {ram['livre_app']/1024:8.1f} | {r['flash_B']:8d} | {ms['min']:6.2f}/{ms['tipico']:6.2f}/{ms['max']:6.2f} {folga:6.2f} | {'sim' if fits else 'NAO'}")
out["pipelines"] = rows

print("\n== Energia e bateria (2600 mAh, 80% aproveitaveis) ==")
bat = []
for listening in ("always_on", "modem_sleep", "light_sleep", "wake_on_knock"):
    for kn in (5, 20, 60):
        mah = E.energy_day(knocks_per_day=kn, listening=listening, telemetry_per_day=60)
        d = E.battery_life_days(mah)
        bat.append({"escuta": listening, "batidas_dia": kn, "mAh_dia": round(mah, 2), "dias": round(d, 1)})
        print(f"  {listening:14s} {kn:3d} batidas/dia: {mah:8.2f} mAh/dia -> {d:9.1f} dias ({d/365:5.2f} anos)")
out["bateria"] = bat

print("\n== Desgaste da flash (atualizacao do modelo do dono) ==")
wear = {}
for u in (1, 10, 100, 1000):
    y = E.flash_wear_years(u); wear[str(u)] = y; print(f"  {u:5d} escritas/dia em 2 setores: {y:12.1f} anos")
out["desgaste_anos"] = wear

print("\n== ADC do ESP32: ruido e nao linearidade sobre batidas reais (efeito no EER do modelo simples) ==")
from world import load_real_windows
from verify import evaluate
from features import extract
W, FS = load_real_windows()
rng = np.random.default_rng(0)
adc = {}
for mode in ("min", "tipico", "max"):
    Wq = np.stack([[[E.adc_esp32(W[p, s, k].astype(float), mode=mode, rng=rng, bits=12) for k in range(10)] for s in range(10)] for p in range(15)])
    X = np.array([[[extract(Wq[p, s, k], FS, ("tempo", "bandas8", "centroide", "canais")) for k in range(10)] for s in range(10)] for p in range(15)])
    e = np.mean([evaluate(X, [0, 1], list(range(2, 10)), rng=np.random.default_rng(r), boot=1, max_imp_persons=14)["eer_teste"] for r in range(10)])
    adc[mode] = float(e); print(f"  ADC {mode:7s} (12 bits, ruido e INL): EER={e:.3f}")
out["adc_esp32"] = adc

print("\n== int8 bit-a-bit: rede treinada em dados reais, float x int8 ==")
import nets as N
A = np.array([[[ (lambda w: (w - w.mean(-1, keepdims=True)) / (np.sqrt(((w - w.mean(-1, keepdims=True)) ** 2).mean()) + 1e-9))(W[p, s, k]) for k in range(10)] for s in range(10)] for p in range(15)]).astype(np.float32)
res = {}
for act in ("relu", "pau"):
    ds = []
    for seed in range(3):
        sp = np.random.default_rng(seed).permutation(15); tr, te = sp[:10], sp[10:]
        torch.manual_seed(seed)
        m = N.TinyEmbed(4, width=8, depth=3, emb=16, act=act)
        N.triplet_train(m, torch.tensor(A[tr].reshape(10, 100, 4, -1)), epochs=25, seed=seed)
        x = torch.tensor(A[te].reshape(-1, 4, A.shape[-1]))
        ef = m(x).detach()
        eq = E.int8_forward(m, x, act_samples=torch.tensor(A[tr].reshape(-1, 4, A.shape[-1])[:600]))
        cos = torch.nn.functional.cosine_similarity(ef, eq, dim=-1)
        # EER de verificacao com float e int8
        def eer(emb):
            emb = emb.reshape(5, 10, 10, -1).numpy()
            tm = emb[:, :2].reshape(5, -1, emb.shape[-1]).mean(1)
            from verify import eer_from_scores
            g, im = [], []
            for i in range(5):
                g.append(np.linalg.norm(emb[i, 2:].reshape(-1, emb.shape[-1]) - tm[i], axis=1))
                for j in range(5):
                    if j != i: im.append(np.linalg.norm(emb[j, 2:].reshape(-1, emb.shape[-1]) - tm[i], axis=1))
            return eer_from_scores(np.concatenate(g), np.concatenate(im))[0]
        ds.append({"cos_float_int8_medio": float(cos.mean()), "cos_pior": float(cos.min()), "eer_float": eer(ef), "eer_int8": eer(eq)})
    res[act] = {k: float(np.mean([d[k] for d in ds])) for k in ds[0]}
    print(f"  {act:5s}: similaridade float x int8 = {res[act]['cos_float_int8_medio']:.4f} (pior {res[act]['cos_pior']:.3f}) | EER float {res[act]['eer_float']:.3f} -> int8 {res[act]['eer_int8']:.3f}")
out["int8"] = res
json.dump(out, open("resultados/exp_esp32.json", "w", encoding="utf-8"), indent=1, default=float)
print("-> resultados/exp_esp32.json")
