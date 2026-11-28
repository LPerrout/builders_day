import { pct } from "@/lib/formato";
import type { Metricas } from "@/lib/tipos";

/** Três números que o operador olha primeiro. */
export function Indicadores({ metricas }: { metricas: Metricas | null }) {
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
        <span className="rotulo">Casos enviados a você na última hora</span>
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
          {metricas.concordancia_ia_operador == null ? "—" : pct(metricas.concordancia_ia_operador)}{" "}
          <small>meta {pct(metricas.meta_concordancia)}</small>
        </span>
        <span className="terciario">
          {metricas.decisoes_total === 0 ? "ainda sem decisões" : `${metricas.decisoes_total} decisões registradas`}
        </span>
      </div>
    </section>
  );
}
