"""eventos.csv e decisoes.csv no formato exato dos modelos da organização
(builders-day-rio/mobilidade/referencias/modelo-*.csv). Sem colunas inventadas."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

from ..dominio.modelos import CasoDetalhe, NivelAviso

COLUNAS_EVENTOS = [
    "id_evento",
    "detectado_em",
    "tipo",
    "servico",
    "id_veiculo",
    "stop_id",
    "descricao",
    "evidencia",
    "confianca",
    "modelo_detector",
]
COLUNAS_DECISOES = [
    "id_evento",
    "avaliado_em",
    "modelo_triagem",
    "confianca_triagem",
    "recomendacao",
    "texto_sugerido",
    "justificativa",
    "decisao_humana",
    "operador",
    "decidido_em",
    "texto_final",
]


def _iso(t: datetime | None) -> str:
    if t is None:
        return ""
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _csv(colunas: list[str], linhas: list[dict[str, object]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=colunas, lineterminator="\n")
    w.writeheader()
    w.writerows(linhas)
    return buf.getvalue()


def eventos_csv(casos: list[CasoDetalhe]) -> str:
    linhas = [
        {
            "id_evento": c.id,
            "detectado_em": _iso(c.detectado_em),
            "tipo": c.tipo.value,
            "servico": c.linha,
            "id_veiculo": c.id_veiculo or "",
            "stop_id": c.stop_id or "",
            "descricao": c.descricao,
            "evidencia": c.evidencia_regra,
            "confianca": f"{c.confianca_regra:.2f}",
            "modelo_detector": c.detector,
        }
        for c in sorted(casos, key=lambda c: c.detectado_em)
    ]
    return _csv(COLUNAS_EVENTOS, linhas)


def decisoes_csv(casos: list[CasoDetalhe]) -> str:
    linhas = []
    for c in sorted(casos, key=lambda c: c.detectado_em):
        if c.parecer is None:
            continue
        avisar = bool(c.dossie and c.dossie.nivel_sugerido is not NivelAviso.nenhum)
        linhas.append(
            {
                "id_evento": c.id,
                "avaliado_em": _iso(c.parecer.avaliado_em),
                "modelo_triagem": c.parecer.modelo,
                "confianca_triagem": f"{c.parecer.confianca:.2f}",
                "recomendacao": "avisar" if avisar else "nao_avisar",
                "texto_sugerido": (c.dossie.texto_sugerido if c.dossie else "") or "",
                "justificativa": c.parecer.motivos,
                "decisao_humana": c.decisao.decisao.value if c.decisao else "",
                "operador": c.decisao.operador if c.decisao else "",
                "decidido_em": _iso(c.decisao.decidido_em) if c.decisao else "",
                "texto_final": (c.decisao.texto_final or "") if c.decisao else "",
            }
        )
    return _csv(COLUNAS_DECISOES, linhas)
