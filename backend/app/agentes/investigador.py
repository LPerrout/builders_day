"""Investigador: recebe um caso da Sentinela, consulta as ferramentas e monta o dossiê.

O modelo escolhe quais ferramentas chamar (isso é o "fluxo agêntico"). O código depois:
- confere cada prova contra os recibos emitidos nesta execução (prova sem recibo não vale);
- grava os passos no caso, com tempo, tokens e custo;
- muda o status: `em_revisao` (vai para o Crítico) ou `nao_verificado` (estourou limite,
  resposta inválida ou prova sem origem).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from ..dominio.modelos import CasoDetalhe, Dossie, NivelAviso, PassoAgente, Prova, StatusCaso
from .llm import ClienteLLM, ErroLLM, ResultadoAgente, guardar_recibos, proxima_rodada, recibos_validos, rodar_agente

MAX_CHAMADAS = 8
PRAZO_S = 75.0

SISTEMA = """Você é o Investigador da Torre de Controle, a central que acompanha os ônibus municipais do Rio de Janeiro para a SMTR.
Uma regra automática (a Sentinela) abriu um caso. Seu trabalho é verificar com dados se o problema é real, explicar a causa mais provável e sugerir se vale avisar o passageiro.

Como trabalhar:
- Use as ferramentas para checar o caso. Consulte só o necessário: no máximo 8 consultas.
- Cada resultado de ferramenta vem com um "recibo" (R1, R2...). Toda prova que você citar precisa do recibo de onde ela saiu. Prova sem recibo é descartada.
- Considere explicações alternativas antes de concluir. As mais comuns nestes dados:
  * falha de GPS: o veículo perde o traçado (22% dos registros vêm sem shape_id) e some das passagens, sem que o ônibus tenha sumido de verdade;
  * cobertura parcial: nem todo veículo da linha aparece, então um intervalo pode parecer maior do que é;
  * comboio logo antes: dois ônibus juntos costumam deixar um buraco atrás deles;
  * fim de operação, troca de linha ou recolhimento à garagem.
- Seja honesto sobre o que não dá para saber. Liste em "lacunas".
- O texto para o passageiro, se houver, tem no máximo 200 caracteres, em português simples, sem jargão (nada de "shape", "GPS", "headway") e sem prometer horário exato.

Nível de aviso:
- "nenhum": não muda a espera do passageiro ou a evidência é fraca;
- "generico": aviso no app para quem consulta a linha;
- "ativo": aviso direto nos pontos afetados (só para problema forte e confirmado).

