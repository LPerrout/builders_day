import { pct } from "@/lib/formato";
import type { Cidade, Metricas } from "@/lib/tipos";

/** Os números que o operador olha primeiro: a fila, a própria carga, a IA e a cidade. */
export function Indicadores({ metricas, cidade }: { metricas: Metricas | null; cidade: Cidade | null }) {
  if (!metricas) return null;
  const carga = metricas.casos_para_operador_ultima_hora / metricas.meta_casos_por_hora;
  return (
    <section className="indicadores" aria-label="Indicadores">
      <div className="cartao indicador">
        <span className="rotulo">Casos abertos</span>
        <span className="valor">{metricas.casos_abertos}</span>
        <span className="terciario">detectados e ainda não encerrados</span>
      </div>
      <div className="cartao indicador" title="Referência da diretriz EEMUA 191: menos de 1 alarme a cada 10 minutos por operador">
        <span className="rotulo">Enviados a você na última hora</span>
        <span className="valor">
          {metricas.casos_para_operador_ultima_hora} <small>de no máximo {metricas.meta_casos_por_hora}</small>
        </span>
        <span className="barra">
          <i className={carga > 1 ? "acima" : ""} style={{ width: `${Math.min(100, carga * 100)}%` }} />
        </span>
      </div>
      <div className="cartao indicador">
        <span className="rotulo">Concordância entre a IA e você</span>
        <span className="valor">
          {metricas.concordancia_ia_operador == null ? "—" : pct(metricas.concordancia_ia_operador)} <small>meta {pct(metricas.meta_concordancia)}</small>
        </span>
        <span className="terciario">{metricas.decisoes_total === 0 ? "ainda sem decisões" : `${metricas.decisoes_total} decisões registradas`}</span>
      </div>
      <div className="cartao indicador">
        <span className="rotulo">Cidade agora</span>
        <span className="valor">
          {cidade ? cidade.onibus_ao_vivo.toLocaleString("pt-BR") : "—"} <small>ônibus com GPS ativo</small>
        </span>
        {cidade && <AvisoCobertura c={cidade} />}
        <span className="terciario">
          {!cidade
            ? "carregando…"
            : cidade.estacoes_com_chuva === 0
              ? `sem chuva nos ${cidade.estacoes_total} pluviômetros`
              : `chuva em ${cidade.estacoes_com_chuva} de ${cidade.estacoes_total} pluviômetros · maior: ${cidade.maior_chuva?.nome} (${cidade.maior_chuva?.mm_1h} mm/h)`}
        </span>
      </div>
    </section>
  );
}

/** Diz de onde vêm as posições e, na fonte reserva, que ela não cobre a frota toda. */
export function AvisoCobertura({ c }: { c: Pick<Cidade, "fonte_posicoes" | "fonte_posicoes_nome" | "cobertura_estimada" | "referencia_frota_por_minuto"> }) {
  if (!c.fonte_posicoes) return <span className="etiqueta alta">sem fonte de posições agora</span>;
  if (c.fonte_posicoes === "its") return <span className="etiqueta ok">{c.fonte_posicoes_nome}</span>;
  return (
    <span
      className="etiqueta media"
      title={`A API de frota completa está fora do ar. O GTFS-RT traz parte da frota; a referência é ~${c.referencia_frota_por_minuto.toLocaleString("pt-BR")} ônibus por minuto.`}
    >
      Fonte reserva: cobre ~{pct(c.cobertura_estimada ?? 0)} da frota
    </span>
  );
}
