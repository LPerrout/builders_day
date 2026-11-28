# Tarefas do Tiago (agentes e backend)

Controle pessoal. Marcar `[x]` quando pronto. Branch: `Tiago`. **Sem commit automático**: o Tiago commita.

Legenda: ✅ feito · 🔧 em andamento · ⏳ depende de outra pessoa

## ▶ Planejador: diagnóstico do dia por linha (prazo rígido 17h10)

Fonte: `TIAGO_PLANEJADOR.md`. Sugestões de **oferta** para a SMTR por linha/sentido, com evidência e aprovação humana. O que não funcionar de ponta a ponta até 17h10 fica atrás de `PLANEJADOR_ATIVO=false` e vira próximo passo no pitch. **Branch própria** (ajustes em paralelo na `main`), commits pequenos, só juntar com testes passando.

Regras de conteúdo (banca):
- **Oferta, nunca demanda** (sem bilhetagem/Jaé). Proibido "sobreservida para a demanda", "lotada". Permitido: "mais ônibus que o programado", "intervalo real acima do programado", "comboios frequentes".
- **Todo número vem do código**; o LLM só redige.
- **Mostrar a base** ("baseado em 2h40 de hoje, 1.240 passagens"). Abaixo do mínimo → "dados insuficientes", sem recomendação.
- **Nada fixo no código**: tudo sai dos dados do dia.

### 1 · Indicadores + classificação + `GET /planejamento` (até ~16h55) ✅ pronto, **falta o commit (Tiago)**
- [x] Branch `planejador` a partir da `origin/main` (`tiago/planejador` não dá: no Windows colide com a branch `Tiago`)
- [x] `backend/app/agentes/planejador.py` (novo) + contrato em `backend/app/dominio/planejamento.py` (novo, fora do `modelos.py` para não conflitar com a `main`)
- [x] Acumulador do dia: a Sentinela só guarda 8 passagens por ponto, então o Planejador recebe as mesmas passagens no `ciclo()` do orquestrador (arrays compactos, ~12 bytes por passagem, zera na virada do dia). Erro nele nunca derruba a Sentinela
- [x] Indicadores por linha/sentido (sentido = destino, como nos casos):
  - [x] `casos_hoje` por tipo (buraco, comboio, atraso), só de hoje (dia do Rio), do repositório
  - [x] `intervalo_real_mediano_min`: mediana dos intervalos entre ônibus diferentes nos pontos (mostra a regularidade)
  - [x] **`intervalo_real_medio_min` (novo, é o que entra na razão):** minutos ÷ ônibus no ponto típico (P75 do traçado). No replay de 21/11 a mediana enganava: com 1h30 de dados só cabem os intervalos curtos (798: mediana 16 min, real ~36, programado 30). Com a mediana saíam 53 `excesso_oferta` falsos; com o médio, 0
  - [x] `intervalo_programado_min`: `gtfs.intervalo_programado(shape, início, fim)` = minutos da janela ÷ viagens programadas (`frequencies.txt` + `calendar.txt` + `calendar_dates.txt`; hoje é sábado → `S_REG`; horários > 24h tratados)
  - [x] `razao_intervalo` = médio ÷ programado, e `razao_ultima_hora` (para o "sustentado")
  - [x] `veiculos_ativos`: ao vivo, frota com posição nos últimos 15 min; no replay, passagens dos últimos 15 min
  - [x] Base: `minutos_observados`, `n_passagens`, `n_intervalos` e o texto "baseado em 1h29 de hoje, 1.257 passagens"
- [x] Mínimo: ≥ 60 min, ≥ 30 intervalos **e janela ≥ 4 intervalos programados** (novo: linha de 30 min com 1h30 tem 3 ônibus por ponto); sem programação no GTFS também é `dados_insuficientes`
- [x] Classificação na ordem e com os textos do documento. Ajuste: `ok` só diz "Dentro do programado" com razão entre 0,6 e 1,5; fora disso (ex.: 249 com razão 4,9 e 0 buracos) diz "Sem sugestão: intervalo real X min contra Y programados, N buracos e M comboios hoje. Acompanhar"
- [x] `GET /planejamento` (operador logado): indicadores, classe, sugestão, base, status `pendente`, `encaminhar_para="estrategista"` na regulação, até 3 ids de casos (buraco primeiro no reforço, comboio primeiro na regulação). Ordem: classe, depois mais casos, depois maior razão
- [x] Cache de 2 min; a conta roda fora do lock (só copia os arrays)
- [x] Flag `PLANEJADOR_ATIVO` (padrão `false`; desligada → 404). Só alimenta com a flag ligada
- [x] 15 testes (`tests/test_planejador.py`): uma classe de cada, `regulacao` não vira `reforco`, excesso não sustentado, janela curta, GTFS por dia da semana e exceção, ponta a ponta, veículos ativos, cache e virada do dia, rota desligada. **135 passando**, ruff ok
- [x] Replay de 21/11 com GTFS real (1h39, 71 mil passagens, 321 casos da Sentinela): 9 `regulacao`, 87 `ok`, 445 `dados_insuficientes` (janela curta), 0 `reforco` e 0 `excesso_oferta`. Ex.: **629 → Saens Peña, regulação**: 10 comboios, intervalo real 6,4 min (mediana) contra 7,7 programados, razão 0,95, 17 veículos, 1.257 passagens. Ao vivo, com o dia inteiro, deve sair menos `dados_insuficientes`
- [ ] Ligar `PLANEJADOR_ATIVO=true` local com GPS real e ver o `GET /planejamento` (não testei ao vivo, só no replay)

