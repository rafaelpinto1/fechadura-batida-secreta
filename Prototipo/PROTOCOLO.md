# Contrato do protótipo: fechadura por batida secreta

Este arquivo é a **fonte única** do que o firmware, o servidor e as ferramentas combinam entre si. Quem escreve código em `firmware/`, `servidor/` ou `ferramentas/` segue este contrato ao pé da letra. Se algo aqui estiver errado ou incompleto, corrige-se **aqui primeiro** e só depois no código.

Origem das decisões: Seção 3 do texto (`../Texto/main.tex`, Algoritmo 1 e Tabela 2), especificação mínima do projeto da disciplina (microcontrolador, MQTT, base de dados, aplicação e segurança em cada etapa) e a regra de detecção medida em `../Codigo/realcont.py` (`onsets_rule`).

## 1. Visão geral

```
[sensor piezoelétrico] -> [ESP32: detecta as batidas, verifica o ritmo, move a trava]
        |  Wi-Fi, MQTT 3.1.1 sobre TLS 1.2 (porta 8883), usuário e senha, ACL por tópico
        v
[Mosquitto 2] <-> [Node-RED 4: valida a assinatura, grava e serve o painel] <-> [PostgreSQL 16]
                                   ^ HTTPS (porta 1880) + usuário e senha
                           [morador ou familiar]
```

- A decisão de abrir é **local** (no ESP32). A porta funciona sem rede.
- O padrão de ritmo fica **só** na memória não volátil do ESP32. Nunca vai para a rede nem para o banco.
- O segundo fator (vibração) **não** é implementado: os resultados do texto não sustentam o seu uso. O firmware só tem um modo de **captura** do sinal bruto, para os testes T1 a T3.

## 2. Identificadores

| Item | Regra | Padrão |
|---|---|---|
| id da porta | `[a-z0-9_-]{1,24}` | `porta1` |
| usuário MQTT da porta | igual ao id da porta | `porta1` |
| usuário MQTT da aplicação | fixo | `nodered` |
| *client id* MQTT | porta: o id; aplicação: `nodered-fechadura` | |
| usuários do painel | `[a-z0-9_.-]{1,24}` | `morador`, `familiar` |

## 3. Tópicos MQTT

Prefixo: `casa/porta/{id}/`.

| Tópico | Publica | Assina | QoS | Retida | Assinada | Conteúdo |
|---|---|---|---|---|---|---|
| `evento` | porta | aplicação | 1 | não | sim | resultado de uma tentativa ou de um comando |
| `estado` | porta | aplicação | 1 | sim | não | texto puro: `trancada`, `aberta`, `bloqueada` ou `offline` |
| `telemetria` | porta | aplicação | 0 | não | não | JSON com nível do sinal, Wi-Fi e memória |
| `comando` | aplicação | porta | 1 | não | sim | `abrir` ou `cadastrar` |

- Última vontade (*Last Will*) da porta: tópico `estado`, conteúdo `offline`, QoS 1, retida.
- Ao conectar, a porta publica o estado atual (retido) e assina `comando` com QoS 1.
- A aplicação assina `casa/porta/+/evento`, `casa/porta/+/estado` e `casa/porta/+/telemetria`.
- Sessão limpa (*clean session*) nos dois lados; *keep alive* de 30 s.

## 4. Mensagem assinada (`evento` e `comando`)

```
<corpo>|<mac>
```

- `corpo`: um objeto JSON compacto, em uma linha, UTF-8, só com os campos definidos abaixo.
- `mac`: HMAC-SHA256 dos **bytes do corpo exatamente como enviados**, com a chave da porta, em hexadecimal minúsculo (64 caracteres).
- O verificador separa no **último** `|`, calcula o HMAC dos bytes recebidos e compara **em tempo constante**. Só depois faz o *parse* do JSON. Não há canonicalização: a ordem das chaves não importa.
- Tamanho máximo da mensagem inteira: 512 bytes.
- Chave da porta: 32 bytes aleatórios, uma por porta, conhecida só pela porta e pela aplicação. Representação: 64 caracteres hexadecimais.

### 4.1 Corpo de `evento`

```json
{"v":1,"d":"porta1","s":1234,"e":1764500000,"t":1764499990,"o":"batida","r":"aceito","n":6,"m":0.043,"q":0}
```

