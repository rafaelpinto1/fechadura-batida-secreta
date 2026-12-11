"""Compila e grava firmware/fechadura SEM o arduino-cli (bloqueado pelo Smart App Control do Windows por nao ser assinado).

Usa direto o compilador e o esptool do pacote esp32 3.3.13 (assinados) e o cache deixado pela ultima compilacao feita com o
arduino-cli (nucleo e bibliotecas ja compilados, e os comandos de compile_commands.json). So os arquivos do sketch sao
recompilados. Se o cache nao existir, compile uma vez com o arduino-cli em outra maquina ou com a Arduino IDE.

Uso:  py compilar_sem_cli.py            (so compila)
      py compilar_sem_cli.py --porta COM6   (compila e grava)
"""
import argparse, glob, json, os, shutil, subprocess, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
SKETCH = os.path.normpath(os.path.join(AQUI, "..", "firmware", "fechadura"))
LOCAL = os.environ["LOCALAPPDATA"]
PKG = os.path.join(LOCAL, "Arduino15", "packages", "esp32")
SDK = os.path.join(PKG, "tools", "esp32p4_es-libs", "3.3.13")
PLAT = os.path.join(PKG, "hardware", "esp32", "3.3.13")
GXX = os.path.join(PKG, "tools", "esp-rv32", "2610", "bin", "riscv32-esp-elf-g++.exe")
ESPTOOL = os.path.join(PKG, "tools", "esptool_py", "5.3.1", "esptool.exe")
TAM_MAX = 1310720


def achar_cache():
    for d in glob.glob(os.path.join(LOCAL, "arduino", "sketches", "*")):
        try:
            o = json.load(open(os.path.join(d, "build.options.json"), encoding="utf-8"))
        except OSError:
            continue
        if os.path.normcase(os.path.normpath(o.get("sketchLocation", ""))) == os.path.normcase(SKETCH):
            return d
    sys.exit("cache da compilacao anterior nao encontrado")


def rodar(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", **kw)
    if r.returncode:
        print(r.stdout[-3000:]); print(r.stderr[-6000:]); sys.exit("FALHOU: " + os.path.basename(cmd[0]))
    return r


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--porta"); ap.add_argument("--nucleo", default="")
    a = ap.parse_args()
    B = achar_cache(); S = os.path.join(B, "sketch")
    cc = json.load(open(os.path.join(B, "compile_commands.json"), encoding="utf-8"))
    modelo = next(x for x in cc if x["file"].endswith("nucleo.cpp") and "sketch" in x["file"])["arguments"]
    i_src = next(i for i, v in enumerate(modelo) if v.endswith("nucleo.cpp")); i_out = modelo.index("-o") + 1

    # 1. fontes -> pasta do cache (o .ino vira .ino.cpp com o Arduino.h na frente)
    for f in os.listdir(SKETCH):
        if f.endswith((".cpp", ".h")):
            shutil.copy2(os.path.join(SKETCH, f), os.path.join(S, f))
    ino = open(os.path.join(SKETCH, "fechadura.ino"), encoding="utf-8").read()
    open(os.path.join(S, "fechadura.ino.cpp"), "w", encoding="utf-8", newline="\n").write('#include <Arduino.h>\n#line 1 "fechadura.ino"\n' + ino)

    # 2. compila cada arquivo do sketch
    objs = []
    for f in sorted(os.listdir(S)):
        if not f.endswith(".cpp"):
            continue
        cmd = list(modelo); cmd[0] = GXX; cmd[i_src] = os.path.join(S, f); cmd[i_out] = os.path.join(S, f + ".o"); saida = cmd[i_out]
        # Nesta maquina o caminho que o g++ monta para os cabecalhos da variante sem RTTI passa de 260 caracteres; da-se o curto.
        cmd[1:1] = ["-isystem", os.path.join(os.path.dirname(os.path.dirname(GXX)), "riscv32-esp-elf", "include", "c++", "14.4.0",
                                             "riscv32-esp-elf", "rv32imafc_zicsr", "ilp32f", "no-rtti")]
        if "-w" in cmd:
            cmd[cmd.index("-w")] = "-Wall"                      # mostra avisos do nosso codigo
        r = rodar(cmd)
        av = [l for l in r.stderr.splitlines() if "warning" in l]
        print(f"ok {f}" + (f"  ({len(av)} avisos)" if av else ""), flush=True)
        for l in av[:6]:
            print("   ", l[-200:])
        objs.append(saida)

    # 3. liga (receita recipe.c.combine.pattern do platform.txt)
    libs = glob.glob(os.path.join(B, "libraries", "*", "*.o"))
    nucleos = sorted(glob.glob(os.path.join(LOCAL, "arduino", "cores", "esp32_esp32_esp32p4_*", "core.a")),
                     key=lambda p: os.path.getmtime(os.path.join(os.path.dirname(p), ".last-used")))
    nucleo = a.nucleo or nucleos[-1]
    elf = os.path.join(B, "fechadura.ino.elf")
    link = [GXX, f"-Wl,--Map={B}/fechadura.ino.map", f"-L{SDK}/lib", f"-L{SDK}/ld", f"-L{SDK}/qio_qspi",
            "-Wl,--wrap=esp_panic_handler", "-Wl,--wrap=esp_bt_mem_release", "-Wl,--wrap=esp_bt_controller_mem_release",
            "-Wl,--wrap=_ZN4chip11DeviceLayer8Internal10ESP32Utils13InitWiFiStackEv", "-Wl,--wrap=_Z21esp_matter_mem_callocjj",
            "-Wl,--wrap=_Z22esp_matter_mem_reallocPvj", "-Wl,--wrap=_Z19esp_matter_mem_freePv",
            f"@{SDK}/flags/ld_flags", f"@{SDK}/flags/ld_scripts", "-Wl,--start-group", *objs, *libs, nucleo,
            f"@{SDK}/flags/ld_libs", "-Wl,--end-group", "-Wl,-EL", "-o", elf]
    rodar(link)
    print("ligado:", os.path.basename(nucleo and os.path.dirname(nucleo)), flush=True)

    # 4. imagem
    binf = os.path.join(B, "fechadura.ino.bin")
    rodar([ESPTOOL, "--chip", "esp32p4", "elf2image", "--flash-mode", "dio", "--flash-freq", "80m", "--flash-size", "4MB",
           "--elf-sha256-offset", "0xb0", "-o", binf, elf])
    tam = os.path.getsize(binf)
    print(f"imagem: {tam} bytes ({100 * tam / TAM_MAX:.0f}% de {TAM_MAX})", flush=True)
    if tam > TAM_MAX:
        sys.exit("imagem maior que a particao")

    # 5. grava
    if a.porta:
        r = subprocess.run([ESPTOOL, "--chip", "esp32p4", "--port", a.porta, "--baud", "460800", "--before", "default-reset",
                            "--after", "hard-reset", "write-flash", "-z", "--flash-mode", "keep", "--flash-freq", "keep",
                            "--flash-size", "keep", "0x2000", os.path.join(B, "fechadura.ino.bootloader.bin"),
                            "0x8000", os.path.join(B, "fechadura.ino.partitions.bin"),
                            "0xe000", os.path.join(PLAT, "tools", "partitions", "boot_app0.bin"), "0x10000", binf],
                           capture_output=True, text=True, errors="replace")
        print(r.stdout[-900:]); print(r.stderr[-900:])
        if r.returncode:
            sys.exit("gravacao falhou")
        print("GRAVADO em", a.porta)


if __name__ == "__main__":
    main()