### 2 · Aprovação humana (5 min) ✅ pronto, **falta o commit (Tiago)**
- [x] Toda sugestão nasce `pendente`
- [x] `POST /planejamento/{linha}/{sentido}/decisao` → `{decisao: "aceitar"|"descartar", motivo?}` (motivo até 120 caracteres), com o nome do operador logado e o horário do relógio da central. Devolve a linha com `status` (`aceita`/`descartada`) e `decisao`
  - [x] `sentido` é o destino com URL-encode (nenhum destino do GTFS tem "/"); `-` = sem sentido
  - [x] 404: sem diagnóstico hoje ou flag desligada · 409: já decidida, ou `dados_insuficientes` (sem sugestão) · 422: decisão inválida · 401: sem login
  - [x] A decisão guarda a classe e o texto da sugestão. Só vale enquanto a linha estiver na mesma classe: se ela mudar (ex.: deixa de ser reforço), a nova sugestão volta a `pendente` e a decisão antiga fica no registro (`planejador.decisoes`)
  - [x] Publica o evento `planejamento` no `/stream`
  - [x] 4 testes novos (aceitar, descartar com motivo e erros, troca de classe, rota de ponta a ponta com a flag ligada); **139 passando**, ruff ok
  - [ ] As decisões ficam só em memória e zeram na virada do dia (não vão para o Postgres nem para o `decisoes.csv`)

### 3 · Tela mínima ✅ pronta, **falta o commit (Tiago)** (fiz simples, sem combinar com o Luiz)
- [x] Aba **Planejamento** ao lado de Registro e Métricas (`components/layout/AbasOperador.tsx`). Só aparece se `GET /planejamento` não der 404: a flag do backend esconde a aba também, sem variável no frontend
- [x] `frontend/app/planejamento/page.tsx` (nova) + tipos em `lib/tipos.ts` + `api.planejamento()` / `api.decidirPlanejamento()` em `lib/api.ts` + evento `planejamento` no SSE
- [x] Topo: "Diagnóstico do dia · baseado em Xh de dados de hoje (N passagens) · sugestões sobre oferta (sem dados de demanda)", a contagem por classe e a ressalva do GPS sem traçado
- [x] Tabela: linha · sentido · classe (etiqueta: reforço vermelho, regulação laranja, excesso azul, sem ação verde) · intervalo real médio × programado (razão e mediana embaixo) · casos hoje · veículos ativos · sugestão + base · Aceitar/Descartar (o descarte pede o motivo, que é opcional). Por padrão só as linhas com sugestão; caixa "Mostrar todas as linhas"
- [x] Clique na linha → casos que sustentam a sugestão, com link `/?caso=ID` (a Fila abre o caso pelo `?caso=`, mudança de 2 linhas no `useCentral.ts` do Luiz)
- [x] Typecheck e `next build` ok. Testado no navegador com o backend local (replay 21/11, `PLANEJADOR_ATIVO=true`): aba aparece, topo, filtro, clique e links ok

### 4 · Agente redator (só se o resto estiver pronto até ~16h55)
- [ ] `rodar_agente()` com o Haiku; entrada = indicadores + 2–3 ids de casos da linha
- [ ] Saída: 2 frases de planejador citando números e ids dos casos
- [ ] Validação em código: número que não está nos indicadores → descarta e usa o texto da regra
- [ ] Teste: validação rejeita número inventado

### 5 · Fechamento (17h10)
- [ ] `pytest -q`, `ruff check .` e build do frontend passando
- [ ] Juntar na `main`; funcionou de ponta a ponta no deploy → `PLANEJADOR_ATIVO=true`, senão fica `false`
- [ ] Mandar 2 ou 3 diagnósticos reais de hoje (linha, classe, números) para o README e o pitch

## ▶ Próximos passos (a partir de 14h30 · feature freeze 15h45 · entrega 17h00)

