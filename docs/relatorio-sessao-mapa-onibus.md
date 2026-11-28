# Relatório da sessão: entendimento do desafio, mapa de ônibus ao vivo e revisão do repositório

Sábado, 28/11/2026 · Builders Day Rio, trilha Prefeitura do Rio

Este documento registra o que foi feito numa sessão de trabalho com o Claude Code: o entendimento dos dados do desafio, a construção de um mapa que acompanha um ônibus em tempo real e a revisão do esqueleto da **onda · Torre de Controle**.

> **Estado atual dos arquivos.** O mapa ficava em `mapa_onibus/` (`servidor.py`, `gtfs.py`, `index.html` e `.gitignore`) e nunca foi commitado. Na revisão final, esses arquivos já não estavam no disco. Só restavam `mapa_onibus/dados/` (o GTFS baixado) e `__pycache__/`. As seções abaixo descrevem a versão final, que pode ser reconstruída a partir do histórico da sessão.

---

## 1. Como os dados do desafio se relacionam

A fonte é o repositório da organização, `builders-day-rio/mobilidade`.

| Peça | O que é | Papel |
| --- | --- | --- |
| **GPS** | Posições dos veículos, agrupadas pelo minuto em que o servidor as recebeu (`minuto_utc`) | O que de fato aconteceu: onde cada ônibus está |
| **GTFS** | O planejado: linhas, traçados (`shapes.txt`), ordem dos pontos e intervalos | Por onde o ônibus vai passar |
| **Pedidos** | `(feita_em, id_veiculo, stop_id)`: os próximos 15 pontos de cada veículo ativo | As perguntas a responder |
| **Chegadas observadas** | Instante em que o ônibus passou pelo ponto, calculado com o GPS posterior projetado no traçado | O gabarito |

Pontos-chave:

- **A ligação entre GPS e GTFS é o `shape_id`**, válido em 78% dos registros. O `trip_id` só existe no GTFS em 16% dos casos.
- 485 das 494 linhas são programadas **por frequência**. O GTFS diz por onde o ônibus passa, mas não diz a que horas.
- **Regra para não usar informação do futuro:** só vale o registro com `datetime` anterior a `feita_em` e recebido num minuto (`minuto_utc`) anterior a `feita_em`.
- Referências de nota no caso principal: a linha de base faz 41,4%. A regra de bolso de 1,3 min por ponto faz 46,0%.
- O caminho para passar dos 46%: medir a distância **ao longo do traçado** e usar o tempo típico de cada trecho, tirado do histórico de três sábados.

---

## 2. Mapa de ônibus ao vivo (`mapa_onibus/`)

### O que faz

- Acompanha um ônibus pelo código (por exemplo `C27172`), ou lista os ônibus ativos de uma linha (por exemplo `629`) para escolher qual seguir.
- Mostra a posição, a direção, o rastro dos últimos 15 minutos e a rota planejada do GTFS, com os pontos de parada.
- O painel lateral mostra linha, rota, sentido, velocidade, horário da posição, há quanto tempo ela chegou e a **situação** (parado ou em movimento).
- Atualiza a cada 15 s. Também abre direto pelo endereço `?veiculo=<código>`.

### Como rodar

```bash
cd mapa_onibus
python3 servidor.py                 # http://localhost:8000
python3 servidor.py --porta 8001    # para não brigar com a API da onda, que também usa a 8000
```

Só usa a biblioteca padrão do Python. A porta também pode vir da variável `PORT` e o servidor escuta em `0.0.0.0`, então pode ser publicado como está, por exemplo no Railway ou no Render.

### Arquitetura

```
Navegador (index.html, Leaflet + OpenStreetMap)
   │  /api/posicoes   /api/veiculos   /api/rota
   ▼
servidor.py ── API de frota da SMTR (its.mobilidade.rio)
   │
   └─ gtfs.py ── GTFS da SMTR (dados.mobilidade.rio/gtfs/schedule), guardado em dados/gtfs.zip
```

**Por que existe um servidor:** a API de frota não envia cabeçalhos CORS. Sem eles, o navegador não consegue chamá-la direto.

