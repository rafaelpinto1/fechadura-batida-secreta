"""Gera vetores.json: casos de verificacao calculados pela referencia em Python (ferramentas/protocolo.py).

Os testes em Node (fechadura.test.js) leem este arquivo e exigem o MESMO veredito. Rodar de novo so se o contrato mudar:
    py gerar_vetores.py
"""
import base64
import hashlib
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "..", "..", "ferramentas"))
import protocolo as P  # noqa: E402

CHAVE_HEX = "0f" * 32
CHAVE = bytes.fromhex(CHAVE_HEX)
AGORA = 1764500000
ULTIMO = 100

BASE_EVENTO = {"v": 1, "d": "porta1", "s": 101, "e": AGORA, "t": AGORA - 10, "o": "batida", "r": "aceito",
               "n": 6, "m": 0.043, "q": 0}
BASE_COMANDO = {"v": 1, "d": "porta1", "s": 101, "e": AGORA, "c": "abrir", "u": "familiar"}


def corpo(base, **mudancas):
    d = dict(base)
    for k, v in mudancas.items():
        if v is ...:
            d.pop(k, None)
        else:
            d[k] = v
    return json.dumps(d, separators=(",", ":")).encode()


def assinada(c, chave=CHAVE):
    return c + b"|" + P.calcular_mac(chave, c).encode()


casos = []


def add(nome, tipo, msg, chave=CHAVE_HEX, id_="porta1", agora=AGORA, ultimo=ULTIMO):
    chave_b = bytes.fromhex(chave) if chave else None
    if tipo == "evento":
        v = P.verificar_evento(msg, chave_b, id_, agora, ultimo)
    else:
        v = P.verificar_comando(msg, chave_b, id_, agora, ultimo)
    casos.append({"nome": nome, "tipo": tipo, "msg": base64.b64encode(msg).decode(), "chave": chave, "id": id_,
                  "agora": agora, "ultimo": ultimo, "ok": v.ok, "motivo": v.motivo})


# ---- eventos -------------------------------------------------------------------------------------------------------
add("evento valido", "evento", assinada(corpo(BASE_EVENTO)))
add("evento valido, m null", "evento", assinada(corpo(BASE_EVENTO, m=None, r="rejeitado")))
add("evento valido, ordem das chaves diferente", "evento",
    assinada(json.dumps(dict(reversed(list(BASE_EVENTO.items()))), separators=(",", ":")).encode()))
add("evento valido, espacos no JSON", "evento", assinada(json.dumps(BASE_EVENTO).encode()))
add("evento valido, inteiros como 1.0 e 1e0", "evento",
    assinada(b'{"v":1.0,"d":"porta1","s":101.0,"e":1764500000,"t":1764499990,"o":"batida","r":"aceito","n":6,"m":0.043,"q":1e0}'))
add("evento n=0 e n=16", "evento", assinada(corpo(BASE_EVENTO, n=16)))
add("evento s no maximo", "evento", assinada(corpo(BASE_EVENTO, s=4294967295)))
add("evento janela +30", "evento", assinada(corpo(BASE_EVENTO, e=AGORA + 30)))
add("evento janela -30", "evento", assinada(corpo(BASE_EVENTO, e=AGORA - 30)))
add("evento janela +31", "evento", assinada(corpo(BASE_EVENTO, e=AGORA + 31)))
add("evento janela -31", "evento", assinada(corpo(BASE_EVENTO, e=AGORA - 31)))
add("evento repetido (s igual)", "evento", assinada(corpo(BASE_EVENTO, s=100)))
add("evento antigo (s menor)", "evento", assinada(corpo(BASE_EVENTO, s=5)))
add("evento s = ultimo + 1", "evento", assinada(corpo(BASE_EVENTO, s=101)), ultimo=100)
add("evento primeiro (ultimo 0)", "evento", assinada(corpo(BASE_EVENTO, s=1)), ultimo=0)
add("janela antes de repeticao", "evento", assinada(corpo(BASE_EVENTO, s=5, e=AGORA - 99)))
add("mac antes de json", "evento", b'{"lixo":true}|' + b"0" * 64)

