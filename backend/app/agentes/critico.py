"""Crítico: revisor independente que tenta derrubar o dossiê do Investigador.

Não vê os passos nem o raciocínio do Investigador, só o caso e o dossiê. Pode fazer até 2 consultas
para checar um furo. O código depois:
- valida o veredito (desconhecido vira `pede_mais_prova`) e limita a confiança entre 0 e 1;
- grava o parecer e os passos no caso;
- NÃO muda o status: quem decide o encaminhamento é a política, chamada pelo orquestrador.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from ..dominio.modelos import CasoDetalhe, Parecer, PassoAgente, Veredito
from .llm import ClienteLLM, ErroLLM, Ferramenta, ResultadoAgente, rodar_agente

MAX_CHAMADAS = 2
PRAZO_S = 45.0

SISTEMA = """Você é o Crítico da Torre de Controle, a central que acompanha os ônibus municipais do Rio de Janeiro para a SMTR.
Um colega (o Investigador) montou um dossiê sobre um caso aberto por uma regra automática. Você é um revisor independente e adversarial: seu trabalho é tentar DERRUBAR a hipótese dele. Só confirme se ela resistir.

Procure os furos típicos destes dados:
- GPS sem traçado: 22% dos registros vêm sem shape_id e somem das passagens, sem que o ônibus tenha sumido de verdade;
- cobertura parcial de veículos: nem todo veículo da linha aparece, então um intervalo pode parecer maior do que é;
- comboio logo antes: dois ônibus juntos costumam deixar um buraco atrás deles, o que não é falha de serviço;
- fim de operação, troca de linha ou recolhimento à garagem;
- normal com poucas amostras: o intervalo "normal" pode estar baseado em poucos dados;
- prova que não sustenta a conclusão: o fato citado existe, mas não leva à hipótese;
- aviso ao passageiro exagerado para a evidência (nível "ativo" com prova fraca, texto que promete ou assusta demais).

Como trabalhar:
- Leia o caso e o dossiê. Se der para decidir só com o que está escrito, não consulte nada.
- Use as ferramentas só para checar um furo específico: no máximo 2 consultas. Cada resultado vem com um recibo (C1, C2).
- Não repita a investigação inteira nem aceite a hipótese só porque ela é plausível.

Significado da resposta:
- "veredito":
  * "confirma": a hipótese resistiu e o aviso proposto é adequado;
  * "enfraquece": a hipótese pode estar certa, mas as provas ou o aviso estão acima do que os dados sustentam;
  * "derruba": você encontrou uma explicação melhor ou a evidência não sustenta o alerta;
  * "pede_mais_prova": falta um dado específico para decidir; diga qual em "furo_encontrado".
- "confianca" (0.0 a 1.0): sua confiança de que o ALERTA é real e o aviso proposto é adequado. Confiança baixa significa que o alerta provavelmente não é real ou o aviso não se sustenta.
- "motivos": explicação curta, em português simples, do que você checou e por que chegou a esse veredito.
- "furo_encontrado": o furo principal que você achou (ou o dado que falta), ou null se não achou nenhum.

