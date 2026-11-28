"""Persistência em PostgreSQL (liga só com `DATABASE_URL`).

Como funciona:
- O `Repositorio` em memória continua sendo quem responde à API e aos agentes (a fila fica rápida).
- Uma thread grava no Postgres o que mudou: a cada `avisar()` (caso gravado, decisão, aviso, regra) e,
  por garantia, a cada `intervalo_s` segundos — os agentes também mexem no caso entre uma gravação e outra.
- Histórico só de inserção: mudança de status, passos dos agentes, decisões, avisos e uma foto das métricas
  por minuto. Nada é apagado.
- No início, `carregar()` devolve ao repositório tudo o que já estava no banco; casos que estavam no meio
  da análise quando o processo caiu são arquivados com o motivo registrado.
- Banco fora do ar não derruba a operação: o erro vai para o log e a próxima rodada tenta de novo.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..dominio.modelos import Aviso, CasoDetalhe, DecisaoHumana, NivelAviso, PassoAgente, RegraManual, StatusCaso
from ..nucleo.disponibilidade import SQL_DISPONIVEL, minuto_de
from .repositorio import STATUS_ABERTOS, Repositorio

log = logging.getLogger("onda.banco")

SCHEMA = (Path(__file__).with_name("schema.sql")).read_text(encoding="utf-8")
EM_ANALISE = {StatusCaso.novo, StatusCaso.investigando, StatusCaso.em_revisao}
ENCERRADOS = {StatusCaso.publicado, StatusCaso.arquivado, StatusCaso.rejeitado}
MOTIVO_REINICIO = "A análise foi interrompida porque o sistema reiniciou. Caso arquivado com o que já tinha."


def _hash(texto: str) -> str:
    return hashlib.blake2b(texto.encode(), digest_size=16).hexdigest()


def _custo_e_tokens(caso: CasoDetalhe) -> tuple[float, int]:
    custo = sum(p.custo_usd or 0.0 for p in caso.passos)
    tokens = sum(p.tokens or 0 for p in caso.passos)
    return custo, tokens


def recomendacao_ia(caso: CasoDetalhe) -> str | None:
    if caso.parecer is None:
        return None
    return "avisar" if caso.dossie and caso.dossie.nivel_sugerido is not NivelAviso.nenhum else "nao_avisar"


class Banco:
    def __init__(
        self,
        url: str,
        repositorio: Repositorio,
        extras: Callable[[], dict[str, Any]] | None = None,
        intervalo_s: float = 5.0,
        metricas_s: float = 60.0,
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.url = url
        self.repo = repositorio
        self.extras = extras or (lambda: {})
        self.intervalo_s = intervalo_s
        self.metricas_s = metricas_s
        self.agora = agora
        self._sinal = threading.Event()
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None
        self._conn: Any = None
        self._conn_gps: Any = None
        self.benchmark: Any = None  # servicos.benchmark.Benchmark, se ligado
        self._hash_prev: dict[str, str] = {}
        self.gps_gravados = 0
        # o que já está no banco (para gravar só a diferença)
        self._hash_caso: dict[str, str] = {}
        self._estado_caso: dict[str, tuple[str, str]] = {}
        self._passos: dict[str, int] = {}
        self._decididos: set[str] = set()
        self._avisos = 0
        self._expirados: set[tuple[str, datetime]] = set()
        self._hash_regra: dict[str, str] = {}
        self._ultima_foto: datetime | None = None
        self.ok = False
        self.ultimo_erro: str | None = None
        self.gravacoes = 0

    # ------------------------------------------------------------------ conexão

    def _conectar(self) -> Any:
        import psycopg

        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(self.url, autocommit=False, connect_timeout=10)
        return self._conn

    def preparar(self) -> None:
        """Cria as tabelas e visões (idempotente)."""
        conn = self._conectar()
        with conn.transaction():
            conn.execute(SCHEMA)
        self.ok = True

    # ------------------------------------------------------------------ leitura no início

    def carregar(self) -> int:
        """Devolve ao repositório casos, avisos e regras já gravados. Retorna quantos casos voltaram."""
        conn = self._conectar()
        agora = self.agora()
        with conn.transaction():
            casos = [
                CasoDetalhe.model_validate(d) for (d,) in conn.execute("SELECT dados FROM casos ORDER BY detectado_em")
            ]
            avisos = [
                Aviso(
                    id_caso=r[0],
                    linha=r[1],
                    stop_ids=list(r[2] or []),
                    texto=r[3],
                    nivel=NivelAviso(r[4]),
                    publicado_em=r[5],
                    aprovado_por=r[6],
                    expirado_em=r[7],
                    motivo_expiracao=r[8],
                )
                for r in conn.execute(
                    "SELECT caso_id, linha, stop_ids, texto, nivel, publicado_em, aprovado_por, expirado_em,"
                    " motivo_expiracao FROM avisos ORDER BY id"
                )
            ]
            regras = [
                RegraManual(id=r[0], regra=r[1], origem_decisoes=list(r[2] or []), ativa=r[3], criada_em=r[4])
                for r in conn.execute(
                    "SELECT id, regra, origem_decisoes, ativa, criada_em FROM regras_manual ORDER BY criada_em"
                )
            ]
        for c in casos:
            self._lembrar(c)
            if c.status in EM_ANALISE:
                # o processo que analisava este caso não existe mais: arquiva com registro (vai para o banco na próxima rodada)
                c.status, c.etapa_atual, c.atualizado_em = StatusCaso.arquivado, None, agora
                c.passos.append(PassoAgente(em=agora, agente="sistema", acao="reinicio", resumo=MOTIVO_REINICIO))
            self.repo.salvar_caso(c)
        for a in avisos:
            self.repo.publicar_aviso(a)
        for r in regras:
            self.repo.salvar_regra(r)
            self._hash_regra[r.id] = _hash(r.model_dump_json())
        self._avisos = len(avisos)
        self._expirados = {(a.id_caso, a.publicado_em) for a in avisos if a.expirado_em is not None}
        log.info("banco: %d casos, %d avisos e %d regras recuperados", len(casos), len(avisos), len(regras))
        return len(casos)

    # ------------------------------------------------------------------ GPS gravado

    def gravar_gps(self, lote: list[tuple]) -> int:
        """Grava um lote de posições (chamado pela thread da frota, com conexão própria e COPY)."""
        import psycopg

        if self._conn_gps is None or self._conn_gps.closed:
            self._conn_gps = psycopg.connect(self.url, autocommit=True, connect_timeout=10)
        with (
            self._conn_gps.cursor() as cur,
            cur.copy(
                "COPY gps_gravado (fonte, id_veiculo, linha, shape_id, lat, lon, velocidade, datetime_veiculo,"
                " recebido_em, minuto_recebido) FROM STDIN"
            ) as copy,
        ):
            for fonte, vid, linha, shape, lat, lon, vel, quando, recebido in lote:
                copy.write_row((fonte or "?", vid, linha, shape, lat, lon, vel, quando, recebido, minuto_de(recebido)))
        self.gps_gravados += len(lote)
        return len(lote)

    def registros_disponiveis(
        self, t: datetime, linha: str | None = None, janela_min: int = 10
    ) -> list[dict[str, Any]]:
        """Última posição de cada veículo disponível no instante t (regra de "não ver o futuro")."""
        conn = self._conectar()
        filtro_linha = "AND linha = %(linha)s" if linha else ""
        with conn.transaction():
            linhas = conn.execute(
                f"""SELECT DISTINCT ON (id_veiculo) id_veiculo, linha, shape_id, lat, lon, velocidade, datetime_veiculo, fonte
                    FROM gps_gravado
                    WHERE {SQL_DISPONIVEL} AND datetime_veiculo >= %(t)s::timestamptz - make_interval(mins => %(janela)s)
                    {filtro_linha}
                    ORDER BY id_veiculo, datetime_veiculo DESC""",
                {"t": t, "linha": linha, "janela": janela_min},
            ).fetchall()
        campos = ("id_veiculo", "linha", "shape_id", "lat", "lon", "velocidade", "datetime", "fonte")
        return [dict(zip(campos, r, strict=True)) for r in linhas]

    def carregar_benchmark(self) -> list[Any]:
        from .benchmark import PrevisaoCongelada

        conn = self._conectar()
        campos = "id, lote, congelado_em, linha, stop_id, stop_name, id_veiculo, destino, p10, p50, p90, chegada_real, status, resolvido_em"
        with conn.transaction():
            linhas = conn.execute(f"SELECT {campos} FROM previsoes_congeladas ORDER BY congelado_em").fetchall()
        itens = [PrevisaoCongelada(**dict(zip(campos.split(", "), r, strict=True))) for r in linhas]
        for i in itens:
            self._hash_prev[i.id] = _hash(str(i.como_dict()))
        return itens

    def historico_metricas(self, desde: datetime) -> list[dict[str, Any]]:
        conn = self._conectar()
        with conn.transaction():
            linhas = conn.execute(
                "SELECT em, dados FROM metricas_snapshot WHERE em >= %s ORDER BY em", (desde,)
            ).fetchall()
        return [{"em": em, **dados} for em, dados in linhas]

    def _lembrar(self, c: CasoDetalhe) -> None:
        self._hash_caso[c.id] = _hash(c.model_dump_json())
        self._estado_caso[c.id] = (c.status.value, c.prioridade.value)
        self._passos[c.id] = len(c.passos)
        if c.decisao is not None:
            self._decididos.add(c.id)

    # ------------------------------------------------------------------ gravação

    def avisar(self) -> None:
        self._sinal.set()

    def sincronizar(self) -> int:
        """Uma rodada: grava o que mudou desde a última. Devolve quantos casos foram gravados."""
        from psycopg.types.json import Jsonb

        conn = self._conectar()
        gravados = 0
        with conn.transaction():
            for c in self.repo.todos_os_casos():
                try:
                    texto = c.model_dump_json()
                except Exception:  # noqa: BLE001 - um agente mexia no caso agora; pega na próxima rodada
                    continue
                h = _hash(texto)
                if self._hash_caso.get(c.id) == h:
                    continue
                self._gravar_caso(conn, c, Jsonb, texto)
                self._hash_caso[c.id] = h
                gravados += 1

            avisos = self.repo.todos_os_avisos()
            for a in avisos[self._avisos :]:
                conn.execute(
                    """INSERT INTO avisos (caso_id, linha, stop_ids, texto, nivel, publicado_em, aprovado_por, automatico)
                       SELECT %s, %s, %s, %s, %s, %s, %s, %s WHERE EXISTS (SELECT 1 FROM casos WHERE id = %s)
                       ON CONFLICT (caso_id, publicado_em) DO NOTHING""",
                    (
                        a.id_caso,
                        a.linha,
                        a.stop_ids,
                        a.texto,
                        a.nivel.value,
                        a.publicado_em,
                        a.aprovado_por,
                        a.aprovado_por.startswith("publicação automática"),
                        a.id_caso,
                    ),
                )
            self._avisos = len(avisos)
            for a in avisos:
                chave = (a.id_caso, a.publicado_em)
                if a.expirado_em is not None and chave not in self._expirados:
                    conn.execute(
                        "UPDATE avisos SET expirado_em = %s, motivo_expiracao = %s WHERE caso_id = %s AND publicado_em = %s",
                        (a.expirado_em, a.motivo_expiracao, a.id_caso, a.publicado_em),
                    )
                    self._expirados.add(chave)

            for r in self.repo.manual():
                h = _hash(r.model_dump_json())
                if self._hash_regra.get(r.id) == h:
                    continue
                conn.execute(
                    """INSERT INTO regras_manual (id, regra, origem_decisoes, ativa, criada_em) VALUES (%s, %s, %s, %s, %s)
                       ON CONFLICT (id) DO UPDATE SET regra = EXCLUDED.regra, origem_decisoes = EXCLUDED.origem_decisoes,
                       ativa = EXCLUDED.ativa""",
                    (r.id, r.regra, r.origem_decisoes, r.ativa, r.criada_em),
                )
                self._hash_regra[r.id] = h

            if self.benchmark is not None:
                for item in self.benchmark.todos():
                    d = item.como_dict()
                    h = _hash(str(d))
                    if self._hash_prev.get(item.id) == h:
                        continue
                    conn.execute(
                        """INSERT INTO previsoes_congeladas (id, lote, congelado_em, linha, stop_id, stop_name, id_veiculo,
                               destino, p10, p50, p90, horizonte_min, chegada_real, erro_s, status, resolvido_em)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (id) DO UPDATE SET chegada_real = EXCLUDED.chegada_real, erro_s = EXCLUDED.erro_s,
                               status = EXCLUDED.status, resolvido_em = EXCLUDED.resolvido_em""",
                        (
                            item.id,
                            item.lote,
                            item.congelado_em,
                            item.linha,
                            item.stop_id,
                            item.stop_name,
                            item.id_veiculo,
                            item.destino,
                            item.p10,
                            item.p50,
                            item.p90,
                            d["horizonte_min"],
                            item.chegada_real,
                            d["erro_s"],
                            item.status,
                            item.resolvido_em,
                        ),
                    )
                    self._hash_prev[item.id] = h

            agora = self.agora()
            if self._ultima_foto is None or (agora - self._ultima_foto).total_seconds() >= self.metricas_s:
                self._foto(conn, Jsonb, agora)
                self._ultima_foto = agora
        self.gravacoes += 1
        return gravados

    def _gravar_caso(self, conn: Any, c: CasoDetalhe, Jsonb: Any, texto: str) -> None:  # noqa: N803
        import json

        custo, tokens = _custo_e_tokens(c)
        d, p = c.dossie, c.parecer
        encerrado = c.atualizado_em if c.status in ENCERRADOS else None
        conn.execute(
            """INSERT INTO casos (id, chave, tipo, linha, sentido, stop_id, stop_name, id_veiculo, titulo, prioridade, status,
                   etapa_atual, detector, confianca_regra, planejado_min, normal_min, observado_min, confianca_ia, risco,
                   motivo_humano, hipotese, nivel_sugerido, texto_sugerido, modelo_investigador, veredito_critico,
                   confianca_critico, modelo_critico, custo_ia_usd, tokens_ia, detectado_em, atualizado_em, encerrado_em, dados)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (id) DO UPDATE SET
                   prioridade = EXCLUDED.prioridade, status = EXCLUDED.status, etapa_atual = EXCLUDED.etapa_atual,
                   titulo = EXCLUDED.titulo, observado_min = EXCLUDED.observado_min, confianca_ia = EXCLUDED.confianca_ia,
                   risco = EXCLUDED.risco, motivo_humano = EXCLUDED.motivo_humano, hipotese = EXCLUDED.hipotese,
                   nivel_sugerido = EXCLUDED.nivel_sugerido, texto_sugerido = EXCLUDED.texto_sugerido,
                   modelo_investigador = EXCLUDED.modelo_investigador, veredito_critico = EXCLUDED.veredito_critico,
                   confianca_critico = EXCLUDED.confianca_critico, modelo_critico = EXCLUDED.modelo_critico,
                   custo_ia_usd = EXCLUDED.custo_ia_usd, tokens_ia = EXCLUDED.tokens_ia,
                   atualizado_em = EXCLUDED.atualizado_em,
                   encerrado_em = COALESCE(casos.encerrado_em, EXCLUDED.encerrado_em), dados = EXCLUDED.dados""",
            (
                c.id,
                c.chave,
                c.tipo.value,
                c.linha,
                c.sentido,
                c.stop_id,
                c.stop_name,
                c.id_veiculo,
                c.titulo,
                c.prioridade.value,
                c.status.value,
                c.etapa_atual,
                c.detector,
                c.confianca_regra,
                c.planejado_min,
                c.normal_min,
                c.observado_min,
                c.confianca,
                c.risco,
                c.motivo_humano,
                d.hipotese if d else None,
                d.nivel_sugerido.value if d else None,
                d.texto_sugerido if d else None,
                d.modelo if d else None,
                p.veredito.value if p else None,
                p.confianca if p else None,
                p.modelo if p else None,
                round(custo, 6),
                tokens,
                c.detectado_em,
                c.atualizado_em,
                encerrado,
                Jsonb(json.loads(texto)),
            ),
        )

        estado = (c.status.value, c.prioridade.value)
        if self._estado_caso.get(c.id) != estado:
            conn.execute(
                "INSERT INTO casos_status_historico (caso_id, em, status, prioridade, etapa) VALUES (%s, %s, %s, %s, %s)",
                (c.id, c.atualizado_em, c.status.value, c.prioridade.value, c.etapa_atual),
            )
            self._estado_caso[c.id] = estado

        passos = list(c.passos)
        inicio = self._passos.get(c.id, 0)
        if len(passos) > inicio:
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO passos_agente (caso_id, seq, em, agente, acao, resumo, ms, tokens, custo_usd)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (caso_id, seq) DO NOTHING""",
                    [
                        (c.id, i, x.em, x.agente, x.acao, x.resumo, x.ms, x.tokens, x.custo_usd)
                        for i, x in enumerate(passos[inicio:], start=inicio)
                    ],
                )
            self._passos[c.id] = len(passos)

        if c.decisao is not None and c.id not in self._decididos:
            dec = c.decisao
            conn.execute(
                """INSERT INTO decisoes (caso_id, operador, decisao, nivel, texto_final, motivo, decidido_em, recomendacao_ia,
                       confianca_ia, veredito_critico, modelo_triagem, concordou, tempo_ate_decisao_s)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (caso_id) DO NOTHING""",
                (
                    c.id,
                    dec.operador,
                    dec.decisao.value,
                    dec.nivel.value if dec.nivel else None,
                    dec.texto_final,
                    dec.motivo,
                    dec.decidido_em,
                    recomendacao_ia(c),
                    p.confianca if p else c.confianca,
                    p.veredito.value if p else None,
                    p.modelo if p else None,
                    dec.decisao is not DecisaoHumana.rejeitou,
                    max(0, int((dec.decidido_em - c.detectado_em).total_seconds())),
                ),
            )
            self._decididos.add(c.id)

    def _foto(self, conn: Any, Jsonb: Any, agora: datetime) -> None:  # noqa: N803
        foto = foto_metricas(self.repo, agora, self.extras())
        conn.execute(
            """INSERT INTO metricas_snapshot (em, casos_abertos, aguardando_operador, casos_para_operador_1h, decisoes_total,
                   concordancia_ia_operador, aceitas_sem_ajuste, regras_ativas, casos_detectados, casos_investigados,
                   publicados_sozinhos, custo_ia_usd, onibus_ao_vivo, passagens, dados)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (em) DO NOTHING""",
            (
                agora,
                foto["casos_abertos"],
                foto["aguardando_operador"],
                foto["casos_para_operador_ultima_hora"],
                foto["decisoes_total"],
                foto["concordancia_ia_operador"],
                foto["aceitas_sem_ajuste"],
                foto["regras_ativas"],
                foto["casos_detectados"],
                foto["casos_investigados"],
                foto["publicados_sozinhos"],
                foto["custo_ia_usd"],
                foto.get("onibus_ao_vivo"),
                foto.get("passagens"),
                Jsonb(foto),
            ),
        )

    # ------------------------------------------------------------------ laço

    def _laco(self) -> None:
        while not self._parar.is_set():
            self._sinal.wait(self.intervalo_s)
            self._sinal.clear()
            try:
                self.sincronizar()
                if not self.ok or self.ultimo_erro:
                    log.info("banco: gravação normalizada")
                self.ok, self.ultimo_erro = True, None
            except Exception as e:  # noqa: BLE001 - banco fora do ar não derruba a operação
                self.ok, self.ultimo_erro = False, str(e)[:300]
                log.warning("banco: falha ao gravar (%s); tento de novo em %.0fs", e, self.intervalo_s)
                try:
                    if self._conn is not None:
                        self._conn.close()
                except Exception:  # noqa: BLE001
                    pass
                self._conn = None

    def iniciar(self) -> None:
        self._thread = threading.Thread(target=self._laco, name="onda-banco", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        self._sinal.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        try:
            self.sincronizar()  # última gravação antes de desligar
        except Exception as e:  # noqa: BLE001
            log.warning("banco: última gravação falhou: %s", e)


def foto_metricas(repo: Repositorio, agora: datetime, extras: dict[str, Any]) -> dict[str, Any]:
    """Uma foto da operação (o mesmo formato vai para o banco e para a tela de métricas)."""
    m = repo.metricas(agora)
    casos = repo.todos_os_casos()
    investigados = sum(1 for c in casos if c.dossie is not None)
    custo = sum(_custo_e_tokens(c)[0] for c in casos)
    return {
        "em": agora.isoformat(),
        "casos_abertos": m.casos_abertos,
        "aguardando_operador": m.aguardando_operador,
        "casos_para_operador_ultima_hora": m.casos_para_operador_ultima_hora,
        "decisoes_total": m.decisoes_total,
        "concordancia_ia_operador": m.concordancia_ia_operador,
        "aceitas_sem_ajuste": m.aceitas_sem_ajuste,
        "regras_ativas": m.regras_ativas,
        "casos_detectados": len(casos),
        "casos_investigados": investigados,
        "publicados_sozinhos": sum(
            1 for a in repo.todos_os_avisos() if a.aprovado_por.startswith("publicação automática")
        ),
        "custo_ia_usd": round(custo, 6),
        "abertos_fora_da_fila": sum(1 for c in casos if c.status in STATUS_ABERTOS and not c.motivo_humano),
        **extras,
    }
