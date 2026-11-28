# ONDA · Operação de Ônibus Norteada por Dados e Agentes

> Uma equipe de agentes de IA que trabalha como uma sala de controle: detecta o que saiu do planejado nos ônibus do Rio, investiga com provas, contesta a si mesma e só chama o operador quando importa. O aviso aprovado chega ao passageiro em segundos.

**Builders Day Rio · 28/11/2026 · Trilha: Prefeitura do Rio (Mobilidade)**

| | |
| --- | --- |
| **Central do operador** | https://buildersday.vercel.app/ |
| **App do passageiro** | https://buildersday.vercel.app/passageiro |
| **Bot no Telegram** | https://telegram.me/oondabot |
| **API (Swagger)** | https://buildersday-production.up.railway.app/docs |
| **Time** | Linkfy |
| **Integrantes** | Daniel Gudin · Luiz Perrout · Marcos Theodoro · Tiago Gomes |

### Vídeo da plataforma (3 min)

[![Vídeo da plataforma: clique para assistir](docs/video_plataforma-capa.png)](docs/video_plataforma.mp4)

Clique na imagem para abrir o vídeo ([docs/video_plataforma.mp4](docs/video_plataforma.mp4)).

---

## Como testar (para o júri)

O acesso de demonstração da Central foi enviado pelo formulário de entrega.

1. Abra https://buildersday.vercel.app/ e entre com o usuário de demonstração.
2. No topo, veja o selo **AO VIVO** (ou **REPLAY** com o horário simulado), os ônibus com GPS ativo e a chuva nos pluviômetros do Alerta Rio.
3. Na fila **"Aguardando você"**, abra um caso (intervalo longo, ônibus colados ou atraso). A fila pode ser agrupada por linha, e caso novo de prioridade alta toca um alerta. Veja o que os agentes fizeram:
   - a **hipótese do Investigador**, com as provas e o recibo de cada uma (clique para ver o dado original);
   - a **revisão independente do Crítico**, um modelo de outro fornecedor que tenta derrubar a hipótese;
   - o **mapa ao vivo** da linha (traçado oficial, cada ônibus com direção e situação, chuva perto do ponto) e o motivo de o caso precisar de você.
4. Decida: **Aceitar**, **Ajustar** (edite o texto e o nível do aviso) ou **Rejeitar** (com motivo). A decisão fica registrada no seu usuário.
5. Veja os outros filtros da fila: **Em análise** (agentes trabalhando agora, com o progresso ao vivo no card) e **Encerrados** (casos que os agentes resolveram sozinhos, com o motivo).
6. Nas abas da Central:
   - **Registro:** todas as decisões, com a recomendação da IA na hora.
   - **Métricas:** carga do operador, concordância IA × operador, custo da IA, séries de 1 h, 6 h e 24 h, funil do GPS ao passageiro, desempenho por agente e por operador, linhas com mais casos.
   - **Benchmark:** congele a previsão de chegada de um ponto agora e veja, quando o ônibus passar, quanto ela errou (acerto por horizonte e por linha).
7. Abra https://buildersday.vercel.app/passageiro, escolha a mesma linha e um ponto. O aviso aprovado aparece em segundos, junto com a previsão de chegada em faixa ("entre 17h02 e 17h06").
8. No Telegram, abra https://telegram.me/oondabot, toque em **Iniciar** e pergunte, por exemplo, **"o 483 tá vindo?"**, ou toque em **Mandar minha localização**.

---

## O problema

**Quem tem a dor:** a Secretaria Municipal de Transportes (SMTR), que opera e fiscaliza o serviço, e os cerca de **3 milhões de passageiros por dia** do transporte municipal.

**Como se resolve hoje:** a SMTR tem as duas metades da resposta (o planejado, em GTFS, e o realizado, no GPS de cada veículo a cada poucos segundos), mas elas não são cruzadas em tempo real. Atrasos, buracos de intervalo e comboios só são apurados **horas depois ou no dia seguinte**. O passageiro no ponto continua vendo o horário de tabela, mesmo quando ele já não vale.

