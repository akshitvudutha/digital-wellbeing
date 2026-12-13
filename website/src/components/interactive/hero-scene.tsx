/**
 * Hero backdrop: night sky with drifting aurora, stars, a crescent moon and
 * layered rolling hills — "late-night study" mood, drawn as inline SVG.
 */

// Deterministic pseudo-random stars so server and client markup match.
function stars(count: number) {
  let seed = 7
  const rnd = () => {
    seed = (seed * 16807) % 2147483647
    return seed / 2147483647
  }
  return Array.from({ length: count }, (_, i) => ({
    x: rnd() * 1600,
    y: rnd() * 520,
    r: rnd() < 0.12 ? 1.6 : rnd() * 0.9 + 0.4,
    d: (rnd() * 6).toFixed(2),
    key: i,
  }))
}

const STARS = stars(105)

export function HeroScene() {
  return (
    <div aria-hidden="true" className="absolute inset-x-0 top-0 h-[1000px] -z-10 overflow-hidden pointer-events-none">
      {/* Sky gradient */}
      <div className="absolute inset-0 bg-gradient-to-b from-[#040a0b] via-[#06110f] to-background dark:opacity-100 opacity-0" />

      <svg className="absolute inset-0 w-full h-full dark:opacity-100 opacity-40" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMax slice">
        <defs>
          <linearGradient id="aur1" x1="0" x2="1">
            <stop offset="0" stopColor="#10b981" stopOpacity="0" />
            <stop offset="0.35" stopColor="#34d399" stopOpacity="0.55" />
            <stop offset="0.7" stopColor="#22d3ee" stopOpacity="0.35" />
            <stop offset="1" stopColor="#a78bfa" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="aur2" x1="0" x2="1">
            <stop offset="0" stopColor="#f59e0b" stopOpacity="0" />
            <stop offset="0.5" stopColor="#10b981" stopOpacity="0.4" />
            <stop offset="1" stopColor="#10b981" stopOpacity="0" />
          </linearGradient>
          <filter id="blur40"><feGaussianBlur stdDeviation="40" /></filter>
          <filter id="blur18"><feGaussianBlur stdDeviation="18" /></filter>
          <radialGradient id="moonGlow">
            <stop offset="0" stopColor="#fef3c7" stopOpacity="0.45" />
            <stop offset="1" stopColor="#fef3c7" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="hill1" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#0f3b2e" />
            <stop offset="1" stopColor="#07120f" />
          </linearGradient>
          <linearGradient id="hill2" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#0b2a21" />
            <stop offset="1" stopColor="#060d0b" />
          </linearGradient>
          <linearGradient id="hill3" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#081a15" />
            <stop offset="1" stopColor="#080a0d" />
          </linearGradient>
        </defs>

        {/* Stars */}
        <g>
          {STARS.map((s) => (
            <circle key={s.key} cx={s.x} cy={s.y} r={s.r} fill="#e2fbef" opacity="0.8" className="star-twinkle" style={{ animationDelay: `${s.d}s` }} />
          ))}
        </g>

        {/* Aurora ribbons */}
        <g filter="url(#blur40)" className="aurora-drift">
          <path d="M-100 260 C 250 120, 520 330, 820 210 S 1350 90, 1700 230 L 1700 330 C 1350 200, 1100 360, 820 320 S 300 230, -100 380 Z" fill="url(#aur1)" />
        </g>
        <g filter="url(#blur18)" className="aurora-drift-slow">
          <path d="M-100 330 C 300 230, 600 400, 900 300 S 1400 220, 1700 320 L 1700 360 C 1400 270, 1150 420, 900 360 S 300 300, -100 380 Z" fill="url(#aur2)" />
        </g>

        {/* Moon */}
        <circle cx="1180" cy="170" r="110" fill="url(#moonGlow)" />
        <path d="M1180 128 a42 42 0 1 0 34 66 a34 34 0 1 1 -34 -66 Z" fill="#fde68a" opacity="0.9" />

        {/* Rolling hills, back to front */}
        <path d="M0 640 C 180 560, 360 600, 520 570 S 860 520, 1040 575 S 1380 610, 1600 560 L1600 1000 L0 1000 Z" fill="url(#hill1)" opacity="0.9" />
        <path d="M0 700 C 220 640, 420 690, 640 650 S 1020 610, 1240 668 S 1480 690, 1600 650 L1600 1000 L0 1000 Z" fill="url(#hill2)" />
        <path d="M0 770 C 260 720, 520 770, 780 740 S 1260 700, 1600 745 L1600 1000 L0 1000 Z" fill="url(#hill3)" />
      </svg>

      {/* Fade into the page */}
      <div className="absolute inset-x-0 bottom-0 h-64 bg-gradient-to-b from-transparent to-background" />
    </div>
  )
}
