# Ferramentas de computador do protótipo

Contrato: [`../PROTOCOLO.md`](../PROTOCOLO.md). Todos os comandos rodam de dentro desta pasta (`Prototipo\ferramentas`), com `py`. Dependências já instaladas: `paho-mqtt` 2.x, `pyserial`, `numpy`, `scipy`, `matplotlib`.

| Arquivo | Para quê |
|---|---|
| `protocolo.py` | referência do contrato (mensagens assinadas, verificador, decisão); as outras ferramentas o importam |
| `simulador_porta.py` | porta falsa que fala o protocolo com um broker (testa o servidor sem firmware) |
| `captura_serial.py` | recebe a captura bruta da Seção 7 e grava CSV + JSON |
| `analise_comum.py` | envoltória, regra de início, leitura dos CSV, sinal sintético |
| `analisar_t1.py` | T1: sinal e ADC, escolha da faixa de detecção |
| `analisar_t2.py` | T2: detecção, ritmo, decisão, EER |
| `exportar_trecho_base.py` | leva uma gravação da base pública (já em `Codigo\dados\`) ao formato dos CSV |
| `testes\` | testes automáticos |

## Simulador da porta

```
py simulador_porta.py --servidor 192.168.0.10 --id porta1 --senha SENHA --chave <64 hex> --ca ..\servidor\certs\ca.crt --quantidade 20
py simulador_porta.py --servidor 127.0.0.1 --sem-tls --id porta1 --chave <64 hex> --quantidade 12          # broker local, porta 1883
py simulador_porta.py ... --modo repeticao    # reenvia a mensagem anterior  -> servidor rejeita "repeticao"
py simulador_porta.py ... --modo adulterada   # 1 byte trocado ("mac") e mac cortado ("formato")
py simulador_porta.py ... --modo relogio --desvio-relogio 120     # "janela"
```

- A chave também pode vir de `--chaves ..\servidor\nodered\segredos\chaves.json`. A senha, de `--senha` ou da variável `FECHADURA_SENHA`.
- `--sem-verificar-nome` aceita o certificado mesmo que o nome do servidor não conste (só teste).
- A sequência dos eventos fica em `estado_simulador_<id>.json` (blocos de 64): reiniciar o simulador não repete `s`. Apague o arquivo só se zerar o banco.
- Comandos recebidos (`abrir`, `cadastrar`) são verificados pelas regras da Seção 4.2; o evento `painel` sai em seguida. O cadastro é simulado (`--k`, padrão 6, e 3 s de espera).
- Ao terminar imprime quantos eventos de cada tipo de falha foram enviados; conferir contra `mensagem_rejeitada` no banco.

## Captura pela serial

```
py captura_serial.py --porta-serial COM7 --fs 4000 --segundos 30 --material "porta de madeira" --posicao "centro, 1,2 m do chao" --quem Rafael --condicao "T1 batida isolada" --saida t1_porta_centro
py captura_serial.py --porta-serial COM7 --ao-vivo          # barras com o nivel do sinal; nao grava
py captura_serial.py --arquivo-bruto fluxo.bin --saida x     # decodifica um fluxo salvo (--salvar-bruto fluxo.bin ao capturar)
py captura_serial.py --demo --saida demo                     # SINTETICO, sem placa
```

460800 baud; envia `c` e a linha `fs canais segundos`; `--nao-iniciar` só escuta. **Recusa a COM5** (porta de gravação da placa) a menos que se passe `--forcar-porta`: pare qualquer monitor serial antes. Saída: `<saida>.csv` (`t_us,ch1[,ch2]`) e `<saida>.json` (fs, canais, data, hora, material, posição, quem bateu, condição, quadros perdidos, XOR errado, `#FIM`).

## Análise

```
py analisar_t1.py t1_porta_centro.csv                         # tabela .md/.csv/.json e figura .png ao lado do CSV
py analisar_t2.py t2_ritmo.csv --k 6 --padrao auto            # 3 primeiras tentativas = cadastro, o resto e testado
py analisar_t2.py t2_dono.csv --k 6 --padrao auto --impostor t2_impostor.csv --delta 0.12     # com EER
py analisar_t1.py --demo --saida demo_t1                      # SINTETICO
py analisar_t2.py --demo --saida demo_t2                      # SINTETICO
py exportar_trecho_base.py --gravacao 0 --saida trecho_base   # base publica -> CSV; depois analisar_t1.py trecho_base.csv
```

- T1 pede batidas isoladas (≥ 2,5 s entre elas, 10 ou mais). T2 pede várias tentativas do mesmo ritmo separadas por mais de 1,5 s.
- `--faixa LO HI` em T2 muda a faixa (padrão 225 375, a do firmware). `--padrao 0.1,0.2,...` usa um padrão já conhecido.
- Resultados de `--demo` e dos arquivos com `"sintetico": true` saem rotulados "SINTÉTICO". Só valem como teste da ferramenta.
- Se a captura perdeu quadros, as lacunas são preenchidas por interpolação (aviso no JSON, `lacunas_preenchidas`): descarte capturas com muitas perdas.

## Testes

```
py -m unittest discover -s testes -v
```
Os dois últimos testes sobem um broker `amqtt` local (porta 18832, sem TLS) e rodam o simulador de verdade contra ele; são pulados se o `amqtt` não estiver instalado. Levam cerca de 1 minuto no total.