**Quanto custa:**

- Para o passageiro: espera sem informação, sem saber se vale esperar ou trocar de linha.
- Para a operação: o gargalo não é dado, é **atenção humana**. O novo Centro de Operações de Mobilidade (COM Rio) tem [dez posições de trabalho](https://diariodotransporte.com.br/2026/10/02/prefeitura-do-rio-de-janeiro-inaugura-central-para-monitorar-transporte-publico-em-tempo-real/) para acompanhar mais de 4 mil ônibus. Ninguém consegue olhar tudo ao mesmo tempo.
- Para a fiscalização: sem registro estruturado e com evidência, fica difícil cobrar das concessionárias o que saiu do planejado.
- O próprio dado é ruidoso: 22% dos registros de GPS não informam o traçado, há veículos com relógio errado e registros repetidos. Um painel ingênuo gera alerta falso.

## A solução

O ONDA é uma central de operação em que **o código calcula, o agente decide e o humano aprova**:

1. A **Sentinela** cruza GPS e GTFS em tempo real e detecta candidatos: intervalo longo (buraco), ônibus colados (comboio) e atraso.
2. O **Investigador** escolhe quais dados consultar e monta um **dossiê**: hipótese, provas com recibo, explicações alternativas e um aviso sugerido.
3. O **Crítico**, um modelo de **outro fornecedor**, tenta derrubar o dossiê. Se pedir mais prova, o Investigador tem uma volta para responder.
4. Uma **política de risco** (código, não IA) decide para onde o caso vai: encerra sozinho (com motivo), publica um aviso de baixo impacto ou chama o operador.
5. O **operador** só vê o que exige julgamento, já investigado e contestado, e decide em segundos.
6. O **Aprendiz** transforma as decisões do operador em regras legíveis, que entram no contexto dos agentes.
7. O **passageiro** recebe a previsão em faixa e os avisos aprovados, na web ou no Telegram.

**Para quem:** vendemos para a Prefeitura, quem usa é o operador da SMTR, e quem ganha é o passageiro.

---

## Arquitetura

```
API de frota SMTR ──(falhou?)──► GTFS-RT SMTR              GTFS SMTR
            │                                                  │
            ▼                                                  ▼
   Frota ao vivo (a cada 30 s) ──► gps_gravado ──► Passagens por ponto ◄── traçados e pontos
                                                         │
                                                         ▼
                                          SENTINELA (regras, código)
                                buraco · comboio · atraso · duplicata de GPS
                                                         │ caso + evidência
                                                         ▼
                                         ORQUESTRADOR (seleção por risco)
                                                         │
                                                         ▼
                                     INVESTIGADOR (LLM A, com ferramentas)
                                  consulta o dado → dossiê com provas e recibos
                                                         │      ▲
                                                         ▼      │ pede mais prova (1 volta)
                                     CRÍTICO (LLM B, outro fornecedor, voto de 3)
                                    tenta derrubar a hipótese → veredito e confiança
                                                         │
                                                         ▼
                                                 POLÍTICA DE RISCO
               ┌─────────────────────────────────────────┼────────────────────────────┐
               ▼                                         ▼                            ▼
   Encerrado pelos agentes                  Aviso publicado sozinho          OPERADOR (humano)
   (com motivo, sem aviso)                  (Crítico confirmou ≥ 85%,       aceita · ajusta · rejeita
                                             baixo risco)                            │
                                                         │                           ▼
                                                         │            APRENDIZ: decisões viram regras
                                                         │            legíveis no contexto dos agentes
                                                         ▼
                                  Passageiro: web (/passageiro) e bot do Telegram
```

### Os agentes

| Agente | Modelo (via OpenRouter) | O que faz | Limites |
| --- | --- | --- | --- |
| Sentinela | — (regras em código) | Detecta candidatos a evento com evidência | Não usa LLM |
| Investigador | `INVESTIGADOR_MODEL` (padrão `anthropic/claude-haiku-5.5`) `[CONFIRMAR: o Railway usa Sonnet 5.5?]` | Decide quais ferramentas chamar e monta o dossiê | Até 8 consultas, 75 s por caso |
| Crítico | `openai/gpt-oss-120b` | Revisa o dossiê sem ver o raciocínio do Investigador; confirma, enfraquece, pede mais prova ou derruba | Até 2 consultas e 45 s; 3 revisões independentes, decisão por voto; `temperature=0` |
| Reserva do Crítico | `google/gemini-3.8-flash` | Assume se o Crítico principal falhar | Também precisa ser de outro fornecedor que o Investigador |
| Aprendiz | `anthropic/claude-sonnet-5.5` | Transforma decisões do operador em regras, com a origem nos casos | Roda a cada 3 decisões novas; até 3 regras novas por vez; no máximo 8 regras ativas no contexto |
| Estrategista | — (cálculo em código) | Sugere quanto tempo segurar um ônibus para desfazer comboio ou buraco | Usado como ferramenta pelo Investigador |
| Passageiro | `PASSAGEIRO_MODEL` (padrão: o mesmo do Investigador) | Responde no Telegram com previsão, avisos, linhas, pontos e alternativas | Até 5 consultas, 30 s; usa as 6 últimas mensagens da conversa |

O modelo de cada agente é uma variável de ambiente: trocar de fornecedor é só mudar a variável.

**"Modelo diferente" na triagem:** a regra do desafio pede que quem avalia o alerta não seja o mesmo modelo que gerou o evento. No ONDA, o evento é gerado por regras (Sentinela) e avaliado por LLMs, então a regra já é cumprida. Além disso, o Crítico e a reserva dele são de **outro fornecedor** que o Investigador, e a aplicação **se recusa a iniciar** se forem do mesmo fornecedor (`backend/app/config.py`). Cada linha de `decisoes.csv` registra o modelo usado.

### Ferramentas do Investigador

`ver_evento`, `veiculos_da_linha`, `intervalos_no_ponto`, `situacao_do_tracado`, `historico_do_veiculo`, `normal_do_trecho`, `sugerir_retencao` e `alternativas`. Todas leem só o que já era conhecido no instante do caso.

O agente do passageiro tem as suas: `buscar_linha`, `pontos_da_linha`, `previsao`, `avisos` e `alternativas`.

### Recibos: nenhuma prova sem origem

Cada resultado de ferramenta recebe um recibo (`R1`, `R2`… no Investigador; `C1.1`… no Crítico). Toda prova do dossiê precisa citar um recibo válido. Isso é **checado em código**, e prova sem recibo leva o caso a "não verificado". Os recibos completos (ferramenta, argumentos e resultado) ficam no caso e podem ser abertos na Central.

### O que a Sentinela detecta

- **Buraco:** em 3 ou mais pontos, o tempo desde a última passagem passou de 2,5× o intervalo normal (e de normal + 10 min), com a linha ativa no traçado.
- **Comboio:** dois ônibus da mesma linha e sentido passaram juntos (até 60 s) em 5 ou mais pontos, fora do terminal, numa linha com intervalo normal de pelo menos 6 min.
- **Duplicata de GPS:** par "colado demais" (média de até 8 s, desvio de até 6 s) é quase certamente o mesmo ônibus com dois equipamentos. Não abre caso; fica disponível para o Investigador.
- **Atraso:** o ônibus levou 1,8× o normal (e 6 min a mais) nos últimos trechos.

Cada caso tem uma chave (`tipo:linha:destino:alvo`): enquanto a condição dura, o mesmo caso é atualizado; quando some, ele é encerrado. Desvio, viagem que não saiu e excesso de velocidade ficaram de fora de propósito: com o GPS atual, geram mais alarme falso que caso real.

### Onde entra a decisão humana

A política de risco (`backend/app/agentes/politica.py`) decide o destino de cada caso:

- **Encerrado pelos agentes, sem aviso:** o Crítico derrubou o alerta com confiança ≥ 80%; o Crítico achou a evidência fraca e o aviso seria de baixo impacto; o Crítico confirmou, mas o caso não muda a espera do passageiro; ou a condição terminou sozinha. O motivo aparece no card.
- **Aviso publicado sozinho:** **só** quando o Crítico confirma com confiança ≥ 85%, o aviso não é do tipo ativo e afeta no máximo 5 pontos.
- **Operador:** todo o resto que importa: aviso ativo, confiança abaixo de 85%, Crítico em desacordo ("contestado"), derrubada com pouca confiança, revisão que não terminou a tempo e prova sem origem ("não verificado").

Meta de carga: no máximo 6 casos por hora por operador (referência EEMUA 191). Avisos saem do app do passageiro quando o caso é encerrado ou após 60 minutos (continuam no registro).

### Controle de volume e latência

- O alerta aparece na fila na hora ("Sentinela detectou"). Os agentes enriquecem depois, e o progresso aparece ao vivo no card.
- A cada ciclo de 20 s, só casos de prioridade alta e média vão aos agentes: até 3 por ciclo, 3 em paralelo e no máximo 60 por hora.
- Caso reaberto ou atualizado só volta aos agentes se a prioridade subiu.
- Na fonte ao vivo, a detecção aquece por 15 min depois de ligar (antes disso não dá para separar "ponto sem ônibus" de "acabou de ligar").
- Qualquer erro vira "não verificado", e o laço nunca cai.

### Modos ao vivo e replay

- **Ao vivo** (`MODO=ao_vivo`, padrão): usa as fontes em tempo real. O cabeçalho mostra **AO VIVO**. O sistema se recusa a rodar a Sentinela sobre dados gravados nesse modo, para que caso de outro dia nunca apareça com o selo AO VIVO.
- **Replay** (`MODO=replay`): reproduz um dia gravado com relógio simulado (`REPLAY_INICIO`, `REPLAY_VELOCIDADE`). O cabeçalho mostra **REPLAY** e o horário simulado.

Nos dois modos vale a regra do desafio de "não ver o futuro": no instante T só entra registro com `datetime < T` e recebido num minuto anterior ao de T. Essa regra está numa função única, `backend/app/nucleo/disponibilidade.py`. Cards e detalhes mostram sempre a data junto da hora.

### Fontes de dados e resiliência

A API de frota da SMTR é a fonte prioritária de posições. Quando ela não responde (ela saiu do ar durante o evento), o ONDA troca sozinho para o GTFS-Realtime da SMTR. A Central mostra o estado de cada fonte e a hora da última atualização (`GET /fontes`). Cada leitura da frota é gravada no banco (`gps_gravado`, com `recebido_em` e `minuto_recebido`). Detalhes em [`docs/FONTES_DE_DADOS.md`](docs/FONTES_DE_DADOS.md).

| Fonte | Uso |
| --- | --- |
| API de frota da SMTR (`its.mobilidade.rio`) | **Prioridade:** GPS completo da frota, lido a cada 30 s |
| GTFS-Realtime da SMTR | Reserva automática de posições quando a API de frota não responde |
| GTFS da SMTR (`dados.mobilidade.rio`) | Linhas, traçados, pontos e intervalos programados |
| Alerta Rio (pluviômetros) | Chuva perto do caso e no topo da Central |
| Acervo do desafio (organização) | "Normal" de cada trecho (sábados anteriores) e replays para teste |

### Previsão de chegada

Para cada ônibus que ainda não passou pelo ponto, a posição é projetada no traçado oficial; a previsão divide os metros que faltam pelo ritmo do próprio ônibus nos últimos 10 min (limitado entre 8 e 35 km/h; sem rastro, 15 km/h). Saem 20 quantis com incerteza que cresce com a distância. A tela mostra "chega entre X e Y" e um gráfico de 20 pontos, nunca um minuto exato.

A aba **Benchmark** mede essa previsão ao vivo: congela a previsão de um ponto (P10, P50, P90) e compara com a passagem real do ônibus, calculada do GPS pelo mesmo método das chegadas observadas da organização. A métrica principal é a do desafio: % com erro de até 2 min (linha de base 41,4%, meta 90%), além de % dentro da faixa P10–P90, erro mediano, viés e acerto por horizonte e por linha.

### Persistência

PostgreSQL (Railway): casos (estado atual e documento completo), cada mudança de status, cada passo dos agentes, decisões do operador com a recomendação da IA na hora, avisos publicados, regras do Aprendiz, GPS gravado e uma foto das métricas por minuto. Tabelas de histórico só recebem inserções; há visões prontas (`vw_casos_por_hora`, `vw_concordancia_ia_operador`, `vw_custo_por_agente`, `vw_linhas_mais_afetadas`). Se o processo reinicia, tudo volta do banco e a numeração dos casos continua. Esquema em [`backend/app/servicos/schema.sql`](backend/app/servicos/schema.sql). Sem `DATABASE_URL`, tudo fica em memória.

---

## Resultados medidos nos testes

- Teste local de 4 minutos com modelos reais e o replay de um sábado real: 53 casos da Sentinela, 12 selecionados, 10 investigados, 0 erros, US$ 0,05 (cerca de US$ 0,75 por hora), com o Haiku no Investigador.
- Investigador + Crítico: de 24 a 77 s por caso, com o alerta visível na fila desde o primeiro segundo.
- Agente do passageiro: cerca de 5 s e US$ 0,0006 por resposta.
- Exemplo real: na linha SV774, o Crítico **derrubou** o alerta do Investigador porque havia ônibus a poucos minutos do ponto.
- `[CONFIRMAR: resultado do Benchmark ao vivo da previsão, se der tempo de juntar amostras.]`

Os arquivos `eventos.csv` e `decisoes.csv` saem no formato da organização pela própria aplicação (`GET /export/eventos.csv` e `GET /export/decisoes.csv`), com o modelo usado em cada linha.

---

## Como a IA foi usada para construir

Usamos o Claude e o Claude Code para planejar a solução, escrever e melhorar o código e fazer revisões, sempre com revisão humana. Todo código passou pelos testes automatizados (140 testes no pytest, typecheck e build do front) no CI do GitHub antes de entrar na `main`. Na solução, os agentes usam modelos diferentes por papel (tabela acima); a política de risco que decide quando chamar o humano é código, não IA, de propósito.

---

## O que veio pronto (não foi escrito no dia)

- **Dados e scripts da organização** (repositório `builders-day-rio/mobilidade`): acervo de GPS, chegadas observadas, GTFS, modelos de entrega e scripts de leitura, junção e medição.
- **Dados abertos da SMTR:** API de frota, GTFS e GTFS-Realtime. **Alerta Rio:** pluviômetros.
- **Modelos de linguagem** via OpenRouter (Anthropic, OpenAI, Google).
- **Bibliotecas:** FastAPI, Uvicorn, Pydantic, httpx, psycopg, `gtfs-realtime-bindings`, pytest, Ruff, Next.js, React, TypeScript, Leaflet, OpenStreetMap.
- **Fontes tipográficas:** Archivo e Atkinson Hyperlegible (Google Fonts).
- **Infraestrutura:** Railway (backend e Postgres), Vercel (frontend), Telegram Bot API.
- **Identidade visual** do time (Linkfy).

---

## Limites honestos

- Eventos são **candidatos**, não fatos: os dados não trazem cancelamentos ou desvios confirmados pela SMTR. Todo caso vem com evidência e grau de confiança.
- 22% dos registros de GPS não informam o traçado e ficam fora da detecção; o próprio Crítico aponta isso como furo nas evidências.
- O Crítico tende a "enfraquecer" mais do que confirmar. Por isso muitos casos relevantes chegam ao operador como "contestados".
- A previsão é a versão 0 (distância ÷ ritmo recente). Ela é medida ao vivo na aba Benchmark, mas ainda não foi avaliada contra todo o acervo de chegadas observadas do desafio.
- O bot do Telegram entende texto e localização; áudio ainda não. Ele usa long polling, então só um processo pode rodar por token.
- Telegram é o canal da demonstração. Em produção, o mesmo agente atende pelo WhatsApp Business oficial, com outro adaptador.

## Próximos passos

- Recuperar o traçado dos 22% de registros sem `shape_id`, o que também vira ferramenta de fiscalização das operadoras.
- Feed GTFS-Realtime com os avisos aprovados, para Moovit e similares.
- **Planejador:** diagnóstico por linha com semanas de dados gravados (intervalo real × programado, buracos e comboios crônicos), sugerindo reforço de frota ou regulação. Com a bilhetagem Jaé (com consentimento), medir também a demanda.
- Previsão v1 com o tempo típico de cada trecho (histórico), sem mudar a interface.
- WhatsApp oficial, áudio de ida e volta e rotina proativa ("hoje está com trânsito, saia às 7h05").
- Eventos que lotam o transporte (jogos, shows) e cruzamento com ocorrências do COR.

---

## Como rodar localmente

```bash
# variáveis: copie o exemplo da raiz para backend/.env e preencha as chaves
cp .env.example backend/.env

# API → http://localhost:8000/docs
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload --port 8000

# Telas → http://localhost:3000
cd frontend && npm install && NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev

# Testes
cd backend && .venv/bin/pytest -q
```

Variáveis principais: `OPENROUTER_API_KEY`, `MODO`, `DATABASE_URL`, `INVESTIGADOR_MODEL`, `CRITICO_MODEL`, `CRITICO_FALLBACK`, `APRENDIZ_MODEL`, `PASSAGEIRO_MODEL`, `SEGREDO_SESSAO`, `OPERADOR_DEMO_USUARIO`, `OPERADOR_DEMO_SENHA` (ou `OPERADORES`), `TELEGRAM_BOT_TOKEN`, `CORS_ORIGINS`. Ver [`.env.example`](.env.example). Sem `OPENROUTER_API_KEY`, os casos vêm só com a evidência da regra. Com `TELEGRAM_BOT_TOKEN`, o bot liga junto com a API. Não rode o backend local com o mesmo token do Railway.

## Estrutura

```
backend/app/
  dominio/modelos.py   contrato: caso, dossiê, parecer, decisão, aviso, previsão
  nucleo/              GTFS, frota ao vivo (com troca de fonte), passagens, chuva, previsão,
                       disponibilidade ("não ver o futuro"), saúde das fontes
  agentes/             sentinela, orquestrador, investigador, crítico, política, aprendiz,
                       estrategista, ferramentas, passageiro, llm
  servicos/            relógio, repositório, banco (schema.sql), eventos ao vivo, autenticação,
                       painel de métricas, benchmark
  api/rotas.py         rotas por público: autenticação, operador, passageiro, sistema, entregas
  entregas/            eventos.csv e decisoes.csv no formato da organização
  bot_telegram.py      bot do passageiro (long polling)
backend/tests/         testes (pytest)
frontend/
  app/                 Central (/), registro, métricas, benchmark, entrar, passageiro
  components/          central, passageiro, mapa, métricas, layout
docs/                  ARQUITETURA.md, FONTES_DE_DADOS.md, identidade-visual.html
.github/workflows/     CI: lint, testes, typecheck e build
```

---

Dados: **SMTR, Prefeitura do Rio de Janeiro**. Mapas: © colaboradores do OpenStreetMap.
