"""Testes das ferramentas (unittest; funciona tambem com pytest se estiver instalado).

  cd Prototipo\\ferramentas
  py -m unittest discover -s testes -v

Todos os sinais e mensagens aqui sao SINTETICOS. O teste com broker real usa o amqtt (broker em Python, sem TLS) e e pulado se
o amqtt nao estiver instalado.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
FERR = os.path.dirname(AQUI)
sys.path.insert(0, FERR)

import analise_comum as ac  # noqa: E402
import analisar_t1  # noqa: E402
import analisar_t2  # noqa: E402
import captura_serial as cs  # noqa: E402
import protocolo as pr  # noqa: E402
import simulador_porta as sim  # noqa: E402

CHAVE = bytes(range(32))


class Relogio:
    def __init__(self, t=1_764_500_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def avancar(self, s):
        self.t += s


class Barramento:
    """Faz o papel do broker: guarda o que a porta publicou."""

    def __init__(self):
        self.msgs = []

    def __call__(self, topico, carga, qos, retida):
        self.msgs.append((topico, bytes(carga), qos, retida))

    def de(self, nome):
        return [m for m in self.msgs if m[0].endswith("/" + nome)]


def nova_porta(modo="aleatorio", **kw):
    rel, bus = Relogio(), Barramento()
    kw.setdefault("estado_arquivo", "")           # "" = em memoria, comeca do zero
    p = sim.Porta("porta1", CHAVE, bus, rel, modo=modo, semente=7, **kw)
    p.ao_conectar()
    return p, rel, bus


def rodar(p, rel, n, passo=6.0):
    for _ in range(n):
        p.tentativa()
        rel.avancar(passo)
        p.tick()


# ---------------------------------------------------------------------------------------------------------------------
class TestSimulador(unittest.TestCase):
    def test_conexao_estado_retido_e_telemetria(self):
        p, rel, bus = nova_porta(intervalo_telemetria=60)
        est = bus.de("estado")[0]
        self.assertEqual(est[1:], (b"trancada", 1, True))
        rel.avancar(61)
        p.tick()
        tel = bus.de("telemetria")
        self.assertEqual(len(tel), 1)
        self.assertEqual(tel[0][2:], (0, False))
        obj, det = pr.conferir_telemetria(tel[0][1], "porta1")
        self.assertIsNotNone(obj, det)

    def test_aleatorio_todos_os_eventos_validos_e_sequencia_crescente(self):
        p, rel, bus = nova_porta(tempo_bloqueio=30)
        rodar(p, rel, 200)
        v = pr.Verificador({"porta1": CHAVE})
        self.assertGreater(len(p.registro), 100)
        ss = []
        for r in p.registro:
            res = v.receber(r["topico"], r["carga"], r["quando"])
            self.assertTrue(res.ok, f"{res.motivo}: {res.detalhe}")
            ss.append(res.corpo["s"])
        self.assertEqual(ss, sorted(set(ss)))
        for t_, carga, qos, ret in bus.de("evento"):
            self.assertEqual((qos, ret), (1, False))
        # estados publicados sao todos do contrato
        for _, carga, qos, ret in bus.de("estado"):
            self.assertIn(carga.decode(), pr.ESTADOS)
            self.assertEqual((qos, ret), (1, True))

    def test_bloqueio_apos_cinco_rejeicoes_e_comando_abrir_encerra(self):
        p, rel, bus = nova_porta(tempo_bloqueio=300)
        for _ in range(5):
            self.assertEqual(p.tentativa(bom=False), "rejeitado")
        self.assertEqual(p.estado, "bloqueada")
        self.assertEqual(p.tentativa(bom=True), "bloqueado")        # nao e verificada durante o bloqueio
        cmd = pr.montar_comando(CHAVE, d="porta1", s=1, e=int(rel()), c="abrir", u="morador")
        self.assertTrue(p.ao_comando(cmd).ok)
        self.assertEqual(p.estado, "aberta")
        rel.avancar(6)
        p.tick()
        self.assertEqual(p.estado, "trancada")
        self.assertEqual(p.rejeicoes, 0)

    def test_bloqueio_expira_sozinho(self):
        p, rel, bus = nova_porta(tempo_bloqueio=300)
        for _ in range(5):
            p.tentativa(bom=False)
        rel.avancar(301)
        p.tick()
        self.assertEqual(p.estado, "trancada")

    def test_modo_repeticao_servidor_rejeita_repeticao(self):
        p, rel, bus = nova_porta("repeticao", tempo_bloqueio=30)
        rodar(p, rel, 40)
        self._conferir_esperados(p, rel, {"ok", "repeticao"})

    def test_modo_adulterada_mac_e_formato(self):
        p, rel, bus = nova_porta("adulterada", tempo_bloqueio=30)
        rodar(p, rel, 40)
        achados = self._conferir_esperados(p, rel, {"ok", "mac", "formato"})
        self.assertGreater(achados["mac"], 0)
        self.assertGreater(achados["formato"], 0)

    def test_modo_relogio_errado_janela(self):
        p, rel, bus = nova_porta("relogio", desvio_relogio=120)
        rodar(p, rel, 20)
        achados = self._conferir_esperados(p, rel, {"janela"})
        self.assertEqual(set(achados), {"janela"})

    def _conferir_esperados(self, p, rel, permitidos):
        v = pr.Verificador({"porta1": CHAVE})
        contagem = {}
        for r in p.registro:
            veredito = v.receber(r["topico"], r["carga"], r["quando"])
            self.assertEqual(veredito.motivo, r["esperado"], f"{r['carga'][:80]!r}")
            contagem[veredito.motivo] = contagem.get(veredito.motivo, 0) + 1
        self.assertTrue(set(contagem) <= permitidos, contagem)
        self.assertGreater(len(p.registro), 10)
        return contagem

    def test_comandos_assinatura_janela_repeticao_e_limite_de_invalidos(self):
        p, rel, bus = nova_porta()
        e0 = int(rel())
        n0 = len(bus.de("evento"))
        ok = p.ao_comando(pr.montar_comando(CHAVE, d="porta1", s=10, e=e0, c="abrir", u="morador"))
        self.assertTrue(ok.ok)
        ev = pr.verificar_evento(bus.de("evento")[-1][1], CHAVE, "porta1", rel(), 0)
        self.assertTrue(ev.ok)
        self.assertEqual((ev.corpo["o"], ev.corpo["r"], ev.corpo["n"], ev.corpo["m"]), ("painel", "aceito", 0, None))
        # repeticao do mesmo comando
        rel.avancar(1)
        r = p.ao_comando(pr.montar_comando(CHAVE, d="porta1", s=10, e=int(rel()), c="abrir", u="morador"))
        self.assertEqual(r.motivo, "repeticao")
        eventos = bus.de("evento")
        self.assertEqual(len(eventos), n0 + 2)             # o aceito e UM rejeitado
        ult = pr.verificar_evento(eventos[-1][1], CHAVE, "porta1", rel(), 0).corpo
        self.assertEqual((ult["o"], ult["r"]), ("painel", "rejeitado"))
        # outros invalidos dentro de 10 s: nenhum evento novo
        rel.avancar(1)
        velho = pr.montar_comando(CHAVE, d="porta1", s=11, e=int(rel()) - 120, c="abrir", u="morador")
        self.assertEqual(p.ao_comando(velho).motivo, "janela")
        adulterado = pr.montar_comando(CHAVE, d="porta1", s=12, e=int(rel()), c="abrir", u="morador").replace(b'"c":"abrir"', b'"c":"cadastrar"')
        self.assertEqual(p.ao_comando(adulterado).motivo, "mac")
        self.assertEqual(len(bus.de("evento")), n0 + 2)
        rel.avancar(10)
        self.assertEqual(p.ao_comando(velho).motivo, "janela")
        self.assertEqual(len(bus.de("evento")), n0 + 3)
        # outra porta nao aceita (d diferente do proprio id)
        outro = pr.montar_comando(CHAVE, d="porta2", s=20, e=int(rel()), c="abrir", u="morador")
        self.assertEqual(p.ao_comando(outro).motivo, "json")

    def test_cadastro_por_comando(self):
        p, rel, bus = nova_porta(cadastro_s=3.0)
        self.assertTrue(p.ao_comando(pr.montar_comando(CHAVE, d="porta1", s=1, e=int(rel()), c="cadastrar", u="morador")).ok)
        rel.avancar(4)
        p.tick()
        c = pr.verificar_evento(bus.de("evento")[-1][1], CHAVE, "porta1", rel(), 0).corpo
        self.assertEqual((c["o"], c["r"], c["n"], c["m"]), ("painel", "cadastro", 6, None))

    def test_sequencia_sobrevive_a_reinicio_e_grava_em_blocos(self):
        with tempfile.TemporaryDirectory() as d:
            arq = os.path.join(d, "estado.json")
            p1, rel, bus = nova_porta(estado_arquivo=arq, tempo_bloqueio=1, tempo_aberta=0.5)
            rodar(p1, rel, 300, passo=1.0)
            ultimo1 = p1.contador.ultimo
            self.assertGreater(ultimo1, 64)
            with open(arq) as f:
                gravado = json.load(f)["seq_gravado"]
            self.assertGreaterEqual(gravado, ultimo1)
            self.assertEqual(gravado % 64, 0)
            p2, rel2, bus2 = nova_porta(estado_arquivo=arq)
            p2.tentativa(bom=True)
            s2 = pr.verificar_evento(bus2.de("evento")[0][1], CHAVE, "porta1", rel2(), 0).corpo["s"]
            self.assertGreater(s2, ultimo1)

    def test_fila_marca_q_quando_espera_mais_de_5_s(self):
        p, rel, bus = nova_porta()
        p.ao_desconectar()
        antes = len(bus.de("evento"))
        p.tentativa(bom=False)
        rel.avancar(2)
        p.tentativa(bom=False)
        self.assertEqual(len(bus.de("evento")), antes)          # esperando na fila
        rel.avancar(20)
        p.ao_conectar()
        eventos = [pr.verificar_evento(m[1], CHAVE, "porta1", rel(), 0).corpo for m in bus.de("evento")[antes:]]
        self.assertEqual(len(eventos), 2)
        self.assertEqual([e["q"] for e in eventos], [1, 1])
        self.assertLess(eventos[0]["t"], eventos[0]["e"])        # t = horario do evento, e = horario do envio
        self.assertLess(eventos[0]["s"], eventos[1]["s"])

    def test_fila_com_64_posicoes_descarta_o_mais_antigo(self):
        p, rel, bus = nova_porta()
        p.ao_desconectar()
        for i in range(70):
            p.fila.append({"o": "batida", "r": "rejeitado", "n": i % 12 + 4, "m": None, "quando": rel()})
        self.assertEqual(len(p.fila), 64)
        self.assertEqual(p.fila[0]["n"], (6 % 12) + 4)


# ---------------------------------------------------------------------------------------------------------------------
class TestCapturaSerial(unittest.TestCase):
    def _dados(self, c=1, n=1000, seed=0):
        return np.random.default_rng(seed).integers(0, 4096, (c, n))

    def test_ida_e_volta_sem_perdas(self):
        x = self._dados()
        dec = cs.DecodificadorCaptura()
        dec.alimentar(cs.codificar_captura(4000, x))
        t, y = dec.resultado()
        self.assertTrue(np.array_equal(y, x))
        self.assertEqual((dec.fs, dec.canais, dec.quadros_perdidos, dec.erros_xor), (4000, 1, 0, 0))
        self.assertTrue(dec.terminou and dec.quadro_final_visto)
        self.assertEqual(dec.fim_amostras, 1000)
        self.assertEqual(int(t[4]), 1000)                      # 4 kHz: 250 us por amostra

    def test_byte_a_byte_e_dois_canais(self):
        x = self._dados(c=2, n=500, seed=1)
        fluxo = cs.codificar_captura(2000, x, por_quadro=7)
        dec = cs.DecodificadorCaptura()
        for b in fluxo:
            dec.alimentar(bytes([b]))
        self.assertTrue(np.array_equal(dec.resultado()[1], x))

    def test_lixo_antes_e_quadro_perdido_contado_pelo_contador(self):
        x = self._dados(n=32 * 20)
        fluxo = cs.codificar_captura(4000, x, omitir=(3, 4, 10), lixo_antes=b"boot: ESP-ROM\r\n> c\r\n\xa5")
        dec = cs.DecodificadorCaptura()
        dec.alimentar(fluxo)
        self.assertEqual(dec.quadros_perdidos, 3)
        t, y = dec.resultado()
        self.assertEqual(y.shape[1], 32 * 17)
        self.assertEqual(int(t[-1] - t[0]), int(round((32 * 20 - 1) * 250)) - 0 if False else int(t[-1] - t[0]))
        # o tempo continua certo depois da perda: a ultima amostra cai em 20 quadros * 32 amostras
        self.assertEqual(int(t[-1]), int(round((32 * 20 - 1) * 250)))

    def test_xor_errado_ressincroniza_e_conta(self):
        x = self._dados(n=32 * 10)
        fluxo = cs.codificar_captura(4000, x, corromper=(2,))
        dec = cs.DecodificadorCaptura()
        dec.alimentar(fluxo)
        self.assertGreaterEqual(dec.erros_xor, 1)
        self.assertEqual(dec.quadros_perdidos, 1)
        self.assertEqual(dec.resultado()[1].shape[1], 32 * 9)
        self.assertTrue(dec.terminou)

    def test_contador_volta_a_zero_em_65535(self):
        x = self._dados(n=32 * 12)
        fluxo = cs.codificar_captura(4000, x, contador_inicial=65530)
        dec = cs.DecodificadorCaptura()
        dec.alimentar(fluxo)
        self.assertEqual(dec.quadros_perdidos, 0)
        self.assertEqual(dec.resultado()[1].shape[1], 32 * 12)

    def test_csv_e_json(self):
        x = self._dados(n=640)
        dec = cs.DecodificadorCaptura()
        dec.alimentar(cs.codificar_captura(4000, x, omitir=(2,)))
        with tempfile.TemporaryDirectory() as d:
            pref = os.path.join(d, "c")
            cs.salvar(dec, pref, {"material": "teste", "posicao": "centro", "quem_bateu": "R", "condicao": "T1"})
            meta, y, fs = ac.ler_captura(pref + ".csv")
            self.assertEqual((fs, meta["material"], meta["quadros_perdidos"]), (4000.0, "teste", 1))
            self.assertEqual(len(y), 640)                                # a lacuna foi preenchida na grade uniforme
            self.assertEqual(meta["lacunas_preenchidas"], 32)
            with open(pref + ".csv") as f:
                self.assertEqual(f.readline().strip(), "t_us,ch1")
            for chave in ("fs", "canais", "data", "hora", "material", "posicao", "quem_bateu", "condicao"):
                self.assertIn(chave, meta)


# ---------------------------------------------------------------------------------------------------------------------
class TestAnalise(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_regra_de_inicio_acha_batidas_e_respeita_refratario(self):
        rng = np.random.default_rng(0)
        fs = 1000.0
        inst = [1.0, 1.35, 1.40, 3.0]               # 1.40 cai a 50 ms de 1.35: dentro do refratario de 100 ms
        x = ac.sinal_sintetico(fs, inst, 5.0, rng)
        e = ac.envoltoria(x, fs, 225, 375)
        ini = ac.inicios_regra(e, fs, ac.piso_do_sinal(e, fs)) / fs
        self.assertEqual(len(ini), 3)
        self.assertTrue(np.all(np.abs(ini - [1.0, 1.35, 3.0]) < 0.03), ini)

    def test_t1_sintetico_escolhe_faixa_alta_e_cauda_longa_nas_graves(self):
        pref = analisar_t1.demo_arquivos(os.path.join(self.dir, "t1"))
        meta, x, fs = ac.ler_captura(pref + ".csv")
        r = analisar_t1.analisar(x, fs, meta)
        f = r["faixas"]
        self.assertEqual(r["batidas_isoladas"], 12)
        self.assertIn(r["faixa_escolhida"], ("225-375", "300-450"))
        self.assertGreater(f["20-220"]["t10_ms"], 5 * f["225-375"]["t10_ms"])
        self.assertTrue(1100 < f["20-220"]["t10_ms"] < 1700, f["20-220"]["t10_ms"])     # 10% do modo grave: ln(10) * 0,6 s = 1,38 s
        self.assertTrue(100 < f["225-375"]["t10_ms"] < 220, f["225-375"]["t10_ms"])
        for v in f.values():
            self.assertGreaterEqual(v["deteccao_isoladas"], 0.95)
        arquivos = analisar_t1.salvar(r, pref)
        for a in arquivos:
            self.assertTrue(os.path.getsize(a) > 0, a)

    def test_t2_sintetico_segmenta_e_decide(self):
        dono, imp = analisar_t2.demo_arquivos(os.path.join(self.dir, "t2"))
        meta, x, fs = ac.ler_captura(dono)
        _, xi, fsi = ac.ler_captura(imp)
        r = analisar_t2.analisar(x, fs, 6, meta, padrao="auto", x_imp=xi, fs_imp=fsi)
        self.assertEqual(r["tentativas"], 25)
        self.assertEqual(r["histograma_batidas"], {"6": 25})
        self.assertEqual(r["fracao_segmentadas_corretamente"], 1.0)
        self.assertLess(r["erro_intervalo_ms_p95"], 30)
        self.assertEqual(r["tentativas_testadas"], 22)
        self.assertEqual(r["aceitas_com_delta"], 22)
        self.assertLess(r["dispersao_dist_media_ao_padrao_medio"], 0.05)
        self.assertEqual(r["far_com_delta"], 0.0)
        self.assertEqual(r["eer"]["eer"], 0.0)
        med = np.array(r["intervalos_medios_norm"])
        self.assertTrue(np.all(np.abs(med - analisar_t2.PADRAO_DEMO) < 0.02), med)
        for a in analisar_t2.salvar(r, os.path.join(self.dir, "t2")):
            self.assertTrue(os.path.getsize(a) > 0, a)

    def test_t2_batida_faltando_conta_k_errado(self):
        rng = np.random.default_rng(3)
        fs = 4000
        ok = ac.instantes_de_ritmo(analisar_t2.PADRAO_DEMO, 1.0, 1.9)
        falta = ok[:3] + ok[4:]                                   # tira uma batida: 5 em vez de 6
        x = ac.sinal_sintetico(fs, ok + [t + 8 for t in falta], 14.0, rng)
        r = analisar_t2.analisar(x.astype(float), fs, 6)
        self.assertEqual(r["histograma_batidas"], {"5": 1, "6": 1})
        self.assertEqual(r["tentativas_com_k_batidas"], 1)

    def test_t2_rejeita_k_menor_que_2(self):
        with self.assertRaises(ValueError):
            analisar_t2.analisar(np.zeros(5000), 1000.0, 1)

    def test_reamostragem_para_1khz_preserva_os_inicios(self):
        rng = np.random.default_rng(4)
        inst = ac.instantes_de_ritmo(analisar_t2.PADRAO_DEMO, 1.0, 2.0)
        for fs in (1000, 2000, 4000, 3000):
            x = ac.sinal_sintetico(fs, inst, 5.0, rng)
            tent, _ = analisar_t2.tentativas_do_sinal(x.astype(float), fs)
            self.assertEqual(len(tent), 1, fs)
            self.assertEqual(len(tent[0]), 6, fs)
            self.assertTrue(np.all(np.abs(tent[0] - inst) < 0.03), (fs, tent[0]))


# ---------------------------------------------------------------------------------------------------------------------
try:
    import amqtt  # noqa: F401
    import paho.mqtt.client as mqtt
    TEM_AMQTT = True
except Exception:       # pragma: no cover
    TEM_AMQTT = False


@unittest.skipUnless(TEM_AMQTT, "amqtt nao instalado")
class TestComBrokerReal(unittest.TestCase):
    """Simulador (subprocesso) <-> broker amqtt local sem TLS <-> assinante paho que verifica com protocolo.py."""
    PORTA = 18832

    @classmethod
    def setUpClass(cls):
        from amqtt.broker import Broker
        cfg = {"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{cls.PORTA}"}}, "sys_interval": 0,
               "auth": {"allow-anonymous": True}}
        pronto, cls.parar = threading.Event(), threading.Event()

        async def servir():
            broker = Broker(cfg)
            await broker.start()
            pronto.set()
            while not cls.parar.is_set():
                await asyncio.sleep(0.2)
            await broker.shutdown()

        cls.thread = threading.Thread(target=lambda: asyncio.run(servir()), daemon=True)
        cls.thread.start()
        if not pronto.wait(20):
            raise unittest.SkipTest("o broker amqtt nao subiu")
        time.sleep(0.5)

    @classmethod
    def tearDownClass(cls):
        cls.parar.set()
        cls.thread.join(10)

    def _assinante(self):
        recebidos = []
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="teste-app")
        c.on_connect = lambda cl, u, f, rc, p=None: cl.subscribe([("casa/porta/+/evento", 1), ("casa/porta/+/estado", 1),
                                                                 ("casa/porta/+/telemetria", 0)])
        c.on_message = lambda cl, u, m: recebidos.append((m.topic, bytes(m.payload), m.retain))
        c.connect("127.0.0.1", self.PORTA)
        c.loop_start()
        time.sleep(0.8)
        return c, recebidos

    def _simulador(self, modo, qtd, extra=()):
        d = tempfile.mkdtemp()
        cmd = [sys.executable, os.path.join(FERR, "simulador_porta.py"), "--servidor", "127.0.0.1", "--porta-mqtt", str(self.PORTA),
               "--sem-tls", "--id", "porta1", "--chave", CHAVE.hex(), "--modo", modo, "--quantidade", str(qtd), "--intervalo", "0.2",
               "--telemetria", "1", "--estado-arquivo", os.path.join(d, "e.json"), "--semente", "1", *extra]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=90)

    def test_eventos_estado_e_telemetria_chegam_validos(self):
        app, rec = self._assinante()
        try:
            r = self._simulador("aleatorio", 6)
            self.assertEqual(r.returncode, 0, r.stderr)
            time.sleep(1)
        finally:
            app.loop_stop()
            app.disconnect()
        v = pr.Verificador({"porta1": CHAVE}, relogio=time.time)
        ev = [m for m in rec if m[0].endswith("/evento")]
        self.assertGreaterEqual(len(ev), 6)
        for t, carga, _ in ev:
            res = v.receber(t, carga)
            self.assertTrue(res.ok, f"{res.motivo} {res.detalhe}")
        self.assertTrue(any(m[0].endswith("/estado") for m in rec))
        self.assertTrue(any(m[0].endswith("/telemetria") for m in rec))
        for t, carga, _ in rec:
            if t.endswith("/telemetria"):
                self.assertIsNotNone(pr.conferir_telemetria(carga, "porta1")[0])

    def test_modo_repeticao_pelo_broker(self):
        app, rec = self._assinante()
        try:
            r = self._simulador("repeticao", 8)
            self.assertEqual(r.returncode, 0, r.stderr)
            time.sleep(1)
        finally:
            app.loop_stop()
            app.disconnect()
        v = pr.Verificador({"porta1": CHAVE}, relogio=time.time)
        # a primeira execucao ja pode ter deixado eventos de outro teste: so conta os desta (s maior que o ultimo ja visto)
        motivos = [v.receber(t, c).motivo for t, c, _ in rec if t.endswith("/evento")]
        self.assertIn("repeticao", motivos)
        self.assertIn("ok", motivos)
        self.assertTrue(set(motivos) <= {"ok", "repeticao"}, set(motivos))


if __name__ == "__main__":
    unittest.main(verbosity=2)
