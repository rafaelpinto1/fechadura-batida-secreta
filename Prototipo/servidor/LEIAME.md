# Servidor da fechadura

Implementa a Seção 8 de [`../PROTOCOLO.md`](../PROTOCOLO.md) (a fonte única). A decisão de abrir é da porta; o servidor só valida as mensagens assinadas, grava, serve o painel e envia comandos assinados.

## O que é cada arquivo

| Arquivo | Para quê |
|---|---|
| `preparar.py` | Gera `.env`, CA própria e certificado do servidor (ECDSA P-256), senhas e ACL do Mosquitto, `chaves.json`, `flows_cred.json`, `02_usuarios.sql`, `saida/config_<id>.h` e `saida/senhas_iniciais.txt`. Rodar de novo não troca segredos; `--renovar` troca tudo. Precisa do pacote `cryptography`. |
| `postgres/01_esquema.sql` | Tabelas, índices, as 3 visões e `limpar_telemetria()`. Pode rodar mais de uma vez. |
| `nodered/lib/fechadura.js` | Toda a lógica, em Node puro: assinar/verificar, as cinco regras (formato, mac, json, janela, repetição), SQL parametrizado, tratamento de evento/estado/telemetria/comando, autenticação Basic com scrypt, limite de 5 erros por 60 s, API da Seção 8.4. |
| `nodered/test/` | `fechadura.test.js` (testes com banco falso), `vetores.json` (94 casos calculados por `ferramentas/protocolo.py`) e `gerar_vetores.py` (que os regenera). |
| `nodered/settings.js`, `flows.json` | Node-RED sem editor, HTTPS, MQTT TLS 8883 (nó `mqtt_broker_fechadura`); os nós de função só chamam `lib/fechadura.js`. |
| `nodered/painel/index.html` | Painel acessível (sem biblioteca externa). |
| `docker-compose.yml`, `mosquitto/mosquitto.conf`, `nodered/Dockerfile` | Subida com Docker (Seção 8.1). |
| `local/*.ps1` | Subida sem Docker no Windows: `instalar_node_red.ps1`, `criar_banco.ps1`, `iniciar_mosquitto.ps1`, `iniciar_node_red.ps1`. Os caminhos ficam no topo de cada um. |

## Como subir

Em todos os casos, primeiro: `py preparar.py --servidor <IP do computador na rede>` (o ESP32 confere o nome do certificado como texto, então use o mesmo valor em `MQTT_SERVIDOR`). Anote as senhas de `saida/senhas_iniciais.txt` e apague o arquivo. Copie `saida/config_<id>.h` para o firmware.

**Com Docker:** `docker compose up -d --build`; painel em `https://<servidor>:1880/painel`.

