"""Referência em Python do contrato do protótipo (../PROTOCOLO.md).

Só funções puras e a biblioteca padrão: nada aqui abre rede, arquivo ou porta serial. O simulador da porta, os testes e
o teste cruzado com o Node usam este módulo como a leitura "ao pé da letra" do contrato:

  Seção 2    identificadores (id da porta, usuário do painel)
  Seção 3    tópicos
  Seção 4    mensagem assinada: <corpo>|<mac>, HMAC-SHA256 em hexadecimal minúsculo, até 512 bytes
  Seção 4.1  corpo de evento e as cinco regras do verificador, na ordem: formato, mac, json, janela, repeticao
  Seção 4.2  corpo de comando e as regras da porta, na mesma ordem
  Seção 5.2  telemetria
  Seção 6.2  decisão pelo ritmo (intervalos divididos pela duração total, distância euclidiana, margem)
  Seção 6.4  contador de sequência reservado em blocos de 64

Escolhas feitas onde o contrato não é explícito (todas relatadas no LEIAME.md desta pasta):
  - "inteiro" é um número JSON de valor inteiro: 1.0 e 1e0 contam como 1, como em JavaScript (Number.isInteger);
    true e false nunca contam como número;
  - o corpo tem só os campos definidos: campo a mais é rejeitado com o motivo "json";
  - o mac recebido é comparado, em tempo constante, com o hexadecimal MINÚSCULO calculado: um mac em maiúsculas passa
    na etapa "formato" (são 64 caracteres hexadecimais) e é rejeitado na etapa "mac";
  - porta sem chave conhecida é rejeitada com o motivo "mac" (não há como validar o HMAC);
  - relógio não sincronizado, ao verificar um comando, é rejeitado com o motivo "janela".
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
from collections import Counter
from typing import Any, Callable, NamedTuple, Sequence

# ---------------------------------------------------------------------------------------------------------------------
# Constantes do contrato
# ---------------------------------------------------------------------------------------------------------------------
VERSAO = 1                         # campo "v"
TAMANHO_MAXIMO = 512               # bytes da mensagem inteira (corpo + "|" + mac)
TAMANHO_MAC = 64                   # caracteres hexadecimais
TAMANHO_CHAVE = 32                 # bytes
JANELA_S = 30                      # |agora - e| <= 30 s
SEQ_MIN, SEQ_MAX = 1, 4294967295   # faixa de "s" no evento
BATIDAS_MAX = 16                   # faixa de "n": 0 a 16
BLOCO_SEQ = 64                     # reserva do contador de sequência (Seção 6.4)

ORIGENS = ("batida", "painel", "serial")
RESULTADOS = ("aceito", "rejeitado", "bloqueado", "cadastro")
TIPOS_COMANDO = ("abrir", "cadastrar")
ESTADOS = ("trancada", "aberta", "bloqueada", "offline")
MOTIVOS = ("formato", "mac", "json", "janela", "repeticao")   # nesta ordem

CAMPOS_EVENTO = ("v", "d", "s", "e", "t", "o", "r", "n", "m", "q")
CAMPOS_COMANDO = ("v", "d", "s", "e", "c", "u")
CAMPOS_TELEMETRIA = ("v", "d", "t", "up", "pico", "fundo", "rssi", "heap", "fila", "perdidas")

PREFIXO_TOPICO = "casa/porta/"
NOMES_TOPICO = ("evento", "estado", "telemetria", "comando")
QOS = {"evento": 1, "estado": 1, "telemetria": 0, "comando": 1}
RETIDA = {"evento": False, "estado": True, "telemetria": False, "comando": False}
KEEPALIVE_S = 30

# Comportamento da porta (Seção 6)
K_MIN, K_MAX = 4, 16               # batidas do padrão
DELTA_PADRAO = 0.12                # tolerância
TEMPO_ABERTA_S = 5.0
REJEICOES_PARA_BLOQUEIO = 5
TEMPO_BLOQUEIO_S = 300.0
FIM_TENTATIVA_S = 1.5
EXPIRA_CADASTRO_S = 60.0
EXECUCOES_CADASTRO = 3
FILA_MAXIMA = 64
ESPERA_FILA_S = 5.0                # acima disso o evento sai com q = 1
INTERVALO_TELEMETRIA_S = 60.0
INTERVALO_COMANDO_INVALIDO_S = 10.0
RECONEXAO_MIN_S, RECONEXAO_MAX_S = 1.0, 60.0

_RE_ID_PORTA = re.compile(r"[a-z0-9_-]{1,24}")
_RE_USUARIO_PAINEL = re.compile(r"[a-z0-9_.-]{1,24}")
_RE_CHAVE_HEX = re.compile(r"[0-9a-fA-F]{64}")
_HEX = frozenset(b"0123456789abcdefABCDEF")


# ---------------------------------------------------------------------------------------------------------------------
# Identificadores e tópicos (Seções 2 e 3)
# ---------------------------------------------------------------------------------------------------------------------
def id_valido(texto: Any) -> bool:
    """Id da porta: [a-z0-9_-]{1,24}."""
    return isinstance(texto, str) and _RE_ID_PORTA.fullmatch(texto) is not None


def usuario_painel_valido(texto: Any) -> bool:
    """Usuário do painel: [a-z0-9_.-]{1,24}."""
    return isinstance(texto, str) and _RE_USUARIO_PAINEL.fullmatch(texto) is not None


def topico(id_porta: str, nome: str) -> str:
    """casa/porta/{id}/{nome}, com nome em evento, estado, telemetria ou comando."""
    if not id_valido(id_porta):
        raise ValueError(f"id de porta invalido: {id_porta!r}")
    if nome not in NOMES_TOPICO:
        raise ValueError(f"nome de topico invalido: {nome!r}")
    return f"{PREFIXO_TOPICO}{id_porta}/{nome}"


def separar_topico(texto: str) -> tuple[str, str] | None:
    """Devolve (id, nome) de um tópico casa/porta/{id}/{nome}; None se não for desse formato.

    O id NÃO é conferido contra a expressão da Seção 2: quem recebe decide o que fazer com um id estranho
    (o verificador o rejeita com o motivo "mac", porque não há chave para ele).
    """
    if not isinstance(texto, str) or not texto.startswith(PREFIXO_TOPICO):
        return None
    partes = texto[len(PREFIXO_TOPICO):].split("/")
    if len(partes) != 2 or partes[0] == "" or partes[1] not in NOMES_TOPICO:
        return None
    return partes[0], partes[1]


# ---------------------------------------------------------------------------------------------------------------------
# Assinatura (Seção 4)
# ---------------------------------------------------------------------------------------------------------------------
def chave_de_hex(texto: str) -> bytes:
    """Converte a representação da chave (64 caracteres hexadecimais) nos 32 bytes."""
    if not isinstance(texto, str) or _RE_CHAVE_HEX.fullmatch(texto.strip()) is None:
        raise ValueError("a chave tem de ter exatamente 64 caracteres hexadecimais")
    return bytes.fromhex(texto.strip())


def calcular_mac(chave: bytes, corpo: bytes) -> str:
    """HMAC-SHA256 dos bytes do corpo, em hexadecimal minúsculo (64 caracteres)."""
    return hmac.new(bytes(chave), bytes(corpo), hashlib.sha256).hexdigest()


def assinar(chave: bytes, corpo: bytes) -> bytes:
    """Devolve <corpo>|<mac>. Recusa montar uma mensagem maior que 512 bytes."""
    mensagem = bytes(corpo) + b"|" + calcular_mac(chave, corpo).encode("ascii")
    if len(mensagem) > TAMANHO_MAXIMO:
        raise ValueError(f"mensagem com {len(mensagem)} bytes: o maximo e {TAMANHO_MAXIMO}")
    return mensagem


def separar(mensagem: bytes) -> tuple[bytes, bytes] | None:
    """Separa no ÚLTIMO "|": (corpo, mac). None se não houver "|"."""
    i = bytes(mensagem).rfind(b"|")
    if i < 0:
        return None
    return bytes(mensagem[:i]), bytes(mensagem[i + 1:])


# ---------------------------------------------------------------------------------------------------------------------
# Montagem dos corpos (Seções 4.1, 4.2 e 5.2)
# ---------------------------------------------------------------------------------------------------------------------
def _eh_inteiro(valor: Any) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _eh_numero(valor: Any) -> bool:
    """Número finito (bool não conta). Um inteiro que não cabe em um double conta como infinito, como no JavaScript."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return False
    try:
        return math.isfinite(float(valor))
    except OverflowError:
        return False


