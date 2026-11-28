"""Agentes (frente do Tiago).

Fluxo de um caso:

    Sentinela (regras)  →  Investigador (IA)  →  Crítico (IA, outro modelo)  →  Política de risco  →  Operador
         detecta             reúne provas           tenta derrubar                decide se segue        decide
                                                                                  sozinho ou vai ao
                                                                                  operador

Módulos:
- politica.py   regra de encaminhamento (pronta, com testes)
- exemplo.py    casos de exemplo para destravar a Central
- a criar:      sentinela.py, investigador.py, critico.py, aprendiz.py, llm.py (adaptadores Anthropic/Groq)

Cada agente grava o caso com `repositorio.salvar_caso(...)`, registra cada passo em `caso.passos`
e avisa as telas com `eventos.publicar("caso", {...})`.
"""
