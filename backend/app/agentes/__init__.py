"""Agentes (frente do Tiago).

Fluxo de um caso:

    Sentinela (regras)  →  Investigador (IA)  →  Crítico (IA, outro modelo)  →  Política de risco  →  Operador
         detecta             reúne provas           tenta derrubar                decide se segue        decide
                                                                                  sozinho ou vai ao
                                                                                  operador

Módulos:
- politica.py   regra de encaminhamento (pronta, com testes)
- sentinela.py  regras de buraco, comboio e atraso + GerenciadorCasos (um caso por chave)
- passagens.py  entrada da Sentinela: passagens por ponto, com `conhecida_em` (regra de corte no tempo)
- normal.py     intervalo e tempo de trecho normais, aprendidos em outros dias
- exemplo.py    casos de exemplo para destravar a Central
- llm.py        cliente OpenRouter + laço de ferramentas com recibos (`rodar_agente`)
- a criar:      investigador.py, critico.py, aprendiz.py, orquestrador.py

Replay da Sentinela num dia do histórico: `python scripts/rodar_sentinela.py` (de dentro de backend/).

Cada agente grava o caso com `repositorio.salvar_caso(...)`, registra cada passo em `caso.passos`
e avisa as telas com `eventos.publicar("caso", {...})`.
"""