def _texto_json(valor: str) -> str:
    return json.dumps(valor, ensure_ascii=False)


def _margem_json(m: float | None) -> str:
    """Margem com 3 casas; null quando não se aplica. -0.000 vira 0.000."""
    if m is None:
        return "null"
    texto = f"{float(m):.3f}"
    return "0.000" if texto == "-0.000" else texto


def _compacto(pares: Sequence[tuple[str, str]]) -> bytes:
    """Objeto JSON compacto, em uma linha, UTF-8, na ordem dada. Os valores já chegam serializados."""
    return ("{" + ",".join(f'"{k}":{v}' for k, v in pares) + "}").encode("utf-8")


def montar_corpo_evento(*, d: str, s: int, e: int, t: int, o: str, r: str, n: int, m: float | None, q: int,
                        conferir: bool = True) -> bytes:
    """Corpo de evento da Seção 4.1, na ordem do exemplo do contrato.

    Com conferir=True (padrão), recusa valores fora do contrato e as combinações que as regras da porta proíbem
    (m tem de ser null quando a origem é painel, quando o resultado é bloqueado e no cadastro). conferir=False serve
    para montar mensagens erradas de propósito (testes e ataques).
    """
    if conferir:
        if not id_valido(d):
            raise ValueError(f"d invalido: {d!r}")
        if not _eh_inteiro(s) or not SEQ_MIN <= s <= SEQ_MAX:
            raise ValueError(f"s fora da faixa {SEQ_MIN} a {SEQ_MAX}: {s!r}")
        if not _eh_inteiro(e) or not _eh_inteiro(t):
            raise ValueError("e e t tem de ser inteiros (segundos Unix)")
        if o not in ORIGENS:
            raise ValueError(f"o invalido: {o!r}")
        if r not in RESULTADOS:
            raise ValueError(f"r invalido: {r!r}")
        if not _eh_inteiro(n) or not 0 <= n <= BATIDAS_MAX:
            raise ValueError(f"n fora da faixa 0 a {BATIDAS_MAX}: {n!r}")
        if m is not None and not _eh_numero(m):
            raise ValueError(f"m tem de ser numero ou None: {m!r}")
        if not _eh_inteiro(q) or q not in (0, 1):
            raise ValueError(f"q tem de ser 0 ou 1: {q!r}")
        if m is not None and (o == "painel" or r in ("bloqueado", "cadastro")):
            raise ValueError("m tem de ser None quando a origem e painel, no bloqueio e no cadastro")
        if o == "painel" and r != "cadastro" and n != 0:
            raise ValueError("n tem de ser 0 quando a origem e painel (exceto no evento de cadastro)")
    return _compacto([("v", str(VERSAO)), ("d", _texto_json(d)), ("s", str(s)), ("e", str(e)), ("t", str(t)),
                      ("o", _texto_json(o)), ("r", _texto_json(r)), ("n", str(n)), ("m", _margem_json(m)), ("q", str(q))])