Fonte: `TIAGO_PROXIMOS_PASSOS.md`. As peças estão prontas; **falta ligar e pôr no ar**. Hoje nada dos agentes aparece no deploy: a central ainda roda com `MOCK=true`.

Situação conferida às 14h30:
- Branch `Tiago` toda commitada (`e969c52`), 2 commits à frente e 4 atrás da `main` (o PR #2 do Luiz entrou: central ao vivo, login, previsão real, `test_frota`).
- Merge simulado: conflito em **3 arquivos**, `.gitignore`, `backend/requirements.txt` e `backend/app/dominio/modelos.py`. O resto junta sozinho, inclusive `config.py` e `repositorio.py`.
- A API de frota caiu (DDoS): os casos rodam em **replay do 21/11**. O mapa e o passageiro seguem ao vivo pela reserva GTFS-RT. Isso precisa ficar claro na tela e no README.

### 🟢 Agora (não depende de ninguém)
- [ ] **9 · `chave` dos casos:** mensagem ao time ✅ enviada. Falta:
  - [x] Atualizar a `description` de `CasoResumo.chave` em `modelos.py` (só texto): hoje diz `tipo:linha:sentido:stop_id`; o certo é `tipo:linha:destino:alvo`, em que alvo é o traçado (buraco), o par de veículos (comboio) ou o veículo (atraso)
  - [ ] README: citar o **id do caso**, não a chave
- [x] **8 · Contestação:** ✅ aprovado **aceitar como está**. O Crítico não pede mais prova (0 `pede_mais_prova` em ~12 casos); a volta de contestação fica no código. Não mexer no prompt.
- [x] **1 · Merge `main` → `Tiago`** ✅ commitado (`950ca14`) · ✅ **tudo na `main`** (`f4207ce`, conferido às 15h: `main` = `integra-agentes`, e o merge do Tiago `52ef2b7` está nela)
  - [x] `modelos.py`, mantendo **os dois lados** (só `Metricas` conflitou; o resto juntou sozinho):
    - Luiz: `Decisao.nivel`/`motivo`; `DecisaoEntrada.nivel`/`motivo` e **sem** `operador` (vem do login); `CasoResumo.progresso`; `Ponto.lat`/`lon`; `Metricas.aguardando_operador`/`casos_hoje_por_tipo`/`tempo_medio_etapa_ms`.
    - Tiago: `Recibo` e `CasoDetalhe.recibos`; os campos de `Metricas` antes × depois do Aprendiz (`concordancia_antes_aprendiz`, `concordancia_depois_aprendiz`, `decisoes_*_aprendiz`, `aceitas_sem_ajuste`, `regras_ativas`).
  - [x] `requirements.txt`: `httpx` + `gtfs-realtime-bindings`. `.gitignore`: `backend/dados/` + `saidas/`; `.env` continua ignorado.
  - [x] `DecisaoEntrada` sem `operador`: nada quebrou. O Luiz já passa o operador do login para `registrar_decisao`, e `Decisao` continua com `operador`.
  - [x] Backend: **87 testes passando**, ruff ok (precisou instalar `gtfs-realtime-bindings` local). Frontend: `npm ci` + typecheck + build ok.
  - [x] Commit do merge e push da `Tiago`
  - [x] Orquestrador commitado e no GitHub (`d2ffd22`)
  - [x] Agente do passageiro commitado (`64db15f`)
  - [x] **Merge `integra-agentes` (Luiz) → `Tiago`** ✅ commitado (`52ef2b7`); depois `Tiago` → `integra-agentes` (`f09b231`, `c2eea9f`) → `main`
    - [x] 3 commits novos do Luiz (14h26–14h46): casos ao vivo sem mocks (`nucleo/passagens_ao_vivo.py`), Central com o estado da detecção, rótulos honestos, `Canal` seguro entre threads, `MOCK=false` por padrão (testes seguem com `MOCK=true`)
    - [x] Conflitos: `modelos.py` e `requirements.txt` (triviais), `main.py` e **dois `orquestrador.py`**
    - [x] Orquestrador juntado: fica o fluxo do Tiago (3 votos do Crítico, contestação, Aprendiz, recibos, tetos por ciclo/hora/paralelo) com o do Luiz por dentro: fonte ao vivo `FonteAoVivo`, aquecimento de 15 min, espera do GTFS, fonte "sentinela" em `/fontes` com o estado, ids `AV-`, sem chave → alta vai ao operador com o motivo, aviso automático via `publicar_automatico`. Leitura da frota numa thread (não trava a API)
    - [x] Reserva: `SENTINELA_FONTE=replay` volta ao replay do 21/11 (relógio próprio em `relogio_replay`). Sem `FONTES_AO_VIVO`, replay
    - [x] Dados: um só lugar, `backend/dados_historicos/` (o do Luiz, já no Dockerfile); `app/dados_replay/` removido (arquivos idênticos)
    - [x] **109 testes passando** (+3: aquecimento, sem chave, montar ao vivo), ruff ok
    - [x] Teste ao vivo de verdade (GPS real, sem chave, 7 min): GTFS carrega em ~2 min; depois ~1.600 ônibus (1.640 com traçado) e **7.419 passagens** em 6 min, aquecimento contando ("começa a detectar em 9 min"). Não esperei os 15 min para ver os primeiros casos `AV-`: conferir no deploy
  - [x] Agentes na `main` ✅
  - [ ] `git stash pop` para voltar a linha do `.gitignore` que ignora `mensagem_chave_casos.md` (ficou guardada no stash durante o merge)

### 🟡 Adiantar agora, fechar depois do merge
- [x] **2 + 3 · Orquestrador** (`backend/app/agentes/orquestrador.py`), ligado no `main.py` quando `MOCK=false`. 10 testes (`tests/test_orquestrador.py`); **97 no total**
  - [x] Ciclo a cada 20 s de relógio: `fonte.novas_ate(agora)` → Sentinela → `GerenciadorCasos.aplicar` (aberto, atualizado, reaberto, encerrado).
  - [x] Caso novo gravado e publicado na hora, com progresso "Sentinela detectou": o alerta não espera os agentes.
  - [x] Seleção: só alta e média; no máximo **3 por ciclo** por risco; **3 em paralelo** (semáforo); teto de ~**60 investigações/hora**. O resto fica "registrado" e entra no `eventos.csv`.
  - [x] Caso reaberto ou atualizado só volta aos agentes se a prioridade **subiu**.
  - [x] Por caso: Investigador → (se `em_revisao`) Crítico com `regras_do_manual` → (se `pede_mais_prova`) 1 volta com `contestacao=` → `politica.encaminhar()` → gravar e publicar com `passos`, `recibos` e progresso de cada etapa.
  - [x] Aviso auto-publicado quando a política der `publicado` (`repositorio.publicar_aviso`, novo)
  - [x] Qualquer exceção vira `nao_verificado` com o erro no progresso. O laço nunca cai.
  - [x] Testes com agentes falsos
  - [x] Não precisou de `montar_caso_detalhe`: o `progresso` do Luiz é calculado dos `passos`; uso `repositorio.salvar_caso` e `eventos.publicar` reais
  - [x] Teste local com modelos reais (`MOCK=false`, 4 min, replay 21/11 a partir de 10h20 do Rio): 53 casos da Sentinela, 12 selecionados, 10 investigados, **6 no operador como "contestado"**, 3 arquivados pela política, 0 erros, **US$ 0,05** (≈ US$ 0,75/h). Cards: "Sentinela detectou → Investigador (N consultas) → Provas checadas → Crítico enfraquece → Encaminhado", com 4–10 recibos cada
  - [ ] Notado: o card conta "consultas" somando todos os passos do Investigador (inclui "pensou"/"resposta"); é do `progresso()` do Luiz, só cosmético
  - [x] Notado: quase todo caso investigado sai "enfraquece" → contestado (6 de 10; com o teto de 60/h daria ~36 casos/h no operador, contra a meta de ≤ 6/h da EEMUA 191 na central)
  - [x] **Corrigido na política** (`politica.py`, `_risco_alto`): "enfraquece" de baixo impacto vira `arquivado` com motivo "Registrado sem operador…". Só vai ao operador como contestado o "enfraquece" com aviso **ativo** ou aviso genérico em **> 5 pontos**, e todo `pede_mais_prova`. Prompt do Crítico **não mexido**. 5 testes em `test_politica.py`; **113 no total**
  - [ ] Rodar de novo o teste local real (`MOCK=false`, 4 min) para medir quantos casos/h chegam ao operador agora
- [x] **6 · Relógio do replay**: com `MODO=replay` e `REPLAY_INICIO` num dia gravado (21/11), o orquestrador usa o relógio da central. Senão (ex.: `MODO=ao_vivo`, que é o padrão da `main` para mapa e passageiro ao vivo), usa um relógio de replay próprio a partir de `SENTINELA_REPLAY_INICIO` (padrão 2026-11-21T13:20Z), em `estado.orquestrador.relogio_replay`
  - [ ] ⏳ Luiz: com `MODO=ao_vivo`, mostrar na central o horário de `estado.orquestrador.relogio_replay.agora()` junto dos casos e o selo "replay de 21/11" (regra do desafio). Os `detectado_em` dos casos são de 21/11
  - [x] Dados do replay em `backend/app/dados_replay/` (3 arquivos, ~2,4 MB, não ignorados pelo git): entram na imagem pelo `COPY app`
- [x] **4 · Gancho do Aprendiz**: o próprio laço confere a cada ciclo; com 3 decisões novas roda o Aprendiz em segundo plano, salva as regras e publica "manual". Não precisou mexer na rota do Luiz

### 🟢 Para o Marcos (até 15h15; é o primeiro a sair se atrasar)
- [x] **5 · `responder_passageiro(texto, lat=None, lon=None, historico=None) -> str`** em `backend/app/agentes/passageiro.py` (ainda fora do git; o `orquestrador.py` passou a guardar as ferramentas em `o.ferramentas` para o passageiro usar `alternativas`)
  - [x] `rodar_agente()` com o Haiku (`PASSAGEIRO_MODEL`, padrão = modelo do Investigador; reserva Gemini), resposta em texto, até 5 consultas e 30 s
  - [x] Ferramentas: `buscar_linha` (número ou bairro, sem acento), `pontos_da_linha` (com localização, do mais próximo e com distância), `previsao` (faixa P10–P90 no horário do Rio, ex.: "14h52 e 14h56"), `avisos`, `alternativas` (só quando o orquestrador está ligado). Chama `estado.previsao` e `estado.repositorio` direto, sem HTTP
  - [x] Prompt: 2–3 frases, aviso primeiro, faixa sempre, sem ponto → pede localização ou nome do ponto, sem dado → diz isso. Modelo fora do ar ou sem chave → mensagem honesta, nunca exceção para o bot
  - [x] 9 testes (`tests/test_passageiro.py`): "o 483 tá vindo?", localização perto de ponto da 629, linha 999, histórico, modelo fora do ar e sem chave. 106 testes passando
  - [x] Teste real com o Haiku (previsão falsa): 4 de 4 certas, ~5 s e US$ 0,0006 por resposta. Sem ponto pediu localização; com ponto deu aviso e depois a faixa; com localização achou o ponto certo; com a 999 disse que não encontrou
  - [x] **Bot do Telegram** (`backend/app/bot_telegram.py`, @oondabot): roda dentro do backend, liga sozinho no `main.py` quando há `TELEGRAM_BOT_TOKEN`. Long polling com `httpx` (sem dependência nova, sem webhook). `/start` com botão "📍 Mandar minha localização"; localização guardada 30 min por chat; últimas 6 mensagens por chat; "digitando…"; erro numa mensagem não derruba o bot; 409 (outro processo com o mesmo token) espera 30 s
  - [x] Token em `backend/.env` (ignorado) e `TELEGRAM_BOT_TOKEN=` no `.env.example`; testes zeram o token no `conftest.py`. `getMe` real ok. 7 testes (`tests/test_bot_telegram.py`); **120 no total**
  - [x] Bot ligado no backend local com GPS real (15h49): `getMe` ok, laço de mensagens rodando; logs do app agora aparecem no console (só loggers `onda`/`app`; `httpx` em WARNING porque a URL leva o token)
  - [ ] Conversar com o @oondabot (ninguém testou ainda: o backend local ficou 30 min no ar e foi desligado), depois cadastrar `TELEGRAM_BOT_TOKEN` no Railway. **Só um processo por token**: com o Railway ligado, não rodar o backend local com o mesmo token

### 🔴 Bloqueado
- [ ] **7 · `MOCK=false` no deploy (até 15h30)** ⏳ orquestrador + backend do Luiz no Railway + `OPENROUTER_API_KEY` no Railway. Conferir: logs do laço, casos avançando na central publicada e custo no OpenRouter depois de 10 min.
- [ ] **— Feature freeze às 15h45 —**
- [ ] **10 · Rodada de triagem (16h00)** ⏳ tudo no deploy. Daniel decide 10–15 casos; conferir o registro, o `decisoes.csv` com o modelo em cada linha e as regras do Aprendiz. Anotar 1–2 casos para a demo (Crítico derrubando alerta, comboio com retenção sugerida).
- [ ] **11 · README, parte de agentes (16h30)** ⏳ rascunho do Daniel. Conferir os modelos, o Crítico de outro fornecedor (e o config que recusa o mesmo), os limites (8 consultas, 75 s e 10 s no Investigador; 2 consultas e voto de 3 no Crítico), os recibos e a regra da concordância.

### Fica de fora (só no pitch)
Gêmeo do Marcos e o `NormalHistorico` dele · veículos sem traçado e GPS bruto · `consulta_sql` · vazio nas pontas no Estrategista · veículo parado · áudio e rotina proativa no Telegram · persistência (Luiz; se não der, exportar os CSVs antes da entrega).

## Já pronto (feito pelo Luiz no esqueleto)

- [x] T5 · Esqueleto da API com endpoints e mock (`backend/app/api/rotas.py`)
- [x] T1 · Contratos (`backend/app/dominio/modelos.py`)
- [x] T19 · Política de risco com testes (`backend/app/agentes/politica.py`). Falta ligar no fluxo real (ver Orquestrador)
- [x] T18 (parte) · Exportação de `eventos.csv` e `decisoes.csv` no formato da organização (`backend/app/entregas/csv_organizacao.py`)

## 1. Sentinela (T11)

- [x] Entrada: `Passagem` com `conhecida_em` e regra de corte no tempo (`agentes/passagens.py`)
- [x] Leitor das chegadas observadas da organização + `FonteReplay`
- [x] "Normal" por ponto (intervalo médio) e por trecho (tempo mediano), aprendido só em outros dias (`agentes/normal.py`)
- [x] Regra de buraco (3+ pontos, 2,5x o normal e +10 min, linha ativa)
- [x] Regra de comboio (5+ pontos juntos até 60 s, fora da saída do terminal, intervalo normal de 6+ min)
- [x] Regra de atraso por trechos lentos (1,8x o normal e +6 min)
- [x] Regra de veículo parado, desligada por padrão (`detectar_parado`). Só ligar com GPS bruto do gêmeo
- [x] `GerenciadorCasos`: um caso por chave, que abre, atualiza e encerra
- [x] Replay do 21/11 com normal de 07 e 14/11 (`backend/scripts/rodar_sentinela.py`): ~60 ms por ciclo, 402 casos em 70 min (164 comboios, 120 atrasos, 118 buracos)
- [x] Testes (`backend/tests/test_sentinela.py`). 19 testes passando, ruff ok
- [x] Volume: o orquestrador só manda alta e média, até 3 por ciclo, 3 em paralelo e 60 por hora
- [x] Comboio que é o mesmo ônibus com dois GPS: par a ≤ 8 s de média e ≤ 6 s de desvio em 5+ pontos vira `duplicatas_suspeitas`, não comboio. Só 2–3 pares por dia (ex.: 638 "44675 Exc" + B44675); os outros ~160 comboios são reais (mediana de ~24 s)
- [x] Mesma chave que volta em até 20 min reabre o MESMO caso (ação "reaberto"), sem caso novo. Replay 21/11: 401 → 306 casos (comboio 163→138, atraso 120→91, buraco 118→77). 20 min pega ~90% da redução possível (piso 297); 4 testes novos (80 no total)
- [ ] ⏳ Trocar a fonte de passagens pelo gêmeo do Marcos (T9) quando existir, mantendo `novas_ate(agora)`
- [ ] ⏳ Combinar com o Marcos: o `NormalHistorico` dele (T13) mantém `intervalo()`, `tempo_trecho()` e `proximo_ponto()`
- [x] Avisar o time sobre a `chave` (mensagem enviada; o que falta está no item 9)

## 2. Adaptador de LLM (OpenRouter)

- [x] `agentes/llm.py`: cliente OpenRouter com timeout, nova tentativa em 429/5xx, modelo reserva, tokens e custo (`usage.cost`)
- [x] `rodar_agente()`: laço de ferramentas com limite de chamadas, prazo total, passos registrados e **recibos** (`R1`, `R2`...)
- [x] `recibos_validos()` e `extrair_json()` para checar provas e ler a resposta
- [x] `config.py` lê `backend/.env` e usa os modelos do OpenRouter: Investigador `anthropic/claude-haiku-5.5`, Crítico `openai/gpt-oss-120b`, reserva `google/gemini-3.8-flash`, Aprendiz `anthropic/claude-sonnet-5.5`
- [x] O config recusa Crítico (ou reserva) do mesmo fornecedor do Investigador
- [x] `backend/.env` criado (no `.gitignore` e no `.dockerignore`) e `.env.example` atualizado
- [x] `httpx` no `requirements.txt`
- [x] Testes com transporte falso (`tests/test_llm.py`): 27 testes passando no total
- [x] `scripts/testar_llm.py --so-lista`: os 4 modelos existem no OpenRouter
- [x] Chave colada e testada: os 4 modelos responderam (1,3 a 3,4 s, até US$ 0,0006 por chamada)
- [x] Esforço de raciocínio baixo (`reasoning.effort=low`) e nova cobrança quando o JSON vem vazio ou cortado
- [ ] ⏳ Luiz: cadastrar `OPENROUTER_API_KEY` no painel do Railway (Variables)

## 3. Ferramentas dos agentes (T12)

Em `backend/app/agentes/ferramentas.py`. Todas leem o estado da Sentinela, então nunca enxergam o futuro.

- [x] `ver_evento(id_caso)`
- [x] `veiculos_da_linha(linha)`, só com veículos que têm traçado (avisa o modelo dos 22% invisíveis)
- [x] `intervalos_no_ponto(linha, stop_id)`: passagens, intervalos, espera atual e normal
- [x] `situacao_do_tracado(linha, sentido)`: espera × normal ponto a ponto (mostra se o buraco se espalha)
- [x] `historico_do_veiculo(id_veiculo)`: trechos × normal, troca de linha (substitui `qualidade_do_veiculo` por enquanto)
- [x] `normal_do_trecho(linha, stop_id)` (substitui `normal_historico`)
- [x] Recibo em cada resultado (`R1`, `R2`...), emitido pelo laço do agente
- [ ] ⏳ Veículos sem traçado e GPS bruto em `veiculos_da_linha` quando o gêmeo do Marcos existir
- [ ] `consulta_sql(sql)` só leitura (depende do DuckDB do gêmeo; talvez nem precise)

## 4. Investigador e Crítico (T14)

- [x] `investigador.py`: escolhe ferramentas, monta o `Dossie` (hipótese, provas com recibo, alternativas, lacunas, texto sugerido, nível)
- [x] Checagem de recibos em código (prova sem recibo → `nao_verificado`), registrada como passo "recibos"
- [x] Status: `investigando` → `em_revisao` (vai ao Crítico) ou `nao_verificado`
- [x] Testes com modelo falso (`tests/test_investigador.py`). 32 testes passando no total
- [x] Rodada real (`scripts/investigar_caso.py`, 21/11 até 14h00Z): 3 casos, 20–42 s e US$ 0,003–0,007 por caso. O modelo achou sozinho os comboios que causaram os buracos
- [x] Limite do Investigador subiu de 6 para 8 consultas: o caso 867 agora termina e vai ao Crítico (77 s, US$ 0,010 com o Crítico)
- [x] `critico.py`: recebe caso + dossiê (sem o raciocínio do Investigador), até 2 consultas com recibos `C1`/`C2`, devolve `Parecer` (veredito, confiança, motivos, furo). Não muda o status
- [x] Testes do Crítico com modelo falso (`tests/test_critico.py`, 7 testes)
- [x] Rodada real do Crítico (`scripts/investigar_caso.py --casos 3 --critico`): gpt-oss-120b, 1–2 consultas, US$ 0,004–0,007 e 24–49 s por caso (Investigador + Crítico)
  - 863: confirmou o buraco já fechado (0,90) → política arquivaria, sem aviso
  - SV774: **derrubou** o alerta do Investigador (0,90): há ônibus a poucos minutos do ponto → política arquivaria
  - 867: o Investigador esgotou as 6 consultas (`nao_verificado`), então o Crítico não rodou
- [x] Crítico com `temperature=0` e regra de decisão em ordem no prompt (contradição → derruba; alternativa não descartada → enfraquece/pede prova; aviso exagerado → enfraquece; senão confirma)
- [x] Teste de estabilidade (mesmo dossiê, 3 revisões): SV774 e 867 estáveis (enfraquece ×3); 863 ainda oscila (confirma, confirma, derruba)
- [x] Voto de 3 revisões no Crítico (`Critico(votos=3)`, padrão): 3 revisões em paralelo, maioria simples; sem maioria → "enfraquece"; confiança = mediana do lado vencedor; passo "votacao" no rastro (`tests/test_critico_voto.py`, 6 testes; 71 no total)
- [x] Estabilidade real com voto (mesmo dossiê, 3 rodadas): 863 confirma ×3; SV774 confirma ×3; 867 enfraquece, enfraquece, confirma. Antes do voto, 1 caso oscilava entre confirma e derruba
- [ ] Custo do Crítico triplica (≈ US$ 0,001–0,002 → 0,003–0,006 por caso); o tempo fica igual (paralelo)
- [x] Crítico também recebe `regras_do_manual` (`revisar(caso, regras_do_manual=...)`)
- [x] Volta de contestação: 0 `pede_mais_prova` em ~22 casos reais (inclui o teste do orquestrador). Item 8 aprovado: fica no código como está
- [x] Limites no Investigador: 8 consultas, prazo de 75 s, timeout de 10 s por ferramenta
- [x] Investigador aceita `contestacao=` (o furo do Crítico) para a segunda volta
- [x] Quem chama Investigador → Crítico → política: o orquestrador (item 2 do plano novo)
- [x] Cada passo registrado em `caso.passos` (ferramenta, recibo, resumo, ms, tokens, custo)
- [x] **Recibos completos no caso** (`CasoDetalhe.recibos`, modelo `Recibo` em `modelos.py`): id, agente, rodada, ferramenta, argumentos e o resultado inteiro. Saem em `GET /casos/{id}`, e qualquer prova pode ser conferida contra o dado original (`tests/test_recibos.py`, 4 testes; 75 no total)
- [x] Ids sem colisão entre rodadas: Investigador `R1…` e, na contestação, `R2-1…`; Crítico `C1.1`, `C2.1`, `C3.1` (voto) e `C2-1.1…` na 2ª revisão
- [x] Rodada real: 863 guardou 7 recibos (R1–R6 e C2.1), 8,2 kB por caso
- [x] **Bug corrigido:** o texto da contestação não chegava ao Investigador na 2ª volta (agora vai, com o dossiê anterior)
- [ ] ⏳ Luiz: espelhar `Recibo` e `recibos` em `frontend/lib/tipos.ts` e, no dossiê, deixar clicar na prova para ver o recibo
- [ ] ⏳ Os recibos ficam em memória como o resto do caso (depende da persistência)

## 5. Registro, métricas e Aprendiz (T18, T21)

- [x] Concordância documentada (aceitou/ajustou = concordou; rejeitou = discordou) + `aceitas_sem_ajuste`
- [x] Concordância **antes × depois** do Aprendiz em `/metricas`; casos que originaram regras ficam fora do "depois" (`tests/test_metricas.py`)
- [ ] ⏳ Luiz: mostrar no painel os campos novos de `Metricas` (`concordancia_antes_aprendiz`, `concordancia_depois_aprendiz`, `decisoes_*_aprendiz`, `aceitas_sem_ajuste`, `regras_ativas`), sempre com o n de cada lado
- [ ] ⏳ Persistir decisões fora da memória (SQLite em volume ou Postgres no Railway). Combinar com o Luiz
- [x] `aprendiz.py`: decisões novas (mín. 2) viram até 3 `RegraManual` com origem nos casos; valida ids, tamanho e duplicata; `regras_para_prompt()` entrega as ativas (`tests/test_aprendiz.py`, 8 testes)
- [x] Rodada real do Aprendiz (Sonnet 5.5) com 6 casos reais e decisões **simuladas** de operador (script no scratchpad, nada gravado): gerou 2 regras com origem nos casos rejeitados, ex. "Quando o Crítico enfraquece ou derruba o caso, não recomendar aviso…" (origem SN-0124, SN-0105). Chamado de novo com os mesmos casos: 0 regras (não repete)
- [x] Passar as regras ao Crítico também

## 6. Se sobrar tempo

- [x] T23 · Ferramenta `alternativas(stop_id, linha_afetada)`: outras linhas no mesmo ponto com 2+ pontos em comum à frente e estimativa de chegada (`tests/test_alternativas.py`, 7 testes)
- [ ] ⏳ Mostrar a alternativa no app do passageiro (Luiz) e, quando houver GTFS no backend (Marcos), usar o GTFS em vez das passagens vistas
- [x] Estrategista simplificado (`estrategista.py`): segurar o ônibus de trás do comboio x min = (intervalo atrás − à frente)/2, até 6 min (`tests/test_estrategista.py`)
- [x] Ferramenta `sugerir_retencao(linha, sentido)` registrada: o Investigador já usou numa rodada real (comboio da 918)
- [x] Estrategista também trata buraco: segura o veículo que mais equaliza (maior atrás − frente); campo `motivo` = "comboio" (frente < 30% do normal) ou "buraco" (`tests/test_estrategista.py`)
- [ ] Estrategista ainda precisa de 3+ veículos vistos no traçado e não trata o vazio antes do primeiro/depois do último ônibus
- [x] Confiança medida no Crítico: `confianca` = votos do veredito / revisões pedidas (falha conta contra; 1 revisão = 0,5). O número do LLM fica em `confianca_declarada`. Operador vê "X de 3 revisões concordam" (`tests/test_critico_voto.py`)
- [x] Confiança da revisão em níveis (Alta 3/3 · Média 2/3 · Baixa ≤1/3 · Sem medida 1 revisão), sempre com a contagem; política fala "2 de 3 revisões"; `votos_*` no resumo da API; casos de exemplo atualizados
- [ ] Força do sinal da Sentinela ainda é fórmula à mão (`sentinela.py:198`): calibrar com decisões do operador (`decisoes.concordou`) quando houver volume

## Lembretes para o time

- [x] ~~Marcos: CSVs de previsão (linha de base) ainda não estão no repositório. É a entrega obrigatória mais barata~~ Desatualizado: os CSVs agora são **opcionais**. Não gastar tempo nessa frente
- [ ] Validar o Previsor no 21/11 treinando com 07 e 14/11 (os exemplos são recortes do 21/11)
