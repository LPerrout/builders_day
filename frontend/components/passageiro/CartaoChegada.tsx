import { minutosAte } from "@/lib/formato";
import type { PrevisaoVeiculo } from "@/lib/tipos";
import { Dotplot } from "./Dotplot";

/** Um ônibus a caminho: linha, destino, minutos e a faixa de incerteza em 20 pontos. */
export function CartaoChegada({ veiculo, geradaEm, agora }: { veiculo: PrevisaoVeiculo; geradaEm: string; agora: Date }) {
  const p50 = Math.max(0, Math.round(minutosAte(veiculo.chegada_p50, agora)));
  const p10 = Math.max(0, Math.round(minutosAte(veiculo.chegada_p10, agora)));
  const p90 = Math.max(0, Math.round(minutosAte(veiculo.chegada_p90, agora)));
  // os quantis contam a partir de quando a previsão foi gerada; desconta o tempo que já passou
  const decorrido = Math.max(0, -minutosAte(geradaEm, agora));
  const quantis = veiculo.quantis_min.map((q) => Math.max(0, q - decorrido));
  const dentro = quantis.filter((q) => q <= p90).length;
  const maxMin = Math.max(15, Math.ceil(Math.max(...quantis) / 5) * 5);

  return (
    <article className="cartao chegada" aria-label={`Linha ${veiculo.linha} para ${veiculo.destino}, chega em cerca de ${p50} minutos`}>
      <div className="chegada-topo">
        <span className="selo-linha">{veiculo.linha}</span>
        <span className="destino">
          <span className="terciario">para</span>
          <b>{veiculo.destino}</b>
        </span>
        <span className="minutos">
          <b>{p50 <= 0 ? "agora" : `${p50} min`}</b>
          <span>
            entre {p10} e {p90} min
          </span>
        </span>
      </div>
      <Dotplot quantis={quantis} corte={p90} maxMin={maxMin} />
      <p className="legenda-dotplot">
        Cada ponto é uma chance. <b>{dentro} de 20</b> chegam em até {p90} min.
      </p>
    </article>
  );
}
