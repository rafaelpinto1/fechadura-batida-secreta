# Fechadura inteligente acessível por batida secreta

Fechadura de baixo custo para pessoas com deficiência visual: a porta abre com um ritmo de batidas combinado, a decisão é tomada no microcontrolador (ESP32) e cada tentativa é registrada por MQTT com TLS, com mensagens assinadas, num servidor com Mosquitto, Node-RED e PostgreSQL.

Trabalho da disciplina Tópicos Especiais em Aplicações Computacionais (IoT), Mestrado em Ciência da Computação (PPCIC), UFCI/RJ, 2026. Autor: Rafael Pinto.

- **Apresentação (página do GitHub Pages):** https://rafaelpinto1.github.io/fechadura-batida-secreta/
- **Vídeo do trabalho:** https://youtu.be/1vaL_Ba0smw
- **Página de apresentação (com os vídeos):** pasta [`docs/`](docs/index.html), publicada pelo GitHub Pages.
- **Artigo (10 páginas):** [`Texto/P2_RafaelPinto.pdf`](Texto/P2_RafaelPinto.pdf), fonte em `Texto/main.tex`.

## Estado do protótipo (10/12/2026)

| Parte | Situação |
|---|---|
| Verificação do ritmo, bloqueio, assinatura HMAC, MQTT/TLS por Wi-Fi e comandos do painel | rodando na placa ESP32-P4 |
| Detecção das batidas | no computador: o *buzzer* disponível é ativo e não serve de sensor, e o microfone da placa não funcionou; as batidas vêm do microfone do computador, que manda os instantes à placa pela USB |
| Sensor piezoelétrico na porta | escrito no firmware, não testado (falta o sensor) |
| Servidor (Mosquitto, Node-RED, PostgreSQL, painel) | rodando e testado |

Resultados: [`Prototipo/RESULTADOS_07-12-2026.md`](Prototipo/RESULTADOS_07-12-2026.md) e [`Prototipo/RESULTADOS_10-12-2026.md`](Prototipo/RESULTADOS_10-12-2026.md); registros brutos em [`Prototipo/evidencias/`](Prototipo/evidencias/LEIAME.md).

## Pastas

| Pasta | Conteúdo |
|---|---|
| `Prototipo/PROTOCOLO.md` | contrato entre porta e servidor: tópicos, formato das mensagens, assinatura, sequência e janela de tempo |
| `Prototipo/firmware/fechadura/` | firmware completo (Arduino core esp32 3.3.13); copiar `config.example.h` para `config.h` e preencher |
| `Prototipo/firmware/atuador_pc/` e `teste_*` | firmware só de atuador e testes de bancada |
| `Prototipo/servidor/` | `preparar.py` (gera certificados, senhas, ACL e chaves), Mosquitto, Node-RED com o painel, PostgreSQL; subida com Docker ou sem Docker no Windows (`local/*.ps1`) |
| `Prototipo/ferramentas/` | interface de captura (`fechadura_pc.py`), roteiros de teste (`teste_placa_rede.py`, `teste_comando_placa.py`, `teste_broker_real.py`), `compilar_sem_cli.py` |
| `Codigo/` | análises com a base pública de batidas (detecção, vibração, controles); relatório em `Codigo/resultados/RELATORIO.md` |
| `Mapa sistematico/` | busca na literatura (cadeias, resultados e triagem) |
| `Texto/` | fonte LaTeX e figuras do artigo (`py compilar.py`) |

## Como rodar

1. Servidor: `cd Prototipo/servidor` e `py preparar.py --servidor <IP do computador>`; depois subir conforme [`Prototipo/servidor/LEIAME.md`](Prototipo/servidor/LEIAME.md). Os segredos gerados ficam fora do git.
2. Firmware: copiar `Prototipo/firmware/fechadura/config.example.h` para `config.h`, preencher Wi-Fi, servidor, senha, chave e certificado (o `preparar.py` gera `servidor/saida/config_<porta>.h` com os valores do servidor) e compilar para `esp32:esp32:esp32p4`.
3. Captura pelo microfone: `py -u Prototipo/ferramentas/fechadura_pc.py --placa-rede --porta COMx` e abrir `http://localhost:8800`.

Observações:
- A configuração do Mosquitto usa a porta 8883. Nos testes de 10/12/2026, o *broker* rodou na **8885**, porque a 8883 estava ocupada no computador de testes (`iniciar_mosquitto.ps1 -Porta 8885`).
- `Texto/compilar.py` também copia o PDF para uma pasta fora deste repositório. Fora do computador do autor, essa cópia falha e pode ser ignorada.

## Dados de terceiros

A análise usa a base pública de Hettstedt et al. (2026), licença CC BY 4.0 (batidas em uma mesa, 15 pessoas, sensores piezoelétricos a 1 kHz). Os dados não estão neste repositório; a referência completa está no artigo.

## Declaração de uso de IA

O Claude (Anthropic) foi usado como apoio na redação e revisão do texto, nas figuras, nos *scripts* e no código do protótipo, na execução dos testes, na análise dos dados e na busca de referências. Todo o conteúdo foi revisado pelo autor, que assume a responsabilidade por ele (Portaria CNPq nº 2.664/2026).
