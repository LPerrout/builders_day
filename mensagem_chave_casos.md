# Para Luiz e Daniel: formato da `chave` dos casos

No `backend/app/dominio/modelos.py`, a `chave` está descrita como `tipo:linha:sentido:stop_id`. Na prática, a Sentinela gera `tipo:linha:destino:alvo`, e o último pedaço muda conforme o tipo do caso:

| Tipo | Exemplo | O último pedaço é |
| --- | --- | --- |
| buraco | `buraco:483:General Osório:<shape_id>` | o traçado (um caso por trajeto, não por ponto) |
| comboio | `comboio:483:General Osório:<veículo1>+<veículo2>` | o par de veículos |
| atraso | `atraso:483:General Osório:<id_veiculo>` | o veículo |

O terceiro pedaço é o **destino escrito no ônibus** (ex.: "General Osório"), não um 0/1 de sentido.

Código: `backend/app/agentes/sentinela.py` (linhas 210, 278 e 375).

## Na prática

1. **Não tirem nada de dentro da chave na tela.** Para ponto, veículo e sentido, usem os campos `stop_id`, `id_veiculo` e `sentido` do caso.
2. **A chave só serve para não duplicar caso.** Enquanto a mesma condição continua, o caso é atualizado. Se ela voltar até 20 min depois de encerrada, o mesmo caso reabre com o mesmo `id`. Dá para confiar no `id` para card, link e decisão.
3. **Luiz:** se quiser, corrijo a descrição no `modelos.py` para `tipo:linha:destino:alvo (alvo = traçado, par de veículos ou veículo)`. É só texto, o contrato não muda.

— Tiago
