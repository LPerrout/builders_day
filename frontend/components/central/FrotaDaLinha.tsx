import type { MapaLinha, Situacao } from "@/lib/tipos";

const TOM: Record<Situacao, string> = { movimento: "etiqueta ia", parado: "etiqueta alta", ponto_final: "etiqueta", indefinido: "etiqueta" };

/** Cada ônibus da linha agora: para onde vai, se está andando e quão recente é a posição. */
export function FrotaDaLinha({ mapa }: { mapa: MapaLinha | null }) {
  if (!mapa) return null;
  const ordem: Record<Situacao, number> = { parado: 0, indefinido: 1, movimento: 2, ponto_final: 3 };
  const veiculos = [...mapa.veiculos].sort((a, b) => ordem[a.situacao] - ordem[b.situacao]);
  return (
    <section className="cartao" aria-label="Frota da linha agora">
      <div className="cartao-cab">
        <h2>Frota da linha agora</h2>
        <span className="terciario">{mapa.resumo_frota.total} ônibus com posição recente</span>
      </div>
      <div className="cartao-corpo tabela-rolavel">
        {veiculos.length === 0 ? (
          <p className="secundario">Nenhum ônibus desta linha enviou posição nos últimos 10 minutos.</p>
        ) : (
          <table className="historico">
            <thead>
              <tr>
                <th>Ônibus</th>
                <th>Indo para</th>
                <th>Situação</th>
                <th>Velocidade</th>
                <th>Posição de</th>
              </tr>
            </thead>
            <tbody>
              {veiculos.map((v) => (
                <tr key={v.id_veiculo}>
                  <td className="num">{v.id_veiculo}</td>
                  <td>{v.destino ?? "—"}</td>
                  <td>
                    <span className={TOM[v.situacao]}>{v.situacao_texto}</span>
                  </td>
                  <td className="num">{v.velocidade_kmh == null ? "—" : `${Math.round(v.velocidade_kmh)} km/h`}</td>
                  <td className={`num${v.idade_s > 180 ? " erro" : ""}`}>{v.idade_s < 60 ? `${v.idade_s} s atrás` : `${Math.floor(v.idade_s / 60)} min atrás`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
