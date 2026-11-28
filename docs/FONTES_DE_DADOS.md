# Fontes de dados: o que usamos e como validamos

Validação feita em 28/11/2026, entre 13h10 e 13h30 (hora do Rio). Só entra no produto a fonte que respondeu com dado atual, completo e de origem oficial. A Central mostra a saúde de cada fonte ao vivo (`GET /fontes`).

## Em uso

| Fonte | Órgão | Endereço | Evidência da validação | Uso no produto |
| --- | --- | --- | --- | --- |
| **GTFS-RT, posições dos ônibus** | SMTR | `https://dados.mobilidade.rio/gtfs/realtime/onibus/vehicle-positions` | Padrão GTFS-Realtime 2.0. 1.572 veículos em 297 linhas, todos com `route_id` e `trip_id`. Feed com 38 s de idade; idade das posições: mediana 49 s, p90 61 s | Ônibus no mapa, situação (parado / em movimento / ponto final), previsão de chegada ao vivo |
| **GTFS planejado** | SMTR | `https://dados.mobilidade.rio/gtfs/schedule` | Zip de 22,4 MB baixado e testado. 961 traçados de 494 linhas | Trajeto e pontos de cada linha, nome e sentido, base da previsão |
| **Pluviômetros** | Alerta Rio (Prefeitura) | `http://alertario.rio.rj.gov.br/upload/xml/Chuvas.xml` | 33 estações com latitude/longitude; chuva em 5, 10, 15 min, 1 h, 4 h, 24 h e 96 h; leitura atualizada a cada ~5 min. Uma resposta veio vazia no teste: há nova tentativa e cache | Chuva perto do caso, panorama da cidade |
| **Acervo do desafio** | Organização / SMTR | `builders-day-rio/mobilidade` | 47 de 47 arquivos conferem com o SHA-256 publicado em `ARQUIVOS.md` | Histórico, exemplos com gabarito, medição da previsão |
| **Mapa base** | OpenStreetMap | `https://tile.openstreetmap.org` | Aberto, com atribuição | Fundo do mapa |

## Posições dos ônibus: duas fontes com troca automática

| Ordem | Fonte | Cobertura medida | Quando é usada |
| --- | --- | --- | --- |
| 1ª | API de frota `its.mobilidade.rio` (GPS completo) | ~2.790 ônibus por minuto em 408 linhas (histórico de sábado, 21/11, 10h–11h30) | Sempre que `/readyz` responde pronto e o minuto anterior vem completo |
| 2ª | GTFS-RT da SMTR | ~1.570 ônibus em 288 linhas, cerca de 56% da frota (28/11, 13h45) | Automaticamente, quando a 1ª falha |

A Central mostra qual fonte está ativa e, na reserva, avisa "cobre ~56% da frota". O caminho da 1ª fonte é testado com 130 registros reais da linha 483 do acervo (`backend/tests/test_frota.py`), já que a API estava fora do ar durante o desenvolvimento.

## Testadas e descartadas

| Fonte | Resultado | Decisão |
| --- | --- | --- |
| API de frota `its.mobilidade.rio/v1/geolocalizacao/veiculos` | HTTP 500 em todas as tentativas. O próprio `/readyz` da API respondeu `{"detail":"redis unavailable"}` (503). Nossos parâmetros estavam corretos (formato errado devolve 422) | Mantida como fonte principal, com o GTFS-RT como reserva automática |
| `api.dados.rio` (ocorrências do COR, alagamentos, pluviometria) | HTTP 503 em todos os endereços testados | Fora do produto. Próximo passo: ocorrências do COR como ferramenta do Investigador |
| `websempre.rio.rj.gov.br` | "Request Rejected" para acesso automatizado | Descartada: insistir seria uso indevido |
| Mapa base CARTO | Passou a exigir chave de API | Trocado por OpenStreetMap |

## Como reproduzir

```bash
# GTFS-RT: idade do feed e número de veículos
curl -s https://dados.mobilidade.rio/gtfs/realtime/onibus/vehicle-positions -o vp.pb
python3 -c "from google.transit import gtfs_realtime_pb2 as g; import time; f=g.FeedMessage(); f.ParseFromString(open('vp.pb','rb').read()); print(len(f.entity), int(time.time()-f.header.timestamp), 's')"

# Alerta Rio: estações e hora da leitura
curl -s http://alertario.rio.rj.gov.br/upload/xml/Chuvas.xml | head -c 300

# API de frota: saúde
curl -s https://its.mobilidade.rio/readyz

# Integridade do acervo do desafio
cd builders-day-rio/mobilidade && sha256sum -c <(grep '^| `' ARQUIVOS.md | awk -F'|' '{gsub(/[` ]/,"",$2); gsub(/[` ]/,"",$4); print $4"  "$2}')
```