Responda no fim APENAS com um objeto JSON, sem texto em volta:
{
  "veredito": "confirma | enfraquece | derruba | pede_mais_prova",
  "confianca": 0.0,
  "motivos": "...",
  "furo_encontrado": "... ou null"
}"""


def _descrever_caso(caso: CasoDetalhe) -> str:
    """Caso + dossiê. Sem passos nem raciocínio do Investigador (revisão independente)."""
    dados = {
        "id_caso": caso.id,
        "tipo": caso.tipo.value,
        "linha": caso.linha,
        "sentido": caso.sentido,
        "ponto": caso.stop_name,
        "stop_id": caso.stop_id,
        "veiculo": caso.id_veiculo,
        "descricao": caso.descricao,
        "evidencia_da_regra": caso.evidencia_regra,
        "observado_min": caso.observado_min,
        "normal_min": caso.normal_min,
    }
    dossie = caso.dossie
    if dossie is None:
        raise ValueError("caso sem dossiê")
    resumo = {
        "hipotese": dossie.hipotese,
        "provas": [{"descricao": p.descricao, "ref": p.ref, "verificada": p.verificada} for p in dossie.provas],
        "alternativas": dossie.alternativas,
        "lacunas": dossie.lacunas,
        "texto_sugerido": dossie.texto_sugerido,
        "nivel_sugerido": dossie.nivel_sugerido.value,
    }
    return (
        "Caso aberto pela Sentinela:\n"
        + json.dumps(dados, ensure_ascii=False, indent=1)
        + "\n\nDossiê do Investigador:\n"
        + json.dumps(resumo, ensure_ascii=False, indent=1)
        + "\n\nTente derrubar a hipótese e responda com o JSON."
    )


def montar_parecer(resposta: dict[str, Any], resultado: ResultadoAgente, agora: datetime) -> Parecer:
    """Valida o JSON do modelo. Veredito inválido vira `pede_mais_prova`; confiança ausente é erro."""
    texto = str(resposta.get("veredito") or "").strip().lower()
    veredito = Veredito(texto) if texto in Veredito._value2member_map_ else Veredito.pede_mais_prova
    confianca = max(0.0, min(1.0, float(resposta["confianca"])))
    furo = resposta.get("furo_encontrado")
    furo = str(furo).strip() if furo not in (None, "", "null") else None
    return Parecer(
        veredito=veredito,
        confianca=confianca,
        motivos=str(resposta.get("motivos") or "").strip() or "sem motivos informados",
        furo_encontrado=furo,
        modelo=resultado.modelo,
        avaliado_em=agora,
    )


class Critico:
    def __init__(
        self,
        cliente: ClienteLLM,
        modelo: str,
        ferramentas: list[Ferramenta],
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
        reserva: str | None = None,
    ) -> None:
        self.cliente = cliente
        self.modelo = modelo
        self.ferramentas = ferramentas
        self.agora = agora
        self.reserva = reserva

    async def revisar(self, caso: CasoDetalhe) -> ResultadoAgente | None:
        """Revisa `caso.dossie` e preenche `caso.parecer`. Não muda o status (a política decide depois).

        Devolve o resultado bruto (para auditoria) ou None se falhou.
        """
        if caso.dossie is None:
            self._falhou(caso, "Caso sem dossiê para revisar.")
            return None
        caso.etapa_atual = "critico"
        caso.atualizado_em = self.agora()
        try:
            resultado = await rodar_agente(
                self.cliente,
                agente="critico",
                modelo=self.modelo,
                reserva=self.reserva,
                sistema=SISTEMA,
                usuario=_descrever_caso(caso),
                ferramentas=self.ferramentas,
                max_chamadas=MAX_CHAMADAS,
                prazo_s=PRAZO_S,
                agora=self.agora,
                prefixo_recibo="C",
                max_tokens=2000,
                raciocinio="low",
            )
        except ErroLLM as e:
            self._falhou(caso, f"O Crítico não respondeu: {e}")
            return None

        caso.passos.extend(resultado.passos)
        try:
            caso.parecer = montar_parecer(resultado.json(), resultado, self.agora())
        except (ErroLLM, ValidationError, KeyError, ValueError, TypeError) as e:
            self._falhou(caso, f"Resposta do Crítico inválida: {e!r}")
            return resultado
        caso.etapa_atual = None
        caso.atualizado_em = self.agora()
        return resultado

    def _falhou(self, caso: CasoDetalhe, motivo: str) -> None:
        caso.parecer = None
        caso.etapa_atual = None
        caso.atualizado_em = self.agora()
        caso.passos.append(PassoAgente(em=self.agora(), agente="critico", acao="falhou", resumo=motivo[:300]))