| Campo | Tipo | Significado |
|---|---|---|
| `v` | inteiro | versão do protocolo, sempre `1` |
| `d` | texto | id da porta |
| `s` | inteiro de 1 a 4294967295 | número de sequência, **estritamente crescente** por porta, inclusive depois de reiniciar |
| `e` | inteiro | horário de envio, em segundos Unix (relógio da porta, sincronizado por NTP) |
| `t` | inteiro | horário do evento, em segundos Unix |
| `o` | texto | origem: `batida`, `painel` ou `serial` |
| `r` | texto | resultado: `aceito`, `rejeitado`, `bloqueado` ou `cadastro` |
| `n` | inteiro de 0 a 16 | número de batidas da tentativa (0 quando a origem é `painel`) |
| `m` | número ou `null` | margem da decisão = tolerância − distância, com 3 casas; `null` quando não se aplica |
| `q` | 0 ou 1 | 1 se o evento esperou na fila mais de 5 s antes de ser publicado |

Regras da porta:
- Só publica mensagens assinadas com o **relógio sincronizado**. Antes disso, os eventos esperam na fila. O horário `t` de um evento anterior à sincronização é calculado, na hora de publicar, pelo tempo decorrido desde o evento.
- `m` é `null` quando o número de batidas difere do padrão, quando a origem é `painel`, quando o resultado é `bloqueado` e no cadastro.
- `r = cadastro` informa que um padrão novo foi gravado; `n` é o número de batidas do padrão.

Regras do verificador (aplicação), nesta ordem. A primeira que falhar rejeita a mensagem e grava o motivo em `mensagem_rejeitada`:
1. `formato`: tem `|`, tamanho até 512 bytes, `mac` com 64 caracteres hexadecimais.
2. `mac`: HMAC válido com a chave da porta do **tópico** (o id vem do tópico, não do corpo).
3. `json`: o corpo é um objeto JSON com todos os campos, nos tipos e faixas da tabela, e `d` igual ao id do tópico.
4. `janela`: `|agora − e| ≤ 30` s.
5. `repeticao`: `s` maior que o último `s` aceito dessa porta (guardado em `porta.ultimo_seq_evento`).

### 4.2 Corpo de `comando`

```json
{"v":1,"d":"porta1","s":57,"e":1764500000,"c":"abrir","u":"familiar"}
```

| Campo | Tipo | Significado |
|---|---|---|
| `v` | inteiro | sempre `1` |
| `d` | texto | id da porta de destino |
| `s` | inteiro | número de sequência do comando = `comando.id` no banco (crescente) |
| `e` | inteiro | horário de envio, em segundos Unix (relógio do servidor) |
| `c` | texto | `abrir` ou `cadastrar` |
| `u` | texto | usuário do painel que pediu |

Regras da porta, nesta ordem: formato; `mac`; JSON e `d` igual ao próprio id; relógio sincronizado e `|agora − e| ≤ 30` s; `s` maior que o último `s` de comando aceito (guardado na memória não volátil). Comando válido:
- `abrir`: destranca por 5 s, zera a contagem de rejeições (e o bloqueio, se houver) e publica um evento `o = painel`, `r = aceito`, `n = 0`, `m = null`.
- `cadastrar`: entra no modo de cadastro (Seção 6.3). Ao terminar, publica `o = painel`, `r = cadastro` (deu certo) ou `r = rejeitado` (falhou ou expirou).

Comando inválido: a porta publica `o = painel`, `r = rejeitado`, `n = 0`, `m = null`, no máximo um a cada 10 s.

A aplicação marca o comando como `confirmado` ou `rejeitado` quando chega, em até 90 s, um evento de origem `painel` da mesma porta; depois disso, `expirado`.

## 5. Mensagens sem assinatura

### 5.1 `estado`

Texto puro, sem aspas: `trancada`, `aberta`, `bloqueada` ou `offline`. A porta publica a cada mudança e ao conectar. A proteção é o TLS e a ACL (só o usuário da porta publica nesse tópico).

### 5.2 `telemetria`

A cada 60 s, quando conectada:

```json
{"v":1,"d":"porta1","t":1764500000,"up":3600,"pico":1234,"fundo":12.5,"rssi":-61,"heap":182340,"fila":0,"perdidas":0}
```

