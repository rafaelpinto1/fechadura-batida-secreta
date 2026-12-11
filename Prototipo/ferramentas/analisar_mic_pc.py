"""Roda o detector de referencia do firmware sobre uma gravacao do microfone do PC (dado provisorio)."""
import sys, math, numpy as np, soundfile as sf
from scipy.signal import resample_poly
sys.path.insert(0, 'firmware/fechadura/referencia')
import modelo_ref as M
x, fs = sf.read(sys.argv[1]); x = x if x.ndim == 1 else x[:,0]
y = resample_poly(x, 1000, fs)                      # 1 kHz, como o firmware (filtro anti-aliasing do resample)
esc = 1500/np.abs(y).max()
raw = np.clip(np.round(2048 + y*esc), 0, 4095).astype(int)
sec = M.projetar_sos(M.LO_PADRAO, M.HI_PADRAO, M.FS)
def rodar(theta):
    d = M.Detector(sec, theta); ini=[]; pic=[]
    for i, v in enumerate(raw):
        idx=i+1; on=d.processar(int(v), idx); e=float(d.e)
        if on is not None: ini.append(on); pic.append(e)
        if ini and (idx-ini[-1])<M.N_PICO_JAN and e>pic[-1]: pic[-1]=e
    return ini, pic
ini, pic = rodar(0.0)
print("batidas com theta=0:", len(ini), " pico max:", round(max(pic),1) if pic else None)
if pic:
    theta = 0.10*float(np.percentile(pic,95))               # piso = 10% do pico tipico (regra do contrato)
    ini, pic = rodar(theta)
    print("theta=%.1f  batidas: %d" % (theta, len(ini)))
    # agrupa em rodadas (silencio > 2 s)
    r=[[ini[0]]]
    for a,b in zip(ini[:-1], ini[1:]):
        (r.append([b]) if b-a>1500 else r[-1].append(b))
    print("rodadas:", len(r), [len(g) for g in r])
    for k,g in enumerate(r):
        iv = M.intervalos(g) if len(g)>1 else []
        print(k+1, len(g), [round(v,3) for v in iv])
