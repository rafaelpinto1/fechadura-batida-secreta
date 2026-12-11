"""Prepara os segredos e arquivos de configuracao do servidor (PROTOCOLO.md, Secao 8.2).

Uso:
    py preparar.py --servidor <IP ou nome do computador na rede> [--portas porta1,porta2] [--usuarios morador,familiar]
                   [--renovar]

Gera (nenhum destes arquivos vai para o git; ver ../.gitignore):
    .env                          senha do banco e fuso
    certs/ca.crt, ca.key          autoridade certificadora propria (ECDSA P-256, 10 anos)
    certs/servidor.crt, .key      certificado do servidor (ECDSA P-256, 825 dias)
    mosquitto/senhas, acl         usuarios do broker (hash PBKDF2 do mosquitto_passwd) e permissoes por topico
    nodered/segredos/chaves.json  chave HMAC de cada porta
    nodered/flows_cred.json       credencial do Node-RED no broker
    postgres/02_usuarios.sql      usuarios do painel (hash scrypt) e portas
    saida/config_<id>.h           trecho do config.h do firmware
    saida/senhas_iniciais.txt     senhas do painel geradas, para o dono anotar e apagar

Rodar de novo NAO troca segredos que ja existem (o certificado do servidor so e refeito se os nomes mudarem ou se
faltarem menos de 30 dias para vencer). --renovar troca tudo: o firmware precisa ser regravado com o novo config_<id>.h
e o banco precisa receber a nova senha (local\\criar_banco.ps1 faz isso; no Docker, apague o volume do banco).

Depende do pacote "cryptography" (so para o certificado). O resto usa a biblioteca padrao.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import ipaddress
import json
import os
import re
import secrets
import sys
from pathlib import Path

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
except ImportError:  # pragma: no cover
    sys.exit("Falta o pacote 'cryptography': py -m pip install cryptography")

AQUI = Path(__file__).resolve().parent
RE_ID_PORTA = re.compile(r"[a-z0-9_-]{1,24}")
RE_USUARIO = re.compile(r"[a-z0-9_.-]{1,24}")
PAPEIS = ("morador", "familiar")
ALFABETO_SENHA = "abcdefghijkmnpqrstuvwxyzACDEFGHJKLMNPQRTUVWXYZ2346789"  # sem caracteres parecidos (0/O, 1/l/I...)
FUSO_PADRAO = "America/Sao_Paulo"
SCRYPT = {"n": 16384, "r": 8, "p": 1, "sal": 16, "saida": 32}
PBKDF2 = {"iteracoes": 101, "sal": 12, "saida": 64}   # formato $7$ do mosquitto_passwd (PBKDF2-HMAC-SHA512)


# ---------------------------------------------------------------------------------------------------------------------
# Hashes
# ---------------------------------------------------------------------------------------------------------------------
def hash_scrypt(senha: str) -> str:
    """scrypt$16384$8$1$<sal base64>$<hash base64> (Secao 8.2)."""
    sal = secrets.token_bytes(SCRYPT["sal"])
    h = hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=SCRYPT["n"], r=SCRYPT["r"], p=SCRYPT["p"],
                       dklen=SCRYPT["saida"], maxmem=64 * 1024 * 1024)
    return "scrypt${n}${r}${p}${sal}${h}".format(
        n=SCRYPT["n"], r=SCRYPT["r"], p=SCRYPT["p"], sal=base64.b64encode(sal).decode(), h=base64.b64encode(h).decode())


def hash_mosquitto(senha: str) -> str:
    """$7$101$<sal base64>$<hash base64>: PBKDF2-HMAC-SHA512, como o mosquitto_passwd 2.x grava."""
    sal = secrets.token_bytes(PBKDF2["sal"])
    h = hashlib.pbkdf2_hmac("sha512", senha.encode("utf-8"), sal, PBKDF2["iteracoes"], PBKDF2["saida"])
    return f"$7${PBKDF2['iteracoes']}${base64.b64encode(sal).decode()}${base64.b64encode(h).decode()}"


def gerar_senha(tamanho: int = 16) -> str:
    return "".join(secrets.choice(ALFABETO_SENHA) for _ in range(tamanho))


# ---------------------------------------------------------------------------------------------------------------------
# Arquivos
# ---------------------------------------------------------------------------------------------------------------------
def escrever(caminho: Path, texto: str | bytes, privado: bool = False) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(texto, str):
        caminho.write_bytes(texto.replace("\r\n", "\n").encode("utf-8"))
    else:
        caminho.write_bytes(texto)
    if privado:
        try:
            os.chmod(caminho, 0o600)
        except OSError:
            pass


def ler_texto(caminho: Path) -> str | None:
    return caminho.read_text(encoding="utf-8") if caminho.is_file() else None


def ler_json(caminho: Path) -> dict:
    texto = ler_texto(caminho)
    if not texto:
        return {}
    try:
        dados = json.loads(texto)
    except ValueError:
        return {}
    return dados if isinstance(dados, dict) else {}


def ler_env(caminho: Path) -> dict[str, str]:
    saida: dict[str, str] = {}
    for linha in (ler_texto(caminho) or "").splitlines():
        if "=" in linha and not linha.lstrip().startswith("#"):
            k, v = linha.split("=", 1)
            saida[k.strip()] = v.strip()
    return saida


# ---------------------------------------------------------------------------------------------------------------------
# Certificados
# ---------------------------------------------------------------------------------------------------------------------
def _agora() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def criar_ca() -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    chave = ec.generate_private_key(ec.SECP256R1())
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Fechadura - autoridade certificadora propria"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Fechadura por batida secreta")])
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chave.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(_agora() - dt.timedelta(minutes=5)).not_valid_after(_agora() + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False,
                                         key_encipherment=False, data_encipherment=False, key_agreement=False,
                                         encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(chave.public_key()), critical=False)
            .sign(chave, hashes.SHA256()))
    return cert, chave


def nomes_alternativos(servidor: str) -> list[x509.GeneralName]:
    """DNS:mosquitto, DNS:nodered, DNS:localhost, IP:127.0.0.1, o valor de --servidor como DNS e, se for IP, como IP."""
    nomes: list[x509.GeneralName] = [x509.DNSName("mosquitto"), x509.DNSName("nodered"), x509.DNSName("localhost"),
                                     x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    if servidor not in ("mosquitto", "nodered", "localhost"):
        nomes.append(x509.DNSName(servidor))
    try:
        ip = ipaddress.ip_address(servidor)
    except ValueError:
        ip = None
    if ip is not None and ip != ipaddress.ip_address("127.0.0.1"):
        nomes.append(x509.IPAddress(ip))
    return nomes


def criar_certificado_servidor(servidor: str, ca: x509.Certificate, ca_chave) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    chave = ec.generate_private_key(ec.SECP256R1())
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, servidor[:64] or "servidor")])
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(ca.subject).public_key(chave.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(_agora() - dt.timedelta(minutes=5)).not_valid_after(_agora() + dt.timedelta(days=825))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=False, crl_sign=False, content_commitment=False,
                                         key_encipherment=False, data_encipherment=False, key_agreement=False,
                                         encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectAlternativeName(nomes_alternativos(servidor)), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(chave.public_key()), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False)
            .sign(ca_chave, hashes.SHA256()))
    return cert, chave


def pem_cert(cert: x509.Certificate) -> bytes:
    return cert.public_bytes(serialization.Encoding.PEM)


def pem_chave(chave) -> bytes:
    return chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def certificado_serve(cert_pem: bytes, servidor: str, ca: x509.Certificate) -> bool:
    """O certificado existente ainda serve? Mesmos nomes, assinado por esta CA e com mais de 30 dias de validade."""
    try:
        cert = x509.load_pem_x509_certificate(cert_pem)
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        atual = {(type(n).__name__, str(n.value)) for n in san}
        previsto = {(type(n).__name__, str(n.value)) for n in nomes_alternativos(servidor)}
        if atual != previsto:
            return False
        if cert.issuer != ca.subject:
            return False
        ca.public_key().verify(cert.signature, cert.tbs_certificate_bytes, ec.ECDSA(cert.signature_hash_algorithm))
        return cert.not_valid_after_utc - _agora() > dt.timedelta(days=30)
    except Exception:
        return False


# ---------------------------------------------------------------------------------------------------------------------
# Programa
# ---------------------------------------------------------------------------------------------------------------------
def lista_ids(texto: str, regex: re.Pattern, o_que: str) -> list[str]:
    itens = [x.strip() for x in texto.split(",") if x.strip()]
    if not itens:
        sys.exit(f"Informe pelo menos um valor para {o_que}.")
    for x in itens:
        if not regex.fullmatch(x):
            sys.exit(f"{o_que} invalido: {x!r} (use {regex.pattern})")
    if len(set(itens)) != len(itens):
        sys.exit(f"{o_que}: ha valores repetidos")
    return itens


def separar_usuarios(texto: str) -> list[tuple[str, str]]:
    """'morador,familiar,ana:familiar' -> [(nome, papel)]. Sem ':', o papel e o proprio nome se for um papel; senao familiar."""
    saida = []
    nomes = []
    for item in [x.strip() for x in texto.split(",") if x.strip()]:
        nome, _, papel = item.partition(":")
        papel = papel or (nome if nome in PAPEIS else "familiar")
        if not RE_USUARIO.fullmatch(nome):
            sys.exit(f"usuario invalido: {nome!r} (use {RE_USUARIO.pattern})")
        if papel not in PAPEIS:
            sys.exit(f"papel invalido para {nome}: {papel!r} (use {' ou '.join(PAPEIS)})")
        nomes.append(nome)
        saida.append((nome, papel))
    if not saida:
        sys.exit("Informe pelo menos um usuario do painel.")
    if len(set(nomes)) != len(nomes):
        sys.exit("usuarios: ha nomes repetidos")
    return saida


def gerar_acl(portas: list[str]) -> str:
    linhas = ["# Gerado por preparar.py. Nao edite a mao.", "user nodered",
              "topic read casa/porta/+/evento", "topic read casa/porta/+/estado", "topic read casa/porta/+/telemetria",
              "topic write casa/porta/+/comando", ""]
    for p in portas:
        linhas += [f"user {p}", f"topic write casa/porta/{p}/evento", f"topic write casa/porta/{p}/estado",
                   f"topic write casa/porta/{p}/telemetria", f"topic read casa/porta/{p}/comando", ""]
    return "\n".join(linhas)


def sql_texto(valor: str) -> str:
    return "'" + valor.replace("'", "''") + "'"


def gerar_sql(usuarios: list[tuple[str, str, str]], portas: list[str]) -> str:
    linhas = ["-- Gerado por preparar.py. Nao vai para o git.",
              "-- Os usuarios do painel e as portas. Pode ser executado de novo: atualiza o papel e o hash.",
              "INSERT INTO usuario (nome, papel, senha_hash) VALUES"]
    linhas.append(",\n".join(f"  ({sql_texto(n)}, {sql_texto(p)}, {sql_texto(h)})" for n, p, h in usuarios))
    linhas.append("ON CONFLICT (nome) DO UPDATE SET papel = EXCLUDED.papel, senha_hash = EXCLUDED.senha_hash;")
    linhas.append("")
    linhas.append("INSERT INTO porta (id, descricao) VALUES")
    linhas.append(",\n".join(f"  ({sql_texto(p)}, {sql_texto('Porta ' + p)})" for p in portas))
    linhas.append("ON CONFLICT (id) DO NOTHING;")
    return "\n".join(linhas) + "\n"


RE_LINHA_USUARIO = re.compile(r"\(\s*'([a-z0-9_.-]{1,24})'\s*,\s*'(morador|familiar)'\s*,\s*'(scrypt\$[A-Za-z0-9+/=$]+)'\s*\)")
RE_DEFINE = r'#define\s+{nome}\s+"([^"]*)"'


def ler_senha_porta(saida: Path, id_porta: str) -> str | None:
    texto = ler_texto(saida / f"config_{id_porta}.h")
    if not texto:
        return None
    m = re.search(RE_DEFINE.format(nome="MQTT_SENHA"), texto)
    return m.group(1) if m else None


def gerar_config_h(id_porta: str, servidor: str, senha: str, chave_hex: str, ca_pem: str) -> str:
    """Trecho no formato de firmware/fechadura/config.example.h (CHAVE_HMAC_HEX e CERT_CA_PEM como macros)."""
    barra = chr(92)
    linhas_ca = (" " + barra + "\n").join('  "' + linha + barra + 'n"' for linha in ca_pem.strip().splitlines())
    return (
        f"// Gerado por servidor/preparar.py para a porta '{id_porta}'. NAO versione este trecho: tem segredos.\n"
        "// Copie estes macros para firmware/fechadura/config.h e regrave a placa.\n"
        f'#define ID_PORTA          "{id_porta}"\n'
        f'#define MQTT_SERVIDOR     "{servidor}"\n'
        "#define MQTT_PORTA        8883\n"
        "#define MQTT_USUARIO      ID_PORTA\n"
        f'#define MQTT_SENHA        "{senha}"\n'
        f'#define CHAVE_HMAC_HEX    "{chave_hex}"\n'
        "#define CERT_CA_PEM " + barra + "\n" + linhas_ca + "\n"
    )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--servidor", required=True, help="IP ou nome do computador na rede (o que a porta usa para chegar ao broker)")
    ap.add_argument("--portas", default="porta1", help="ids das portas, separados por virgula (padrao: porta1)")
    ap.add_argument("--usuarios", default="morador,familiar",
                    help="usuarios do painel; 'nome' ou 'nome:papel' (papel: morador ou familiar). Padrao: morador,familiar")
    ap.add_argument("--renovar", action="store_true", help="troca todos os segredos (chaves, senhas, certificados)")
    ap.add_argument("--fuso", default=None, help=f"fuso do .env (padrao: o que ja estiver no .env ou {FUSO_PADRAO})")
    args = ap.parse_args()

    servidor = args.servidor.strip()
    if not servidor or not re.fullmatch(r"[A-Za-z0-9._:-]{1,253}", servidor):
        sys.exit("--servidor invalido: use um IP ou um nome (letras, numeros, ponto, hifen)")
    portas = lista_ids(args.portas, RE_ID_PORTA, "portas")
    usuarios_pedidos = separar_usuarios(args.usuarios)
    renovar = args.renovar

    env_c = AQUI / ".env"
    certs = AQUI / "certs"
    cred_c = AQUI / "nodered" / "flows_cred.json"
    chaves_c = AQUI / "nodered" / "segredos" / "chaves.json"
    sql_c = AQUI / "postgres" / "02_usuarios.sql"
    saida = AQUI / "saida"
    avisos: list[str] = []

    # .env ---------------------------------------------------------------------------------------------------------
    env = {} if renovar else ler_env(env_c)
    novo_env = not env_c.is_file() or renovar
    env.setdefault("POSTGRES_DB", "fechadura")
    env.setdefault("POSTGRES_USER", "fechadura")
    env.setdefault("POSTGRES_PASSWORD", gerar_senha(32))
    env["FUSO"] = args.fuso or env.get("FUSO") or FUSO_PADRAO
    escrever(env_c, "".join(f"{k}={env[k]}\n" for k in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "FUSO")), privado=True)
    if renovar and env_c.is_file():
        avisos.append("A senha do banco mudou. Banco ja criado: rode local\\criar_banco.ps1 (faz ALTER ROLE) ou, no Docker, apague o volume 'pgdata'.")

    # Autoridade e certificado do servidor -------------------------------------------------------------------------
    ca_crt, ca_key = certs / "ca.crt", certs / "ca.key"
    ca = ca_chave = None
    if not renovar and ca_crt.is_file() and ca_key.is_file():
        ca = x509.load_pem_x509_certificate(ca_crt.read_bytes())
        ca_chave = serialization.load_pem_private_key(ca_key.read_bytes(), password=None)
        if ca.not_valid_after_utc - _agora() < dt.timedelta(days=30):
            ca = None
    if ca is None:
        ca, ca_chave = criar_ca()
        escrever(ca_crt, pem_cert(ca))
        escrever(ca_key, pem_chave(ca_chave), privado=True)
        avisos.append("Autoridade certificadora nova: regrave o firmware de todas as portas com o novo config_<id>.h.")
    srv_crt, srv_key = certs / "servidor.crt", certs / "servidor.key"
    if renovar or not (srv_crt.is_file() and srv_key.is_file()) or not certificado_serve(srv_crt.read_bytes(), servidor, ca):
        cert, chave = criar_certificado_servidor(servidor, ca, ca_chave)
        escrever(srv_crt, pem_cert(cert))
        escrever(srv_key, pem_chave(chave), privado=True)
        print("Certificado do servidor gerado para:", ", ".join(str(n.value) for n in nomes_alternativos(servidor)))
    ca_pem = ca_crt.read_text(encoding="utf-8")

    # Chaves HMAC das portas ---------------------------------------------------------------------------------------
    chaves_antigas = {} if renovar else ler_json(chaves_c)
    chaves = {}
    for p in portas:
        c = chaves_antigas.get(p)
        chaves[p] = c if isinstance(c, str) and re.fullmatch(r"[0-9a-f]{64}", c) else secrets.token_hex(32)
    escrever(chaves_c, json.dumps(chaves, indent=2) + "\n", privado=True)

    # Senhas do broker ---------------------------------------------------------------------------------------------
    cred_antiga = {} if renovar else ler_json(cred_c).get("mqtt_broker_fechadura", {})
    senha_nodered = cred_antiga.get("password") if isinstance(cred_antiga.get("password"), str) else gerar_senha(32)
    escrever(cred_c, json.dumps({"mqtt_broker_fechadura": {"user": "nodered", "password": senha_nodered}}, indent=2) + "\n", privado=True)
    senhas_portas = {}
    for p in portas:
        senhas_portas[p] = (None if renovar else ler_senha_porta(saida, p)) or gerar_senha(32)
    linhas = [f"nodered:{hash_mosquitto(senha_nodered)}"] + [f"{p}:{hash_mosquitto(senhas_portas[p])}" for p in portas]
    escrever(AQUI / "mosquitto" / "senhas", "\n".join(linhas) + "\n", privado=True)
    escrever(AQUI / "mosquitto" / "acl", gerar_acl(portas))

    # Usuarios do painel -------------------------------------------------------------------------------------------
    antigos = {} if renovar else {m.group(1): (m.group(2), m.group(3)) for m in RE_LINHA_USUARIO.finditer(ler_texto(sql_c) or "")}
    usuarios_sql = []
    novas_senhas: list[tuple[str, str]] = []
    for nome, papel in usuarios_pedidos:
        if nome in antigos:
            usuarios_sql.append((nome, papel, antigos[nome][1]))
        else:
            senha = gerar_senha(16)
            novas_senhas.append((nome, senha))
            usuarios_sql.append((nome, papel, hash_scrypt(senha)))
    escrever(sql_c, gerar_sql(usuarios_sql, portas), privado=True)

    # Saida --------------------------------------------------------------------------------------------------------
    for p in portas:
        escrever(saida / f"config_{p}.h", gerar_config_h(p, servidor, senhas_portas[p], chaves[p], ca_pem), privado=True)
    senhas_c = saida / "senhas_iniciais.txt"
    if novas_senhas or renovar or not senhas_c.is_file():
        corpo = "" if renovar else (ler_texto(senhas_c) or "")
        if novas_senhas:
            if not corpo.strip():
                corpo = ("Senhas do painel (https://<servidor>:1880/painel). Anote num lugar seguro e APAGUE este arquivo.\n"
                         "O servidor guarda so o hash: se perder a senha, rode 'py preparar.py --renovar' ou gere outro usuario.\n\n")
            corpo += "".join(f"{n}: {s}\n" for n, s in novas_senhas)
        escrever(senhas_c, corpo, privado=True)

    print("\nPronto. Arquivos em", AQUI)
    print("  portas:", ", ".join(portas), "| usuarios do painel:", ", ".join(n for n, _ in usuarios_pedidos))
    if novas_senhas:
        print("  senhas novas do painel gravadas em saida/senhas_iniciais.txt (anote e apague o arquivo)")
    else:
        print("  nenhum usuario novo: as senhas do painel continuam as mesmas")
    for a in avisos:
        print("ATENCAO:", a)
    if novo_env:
        print("Proximo passo: Docker -> 'docker compose up -d --build'; sem Docker -> pasta local\\ (ver LEIAME.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