| Rota | Retorno |
| --- | --- |
| `GET /api/posicoes?id_veiculo=X&minutos=N` | Posições do veículo nos últimos N minutos (de 1 a 30) |
| `GET /api/veiculos?servico=629` | Última posição de cada veículo da linha, nos últimos 3 minutos |
| `GET /api/rota?shape_id=X&servico=629` | Traçado e paradas do GTFS. Se o `shape_id` não existir, todos os traçados da linha |

**`servidor.py`**
- Respeita o limite da API de 5 requisições por segundo: no máximo 4 por segundo, com até 4 consultas em paralelo.
- Segue a paginação da API e guarda as respostas: o minuto corrente por 8 s, os minutos passados sem prazo, até 2.000 entradas.
- Descarta posições fora do município e com relógio muito errado (mais de 2 h no passado ou mais de 5 min no futuro).
- Tempos medidos: a primeira carga de 15 minutos de rastro levava cerca de 17 s antes do paralelismo e passou a 4 s. As atualizações seguintes respondem em menos de 0,1 s.

**`gtfs.py`**
- Baixa o zip, de cerca de 25 MB, e confere se ele veio inteiro. Só baixa de novo depois de 24 h. Se o download falhar, usa a cópia local.
- Monta na memória quatro índices: `shape_id` → traçado, `shape_id` → dados da linha, `shape_id` → paradas em ordem e linha → traçados.
- A carga roda em segundo plano. Leva cerca de 27 s na primeira vez, por causa do download, e 2,8 s com o zip já salvo.
- Ao carregar: 961 traçados e 494 linhas.
- Detalhe do endereço: ele responde 404 a uma consulta HEAD, mas entrega o zip normalmente com GET.

### Visual (versão final)

| Elemento | Aparência |
| --- | --- |
| Ônibus seguido | Seta amarela viva (`#ffea00`) com contorno escuro, sem sombra, 19 px, apontando para onde o ônibus vai |
| Ônibus da busca por linha | A mesma seta, com 21 px |
| Rota planejada | Linha laranja forte (`#e65100`), 8 px. Quando o ônibus não informa o traçado, a linha inteira aparece tracejada, com 6 px |
| Pontos de parada | Círculos brancos com borda marrom, raio 5 |
| Rastro | Pontos amarelos vivos soltos, sem linha ligando, raio 3,75 e borda escura de 1,5 px. A posição atual fica de fora, porque ali já está a seta |
| Ordem das camadas | Rota embaixo, rastro no meio (camada própria) e setas por cima |

**Direção da seta:** é o rumo do rastro, medido até a posição anterior que esteja a pelo menos 15 m, olhando até 2 minutos para trás. Isso evita a seta girar à toa por ruído do GPS. Sem um rastro que sirva, a página usa a direção que o veículo informa, presente em 91% dos registros ao vivo.

**Rota exibida:** é a do `shape_id` mais recente que veio preenchido. Muitos registros chegam sem esse campo, por isso não basta olhar o último.

### Flag de situação (painel lateral)

| Situação | Regra |
| --- | --- |
| **Parado no ponto final** (exceção, verificada primeiro) | Linha não circular, ônibus a até 200 m de um ponto final e parado ali há pelo menos 2 min |
| **Parado** | Em todas as posições dos últimos 15 min, o ônibus ficou a menos de 100 m da posição atual |
| **Em movimento** | Alguma posição desse período está a 100 m ou mais |
| **Sem dados suficientes** | As posições cobrem menos de 10 dos 15 minutos |

Definições usadas:
- **Parado:** todas as posições recentes ficam a menos de 100 m da posição atual. A margem absorve o ruído do GPS.
- **Linha circular:** a primeira e a última parada do traçado ficam a menos de 300 m uma da outra. No GTFS do Rio, isso separa bem os casos: 41 traçados têm as pontas a 0 m, e em todos os outros elas ficam a mais de 900 m. Também conta como circular o ônibus que a API marca com sentido `circular`.
- **Ponto final:** as duas pontas do traçado. Ao chegar ao fim, o ônibus muitas vezes já informa o traçado da volta, que começa ali. Na linha 629, o fim de `pttw` (Saens Peña) é o começo de `ue02`.

