"""Roda a Sentinela em replay sobre um dia do histórico da organização.

O normal é aprendido nos OUTROS dias (nunca no dia analisado). O relógio avança em passos e,
a cada passo, a Sentinela só recebe as passagens já conhecidas naquele instante.

Uso (de dentro de backend/):
    python scripts/rodar_sentinela.py
    python scripts/rodar_sentinela.py --dia 2026-11-21 --passo 30 --eventos ../saidas/eventos-sentinela.csv

Por padrão procura os dados em ../../../../builders-day-rio/mobilidade/historico (ou em $ORG_HISTORICO).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agentes.normal import NormalHistorico  # noqa: E402
from app.agentes.passagens import FonteReplay, ler_chegadas  # noqa: E402
from app.agentes.sentinela import GerenciadorCasos, Sentinela  # noqa: E402
from app.entregas.csv_organizacao import eventos_csv  # noqa: E402

PADRAO = Path(__file__).resolve().parents[4] / "builders-day-rio" / "mobilidade" / "historico"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--historico", default=os.getenv("ORG_HISTORICO", str(PADRAO)))
    ap.add_argument("--dia", default="2026-11-21", help="dia analisado; os outros viram o normal")
    ap.add_argument("--passo", type=int, default=30, help="segundos entre ciclos")
    ap.add_argument("--aquecimento", type=int, default=20, help="minutos iniciais sem gerar casos")
    ap.add_argument("--eventos", help="grava eventos.csv neste caminho")
    ap.add_argument("--mostrar", type=int, default=12, help="casos de exemplo a imprimir")
    args = ap.parse_args()

    pasta = Path(args.historico)
    arquivos = sorted(pasta.glob("chegadas-observadas-*.csv*"))
    alvo = [a for a in arquivos if args.dia in a.name]
    outros = [a for a in arquivos if args.dia not in a.name]
    if not alvo or not outros:
        sys.exit(f"Preciso do dia {args.dia} e de pelo menos outro dia em {pasta}")

    t0 = time.perf_counter()
    normal = NormalHistorico.aprender(ler_chegadas(a) for a in outros)
    rotulo = " e ".join(a.name.split("-")[-1][:2] + "/" + a.name.split("-")[-2] for a in outros)
    print(
        f"Normal aprendido em {', '.join(a.name for a in outros)}: {normal.resumo()} ({time.perf_counter() - t0:.1f}s)"
    )

    fonte = FonteReplay(ler_chegadas(alvo[0]))
    sentinela = Sentinela(normal, rotulo_normal=f"sábados {rotulo}")
    gerente = GerenciadorCasos()

    agora = fonte.inicio + timedelta(minutes=args.aquecimento)  # type: ignore[operator]
    fim = fonte.fim
    sentinela.alimentar(fonte.novas_ate(agora))

    acoes: Counter[str] = Counter()
    casos = {}
    tempos: list[float] = []
    while agora <= fim:  # type: ignore[operator]
        c0 = time.perf_counter()
        sentinela.alimentar(fonte.novas_ate(agora))
        candidatos = sentinela.avaliar(agora)
        for m in gerente.aplicar(candidatos, agora):
            acoes[f"{m.caso.tipo.value}:{m.acao}"] += 1
            casos[m.caso.id] = m.caso
        tempos.append(time.perf_counter() - c0)
        agora += timedelta(seconds=args.passo)

    tempos.sort()
    print(
        f"\nCiclos: {len(tempos)} · tempo por ciclo: mediana {tempos[len(tempos) // 2] * 1000:.0f} ms, "
        f"máx {tempos[-1] * 1000:.0f} ms"
    )
    print("\nMudanças por tipo:")
    for k, v in sorted(acoes.items()):
        print(f"  {k:24s} {v}")
    por_tipo = Counter(c.tipo.value for c in casos.values())
    por_prioridade = Counter(c.prioridade.value for c in casos.values())
    print(f"\nCasos: {len(casos)} · por tipo {dict(por_tipo)} · por prioridade {dict(por_prioridade)}")

    ordem = {"alta": 0, "media": 1, "baixa": 2, "normal": 3}
    amostra = sorted(casos.values(), key=lambda c: (ordem[c.prioridade.value], -c.confianca_regra))
    print("\nExemplos:")
    for c in amostra[: args.mostrar]:
        print(f"- [{c.id}] {c.prioridade.value:5s} {c.confianca_regra:.2f} {c.titulo}")
        print(f"    {c.descricao}")
        print(f"    evidência: {c.evidencia_regra}")

    if args.eventos:
        destino = Path(args.eventos)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(eventos_csv(list(casos.values())), encoding="utf-8")
        print(f"\neventos.csv gravado em {destino}")


if __name__ == "__main__":
    main()