def montar_corpo_comando(*, d: str, s: int, e: int, c: str, u: str, conferir: bool = True) -> bytes:
    """Corpo de comando da Seção 4.2, na ordem do exemplo do contrato."""
    if conferir:
        if not id_valido(d):
            raise ValueError(f"d invalido: {d!r}")
        if not _eh_inteiro(s) or s < 1:
            raise ValueError(f"s tem de ser um inteiro positivo: {s!r}")
        if not _eh_inteiro(e):
            raise ValueError("e tem de ser inteiro (segundos Unix)")
        if c not in TIPOS_COMANDO:
            raise ValueError(f"c invalido: {c!r}")
        if not usuario_painel_valido(u):
            raise ValueError(f"u invalido: {u!r}")
    return _compacto([("v", str(VERSAO)), ("d", _texto_json(d)), ("s", str(s)), ("e", str(e)),
                      ("c", _texto_json(c)), ("u", _texto_json(u))])


def montar_evento(chave: bytes, **campos: Any) -> bytes:
    """Evento pronto para publicar: corpo assinado."""
    return assinar(chave, montar_corpo_evento(**campos))


def montar_comando(chave: bytes, **campos: Any) -> bytes:
    """Comando pronto para publicar: corpo assinado."""
    return assinar(chave, montar_corpo_comando(**campos))


