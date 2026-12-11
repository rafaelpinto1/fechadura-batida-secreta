"""Testes do modelo de referencia (sem hardware):  py test_referencia.py   (ou:  py -m unittest test_referencia -v)

Conferem que o modelo que gera os vetores do autoteste e correto:
  - o projeto do filtro (a mesma conta do firmware) bate com scipy.signal.butter;
  - a deteccao causal em float32 acha os mesmos inicios que uma implementacao vetorizada em float64 do Algoritmo 1;
  - a regra de inicio, o refratario, o piso e a razao se comportam como no texto;
  - a decisao por ritmo bate com ferramentas/protocolo.py (intervalos, distancia, margem, padrao do cadastro);
  - o contador de sequencia em blocos de 64 nunca repete s;
  - autoteste_vetores.h esta em dia com o modelo.
"""
import os
import sys
import unittest

import numpy as np
from scipy import signal

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(AQUI, "..", "..", "..", "ferramentas"))
import modelo_ref as m            # noqa: E402
import protocolo as proto         # noqa: E402
import gerar_vetores as gv        # noqa: E402

SECOES = m.projetar_sos(m.LO_PADRAO, m.HI_PADRAO, m.FS)


class Filtro(unittest.TestCase):
    def test_projeto_igual_ao_scipy(self):
        sp = signal.butter(4, [m.LO_PADRAO, m.HI_PADRAO], "bandpass", fs=m.FS, output="sos")
        f = np.linspace(20, 480, 200)
        _, h = signal.sosfreqz(sp, worN=2 * np.pi * f / m.FS)
        mine = np.array([m.magnitude(SECOES, x, m.FS) for x in f])
        self.assertLess(np.max(np.abs(np.abs(h) - mine)), 1e-9)

    def test_outra_faixa(self):
        for lo, hi in [(150.0, 250.0), (100.0, 300.0), (20.0, 220.0)]:
            sp = signal.butter(4, [lo, hi], "bandpass", fs=m.FS, output="sos")
            f = np.linspace(10, 490, 100)
            _, h = signal.sosfreqz(sp, worN=2 * np.pi * f / m.FS)
            mine = np.array([m.magnitude(m.projetar_sos(lo, hi, m.FS), x, m.FS) for x in f])
            self.assertLess(np.max(np.abs(np.abs(h) - mine)), 1e-9, (lo, hi))

    def test_ganho_um_no_centro_e_rejeita_continua(self):
        centro = np.sqrt(m.LO_PADRAO * m.HI_PADRAO)
        self.assertAlmostEqual(m.magnitude(SECOES, centro, m.FS), 1.0, delta=0.02)
        self.assertLess(m.magnitude(SECOES, 0.5, m.FS), 1e-3)

    def test_float32_proximo_do_float64(self):
        self.assertLess(gv.gerar()[1]["dev_f32_vs_scipy"], 1e-5)

    def test_entrada_constante_da_saida_nula_desde_a_primeira_amostra(self):
        f = m.Filtro(SECOES)
        for _ in range(50):
            self.assertAlmostEqual(float(f.processar(2048)), 0.0, delta=1e-3)


class Deteccao(unittest.TestCase):
    def _caso(self, ini, theta=15.0):
        return m.rodar_caso(SECOES, theta, gv.SEED, gv.RUIDO, gv.AMP0, gv.DECAI, gv.COMP, ini, gv.dur(ini))

    def test_acha_os_seis_inicios_perto_do_verdadeiro(self):
        on, pk = self._caso(gv.BASE)
        self.assertEqual(len(on), 6)
        for o, v in zip(on, gv.BASE):
            self.assertTrue(-2 <= o - v <= 12, (o, v))          # atraso ate o limiar da janela de 8 ms cruzar

    def test_intervalos_preservados(self):
        on, _ = self._caso(gv.BASE)
        for a, b in zip(np.diff(on), np.diff(gv.BASE)):
            self.assertLessEqual(abs(a - b), 4)

    def test_so_ruido_nao_dispara(self):
        on, _ = self._caso([], theta=15.0)
        self.assertEqual(on, [])

    def test_piso_alto_demais_nao_detecta(self):
        on, _ = self._caso(gv.BASE, theta=5000.0)
        self.assertEqual(on, [])

    def test_refratario_funde_batidas_a_menos_de_100_ms(self):
        on, _ = self._caso([600, 650, 1100])           # 2a rajada 50 ms depois da 1a: nao e nova batida
        self.assertEqual(len(on), 2)

    def test_concorda_com_filtro_vetorizado(self):
        """Causal em float64 (scipy) x laco em float32: a envoltoria deve concordar em 0,5%."""
        g = m.Gerador(gv.SEED, gv.RUIDO, gv.AMP0, gv.DECAI, gv.COMP, gv.BASE)
        x = np.array([g.proximo() for _ in range(gv.dur(gv.BASE))], dtype=float)
        sos = np.array([[b0, b1, b2, 1.0, a1, a2] for b0, b1, b2, a1, a2 in SECOES])
        zi = signal.sosfilt_zi(sos) * x[0] * 0
        # estado inicial em regime para entrada constante igual a x[0] (a saida da 1a secao e 0)
        zi = np.zeros((4, 2)); zi[0] = [(0 + sos[0, 2]) * x[0], sos[0, 2] * x[0]]
        y, _ = signal.sosfilt(sos, x, zi=zi)
        e64 = np.convolve(np.abs(y), np.ones(4) / 4, mode="full")[: len(y)]
        d = m.Detector(SECOES, 15.0)
        e32 = []
        for i, v in enumerate(x):
            d.processar(int(v), i + 1)
            e32.append(float(d.e))
        e32 = np.array(e32)
        # nas 3 primeiras amostras o anel de 4 ainda esta enchendo (igual nos dois)
        self.assertLess(np.max(np.abs(e32 - e64)) / np.max(e64), 5e-3)