# formato
add("sem barra", "evento", corpo(BASE_EVENTO))
add("mac curto", "evento", corpo(BASE_EVENTO) + b"|" + b"a" * 63)
add("mac longo", "evento", corpo(BASE_EVENTO) + b"|" + b"a" * 65)
add("mac nao hex", "evento", corpo(BASE_EVENTO) + b"|" + b"g" * 64)
add("mensagem vazia", "evento", b"")
add("so barra", "evento", b"|")
add("acima de 512 bytes", "evento", assinada(corpo(BASE_EVENTO) + b" " * 600))
add("exatamente 512 bytes", "evento", assinada(corpo(BASE_EVENTO) + b" " * (512 - 65 - len(corpo(BASE_EVENTO)))))
add("513 bytes", "evento", assinada(corpo(BASE_EVENTO) + b" " * (513 - 65 - len(corpo(BASE_EVENTO)))))

# mac
c = corpo(BASE_EVENTO)
add("mac em maiusculas", "evento", c + b"|" + P.calcular_mac(CHAVE, c).upper().encode())
add("mac de outra chave", "evento", assinada(c, chave=bytes.fromhex("aa" * 32)))
add("corpo alterado", "evento", c.replace(b'"n":6', b'"n":7') + b"|" + P.calcular_mac(CHAVE, c).encode())
add("barra dentro do corpo", "evento", assinada(corpo(BASE_EVENTO, o="ba|tida")))
add("sem chave para a porta", "evento", assinada(c), chave=None)
add("topico de outra porta (d diferente)", "evento", assinada(c), id_="porta2")

# json
add("json invalido", "evento", assinada(b"{nao e json"))
add("json nao e objeto (lista)", "evento", assinada(b"[1,2,3]"))
add("json nao e objeto (numero)", "evento", assinada(b"42"))
add("json null", "evento", assinada(b"null"))
add("nao e utf-8", "evento", assinada(b'{"v":1,"d":"porta1","x":"\xff\xfe"}'))
add("NaN", "evento", assinada(b'{"v":1,"d":"porta1","s":101,"e":1764500000,"t":1764499990,"o":"batida","r":"aceito","n":6,"m":NaN,"q":0}'))
add("m Infinity", "evento", assinada(b'{"v":1,"d":"porta1","s":101,"e":1764500000,"t":1764499990,"o":"batida","r":"aceito","n":6,"m":Infinity,"q":0}'))
add("m 1e999", "evento", assinada(b'{"v":1,"d":"porta1","s":101,"e":1764500000,"t":1764499990,"o":"batida","r":"aceito","n":6,"m":1e999,"q":0}'))
add("BOM no inicio", "evento", assinada(b"\xef\xbb\xbf" + corpo(BASE_EVENTO)))
for campo in ("v", "d", "s", "e", "t", "o", "r", "n", "m", "q"):
    add(f"falta o campo {campo}", "evento", assinada(corpo(BASE_EVENTO, **{campo: ...})))