def montar_telemetria(*, d: str, t: int, up: int, pico: int, fundo: float, rssi: int, heap: int, fila: int,
                      perdidas: int) -> bytes:
    """Telemetria da Seção 5.2 (sem assinatura). "fundo" sai com 1 casa decimal."""
    if not id_valido(d):
        raise ValueError(f"d invalido: {d!r}")
    for nome, valor in (("t", t), ("up", up), ("pico", pico), ("rssi", rssi), ("heap", heap), ("fila", fila),
                        ("perdidas", perdidas)):
        if not _eh_inteiro(valor):
            raise ValueError(f"{nome} tem de ser inteiro: {valor!r}")
    if not _eh_numero(fundo):
        raise ValueError(f"fundo tem de ser numero: {fundo!r}")
    return _compacto([("v", str(VERSAO)), ("d", _texto_json(d)), ("t", str(t)), ("up", str(up)), ("pico", str(pico)),
                      ("fundo", f"{float(fundo):.1f}"), ("rssi", str(rssi)), ("heap", str(heap)), ("fila", str(fila)),
                      ("perdidas", str(perdidas))])


# ---------------------------------------------------------------------------------------------------------------------
# Verificação (Seções 4.1 e 4.2)
# ---------------------------------------------------------------------------------------------------------------------
class Veredito(NamedTuple):
    """Resultado de uma verificação. motivo é "ok" ou o nome da primeira regra que falhou."""
    ok: bool
    motivo: str
    corpo: dict | None      # campos conferidos (só quando a etapa "json" passou)
    detalhe: str            # texto de diagnóstico; não faz parte do contrato


def _constante_proibida(nome: str) -> Any:
    raise ValueError(f"constante fora do JSON: {nome}")


def _valor_inteiro(valor: Any) -> int | None:
    """Número JSON de valor inteiro (1, 1.0, 1e0). bool não é número; o que não cabe em um double também não."""
    if not _eh_numero(valor):
        return None
    if isinstance(valor, int):
        return valor
    return int(valor) if valor.is_integer() else None


def _etapas_formato_e_mac(mensagem: Any, chave: bytes | None) -> tuple[Veredito | None, bytes]:
    """Regras 1 (formato) e 2 (mac). Devolve (veredito de rejeição ou None, bytes do corpo)."""
    if not isinstance(mensagem, (bytes, bytearray, memoryview)):
        raise TypeError("a mensagem tem de ser bytes: o HMAC e calculado sobre os bytes recebidos")
    mensagem = bytes(mensagem)
    if len(mensagem) > TAMANHO_MAXIMO:
        return Veredito(False, "formato", None, f"{len(mensagem)} bytes: acima de {TAMANHO_MAXIMO}"), b""
    partes = separar(mensagem)
    if partes is None:
        return Veredito(False, "formato", None, 'sem o separador "|"'), b""
    corpo, mac = partes
    if len(mac) != TAMANHO_MAC or any(b not in _HEX for b in mac):
        return Veredito(False, "formato", None, f"mac sem {TAMANHO_MAC} caracteres hexadecimais"), b""
    if chave is None:
        return Veredito(False, "mac", None, "nao ha chave para esta porta"), corpo
    esperado = calcular_mac(chave, corpo).encode("ascii")
    if not hmac.compare_digest(esperado, mac):
        return Veredito(False, "mac", None, "HMAC diferente do calculado"), corpo
    return None, corpo


def _ler_objeto(corpo: bytes) -> tuple[dict | None, str]:
    """Só depois do HMAC: bytes -> objeto JSON. Devolve (objeto ou None, detalhe)."""
    try:
        texto = corpo.decode("utf-8")
    except UnicodeDecodeError:
        return None, "corpo nao e UTF-8"
    try:
        objeto = json.loads(texto, parse_constant=_constante_proibida)
    except (ValueError, RecursionError) as erro:
        return None, f"corpo nao e JSON: {erro}"
    if not isinstance(objeto, dict):
        return None, "o corpo nao e um objeto JSON"
    return objeto, ""


