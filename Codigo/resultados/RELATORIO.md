# Relatório do laboratório (versão de 01/12/2026) — o que é REAL, o que é SIMULADO, o que mostra

Código em `Codigo/`, resultados brutos nesta pasta. Dados baixados ficam fora do git só pelo tamanho (`Codigo/dados/LEIAME.md`).

> **Esta versão substitui a de 13/11 e 17/11/2026.** A revisão de 01/12/2026 conferiu o texto contra o código e achou **quatro erros que mudavam os números**. Tudo o que depende dos dados reais foi extraído e rodado de novo. Os números antigos (EER 0,18 a 0,19; "o fundo causa os falsos disparos"; "FAR da mesma família igual ao geral"; "melhor de k tentativas 0,71") **não valem mais**.

## Rótulos
- **REAL (R)** = base pública de Hettstedt et al. 2026 (Zenodo 20408458, CC BY 4.0): 15 pessoas, 150 gravações contínuas de batidas (80,9 min), 1.500 batidas anotadas, 4 piezos sob uma **mesa** (não porta), 1 kHz.
- **SIMULADO (S)** = pessoas, eventos de ruído, ritmo, rede, ESP32 e frota. Só medem o que as premissas assumem.

## Os quatro erros corrigidos em 01/12/2026

1. **Extração das batidas (`extract_real.py`).** A versão de 13/11 procurava o pico a até 120 ms da marcação de tempo dos autores. Em **13 das 150 gravações** a marcação fica cerca de 0,3 s **antes** da batida (ela indica o começo da janela de 1 s dos autores). Resultado: **130 das 1.500 janelas (8,7%) não continham a batida**, só o fundo. Correção: `realcont.py` acha o início de cada batida no próprio sinal e casa com a marcação (1.500 de 1.500 casadas; 14 batidas não anotadas achadas); as janelas agora são alinhadas ao início (60 ms antes, 240 ms depois).
2. **Ruído (`exp_noise.py`, aposentado).** O fundo era montado com blocos ociosos de 300 ms em ordem aleatória. A oscilação lenta da mesa muda de fase em cada emenda e vira um degrau: **85% a 92% dos "falsos disparos do fundo" caíam a até 10 ms de uma emenda**. Era artefato. Correção: `exp_deteccao_real.py` roda nas gravações contínuas, sem emendas.
3. **"Mesma família" (`exp_scale.py`, aposentado).** Comparava quaisquer duas pessoas com o rótulo −1 (sem família), ou seja, pares aleatórios. Correção em `exp_populacao.py`: só pares que de fato são da mesma família, e os quase gêmeos à parte.
4. **"k tentativas" (`exp_attacks.py`, aposentado).** Usava k pessoas diferentes, uma tentativa cada, e chamava de "um impostor com k tentativas". Correção: os dois casos em separado. A "repetição de gravação" saiu (com reprodução perfeita o resultado é 1 − FRR por construção).

Também corrigido: a matriz da LDA tem **no máximo 9 componentes** com 10 pessoas de treino (o texto dizia 14).

## 1. O que a base é de verdade (lido dos arquivos)
- As 10 "sessões" de batida de cada pessoa foram gravadas **em sequência, em 6 a 9 minutos** (campo `datetime` dos `.xdf`). **Cadastro e teste são sempre do mesmo dia.**
- As pessoas foram gravadas em **7 dias diferentes** (27/10 a 05/11/2025). Só 3 grupos compartilham o dia (5, 4 e 2 pessoas): **17 pares do mesmo dia, 88 de dias diferentes**. `datas_gravacoes.py` gera `_datas_gravacoes.json`.
- Batidas isoladas, uma a cada 2,7 s (mediana). A base **não tem ritmo**.

