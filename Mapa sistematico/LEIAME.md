# Mapa sistemático (17/11/2026)

← Voltar para o [artigo](../LEIAME.md) · [Texto](../Texto/) · [O que falta](../O%20que%20falta%20-%20P2%20e%20artigo.md)

Feito em **17/11/2026** para a Seção 2 do texto (P2 = artigo). Complementa o *snowballing* de 13/11/2026 ([Estado da arte](../Estado%20da%20arte%20-%20snowballing.md)). **Não substitui o Scopus**: ver a limitação abaixo.

## Base e por que essa base

- **Semantic Scholar**, API de busca em lote (`graph/v1/paper/search/bulk`), busca em **título e resumo**, período **2015 a 2026**. Aceita a cadeia booleana inteira numa requisição.
- O OpenAlex foi tentado primeiro (`oa_map2.py`), mas desde 2026 cobra créditos (1.000 por dia, 10 por página) e limita cadeias a 5 operadores; só foi usado para as contagens iniciais.
- **Limitação medida:** o Semantic Scholar não traz o resumo de trabalhos de várias editoras (IEEE, Springer), que o retiram. Para eles a busca só alcança o título. Por isso 4 dos 12 controles não apareceram. **A mesma busca precisa ser feita no Scopus pelo Portal CAPES antes de submeter** (o aluno precisa entrar com a conta; eu posso conduzir a busca no navegador depois do login).

## Cadeias e resultados (17/11/2026)

| Mapa | Cadeia | Resultados |
|---|---|---|
| M1 (batida + porta/IoT) | `(knock \| knocking \| tap \| tapping \| rhythm \| rhythmic \| vibration \| vibrations) + (authentication \| unlock \| keyless \| "access control") + (door \| lock \| locks \| IoT \| "Internet of Things" \| "smart home" \| microcontroller \| embedded)` | 370 |
| M3 (ritmo e batida em geral) | `(knock \| knocking \| rhythm \| rhythmic \| "tap rhythm" \| "tapping rhythm") + (authentication \| password \| passwords \| unlock)` | 600 |
| M2 (restrição: microcontrolador) | `(TinyML \| "tiny machine learning" \| microcontroller \| microcontrollers \| MCU) + (authentication \| biometric \| biometrics \| "user identification" \| "user verification") + (vibration \| accelerometer \| piezo \| piezoelectric \| tap \| knock \| "time series" \| gesture)` | 64 |
| União | — | **920** distintos |

## Triagem

1. **Etapa 1 (automática, título):** um termo de entrada (knock, tap, rhythm, vibrat, touch, finger, hand, piezo, accelerometer) **e** um termo de segurança (auth, unlock, password, identif, verif, access, lock, keyless, biometr, login, secur) → **137**.
2. **Etapa 2 (manual, título + resumo quando a base tem):**
   - **Inclui:** autenticação ou identificação de pessoa por batida, toque, ritmo ou vibração mecânica; biometria ou vibração em microcontrolador.
   - **Exclui:** *port knocking* (rede), digitação em teclado (*keystroke*), ritmos fisiológicos (ECG, circadiano, respiração), voz, outras áreas (química, turbinas, medicina).
   - → **52 incluídos**, dos quais **11 lidos por completo** (fichas em `Fichas de leitura.md` e, para os 2 novos, abaixo).
3. Decisões gravadas em `triagem.py` (índices) e `triagem_final.json` (lista). Para refazer: `python s2_map.py ...` (as 3 cadeias) e depois `python triagem.py`.

## Controles (trabalhos já conhecidos que a busca deveria achar)

8 de 12 apareceram: HandKey, RhyAuth, Yang 2022, VibWrite, HandPass, mmRhythm, Harsha Vardhini, Bad Sounds.
Ausentes: **TapSongs** (2009, fora do período), **Barsha 2019** (não trata de batida; veio da busca de fechaduras), **Fingerbeat** e **TapMeIn** (resumo retirado pela editora na base).

## Achados que mudam o texto

