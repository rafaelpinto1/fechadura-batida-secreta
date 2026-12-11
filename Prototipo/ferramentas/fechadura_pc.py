"""Fechadura com o microfone do PC (PROVISORIO, ate o disco piezo chegar).

Interface no navegador (http://localhost:8800) que guia o cadastro (3 execucoes) e as tentativas.
Microfone do PC -> detector de referencia do firmware (modelo_ref.py) -> decisao (protocolo.py) -> evento assinado por MQTT/TLS
(vai para o banco e aparece no painel) -> comando serial para a placa (servo abre, buzzer apita).

Uso:  py fechadura_pc.py [--porta COM5] [--sem-placa] [--sem-mqtt] [--placa-rede]

--placa-rede: a placa roda o firmware completo (firmware/fechadura, SENSOR_EXTERNO 1). O computador so capta o som e acha os
inicios das batidas; envia os instantes pela serial (comando b) e a PLACA decide, move a trava, apita e publica o evento por
MQTT/TLS na rede Wi-Fi. A decisao do computador continua sendo calculada so para conferir com a da placa (coluna "placa").
O que sai daqui NAO e teste do sensor da placa: o sensor e o microfone do computador (som no ar).

Registro de cada sessao (pasta dados_pc/):
  sessao_<data>.csv   uma linha por rodada (cadastro e tentativas): instantes das batidas, intervalos, distancia, margem, resultado
  sessao_<data>.wav   audio inteiro da sessao (16 kHz, mono). Os instantes do CSV (ms) contam desde o inicio deste arquivo.
"""
from __future__ import annotations

import argparse, csv, json, os, re, ssl, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(RAIZ, "firmware", "fechadura", "referencia"))
import modelo_ref as M            # noqa: E402
import protocolo as pr            # noqa: E402

FS_AUDIO = 16000
DECIM = 16                        # 16 kHz -> 1 kHz, como o firmware
GANHO = 2375.0                    # mesmo ganho da analise de 07/12 (esc = 1500/pico)
THETA_INICIAL = 69.0              # piso antes do cadastro (10% do pico tipico da gravacao de 07/12)
FIM_TENTATIVA_MS = int(pr.FIM_TENTATIVA_S * 1000)
SILENCIO_ATUADOR_S = 7.0          # ignora batidas enquanto a placa abre/apita (o servo e o buzzer fazem barulho)
DESVIO_INTERVALO = 0.05           # regra candidata "por intervalo": so registrada, nao decide (ainda)
TEXTO_CAB = "Mestrado em Ciência da Computação · PPCIC · UFCI/RJ"


class Estado:
    def __init__(self):
        self.lock = threading.Lock()
        self.fase = "cadastro"          # cadastro | pronto | bloqueada
        self.execs = []
        self.padrao = None
        self.k = None
        self.theta = THETA_INICIAL
        self.msg = "Cadastro 1 de 3: bata o ritmo secreto."
        self.sub = "Bata de 4 a 16 vezes e pare. Passando 1,5 s sem bater, a rodada termina."
        self.tipo = "espera"            # espera | ok | no
        self.rotulo = "dono"
        self.participante = "P1"
        self.rejeicoes = 0
        self.fim_bloqueio = 0.0
        self.historico = []
        self.nivel = 0.0
        self.batidas_agora = 0
        self.mudo_ate = 0.0
        self.t0 = time.time()
        self.audio_ok = False
        self.ouvindo = False            # so conta batidas depois de apertar "Gravar"
        self.escuta_inicio = 0.0
        self.escuta_fim = 0.0


E = Estado()
ARGS = None
SERIAL = None
MQTT = None
MQTT_OK = [False]
CHAVE = None
SEQ = [0]
SEQ_ARQ = os.path.join(RAIZ, "dados_pc", "estado_porta1_pc.json")
SESSAO = time.strftime("sessao_%Y-%m-%d_%H%M%S")
LOG = os.path.join(RAIZ, "dados_pc", SESSAO + ".csv")
WAV = os.path.join(RAIZ, "dados_pc", SESSAO + ".wav")
SERVO_ARQ = os.path.join(RAIZ, "dados_pc", "servo.json")
SERVO = {"fechado": 2400, "aberto": 1500}          # largura do pulso em us (500 a 2500)


def servo_carregar():
    try:
        SERVO.update({k: int(v) for k, v in json.load(open(SERVO_ARQ, encoding="utf-8")).items() if k in SERVO})
    except (OSError, ValueError):
        pass


def servo_enviar():
    placa(("C%d\n" % SERVO["fechado"]).encode()); time.sleep(0.15); placa(("O%d\n" % SERVO["aberto"]).encode())
    time.sleep(0.15); placa(("P%d\n" % SERVO["fechado"]).encode())


