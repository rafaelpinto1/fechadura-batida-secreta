"""Captura do sinal bruto pela serial (PROTOCOLO.md Secao 7), para os testes T1 a T3.

Fluxo do firmware: comando `c`, depois uma linha `fs canais segundos`. A placa responde
  #CAPTURA v1 fs=<Hz> canais=<C> bits=12\\n
  quadros: A5 5A | contador (2, little-endian) | N (1) | 2*N*C bytes de amostras (u16 little-endian, intercaladas) | XOR
  quadro com N = 0, depois  #FIM amostras=<n> perdidas=<k>\\n
O XOR cobre todos os bytes do quadro a partir do contador. O decodificador ressincroniza pelo par A5 5A, confere o XOR e conta
os quadros perdidos pelo contador (que da a volta em 65535).

Uso (exemplos no LEIAME.md):
  py captura_serial.py --porta-serial COM7 --fs 4000 --segundos 30 --material "porta de madeira" --posicao "centro" --quem Rafael --condicao "T1"
  py captura_serial.py --porta-serial COM7 --ao-vivo
  py captura_serial.py --demo                      (sinal SINTETICO, sem placa; usa o mesmo codificador e decodificador)
  py captura_serial.py --arquivo-bruto captura.bin (decodifica um fluxo salvo antes)

Este programa NAO abre a COM5 sozinho (e a porta de gravacao da placa desta maquina): passe --forcar-porta se for mesmo ela.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analise_comum as ac  # noqa: E402

BAUD = 460800
SYNC = b"\xa5\x5a"
PORTAS_PROTEGIDAS = ("COM5",)


# ---------------------------------------------------------------------------------------------------------------------
# Codificador (so para testes e --demo: faz o papel do firmware)
# ---------------------------------------------------------------------------------------------------------------------
def codificar_captura(fs: int, canais: np.ndarray, por_quadro: int = 32, omitir=(), corromper=(), lixo_antes: bytes = b"",
                      contador_inicial: int = 0, perdidas_firmware: int = 0) -> bytes:
    """Monta o fluxo da Secao 7. canais: matriz (C, n) de inteiros de 0 a 65535.

    omitir     indices (0, 1, ...) de quadros que NAO sao enviados (o contador continua contando: simula perda)
    corromper  indices de quadros que saem com um byte de amostra trocado (o XOR passa a falhar)
    """
    c, n = canais.shape
    saida = bytearray(lixo_antes)
    saida += f"#CAPTURA v1 fs={int(fs)} canais={c} bits=12\n".encode("ascii")
    cont = contador_inicial
    for q, a in enumerate(range(0, n, por_quadro)):
        bloco = canais[:, a:a + por_quadro]
        k = bloco.shape[1]
        corpo = bytearray()
        corpo += (cont & 0xFFFF).to_bytes(2, "little")
        corpo.append(k)
        for j in range(k):
            for i in range(c):
                corpo += int(bloco[i, j]).to_bytes(2, "little")
        x = 0
        for b in corpo:
            x ^= b
        quadro = bytearray(SYNC) + corpo + bytes([x])
        if q in corromper:
            quadro[7] ^= 0x40
        if q not in omitir:
            saida += quadro
        cont += 1
    corpo = bytearray((cont & 0xFFFF).to_bytes(2, "little")) + b"\x00"
    x = 0
    for b in corpo:
        x ^= b
    saida += SYNC + corpo + bytes([x])
    saida += f"#FIM amostras={n} perdidas={perdidas_firmware}\n".encode("ascii")
    return bytes(saida)


# ---------------------------------------------------------------------------------------------------------------------
# Decodificador
# ---------------------------------------------------------------------------------------------------------------------
class DecodificadorCaptura:
    """Maquina de estados alimentada por bytes (qualquer fragmentacao)."""

    def __init__(self) -> None:
        self.buf = bytearray()
        self.fs: int | None = None
        self.canais: int | None = None
        self.bits: int | None = None
        self.iniciado = False
        self.terminou = False
        self.quadros: list[tuple[int, np.ndarray]] = []     # (indice da primeira amostra, matriz (C, N))
        self.indice = 0                                      # indice da proxima amostra (avanca nas perdas)
        self.ultimo_contador: int | None = None
        self.ultimo_n = 0
        self.quadros_perdidos = 0
        self.erros_xor = 0
        self.bytes_descartados = 0
        self.quadro_final_visto = False
        self.fim_amostras: int | None = None
        self.fim_perdidas: int | None = None
        self.novos: list[np.ndarray] = []                    # amostras decodificadas desde a ultima chamada de retirar_novos

    def alimentar(self, dados: bytes) -> None:
        self.buf += dados
        while self._passo():
            pass

    # -- um passo; devolve True se andou e pode haver mais a processar
    def _passo(self) -> bool:
        b = self.buf
        if self.terminou:
            self.bytes_descartados += len(b)
            b.clear()
            return False
        if not self.iniciado:
            i = b.find(b"#CAPTURA")
            if i < 0:
                manter = 7
                if len(b) > manter:
                    del b[:-manter]
                return False
            del b[:i]
            j = b.find(b"\n")
            if j < 0:
                return False
            linha = b[:j].decode("ascii", "replace")
            del b[:j + 1]
            m = re.search(r"fs=(\d+)\s+canais=(\d+)\s+bits=(\d+)", linha)
            if not m:
                return True
            self.fs, self.canais, self.bits = int(m[1]), int(m[2]), int(m[3])
            self.iniciado = True
            return True
        i_sync = b.find(SYNC)
        i_fim = b.find(b"#FIM")
        if i_fim >= 0 and (i_sync < 0 or i_fim < i_sync):
            j = b.find(b"\n", i_fim)
            if j < 0:
                return False
            linha = b[i_fim:j].decode("ascii", "replace")
            m = re.search(r"amostras=(\d+)\s+perdidas=(\d+)", linha)
            if m:
                self.fim_amostras, self.fim_perdidas = int(m[1]), int(m[2])
            self.bytes_descartados += i_fim
            del b[:j + 1]
            self.terminou = True
            return True
        if i_sync < 0:
            manter = 3
            if len(b) > manter:
                self.bytes_descartados += len(b) - manter
                del b[:-manter]
            return False
        if i_sync:
            self.bytes_descartados += i_sync
            del b[:i_sync]
        if len(b) < 5:
            return False
        n = b[4]
        if n > 64:                                   # nao e quadro de verdade: ressincroniza
            self.erros_xor += 1
            del b[:1]
            return True
        total = 5 + 2 * n * self.canais + 1
        if len(b) < total:
            return False
        x = 0
        for byte in b[2:total - 1]:
            x ^= byte
        if x != b[total - 1]:
            self.erros_xor += 1
            del b[:1]
            return True
        contador = b[2] | (b[3] << 8)
        if self.ultimo_contador is not None:
            falt = (contador - self.ultimo_contador - 1) & 0xFFFF
            if falt:
                self.quadros_perdidos += falt
                self.indice += falt * (self.ultimo_n or n)
        self.ultimo_contador = contador
        if n == 0:
            self.quadro_final_visto = True
        else:
            bruto = np.frombuffer(bytes(b[5:total - 1]), dtype="<u2").reshape(n, self.canais).T.astype(int)
            self.quadros.append((self.indice, bruto))
            self.novos.append(bruto)
            self.indice += n
            self.ultimo_n = n
        del b[:total]
        return True

    def retirar_novos(self) -> np.ndarray | None:
        if not self.novos:
            return None
        m = np.concatenate(self.novos, axis=1)
        self.novos = []
        return m

    # -- resultado: instantes em microssegundos (com saltos onde faltaram quadros) e matriz (C, n)
    def resultado(self) -> tuple[np.ndarray, np.ndarray]:
        if not self.quadros:
            return np.zeros(0, dtype=np.int64), np.zeros((self.canais or 1, 0), dtype=int)
        idx = np.concatenate([a + np.arange(q.shape[1]) for a, q in self.quadros])
        dados = np.concatenate([q for _, q in self.quadros], axis=1)
        return np.round(idx * 1e6 / self.fs).astype(np.int64), dados

    def resumo(self) -> dict:
        return {"amostras_decodificadas": int(sum(q.shape[1] for _, q in self.quadros)),
                "quadros_perdidos": self.quadros_perdidos, "quadros_com_xor_errado": self.erros_xor,
                "bytes_descartados": self.bytes_descartados, "fim_recebido": self.terminou,
                "fim_amostras_firmware": self.fim_amostras, "fim_perdidas_firmware": self.fim_perdidas}


# ---------------------------------------------------------------------------------------------------------------------
# Saida
# ---------------------------------------------------------------------------------------------------------------------
def salvar(dec: DecodificadorCaptura, prefixo: str, meta_extra: dict) -> tuple[str, str]:
    t_us, dados = dec.resultado()
    ac.gravar_csv(prefixo + ".csv", t_us, dados)
    agora = dt.datetime.now()
    meta = {"fs": dec.fs, "canais": dec.canais, "bits": dec.bits, "data": agora.strftime("%Y-%m-%d"),
            "hora": agora.strftime("%H:%M:%S"), "sintetico": False}
    meta.update(dec.resumo())
    meta.update(meta_extra)
    ac.gravar_json(prefixo + ".json", meta)
    return prefixo + ".csv", prefixo + ".json"


def barra(valor: float, maximo: float = 1500.0, largura: int = 50) -> str:
    return "#" * int(min(1.0, valor / maximo) * largura)


def _abrir_serial(porta: str, forcar: bool):
    if porta.upper() in PORTAS_PROTEGIDAS and not forcar:
        sys.exit(f"{porta} e a porta de gravacao da placa desta maquina; passe --forcar-porta se for mesmo ela.")
    import serial  # pyserial
    return serial.Serial(porta, BAUD, timeout=0.1)


def capturar(args, dec: DecodificadorCaptura, bruto: bytearray) -> None:
    ser = _abrir_serial(args.porta_serial, args.forcar_porta)
    try:
        ser.reset_input_buffer()
        if not args.nao_iniciar:
            ser.write(b"c\n")
            time.sleep(0.3)
            ser.write(f"{args.fs} {args.canais} {args.segundos}\n".encode("ascii"))
        limite = time.time() + args.segundos + 15
        ultimo_print = 0.0
        base = None
        while not dec.terminou and time.time() < limite:
            dados = ser.read(4096)
            if not dados:
                continue
            bruto += dados
            dec.alimentar(dados)
            if args.ao_vivo:
                novo = dec.retirar_novos()
                if novo is not None and time.time() - ultimo_print > 0.05:
                    x = novo[0].astype(float)
                    base = float(np.mean(x)) if base is None else 0.98 * base + 0.02 * float(np.mean(x))
                    nivel = float(np.max(np.abs(x - base)))
                    print(f"{nivel:6.0f} |{barra(nivel)}")
                    ultimo_print = time.time()
            else:
                dec.novos = []
        if not dec.terminou:
            print("aviso: o fim da captura (#FIM) nao chegou; salvando o que foi recebido.", file=sys.stderr)
    finally:
        ser.close()


def demo(args) -> DecodificadorCaptura:
    """Passa um sinal SINTETICO (batidas isoladas) pelo codificador e pelo decodificador, com um quadro perdido."""
    rng = np.random.default_rng(1)
    fs = args.fs
    inst = [1.0 + 4.0 * k for k in range(8)]
    x = ac.sinal_sintetico(fs, inst, 1.0 + 4.0 * 8, rng)
    fluxo = codificar_captura(fs, x[None, :], omitir=(100,), corromper=(200,))
    if args.salvar_bruto:
        with open(args.salvar_bruto, "wb") as f:
            f.write(fluxo)
    dec = DecodificadorCaptura()
    for i in range(0, len(fluxo), 997):
        dec.alimentar(fluxo[i:i + 997])
    args.material = args.material or "SINTETICO"
    args._sintetico = True
    args._verdade = inst
    return dec


def main() -> None:
    p = argparse.ArgumentParser(description="Captura bruta pela serial (Secao 7) para CSV + JSON.")
    p.add_argument("--porta-serial", help="porta COM da placa (ex.: COM7)")
    p.add_argument("--forcar-porta", action="store_true", help="permite abrir a COM5")
    p.add_argument("--fs", type=int, default=4000)
    p.add_argument("--canais", type=int, default=1)
    p.add_argument("--segundos", type=int, default=30)
    p.add_argument("--nao-iniciar", action="store_true", help="so escuta; nao envia o comando c nem a linha de parametros")
    p.add_argument("--ao-vivo", action="store_true", help="imprime o nivel do sinal em barras (para ver o sinal)")
    p.add_argument("--saida", help="prefixo dos arquivos (padrao: captura_AAAAMMDD_HHMMSS)")
    p.add_argument("--material", default="", help="porta ou material (ex.: 'porta de madeira oca')")
    p.add_argument("--posicao", default="", help="posicao do sensor e da batida")
    p.add_argument("--quem", default="", help="quem bateu")
    p.add_argument("--condicao", default="", help="condicao do teste (ex.: T1 batida isolada)")
    p.add_argument("--nota", default="")
    p.add_argument("--arquivo-bruto", help="decodifica um fluxo binario salvo")
    p.add_argument("--salvar-bruto", help="grava tambem o fluxo binario recebido")
    p.add_argument("--demo", action="store_true", help="usa um sinal SINTETICO, sem placa")
    args = p.parse_args()
    args._sintetico = False
    args._verdade = None
    bruto = bytearray()
    dec = DecodificadorCaptura()
    if args.demo:
        dec = demo(args)
    elif args.arquivo_bruto:
        with open(args.arquivo_bruto, "rb") as f:
            dec.alimentar(f.read())
    elif args.porta_serial:
        capturar(args, dec, bruto)
        if args.salvar_bruto:
            with open(args.salvar_bruto, "wb") as f:
                f.write(bruto)
    else:
        p.error("informe --porta-serial, --arquivo-bruto ou --demo")
    if args.ao_vivo and not args.demo and not args.arquivo_bruto:
        return
    prefixo = args.saida or ("captura_" + dt.datetime.now().strftime("%Y%m%d_%H%M%S"))
    extra = {"porta_serial": args.porta_serial or "", "material": args.material, "posicao": args.posicao,
             "quem_bateu": args.quem, "condicao": args.condicao, "nota": args.nota, "sintetico": args._sintetico}
    if args._verdade is not None:
        extra["verdade_s"] = args._verdade
    csv_, js = salvar(dec, prefixo, extra)
    r = dec.resumo()
    print(f"gravado {csv_} e {js}")
    print(f"amostras {r['amostras_decodificadas']} | quadros perdidos {r['quadros_perdidos']} | XOR errado {r['quadros_com_xor_errado']} "
          f"| #FIM {'sim' if r['fim_recebido'] else 'NAO'} (firmware: amostras={r['fim_amostras_firmware']} perdidas={r['fim_perdidas_firmware']})")


if __name__ == "__main__":
    main()