### Validações com dados ao vivo

As regras foram reproduzidas em Python e aplicadas aos dados do servidor local. A página em si não foi aberta num navegador, porque não havia Node nem um navegador headless disponível.

- **Linha 629:** 29 veículos ativos. Os 12 testados saíram como "em movimento", com deslocamentos de 300 m a 4 km.
- **Ônibus com velocidade zero:** de 10, 4 saíram como "parado" (o maior desvio foi de 55 m) e 6 como "em movimento". Esses 6 estavam só parados num sinal ou num ponto de embarque.
- **Ponto final:** de 2.186 ônibus em circulação, 329 estavam a até 200 m de um ponto final da própria linha. Entre os 12 conferidos, 7 receberam a flag. Exemplo: o `B11523` (linha 653) estava parado havia 2,2 min no Terminal Deodoro.
- **Rota pelo `shape_id` `pttw`:** 564 pontos de traçado e 102 paradas. A linha 629 tem os traçados `pttw` (Saens Peña) e `ue02` (Irajá).

### Limitações conhecidas

- A posição pode chegar alguns minutos atrasada em relação ao horário do veículo, porque a API filtra pelo horário de recebimento no servidor.
- A unidade da velocidade não é documentada pela API. A tela mostra "km/h (provável)".
- O estado fica só no navegador: não há histórico salvo.

---

## 3. Revisão do repositório `builders_day` (commit `125cc0d`)

### O que existe

- **Backend em FastAPI**, com as rotas:
  - casos, decisão do operador, métricas, linhas, previsão e avisos;
  - eventos ao vivo para as telas (`/stream`);
  - exportação de `eventos.csv` e `decisoes.csv` no formato da organização.
- **Partes prontas:** a política de quando chamar o operador (`agentes/politica.py`, com testes), o registro em memória e o relógio simulado.
- **Frontend em Next.js:** Central do operador (`/`) e App do passageiro (`/passageiro`).
- **Ainda é exemplo:** com `MOCK=true`, que é o padrão, a API serve 3 casos e uma previsão fictícios, com códigos `EX-*`. Ainda não há leitura de GPS, leitura de GTFS, previsão real nem agentes de IA.

### Resultado da verificação

| Verificação | Resultado |
| --- | --- |
| `pytest -q` | 12 testes passaram, com 1 aviso de obsolescência do `httpx` |
| `ruff check .` | Sem problemas |
| API (`uvicorn`) | `/health`, `/relogio`, `/casos`, `/metricas`, `/linhas`, `/avisos`, `/export/eventos.csv` e `/docs` respondem |
| Frontend | Não testado: o Node não está instalado na máquina |

### Como rodar

```bash
# API → http://localhost:8000/docs
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn app.main:app --reload --port 8000

# Frontend → http://localhost:3000 (Node 20)
cd frontend && npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

### Pontos de atenção

1. **Referências erradas na documentação:**
   - o `README.md` cita `app/schemas.py`, mas os modelos ficam em `app/dominio/modelos.py`;
   - o `modelos.py` cita `frontend/lib/types.ts`, mas o arquivo é `tipos.ts`.
2. **Concordância IA × operador:** "ajustou" conta como concordância, e só "rejeitou" conta como discordância. O time precisa decidir se é isso que quer medir, porque o número é comparado com a meta de 85% da Prefeitura.
3. **O replay ainda não reproduz dados:** o relógio simulado anda, mas não há GPS gravado sendo reproduzido.
4. **O mapa pode alimentar o núcleo:** ele já resolve o acesso à API de frota com limite de requisições, a carga do GTFS, a ligação entre GPS e traçado pelo `shape_id` e a detecção de ônibus parado no ponto final. São peças que `backend/app/nucleo/` vai precisar.

---

Dados: SMTR, Prefeitura do Rio de Janeiro. Mapa: © OpenStreetMap.
