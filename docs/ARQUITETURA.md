# Como a onda funciona

## Em uma frase

O GPS dos ônibus entra, o sistema descobre sozinho o que saiu do planejado, uma IA investiga, outra IA revisa, e só os casos que precisam de julgamento chegam ao operador da SMTR. O aviso que ele aprova aparece para o passageiro em segundos.

## Quem usa

| Tela | Endereço | Quem | Para quê |
| --- | --- | --- | --- |
| Central do operador | `/` | Operador da SMTR (no computador) | Ver os casos, entender o que a IA encontrou e decidir se vira aviso |
| App do passageiro | `/passageiro` | Cidadão (no celular) | Saber quando o ônibus chega e ver avisos aprovados |

## O caminho de um caso

1. **Dados entram.** O GPS de cada ônibus chega pela API da SMTR (ou de um arquivo gravado, no modo simulação). O núcleo projeta cada posição no trajeto da linha (GTFS).
2. **Detecção automática (Sentinela).** Regras simples comparam o realizado com o planejado: intervalo longo, ônibus colados, fora do trajeto, atraso. Cada problema vira um **caso**.
3. **Investigação (IA 1).** Um modelo de IA consulta os dados por ferramentas (posição dos ônibus, histórico do trecho, qualidade do GPS) e escreve uma explicação com provas. Cada prova aponta de onde veio.
4. **Checagem das provas (código).** O sistema confere que toda prova citada veio mesmo de uma consulta feita. Prova sem origem é marcada.
5. **Revisão independente (IA 2, outro modelo).** Um segundo modelo, de outra empresa, tenta derrubar a explicação (é erro de GPS? relógio errado?) e dá uma confiança de 0 a 100%.
6. **Regra de encaminhamento (código).** `backend/app/agentes/politica.py` decide: casos claros e de baixo impacto seguem sozinhos; aviso direto ao passageiro, confiança abaixo de 85% ou discordância entre as IAs vão para o operador.
7. **Operador decide.** Aprova, edita o texto ou rejeita. Nome e horário ficam registrados.
8. **Passageiro vê.** O aviso aprovado aparece no app na hora (eventos ao vivo).
9. **Aprendizado.** As decisões do operador viram regras escritas que a IA passa a considerar.

**Tudo roda sobre dados reais.** As passagens por ponto são calculadas a partir das posições ao vivo (projeção no traçado, como nas chegadas observadas da organização); a Sentinela do Tiago detecta buraco, comboio e atraso comparando com o normal aprendido em três sábados do acervo; Investigador e Crítico rodam via OpenRouter quando há `OPENROUTER_API_KEY`. Depois de ligar, a Sentinela aquece por 15 min antes de detectar. Casos de exemplo existem só nos testes automáticos.

**Já é dado real, ao vivo:** o mapa da linha (trajeto do GTFS e ônibus do GTFS-RT da SMTR), a situação de cada ônibus, a chuva perto do caso (Alerta Rio) e a previsão de chegada do passageiro. As fontes e a validação estão em [FONTES_DE_DADOS.md](FONTES_DE_DADOS.md).

**Acesso:** a Central exige login do operador (senha com hash scrypt, sessão com token assinado e prazo de 12 h, limite de tentativas). O app do passageiro é aberto.

## Onde fica cada coisa

