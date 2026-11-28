import { horaSeg } from "@/lib/formato";
import { ETAPA } from "@/lib/textos";
import type { PassoAgente } from "@/lib/tipos";

/** Tudo o que aconteceu com o caso, em ordem: quem fez, o quê e quanto tempo levou. */
export function Historico({ passos, detector }: { passos: PassoAgente[]; detector: string }) {
  return (
    <section className="cartao" aria-label="Histórico do caso">
      <div className="cartao-cab">
        <h2>Histórico do caso</h2>
        <span className="terciario">detector: {detector}</span>
      </div>
      <div className="cartao-corpo tabela-rolavel">
        <table className="historico">
          <thead>
            <tr>
              <th>Hora</th>
              <th>Etapa</th>
              <th>O que aconteceu</th>
              <th>Tempo</th>
            </tr>
          </thead>
          <tbody>
            {passos.map((p, i) => (
              <tr key={i}>
                <td>{horaSeg(p.em)}</td>
                <td>{ETAPA[p.agente] ?? p.agente}</td>
                <td>{p.resumo}</td>
                <td className="terciario">{p.ms != null ? `${p.ms} ms` : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
