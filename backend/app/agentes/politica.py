"""Política de risco: decide se um caso segue sozinho ou vai para o operador.

É código, não IA, de propósito: a regra de quando chamar o humano precisa ser
previsível e auditável. Os limites ficam aqui, num lugar só.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil

from ..dominio.modelos import NivelAviso, Parecer, StatusCaso, Veredito

CONFIANCA_PARA_SEGUIR_SOZINHO = 0.85
CONFIANCA_PARA_DESCARTAR = 0.80
MAX_PONTOS_AVISO_AUTOMATICO = 5


@dataclass(frozen=True)
class Encaminhamento:
    status: StatusCaso
    motivo: str  # aparece na tela como "Por que este caso precisa de você" ou no histórico


def _risco_alto(nivel_sugerido: NivelAviso, pontos_afetados: int | None) -> bool:
    """Aviso direto aos passageiros ou aviso genérico em muitos pontos."""
    if nivel_sugerido is NivelAviso.ativo:
        return True
    return nivel_sugerido is NivelAviso.generico and (pontos_afetados or 0) > MAX_PONTOS_AVISO_AUTOMATICO


def encaminhar(
    parecer: Parecer | None,
    nivel_sugerido: NivelAviso,
    pontos_afetados: int | None,
    provas_verificadas: bool,
) -> Encaminhamento:
    if not provas_verificadas:
        return Encaminhamento(StatusCaso.nao_verificado, "Alguma prova do dossiê não tem origem verificada.")
    if parecer is None:
        return Encaminhamento(StatusCaso.aguardando_operador, "A revisão independente não terminou a tempo.")

    c = parecer.confianca
    pct = f"{round(c * 100)}%"
    a, t = parecer.votos_a_favor, parecer.votos_total
    medida = t is not None and t > 1 and a is not None
    # Com votação, a confiança é discreta: fala em "2 de 3 revisões", não em porcentagem.
    com = f"por {a} de {t} revisões" if medida else f"com {pct} de confiança"

    if parecer.veredito is Veredito.derruba:
        if c >= CONFIANCA_PARA_DESCARTAR:
            return Encaminhamento(StatusCaso.arquivado, f"A revisão derrubou o alerta {com}.")
        return Encaminhamento(StatusCaso.aguardando_operador, f"A revisão duvidou do alerta, mas só {com}.")

    if parecer.veredito is Veredito.enfraquece and not _risco_alto(nivel_sugerido, pontos_afetados):
        # Carga do operador (meta EEMUA 191: até 6 casos/h): contestação de baixo impacto fica só registrada.
        return Encaminhamento(
            StatusCaso.arquivado,
            "Registrado sem operador: a revisão achou a evidência fraca, e o aviso seria de baixo impacto.",
        )

    if parecer.veredito in (Veredito.enfraquece, Veredito.pede_mais_prova):
        return Encaminhamento(StatusCaso.contestado, "A revisão independente não concordou com a investigação.")

    # veredito confirma
    if nivel_sugerido is NivelAviso.ativo:
        return Encaminhamento(StatusCaso.aguardando_operador, "O aviso iria direto aos passageiros afetados.")
    if c < CONFIANCA_PARA_SEGUIR_SOZINHO:
        if medida:
            minimo = ceil(CONFIANCA_PARA_SEGUIR_SOZINHO * t)
            texto = f"Só {a} de {t} revisões confirmaram; para publicar sozinho precisa de {minimo} de {t}."
        elif t == 1:
            texto = "Só uma revisão respondeu: sem como medir a confiança, o operador decide."
        else:
            texto = (
                f"A confiança ({pct}) ficou abaixo de {round(CONFIANCA_PARA_SEGUIR_SOZINHO * 100)}%, "
                "o mínimo para publicar sozinho."
            )
        return Encaminhamento(StatusCaso.aguardando_operador, texto)
    if nivel_sugerido is NivelAviso.generico and (pontos_afetados or 0) > MAX_PONTOS_AVISO_AUTOMATICO:
        return Encaminhamento(StatusCaso.aguardando_operador, f"O aviso afeta {pontos_afetados} pontos.")
    if nivel_sugerido is NivelAviso.nenhum:
        return Encaminhamento(StatusCaso.arquivado, f"Confirmado {com}, mas não muda a espera do passageiro.")
    return Encaminhamento(StatusCaso.publicado, f"Confirmado {com} e de baixo impacto: publicado automaticamente.")