## 2. Sinal e detecção (`exp_deteccao_real.py`, `exp_faixa_deteccao.py`)
- **Decaimento (R):** na faixa de 20 a 220 Hz a energia cai a 50% em 322 ms e a **10% em 1,41 s**; em 225 a 375 Hz, a 10% em **0,13 s**. Fundo silencioso: −47 dB do pico (20 a 220 Hz).
- **Limiar de nível (regra antiga), R:** k=6 detecta 97,0% mas dispara 2,4 vezes a mais por batida (na cauda); k=12: 69,1% e 0,8.
- **Regra de início** (energia dos próximos 8 ms > razão × média dos 100 ms anteriores e > piso de 10% do pico do cadastro):
  - 20 a 220 Hz, razão 3: 100% das isoladas, mas só **2,5%** dos ritmos de 6 batidas segmentados (cada batida cai na cauda da anterior);
  - **225 a 375 Hz, razão 3 (regra final): 99,1% das 1.213 batidas isoladas, 0,001 repetido por batida, 95,1% dos 720 ritmos segmentados**, erro mediano de 1 ms nos intervalos.
- **Referência (*baseline*) nos ritmos (`exp_ritmo_nivel.py`, novo em 01/12 à noite):** o limiar de nível, aplicado aos mesmos 720 ritmos montados, acerta **0,0%** com k=6 (as 6 batidas detectadas em 2,6% dos ritmos; 10,5 disparos a mais por ritmo) e **0,6%** com k=12 (8,6%; 5,5). Com isso a comparação com a regra de início fica na mesma base.
- **Com eventos simulados (S):** regra final 99,1% e **0,4 falso por hora**; a mesma regra na faixa baixa, 22,9 por hora.
- Limites: 5,9 min de silêncio real (nenhum disparo, pouco para estimar taxa); o ritmo é montado pela **soma linear** de batidas reais (premissa); a referência de início vem da mesma família de regra.

## 3. Vibração como identidade (`exp02_real_algos.py`, `exp01_real.py`, `exp_sweep.py`, `exp_validade_real.py`, `exp_ocasiao.py`, `exp_tentativas_real.py`)
- **Protocolo usual (R):** LDA aprendida em 10 pessoas, teste em 5, cadastro nas sessões 1–2: **EER 0,13** a 1 kHz (0,07 a 0,20), 0,12 a 250 Hz; rede tiny 0,14 a 0,17 (ReLU ≈ PAU; int8 ≈ float); modelo só do usuário 0,13 a 0,16. Varredura de 225 configurações: canais 0,29 / 0,21 / 0,16 (1, 2, 4) e janela 0,30 / 0,22 / 0,14 (60, 120, 240 ms); bits e taxa acima de 125 Hz quase não mudam.
- **Controle 1 (fundo):** o mesmo protocolo em 875 janelas **sem batida** dá **EER 0,19**. O fundo sozinho "reconhece" a pessoa.
- **Controle 2 (par a par, LDA nas outras 13):** pares de **dias diferentes: 0,02**; pares do **mesmo dia: 0,26** (de 0,00 a 0,76). Fundo: 0,08 e 0,39.
- **Teste de permutação (`exp_ocasiao.py`, novo em 01/12 à noite):** trocando os dias entre as pessoas 10.000 vezes, a diferença observada entre pares do mesmo dia e de dias diferentes (0,238 nas batidas; 0,315 no fundo) não é igualada nenhuma vez: **p = 0,0001** nos dois casos.
- **Onde está o efeito do dia:** bandas abaixo de 150 Hz + razão entre canais: 0,02 × 0,25; **bandas a partir de 150 Hz: 0,20 × 0,21** (sem efeito do dia).
- **Tentativas (R), limiar por usuário com FRR de 10%, 6 batidas por tentativa:** impostor do mesmo dia aceito em **50%** (1 tentativa), 63% (3) e 67% (5); de dias diferentes: 1,5%, 2,5% e 3,2%. Seis batidas em vez de uma: EER 0,31 → 0,29.
- **Conclusão:** o EER de 0,13 mede sobretudo o **dia da gravação**. Com o dia controlado, a vibração a até 500 Hz é um fator fraco (EER 0,21 a 0,26).