def _conferir_campos(objeto: dict, campos: Sequence[str]) -> str:
    faltando = [c for c in campos if c not in objeto]
    if faltando:
        return "falta o campo " + ", ".join(faltando)
    sobrando = sorted(c for c in objeto if c not in campos)
    if sobrando:
        return "campo desconhecido: " + ", ".join(sobrando)
    return ""


def _conferir_evento(objeto: dict, id_topico: str) -> tuple[dict | None, str]:
    problema = _conferir_campos(objeto, CAMPOS_EVENTO)
    if problema:
        return None, problema
    v, s, e, t = (_valor_inteiro(objeto[c]) for c in ("v", "s", "e", "t"))
    n, q = _valor_inteiro(objeto["n"]), _valor_inteiro(objeto["q"])
    d, o, r, m = objeto["d"], objeto["o"], objeto["r"], objeto["m"]
    if v != VERSAO:
        return None, "v diferente de 1"
    if not isinstance(d, str) or d != id_topico:
        return None, "d diferente do id do topico"
    if s is None or not SEQ_MIN <= s <= SEQ_MAX:
        return None, f"s fora da faixa {SEQ_MIN} a {SEQ_MAX}"
    if e is None:
        return None, "e nao e inteiro"
    if t is None:
        return None, "t nao e inteiro"
    if not isinstance(o, str) or o not in ORIGENS:
        return None, "o fora da lista"
    if not isinstance(r, str) or r not in RESULTADOS:
        return None, "r fora da lista"
    if n is None or not 0 <= n <= BATIDAS_MAX:
        return None, f"n fora da faixa 0 a {BATIDAS_MAX}"
    if m is not None and not _eh_numero(m):
        return None, "m nao e numero nem null"
    if q not in (0, 1):
        return None, "q diferente de 0 e de 1"
    return {"v": v, "d": d, "s": s, "e": e, "t": t, "o": o, "r": r, "n": n, "m": m, "q": q}, ""


def _conferir_comando(objeto: dict, id_porta: str) -> tuple[dict | None, str]:
    problema = _conferir_campos(objeto, CAMPOS_COMANDO)
    if problema:
        return None, problema
    v, s, e = (_valor_inteiro(objeto[c]) for c in ("v", "s", "e"))
    d, c, u = objeto["d"], objeto["c"], objeto["u"]
    if v != VERSAO:
        return None, "v diferente de 1"
    if not isinstance(d, str) or d != id_porta:
        return None, "d diferente do id da porta"
    if s is None:
        return None, "s nao e inteiro"
    if e is None:
        return None, "e nao e inteiro"
    if not isinstance(c, str) or c not in TIPOS_COMANDO:
        return None, "c fora da lista"
    if not isinstance(u, str):
        return None, "u nao e texto"
    return {"v": v, "d": d, "s": s, "e": e, "c": c, "u": u}, ""


def verificar_evento(mensagem: bytes, chave: bytes | None, id_topico: str, agora: float, ultimo_seq: int) -> Veredito:
    """Regras do verificador de eventos (aplicação), na ordem do contrato. A primeira que falhar decide o motivo.

    mensagem    bytes recebidos no tópico casa/porta/{id}/evento
    chave       chave da porta do TÓPICO (None se a porta não tem chave conhecida)
    id_topico   o {id} do tópico (não o campo d)
    agora       relógio do verificador, em segundos Unix
    ultimo_seq  último "s" aceito dessa porta (0 se ainda não houve)

    Quem chama guarda corpo["s"] como novo ultimo_seq quando o veredito é ok.
    """
    rejeicao, corpo = _etapas_formato_e_mac(mensagem, chave)
    if rejeicao is not None:
        return rejeicao
    objeto, detalhe = _ler_objeto(corpo)
    if objeto is None:
        return Veredito(False, "json", None, detalhe)
    campos, detalhe = _conferir_evento(objeto, id_topico)
    if campos is None:
        return Veredito(False, "json", None, detalhe)
    if abs(agora - campos["e"]) > JANELA_S:
        return Veredito(False, "janela", campos, f"e a {agora - campos['e']:.0f} s do relogio do verificador")
    if campos["s"] <= ultimo_seq:
        return Veredito(False, "repeticao", campos, f"s = {campos['s']} nao e maior que o ultimo aceito ({ultimo_seq})")
    return Veredito(True, "ok", campos, "")