add("campo a mais", "evento", assinada(corpo(BASE_EVENTO, x=1)))
add("v = 2", "evento", assinada(corpo(BASE_EVENTO, v=2)))
add("v texto", "evento", assinada(corpo(BASE_EVENTO, v="1")))
add("d diferente do topico", "evento", assinada(corpo(BASE_EVENTO, d="porta2")))
add("d numero", "evento", assinada(corpo(BASE_EVENTO, d=1)))
add("s = 0", "evento", assinada(corpo(BASE_EVENTO, s=0)))
add("s acima do maximo", "evento", assinada(corpo(BASE_EVENTO, s=4294967296)))
add("s fracionario", "evento", assinada(corpo(BASE_EVENTO, s=101.5)))
add("s booleano", "evento", assinada(corpo(BASE_EVENTO, s=True)))
add("s texto", "evento", assinada(corpo(BASE_EVENTO, s="101")))
add("e fracionario", "evento", assinada(corpo(BASE_EVENTO, e=AGORA + 0.5)))
add("e texto", "evento", assinada(corpo(BASE_EVENTO, e=str(AGORA))))
add("t fracionario", "evento", assinada(corpo(BASE_EVENTO, t=1.5)))
add("t null", "evento", assinada(corpo(BASE_EVENTO, t=None)))
add("origem desconhecida", "evento", assinada(corpo(BASE_EVENTO, o="rede")))
add("origem maiuscula", "evento", assinada(corpo(BASE_EVENTO, o="Batida")))
add("origem numero", "evento", assinada(corpo(BASE_EVENTO, o=1)))
add("resultado desconhecido", "evento", assinada(corpo(BASE_EVENTO, r="ok")))
add("n = 17", "evento", assinada(corpo(BASE_EVENTO, n=17)))
add("n = -1", "evento", assinada(corpo(BASE_EVENTO, n=-1)))
add("n fracionario", "evento", assinada(corpo(BASE_EVENTO, n=2.5)))
add("m texto", "evento", assinada(corpo(BASE_EVENTO, m="0.1")))
add("m booleano", "evento", assinada(corpo(BASE_EVENTO, m=False)))
add("m lista", "evento", assinada(corpo(BASE_EVENTO, m=[1])))
add("m negativo", "evento", assinada(corpo(BASE_EVENTO, m=-0.2)))
add("q = 2", "evento", assinada(corpo(BASE_EVENTO, q=2)))
add("q = -1", "evento", assinada(corpo(BASE_EVENTO, q=-1)))
add("q booleano", "evento", assinada(corpo(BASE_EVENTO, q=True)))
add("chave duplicada", "evento",
    assinada(b'{"v":1,"d":"porta1","s":5,"s":101,"e":1764500000,"t":1764499990,"o":"batida","r":"aceito","n":6,"m":null,"q":0}'))

# ---- comandos ------------------------------------------------------------------------------------------------------
add("comando valido", "comando", assinada(corpo(BASE_COMANDO)))
add("comando cadastrar", "comando", assinada(corpo(BASE_COMANDO, c="cadastrar")))
add("comando relogio nao sincronizado", "comando", assinada(corpo(BASE_COMANDO)), agora=None)
add("comando janela +31", "comando", assinada(corpo(BASE_COMANDO, e=AGORA + 31)))
add("comando janela -30", "comando", assinada(corpo(BASE_COMANDO, e=AGORA - 30)))
add("comando repetido", "comando", assinada(corpo(BASE_COMANDO, s=100)))
add("comando d de outra porta", "comando", assinada(corpo(BASE_COMANDO, d="porta2")))
add("comando tipo desconhecido", "comando", assinada(corpo(BASE_COMANDO, c="apagar")))
add("comando u numero", "comando", assinada(corpo(BASE_COMANDO, u=7)))
add("comando falta u", "comando", assinada(corpo(BASE_COMANDO, u=...)))
add("comando campo a mais", "comando", assinada(corpo(BASE_COMANDO, z=0)))
add("comando mac errado", "comando", corpo(BASE_COMANDO) + b"|" + b"0" * 64)
add("comando s = 0 com ultimo 0", "comando", assinada(corpo(BASE_COMANDO, s=0)), ultimo=0)
add("comando s enorme", "comando", assinada(corpo(BASE_COMANDO, s=9007199254740000)))

saida = {
    "chave": CHAVE_HEX,
    "mac_exemplo": {"corpo": corpo(BASE_EVENTO).decode(), "mac": P.calcular_mac(CHAVE, corpo(BASE_EVENTO))},
    "scrypt": {},
    "casos": casos,
}

# hash de senha do painel no formato da Secao 8.2, gerado aqui em Python
sal = bytes(range(16))
senha = "senha-de-teste-ç"
h = hashlib.scrypt(senha.encode(), salt=sal, n=16384, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)
saida["scrypt"] = {
    "senha": senha,
    "hash": "scrypt$16384$8$1$" + base64.b64encode(sal).decode() + "$" + base64.b64encode(h).decode(),
}

with open(os.path.join(AQUI, "vetores.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump(saida, f, ensure_ascii=False, indent=1)
    f.write("\n")
print(len(casos), "casos escritos")
