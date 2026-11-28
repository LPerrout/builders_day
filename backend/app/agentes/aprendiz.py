"""Aprendiz: lê as decisões do operador e escreve o manual operacional vivo.

Para cada decisão nova (aceitou, rejeitou, ajustou) o modelo vê o que a IA recomendou e o que o
operador fez. Quando há um padrão claro, ele propõe poucas regras curtas. O código garante:
- só aprende com decisões ainda não usadas por nenhuma regra (cada regra cita os casos de origem);
- regra sem origem, com origem inventada, vazia, longa demais ou repetida é descartada;
- erro do modelo ou JSON inválido nunca derruba o fluxo: devolve lista vazia.

O Aprendiz não salva nada: devolve as regras novas para quem o chamou gravar no repositório.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ..dominio.modelos import CasoDetalhe, DecisaoHumana, NivelAviso, RegraManual
from .llm import ClienteLLM, ErroLLM, rodar_agente

MIN_DECISOES = 2  # só aprende com pelo menos isso de decisões novas
MAX_REGRAS_ATIVAS = 8
MAX_REGRAS_NOVAS = 3
TAM_REGRA_PEDIDO = 200  # o prompt pede até isso
TAM_REGRA_MAX = 280  # o código tolera até isso
PRAZO_S = 60.0

SISTEMA = f"""Você é o Aprendiz da Torre de Controle, a central que acompanha os ônibus municipais do Rio de Janeiro para a SMTR.
Uma IA (Investigador e Crítico) recomenda avisos ao passageiro e um operador humano aceita, rejeita ou ajusta cada um.
Seu trabalho é ler essas decisões e escrever regras curtas para o manual operacional, para que a IA concorde mais com o operador nos próximos casos.

Como trabalhar:
- Olhe principalmente as rejeições e os ajustes: é onde a IA errou. Aceitações mostram o que já está certo.
- Escreva no máximo {MAX_REGRAS_NOVAS} regras novas. Cada uma com até {TAM_REGRA_PEDIDO} caracteres, imperativa e específica.
  Exemplo: "Em buraco com menos de 4 pontos e normal de poucas amostras, não sugerir aviso ativo."
- Cada regra precisa listar em "origem" os ids dos casos que a justificam (pelo menos 1, e só ids que estão na entrada).
- Só escreva regra quando houver padrão claro, de preferência em mais de um caso. Não invente regra sem base.
- Não repita nem reescreva as regras que já existem no manual.
- Se não houver padrão claro, devolva a lista vazia.

Responda APENAS com um objeto JSON, sem texto em volta:
{{"regras": [{{"regra": "texto da regra", "origem": ["SN-0001", "SN-0004"]}}]}}"""


def _numero(regra_id: str) -> int:
    m = re.fullmatch(r"MAN-(\d+)", regra_id.strip())
    return int(m.group(1)) if m else 0


def _normalizar(texto: str) -> str:
    return " ".join(texto.lower().split())


def _resumir_caso(caso: CasoDetalhe) -> dict[str, Any]:
    d = caso.decisao
    assert d is not None
    dossie, parecer = caso.dossie, caso.parecer
    ia_avisou = bool(dossie and dossie.nivel_sugerido is not NivelAviso.nenhum)
    resumo: dict[str, Any] = {
        "id_caso": caso.id,
        "tipo": caso.tipo.value,
        "linha": caso.linha,
        "recomendacao_ia": "avisar" if ia_avisou else "nao_avisar",
        "nivel_sugerido": dossie.nivel_sugerido.value if dossie else None,
        "texto_sugerido": dossie.texto_sugerido if dossie else None,
        "confianca_caso": caso.confianca,
        "parecer_veredito": parecer.veredito.value if parecer else None,
        "parecer_confianca": parecer.confianca if parecer else None,
        "decisao_humana": d.decisao.value,
        "texto_final_operador": d.texto_final,
    }
    if d.decisao is not DecisaoHumana.aceitou:
        resumo["a_ia_errou"] = True
    return resumo


def _descrever(decididos: list[CasoDetalhe], regras_atuais: list[RegraManual]) -> str:
    erros = [c for c in decididos if c.decisao and c.decisao.decisao is not DecisaoHumana.aceitou]
    acertos = [c for c in decididos if c not in erros]
    texto = "Decisões do operador ainda não aprendidas.\n"
    texto += f"\nRejeições e ajustes (a IA errou), {len(erros)}:\n"
    texto += json.dumps([_resumir_caso(c) for c in erros], ensure_ascii=False, indent=1)
    texto += f"\n\nAceitações (a IA acertou), {len(acertos)}:\n"
    texto += json.dumps([_resumir_caso(c) for c in acertos], ensure_ascii=False, indent=1)
    ativas = [r.regra for r in regras_atuais if r.ativa]
    texto += "\n\nRegras que já existem no manual (não repita):\n"
    texto += "\n".join(f"- {r}" for r in ativas) if ativas else "(nenhuma)"
    return texto + "\n\nEscreva as regras novas e responda com o JSON."


class Aprendiz:
    def __init__(
        self,
        cliente: ClienteLLM,
        modelo: str,
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.cliente = cliente
        self.modelo = modelo
        self.agora = agora

    async def aprender(self, casos: list[CasoDetalhe], regras_atuais: list[RegraManual]) -> list[RegraManual]:
        """Devolve SÓ as regras novas (não salva). Nunca levanta."""
        usados = {i for r in regras_atuais for i in r.origem_decisoes}
        novos = [c for c in casos if c.decisao is not None and c.id not in usados]
        if len(novos) < MIN_DECISOES:
            return []

        try:
            resultado = await rodar_agente(
                self.cliente,
                agente="aprendiz",
                modelo=self.modelo,
                sistema=SISTEMA,
                usuario=_descrever(novos, regras_atuais),
                ferramentas=None,
                json_final=True,
                max_tokens=1500,
                prazo_s=PRAZO_S,
                agora=self.agora,
            )
            resposta = resultado.json()
        except ErroLLM:
            return []

        brutas = resposta.get("regras")
        if not isinstance(brutas, list):
            return []

        ids_enviados = {c.id for c in novos}
        vistos = {_normalizar(r.regra) for r in regras_atuais}
        proximo = max((_numero(r.id) for r in regras_atuais), default=0) + 1
        criadas: list[RegraManual] = []
        for item in brutas:
            if len(criadas) >= MAX_REGRAS_NOVAS:
                break
            if not isinstance(item, dict):
                continue
            texto = str(item.get("regra") or "").strip()
            if not texto or len(texto) > TAM_REGRA_MAX or _normalizar(texto) in vistos:
                continue
            origem_bruta = item.get("origem")
            if not isinstance(origem_bruta, list):
                continue
            origem = list(dict.fromkeys(str(i).strip() for i in origem_bruta if str(i).strip() in ids_enviados))
            if not origem:
                continue
            vistos.add(_normalizar(texto))
            criadas.append(
                RegraManual(
                    id=f"MAN-{proximo:03d}", regra=texto, origem_decisoes=origem, ativa=True, criada_em=self.agora()
                )
            )
            proximo += 1
        return criadas


def regras_para_prompt(regras: list[RegraManual]) -> list[str]:
    """Textos das regras ativas, mais recentes primeiro, no máximo MAX_REGRAS_ATIVAS."""
    ativas = sorted((r for r in regras if r.ativa), key=lambda r: r.criada_em, reverse=True)
    return [r.regra for r in ativas[:MAX_REGRAS_ATIVAS]]