def verificar_comando(mensagem: bytes, chave: bytes | None, id_porta: str, agora: float | None,
                      ultimo_seq: int) -> Veredito:
    """Regras da porta para um comando, na ordem do contrato: formato; mac; JSON e d igual ao próprio id; relógio
    sincronizado e janela de 30 s; s maior que o último s de comando aceito.

    agora = None representa o relógio ainda não sincronizado (rejeita com o motivo "janela").
    """
    rejeicao, corpo = _etapas_formato_e_mac(mensagem, chave)
    if rejeicao is not None:
        return rejeicao
    objeto, detalhe = _ler_objeto(corpo)
    if objeto is None:
        return Veredito(False, "json", None, detalhe)
    campos, detalhe = _conferir_comando(objeto, id_porta)
    if campos is None:
        return Veredito(False, "json", None, detalhe)
    if agora is None:
        return Veredito(False, "janela", campos, "relogio nao sincronizado")
    if abs(agora - campos["e"]) > JANELA_S:
        return Veredito(False, "janela", campos, f"e a {agora - campos['e']:.0f} s do relogio da porta")
    if campos["s"] <= ultimo_seq:
        return Veredito(False, "repeticao", campos, f"s = {campos['s']} nao e maior que o ultimo aceito ({ultimo_seq})")
    return Veredito(True, "ok", campos, "")


def conferir_telemetria(carga: bytes, id_topico: str) -> tuple[dict | None, str]:
    """Confere uma telemetria da Seção 5.2: objeto JSON com os dez campos numéricos e d igual ao id do tópico.

    O contrato não define regras de rejeição para a telemetria; esta função serve aos testes desta pasta.
    """
    objeto, detalhe = _ler_objeto(bytes(carga))
    if objeto is None:
        return None, detalhe
    problema = _conferir_campos(objeto, CAMPOS_TELEMETRIA)
    if problema:
        return None, problema
    if _valor_inteiro(objeto["v"]) != VERSAO:
        return None, "v diferente de 1"
    if objeto["d"] != id_topico:
        return None, "d diferente do id do topico"
    for nome in ("t", "up", "pico", "rssi", "heap", "fila", "perdidas"):
        if _valor_inteiro(objeto[nome]) is None:
            return None, f"{nome} nao e inteiro"
    if not _eh_numero(objeto["fundo"]):
        return None, "fundo nao e numero"
    return objeto, ""


class Verificador:
    """Verificador de eventos com memória, como a aplicação: uma chave e um último "s" aceito por porta.

    Não grava nada: serve aos testes e ao assinante de conferência. receber() aceita o tópico completo e tira dele
    o id da porta, como manda a regra 2 (a chave é a da porta do TÓPICO).
    """

    def __init__(self, chaves: dict[str, bytes], relogio: Callable[[], float] | None = None) -> None:
        self.chaves = dict(chaves)
        self.ultimo_seq: dict[str, int] = {porta: 0 for porta in self.chaves}
        self.contagem: Counter[str] = Counter()
        self._relogio = relogio

    def receber(self, nome_topico: str, mensagem: bytes, agora: float | None = None) -> Veredito:
        partes = separar_topico(nome_topico)
        id_topico = partes[0] if partes is not None and partes[1] == "evento" else ""
        if agora is None:
            if self._relogio is None:
                raise ValueError("informe agora ou um relogio")
            agora = self._relogio()
        veredito = verificar_evento(mensagem, self.chaves.get(id_topico), id_topico, agora,
                                    self.ultimo_seq.get(id_topico, 0))
        if veredito.ok:
            self.ultimo_seq[id_topico] = veredito.corpo["s"]
        self.contagem[veredito.motivo] += 1
        return veredito


