"""Replay de um dia do histórico até um horário e investigação real (OpenRouter) dos casos mais graves.

Uso (de dentro de backend/, com a chave em backend/.env):
    python scripts/investigar_caso.py                       # 21/11 até 11h00 do Rio, 1 caso
    python scripts/investigar_caso.py --ate 13:55 --casos 3 # horário em UTC (HH:MM), 3 casos
    python scripts/investigar_caso.py --tipo comboio
    python scripts/investigar_caso.py --casos 3 --critico  # também roda o Crítico e mostra o que a política faria

Gasta alguns décimos de centavo por caso.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agentes import politica  # noqa: E402
from app.agentes.critico import Critico  # noqa: E402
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
    ap.add_argument("--critico", action="store_true", help="roda também o Crítico (e 1 volta de contestação)")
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
    cliente = ClienteLLM()
    inv = Investigador(cliente, config.investigador_model, ferramentas, agora=lambda: agora)
    crit = Critico(cliente, config.critico_model, ferramentas, agora=lambda: agora, reserva=config.critico_fallback)
    for caso in abertos[: args.casos]:
        print(f"=== {caso.id} · {caso.prioridade.value} · {caso.titulo}")
        print(f"    {caso.descricao}")
        r = await inv.investigar(caso)
        custo, ms = (r.custo_usd, r.ms) if r else (0.0, 0)
        if args.critico and caso.status.value == "em_revisao":
            rc = await crit.revisar(caso)
            custo, ms = custo + (rc.custo_usd if rc else 0), ms + (rc.ms if rc else 0)
            if caso.parecer and caso.parecer.veredito.value == "pede_mais_prova":
                contestacao = caso.parecer.furo_encontrado or caso.parecer.motivos
                print(f"  >>> Crítico pediu mais prova: {contestacao}")
                r2 = await inv.investigar(caso, contestacao=contestacao)
                custo, ms = custo + (r2.custo_usd if r2 else 0), ms + (r2.ms if r2 else 0)
                if caso.status.value == "em_revisao":
                    rc = await crit.revisar(caso)
                    custo, ms = custo + (rc.custo_usd if rc else 0), ms + (rc.ms if rc else 0)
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
        if caso.parecer:
            pa = caso.parecer
            print(f"  CRÍTICO ({pa.modelo}): {pa.veredito.value} · confiança {pa.confianca:.2f}")
            print(f"    motivos: {pa.motivos}")
            print(f"    furo: {pa.furo_encontrado}")
        if args.critico and caso.dossie:
            d = caso.dossie
            provas_ok = bool(d.provas) and all(p.verificada for p in d.provas)
            enc = politica.encaminhar(caso.parecer, d.nivel_sugerido, d.pontos_afetados, provas_ok)
            print(f"  POLÍTICA faria: {enc.status.value} · {enc.motivo}")
        print(f"  total do caso: US$ {custo:.4f} · {ms / 1000:.1f} s")
        tamanho = sum(len(r.model_dump_json()) for r in caso.recibos)
        print(f"  recibos guardados no caso: {[r.id for r in caso.recibos]} ({tamanho / 1000:.1f} kB)")
        print()


if __name__ == "__main__":
    asyncio.run(main())
