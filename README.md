# onda · Torre de Controle

> Uma equipe de agentes de IA que trabalha como uma sala de controle de ônibus: investiga cada anomalia com provas, contesta a própria conclusão com outro modelo e só chama o operador da SMTR quando importa. O aviso aprovado chega ao passageiro em segundos.

**Trilha:** Prefeitura do Rio · Builders Day Rio, 28/11/2026

| | |
| --- | --- |
| **Time** | _(nome do time)_ |
| **Integrantes** | Daniel (PO, operador da triagem, pitch) · Marcos (dados) · Tiago (agentes e backend) · Luiz (front, CI/CD e deploy) |
| **Deploy** | Central: https://buildersday.vercel.app · App do passageiro: https://buildersday.vercel.app/passageiro · API: https://buildersday-production.up.railway.app/docs |

## Problema

_(Daniel: quem tem a dor, como resolve hoje, quanto custa.)_ A SMTR sabe onde cada um dos mais de 4 mil ônibus está, mas não cruza isso com o planejado em tempo real. Atrasos, buracos de intervalo e comboios são apurados no dia seguinte ou horas depois (Anexo I do Desafio Rio 2025, Desafio 10). O passageiro no ponto continua vendo um horário de tabela que já não vale.

## Resumo da solução

Uma aplicação web (Central do operador + app do passageiro) e um bot do Telegram, no mesmo deploy:

- **Métricas** (`/metricas`): carga do operador, concordância IA × operador, custo da IA, séries no tempo (1 h, 6 h, 24 h), funil do GPS ao passageiro, desempenho por agente e por operador, linhas com mais casos.
- **Central do operador** (`/`): fila com opção de agrupar por linha e alerta sonoro para caso novo de prioridade alta (o título da aba mostra quantos casos esperam você); fila de casos já investigados e contestados, dossiê com provas, parecer do Crítico, decisão aceitar / ajustar / rejeitar, rastro de cada agente, carga do operador e concordância IA × operador.
- **Benchmark da previsão** (`/benchmark`): congela a previsão de chegada agora e, quando o ônibus passa, compara com a chegada real do GPS ao vivo. Mostra a % com erro de até 2 min (a régua do desafio, ao lado da linha de base 41,4%, da regra de bolso 46% e da meta de 90%), a % dentro da faixa P10–P90, o erro mediano, o viés e o acerto por horizonte e por linha. O sistema também congela sozinho, a cada 5 min, as linhas de destaque.
- **Registro de decisões** (`/registro`): cada decisão do operador, com a recomendação da IA na hora; exporta `eventos.csv` e `decisoes.csv`.
- **App do passageiro** (`/passageiro`): escolhe linha e ponto, vê a chegada com faixa de incerteza (gráfico de 20 pontos) e os avisos aprovados pelo operador.
- **Bot do Telegram**: o passageiro pergunta em português ("o 483 tá vindo?") ou manda a localização. Quem responde é um agente com ferramentas (linhas, pontos, previsão ao vivo, avisos aprovados, alternativas), que nunca inventa horário.

## Como testar (jurado)

**Central do operador** (acesso de demonstração enviado aos jurados por canal privado, como pede o regulamento):

1. Abra a Central: https://buildersday.vercel.app e entre com o usuário e a senha de demonstração.
2. No topo, veja a cidade agora: ônibus com GPS ativo e chuva nos 33 pluviômetros do Alerta Rio (dados reais).
3. Na fila (filtro "Aguardando você"), abra um caso. Os casos são detectados **agora**, nos ônibus reais. O mapa mostra a linha do caso ao vivo: trajeto oficial, cada ônibus com direção e situação, e a chuva perto do ponto.
4. Leia "O que a IA encontrou", a "Revisão independente" e "Por que este caso precisa de você".
5. Clique em **Editar texto**, ajuste o aviso e clique em **Publicar com este texto**. A decisão fica registrada no seu usuário.
6. Clique em **Ver como o passageiro vê**: o aviso aparece no app em segundos.

