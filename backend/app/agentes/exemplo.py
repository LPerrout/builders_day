"""Casos de EXEMPLO, como se a Sentinela e os agentes já tivessem trabalhado.

Servem só para destravar a Central antes dos agentes reais existirem.
Ids "EX-*", `detector="exemplo"` e a faixa "Dados de exemplo" na tela deixam isso claro.
Com `MOCK=false` nada disto é carregado.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ..dominio.modelos import (
    CasoDetalhe,
    Dossie,
    NivelAviso,
    Parecer,
    PassoAgente,
    Prioridade,
    Prova,
    StatusCaso,
    TipoEvento,
    Veredito,
)
from ..servicos.repositorio import Repositorio


def semear(repo: Repositorio, agora: datetime) -> None:
    t = lambda s: agora - timedelta(seconds=s)  # noqa: E731

    repo.salvar_caso(
        CasoDetalhe(
            id="EX-0001",
            chave="buraco:483:General Osório:3043O00024C0",
            tipo=TipoEvento.buraco,
            prioridade=Prioridade.alta,
            status=StatusCaso.aguardando_operador,
            linha="483",
            sentido="General Osório",
            stop_id="3043O00024C0",
            stop_name="Estação Penha – Norte",
            titulo="Intervalo de 26 min na 483",
            detectado_em=t(40),
            atualizado_em=t(8),
            confianca=0.67,
            risco=0.71,
            descricao="Nenhum ônibus da 483 passou no Estação Penha – Norte, sentido General Osório, há 26 min.",
            evidencia_regra="Última passagem EX-483-V7 às 16:21Z; planejado 8 min; normal do trecho 9 min",
            confianca_regra=0.70,
            detector="exemplo",
            planejado_min=8,
            normal_min=9.1,
            observado_min=26,
            motivo_humano="Só 2 de 3 revisões confirmaram; para publicar sozinho precisa de 3 de 3.",
            dossie=Dossie(
                hipotese="Retenção na Av. Brasil (km 14) com comboio formado logo atrás.",
                provas=[
                    Prova(
                        descricao="EX-483-V7 parado há 12 min na Av. Brasil, km 14",
                        ref="gps:EX-483-V7:16:35Z",
                        verificada=True,
                    ),
                    Prova(
                        descricao="EX-483-V8 com posição variando 3–8 m/min no mesmo trecho",
                        ref="gps:EX-483-V8:16:36Z",
                        verificada=True,
                    ),
                    Prova(
                        descricao="Normal deste trecho no sábado às 13h30: cerca de 9 min (até 14 min nos piores dias)",
                        ref="hist:483:km14:1330",
                        verificada=True,
                    ),
                ],
                alternativas=["GPS travado em um ônibus. Descartada: dois ônibus diferentes mostram a mesma lentidão."],
                passageiros_afetados_estimados=None,
                pontos_afetados=11,
                texto_sugerido="Linha 483 sentido General Osório com intervalo maior que o normal. Próximo ônibus em cerca de 7 min.",
                nivel_sugerido=NivelAviso.generico,
                modelo="exemplo",
            ),
            parecer=Parecer(
                veredito=Veredito.confirma,
                confianca=0.67, votos_a_favor=2, votos_total=3, confianca_declarada=0.82,
                motivos="Não é GPS travado: dois veículos independentes andam devagar no mesmo trecho.",
                modelo="exemplo",
                avaliado_em=t(10),
            ),
            passos=[
                PassoAgente(
                    em=t(40),
                    agente="sentinela",
                    acao="regra_intervalo",
                    resumo="Nenhum ônibus no ponto há 26 min; o planejado é a cada 8 min",
                ),
                PassoAgente(
                    em=t(38),
                    agente="investigador",
                    acao="veiculos_da_linha",
                    resumo="Consultou os 7 ônibus da linha",
                    ms=180,
                ),
                PassoAgente(
                    em=t(36),
                    agente="investigador",
                    acao="trajetoria_veiculo",
                    resumo="Viu o EX-483-V7 parado há 12 min na Av. Brasil",
                    ms=210,
                ),
                PassoAgente(
                    em=t(34),
                    agente="investigador",
                    acao="normal_historico",
                    resumo="Comparou com o normal deste trecho no sábado: cerca de 9 min",
                    ms=95,
                ),
                PassoAgente(
                    em=t(30),
                    agente="recibos",
                    acao="validar_provas",
                    resumo="As 3 provas vêm de dados reais consultados",
                ),
                PassoAgente(
                    em=t(18),
                    agente="critico",
                    acao="trajetoria_veiculo",
                    resumo="Conferiu outro ônibus no mesmo trecho: anda devagar, não é GPS travado",
                    ms=160,
                ),
                PassoAgente(
                    em=t(10), agente="critico", acao="parecer", resumo="Confirmou o problema: 2 de 3 revisões (confiança média)"
                ),
                PassoAgente(
                    em=t(8),
                    agente="politica",
                    acao="decidir_destino",
                    resumo="Enviado ao operador: aviso público sem confirmação unânime (2 de 3)",
                ),
            ],
        )
    )

    repo.salvar_caso(
        CasoDetalhe(
            id="EX-0002",
            chave="comboio:629:Saens Peña:3076O00126C0",
            tipo=TipoEvento.comboio,
            prioridade=Prioridade.media,
            status=StatusCaso.em_revisao,
            etapa_atual="critico",
            linha="629",
            sentido="Saens Peña",
            stop_id="3076O00126C0",
            stop_name="José Sombra",
            titulo="Dois ônibus da 629 a 50 s",
            detectado_em=t(20),
            atualizado_em=t(5),
            descricao="EX-629-V2 e EX-629-V3 passaram com 50 s de diferença.",
            evidencia_regra="Passagens às 16:44:10Z e 16:45:00Z",
            confianca_regra=0.81,
            detector="exemplo",
            planejado_min=6,
            normal_min=5.4,
            observado_min=0.8,
            passos=[
                PassoAgente(
                    em=t(20),
                    agente="sentinela",
                    acao="regra_intervalo",
                    resumo="Dois ônibus da 629 passaram com 50 s de diferença",
                ),
                PassoAgente(
                    em=t(15),
                    agente="investigador",
                    acao="intervalos_no_ponto",
                    resumo="Consultou as 6 passagens da última hora",
                ),
            ],
        )
    )

    repo.salvar_caso(
        CasoDetalhe(
            id="EX-0003",
            chave="desvio:557:Copacabana:",
            tipo=TipoEvento.desvio,
            prioridade=Prioridade.normal,
            status=StatusCaso.arquivado,
            linha="557",
            sentido="Copacabana",
            titulo="Desvio descartado na 557",
            detectado_em=t(300),
            atualizado_em=t(240),
            confianca=1.0,
            descricao="Um veículo a 320 m do traçado por 3 min.",
            evidencia_regra="12 registros de EX-557-V1 fora do traçado",
            confianca_regra=0.55,
            detector="exemplo",
            parecer=Parecer(
                veredito=Veredito.derruba,
                confianca=1.0, votos_a_favor=3, votos_total=3, confianca_declarada=0.91,
                motivos="Ruído de GPS: posições saltam 300 m e voltam em 20 s. Um veículo só.",
                modelo="exemplo",
                avaliado_em=t(250),
            ),
            passos=[
                PassoAgente(
                    em=t(300),
                    agente="sentinela",
                    acao="regra_distancia",
                    resumo="Um ônibus a 320 m do trajeto por 3 min",
                ),
                PassoAgente(
                    em=t(250),
                    agente="critico",
                    acao="parecer",
                    resumo="Concluiu que é falso alarme (ruído de GPS), 3 de 3 revisões (confiança alta)",
                ),
                PassoAgente(
                    em=t(240),
                    agente="politica",
                    acao="decidir_destino",
                    resumo="Arquivado automaticamente: falso alarme com alta confiança",
                ),
            ],
        )
    )