| Campo | Significado |
|---|---|
| `t` | horário, em segundos Unix |
| `up` | segundos desde que a porta ligou |
| `pico` | maior valor da envoltória nos últimos 60 s (unidades do conversor, inteiro) |
| `fundo` | média da envoltória nos últimos 60 s (1 casa decimal) |
| `rssi` | intensidade do sinal de Wi-Fi, em dBm |
| `heap` | memória livre, em bytes |
| `fila` | eventos esperando para ser publicados |
| `perdidas` | amostras perdidas pela amostragem desde a última telemetria |

Qualquer mensagem aceita de uma porta atualiza `estado_porta.ultimo_sinal`.

## 6. Comportamento do ESP32

### 6.1 Detecção (igual ao Algoritmo 1 do texto e a `onsets_rule` de `../Codigo/realcont.py`)

| Parâmetro | Padrão | Observação |
|---|---|---|
| taxa de amostragem `FS` | 1000 Hz | por sensor; a leitura bruta roda a cerca de 7,1 kHz e é decimada ou amostrada por temporizador |
| sensores | 1 | a envoltória é a do único sensor (o texto prevê a soma de dois, mas esta placa só tem um pino analógico livre) |
| filtro | Butterworth passa-faixa de ordem 4 (4 seções de segunda ordem), 225 a 375 Hz | coeficientes gerados por script; a faixa definitiva sai do teste T1 na porta |
| envoltória `e_t` | soma dos módulos dos sinais filtrados, média móvel de 4 ms | |
| janela rápida `a_t` | média de `e` nos últimos 8 ms | |
| folga | 5 ms | entre as duas janelas |
| janela lenta `b_t` | média de `e` nos 100 ms anteriores à folga | |
| razão `rho` | 3,0 | |
| piso `theta` | 10% do pico típico das batidas no cadastro | pico típico = mediana dos picos da envoltória das batidas do cadastro |
| intervalo mínimo entre inícios | 100 ms | não prorrogável |
| fim da tentativa | 1,5 s sem batida ou 16 batidas | |

Há início de batida no instante `t` quando `a_t > rho * b_t` **e** `a_t > theta` **e** o último início ocorreu há mais de 100 ms. O instante registrado é o começo da janela rápida (`t − 8 ms`); como só as diferenças entram na decisão, o deslocamento não importa.

O custo por amostra é constante: o filtro, a média móvel e as duas janelas são atualizados por somas correntes em *buffer* circular (113 valores a 1 kHz).

### 6.2 Decisão

- Padrão `p`: `K − 1` intervalos entre os `K` inícios, divididos pela duração total (somam 1). `K` de 4 a 16.
- Tentativa: se o número de inícios difere de `K`, rejeita (`m = null`). Senão, calcula `r` do mesmo modo e a distância euclidiana `d = ||r − p||`. Aceita se `d ≤ delta`. Margem `m = delta − d`.
- Tolerância `delta`: 0,12 por padrão, configurável; é calibrada no protótipo.
- Aceita: destranca por 5 s (estado `aberta`) e volta a trancar (estado `trancada`).
- Cinco rejeições seguidas: estado `bloqueada` por 300 s. Durante o bloqueio, cada tentativa gera um evento `r = bloqueado` e não é verificada. Um comando `abrir` válido encerra o bloqueio.
- O resultado é comunicado **só** pelo movimento da trava. Não há som nem luz voltados para fora.

### 6.3 Cadastro

Começa por um comando `cadastrar` válido, pelo console serial ou pelo botão (pressionado por 3 s, se habilitado). O usuário executa o ritmo **três vezes**; cada execução termina com 1,5 s de silêncio e é confirmada por um movimento curto da trava. As três precisam ter o mesmo `K` (de 4 a 16). O padrão é a média dos três vetores de intervalos; o piso `theta` é recalculado. Expira em 60 s. Durante o cadastro o piso provisório é 10% do pico típico do cadastro anterior ou, se não houver, um valor fixo de configuração.

### 6.4 Memória não volátil

Padrão (`K` e intervalos), piso `theta`, último `s` de comando aceito e o contador de sequência dos eventos. O contador é reservado em **blocos de 64**: ao ligar, a porta soma 64 ao valor gravado e grava; depois grava a cada 64 eventos. Assim `s` nunca se repete depois de reiniciar e a memória é gravada pouco.

