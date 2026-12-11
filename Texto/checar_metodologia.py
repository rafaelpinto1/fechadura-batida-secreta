"""Conferencia mecanica do main.tex pelas regras de escrita de Metodologia Cientifica (mc-06) e pelos comentarios das professoras.
Uso: python checar_metodologia.py main.tex referencias.bib
Lista: frases por paragrafo (regra: pelo menos 3), frases longas, paragrafos sem citacao na Introducao e no Estado da Arte,
siglas e quantas vezes aparecem, floats chamados antes de aparecer, termos a evitar, citacoes x referencias.
"""
import io
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
src = open(sys.argv[1], encoding="utf-8").read()
corpo = src[src.index("\\section{Introdução}"):src.index("\\begingroup\\footnotesize")]
linhas = corpo.split("\n")

# ---------------- paragrafos de prosa
paras, secao, dentro = [], "", False
for i, l in enumerate(linhas):
    t = l.strip()
    if t.startswith("\\section") or t.startswith("\\subsection"):
        secao = re.sub(r"\\(sub)?section\*?\{(.*)\}", r"\2", t)
        continue
    if t.startswith("\\begin{"):
        dentro = True
    if t.startswith("\\end{"):
        dentro = False
        continue
    if dentro or not t or t.startswith("%") or t.startswith("\\label") or t.startswith("\\"):
        continue
    paras.append((secao, t))


def limpa(t):
    t = re.sub(r"\\cite\{[^}]*\}", "[CIT]", t)
    t = re.sub(r"\\(textit|textbf|texttt|textsc|mathbf)\{([^}]*)\}", r"\2", t)
    t = re.sub(r"\\ref\{[^}]*\}", "N", t)
    t = t.replace("~", " ").replace("\\%", "%").replace("``", '"').replace("''", '"')
    t = re.sub(r"\$[^$]*\$", "X", t)
    return t


def frases(t):
    t = limpa(t)
    t = re.sub(r"(\d)\.(\d)", r"\1\2", t)                       # 1.213 -> 1213
    t = t.replace("et al.", "et al").replace("nº ", "n ")
    return [f.strip() for f in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ú(])", t) if f.strip()]


print("=== FRASES POR PARAGRAFO (regra: pelo menos 3) e frases com mais de 40 palavras")
for sec, t in paras:
    fs = frases(t)
    longas = [(len(f.split()), f[:70]) for f in fs if len(f.split()) > 40]
    marca = "  <-- MENOS DE 3" if len(fs) < 3 else ""
    cit = "" if "[CIT]" in limpa(t) else " (sem citação)"
    print(f"[{sec[:28]:28s}] {len(fs)} frases, {len(limpa(t).split()):3d} palavras{cit}{marca} | {limpa(t)[:60]}")
    for n, f in longas:
        print(f"      frase longa ({n} palavras): {f}...")

# ---------------- siglas
print("\n=== SIGLAS (regra: abrir no primeiro uso; menos de 3 usos, avaliar tirar)")
txt = limpa(corpo)
for sg in sorted(set(re.findall(r"\b[A-Z][A-Z0-9]{1,6}\b", txt))):
    if sg in ("OU", "E", "A", "O", "N", "X", "CIT", "IA", "CC", "BY", "RJ", "PPCIC", "CEFET"):
        continue
    print(f"  {sg:8s} {len(re.findall(r'\b' + sg + r'\b', txt)):3d} usos")

# ---------------- floats: chamada antes do ambiente
print("\n=== FLOATS: a chamada (ref) vem antes do ambiente no fonte?")
for m in re.finditer(r"\\label\{((fig|tab|alg):[^}]*)\}", corpo):
    rot = m.group(1)
    pos_amb = corpo.rfind("\\begin{", 0, m.start())
    refs = [r.start() for r in re.finditer(r"\\ref\{" + re.escape(rot) + r"\}", corpo)]
    ok = bool(refs) and min(refs) < pos_amb
    print(f"  {rot:18s} chamadas: {len(refs)} | primeira antes do ambiente: {'sim' if ok else 'NAO'}")

# ---------------- termos a evitar
print("\n=== TERMOS A EVITAR (intensidade, generalizacao, opiniao, coloquial, primeira pessoa)")
evitar = ["muito", "muita", "bastante", "extremamente", "sempre", "nunca", "claramente", "obviamente", "infelizmente", "felizmente", "todos sabem",
          "acho", "acredit", "na minha", "nossa", "nosso", "nós ", "devemos", "deve-se", "é importante", "vale ressaltar", "cabe destacar",
          "pressão", "bem ", "grande", "enorme", "pequeno", "simplesmente", "apenas", "fortemente", "pouco", "quase", "sobretudo"]
low = txt.lower()
for e in evitar:
    n = low.count(e)
    if n:
        ctx = [low[max(0, m.start() - 35):m.start() + 35].replace("\n", " ") for m in re.finditer(re.escape(e), low)][:4]
        print(f"  '{e}': {n} -> " + " | ".join(ctx))

# ---------------- citacoes x referencias
print("\n=== CITACOES NO TEXTO")
chaves = []
for m in re.finditer(r"\\cite\{([^}]*)\}", src):
    chaves += [k.strip() for k in m.group(1).split(",")]
print(f"  {len(set(chaves))} chaves distintas, {len(chaves)} citações: " + ", ".join(sorted(set(chaves))))
if len(sys.argv) > 2:
    bib = open(sys.argv[2], encoding="utf-8").read()
    faltam = [k for k in set(chaves) if ("{" + k + ",") not in bib]
    print("  chaves citadas que não estão no .bib:", faltam or "nenhuma")
