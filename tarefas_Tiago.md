# Tarefas do Tiago (agentes e backend)

Controle pessoal. Marcar `[x]` quando pronto. Branch: `Tiago`. **Sem commit automático**: o Tiago commita.

Legenda: ✅ feito · 🔧 em andamento · ⏳ depende de outra pessoa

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
- [ ] Ajustar volume: 306 casos em 70 min (183 de alta/média) ainda é muito para os agentes. Definir quantos por ciclo vão ao Investigador (só alta e média, ou top N por risco)
- [x] Comboio que é o mesmo ônibus com dois GPS: par a ≤ 8 s de média e ≤ 6 s de desvio em 5+ pontos vira `duplicatas_suspeitas`, não comboio. Só 2–3 pares por dia (ex.: 638 "44675 Exc" + B44675); os outros ~160 comboios são reais (mediana de ~24 s)
- [x] Mesma chave que volta em até 20 min reabre o MESMO caso (ação "reaberto"), sem caso novo. Replay 21/11: 401 → 306 casos (comboio 163→138, atraso 120→91, buraco 118→77). 20 min pega ~90% da redução possível (piso 297); 4 testes novos (80 no total)
- [ ] ⏳ Trocar a fonte de passagens pelo gêmeo do Marcos (T9) quando existir, mantendo `novas_ate(agora)`
- [ ] ⏳ Combinar com o Marcos: o `NormalHistorico` dele (T13) mantém `intervalo()`, `tempo_trecho()` e `proximo_ponto()`
- [ ] Avisar o time: a `chave` usa `tipo:linha:destino:alvo` (alvo = traçado, par de veículos ou veículo), não `stop_id`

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
- [ ] Volta de contestação (`pede_mais_prova`) ainda não apareceu numa rodada real: 0 em ~12 casos. Com a regra de decisão do prompt, o Crítico prefere "enfraquece". Aceitar (o caso vai ao operador como contestado) ou incentivar `pede_mais_prova` no prompt
- [x] Limites no Investigador: 8 consultas, prazo de 75 s, timeout de 10 s por ferramenta
- [x] Investigador aceita `contestacao=` (o furo do Crítico) para a segunda volta
- [ ] Quem chama Investigador → Crítico → `politica.encaminhar()` e grava/publica o caso: **ainda não definido** (fora do plano; decidir com o time)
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

## Lembretes para o time

- [ ] Marcos: CSVs de previsão (linha de base) ainda não estão no repositório. É a entrega obrigatória mais barata
- [ ] Validar o Previsor no 21/11 treinando com 07 e 14/11 (os exemplos são recortes do 21/11)
