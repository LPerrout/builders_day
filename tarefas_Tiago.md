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
- [ ] Ajustar volume: 402 casos é muito para os agentes. Definir quantos por ciclo vão ao Investigador (só alta e média, ou top N por risco)
- [ ] Conferir comboios com diferença de ~5 s em 9 pontos: pode ser o mesmo ônibus com dois GPS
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
- [ ] Caso que gasta as 6 consultas vira `nao_verificado` (aconteceu 1 de 3). Decidir: subir para 8 ou aceitar
- [ ] `critico.py`: recebe o dossiê em JSON, 1–2 ferramentas, devolve `Parecer` (veredito, confiança, furo)
- [x] Limites no Investigador: 6 consultas, prazo de 75 s, timeout de 10 s por ferramenta
- [ ] No máximo 1 volta de contestação (Investigador ↔ Crítico)
- [x] Cada passo registrado em `caso.passos` (ferramenta, recibo, resumo, ms, tokens, custo)

## 5. Orquestrador

- [ ] Ciclo: Sentinela → Investigador → recibos → Crítico → `politica.encaminhar()` → `repositorio.salvar_caso()` → `eventos.publicar()`
- [ ] Fila assíncrona com paralelismo limitado
- [ ] Rodar em segundo plano no `main.py` (modo replay e ao vivo) e desligar o `MOCK`

## 6. Registro, métricas e Aprendiz (T18, T21)

- [ ] Corrigir a concordância em `repositorio.metricas()`: comparar a recomendação da IA com a decisão humana (hoje conta todo "não rejeitou" como concordância)
- [ ] Mostrar a concordância **antes × depois** do Aprendiz, medida em casos novos
- [ ] ⏳ Persistir decisões fora da memória (SQLite em volume ou Postgres no Railway). Combinar com o Luiz
- [ ] `aprendiz.py`: decisões viram `RegraManual`, que entra no contexto do Investigador e do Crítico

## 7. Se sobrar tempo

- [ ] T23 · Alternativa ao passageiro (`alternativas(stop_id, linha, t)`)
- [ ] Estrategista simplificado ("segurar o ônibus B 3 min")

## Lembretes para o time

- [ ] Marcos: CSVs de previsão (linha de base) ainda não estão no repositório. É a entrega obrigatória mais barata
- [ ] Validar o Previsor no 21/11 treinando com 07 e 14/11 (os exemplos são recortes do 21/11)
