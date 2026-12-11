"""Simulador de uma porta que fala o protocolo de ../PROTOCOLO.md com um broker MQTT, para testar o servidor antes de o
firmware ter rede. Reaproveita protocolo.py (montagem, assinatura e verificacao das mensagens).

O que faz: conecta (TLS 8883 com a CA propria, usuario e senha; --sem-tls para um broker local simples), declara a Ultima
Vontade (estado `offline`, retida, QoS 1), publica o estado retido, assina `comando` (QoS 1) e verifica cada comando
(formato, mac, json, janela de 30 s, sequencia); publica eventos assinados com sequencia crescente em blocos de 64 (guardada em
arquivo, para sobreviver a reinicios) e telemetria a cada 60 s. A fila de eventos (64 posicoes) guarda o que nao pode sair.

Modos de falha, para ver o servidor rejeitar:
  aleatorio  eventos normais (padrao)
  repeticao  de tempos em tempos reenvia, byte a byte, a mensagem anterior          -> servidor deve rejeitar "repeticao"
  adulterada de tempos em tempos manda um evento com 1 byte do corpo trocado (mac)   -> "mac"; e outro com o mac cortado -> "formato"
  relogio    o relogio da porta esta errado em --desvio-relogio segundos             -> "janela"

Exemplo:
  py simulador_porta.py --servidor 192.168.0.10 --id porta1 --senha SENHA --chave <64 hex> --ca ..\\servidor\\certs\\ca.crt --quantidade 20
  py simulador_porta.py --servidor 127.0.0.1 --sem-tls --id porta1 --chave <64 hex> --modo repeticao --quantidade 12
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from collections import deque
from typing import Callable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocolo as pr  # noqa: E402

MODOS = ("aleatorio", "repeticao", "adulterada", "relogio")


class Porta:
    """Comportamento da porta, sem rede: recebe uma funcao `publicar(topico, carga, qos, retida)` e um relogio."""

    def __init__(self, id_porta: str, chave: bytes, publicar: Callable[[str, bytes, int, bool], None],
                 relogio: Callable[[], float] = time.time, modo: str = "aleatorio", k: int = 6, delta: float = pr.DELTA_PADRAO,
                 estado_arquivo: str | None = None, tempo_aberta: float = pr.TEMPO_ABERTA_S,
                 tempo_bloqueio: float = pr.TEMPO_BLOQUEIO_S, intervalo_telemetria: float = pr.INTERVALO_TELEMETRIA_S,
                 desvio_relogio: float = 120.0, cadastro_s: float = 3.0, a_cada: int = 3, semente: int | None = None) -> None:
        if not pr.id_valido(id_porta):
            raise ValueError("id de porta invalido")
        if modo not in MODOS:
            raise ValueError(f"modo desconhecido: {modo}")
        self.id, self.chave, self._pub, self.relogio = id_porta, chave, publicar, relogio
        self.modo, self.k, self.delta = modo, k, delta
        self.tempo_aberta, self.tempo_bloqueio = tempo_aberta, tempo_bloqueio
        self.intervalo_telemetria, self.cadastro_s, self.a_cada = intervalo_telemetria, cadastro_s, a_cada
        self.desvio = desvio_relogio if modo == "relogio" else 0.0
        self.rng = random.Random(semente)
        self.estado_arquivo = estado_arquivo
        gravado, self.ultimo_comando = self._ler_estado()
        self.contador = pr.ContadorEmBlocos(gravado, self._gravar_seq)
        self.estado = "trancada"
        self.conectada = False
        self.inicio = relogio()
        self.fila: deque = deque(maxlen=pr.FILA_MAXIMA)
        self.rejeicoes = 0
        self.fim_aberta: float | None = None
        self.fim_bloqueio: float | None = None
        self.fim_cadastro: float | None = None
        self._limite_cadastro = 0.0
        self.proxima_telemetria: float | None = None
        self.ultimo_invalido = -1e18
        self.n_eventos = 0
        self.ultima_mensagem: bytes | None = None
        self.registro: list[dict] = []      # tudo o que foi publicado em evento: topico, carga, motivo esperado do verificador, instante (relogio real)

    # -- memoria nao volatil
    def _ler_estado(self) -> tuple[int, int]:
        if self.estado_arquivo and os.path.exists(self.estado_arquivo):
            with open(self.estado_arquivo, encoding="utf-8") as f:
                d = json.load(f)
            return int(d.get("seq_gravado", 0)), int(d.get("ultimo_comando", 0))
        if self.estado_arquivo is None:
            return int(time.time()) % 4000000000, 0         # sem arquivo: parte do relogio, para nao repetir entre execucoes
        return 0, 0

    def _gravar_seq(self, valor: int) -> None:
        self._seq_gravado = valor
        self._salvar()

    def _salvar(self) -> None:
        if self.estado_arquivo:
            with open(self.estado_arquivo, "w", encoding="utf-8") as f:
                json.dump({"seq_gravado": self._seq_gravado, "ultimo_comando": self.ultimo_comando}, f)

    # -- relogio da porta (errado no modo relogio)
    def agora(self) -> float:
        return self.relogio() + self.desvio

    def _publicar(self, nome: str, carga: bytes, qos: int, retida: bool) -> None:
        self._pub(pr.topico(self.id, nome), carga, qos, retida)

    # -- estado
    def _mudar_estado(self, novo: str) -> None:
        self.estado = novo
        if self.conectada:
            self._publicar("estado", novo.encode(), 1, True)

    def ao_conectar(self) -> None:
        self.conectada = True
        self._publicar("estado", self.estado.encode(), 1, True)
        self.proxima_telemetria = self.relogio() + self.intervalo_telemetria
        self._esvaziar_fila()

    def ao_desconectar(self) -> None:
        self.conectada = False

    # -- eventos
    def _enfileirar(self, o: str, r: str, n: int, m: float | None) -> None:
        self.fila.append({"o": o, "r": r, "n": n, "m": m, "quando": self.agora()})
        self._esvaziar_fila()

    def _esvaziar_fila(self) -> None:
        while self.conectada and self.fila:
            ev = self.fila.popleft()
            self._emitir(ev)

    def _emitir(self, ev: dict) -> None:
        agora = self.agora()
        espera = max(0.0, agora - ev["quando"])
        s = self.contador.proximo()
        campos = dict(d=self.id, s=s, e=int(agora), t=int(ev["quando"]), o=ev["o"], r=ev["r"], n=ev["n"], m=ev["m"],
                      q=pr.marca_de_fila(espera))
        msg = pr.montar_evento(self.chave, **campos)
        esperado = "janela" if self.desvio else "ok"
        self.n_eventos += 1
        self._enviar_evento(msg, esperado)
        if self.modo == "repeticao" and self.n_eventos % self.a_cada == 0 and self.ultima_mensagem:
            self._enviar_evento(self.ultima_mensagem, "repeticao" if not self.desvio else "janela")
        if self.modo == "adulterada" and self.n_eventos % self.a_cada == 0:
            s2 = self.contador.proximo()
            base = pr.montar_corpo_evento(**{**campos, "s": s2})
            assinada = pr.assinar(self.chave, base)
            self._enviar_evento(assinada.replace(b'"v":1', b'"v":2', 1), "mac")      # corpo mudou, mac antigo
            s3 = self.contador.proximo()
            assinada = pr.assinar(self.chave, pr.montar_corpo_evento(**{**campos, "s": s3}))
            self._enviar_evento(assinada[:-6], "formato")                              # mac cortado
        self.ultima_mensagem = msg

    def _enviar_evento(self, msg: bytes, esperado: str) -> None:
        self.registro.append({"topico": pr.topico(self.id, "evento"), "carga": msg, "esperado": esperado, "quando": self.relogio()})
        self._publicar("evento", msg, 1, False)

    # -- o que o dono ou um intruso faz na porta
    def tentativa(self, bom: bool | None = None) -> str | None:
        """Uma tentativa de bater. bom=None sorteia (60% do dono). Devolve o resultado registrado, ou None se a porta esta aberta."""
        if self.estado == "aberta":
            return None
        if self.estado == "bloqueada":
            self._enfileirar("batida", "bloqueado", self.rng.randint(pr.K_MIN, pr.K_MAX), None)
            return "bloqueado"
        if bom is None:
            bom = self.rng.random() < 0.6
        if bom:
            m = round(self.rng.uniform(0.005, self.delta), 3)
            self._enfileirar("batida", "aceito", self.k, m)
            self.rejeicoes = 0
            self._abrir()
            return "aceito"
        if self.rng.random() < 0.5:
            n = self.rng.choice([x for x in range(pr.K_MIN, pr.K_MAX + 1) if x != self.k])
            m = None
        else:
            n, m = self.k, round(-self.rng.uniform(0.001, 0.3), 3)
        self._enfileirar("batida", "rejeitado", n, m)
        self.rejeicoes += 1
        if self.rejeicoes >= pr.REJEICOES_PARA_BLOQUEIO:
            self.fim_bloqueio = self.relogio() + self.tempo_bloqueio
            self._mudar_estado("bloqueada")
        return "rejeitado"

    def _abrir(self) -> None:
        self.fim_aberta = self.relogio() + self.tempo_aberta
        self._mudar_estado("aberta")

    # -- comandos
    def ao_comando(self, carga: bytes) -> pr.Veredito:
        agora = self.agora()
        v = pr.verificar_comando(carga, self.chave, self.id, agora, self.ultimo_comando)
        if not v.ok:
            if self.relogio() - self.ultimo_invalido >= pr.INTERVALO_COMANDO_INVALIDO_S:
                self.ultimo_invalido = self.relogio()
                self._enfileirar("painel", "rejeitado", 0, None)
            return v
        self.ultimo_comando = v.corpo["s"]
        self._salvar()
        if v.corpo["c"] == "abrir":
            self.rejeicoes = 0
            self.fim_bloqueio = None
            self._enfileirar("painel", "aceito", 0, None)
            self._abrir()
        else:
            self.fim_cadastro = self.relogio() + self.cadastro_s
            self._limite_cadastro = self.relogio() + pr.EXPIRA_CADASTRO_S
        return v

    # -- tempo
    def tick(self) -> None:
        agora = self.relogio()
        if self.fim_aberta is not None and agora >= self.fim_aberta:
            self.fim_aberta = None
            self._mudar_estado("bloqueada" if self.fim_bloqueio else "trancada")
        if self.fim_bloqueio is not None and agora >= self.fim_bloqueio and self.estado == "bloqueada":
            self.fim_bloqueio = None
            self.rejeicoes = 0
            self._mudar_estado("trancada")
        if self.fim_cadastro is not None and agora >= self.fim_cadastro:
            expirou = self.fim_cadastro > self._limite_cadastro
            self.fim_cadastro = None
            self._enfileirar("painel", "rejeitado" if expirou else "cadastro", 0 if expirou else self.k, None)
        if self.proxima_telemetria is not None and self.conectada and agora >= self.proxima_telemetria:
            self.proxima_telemetria = agora + self.intervalo_telemetria
            self.publicar_telemetria()
        if self.conectada:
            self._esvaziar_fila()

    def publicar_telemetria(self) -> None:
        agora = int(self.agora())
        carga = pr.montar_telemetria(d=self.id, t=agora, up=int(self.relogio() - self.inicio), pico=self.rng.randint(300, 2500),
                                     fundo=round(self.rng.uniform(5, 30), 1), rssi=self.rng.randint(-80, -45),
                                     heap=self.rng.randint(150000, 200000), fila=len(self.fila), perdidas=0)
        self._publicar("telemetria", carga, 0, False)


# ---------------------------------------------------------------------------------------------------------------------
# Ligacao com o broker (paho-mqtt 2.x)
# ---------------------------------------------------------------------------------------------------------------------
def conectar(args, porta_ref: list):
    import paho.mqtt.client as mqtt
    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=args.id, protocol=mqtt.MQTTv311, clean_session=True)
    usuario = args.usuario or args.id
    if args.senha or not args.sem_tls:
        cliente.username_pw_set(usuario, args.senha or os.environ.get("FECHADURA_SENHA", ""))
    if not args.sem_tls:
        import ssl
        cliente.tls_set(ca_certs=args.ca, tls_version=ssl.PROTOCOL_TLS_CLIENT)
        if args.sem_verificar_nome:
            cliente.tls_insecure_set(True)
    cliente.will_set(pr.topico(args.id, "estado"), b"offline", qos=1, retain=True)
    cliente.reconnect_delay_set(pr.RECONEXAO_MIN_S, pr.RECONEXAO_MAX_S)

    def ao_conectar(c, userdata, flags, rc, props=None):
        if getattr(rc, "is_failure", False) or (isinstance(rc, int) and rc != 0):
            print(f"falha ao conectar: {rc}", file=sys.stderr)
            return
        c.subscribe(pr.topico(args.id, "comando"), qos=1)
        porta_ref[0].ao_conectar()
        print("conectado")

    def ao_desconectar(c, userdata, flags, rc, props=None):
        porta_ref[0].ao_desconectar()
        print("desconectado")

    def ao_mensagem(c, userdata, msg):
        v = porta_ref[0].ao_comando(bytes(msg.payload))
        print(f"comando: {'aceito' if v.ok else 'rejeitado (' + v.motivo + ')'}")

    cliente.on_connect, cliente.on_disconnect, cliente.on_message = ao_conectar, ao_desconectar, ao_mensagem
    porta = args.porta_mqtt or (1883 if args.sem_tls else 8883)
    cliente.connect(args.servidor, porta, keepalive=pr.KEEPALIVE_S)
    cliente.loop_start()
    return cliente


def main() -> None:
    p = argparse.ArgumentParser(description="Simulador de porta (protocolo de PROTOCOLO.md).")
    p.add_argument("--servidor", required=True)
    p.add_argument("--porta-mqtt", type=int)
    p.add_argument("--id", default="porta1")
    p.add_argument("--usuario")
    p.add_argument("--senha", help="ou variavel de ambiente FECHADURA_SENHA")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--chave", help="64 caracteres hexadecimais")
    g.add_argument("--chaves", help="arquivo chaves.json ({\"porta1\": \"<64 hex>\"})")
    p.add_argument("--ca", help="ca.crt (obrigatorio com TLS)")
    p.add_argument("--sem-tls", action="store_true", help="broker local simples (porta 1883), so para teste")
    p.add_argument("--sem-verificar-nome", action="store_true", help="aceita o certificado mesmo se o nome nao constar (so teste)")
    p.add_argument("--modo", choices=MODOS, default="aleatorio")
    p.add_argument("--quantidade", type=int, default=0, help="numero de tentativas a simular (0 = ate Ctrl+C)")
    p.add_argument("--intervalo", type=float, default=3.0, help="segundos medios entre tentativas")
    p.add_argument("--desvio-relogio", type=float, default=120.0)
    p.add_argument("--telemetria", type=float, default=pr.INTERVALO_TELEMETRIA_S)
    p.add_argument("--estado-arquivo", help="guarda a sequencia (padrao: estado_simulador_<id>.json)")
    p.add_argument("--k", type=int, default=6)
    p.add_argument("--semente", type=int)
    a = p.parse_args()
    if not a.sem_tls and not a.ca:
        p.error("com TLS informe --ca (ou use --sem-tls)")
    chave = pr.chave_de_hex(a.chave) if a.chave else pr.chave_de_hex(json.load(open(a.chaves, encoding="utf-8"))[a.id])
    cliente_ref: list = [None]

    def publicar(topico, carga, qos, retida):
        cliente_ref[0].publish(topico, carga, qos=qos, retain=retida)

    porta = Porta(a.id, chave, publicar, modo=a.modo, k=a.k, estado_arquivo=a.estado_arquivo or f"estado_simulador_{a.id}.json",
                  intervalo_telemetria=a.telemetria, desvio_relogio=a.desvio_relogio, semente=a.semente)
    cliente_ref[0] = cliente = conectar(a, [porta])      # a porta existe antes da conexao: o callback de conexao ja a usa
    feitas = 0
    proxima = time.time() + 2
    try:
        while a.quantidade == 0 or feitas < a.quantidade:
            time.sleep(0.2)
            porta.tick()
            if time.time() >= proxima and porta.conectada:
                r = porta.tentativa()
                if r:
                    feitas += 1
                    print(f"tentativa {feitas}: {r}")
                proxima = time.time() + a.intervalo * porta.rng.uniform(0.5, 1.5)
        time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        esperados = {}
        for r in porta.registro:
            esperados[r["esperado"]] = esperados.get(r["esperado"], 0) + 1
        print("eventos publicados por motivo esperado no servidor:", esperados)
        cliente.loop_stop()
        cliente.disconnect()


if __name__ == "__main__":
    main()