### 6.5 Rede

- Ordem ao ligar: Wi-Fi, relógio por NTP, MQTT sobre TLS com verificação do certificado do servidor pela autoridade certificadora própria, publicação do estado, assinatura de `comando`.
- A amostragem e a decisão **não** param quando a rede cai ou demora. A rede roda em tarefa separada.
- Fila de eventos em RAM, com 64 posições; cheia, descarta o mais antigo. Publica em ordem quando a conexão volta.
- Reconexão automática, com espera crescente de 1 s a 60 s.

### 6.6 Console serial

460800 baud, uma letra por comando: `s` estado e parâmetros; `g` cadastrar; `a` abrir; `d` ligar ou desligar a depuração (imprime cada início, a distância e a margem); `c` captura (Seção 7); `z` apagar o padrão; `?` ajuda. Texto sem acentos.

### 6.7 Placa e pinos

**Placa real (confirmada em 07/12/2026):** Guition JC-ESP32P4-M3-DEV, chip **ESP32-P4 rev. 1.3** (2 núcleos, 360 MHz, 16 MB de flash, sem PSRAM no Arduino), com **ESP32-C6** como coprocessador de Wi-Fi (ESP-Hosted) e porta Ethernet. Porta de programação: **USB1** (ponte CH340, `COM5` nesta máquina), 115200 baud para gravar e ler. Pacote Arduino: **`esp32:esp32@3.3.13`** (o 4.0.0 gera código que trava no chip rev. 1.3: `Illegal instruction` no *boot*). FQBN: `esp32:esp32:esp32p4`. Onde este documento diz "ESP32", leia ESP32-P4. A rede pode ser Wi-Fi (via C6) ou Ethernet; a Seção 6.5 vale para as duas.

| Função | Pino | Observação |
|---|---|---|
| sensor 1 | GPIO 20 | **única** entrada do ADC1 (no P4, ADC1 = GPIO 16 a 23) acessível no conector; lido com `analogRead` a cerca de 7,1 kHz, 12 bits, atenuação de 11 dB |
| sensor 2 | não há | não existe segundo pino analógico livre no conector desta placa: **um sensor só** |
| servomotor | GPIO 4 | PWM de 50 Hz; fio vermelho em 5 V, marrom em GND, laranja (sinal) no GPIO 4 |
| botão de cadastro | desabilitado | o cadastro é pelo console serial ou pelo comando `cadastrar` |

Conector de 26 pinos (2 fileiras de 13), visto com a ponta dos dois botões à direita; contagem a partir dessa ponta. Fileira de fora (perto da borda): 3V3, 3V3, GND, GPIO1, GPIO2, GPIO3, GPIO4, GPIO5, **GPIO20**, GPIO32, GPIO33, I2C SDA, I2C SCL. Fileira de dentro (perto do chip): 5V, 5V, GND, NC, GPIO47, GPIO46, GPIO45, GND, 3V3, C6_U0RXD, C6_U0TXD, C6_IO9, C6_CHIP_PU. Fonte: diagrama da CNX Software para a JC-ESP32P4-M3-DEV.

## 7. Captura do sinal bruto pela serial (testes T1 a T3)

Comando `c` no console, seguido de uma linha `fs canais segundos` (por exemplo `4000 1 30`). Durante a captura o Wi-Fi fica desligado.

1. Cabeçalho, em texto: `#CAPTURA v1 fs=<Hz> canais=<C> bits=12\n`
2. Quadros binários, um após o outro:

| Bytes | Conteúdo |
|---|---|
| 2 | sincronismo `0xA5 0x5A` |
| 2 | contador do quadro, *little-endian*, sem sinal (dá a volta em 65535) |
| 1 | `N`, número de instantes de amostragem no quadro (1 a 64) |
| `2 * N * C` | amostras de 16 bits *little-endian*, sem sinal, intercaladas por sensor |
| 1 | verificação: OU exclusivo de todos os bytes anteriores do quadro, a partir do contador |

3. Fim: um quadro com `N = 0` e, em seguida, a linha `#FIM amostras=<n> perdidas=<k>\n`.

O programa do computador ressincroniza pelo par `0xA5 0x5A`, confere a verificação e conta os quadros perdidos pelo contador.