**Sem Docker (Windows, Mosquitto e PostgreSQL já instalados):** em `local\`, nesta ordem:
1. `.\instalar_node_red.ps1` (npm install de `node-red` e `pg` em `nodered\node_modules`);
2. `.\criar_banco.ps1` (pede a senha do usuário `postgres`; cria usuário e banco do `.env`; carrega o esquema e os usuários);
3. `.\iniciar_mosquitto.ps1` (janela própria; liberar a porta 8883 no Firewall);
4. `.\iniciar_node_red.ps1` (janela própria). O navegador avisa do certificado: importe `certs\ca.crt` como autoridade confiável.

Testes: `cd nodered; node --test test/`

## Respostas da API (Seção 8.4)

Listas vêm como **array JSON** (`/api/portas`, `/api/eventos`, `/api/resumo`); `/api/comando` responde `{"ok":true,"seq":n}`; erros são `{"ok":false,"erro":"..."}`. `/api/resumo` devolve, por dia: `dia`, `aceito`, `rejeitado`, `bloqueado`, `cadastro`, `total`, `margem_media`. `/painel` também exige credencial (é o que faz o navegador pedir usuário e senha).

## O que foi testado

- **143 testes passam** (`node --test`): 94 vetores de verificação com o mesmo veredito da referência Python, mais casos de evento, estado, telemetria, comando, resolução e expiração de comando, rejeição por motivo, repetição, janela, API, autenticação e limite de erros (banco falso em memória).
- **`preparar.py`** rodado numa cópia: gera tudo, é idempotente (hash dos arquivos igual na segunda rodada), o certificado verifica contra a CA com `openssl verify` e traz os nomes pedidos (DNS e IP); o hash scrypt gerado em Python é aceito pelo JavaScript.
- **Banco real:** `01_esquema.sql` e `02_usuarios.sql` rodados duas vezes seguidas num PostgreSQL 17 temporário (cluster criado numa pasta de rascunho, porta 55432; apagado depois). Todas as consultas do módulo rodaram nele (eventos, repetição, estado, telemetria, comando, resolução, visões, `limpar_telemetria`).
- **Node-RED 4.1.18** subido numa cópia, falando com esse PostgreSQL: HTTPS, 401 sem credencial, `/painel` com CSP, `/api/*`, POST com e sem `X-Requested-With`, editor desligado (404). A substituição `${MQTT_HOST}`, `${MQTT_PORT}` e `${CA_CRT}` nos nós MQTT funcionou (o nó tentou `mqtts://localhost:8883`).
- **Painel** aberto no navegador com dados de exemplo: listas, tabelas, filtro e diálogo de confirmação aparecem e funcionam; checado só por texto e captura de tela, **não com leitor de tela real**.
- Os scripts `.ps1` passam no analisador de sintaxe do PowerShell.

## O que NÃO foi testado

- **Mosquitto:** nunca subiu aqui (não está instalado). Não foi testado: `mosquitto.conf`, a ACL, o formato `$7$101$...` das senhas contra o `mosquitto_passwd` real, `tls_version tlsv1.2`, a conexão TLS do Node-RED e da placa, publicar e assinar de verdade, o Last Will e a entrega de comando à porta.
- **Docker:** `docker-compose.yml` e `Dockerfile` não foram executados (a tag `nodered/node-red:4.0.9-minimal` e os caminhos montados em `/data` são do contrato, não conferidos).
- Os cinco `.ps1` não rodaram (só a sintaxe): `criar_banco.ps1` (o `\gexec` com `psql -f -`), `iniciar_mosquitto.ps1` e `iniciar_node_red.ps1`. `instalar_node_red.ps1` equivale ao `npm install` que foi feito na cópia.
- O ESP32 e o firmware: nada daqui conversa com a placa.
- Carga, concorrência real de mensagens e perda de conexão com o banco.

## Escolhas onde o contrato é silencioso

- Limite de erros do painel: resposta **429** com `Retry-After: 60` (o contrato só diz "espera de 60 s"); a falta de credencial (primeira visita do navegador) não conta como erro.
- Os dois papéis (`morador`, `familiar`) têm as mesmas permissões.
- Motivos extras em `mensagem_rejeitada`: `porta_desconhecida` (sem chave ou sem linha no banco), `estado` (texto fora da lista) e `topico`; `t` fora de 0 a 01/01/2100 é rejeitado como `json` (evita erro do banco).
- O evento `estado: offline` (Last Will, publicado pelo broker) **não** atualiza `ultimo_sinal`.
- "Tentativas" (visões e `/api/resumo`) são os eventos de origem diferente de `painel`.
- `preparar.py --usuarios` aceita `nome` ou `nome:papel`; sem papel, vale o próprio nome se for `morador`/`familiar`, senão `familiar`.
- O firmware deve usar, em `config_<id>.h`, os nomes `ID_PORTA`, `MQTT_SERVIDOR`, `MQTT_PORTA`, `MQTT_USUARIO`, `MQTT_SENHA`, `CHAVE_HMAC_HEX` e `CERT_CA_PEM`, os mesmos de `firmware/fechadura/config.example.h` (o contrato não fixa os nomes).
