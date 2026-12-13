/** Small laurel-wreath badge, e.g. "100% · Free". Original SVG wreath. */
function Branch({ flip = false }: { flip?: boolean }) {
  return (
    <svg viewBox="0 0 24 56" className={`h-11 w-auto text-white/55 ${flip ? "-scale-x-100" : ""}`} fill="currentColor" aria-hidden="true">
      <path d="M17 54 C 7 46, 4 32, 8 6" stroke="currentColor" strokeWidth="1.4" fill="none" strokeLinecap="round" />
      {[10, 17, 24, 31, 38, 45].map((y, i) => (
        <g key={y}>
          <ellipse cx={i < 3 ? 4.5 : 6} cy={y} rx="2.4" ry="5" transform={`rotate(${-35 + i * 4} ${i < 3 ? 4.5 : 6} ${y})`} />
          <ellipse cx={i < 3 ? 12 : 14} cy={y + 2} rx="2.2" ry="4.6" transform={`rotate(${38 - i * 3} ${i < 3 ? 12 : 14} ${y + 2})`} />
        </g>
      ))}
    </svg>
  )
}

export function LaurelBadge({ top, big, bottom }: { top: string; big: string; bottom: string }) {
  return (
    <div className="inline-flex items-center gap-1.5">
      <Branch />
      <div className="text-center leading-tight min-w-[64px]">
        <p className="text-[11px] text-white/60">{top}</p>
        <p className="text-[17px] font-semibold text-white">{big}</p>
        <p className="text-[11px] text-white/60">{bottom}</p>
      </div>
      <Branch flip />
    </div>
  )
}