Responda no fim APENAS com um objeto JSON, sem texto em volta:
{
  "hipotese": "causa mais provável, em uma frase",
  "provas": [{"descricao": "fato observado", "ref": "R1"}],
  "alternativas": ["outra explicação e por que é menos provável"],
  "pontos_afetados": 0,
  "passageiros_afetados_estimados": null,
  "lacunas": ["o que não foi possível verificar"],
  "texto_sugerido": "aviso ao passageiro ou null",
  "nivel_sugerido": "nenhum | generico | ativo",
  "confianca": 0.0
}"""


def _descrever_caso(caso: CasoDetalhe, regras_do_manual: list[str], contestacao: str | None = None) -> str:
    dados = {
        "id_caso": caso.id,
        "tipo": caso.tipo.value,
        "linha": caso.linha,
        "sentido": caso.sentido,
        "ponto": caso.stop_name,
        "stop_id": caso.stop_id,
        "veiculo": caso.id_veiculo,
        "titulo": caso.titulo,
        "descricao": caso.descricao,
        "evidencia_da_regra": caso.evidencia_regra,
        "observado_min": caso.observado_min,
        "normal_min": caso.normal_min,
        "detectado_em": caso.detectado_em.strftime("%H:%M:%SZ"),
    }
    texto = "Caso aberto pela Sentinela:\n" + json.dumps(dados, ensure_ascii=False, indent=1)
    if regras_do_manual:
        texto += "\n\nManual operacional (aprendido com decisões do operador):\n" + "\n".join(
            f"- {r}" for r in regras_do_manual
        )
    if contestacao and caso.dossie:
        texto += (
            "\n\nVocê já investigou este caso e um revisor independente contestou. Seu dossiê anterior:\n"
            + json.dumps(caso.dossie.model_dump(mode="json", exclude={"modelo"}), ensure_ascii=False)
            + f"\n\nContestação do revisor: {contestacao}\n"
            "Verifique especificamente o ponto contestado. Se o revisor tiver razão, mude a conclusão. "
            "Os recibos antigos não valem mais: cite só recibos desta nova investigação."
        )
    return texto + "\n\nInvestigue e responda com o JSON."


def montar_dossie(resposta: dict[str, Any], resultado: ResultadoAgente) -> Dossie:
    """Valida o JSON do modelo e marca quais provas têm recibo."""
    provas_brutas = [p for p in resposta.get("provas") or [] if isinstance(p, dict)]
    validas = recibos_validos([str(p.get("ref", "")) for p in provas_brutas], resultado)
    provas = [
        Prova(descricao=str(p.get("descricao", "")), ref=str(p.get("ref", "")), verificada=ok)
        for p, ok in zip(provas_brutas, validas, strict=True)
    ]
    nivel = str(resposta.get("nivel_sugerido") or "nenhum").strip().lower()
    texto = resposta.get("texto_sugerido")
    texto = str(texto).strip()[:280] if texto not in (None, "", "null") else None
    return Dossie(
        hipotese=str(resposta.get("hipotese") or "").strip() or "sem hipótese",
        provas=provas,
        alternativas=[str(a) for a in resposta.get("alternativas") or []],
        passageiros_afetados_estimados=_int(resposta.get("passageiros_afetados_estimados")),
        pontos_afetados=_int(resposta.get("pontos_afetados")),
        lacunas=[str(a) for a in resposta.get("lacunas") or []],
        texto_sugerido=texto,
        nivel_sugerido=NivelAviso(nivel) if nivel in NivelAviso._value2member_map_ else NivelAviso.nenhum,
        modelo=resultado.modelo,
    )


def _int(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _confianca(resposta: dict[str, Any]) -> float | None:
    try:
        return max(0.0, min(1.0, float(resposta["confianca"])))
    except (KeyError, TypeError, ValueError):
        return None


class Investigador:
    def __init__(
        self,
        cliente: ClienteLLM,
        modelo: str,
        ferramentas: list,
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
        reserva: str | None = None,
    ) -> None:
        self.cliente = cliente
        self.modelo = modelo
        self.ferramentas = ferramentas
        self.agora = agora
        self.reserva = reserva

    async def investigar(
        self, caso: CasoDetalhe, regras_do_manual: list[str] | None = None, contestacao: str | None = None
    ) -> ResultadoAgente | None:
        """`contestacao`: o furo apontado pelo Crítico, para a segunda (e última) volta."""
        """Investiga e atualiza o caso no lugar. Devolve o resultado bruto (para auditoria) ou None se falhou."""
        caso.status, caso.etapa_atual = StatusCaso.investigando, "investigador"
        rodada = proxima_rodada(caso, "investigador")
        prefixo = "R" if rodada == 1 else f"R{rodada}-"  # recibos de outra rodada não se confundem
        caso.atualizado_em = self.agora()
        try:
            resultado = await rodar_agente(
                self.cliente,
                agente="investigador",
                modelo=self.modelo,
                reserva=self.reserva,
                sistema=SISTEMA,
                usuario=_descrever_caso(caso, regras_do_manual or [], contestacao),
                ferramentas=self.ferramentas,
                max_chamadas=MAX_CHAMADAS,
                prazo_s=PRAZO_S,
                agora=self.agora,
                prefixo_recibo=prefixo,
                max_tokens=6000,  # com 3000 a resposta final cortava (raciocínio + JSON) e refazia: ~25 s a mais
            )
        except ErroLLM as e:
            self._falhou(caso, f"O Investigador não respondeu: {e}")
            return None

        caso.passos.extend(resultado.passos)
        guardar_recibos(caso, resultado, "investigador", rodada, self.agora())
        try:
            resposta = resultado.json()
            dossie = montar_dossie(resposta, resultado)
        except (ErroLLM, ValidationError) as e:
            self._falhou(caso, f"Resposta do Investigador inválida: {e}")
            return resultado

        caso.dossie = dossie
        caso.confianca = _confianca(resposta)
        sem_recibo = [p for p in dossie.provas if not p.verificada]
        caso.passos.append(
            PassoAgente(
                em=self.agora(),
                agente="recibos",
                acao="conferir_provas",
                resumo=f"{len(dossie.provas) - len(sem_recibo)} de {len(dossie.provas)} provas com recibo válido"
                + (f"; sem origem: {', '.join(p.ref or '(vazio)' for p in sem_recibo)}" if sem_recibo else ""),
            )
        )
        caso.atualizado_em = self.agora()
        if resultado.estourou_limite:
            dossie.lacunas.append("O Investigador atingiu o limite de consultas antes de terminar.")
        if not dossie.provas or sem_recibo or resultado.estourou_limite:
            caso.status = StatusCaso.nao_verificado
            caso.etapa_atual = None
        else:
            caso.status, caso.etapa_atual = StatusCaso.em_revisao, "critico"
        return resultado

    def _falhou(self, caso: CasoDetalhe, motivo: str) -> None:
        caso.status, caso.etapa_atual = StatusCaso.nao_verificado, None
        caso.atualizado_em = self.agora()
        caso.passos.append(PassoAgente(em=self.agora(), agente="investigador", acao="falhou", resumo=motivo[:300]))