## 8. Servidor

### 8.1 Serviços (`servidor/docker-compose.yml`)

| Serviço | Imagem | Porta publicada | Observação |
|---|---|---|---|
| `mosquitto` | `eclipse-mosquitto` 2.x | 8883 | só o *listener* com TLS |
| `postgres` | `postgres` 16 | nenhuma | acessível só na rede interna |
| `nodered` | construída de `servidor/nodered/Dockerfile` (Node-RED 4 + módulo `pg`) | 1880 (HTTPS) | editor desligado |

Os três com `restart: unless-stopped`. Volumes nomeados para os dados do Mosquitto e do PostgreSQL.

### 8.2 Arquivos gerados por `servidor/preparar.py` (nenhum vai para o git)

| Arquivo | Conteúdo |
|---|---|
| `servidor/.env` | `POSTGRES_DB=fechadura`, `POSTGRES_USER=fechadura`, `POSTGRES_PASSWORD=<aleatória>`, `FUSO=America/Sao_Paulo` |
| `servidor/certs/ca.crt`, `ca.key` | autoridade certificadora própria |
| `servidor/certs/servidor.crt`, `servidor.key` | certificado do servidor, assinado pela autoridade |
| `servidor/mosquitto/senhas` | arquivo de senhas do Mosquitto (com *hash*) |
| `servidor/mosquitto/acl` | ACL por usuário, gerada a partir da lista de portas |
| `servidor/nodered/segredos/chaves.json` | `{"porta1": "<64 hex>"}` |
| `servidor/nodered/flows_cred.json` | `{"mqtt_broker_fechadura": {"user": "nodered", "password": "<senha>"}}` |
| `servidor/postgres/02_usuarios.sql` | `INSERT` dos usuários do painel e das portas |
| `servidor/saida/config_<id>.h` | trecho pronto para o `config.h` do firmware (servidor, usuário e senha MQTT, chave, certificado da autoridade) |
| `servidor/saida/senhas_iniciais.txt` | senhas do painel geradas, para o dono anotar e apagar |

Uso: `py preparar.py --servidor <IP ou nome do computador na rede> [--portas porta1,porta2] [--usuarios morador,familiar]`. Rodar de novo **não** troca segredos que já existem, a menos que se passe `--renovar`.

Certificado do servidor: nomes alternativos `DNS:mosquitto`, `DNS:nodered`, `DNS:localhost`, `IP:127.0.0.1` e o valor de `--servidor` como `DNS:` **e**, se for um endereço IP, também como `IP:` (o ESP32 confere o nome como texto). Chaves ECDSA P-256; validade de 825 dias para o servidor e de 10 anos para a autoridade.

ACL: o usuário de cada porta só publica em `evento`, `estado` e `telemetria` e só lê `comando` **da própria porta**; `nodered` lê `evento`, `estado` e `telemetria` de todas e publica em `comando` de todas.

*Hash* da senha do painel (o mesmo formato no `preparar.py` e na aplicação):

```
scrypt$16384$8$1$<sal em base64>$<hash em base64>
```

`scrypt` com N = 16384, r = 8, p = 1, sal de 16 bytes, saída de 32 bytes, senha em UTF-8, base64 padrão com preenchimento.

### 8.3 Node-RED (`servidor/nodered/`)

| Caminho no contêiner | Origem | Conteúdo |
|---|---|---|
| `/data/settings.js` | `nodered/settings.js` | editor desligado, HTTPS, `credentialSecret: false`, contexto global |
| `/data/flows.json` | `nodered/flows.json` | fluxos |
| `/data/flows_cred.json` | gerado | credenciais do MQTT |
| `/data/lib/fechadura.js` | `nodered/lib/fechadura.js` | **toda a lógica** (assinatura, verificação, SQL, autenticação do painel) |
| `/data/painel/index.html` | `nodered/painel/index.html` | painel acessível |
| `/data/segredos/` | gerado | `chaves.json` |
| `/certs/` (só leitura) | `servidor/certs/` | `ca.crt`, `servidor.crt`, `servidor.key` |