class Decisao(unittest.TestCase):
    def test_igual_ao_protocolo_py(self):
        t = [100, 400, 600, 1000, 1200, 1600]
        self.assertEqual(m.intervalos(t), proto.intervalos_normalizados(t))
        p = proto.intervalos_normalizados(t)
        for tent in (t, [x * 1.3 for x in t], [100, 300, 700, 800, 1300, 1600]):
            a, mg = m.decidir(tent, p, 0.12)
            a2, mg2 = proto.decidir(tent, p, 0.12)
            self.assertEqual(a, a2)
            self.assertAlmostEqual(mg, mg2, places=12)

    def test_numero_diferente_de_batidas(self):
        p = proto.intervalos_normalizados([0, 300, 500, 900, 1100, 1500])
        self.assertEqual(m.decidir([0, 300, 500, 900, 1100], p, 0.12), (None, None))

    def test_padrao_do_cadastro(self):
        ex = [[0, 300, 500, 900, 1100, 1500], [0, 305, 510, 900, 1095, 1500], [0, 298, 502, 905, 1100, 1510]]
        a = m.padrao_do_cadastro(ex)
        b = proto.padrao_do_cadastro(ex)
        for x, y in zip(a, b):
            self.assertAlmostEqual(x, y, places=6)
        self.assertAlmostEqual(sum(a), 1.0, places=5)

    def test_mediana(self):
        self.assertEqual(m.mediana([3, 1, 2]), 2)
        self.assertEqual(m.mediana([4, 1, 2, 3]), 2.5)


class Sequencia(unittest.TestCase):
    def test_nunca_repete_apos_reiniciar_em_qualquer_ponto(self):
        gravado = [0]
        vistos = set()
        c = proto.ContadorEmBlocos(gravado[0], lambda v: gravado.__setitem__(0, v))
        for rodada in range(200):
            n = (rodada * 37) % 150
            for _ in range(n):
                s = c.proximo()
                self.assertNotIn(s, vistos)
                vistos.add(s)
            c = proto.ContadorEmBlocos(gravado[0], lambda v: gravado.__setitem__(0, v))     # reinicio sem aviso
        self.assertGreater(len(vistos), 1000)

    def test_gravacoes_sao_raras(self):
        n = [0]
        c = proto.ContadorEmBlocos(0, lambda v: n.__setitem__(0, n[0] + 1))
        for _ in range(640):
            c.proximo()
        self.assertEqual(n[0], 1 + 9)           # 1 ao ligar + 1 ao passar de cada multiplo de 64 (eventos 65, 129, ..., 577)


class Vetores(unittest.TestCase):
    def test_header_em_dia(self):
        texto, info = gv.gerar()
        with open(gv.SAIDA, encoding="utf-8") as f:
            atual = f.read()
        self.assertEqual(texto, atual, "rode gerar_vetores.py de novo")

    def test_decisoes_esperadas(self):
        _, info = gv.gerar()
        d = {n: (a, mg, k) for n, a, mg, k in info["decisoes"]}
        self.assertTrue(d["igual_com_jitter"][0])
        self.assertTrue(d["mais_lento_x1_25"][0])
        self.assertTrue(d["mais_rapido_x0_8"][0])
        self.assertFalse(d["ritmo_diferente"][0])
        self.assertIsNone(d["cinco_batidas"][1])
        self.assertIsNone(d["sete_batidas"][1])
        self.assertEqual(d["so_ruido"][2], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
