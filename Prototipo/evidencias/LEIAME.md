# Evidências de 10/12/2026

Resumo e leitura em [`../RESULTADOS_10-12-2026.md`](../RESULTADOS_10-12-2026.md). Nenhum arquivo daqui contém senha, chave ou certificado (conferido).

| Arquivo | O que é |
|---|---|
| `serial_placa_2026-12-10_rede.log` | placa ligando: Wi-Fi, relógio e MQTT conectados |
| `serial_placa_2026-12-10_teste_decisao.log` | primeiro teste de cadastro e decisão pela serial |
| `placa_rede_2026-12-10_teste1.log` | teste 1 completo: cadastro, aceitos, rejeitados, bloqueio, estado final |
| `banco_2026-12-10_teste1.txt` | os mesmos eventos lidos do PostgreSQL, com o atraso de gravação |
| `placa_rede_2026-12-10_comandos.log` | teste 2: comandos do painel aceitos e comandos inválidos recusados pela placa |
| `teste_servidor_2026-12-10.log` | teste 3: servidor com porta simulada (conexões, ACL, 90 válidos, 60 rejeitados) |
| `mosquitto_2026-12-10.log` | registro do broker: conexão TLS da placa, publicações, comandos entregues |
| `serial_placa_2026-12-10_boot_nucleo_errado.log` | placa reiniciando em laço com o núcleo errado (guardado só como registro do erro) |
| `telas/interface_batidas_2026-12-10.png` | interface de captura com a placa conectada ao broker |
| `telas/painel_2026-12-10.png` | painel web com os eventos publicados pela placa |
| `telas/foto_prototipo_recorte.jpg` | recorte da foto da montagem usado no texto |
