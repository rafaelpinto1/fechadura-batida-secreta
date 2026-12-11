"""Compila o texto (artigo = P2 de Topicos IoT) e mantem as duas pastas iguais.

Fonte unica: esta pasta (Publicacoes/Tentativas/Fechadura por batida secreta/Texto).
Espelho:     Topicos IoT/Trabalho/Projeto - Fechadura Inteligente/P2 (copia de fontes, figuras e PDF).

Uso:  python compilar.py            (gera figuras, compila com pdflatex + bibtex e espelha)
      python compilar.py --so-espelhar
Nunca edite os arquivos do espelho: eles sao sobrescritos a cada execucao.
"""
import os
import shutil
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
ESPELHO = os.path.normpath(os.path.join(AQUI, "..", "..", "..", "..", "Topicos IoT", "Trabalho", "Projeto - Fechadura Inteligente", "P2"))
MIKTEX = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "MiKTeX", "miktex", "bin", "x64")
COPIAR = ["main.tex", "referencias.bib", "sbc-template.sty", "sbc.bst", "fig_sinal.png", "foto_prototipo.jpg", "tela_painel.png", "tela_batidas.png", "tela_painel_rec.png", "tela_batidas_rec.png"]          # so fontes, figuras e PDF: os scripts usam caminhos relativos a esta pasta
PDF_NOME = "P2_RafaelPinto.pdf"


def run(cmd):
    env = dict(os.environ)
    env["PATH"] = MIKTEX + os.pathsep + env.get("PATH", "")
    r = subprocess.run(cmd, cwd=AQUI, env=env, capture_output=True, text=True, errors="replace")
    return r.returncode


def compilar():
    if os.path.exists(os.path.join(AQUI, "gerar_figuras.py")):
        subprocess.run([sys.executable, "gerar_figuras.py"], cwd=AQUI, check=True)
    for passo in (["pdflatex", "-interaction=nonstopmode", "main.tex"], ["bibtex", "main"],
                  ["pdflatex", "-interaction=nonstopmode", "main.tex"], ["pdflatex", "-interaction=nonstopmode", "main.tex"]):
        run(passo)
    log = open(os.path.join(AQUI, "main.log"), encoding="latin-1").read()
    paginas = [l for l in log.splitlines() if l.startswith("Output written")]
    erros = [l for l in log.splitlines() if l.startswith("! ")]
    indef = [l for l in log.splitlines() if "undefined" in l.lower() and ("Citation" in l or "Reference" in l)]
    print(paginas[-1] if paginas else "PDF NAO GERADO")
    print(f"erros: {len(erros)} | citacoes/referencias indefinidas: {len(indef)} | overfull: {log.count('Overfull')}")
    for l in erros[:5] + indef[:5]:
        print("  ", l)
    shutil.copy2(os.path.join(AQUI, "main.pdf"), os.path.join(AQUI, PDF_NOME))


def espelhar():
    if not os.path.isdir(ESPELHO):  # copia publica: so espelha se a pasta da disciplina existir
        return
    for f in COPIAR + [PDF_NOME]:
        src = os.path.join(AQUI, f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(ESPELHO, f))
    with open(os.path.join(ESPELHO, "LEIAME.md"), "w", encoding="utf-8") as fh:
        fh.write("# P2 de Topicos IoT = artigo da fechadura por batida (mesmo trabalho)\n\n"
                 "**Nao edite aqui.** A fonte unica do texto fica em "
                 "[`Publicacoes/Tentativas/Fechadura por batida secreta/Texto/`](../../../../Publicacoes/Tentativas/Fechadura%20por%20batida%20secreta/Texto/). "
                 "Esta pasta e um espelho, sobrescrito a cada `python compilar.py` rodado la.\n\n"
                 f"- `{PDF_NOME}`: PDF atual do texto (o que vai para a Helga em 10/12/2026).\n"
                 "- `main.tex`, `referencias.bib`, figuras: copias da fonte.\n"
                 "- Estado em 10/12/2026: prototipo parcial (placa ESP32-P4 na rede; batidas pelo microfone do computador), com fotos e testes no texto. Falta o link do GitHub e do video.\n"
                 "- O que falta para publicar: ver `Publicacoes/Tentativas/Fechadura por batida secreta/O que falta - P2 e artigo.md`.\n")
    print("espelho atualizado:", ESPELHO)


if __name__ == "__main__":
    if "--so-espelhar" not in sys.argv:
        compilar()
    espelhar()
