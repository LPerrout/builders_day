import { dataHora } from "@/lib/formato";
import type { Aviso } from "@/lib/tipos";

/** Avisos que um operador da SMTR aprovou para esta linha e ponto. */
export function AvisosOperacao({ avisos }: { avisos: Aviso[] }) {
  if (avisos.length === 0) return null;
  return (
    <>
      {avisos.map((a) => (
        <div className="aviso-operacao" role="status" key={a.id_caso + a.publicado_em}>
          <b>Aviso da operação</b>
          <p>{a.texto}</p>
          <span className="terciario">Publicado em {dataHora(a.publicado_em)} pela central da SMTR</span>
        </div>
      ))}
    </>
  );
}