- **Ardiansyah et al. 2026 (Jurnal Jartel)** — lido: ESP32 + piezo na face externa de uma porta-modelo de madeira, código de batida pré-programado, voz por Android, Firebase, foco em inclusão (idosos, pessoas com deficiência). Avaliação: 10 tentativas, 90%, 1,5 s; **sem impostores, sem imitação, sem criptografia descrita**. É o mais próximo em objeto e público.
- **Aydemir e Toslak 2019 (BAJECE)** — lido: botão sensível a força na porta, ritmo + força, LattePanda (Windows) + Arduino + C#; 2 cadastrados, 13 tentando, 50 tentativas, 87,5%; **6 pessoas entraram depois de verem como o dono batia**.
- **Arora et al. 2025 (IEEE IITCEE)** — só resumo: **mesmo hardware** (ESP32, piezo, servo), padrão de batida configurável, OTP no celular. Sem métricas no resumo. **Ler pelo CAPES.**
- **Xu et al. 2024 (IEEE ICMC, Meta Computing)** — só resumo: autenticação por **vibração da batida** para "qualquer dispositivo IoT", rede *triplet* + meta-aprendizado para independer da posição. **Maior ameaça à novidade; o resumo não diz onde roda. Ler pelo CAPES antes de submeter.**
- Grupo E (microcontrolador) tem só 3 trabalhos, nenhum de batida: reforça a lacuna "verificação de batida em MCU com métricas".

## Trabalhos incluídos (52)

### A. Sistemas físicos de acesso por batida ou ritmo (10)

| Ano | Trabalho | Veículo | Lido |
|---|---|---|---|
| 2018 | Security System Based on Knock-Pattern Using Arduino and GSM Communication | — | não |
| 2017 | A study on the P.H.A.S (Piezoelectric energy Harvesting based Access control System) using motor vibration | International Conference on Control, Automation and Systems | não |
| 2017 | Knock Knock to Unlock: A Human-centered Novel Authentication Method for Secure System Fluidity | International Conference on Tangible, Embedded, and Embodied Interaction | não |
| 2019 | Unlock A Device with Pressure and Rhythm Based Password | Balkan Journal of Electrical and Computer Engineering | sim |
| 2025 | Knock Detecting Door Unlock System using IOT | 2025 International Conference on Intelligent and Innovative Technologies in Computing, Electrical and Electronics (IITCEE) | não |
| 2019 | A New Approach to Smart Knock Detection Based Security System for Door Lock | — | não |
| 2026 | Integration of Voice Recognition and Knock Code in an IoT-Based Smart Door System for Inclusive Security | Jurnal Jartel Jurnal Jaringan Telekomunikasi | sim |
| 2017 | Knock Based Security System | — | não |
| 2025 | Patternized Secret Knock Detecting Smart Door Lock System | International Journal of Latest Technology in Engineering Management &amp; Applied Science | sim |
| 2021 | “Branket” Design as a Safe Deposit Box Security System using Arduino-Based Tap Sensor | Advance Sustainable Science, Engineering and Technology | não |

### B. Vibração como biometria (14)

| Ano | Trabalho | Veículo | Lido |
|---|---|---|---|
| 2017 | VibWrite: Towards Finger-input Authentication on Ubiquitous Surfaces via Physical Vibration | Conference on Computer and Communications Security | sim |
| 2016 | Touch-and-guard: secure pairing through hand resonance | Ubiquitous Computing | não |
| 2024 | HandKey: Knocking-Triggered Robust Vibration Signature for Keyless Unlocking | IEEE Transactions on Mobile Computing | sim |
| 2021 | Notification privacy protection via unobtrusive gripping hand verification using media sounds | ACM/IEEE International Conference on Mobile Computing and Networking | não |
| 2023 | Data-Augmentation-Enabled Continuous User Authentication via Passive Vibration Response | IEEE Internet of Things Journal | sim |
| 2024 | BudsAuth: Toward Gesture-Wise Continuous User Authentication Through Earbuds Vibration Sensing | IEEE Internet of Things Journal | não |
| 2021 | Enabling Finger-Touch-Based Mobile User Authentication via Physical Vibrations on IoT Devices | IEEE Transactions on Mobile Computing | sim |
| 2025 | TaPIN: Reinforcing PIN Authentication on Smartphones With Tap Biometrics | IEEE Transactions on Mobile Computing | não |
| 2020 | VibAuth: Enabling Accurate, Usable, and Deployable User Authentication by Leveraging Vibration | Information and Communication Technology Convergence | não |
| 2016 | PIN number-based authentication leveraging physical vibration: poster | ACM/IEEE International Conference on Mobile Computing and Networking | não |
| 2025 | Low-Effort Handheld Device User Authentication Using Musical Sounds | IEEE Internet of Things Journal | não |
| 2024 | Physical Vibration-Enabled Secure Interaction Technology for IoT Devices | International Conference on Mathematics and Computing | não |
| 2019 | VIBAUTH - PHYSICAL VIBRATION BASED USER AUTHENTICATION LEVERAGING DEEP LEARNING | — | não |
| 2018 | Good vibrations: accessing â€ ̃smartâ€TM systems by touching any solid surface | — | não |