```
builders_day/
├── backend/                      API em Python (FastAPI)
│   └── app/
│       ├── main.py               liga tudo: cria a API e as rotas
│       ├── config.py             configurações por variável de ambiente
│       ├── dominio/modelos.py    O CONTRATO: formato de caso, decisão, aviso, previsão
│       ├── nucleo/               DADOS (Marcos): fontes externas e previsão
│       │   ├── gtfs.py           trajetos e pontos oficiais (GTFS SMTR)
│       │   ├── frota_ao_vivo.py  ônibus agora (GTFS-RT SMTR) e situação de cada um
│       │   ├── chuva.py          pluviômetros do Alerta Rio
│       │   ├── eta_ao_vivo.py    previsão de chegada com dados reais (versão 0)
│       │   ├── fontes.py         saúde de cada fonte
│       │   ├── previsao.py       interface que qualquer previsão segue
│       │   └── exemplo.py        previsão de exemplo (usada nos testes)
│       ├── agentes/              IA (Tiago): detecção, investigação, revisão, encaminhamento
│       │   ├── politica.py       regra de quando chamar o operador (pronta, com testes)
│       │   └── exemplo.py        casos de exemplo
│       ├── servicos/             peças de apoio
│       │   ├── relogio.py        horário do sistema (real ou simulado)
│       │   ├── repositorio.py    guarda casos, decisões e avisos
│       │   ├── autenticacao.py   login do operador
│       │   └── eventos.py        avisa as telas quando algo muda
│       ├── api/rotas.py          endereços da API, separados por quem usa
│       └── entregas/             eventos.csv e decisoes.csv no formato da organização
│
├── frontend/                     telas em Next.js (Luiz)
│   ├── app/page.tsx              Central do operador (só monta os componentes)
│   ├── app/passageiro/page.tsx   App do passageiro
│   ├── components/central/       indicadores, fila, detalhe do caso, decisão, histórico
│   ├── components/passageiro/    cartão de chegada, gráfico de 20 pontos, avisos
│   ├── components/layout/        cabeçalho com relógio
│   └── lib/                      conexão com a API, tipos, textos da interface
│
└── docs/                         este arquivo e a identidade visual
```

## Endereços da API

Lista completa e testável em `/docs` (Swagger).

| Endereço | Para quê |
| --- | --- |
| `POST /auth/entrar` | Login do operador (devolve o token) |
| `GET /fontes` | Saúde de cada fonte de dados externa |
| `GET /cidade` | Ônibus ativos na cidade e chuva agora (operador) |
| `GET /linhas/{linha}/mapa` | Trajeto, ônibus ao vivo, situação e chuva da linha (operador) |
| `GET /ponto/mapa` | Ponto, trajeto e ônibus chegando (passageiro) |
| `GET /relogio` | Horário do sistema e se está em simulação |
| `GET /casos` | Fila de casos |
| `GET /casos/{id}` | Tudo sobre um caso: investigação, revisão, histórico |
| `POST /casos/{id}/decisao` | Registra a decisão do operador |
| `GET /metricas` | Casos abertos, carga do operador, concordância IA × operador |
| `GET /linhas` | Linhas e pontos para o passageiro escolher |
| `GET /previsao?linha=&stop_id=` | Próximos ônibus no ponto, com faixa de incerteza |
| `GET /avisos` | Avisos aprovados |
| `GET /stream` | Eventos ao vivo para as telas |
| `GET /export/eventos.csv`, `/export/decisoes.csv` | Entregáveis do hackathon |

## Dados de exemplo × dados reais

Com `MOCK=true` (padrão de hoje), a API carrega 3 casos e uma previsão fictícios, com códigos `EX-*`, e as telas mostram a faixa amarela. Quando o núcleo e os agentes estiverem prontos, `MOCK=false` desliga os exemplos. Nada fictício é apresentado como real.

## O que cada pessoa conecta

| Quem | O que entregar | Onde encaixa |
| --- | --- | --- |
| Marcos | Previsão real (mesmo formato de `PrevisaoExemplo`) e linhas do GTFS | `nucleo/` e trocar em `api/estado.py` |
| Tiago | Sentinela, Investigador, Crítico e Aprendiz gravando casos com `repositorio.salvar_caso(...)` e chamando `politica.encaminhar(...)` | `agentes/` |
| Luiz | Deploy, painel de acerto da previsão, botão simulação/ao vivo | `frontend/` e infraestrutura |
| Daniel | README (problema, time, links) e roteiro do pitch | `README.md` |

## Como rodar no computador

```bash
# API  →  http://localhost:8000/docs
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload --port 8000

# Telas  →  http://localhost:3000
cd frontend && npm install && npm run dev

# Testes
cd backend && .venv/bin/pytest -q
```
