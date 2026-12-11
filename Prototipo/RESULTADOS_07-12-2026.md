# Protótipo parcial: o que foi montado e medido em 07/12/2026

← [artigo](../LEIAME.md) · [o que falta](../O%20que%20falta%20-%20P2%20e%20artigo.md) · [contrato](PROTOCOLO.md) · [texto](../Texto/)

Estes são os dados que entraram no texto da P2 (Seções 3.4 e 4.4 de `Texto/main.tex`). Nada aqui é simulado, salvo onde está dito.

## O que existe

| Parte | Estado |
|---|---|
| Placa | Guition JC-ESP32P4-M3-DEV (ESP32-P4), COM5. Servo no GPIO 4 (pulso manual a cada 20 ms; fechado 2500 µs, aberto 1420 µs). *Buzzer* **ativo** no GPIO 20, usado como aviso sonoro. Firmware gravado: `firmware/atuador_pc` (só atua, por comando serial). |
| Sensor | **Não há sensor piezoelétrico.** O *buzzer* é ativo e não serve de sensor (ADC sem resposta). O microfone da placa (ES8311) não funcionou (sem esquema da Guition). As batidas vêm do **microfone do computador** (16 kHz, reduzido a 1 kHz). |
| Verificação | Roda no **computador** (`ferramentas/fechadura_pc.py`): mesmo detector de referência (`firmware/fechadura/referencia/modelo_ref.py`, faixa 225 a 375 Hz, razão 3) e mesma decisão (`ferramentas/protocolo.py`, δ = 0,12). O computador publica os eventos assinados como `porta1` e manda o resultado à placa. |
| Firmware completo | `firmware/fechadura` compila (628.794 bytes de programa, 47.868 bytes de variáveis globais), mas **nunca rodou com sensor e rede**. `config.h` está sem Wi-Fi e sem chave. |
| Servidor | Mosquitto (TLS, 8883, sem anônimos, ACL), Node-RED e PostgreSQL 17 neste computador, sem Docker (`servidor/local/*.ps1`). Painel em `https://<IP>:1880/painel`. |

## Teste 1: ritmo (um usuário, mesa, microfone)

Arquivos: `dados_pc/sessao_2026-12-07_*.csv` e `.wav`. Três sessões com tentativas (19:55, 20:11 e 20:23).

- Cadastro da última sessão: 3 execuções de 6 batidas; distância entre elas de 0,020 a 0,031 (δ = 0,12).
- **26 tentativas: 9 aceitas, 17 rejeitadas.** Margem das aceitas: 0,009 a 0,112, mediana 0,097.
- Rejeitadas: 14 por número de batidas diferente de 6; 3 com 6 batidas e distância de 0,17, 0,22 e 0,27.
- Depois de 5 rejeições seguidas a porta bloqueou; 3 tentativas ficaram registradas como bloqueadas.
- Nas 12 execuções corretas (9 aceitas + 3 do cadastro), o desvio-padrão de cada intervalo normalizado ficou entre 0,011 e 0,027.
- **As tentativas não foram rotuladas com cuidado** (todas estão como "dono", inclusive ritmos errados de propósito e, nas duas primeiras sessões, sons do ambiente, porque a escuta era contínua). Por isso **não há taxa de erro** neste teste. A escuta só por botão ("Gravar") entrou na terceira sessão.
- Banco: 32 eventos de `porta1` (26 tentativas + 3 bloqueadas + 3 cadastros), 32 números de sequência distintos, nenhuma mensagem rejeitada.

## Teste 2: servidor real, com a porta simulada `sim1`

Roteiro: `py -X utf8 ferramentas/teste_broker_real.py --quantidade 30`. Saída: `dados_pc/teste_broker_real_2026-12-07_211406.json`.

| Envio | Quantidade | Resultado |
|---|---|---|
| Conexão sem usuário (TLS) | 1 | recusada (*Not authorized*) |
| Conexão com senha errada (TLS) | 1 | recusada (*Not authorized*) |
| Conexão sem TLS na 8883 | 1 | sem resposta |
| Conexão sem TLS na 1883 pelo IP da rede | 1 | recusada (a 1883 só escuta em 127.0.0.1) |
| `sim1` publica em `porta1/evento`, `sim1/comando` e `porta1/comando` | 3 | 3 negadas (*Not authorized*), banco não mudou |
| `sim1` assina `#` por 8 s | 1 | nenhuma mensagem entregue (o SUBACK vem "concedido", mas a ACL não entrega) |
| Eventos válidos (3 rodadas de 30) | 90 | 90 gravados |
| Eventos repetidos | 10 | 10 rejeitados (`repeticao`) |
| Eventos adulterados (1 byte) e com assinatura cortada | 10 + 10 | 20 rejeitados (`mac`, `formato`) |
| Eventos com relógio adiantado em 120 s | 30 | 30 rejeitados (`janela`), nenhum gravado |

## O que NÃO foi feito (não escrever como feito)

- Sensor piezoelétrico, porta de verdade, faixa de detecção medida na porta (T1), ritmo com sensor (T2).
- **A placa não se conecta à rede**: Wi-Fi/Ethernet do P4, NTP e MQTT/TLS no firmware não foram testados. É o item 1 (a) e (c) dos critérios da Helga.
- Tempo, memória e consumo no ESP32 (T4); ruído de 1 h (T6); queda de rede e fila (T10); carga (T7 com 500 eventos).
- Outras pessoas, impostores rotulados, ouvinte (T3, T5): dependem do Comitê de Ética.
- Latência: `horario_envio` tem resolução de 1 s, então a diferença para `recebido_em` não mede latência.
- GitHub: o repositório não foi criado (precisa da autorização do aluno; sem `servidor/saida`, `servidor/certs`, `.env`, `config.h` e `segredos`).

## Como repetir a demonstração

1. Mosquitto, Node-RED e PostgreSQL ligados (`servidor/local`).
2. Placa na COM5 com `firmware/atuador_pc`.
3. `py -u ferramentas/fechadura_pc.py` e abrir `http://localhost:8800`. Cadastro: apertar **Gravar** (ou Espaço), esperar "BATA AGORA" e bater; três vezes. Depois, cada tentativa também começa pelo Gravar.
4. Painel: `https://<IP>:1880/painel`.
