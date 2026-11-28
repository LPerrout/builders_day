/**
 * Gráfico de chegada com 20 pontos (dotplot de quantis, Kay et al., CHI 2016).
 * Cada ponto é 1 de 20 cenários possíveis de chegada. Pontos depois do corte ficam claros.
 */
export function Dotplot({ quantis, corte, maxMin }: { quantis: number[]; corte: number; maxMin: number }) {
  const x0 = 16;
  const x1 = 304;
  const base = 84;
  const pxMin = (x1 - x0) / maxMin;
  // a pilha mais alta precisa caber no gráfico: encolhe os pontos se for preciso
  const altura: Record<number, number> = {};
  quantis.forEach((q) => {
    const b = Math.min(maxMin - 1, Math.max(0, Math.floor(q)));
    altura[b] = (altura[b] ?? 0) + 1;
  });
  const maiorPilha = Math.max(1, ...Object.values(altura));
  const r = Math.min(6.5, pxMin * 0.42, (base - 8) / (maiorPilha * 2 + 0.3));
  const passo = r * 2 + Math.min(1.5, r * 0.25);
  const pilhas: Record<number, number> = {};
  const pontos = quantis.map((q) => {
    const b = Math.min(maxMin - 1, Math.max(0, Math.floor(q)));
    pilhas[b] = (pilhas[b] ?? 0) + 1;
    return { cx: x0 + (b + 0.5) * pxMin, cy: base - (pilhas[b] - 1) * passo, dentro: q <= corte };
  });
  const passoMarca = maxMin > 20 ? 10 : 5;
  const marcas = Array.from({ length: Math.floor(maxMin / passoMarca) + 1 }, (_, i) => i * passoMarca);
  const yEixo = base + r + 3;
  return (
    <svg className="dotplot" viewBox="0 0 320 116" aria-hidden="true">
      <line x1={x0} y1={yEixo} x2={x1} y2={yEixo} stroke="var(--borda-forte)" />
      {marcas.map((m, i) => (
        <text
          key={m}
          x={x0 + m * pxMin}
          y={yEixo + 16}
          textAnchor={i === 0 ? "start" : m === maxMin ? "end" : "middle"}
          fontSize="11"
          fill="var(--texto-3)"
        >
          {m === 0 ? "agora" : `${m} min`}
        </text>
      ))}
      {pontos.map((p, i) => (
        <circle key={i} cx={p.cx} cy={p.cy} r={r} fill={p.dentro ? "var(--marca)" : "var(--borda-forte)"} />
      ))}
    </svg>
  );
}