def servo_definir(tipo: str, us: int):
    us = max(500, min(2500, us)); SERVO[tipo] = us
    json.dump(SERVO, open(SERVO_ARQ, "w", encoding="utf-8"))
    servo_enviar()


# ---------------------------------------------------------------------------------------------------------------------
def proximo_seq() -> int:
    SEQ[0] += 1
    try:
        with open(SEQ_ARQ, "w", encoding="utf-8") as f:
            json.dump({"seq": SEQ[0]}, f)
    except OSError:
        pass
    return SEQ[0]


def ler_config():
    txt = open(os.path.join(RAIZ, "servidor", "saida", "config_porta1.h"), encoding="utf-8").read()
    pega = lambda nome: re.search(r'#define\s+' + nome + r'\s+"([^"]*)"', txt).group(1)
    return pega("MQTT_SERVIDOR"), int(re.search(r'#define\s+MQTT_PORTA\s+(\d+)', txt).group(1)), pega("MQTT_SENHA"), pega("CHAVE_HMAC_HEX")


def conectar_mqtt():
    import paho.mqtt.client as mqtt
    servidor, porta, senha, chave_hex = ler_config()
    global CHAVE
    CHAVE = pr.chave_de_hex(chave_hex)
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="porta1-pc", protocol=mqtt.MQTTv311, clean_session=True)
    c.username_pw_set("porta1", senha)
    c.tls_set(ca_certs=os.path.join(RAIZ, "servidor", "certs", "ca.crt"), tls_version=ssl.PROTOCOL_TLS_CLIENT)
    c.will_set(pr.topico("porta1", "estado"), b"offline", qos=1, retain=True)

    def ao_conectar(cl, ud, flags, rc, props=None):       # noqa: ARG001
        MQTT_OK[0] = not getattr(rc, "is_failure", False)

    def ao_desconectar(cl, ud, flags, rc, props=None):    # noqa: ARG001
        MQTT_OK[0] = False

    c.on_connect, c.on_disconnect = ao_conectar, ao_desconectar
    c.reconnect_delay_set(1, 30)
    c.connect(servidor, porta, keepalive=pr.KEEPALIVE_S)
    c.loop_start()
    return c


def publicar_estado(nome: str):
    if ARGS.placa_rede:
        return                                       # quem publica e a placa
    if MQTT:
        MQTT.publish(pr.topico("porta1", "estado"), nome.encode(), qos=1, retain=True)


def publicar_evento(r: str, n: int, m, quando: float):
    if ARGS.placa_rede:
        return                                       # quem assina e publica e a placa
    if not MQTT:
        return
    agora = int(time.time())
    msg = pr.montar_evento(CHAVE, d="porta1", s=proximo_seq(), e=agora, t=int(quando), o="batida" if r != "cadastro" else "serial",
                           r=r, n=n, m=m, q=0)
    MQTT.publish(pr.topico("porta1", "evento"), msg, qos=1)


RES_FILA = None                                     # respostas "#RES ..." da placa (modo --placa-rede)


def leitor_serial():
    """Le as linhas da placa; as que comecam com #RES vao para a fila, o resto vai para o terminal."""
    buf = b""
    while True:
        try:
            d = SERIAL.read(256)
        except Exception as e:                       # noqa: BLE001
            print("placa (leitura):", e, flush=True); time.sleep(1.0); continue
        if not d:
            continue
        buf += d
        while b"\n" in buf:
            l, buf = buf.split(b"\n", 1)
            t = l.decode("utf-8", "replace").strip()
            if t.startswith("#RES"):
                RES_FILA.put(t)
            if " mqtt=" in t:
                MQTT_OK[0] = "mqtt=conectado" in t          # estado da ligacao da PLACA com o broker
            if t:
                print("placa>", t, flush=True)


def placa_rede(linha: str, espera_s: float = 2.5, prefixo: str | None = None) -> str:
    """Envia uma linha ao firmware completo e devolve a primeira resposta #RES (ou "" se nao vier)."""
    import queue
    while not RES_FILA.empty():
        RES_FILA.get_nowait()
    SERIAL.write(linha.encode())
    fim = time.time() + espera_s
    while time.time() < fim:
        try:
            r = RES_FILA.get(timeout=0.1)
        except queue.Empty:
            continue
        if prefixo is None or prefixo in r:
            return r
    return ""


def placa(c: bytes):
    if SERIAL and ARGS.placa_rede:
        return                                       # no modo rede a placa age sozinha; nao ha comandos de atuador
    if SERIAL:
        try:
            SERIAL.write(c)
        except Exception as e:                       # noqa: BLE001
            print("placa:", e)