**App do passageiro** (sem login): https://buildersday.vercel.app/passageiro. Escolha a linha 483 e um ponto no meio do trajeto (ex.: Parque Vitória). A previsão é calculada **agora**, com a posição real dos ônibus (GTFS-RT) e o trajeto oficial (GTFS), com faixa de incerteza em 20 pontos.

**Benchmark da previsão** (com o mesmo login): https://buildersday.vercel.app/benchmark. Escolha a linha 483, um ponto e clique em **Congelar previsão agora**. Quando o ônibus passar pelo ponto, a linha da tabela muda para ✓ Acertou ou ✗ Errou, com o erro em segundos, e os indicadores do topo se atualizam.

Entregáveis: `/export/eventos.csv` e `/export/decisoes.csv` na API. Fontes de dados e como foram validadas: [docs/FONTES_DE_DADOS.md](docs/FONTES_DE_DADOS.md).

## Arquitetura

```
GPS (API de frota ao vivo ou replay gravado) + GTFS
        │
        ▼
Gêmeo digital (estado de cada ônibus + flags de qualidade)
        │
  ┌─────┼──────────────────────┐
  ▼     ▼                      ▼
Previsor  Sentinela (regras)   Feed GTFS-RT
P10–P90      │ caso por chave (abre / atualiza / fecha)
  │          ▼
  │     Investigador (Claude Haiku 5.5) ── dossiê com recibos ──► Crítico (gpt-oss-120b, outro fornecedor)
  │          ▲                                                   │
  │          └────────────── contesta (máx. 1 volta) ────────────┤
  │                                                              ▼
  │                                              Política de risco (código)
  │                                     baixo risco → segue sozinho, registrado
  │                                     alto risco  → Operador SMTR
  ▼                                                              │ decisões
App do passageiro ◄────────── aviso aprovado ────────────────────┤
                                                                 ▼
                                                   Aprendiz → manual operacional vivo
```

- **O código calcula, o agente decide, o humano aprova.** Nenhum modelo lê o GPS bruto: os agentes recebem resumos devolvidos por ferramentas.
- **Provas com recibo:** cada prova do dossiê cita o identificador de um dado que uma ferramenta devolveu naquela execução. Prova sem recibo devolve o caso.
- **Modelo diferente na triagem:** o Crítico é de outro fornecedor e outro modelo. Cada linha de `decisoes.csv` registra o modelo usado.
- **Sem dependência de fornecedor** (pedido do edital): o modelo de cada agente é uma variável de ambiente (`INVESTIGADOR_MODEL`, `CRITICO_MODEL`, …).
- **Histórico no PostgreSQL:** casos (estado atual + documento completo), cada mudança de status, cada passo dos agentes, decisões do operador com a recomendação da IA na hora, avisos publicados, regras do Aprendiz e uma foto das métricas por minuto. Tabelas de histórico só recebem inserções; visões prontas para a equipe de plataforma (`vw_casos_por_hora`, `vw_concordancia_ia_operador`, `vw_custo_por_agente`, `vw_linhas_mais_afetadas`). Esquema em [backend/app/servicos/schema.sql](backend/app/servicos/schema.sql). Se o processo reinicia, tudo volta do banco e a numeração dos casos continua.
- **GPS gravado e "não ver o futuro":** cada leitura da frota ao vivo é gravada em `gps_gravado` com `recebido_em` e `minuto_recebido` (o equivalente ao `minuto_utc` do acervo). Uma função única, [backend/app/nucleo/disponibilidade.py](backend/app/nucleo/disponibilidade.py), aplica a regra da organização: no instante T só vale registro com `datetime < T` e recebido num minuto anterior ao de T.
- **Ao vivo é ao vivo:** o sistema se recusa a rodar a Sentinela sobre dados gravados com a central em modo ao vivo (casos de outro dia nunca aparecem com o selo AO VIVO). Replay só com `MODO=replay`, que mostra o selo REPLAY e o horário simulado. Cards e detalhes mostram sempre a data junto da hora.
- **Avisos com validade:** um aviso sai do app do passageiro quando a condição termina ou após 60 min (continua no registro).
- **Quando chamar o humano:** aviso ativo, confiança abaixo de 0,85, Crítico em desacordo ou prova não verificada. Meta de carga: no máximo 6 casos/h por operador (referência EEMUA 191).

