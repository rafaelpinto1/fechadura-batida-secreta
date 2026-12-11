"""Grava o microfone do PC (provisorio, ate o disco piezo chegar). Uso: py gravar_mic_pc.py saida.wav [segundos]"""
import sys, numpy as np, sounddevice as sd, soundfile as sf
saida = sys.argv[1]; seg = float(sys.argv[2]) if len(sys.argv) > 2 else 60
fs = 16000
print("GRAVANDO", seg, "s", flush=True)
x = sd.rec(int(seg*fs), samplerate=fs, channels=1, dtype='float32', device=1)
sd.wait()
sf.write(saida, x, fs)
print("pico", float(np.abs(x).max()), "rms", float(np.sqrt((x**2).mean())))
