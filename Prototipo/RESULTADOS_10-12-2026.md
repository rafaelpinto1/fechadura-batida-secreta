# Resultados de 10/12/2026: placa na rede

Continuação de [`RESULTADOS_07-12-2026.md`](RESULTADOS_07-12-2026.md). Evidências brutas em [`evidencias/`](evidencias/LEIAME.md).

## O que mudou desde 07/12

| | 07/12/2026 | 10/12/2026 |
|---|---|---|
| Sensor | microfone do computador | igual (o *buzzer* é ativo e não serve de sensor; o microfone da placa não funcionou) |
| Detecção (regra de início) | computador | computador |
| Verificação do ritmo, padrão, bloqueio | computador | **placa ESP32-P4** |
| Assinatura HMAC e publicação MQTT/TLS | computador (como `porta1`) | **placa, por Wi-Fi** |
| Comandos do painel | não chegavam à placa | **placa recebe, verifica e executa** |
| Servo e *buzzer* | placa, por ordem do computador | placa, por decisão própria |

A ligação: o computador manda pela USB só os instantes de início das batidas (`b <ms> <ms> ...`). Todo o resto acontece na placa.

## Como o firmware foi compilado

O `arduino-cli.exe` não é assinado e o **Controle Inteligente de Aplicativos do Windows (Smart App Control)** o bloqueia. Ele não foi desativado. O firmware foi compilado com `ferramentas/compilar_sem_cli.py`, que usa direto o compilador e o `esptool` do pacote esp32 3.3.13 (assinados) e o cache da última compilação feita com o arduino-cli (núcleo e bibliotecas). Dois cuidados:

- o caminho dos cabeçalhos da variante sem RTTI passa de 260 caracteres nesta máquina; o script passa o caminho curto com `-isystem`;
- há dois núcleos em cache; o `681e...` é de outra revisão do chip e faz a placa reiniciar em laço (*Illegal instruction*). O certo é o `c5a2...` (`--nucleo` no script). A placa é ESP32-P4 rev 1.3 (`rev=103`).

Imagem: 1.168.688 bytes (89% da partição). Avisos do compilador: só `volatile` obsoleto e um `%d` com `uint32_t`, nenhum erro.

## Rede

- O broker passou para a **porta 8885**: a 8883 está reservada pelo Windows para o Dell SupportAssist (faixa excluída 8883–8884).
- A placa conectou ao Wi-Fi, sincronizou o relógio por NTP e conectou ao broker por TLS 1.2 (`ECDHE-ECDSA-AES256-GCM-SHA384`), do IP 192.168.0.XX, em menos de 15 s depois de ligar.
- Primeira publicação recusada pela aplicação por **repetição**: a `porta1` tinha sido usada pelo computador em 07/12 com números de sequência baseados no relógio, maiores que os da placa. Corrigido com o comando novo `q <n>` no firmware (avança a sequência, nunca recua). Isso mostra a proteção contra repetição funcionando com uma porta real.

## Teste 1: decisão e publicação pela placa (`ferramentas/teste_placa_rede.py`)

Ritmo de 6 batidas cadastrado com 3 execuções (`0 400 800 1000 1200 1800` ms e variações de 10 ms). δ = 0,12.

| Entrada | Esperado | Placa | Banco |
|---|---|---|---|
| Ritmo certo (`0 405 800 1005 1195 1800`) | aceito | aceito, m = +0,113 | aceito, 0,113 |
| Ritmo certo com desvios de até 30 ms | aceito | aceito, m = +0,074 | aceito, 0,074 |
| 6 batidas regulares | rejeitado | rejeitado, m = −0,065 | rejeitado |
| 5 batidas | rejeitado | rejeitado (número) | rejeitado |
| 2 outros ritmos de 6 batidas | rejeitado | rejeitado, m = −0,295 e −0,340 | rejeitado |
| 5ª rejeição seguida | rejeitado e bloqueio | rejeitado, `rej=5` | rejeitado; estado `bloqueada` |
| Ritmo certo durante o bloqueio | bloqueado | bloqueado, resta 295 s | bloqueado |

9 eventos publicados (1 cadastro + 8 tentativas), 9 gravados, sem perda e sem repetição. Atraso entre o horário da placa e a gravação: 0,8 a 1,8 s. Falhas de publicação: 0.

**Limite:** as entradas são instantes escolhidos, não batidas medidas. O teste verifica a lógica e a cadeia, não a taxa de erro.

## Teste 2: comandos do painel (`ferramentas/teste_comando_placa.py`)

| Comando | Placa |
|---|---|
| "Abrir" pelo painel (usuário `morador`, API `/api/comando`), 2 vezes | 2 aceitos, servo abre; banco: `comando` = confirmado; evento `painel/aceito` |
| Mesmo número de sequência já usado, bem assinado | rejeitado: `repeticao` |
| Corpo alterado depois de assinado | rejeitado: `mac` |
| Bem assinado com horário 10 min antes | rejeitado: `janela` |

A placa registra no máximo um evento "comando rejeitado" a cada 10 s; os 3 inválidos chegaram em 9 s, por isso há 1 evento `painel/rejeitado` no banco.

## Teste 3: servidor com porta simulada (repetição do de 07/12)

`teste_broker_real.py --porta 8885`: mesmos resultados de 07/12. Conexão sem usuário e com senha errada recusadas; sem TLS sem resposta ou recusada; 3 publicações fora da ACL negadas; 90 eventos válidos gravados; 10 repetidos, 20 adulterados (10 MAC + 10 formato) e 30 com relógio adiantado rejeitados. Arquivo: `dados_pc/teste_broker_real_2026-12-10_103754.json`.

## O que ainda falta (não foi feito)

- Sensor na placa: a amostragem pelo ADC está escrita mas não rodou (não há piezo passivo).
- Detecção na placa: hoje é no computador; tempo e memória da cadeia completa no ESP32 não foram medidos.
- Batidas reais com a placa na rede: a interface `fechadura_pc.py --placa-rede` está pronta e testada (indicadores verdes), mas as batidas pelo microfone precisam ser feitas pelo aluno (o vídeo).
- Link do GitHub (item 3d da especificação): aguardando autorização do aluno.
