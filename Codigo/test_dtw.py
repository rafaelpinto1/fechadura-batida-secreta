"""Testes de correcao e custo da DTW (APA). Rodar: py test_dtw.py"""
import json
import random
import time
import tracemalloc

from dtw import dtw_full, dtw_rolling, dtw_banded

random.seed(1)
rows = []
ok = True


def check(name, cond, extra=""):
    global ok
    ok &= bool(cond)
    print(("PASSOU " if cond else "FALHOU ") + name + (" | " + extra if extra else ""))
    rows.append({"teste": name, "passou": bool(cond), "detalhe": extra})


# 1) rolling == full em 300 pares aleatorios de tamanhos diferentes
bad = 0
for _ in range(300):
    n, m = random.randint(1, 25), random.randint(1, 25)
    a = [random.random() for _ in range(n)]
    b = [random.random() for _ in range(m)]
    if abs(dtw_full(a, b)[0] - dtw_rolling(a, b)[0]) > 1e-9:
        bad += 1
check("rolling igual a full (300 pares, tamanhos diferentes)", bad == 0, f"divergencias={bad}")

# 2) banded com w >= n-1 igual a full, mesmo tamanho
bad = 0
for _ in range(300):
    n = random.randint(1, 25)
    a = [random.random() for _ in range(n)]
    b = [random.random() for _ in range(n)]
    if abs(dtw_full(a, b)[0] - dtw_banded(a, b, n)[0]) > 1e-9:
        bad += 1
check("banded com banda larga igual a full (300 pares)", bad == 0, f"divergencias={bad}")

# 3) banded com banda estreita nunca e menor que full (restringe caminhos)
viol = 0
for _ in range(300):
    n = random.randint(4, 25)
    a = [random.random() for _ in range(n)]
    b = [random.random() for _ in range(n)]
    w = random.randint(0, 3)
    if dtw_banded(a, b, w)[0] < dtw_full(a, b)[0] - 1e-9:
        viol += 1
check("banda estreita >= full em todos os casos", viol == 0, f"violacoes={viol}")

# 4) contagem de celulas e memoria guardada (analitico) + medida (tracemalloc)
print("\nCusto por tamanho (n = m):")
print(f"{'n':>5} {'w':>4} | {'celulas full':>12} {'celulas band':>12} | {'guard. full':>11} {'guard. roll':>11} {'guard. band':>11} | {'pico KB full':>12} {'roll':>8} {'band':>8} | {'t full(ms)':>10} {'t band(ms)':>10}")
cost = []
for n in (50, 100, 200, 400):
    for w in (5, 20):
        a = [random.random() for _ in range(n)]
        b = [random.random() for _ in range(n)]
        out = {}
        for name, fn in (("full", lambda: dtw_full(a, b)), ("roll", lambda: dtw_rolling(a, b)), ("band", lambda: dtw_banded(a, b, w))):
            tracemalloc.start()
            t0 = time.perf_counter()
            d, cells, stored = fn()
            dt = (time.perf_counter() - t0) * 1000
            peak = tracemalloc.get_traced_memory()[1] / 1024
            tracemalloc.stop()
            out[name] = (d, cells, stored, peak, dt)
        print(f"{n:5d} {w:4d} | {out['full'][1]:12d} {out['band'][1]:12d} | {out['full'][2]:11d} {out['roll'][2]:11d} {out['band'][2]:11d} | {out['full'][3]:12.1f} {out['roll'][3]:8.1f} {out['band'][3]:8.1f} | {out['full'][4]:10.1f} {out['band'][4]:10.1f}")
        cost.append({"n": n, "w": w, "celulas_full": out["full"][1], "celulas_banda": out["band"][1],
                     "guardadas_full": out["full"][2], "guardadas_rolling": out["roll"][2], "guardadas_banda": out["band"][2],
                     "pico_kb_full": round(out["full"][3], 1), "pico_kb_rolling": round(out["roll"][3], 1), "pico_kb_banda": round(out["band"][3], 1),
                     "ms_full": round(out["full"][4], 2), "ms_banda": round(out["band"][4], 2)})

# 5) celulas da banda ~ n*(2w+1), nao n^2
n, w = 400, 5
a = [random.random() for _ in range(n)]
b = [random.random() for _ in range(n)]
cells = dtw_banded(a, b, w)[1]
check("celulas da banda ~ n*(2w+1)", abs(cells - n * (2 * w + 1)) < n * w, f"calculadas={cells}, n*(2w+1)={n*(2*w+1)}")

# 6) o caso do projeto: ritmo de ate 8 batidas -> 7 intervalos
a = [random.random() for _ in range(7)]
b = [random.random() for _ in range(7)]
_, c, s = dtw_full(a, b)
check("ritmo de 7 intervalos: tabela cheia tem so 64 celulas (otimizar memoria e irrelevante)", s == 64, f"celulas guardadas={s}")

json.dump({"testes": rows, "custo": cost, "todos_passaram": ok}, open("resultados/dtw_testes.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print("\nTODOS PASSARAM" if ok else "\nHA FALHAS")
