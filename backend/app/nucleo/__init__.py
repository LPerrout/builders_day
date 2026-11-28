"""Núcleo de dados (frente do Marcos).

Responsável por transformar GPS + GTFS em informação confiável:

- ingestão: ler a API de frota ao vivo (ou um arquivo gravado, no replay);
- gêmeo digital: estado de cada ônibus no traçado, com flags de qualidade;
- previsão: chegada com faixa (P10–P90) e 20 quantis para o gráfico do passageiro;
- "normal" de cada trecho e intervalo planejado (GTFS frequencies).

Regra de ouro: toda consulta "no instante T" usa só registros com datetime < T
e recebidos num minuto anterior a T.

Hoje existe só `exemplo.py` (previsão de exemplo). A versão real implementa a mesma
interface `ProvedorPrevisao` de `previsao.py`, e a API não muda.
"""
