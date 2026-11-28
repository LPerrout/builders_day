"use client";

import { useState } from "react";
import { hora } from "@/lib/formato";

export interface Ponto {
  em: string;
  valor: number | null;
}

const L = 320;
const A = 96;
const M = { cima: 8, baixo: 18, esq: 4, dir: 4 };

/** Série no tempo de uma métrica só (um eixo): linha de 2 px, cursor e dica ao passar o mouse. */
export function Serie({
  titulo,
  pontos,
  formatar,
  meta,
}: {
  titulo: string;
  pontos: Ponto[];
  formatar: (v: number) => string;
  meta?: { valor: number; rotulo: string };
}) {
  const [foco, setFoco] = useState<number | null>(null);
  const validos = pontos.filter((p) => p.valor != null) as { em: string; valor: number }[];
  const ultimo = validos.at(-1);

  if (validos.length < 2) {
    return (
      <figure className="cartao serie">
        <figcaption>
          <span className="rotulo">{titulo}</span>
          <span className="valor">{ultimo ? formatar(ultimo.valor) : "—"}</span>
        </figcaption>
        <p className="terciario serie-vazia">A série aparece depois de alguns minutos de operação (uma foto por minuto).</p>
      </figure>
    );
  }

  const t0 = Date.parse(validos[0].em);
  const t1 = Date.parse(validos.at(-1)!.em);
  const valores = validos.map((p) => p.valor);
  const max = Math.max(...valores, meta?.valor ?? 0) || 1;
  const min = Math.min(0, ...valores);
  const x = (em: string) => M.esq + ((Date.parse(em) - t0) / Math.max(1, t1 - t0)) * (L - M.esq - M.dir);
  const y = (v: number) => M.cima + (1 - (v - min) / (max - min || 1)) * (A - M.cima - M.baixo);
  const caminho = validos.map((p, i) => `${i ? "L" : "M"}${x(p.em).toFixed(1)},${y(p.valor).toFixed(1)}`).join(" ");
  const f = foco != null ? validos[foco] : null;

  function mover(e: React.PointerEvent<SVGSVGElement>) {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * L;
    let melhor = 0;
    validos.forEach((p, i) => {
      if (Math.abs(x(p.em) - px) < Math.abs(x(validos[melhor].em) - px)) melhor = i;
    });
    setFoco(melhor);
  }

  return (
    <figure className="cartao serie">
      <figcaption>
        <span className="rotulo">{titulo}</span>
        <span className="valor">{formatar((f ?? ultimo!).valor)}</span>
        <span className="terciario">{f ? `às ${hora(f.em)}` : "agora"}</span>
      </figcaption>
      <svg
        viewBox={`0 0 ${L} ${A}`}
        role="img"
        aria-label={`${titulo}: de ${formatar(valores[0])} às ${hora(validos[0].em)} até ${formatar(ultimo!.valor)} às ${hora(ultimo!.em)}`}
        onPointerMove={mover}
        onPointerLeave={() => setFoco(null)}
      >
        <line className="eixo" x1={M.esq} x2={L - M.dir} y1={A - M.baixo} y2={A - M.baixo} />
        {meta && (
          <g className="meta-linha">
            <line x1={M.esq} x2={L - M.dir} y1={y(meta.valor)} y2={y(meta.valor)} />
            <text x={L - M.dir} y={y(meta.valor) - 3} textAnchor="end">
              {meta.rotulo}
            </text>
          </g>
        )}
        <path className="traco-serie" d={caminho} />
        {f && (
          <g className="cursor">
            <line x1={x(f.em)} x2={x(f.em)} y1={M.cima} y2={A - M.baixo} />
            <circle cx={x(f.em)} cy={y(f.valor)} r={4} />
          </g>
        )}
        <text className="tempo" x={M.esq} y={A - 4}>
          {hora(validos[0].em)}
        </text>
        <text className="tempo" x={L - M.dir} y={A - 4} textAnchor="end">
          {hora(validos.at(-1)!.em)}
        </text>
      </svg>
    </figure>
  );
}
