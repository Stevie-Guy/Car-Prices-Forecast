/** Cuvântul „boleezi” în viteză, cu „o” ca roată. Desenat ca forme, ca să arate la fel indiferent de fonturi. */
export function Logo({ height = 42 }: { height?: number }) {
  return <svg className="logo" height={height} width={height * 366 / 94} viewBox="-46 6 366 94" fill="none" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <g transform="translate(18 0) skewX(-13)">
      <g stroke="var(--navy)" strokeWidth="11">
        <path d="M10 14V80M10 61a19 19 0 1 0 38 0a19 19 0 1 0 -38 0" />
        <path d="M64 61a19 19 0 1 0 38 0a19 19 0 1 0 -38 0" />
        <path d="M120 14V80" />
        <path d="M138 61H176A19 19 0 1 0 169.9 74.9" />
        <path d="M191 61H229A19 19 0 1 0 222.9 74.9" />
        <path d="M246 42H274L246 80H262" />
        <path d="M293 42V80" />
      </g>
      <path d="M-32 46H-12M-44 61H-12M-24 76H-12" stroke="var(--red)" strokeWidth="7" />
      <g fill="var(--red)"><circle cx="83" cy="61" r="7" /><circle cx="293" cy="26" r="7" /></g>
    </g>
    <path d="M20 95H300" stroke="var(--red)" strokeWidth="5" />
  </svg>;
}