def agir_abre():
    E.mudo_ate = time.time() + SILENCIO_ATUADOR_S
    placa(b"A")
    publicar_estado("aberta")
    threading.Timer(pr.TEMPO_ABERTA_S, lambda: publicar_estado("bloqueada" if E.fase == "bloqueada" else "trancada")).start()


def agir_nega():
    E.mudo_ate = time.time() + 3.0
    placa(b"N")


CAMPOS = ["sessao", "hora", "participante", "fase", "rotulo", "n_batidas", "inicios_ms", "intervalos", "distancia", "margem",
          "resultado", "regra_intervalo_aceita", "desvio_max", "theta", "delta", "placa"]


def registrar(linha: dict):
    novo = not os.path.exists(LOG)
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        if novo:
            w.writeheader()
        w.writerow({k: linha.get(k, "") for k in CAMPOS})


def nova_regra_intervalo(inicios, padrao):
    """Regra candidata: cada intervalo a no maximo DESVIO_INTERVALO do cadastro (alem do limite total). So para registro."""
    if padrao is None or len(inicios) != len(padrao) + 1:
        return None, None
    iv = pr.intervalos_normalizados(inicios)
    dmax = max(abs(a - b) for a, b in zip(iv, padrao))
    return dmax, dmax <= DESVIO_INTERVALO


# ---------------------------------------------------------------------------------------------------------------------
def concluir_rodada(inicios: list[int], picos: list[float], quando: float):
    """Chamada quando passa FIM_TENTATIVA sem nova batida."""
    n = len(inicios)
    base = {"sessao": SESSAO, "hora": time.strftime("%Y-%m-%d %H:%M:%S"), "participante": E.participante, "rotulo": E.rotulo,
            "n_batidas": n, "inicios_ms": json.dumps(inicios), "theta": round(E.theta, 1), "delta": pr.DELTA_PADRAO}
    resp = ""
    if ARGS.placa_rede and SERIAL and n >= 2:
        if E.fase == "cadastro" and not E.execs:
            placa_rede("g", 2.0, "cadastro_iniciado")           # a placa abre o proprio cadastro (60 s para as 3 execucoes)
        resp = placa_rede("b " + " ".join(str(int(v)) for v in inicios) + "\n", 3.0)
        base["placa"] = resp
    with E.lock:
        if E.fase == "cadastro":
            passo = len(E.execs) + 1
            if not (pr.K_MIN <= n <= pr.K_MAX) or (E.k is not None and n != E.k):
                E.tipo = "no"
                E.msg = f"Rodada ignorada ({n} batida{'s' if n != 1 else ''})."
                E.sub = f"Preciso de {E.k if E.k else '4 a 16'} batidas. Repita o passo {passo} de 3."
                return resp
            E.execs.append(list(inicios)); E.k = n
            if len(E.execs) == 1:
                E.theta = 0.10 * float(np.median(picos))
            iv = pr.intervalos_normalizados(inicios)
            registrar({**base, "fase": "cadastro", "intervalos": json.dumps([round(v, 4) for v in iv]), "resultado": f"cadastro_{len(E.execs)}"})
            E.tipo = "espera"
            if len(E.execs) < pr.EXECUCOES_CADASTRO:
                prox = len(E.execs) + 1
                E.msg = f"{'ÚLTIMA' if prox == pr.EXECUCOES_CADASTRO else 'Próxima'}: cadastro {prox} de 3."
                E.sub = f"Passo {len(E.execs)} gravado ({n} batidas). Bata o MESMO ritmo."
            else:
                E.padrao = pr.padrao_do_cadastro(E.execs)
                E.fase = "pronto"
                E.tipo = "ok"
                E.msg = "Cadastro pronto. Porta TRANCADA."
                E.sub = f"{n} batidas. Bata o ritmo para abrir. Piso do detector: {E.theta:.0f}."
                publicar_evento("cadastro", n, None, quando)
                placa(b"B")
            return resp
        if E.fase == "bloqueada":
            if time.time() >= E.fim_bloqueio:
                E.fase, E.rejeicoes = "pronto", 0
            else:
                publicar_evento("bloqueado", min(max(n, pr.K_MIN), pr.K_MAX) if n else 0, None, quando)
                E.tipo = "no"
                E.sub = f"Porta bloqueada por mais {int(E.fim_bloqueio - time.time())} s."
                return resp
        if n < 2:
            return resp
        iv = pr.intervalos_normalizados(inicios)
        if n == E.k:
            aceito, margem = pr.decidir(inicios, E.padrao, pr.DELTA_PADRAO)
            dist = pr.distancia(iv, E.padrao)
        else:
            aceito, margem, dist = False, None, None
        dmax, regra2 = nova_regra_intervalo(inicios, E.padrao)
        resultado = "aceito" if aceito else "rejeitado"
        r = {"hora": time.strftime("%H:%M:%S"), "rotulo": E.rotulo, "n": n, "resultado": resultado,
             "margem": None if margem is None else round(margem, 3), "intervalos": [round(v, 3) for v in iv],
             "participante": E.participante}
        E.historico.insert(0, r)
        registrar({**base, "fase": "tentativa", "intervalos": json.dumps([round(v, 4) for v in iv]),
                   "distancia": "" if dist is None else round(dist, 4), "margem": "" if margem is None else round(margem, 4),
                   "resultado": resultado, "regra_intervalo_aceita": "" if regra2 is None else int(regra2),
                   "desvio_max": "" if dmax is None else round(dmax, 4)})
        if aceito:
            E.rejeicoes = 0
            E.tipo = "ok"; E.msg = "ABRIU"
            E.sub = f"Margem {margem:+.3f} (precisa ser ≥ 0). Quem bateu: {E.rotulo}."
            publicar_evento("aceito", n, round(margem, 3), quando)
            agir_abre()
        else:
            E.rejeicoes += 1
            E.tipo = "no"; E.msg = "NEGADO"
            E.sub = (f"Contei {n} batidas; o cadastro tem {E.k}." if margem is None else f"Margem {margem:+.3f}.") \
                    + f" Quem bateu: {E.rotulo}. Rejeições seguidas: {E.rejeicoes}."
            publicar_evento("rejeitado", n, None if margem is None else round(margem, 3), quando)
            agir_nega()
            if E.rejeicoes >= pr.REJEICOES_PARA_BLOQUEIO:
                E.fase, E.fim_bloqueio = "bloqueada", time.time() + pr.TEMPO_BLOQUEIO_S
                E.msg = "BLOQUEADA (5 rejeições)"; E.sub = "300 s de bloqueio. Use o botão Desbloquear."
                publicar_estado("bloqueada")
    return resp


