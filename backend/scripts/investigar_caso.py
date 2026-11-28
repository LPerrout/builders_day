"""Replay de um dia do histórico até um horário e investigação real (OpenRouter) dos casos mais graves.

Uso (de dentro de backend/, com a chave em backend/.env):
    python scripts/investigar_caso.py                       # 21/11 até 11h00 do Rio, 1 caso
    python scripts/investigar_caso.py --ate 13:55 --casos 3 # horário em UTC (HH:MM), 3 casos
    python scripts/investigar_caso.py --tipo comboio

Gasta alguns décimos de centavo por caso.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agentes.ferramentas import Ferramentas  # noqa: E402
from app.agentes.investigador import Investigador  # noqa: E402
from app.agentes.llm import ClienteLLM  # noqa: E402
from app.agentes.normal import NormalHistorico  # noqa: E402
from app.agentes.passagens import FonteReplay, ler_chegadas  # noqa: E402
from app.agentes.sentinela import GerenciadorCasos, Sentinela  # noqa: E402
from app.config import config  # noqa: E402
from app.servicos.repositorio import Repositorio  # noqa: E402

PADRAO = Path(__file__).resolve().parents[4] / "builders-day-rio" / "mobilidade" / "historico"
ORDEM = {"alta": 0, "media": 1, "baixa": 2, "normal": 3}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--historico", default=str(PADRAO))
    ap.add_argument("--dia", default="2026-11-21")
    ap.add_argument("--ate", default="14:00", help="horário UTC do replay (HH:MM); 14:00Z = 11h00 no Rio")
    ap.add_argument("--casos", type=int, default=1)
    ap.add_argument("--tipo", choices=["buraco", "comboio", "atraso"])
    args = ap.parse_args()

    pasta = Path(args.historico)
    arquivos = sorted(pasta.glob("chegadas-observadas-*.csv*"))
    alvo = next(a for a in arquivos if args.dia in a.name)
    outros = [a for a in arquivos if args.dia not in a.name]
    normal = NormalHistorico.aprender(ler_chegadas(a) for a in outros)

    fonte = FonteReplay(ler_chegadas(alvo))
    sentinela, gerente, repo = (
        Sentinela(normal, rotulo_normal="sábados 07/11 e 14/11"),
        GerenciadorCasos(),
        Repositorio(),
    )
    h, m = map(int, args.ate.split(":"))
    fim = datetime.fromisoformat(f"{args.dia}T{h:02d}:{m:02d}:00+00:00")
    agora = fonte.inicio + timedelta(minutes=20)  # type: ignore[operator]
    while agora <= fim:
        sentinela.alimentar(fonte.novas_ate(agora))
        for mud in gerente.aplicar(sentinela.avaliar(agora), agora):
            repo.salvar_caso(mud.caso)
        agora += timedelta(seconds=30)
    agora = fim

    abertos = [c for c in gerente.abertos() if not args.tipo or c.tipo.value == args.tipo]
    abertos.sort(key=lambda c: (ORDEM[c.prioridade.value], -c.confianca_regra))
    print(
        f"Replay até {fim:%H:%M}Z: {len(gerente.abertos())} casos abertos. Investigando {min(args.casos, len(abertos))}.\n"
    )

    ferramentas = Ferramentas(sentinela, normal, agora=lambda: agora, repositorio=repo).lista()
    inv = Investigador(ClienteLLM(), config.investigador_model, ferramentas, agora=lambda: agora)
    for caso in abertos[: args.casos]:
        print(f"=== {caso.id} · {caso.prioridade.value} · {caso.titulo}")
        print(f"    {caso.descricao}")
        r = await inv.investigar(caso)
        for passo in caso.passos:
            extra = f" ({passo.ms} ms)" if passo.ms else ""
            print(f"    · {passo.agente:12s} {passo.acao:22s} {passo.resumo[:150]}{extra}")
        print(f"  status: {caso.status.value} · confiança do Investigador: {caso.confianca}")
        if caso.dossie:
            d = caso.dossie
            print(f"  hipótese: {d.hipotese}")
            for p in d.provas:
                print(f"    {'✔' if p.verificada else '✘'} [{p.ref}] {p.descricao}")
            print(f"  alternativas: {d.alternativas}")
            print(f"  lacunas: {d.lacunas}")
            print(f"  aviso ({d.nivel_sugerido.value}): {d.texto_sugerido}")
            print(f"  modelo: {d.modelo}")
        if r:
            print(
                f"  {r.chamadas_ferramenta} consultas · {r.tokens} tokens · US$ {r.custo_usd:.4f} · {r.ms / 1000:.1f} s"
            )
        print()


if __name__ == "__main__":
    asyncio.run(main())
