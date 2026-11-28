"""Crítico: revisor independente que tenta derrubar o dossiê do Investigador.

Não vê os passos nem o raciocínio do Investigador, só o caso e o dossiê. Pode fazer até 2 consultas
para checar um furo.

Voto de 3: o mesmo modelo, mesmo com temperatura 0, às vezes dá vereditos diferentes para o mesmo
dossiê. Por isso o Crítico faz `votos` revisões independentes em paralelo e fica com a maioria.
Sem maioria (cada revisão disse uma coisa), o resultado é "enfraquece": as revisões discordaram,
então o caso vai ao operador. Custa `votos` vezes uma revisão, mas o tempo é o de uma (paralelo).

O código depois:
- valida o veredito (desconhecido vira `pede_mais_prova`) e limita a confiança entre 0 e 1;
- grava o parecer e os passos no caso;
- NÃO muda o status: quem decide o encaminhamento é a política (`politica.encaminhar`), chamada depois do Crítico.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from statistics import median
from typing import Any

from pydantic import ValidationError

from ..dominio.modelos import CasoDetalhe, Parecer, PassoAgente, Veredito
from .llm import ClienteLLM, ErroLLM, Ferramenta, ResultadoAgente, guardar_recibos, proxima_rodada, rodar_agente

MAX_CHAMADAS = 2
PRAZO_S = 45.0
VOTOS = 3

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

Como escolher o veredito (siga nesta ordem, para o mesmo caso dar sempre o mesmo resultado):
1. Alguma prova citada é contradita por um dado (do caso, do dossiê ou da sua consulta)? → "derruba".
2. Existe uma alternativa da lista de furos que explica os fatos tão bem quanto a hipótese e que o dossiê não descartou com dado? → "enfraquece" (se o dossiê nem considerou) ou "pede_mais_prova" (se um único dado decidiria; diga qual).
3. O nível ou o texto do aviso vai além do que as provas sustentam? → "enfraquece".
4. Senão → "confirma".
Lacuna que o próprio Investigador declarou e que não muda a conclusão não é motivo para enfraquecer.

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


def _descrever_caso(caso: CasoDetalhe, regras_do_manual: list[str] | None = None) -> str:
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
        confianca_declarada=confianca,
        motivos=str(resposta.get("motivos") or "").strip() or "sem motivos informados",
        furo_encontrado=furo,
        modelo=resultado.modelo,
        avaliado_em=agora,
    )


CONFIANCA_SEM_MEDIDA = 0.5  # uma revisão só: nada a medir, abaixo de qualquer limite da política


def apurar(pareceres: list[Parecer], total: int | None = None) -> Parecer:
    """Maioria simples. Sem maioria: "enfraquece" (as revisões discordaram).

    A confiança é MEDIDA, não declarada: votos do veredito vencedor / revisões pedidas (`total`;
    revisão que falhou conta contra). O número que cada modelo escreveu fica em `confianca_declarada`.
    """
    n = len(pareceres)
    total = max(total or n, n)
    declarada = round(median(p.confianca_declarada or p.confianca for p in pareceres), 2)
    if total == 1:
        return pareceres[0].model_copy(
            update={
                "confianca": CONFIANCA_SEM_MEDIDA,
                "votos_a_favor": 1,
                "votos_total": 1,
                "confianca_declarada": declarada,
            }
        )
    contagem = Counter(p.veredito for p in pareceres)
    veredito, votos = contagem.most_common(1)[0]
    resumo = ", ".join(p.veredito.value for p in pareceres)
    if votos * 2 <= n:
        return Parecer(
            veredito=Veredito.enfraquece,
            confianca=round(votos / total, 2),
            votos_a_favor=votos,
            votos_total=total,
            confianca_declarada=declarada,
            motivos=f"As {n} revisões independentes discordaram ({resumo}). " + pareceres[0].motivos,
            furo_encontrado=next((p.furo_encontrado for p in pareceres if p.furo_encontrado), None),
            modelo=pareceres[0].modelo,
            avaliado_em=pareceres[-1].avaliado_em,
        )
    lado = sorted((p for p in pareceres if p.veredito is veredito), key=lambda p: p.confianca)
    base = lado[len(lado) // 2]
    return base.model_copy(
        update={
            "confianca": round(votos / total, 2),
            "votos_a_favor": votos,
            "votos_total": total,
            "confianca_declarada": round(median(p.confianca_declarada or p.confianca for p in lado), 2),
            "motivos": f"{base.motivos} ({votos} de {total} revisões: {resumo})",
            "furo_encontrado": base.furo_encontrado
            or next((p.furo_encontrado for p in lado if p.furo_encontrado), None),
        }
    )


class Critico:
    def __init__(
        self,
        cliente: ClienteLLM,
        modelo: str,
        ferramentas: list[Ferramenta],
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
        reserva: str | None = None,
        votos: int = VOTOS,
    ) -> None:
        self.cliente = cliente
        self.modelo = modelo
        self.ferramentas = ferramentas
        self.agora = agora
        self.reserva = reserva
        self.votos = max(1, votos)

    async def _uma_revisao(
        self, caso: CasoDetalhe, regras_do_manual: list[str] | None, prefixo: str
    ) -> tuple[Parecer | None, ResultadoAgente | None, str | None]:
        """Uma revisão independente. Não mexe no caso. Devolve (parecer, resultado bruto, erro)."""
        try:
            resultado = await rodar_agente(
                self.cliente,
                agente="critico",
                modelo=self.modelo,
                reserva=self.reserva,
                sistema=SISTEMA,
                usuario=_descrever_caso(caso, regras_do_manual),
                ferramentas=self.ferramentas,
                max_chamadas=MAX_CHAMADAS,
                prazo_s=PRAZO_S,
                agora=self.agora,
                prefixo_recibo=prefixo,
                max_tokens=2000,
                raciocinio="low",
                temperatura=0.0,
            )
        except ErroLLM as e:
            return None, None, f"não respondeu: {e}"
        try:
            return montar_parecer(resultado.json(), resultado, self.agora()), resultado, None
        except (ErroLLM, ValidationError, KeyError, ValueError, TypeError) as e:
            return None, resultado, f"resposta inválida: {e!r}"

    async def revisar(self, caso: CasoDetalhe, regras_do_manual: list[str] | None = None) -> ResultadoAgente | None:
        """Revisa `caso.dossie` com `votos` revisões em paralelo e preenche `caso.parecer` com a maioria.
        Não muda o status (a política decide depois).

        Devolve o resultado bruto somado (custo, tokens, passos, recibos) ou None se nada respondeu.
        """
        if caso.dossie is None:
            self._falhou(caso, "Caso sem dossiê para revisar.")
            return None
        caso.etapa_atual = "critico"
        caso.atualizado_em = self.agora()

        rodada = proxima_rodada(caso, "critico")
        raiz = "C" if rodada == 1 else f"C{rodada}-"
        prefixos = [raiz] if self.votos == 1 else [f"{raiz}{i}." for i in range(1, self.votos + 1)]
        rodadas = await asyncio.gather(*(self._uma_revisao(caso, regras_do_manual, pf) for pf in prefixos))

        total: ResultadoAgente | None = None
        pareceres: list[Parecer] = []
        erros: list[str] = []
        for i, (parecer, resultado, erro) in enumerate(rodadas, start=1):
            if resultado is not None:
                if self.votos > 1:
                    for passo in resultado.passos:
                        passo.resumo = f"[revisão {i}] {passo.resumo}"
                caso.passos.extend(resultado.passos)
                guardar_recibos(caso, resultado, "critico", rodada, self.agora())
                if total is None:
                    total = ResultadoAgente(texto="", modelo=resultado.modelo)
                total.passos.extend(resultado.passos)
                total.recibos.update(resultado.recibos)
                total.chamadas_ferramenta += resultado.chamadas_ferramenta
                total.tokens += resultado.tokens
                total.custo_usd += resultado.custo_usd
                total.ms = max(total.ms, resultado.ms)  # em paralelo: o tempo é o da mais lenta
            if parecer is not None:
                pareceres.append(parecer)
            elif erro:
                erros.append(f"revisão {i}: {erro}")

        if not pareceres:
            self._falhou(caso, "O Crítico falhou em todas as revisões. " + " | ".join(erros))
            return total

        caso.parecer = apurar(pareceres, total=self.votos)
        caso.confianca = caso.parecer.confianca  # o operador vê a confiança medida, não a autodeclarada
        caso.votos_a_favor, caso.votos_total = caso.parecer.votos_a_favor, caso.parecer.votos_total
        if self.votos > 1:
            caso.passos.append(
                PassoAgente(
                    em=self.agora(),
                    agente="critico",
                    acao="votacao",
                    resumo=(
                        f"{len(pareceres)} de {self.votos} revisões válidas: "
                        + ", ".join(f"{p.veredito.value} {p.confianca:.2f}" for p in pareceres)
                        + f" → {caso.parecer.veredito.value} {caso.parecer.confianca:.2f}"
                        + (f" ({len(erros)} falharam)" if erros else "")
                    ),
                )
            )
        if total is not None:
            total.texto = caso.parecer.model_dump_json()
        caso.etapa_atual = None
        caso.atualizado_em = self.agora()
        return total

    def _falhou(self, caso: CasoDetalhe, motivo: str) -> None:
        caso.parecer = None
        caso.etapa_atual = None
        caso.atualizado_em = self.agora()
        caso.passos.append(PassoAgente(em=self.agora(), agente="critico", acao="falhou", resumo=motivo[:300]))