## 4. População simulada (`calibrate2.py`, `gen10k.py`, `exp_populacao.py`)
- Gerador **ancorado** (não calibrado por variância): α = 1,6 e α_s = 1,0 reproduzem o EER de 0,26 entre pessoas do mesmo dia e a razão sessão/batida de 0,83. Não é previsão independente.
- 10.000 pessoas (15 descartadas), LDA em 2.000, teste em 7.985: EER 0,19, igual de 5 a 7.985 pessoas (verificação um para um não depende do tamanho do grupo).
- Pior caso cresce com a população: mais parecido entre 10 / 100 / 1.000: 0,48 / 0,65 / 0,74. **Mesma família: 0,52. Quase gêmeos: 0,80.**
- FRR de 10%: FAR por batida 0,30; mesmo impostor com 1 / 3 / 5 tentativas: 0,26 / 0,43 / 0,51; k pessoas diferentes: 0,26 / 0,55 / 0,69.
- Ritmo (modelo de `rhythm.py`, tudo premissa): EER 0,014 contra quem não conhece; 0,49 a 0,04 contra quem ouviu (erro do ouvinte de 0 a 0,4); no limiar do ingênuo o ouvinte passa em 99%, 87%, 45% e 8%. Fusão sob independência assumida: 0,22 a 0,03.

## 5. ESP32 (modelo), rede, broker e banco (`exp_esp32.py`, `exp_iot.py`, `exp_broker.py`) — sem mudança desde 17/11
- ESP32: modelo de recursos em faixas, não emulador. RAM 1,5 a 11,3 KB, flash 0,6 a 4,7 KB, 0,1 a 7,9 ms; o TLS (36 a 70 KB) domina; a bateria é o fator crítico.
- Protocolo: só HMAC + sequência + janela rejeita todos os ataques. Frota de 10.000, QoS 1, 5% de perda: 3,08 M entregues, 162 mil duplicatas descartadas, p99 de 4,06 s. QoS 0 perde a taxa de perda; QoS 1 entrega 99,7% com 30% de perda (p99 de 12 s). Relógio: até 25 s passa, a partir de 31 s tudo é rejeitado.
- Broker real (amqtt, sem TLS nem ACL, loopback): 500/500, 50 repetições rejeitadas, p50 1,4 ms.
- Banco (SQLite): 308 linhas por porta por dia, 288 delas sinais de vida. **Não simulado:** quedas longas de rede e QoS 2.

## O que isso muda no trabalho
1. **Detecção:** usar a regra de início numa faixa de decaimento curto, escolhida por medida na porta.
2. **Vibração:** não se sustenta como segundo fator com sinal de até 500 Hz. Hipótese a medir no protótipo: a informação de quem bate está em frequências mais altas (amostrar acima de 1 kHz).
3. **Método:** qualquer coleta própria precisa **intercalar as pessoas na mesma ocasião** e **repetir cada pessoa em dias diferentes**; rodar os dois controles (janelas sem batida; pares por ocasião).
4. **Segurança:** contra quem ouviu o ritmo, o que existe hoje é bloqueio, alerta e registro.

## Como refazer tudo
```
py realcont.py            # inícios das batidas nas gravações contínuas
py extract_real.py        # janelas alinhadas ao início
py datas_gravacoes.py     # data e hora de cada gravação
py exp01_real.py ; py exp02_real_algos.py ; py exp_sweep.py ; py calibrate.py
py exp_validade_real.py ; py exp_ocasiao.py ; py exp_tentativas_real.py
py exp_deteccao_real.py ; py exp_faixa_deteccao.py ; py exp_ritmo_nivel.py
py calibrate2.py ; py gen10k.py 10000 1.6 1.0 1 dados/pop10k_1000Hz.npz ; py exp_populacao.py dados/pop10k_1000Hz.npz
py exp_esp32.py ; py exp_iot.py ; py exp_broker.py
```
Aposentados (ficam no git só como histórico): `exp_noise.py`, `exp_scale.py`, `exp_attacks.py`.
