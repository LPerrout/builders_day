import { Etiqueta } from "@/components/ui/Etiqueta";
import { hora } from "@/lib/formato";
import { STATUS, STATUS_IA_TRABALHANDO, TIPO } from "@/lib/textos";
import type { CasoResumo } from "@/lib/tipos";

/** Fila de casos: abertos primeiro, depois por prioridade. */
export function ListaCasos({
  casos,
  selecionado,
  onSelecionar,
  erro,
}: {
  casos: CasoResumo[];
  selecionado: string | null;
  onSelecionar: (id: string) => void;
  erro: string | null;
}) {
  return (
    <section className="cartao" aria-label="Fila de casos">
      <div className="cartao-cab">
        <h2>Fila de casos</h2>
        <span className="terciario">{casos.length} no total</span>
      </div>
      {erro && <p className="vazio erro">{erro}</p>}
      <ul className="lista-casos">
        {casos.map((c) => (
          <li key={c.id}>
            <button className="caso-item" aria-current={c.id === selecionado} onClick={() => onSelecionar(c.id)}>
              <span className="linha1">
                <Etiqueta tom={c.prioridade}>{TIPO[c.tipo]}</Etiqueta>
                <span className="terciario num">{hora(c.detectado_em)}</span>
              </span>
              <span className="titulo">
                Linha {c.linha}
                {c.stop_name ? ` · ${c.stop_name}` : ""}
              </span>
              <span className="meta">
                {STATUS_IA_TRABALHANDO.has(c.status) ? <span className="ia">{STATUS[c.status]}</span> : STATUS[c.status]}
              </span>
            </button>
          </li>
        ))}
        {casos.length === 0 && !erro && <li className="vazio">Nenhum caso agora. Quando algo sair do planejado, ele aparece aqui.</li>}
      </ul>
    </section>
  );
}