# ---------------------------------------------------------------------------------------------------------------------
# Decisão pelo ritmo (Seção 6.2) e cadastro (Seção 6.3)
# ---------------------------------------------------------------------------------------------------------------------
def intervalos_normalizados(instantes: Sequence[float]) -> list[float]:
    """Os K - 1 intervalos entre os K inícios, divididos pela duração total (somam 1)."""
    if len(instantes) < 2:
        raise ValueError("sao precisos pelo menos dois inicios")
    intervalos = [float(b) - float(a) for a, b in zip(instantes[:-1], instantes[1:])]
    if any(i <= 0 for i in intervalos):
        raise ValueError("os inicios tem de ser estritamente crescentes")
    total = float(instantes[-1]) - float(instantes[0])
    return [i / total for i in intervalos]


def distancia(a: Sequence[float], b: Sequence[float]) -> float:
    """Distância euclidiana entre dois vetores de intervalos do mesmo tamanho."""
    if len(a) != len(b):
        raise ValueError("vetores de tamanhos diferentes")
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def decidir(instantes: Sequence[float], padrao: Sequence[float], delta: float = DELTA_PADRAO) -> tuple[bool, float | None]:
    """Decisão de uma tentativa: (aceita, margem). Margem = delta - distância; None se o número de inícios difere de K."""
    if len(instantes) != len(padrao) + 1:
        return False, None
    d = distancia(intervalos_normalizados(instantes), padrao)
    return d <= delta, delta - d


def padrao_do_cadastro(execucoes: Sequence[Sequence[float]]) -> list[float]:
    """Padrão = média dos vetores de intervalos das execuções do cadastro (três, com o mesmo K de 4 a 16)."""
    if len(execucoes) != EXECUCOES_CADASTRO:
        raise ValueError(f"o cadastro pede {EXECUCOES_CADASTRO} execucoes")
    k = len(execucoes[0])
    if not K_MIN <= k <= K_MAX or any(len(x) != k for x in execucoes):
        raise ValueError(f"as execucoes precisam ter o mesmo numero de batidas, de {K_MIN} a {K_MAX}")
    vetores = [intervalos_normalizados(x) for x in execucoes]
    return [sum(v[i] for v in vetores) / len(vetores) for i in range(k - 1)]


# ---------------------------------------------------------------------------------------------------------------------
# Sequência dos eventos (Seção 6.4) e fila (Seções 4.1 e 6.5)
# ---------------------------------------------------------------------------------------------------------------------
class ContadorEmBlocos:
    """Contador de sequência reservado em blocos, como a memória não volátil da porta.

    O valor gravado é o limite do bloco reservado: todo "s" já usado é menor ou igual a ele. Ao ligar, soma-se o bloco
    ao valor gravado e grava-se; depois só se grava de novo quando o bloco acaba (a cada 64 eventos). Assim "s" nunca
    se repete depois de reiniciar, em qualquer ponto, e a memória é gravada pouco.
    """

    def __init__(self, gravado: int, gravar: Callable[[int], None], bloco: int = BLOCO_SEQ) -> None:
        if not _eh_inteiro(gravado) or gravado < 0:
            raise ValueError("o valor gravado tem de ser um inteiro nao negativo")
        if bloco < 1:
            raise ValueError("o bloco tem de ser positivo")
        self._gravar = gravar
        self._bloco = bloco
        self._ultimo = gravado              # o próximo "s" é este + 1
        self._reservado = gravado + bloco
        self._conferir_limite(self._ultimo + 1)
        self._gravar(self._reservado)       # ao ligar: soma o bloco ao valor gravado e grava

    @staticmethod
    def _conferir_limite(valor: int) -> None:
        if valor > SEQ_MAX:
            raise OverflowError(f"o numero de sequencia passou de {SEQ_MAX}")

    @property
    def ultimo(self) -> int:
        """Último "s" entregue (ou o valor herdado, se ainda não entregou nenhum)."""
        return self._ultimo

    @property
    def reservado(self) -> int:
        """Limite do bloco reservado (o valor que está gravado)."""
        return self._reservado

    def proximo(self) -> int:
        """Próximo "s". Grava um bloco novo antes de usar o primeiro número dele."""
        self._conferir_limite(self._ultimo + 1)
        if self._ultimo >= self._reservado:
            self._reservado += self._bloco
            self._gravar(self._reservado)
        self._ultimo += 1
        return self._ultimo


def marca_de_fila(espera_s: float) -> int:
    """Campo q: 1 se o evento esperou na fila mais de 5 s antes de ser publicado."""
    return 1 if espera_s > ESPERA_FILA_S else 0