### C. Autenticação por ritmo (24)

| Ano | Trabalho | Veículo | Lido |
|---|---|---|---|
| 2015 | Your song your way: Rhythm-based two-factor authentication for multi-touch mobile devices | IEEE Conference on Computer Communications | sim |
| 2017 | Thumprint: Socially-Inclusive Local Group Authentication Through Shared Secret Knocks | International Conference on Human Factors in Computing Systems | não |
| 2022 | SmartEar: Rhythm-Based Tap Authentication Using Earphone in Information-Centric Wireless Sensor Network | IEEE Internet of Things Journal | não |
| 2020 | RF-Rhythm: Secure and Usable Two-Factor RFID Authentication | IEEE Conference on Computer Communications | não |
| 2020 | Robustness of Rhythmic-Based Dynamic Hand Gesture with Surface Electromyography (sEMG) for Authentication | Electronics | não |
| 2023 | Rhythmic RFID Authentication | IEEE/ACM Transactions on Networking | não |
| 2020 | Knock, Knock. Who's There? On the Security of LG's Knock Codes | SOUPS @ USENIX Security Symposium | sim |
| 2015 | Knock x knock: the design and evaluation of a unified authentication management system | Ubiquitous Computing | não |
| 2023 | Adding Knock Code Technology as a Third Authentication Element to a Global Two-factor Authentication System | 2023 5th International Conference on Smart Systems and Inventive Technology (ICSSIT) | não |
| 2020 | Woodpecker: Secret Back-of-Device Tap Rhythms to Authenticate Mobile Users | IEEE International Conference on Systems, Man and Cybernetics | não |
| 2021 | Smartwatch User Authentication by Sensing Tapping Rhythms and Using One-Class DBSCAN | Italian National Conference on Sensors | não |
| 2023 | Knock-to-Enter Authentication: A Rhythm-Based Smartphone Authentication Mechanism | Annual Conference of the IEEE Industrial Electronics Society | não |
| 2016 | A rhythm-based access control system for secure wellness services | Journal of Supercomputing | não |
| 2017 | Empirical Evaluation of Rhythm-Based Authentication Method for Mobile Devices | International Conference on Network-Based Information Systems | não |
| 2015 | Proposal of Rhythm Authentication Method Using Users Classification by Self-Organizing Map | International Conference on Network-Based Information Systems | não |
| 2016 | Rhythm Authentication Using Multi-touch Technology: A New Method of Biometric Authentication | International Conference on Smart Computing and Communication | não |
| 2018 | Enhanced Knock Code Authentication with High Security and Improved Convenience | KSII Transactions on Internet and Information Systems | não |
| 2025 | mmRhythm: Secure and Usable User Authentication for IoT Devices based on Hand-Tapping Patterns | IEEE Military Communications Conference | sim |
| 2024 | EM-Rhythm: An Authentication Method for Heterogeneous IoT Devices | ACM Trans. Sens. Networks | não |
| 2017 | Use of Personal Rhythm to Authenticate Encrypted Messages | — | não |
| 2020 | Window Functions in Rhythm Based Biometric Authentication | International Work-Conference on Bioinformatics and Biomedical Engineering | não |
| 2016 | Rhythm Based Authentication Model: Towards Secure and Convenient Authentication for Mobile Devices | — | não |
| 2018 | The Security Challenges of The Rhythmprint | — | não |
| 2018 | Security Enhanced Rhythm Authentication using Relative Finger-Tip Positions | — | não |

### D. Ataques (1)

| Ano | Trabalho | Veículo | Lido |
|---|---|---|---|
| 2015 | Bad Sounds Good Sounds: Attacking and Defending Tap-Based Rhythmic Passwords Using Acoustic Signals | Cryptology and Network Security | sim |

### E. Biometria ou vibração em microcontrolador (3)

| Ano | Trabalho | Veículo | Lido |
|---|---|---|---|
| 2026 | Heart Signal (ECG) as Vibration Signature for Human Authentication Using TinyML | — | não |
| 2026 | End-to-End TinyML Vibration Sensing: Quantized ResCNN on STM32L4 with SD-Card Logging and Secure LoRaWAN | International Colloquium on Signal Processing and Its Applications | não |
| 2025 | A NAS-Based TinyML for Secure Authentication Detection on SAGVN-Enabled Consumer Edge Devices | IEEE transactions on consumer electronics | não |
Os arquivos brutos da busca (JSON com resumos das editoras) não foram publicados; ficam só neste computador.