def rodada(inicios, picos, quando):
    try:
        resp = concluir_rodada(inicios, picos, quando)
        if ARGS.placa_rede:
            with E.lock:
                E.sub += "  |  Placa: " + (resp[5:] if resp else "sem resposta")
                if "cadastro_falhou" in resp or "sem_padrao" in resp:      # a placa perdeu o cadastro: recomeca nos dois lados
                    E.fase, E.execs, E.padrao, E.k, E.theta = "cadastro", [], None, None, THETA_INICIAL
                    E.tipo, E.msg = "no", "Cadastro recusado pela placa. Recomece: cadastro 1 de 3."
    finally:
        E.ouvindo = False                      # cada rodada exige apertar Gravar de novo


def comecar_a_ouvir():
    with E.lock:
        if E.ouvindo:
            return
        E.escuta_inicio = time.time() + 1.5      # 1,5 s para a mao chegar na mesa
        E.escuta_fim = E.escuta_inicio + 15.0
        E.ouvindo = True
        E.tipo = "espera"; E.msg = "Prepare-se..."; E.sub = "Em 1 segundo e meio, bata o ritmo."


def laco_audio():
    import sounddevice as sd
    import soundfile as sf
    from scipy.signal import butter, sosfilt, sosfilt_zi
    sos = butter(8, 400, btype="low", fs=FS_AUDIO, output="sos")
    zi = sosfilt_zi(sos) * 0.0
    det = M.Detector(M.projetar_sos(M.LO_PADRAO, M.HI_PADRAO, M.FS), THETA_INICIAL)
    estado = {"idx": 0, "ini": [], "pic": [], "ultimo_idx": None}
    resto = np.zeros(0)
    wav = sf.SoundFile(WAV, "w", samplerate=FS_AUDIO, channels=1, subtype="PCM_16")

    def callback(indata, frames, tempo, status):                           # noqa: ARG001
        nonlocal zi, resto
        wav.write(indata); wav.flush()
        x = indata[:, 0].astype(np.float64)
        y, zi = sosfilt(sos, x, zi=zi)
        y = np.concatenate([resto, y]); n = (len(y) // DECIM) * DECIM
        resto = y[n:]; y = y[:n:DECIM]
        for v in y:
            raw = int(max(0, min(4095, round(2048 + v * GANHO))))
            estado["idx"] += 1; idx = estado["idx"]
            if abs(E.theta - det.theta) > 1e-6:
                det.theta = float(np.float32(E.theta))
            on = det.processar(raw, idx); e = float(det.e)
            E.nivel = 0.9 * E.nivel + 0.1 * e
            agora_t = time.time()
            if E.ouvindo and not estado["ini"] and agora_t > E.escuta_fim:
                E.ouvindo = False; E.tipo = "no"; E.msg = "Tempo esgotado."; E.sub = "Nenhuma batida em 15 s. Aperte Gravar para tentar de novo."
            if on is not None and agora_t >= E.mudo_ate and E.ouvindo and agora_t >= E.escuta_inicio:
                estado["ini"].append(on); estado["pic"].append(e); estado["ultimo_idx"] = idx
            if estado["ini"] and (idx - estado["ini"][-1]) < M.N_PICO_JAN and e > estado["pic"][-1]:
                estado["pic"][-1] = e
            E.batidas_agora = len(estado["ini"])
            if estado["ultimo_idx"] is not None and idx - estado["ultimo_idx"] > FIM_TENTATIVA_MS:
                ini, pic = estado["ini"], estado["pic"]
                estado["ini"], estado["pic"], estado["ultimo_idx"] = [], [], None
                E.batidas_agora = 0
                threading.Thread(target=rodada, args=(ini, pic, time.time()), daemon=True).start()

    with sd.InputStream(samplerate=FS_AUDIO, channels=1, dtype="float32", device=1, blocksize=1600, callback=callback):
        E.audio_ok = True
        while True:
            time.sleep(0.2)


# ---------------------------------------------------------------------------------------------------------------------
PAGINA = r"""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fechadura inteligente por batida secreta</title>
<style>
:root{--azul:#0b3d91;--azul2:#1d5fd1;--ok:#15803d;--no:#b91c1c;--cinza:#6b7280;--fundo:#eef1f6}
*{box-sizing:border-box}body{font-family:"Segoe UI",system-ui,Arial,sans-serif;margin:0;background:var(--fundo);color:#111827}
header{background:linear-gradient(120deg,#0a2a63,#1d5fd1);color:#fff;padding:18px 28px}
header .topo{display:flex;align-items:center;gap:16px;padding-bottom:12px;border-bottom:1px solid #ffffff45}
header .sigla{font-size:42px;font-weight:800;letter-spacing:.04em;background:#fff;color:#0a2a63;padding:2px 16px;border-radius:10px;line-height:1.2}
header .instnome{font-size:30px;font-weight:800;line-height:1.2;letter-spacing:.01em}
header .curso{margin-top:12px;font-size:20px;font-weight:700;letter-spacing:.02em;color:#fde68a}
header h1{margin:4px 0 2px;font-size:26px}header .sub{opacity:.9;font-size:15px}
.badges{margin-top:10px}.b{display:inline-block;padding:3px 11px;border-radius:12px;font-size:13px;margin-right:6px;background:#ffffff26}
.b.on{background:#16a34a}.b.off{background:#dc2626}
main{max-width:1000px;margin:0 auto;padding:18px 22px 40px;display:grid;grid-template-columns:1.5fr 1fr;gap:16px}
.card{background:#fff;border-radius:14px;padding:18px 22px;box-shadow:0 1px 4px #0002}
.full{grid-column:1/-1}h3{margin:0 0 10px;font-size:15px;color:var(--cinza);text-transform:uppercase;letter-spacing:.05em}
#msg{font-size:54px;font-weight:800;line-height:1.05;margin:6px 0}#msg.ok{color:var(--ok)}#msg.no{color:var(--no)}#msg.espera{color:var(--azul)}
#sub{font-size:19px;color:#374151;min-height:26px}
.passos{display:flex;gap:10px;margin:6px 0 4px}.p{flex:1;text-align:center;padding:8px;border-radius:10px;background:#e5e7eb;font-weight:600;color:var(--cinza)}
.p.f{background:#dcfce7;color:var(--ok)}.p.a{background:#dbeafe;color:var(--azul2);outline:2px solid var(--azul2)}
.pontos{display:flex;gap:6px;flex-wrap:wrap;min-height:30px;margin:10px 0}.pt{width:26px;height:26px;border-radius:50%;background:var(--azul2);animation:pop .2s}
@keyframes pop{from{transform:scale(.3)}to{transform:scale(1)}}
#barra{height:14px;background:#e5e7eb;border-radius:7px;overflow:hidden}#nivel{height:100%;width:0;background:linear-gradient(90deg,#22c55e,#eab308,#ef4444);transition:width .1s}
.stat{display:flex;justify-content:space-between;padding:7px 0;border-bottom:1px solid #eef0f3;font-size:17px}.stat b{font-size:20px}
button{font-size:16px;padding:10px 16px;border-radius:9px;border:0;background:var(--azul2);color:#fff;cursor:pointer;margin:4px 6px 4px 0}
button.s{background:#6b7280}button.f{background:#b45309}button.a{background:var(--ok)}
.rot label{display:block;padding:9px 12px;border:2px solid #d1d5db;border-radius:10px;margin:6px 0;cursor:pointer;font-size:17px}
.rot input{margin-right:8px}input[type=text]{font-size:17px;padding:7px 10px;border:2px solid #d1d5db;border-radius:8px;width:100%}
table{border-collapse:collapse;width:100%;font-size:15px}th{color:var(--cinza);font-size:12px;text-transform:uppercase;text-align:left;padding:6px 8px;border-bottom:2px solid #e5e7eb}
td{padding:7px 8px;border-bottom:1px solid #eef0f3}td.ok{color:var(--ok);font-weight:700}td.no{color:var(--no);font-weight:700}
.aviso{background:#fef3c7;border-left:6px solid #d97706;font-size:15px;line-height:1.4}
footer{text-align:center;color:var(--cinza);font-size:13px;padding:6px 0 28px}
@media(max-width:800px){main{grid-template-columns:1fr}}
</style>
<header><div class="topo"><div class="instnome">Universidade Federal de Ci&ecirc;ncia e Inova&ccedil;&atilde;o do Rio de Janeiro</div></div>
<div class="curso">Mestrado Acad&ecirc;mico em Ci&ecirc;ncia da Computa&ccedil;&atilde;o &middot; PPCIC</div>
<h1>Fechadura inteligente por batida secreta</h1>
<div class="sub">Acesso acess&iacute;vel para pessoas cegas &middot; ESP32 + MQTT sobre TLS</div>
<div class="badges"><span class="b" id="bp">placa</span><span class="b" id="bm">broker MQTT</span><span class="b" id="ba">microfone</span></div></header>
<main>
<div class="card"><h3>Estado</h3><div class="passos" id="passos"></div>
<button id="grava" onclick="gravar()" style="font-size:26px;padding:16px 40px;margin:10px 0;border:0;border-radius:12px;background:#1b7f3b;color:#fff;cursor:pointer;width:100%">&#9679; Gravar (Espa&ccedil;o)</button>
<div id="msg" class="espera">...</div><div id="sub"></div>
<div class="pontos" id="pontos"></div><div id="barra"><div id="nivel"></div></div>
<div style="font-size:13px;color:var(--cinza);margin-top:4px">N&iacute;vel do microfone</div></div>
<div class="card"><h3>Quem est&aacute; batendo?</h3><div class="rot">
<label><input type="radio" name="r" value="dono" checked onchange="rot(this.value)"><b>Dono</b> (ritmo certo)</label>
<label><input type="radio" name="r" value="intruso" onchange="rot(this.value)"><b>Intruso</b> (ritmo errado de prop&oacute;sito)</label></div>
<div style="margin-top:10px;font-size:14px;color:var(--cinza)">Participante</div><input type="text" id="part" value="P1" onchange="fetch('/participante?v='+encodeURIComponent(this.value))">
<div style="margin-top:10px"><button class="s" onclick="fetch('/reiniciar')">Refazer cadastro</button><button class="s" onclick="fetch('/desbloquear')">Desbloquear</button></div></div>
<div class="card"><h3>Resultado da sess&atilde;o</h3>
<div class="stat"><span>Dono aceito</span><b id="s1">0 / 0</b></div>
<div class="stat"><span>Intruso aceito (falso aceite)</span><b id="s2">0 / 0</b></div>
<div class="stat"><span>Tentativas registradas</span><b id="s3">0</b></div>
<div style="font-size:13px;color:var(--cinza);margin-top:8px">Toler&acirc;ncia da decis&atilde;o: <b id="dl"></b> &middot; piso do detector: <b id="th"></b></div></div>
<div class="card" id="cservo"><h3>Servo: posi&ccedil;&atilde;o de fechado e aberto</h3>
<div style="margin:6px 0">Posi&ccedil;&atilde;o <input id="sl" type="range" min="500" max="2500" step="20" value="1500" style="width:70%" oninput="ver(this.value)"> <b id="slv">1500</b> &micro;s</div>
<button class="f" onclick="def('fechado')">Definir FECHADO</button><button class="a" onclick="def('aberto')">Definir ABERTO</button>
<div id="sv" style="font-size:14px;color:var(--cinza);margin-top:4px"></div></div>
<div class="card full"><h3>Tentativas</h3><table><thead><tr><th>Hora</th><th>Participante</th><th>Quem</th><th>Batidas</th><th>Resultado</th><th>Margem</th><th>Intervalos</th></tr></thead><tbody id="h"></tbody></table></div>
<div class="card full aviso"><b>Registro:</b> cada resultado vai ao banco (<a href="https://localhost:1880/painel" target="_blank">abrir painel</a>)
e cada sess&atilde;o fica gravada em CSV e WAV na pasta <code>dados_pc</code>.</div>
</main><footer id="rod"></footer>
<script>
document.getElementById('rod').textContent='Universidade Federal de Ciência e Inovação do Rio de Janeiro · UFCI/RJ · Programa de Pós-Graduação em Ciência da Computação (PPCIC)';
function gravar(){fetch('/ouvir')}
document.addEventListener('keydown',e=>{if(e.code==='Space'&&!['INPUT','TEXTAREA'].includes(document.activeElement.tagName)){e.preventDefault();gravar()}});
function rot(v){fetch('/rotulo?v='+v)}
let tv=null;function ver(v){document.getElementById('slv').textContent=v;clearTimeout(tv);tv=setTimeout(()=>fetch('/servo_ver?us='+v),150)}
async function def(t){const v=document.getElementById('sl').value;await fetch('/servo_def?tipo='+t+'&us='+v);sv()}
async function sv(){const d=await (await fetch('/servo')).json();document.getElementById('sv').textContent='fechado = '+d.fechado+' µs · aberto = '+d.aberto+' µs'}
function bd(id,on,txt){const e=document.getElementById(id);e.className='b '+(on?'on':'off');e.textContent=txt+(on?' ✓':' ✗')}
async function t(){try{const s=await (await fetch('/estado')).json();
 const m=document.getElementById('msg');m.textContent=s.msg;m.className=s.tipo;document.getElementById('sub').textContent=s.sub;
 const g=document.getElementById('grava');
 if(s.preparando){g.textContent='Prepare-se...';g.style.background='#b8860b'}
 else if(s.ouvindo){g.textContent='● BATA AGORA';g.style.background='#c0392b'}
 else{g.textContent='● Gravar (Espaço)';g.style.background='#1b7f3b'}
 let p='';for(let i=1;i<=3;i++){const f=s.fase!=='cadastro'||i<=s.cadastro_feito;const a=s.fase==='cadastro'&&i===s.cadastro_feito+1;p+='<div class="p '+(f?'f':(a?'a':''))+'">Cadastro '+i+(f?' ✓':'')+'</div>'}
 document.getElementById('passos').innerHTML=p;
 document.getElementById('pontos').innerHTML=Array.from({length:s.batidas},()=>'<div class="pt"></div>').join('');
 document.getElementById('nivel').style.width=Math.min(100,s.nivel/3)+'%';
 bd('bp',s.placa,'placa');bd('bm',s.mqtt,s.rede?'placa no broker (MQTT/TLS)':'broker MQTT');if(s.rede)document.getElementById('cservo').style.display='none';bd('ba',s.audio,'microfone');
 document.getElementById('s1').textContent=s.dono_ok+' / '+s.dono_n;document.getElementById('s2').textContent=s.intruso_ok+' / '+s.intruso_n;
 document.getElementById('s3').textContent=s.historico_n;document.getElementById('dl').textContent=s.delta;document.getElementById('th').textContent=s.theta;
 document.getElementById('h').innerHTML=s.historico.map(r=>'<tr><td>'+r.hora+'</td><td>'+r.participante+'</td><td>'+r.rotulo+'</td><td>'+r.n+'</td><td class="'+(r.resultado=='aceito'?'ok':'no')+'">'+r.resultado+'</td><td>'+(r.margem===null?'-':r.margem)+'</td><td>'+r.intervalos.join(' ')+'</td></tr>').join('');
 }catch(e){}setTimeout(t,300)}t();sv();
</script></html>""".replace("MESTRADO_CAB", TEXTO_CAB)


class Manip(BaseHTTPRequestHandler):
    def log_message(self, *a):                       # noqa: D401
        pass

    def _envia(self, corpo: bytes, tipo="text/html; charset=utf-8"):
        self.send_response(200); self.send_header("Content-Type", tipo); self.send_header("Cache-Control", "no-store"); self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):                                # noqa: N802
        if self.path.startswith("/estado"):
            with E.lock:
                h = E.historico
                d = {"msg": E.msg, "sub": E.sub, "tipo": E.tipo, "fase": E.fase, "cadastro_feito": len(E.execs),
                     "batidas": E.batidas_agora, "nivel": E.nivel, "historico": h[:40], "historico_n": len(h),
                     "dono_n": sum(1 for r in h if r["rotulo"] == "dono"), "dono_ok": sum(1 for r in h if r["rotulo"] == "dono" and r["resultado"] == "aceito"),
                     "intruso_n": sum(1 for r in h if r["rotulo"] == "intruso"), "intruso_ok": sum(1 for r in h if r["rotulo"] == "intruso" and r["resultado"] == "aceito"),
                     "ouvindo": E.ouvindo, "preparando": E.ouvindo and time.time() < E.escuta_inicio,
                     "placa": SERIAL is not None, "mqtt": bool(MQTT_OK[0]), "rede": bool(ARGS.placa_rede), "audio": E.audio_ok,
                     "delta": pr.DELTA_PADRAO, "theta": round(E.theta, 1)}
            return self._envia(json.dumps(d).encode(), "application/json")
        if self.path.startswith("/ouvir"):
            comecar_a_ouvir(); return self._envia(b"ok")
        if self.path.startswith("/rotulo"):
            E.rotulo = "intruso" if "intruso" in self.path else "dono"; return self._envia(b"ok")
        if self.path.startswith("/participante"):
            from urllib.parse import parse_qs, urlparse
            v = parse_qs(urlparse(self.path).query).get("v", ["P1"])[0][:24]
            E.participante = re.sub(r"[^A-Za-z0-9_.-]", "", v) or "P1"; return self._envia(b"ok")
        if self.path.startswith("/servo_ver"):
            us = int(re.search(r"us=(\d+)", self.path).group(1)); placa(("P%d\n" % max(500, min(2500, us))).encode()); return self._envia(b"ok")
        if self.path.startswith("/servo_def"):
            tipo = "aberto" if "tipo=aberto" in self.path else "fechado"
            servo_definir(tipo, int(re.search(r"us=(\d+)", self.path).group(1))); return self._envia(b"ok")
        if self.path.startswith("/servo"):
            return self._envia(json.dumps(SERVO).encode(), "application/json")
        if self.path.startswith("/reiniciar"):
            if ARGS.placa_rede and SERIAL:
                SERIAL.write(b"z")                   # apaga o padrao guardado na placa
            with E.lock:
                E.fase, E.execs, E.padrao, E.k, E.theta, E.rejeicoes = "cadastro", [], None, None, THETA_INICIAL, 0
                E.msg, E.sub, E.tipo = "Cadastro 1 de 3: bata o ritmo secreto.", "Bata de 4 a 16 vezes e pare. Passando 1,5 s sem bater, a rodada termina.", "espera"
            return self._envia(b"ok")
        if self.path.startswith("/desbloquear"):
            with E.lock:
                if E.fase == "bloqueada":
                    E.fase, E.rejeicoes = "pronto", 0; E.msg, E.sub, E.tipo = "Desbloqueada.", "Bata o ritmo para abrir.", "espera"; publicar_estado("trancada")
                    if ARGS.placa_rede and SERIAL:
                        SERIAL.write(b"a")           # na placa, o comando abrir (origem serial) encerra o bloqueio
            return self._envia(b"ok")
        return self._envia(PAGINA.encode("utf-8"))


