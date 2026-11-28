/** Símbolo da marca: uma linha de ônibus como onda; três ônibus em intervalo regular e o seu, em âmbar. */
export function Simbolo({ cor = "#0B4EA2" }: { cor?: string }) {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true">
      <path d="M6 38 C16 18 26 18 32 32 S48 46 58 26" fill="none" stroke={cor} strokeWidth="5.5" strokeLinecap="round" />
      <circle cx="20.5" cy="22.3" r="5.2" fill={cor} />
      <circle cx="32" cy="32" r="5.2" fill={cor} />
      <circle cx="43.5" cy="41.8" r="5.2" fill={cor} />
      <circle cx="58" cy="26" r="6.4" fill="#E89A00" />
    </svg>
  );
}