Variáveis de ambiente do serviço: `PGHOST=postgres`, `PGPORT=5432`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` (do `.env`), `MQTT_HOST=mosquitto`, `MQTT_PORT=8883`, `TZ`.

A lógica fica em `lib/fechadura.js`, um módulo Node comum, **sem depender do Node-RED**, para poder ser testado com `node --test`. Os nós de função só chamam o módulo, exposto por `functionGlobalContext`. O acesso ao banco passa por um objeto com `query(texto, parametros)` (compatível com `pg.Pool`), sempre com consultas parametrizadas. O nó de configuração do MQTT tem o id fixo `mqtt_broker_fechadura`.

### 8.4 Painel e API (HTTPS, autenticação HTTP Basic conferida contra a tabela `usuario`)

| Método e caminho | Função |
|---|---|
| `GET /painel` | página do painel (HTML semântico, rótulos de texto, navegável por teclado e por leitor de tela) |
| `GET /api/portas` | lista de portas com estado, `atualizado_em` e `ultimo_sinal` |
| `GET /api/eventos?porta=<id>&limite=<n>` | últimos eventos (padrão 50, máximo 500) |
| `GET /api/resumo?porta=<id>&dias=<n>` | por dia: tentativas por resultado e margem média |
| `POST /api/comando` | corpo `{"porta": "<id>", "tipo": "abrir" ou "cadastrar"}`; exige o cabeçalho `X-Requested-With: fechadura`; responde `{"ok": true, "seq": <n>}` |

Sem credencial válida: resposta 401 com `WWW-Authenticate: Basic`. Cinco erros seguidos de um mesmo usuário ou endereço: espera de 60 s.

### 8.5 Banco de dados (`servidor/postgres/01_esquema.sql`)

| Tabela | Colunas principais |
|---|---|
| `usuario` | `id`, `nome` (único), `papel` (`morador`, `familiar`), `senha_hash`, `criado_em` |
| `porta` | `id` (texto), `descricao`, `ultimo_seq_evento`, `criado_em` |
| `evento_acesso` | `id`, `porta_id`, `seq`, `origem`, `resultado`, `n_batidas`, `margem`, `na_fila`, `horario_dispositivo`, `horario_envio`, `recebido_em`; único em (`porta_id`, `seq`) |
| `estado_porta` | `porta_id` (chave), `estado`, `atualizado_em`, `ultimo_sinal` (atualizados no lugar) |
| `telemetria` | `id`, `porta_id`, `horario_dispositivo`, `recebido_em`, `uptime_s`, `pico`, `fundo`, `rssi`, `heap`, `fila`, `perdidas` |
| `comando` | `id` (= sequência do comando), `porta_id`, `usuario`, `tipo`, `situacao` (`enviado`, `confirmado`, `rejeitado`, `expirado`), `criado_em`, `resolvido_em` |
| `mensagem_rejeitada` | `id`, `porta_id`, `topico`, `motivo`, `tamanho`, `recebido_em` |

Visões para gerar conhecimento: `v_tentativas_por_hora` (porta, hora, resultado, quantidade), `v_margem_diaria` (porta, dia, margem média e mínima das tentativas aceitas: mostra mudança no modo de bater) e `v_portas_sem_sinal` (portas sem mensagem há mais de 5 min). A telemetria com mais de 30 dias é apagada uma vez por dia.

O banco **não** guarda o padrão de ritmo nem dado biométrico.

## 9. O que cada pasta entrega

| Pasta | Conteúdo |
|---|---|
| `firmware/` | projeto PlatformIO e pasta de *sketch* para a Arduino IDE; modelo de referência em Python com vetores de autoteste |
| `servidor/` | `docker-compose.yml`, Mosquitto, PostgreSQL, `preparar.py` |
| `servidor/nodered/` | Node-RED: módulo `lib/fechadura.js` com testes, fluxos, painel |
| `ferramentas/` | simulador da porta, captura pela serial, análise da captura, testes cruzados |

## 10. Limites desta versão

- O firmware **não foi compilado** nem gravado em um ESP32, e o servidor **não foi executado** em Docker na máquina em que foi escrito. O que foi testado está listado no `LEIAME.md`.
- A fila de eventos fica em RAM: perde-se se faltar energia.
- A chave e o padrão ficam na memória do ESP32 sem cifra; extração física não é tratada.
- O relógio depende de NTP: sem ele, a porta abre por batida, mas não publica nem aceita comandos.