### Modelos por agente

| Agente | Modelo | Por quê |
| --- | --- | --- |
| Sentinela | Regras em Python | Detecção é conta; auditável e sem custo |
| Investigador | Claude Haiku 5.5 (Anthropic) | Mais tokens por caso; barato e bom com ferramentas |
| Crítico | gpt-oss-120b (OpenAI, pesos abertos), 3 revisões independentes com voto; reserva Gemini 3.8 Flash (Google) | Outro fornecedor, pesos abertos (pode rodar na infraestrutura da Prefeitura), rápido |
| Aprendiz | Claude Sonnet 5.5 | Roda raramente, a regra precisa ser bem escrita |

### Como a IA foi usada para construir

- **Claude Code (Anthropic)**, no terminal e no VS Code, como par de programação: integração das branches dos agentes, correção de testes, persistência no PostgreSQL, tela de métricas, gravação do GPS, regra de "não ver o futuro", responsividade e a configuração do deploy (Vercel + Railway). Todo código gerado passou por testes automatizados (pytest, typecheck e build) antes de entrar na `main`.
- A IA **dentro do produto** está descrita acima (Investigador, Crítico, Aprendiz e o agente do passageiro); a política de risco que decide quando chamar o humano é código, não IA, de propósito.
- _(time: completar com as outras ferramentas usadas por cada integrante.)_

## Estrutura

```
backend/    FastAPI · contratos em app/schemas.py · /docs (Swagger)
frontend/   Next.js · Central (/) e Passageiro (/passageiro)
docs/       ARQUITETURA.md (como tudo funciona) · FONTES_DE_DADOS.md (fontes validadas) · identidade-visual.html
.github/    CI: lint, testes, typecheck, build e imagem Docker
```

### Rodar localmente

```bash
# API
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload --port 8000      # http://localhost:8000/docs
.venv/bin/pytest -q

# Front
cd frontend && npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev    # http://localhost:3000
```

Variáveis de ambiente: veja `.env.example`. Rodando, tudo é dado real (`MOCK=false`). Para a IA investigar os casos, configure `OPENROUTER_API_KEY`. Logo após ligar, a detecção aquece por 15 min.

## O que veio pronto

- **Dados:** GPS e GTFS da SMTR, Prefeitura do Rio de Janeiro, e os arquivos do repositório da organização (`builders-day-rio/mobilidade`).
- **Bibliotecas backend:** FastAPI, Uvicorn, Pydantic, psycopg, pytest, httpx, Ruff.
- **Bibliotecas frontend:** Next.js, React, TypeScript.
- **Fontes:** Archivo e Atkinson Hyperlegible (Google Fonts).
- **Scripts da organização** usados como referência: `avaliar_previsao.py`, `baseline_previsao.py`, `exemplo_juncao.py` (indicar aqui se algum for copiado).
- **Modelos de IA:** Claude Haiku 5.5 e Sonnet 5.5 (Anthropic), gpt-oss-120b (OpenAI) e Gemini 3.8 Flash (Google), todos via OpenRouter.
- **Banco:** PostgreSQL (plugin do Railway) com o driver psycopg 3.

Todo o código deste repositório foi escrito no dia 28/11/2026, a partir das 10h.

## Vídeo demo

_(opcional, até 60 s)_

---

Dados: SMTR, Prefeitura do Rio de Janeiro.