def main():
    global ARGS, SERIAL, MQTT
    p = argparse.ArgumentParser()
    p.add_argument("--porta", default="COM5"); p.add_argument("--sem-placa", action="store_true"); p.add_argument("--sem-mqtt", action="store_true")
    p.add_argument("--placa-rede", action="store_true", help="firmware completo na placa: ela decide e publica por MQTT/TLS")
    ARGS = p.parse_args()
    os.makedirs(os.path.join(RAIZ, "dados_pc"), exist_ok=True)
    try:
        SEQ[0] = max(int(time.time()), json.load(open(SEQ_ARQ, encoding="utf-8")).get("seq", 0))
    except (OSError, ValueError):
        SEQ[0] = int(time.time())
    if not ARGS.sem_placa:
        import serial
        s = serial.Serial(); s.port, s.baudrate, s.dtr, s.rts, s.timeout = ARGS.porta, 460800 if ARGS.placa_rede else 115200, False, False, 0.2
        s.open(); SERIAL = s; time.sleep(1.0)
        if ARGS.placa_rede:
            import queue
            global RES_FILA
            RES_FILA = queue.Queue()
            threading.Thread(target=leitor_serial, daemon=True).start()
            s.write(b"z"); time.sleep(0.3); s.write(b"r")      # apaga o padrao antigo (novo cadastro) e mostra o estado da rede

            def vigia_rede():                                  # pergunta o estado da rede a placa de tempos em tempos
                while True:
                    time.sleep(8.0)
                    if not E.ouvindo:
                        try:
                            s.write(b"r")
                        except Exception:                      # noqa: BLE001
                            pass
            threading.Thread(target=vigia_rede, daemon=True).start()
            print("placa (firmware completo, modo rede):", ARGS.porta, flush=True)
        else:
            servo_carregar(); servo_enviar(); print("placa:", ARGS.porta, SERVO, flush=True)
    if not ARGS.sem_mqtt and not ARGS.placa_rede:
        MQTT = conectar_mqtt(); time.sleep(1.5); publicar_estado("trancada"); print("mqtt: conectado", flush=True)
    threading.Thread(target=laco_audio, daemon=True).start()
    print("Abra http://localhost:8800   (Ctrl+C para sair)", flush=True)
    print("registro:", LOG, WAV, flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8800), Manip).serve_forever()


if __name__ == "__main__":
    main()
