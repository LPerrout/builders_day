"""Confere a ligação com o OpenRouter: chave, modelos e uma chamada curta por agente.

Uso (de dentro de backend/, com a chave em backend/.env):
    python scripts/testar_llm.py            # confere modelos e faz 1 chamada curta em cada um
    python scripts/testar_llm.py --so-lista # só confere se os modelos existem (não gasta nada)

Cada chamada custa uma fração de centavo de dólar.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agentes.llm import ClienteLLM, ErroLLM, slug  # noqa: E402
from app.config import config  # noqa: E402

AGENTES = {
    "Investigador": config.investigador_model,
    "Crítico": config.critico_model,
    "Crítico (reserva)": config.critico_fallback,
    "Aprendiz": config.aprendiz_model,
}


async def main(so_lista: bool) -> int:
    cliente = ClienteLLM()
    falhas = 0

    try:
        disponiveis = await cliente.modelos_disponiveis()
    except Exception as e:
        print(f"Não consegui listar os modelos do OpenRouter: {e}")
        return 1
    for agente, modelo in AGENTES.items():
        ok = slug(modelo) in disponiveis
        falhas += not ok
        print(f"{'ok ' if ok else 'NÃO EXISTE'}  {agente:18s} {slug(modelo)}")

    if so_lista:
        return falhas
    if not cliente.configurado:
        print("\nOPENROUTER_API_KEY está vazia. Cole a chave em backend/.env e rode de novo.")
        return 1

    print()
    for agente, modelo in AGENTES.items():
        try:
            r = await cliente.conversar(
                modelo, [{"role": "user", "content": 'Responda só com o JSON {"ok": true}.'}], max_tokens=200
            )
            custo = f"US$ {r.custo_usd:.5f}" if r.custo_usd is not None else "custo n/d"
            print(
                f"ok   {agente:18s} {r.ms} ms · {r.tokens_entrada + r.tokens_saida} tokens · {custo} · {r.texto[:40]!r}"
            )
        except ErroLLM as e:
            falhas += 1
            print(f"FALHOU {agente:16s} {e}")
    return falhas


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--so-lista", action="store_true")
    sys.exit(1 if asyncio.run(main(ap.parse_args().so_lista)) else 0)
