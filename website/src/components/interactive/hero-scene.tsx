/**
 * Full-screen hero backdrop: flowing aurora ribbons with fine vertical rays
 * over a low far ridge, mirrored in a still lake, under a star field.
 * Pure SVG, no image assets.
 */

function rng(seed: number) {
  let s = seed
  return () => {
    s = (s * 16807) % 2147483647
    return s / 2147483647
  }
}

const r = rng(11)
const STARS = Array.from({ length: 180 }, (_, i) => ({
  key: i,
  x: r() * 1600,
  y: r() * 600,
  rad: r() < 0.07 ? 1.4 : 0.3 + r() * 0.75,
  delay: (r() * 6).toFixed(2),
  o: (0.3 + r() * 0.6).toFixed(2),
}))

// Aurora ribbons: a wavy centre line; rays hang down from it.
type Ribbon = { d: string; rays: { x: number; y: number; h: number; w: number; o: number }[]; grad: string; delay: number }

function ribbonRays(seed: number, fn: (x: number) => number, x0: number, x1: number, maxH: number) {
  const rr = rng(seed)
  const rays = []
  for (let x = x0; x < x1; x += 5 + rr() * 7) {
    rays.push({ x, y: fn(x), h: maxH * (0.45 + rr() * 0.55), w: 2 + rr() * 5, o: 0.25 + rr() * 0.6 })
  }
  return rays
}

const f1 = (x: number) => 250 + 70 * Math.sin(x / 260) + 25 * Math.sin(x / 90)
const f2 = (x: number) => 190 + 60 * Math.sin(x / 210 + 1.7) + 20 * Math.sin(x / 70)
const f3 = (x: number) => 320 + 40 * Math.sin(x / 300 + 0.6)

function wavePath(fn: (x: number) => number, x0: number, x1: number) {
  let d = `M${x0} ${fn(x0).toFixed(1)}`
  for (let x = x0 + 20; x <= x1; x += 20) d += ` L${x} ${fn(x).toFixed(1)}`
  return d
}

const RIBBONS: Ribbon[] = [
  { d: wavePath(f1, -50, 640), rays: ribbonRays(3, f1, -50, 640, 230), grad: "rayA", delay: 0 },
  { d: wavePath(f2, 980, 1650), rays: ribbonRays(5, f2, 980, 1650, 260), grad: "rayB", delay: 2 },
  { d: wavePath(f3, 420, 1200), rays: ribbonRays(9, f3, 420, 1200, 150), grad: "rayC", delay: 4 },
]

function Aurora() {
  return (
    <>
      {RIBBONS.map((rb, i) => (
        <g key={i} className="aurora-wave" style={{ animationDelay: `${rb.delay}s` }}>
          {rb.rays.map((ray, j) => (
            <rect key={j} x={ray.x} y={ray.y - ray.h * 0.15} width={ray.w} height={ray.h} fill={`url(#${rb.grad})`} opacity={ray.o} />
          ))}
          <path d={rb.d} stroke="#6ee7b7" strokeWidth="10" strokeOpacity="0.35" fill="none" filter="url(#glow)" />
        </g>
      ))}
    </>
  )
}

export function HeroScene() {
  return (
    <div aria-hidden="true" className="absolute inset-0 -z-10 overflow-hidden pointer-events-none bg-black">
      <svg className="absolute inset-0 w-full h-full" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMax slice">
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#000" />
            <stop offset="0.6" stopColor="#010604" />
            <stop offset="0.72" stopColor="#031009" />
          </linearGradient>
          {/* Rays: bright at the ribbon, fading downward; pink/violet tips at the top */}
          <linearGradient id="rayA" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#c4b5fd" stopOpacity="0" />
            <stop offset="0.12" stopColor="#a7f3d0" stopOpacity="0.9" />
            <stop offset="0.35" stopColor="#34d399" stopOpacity="0.55" />
            <stop offset="1" stopColor="#059669" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="rayB" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#f0abfc" stopOpacity="0" />
            <stop offset="0.1" stopColor="#c4b5fd" stopOpacity="0.55" />
            <stop offset="0.3" stopColor="#5eead4" stopOpacity="0.6" />
            <stop offset="1" stopColor="#10b981" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="rayC" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#6ee7b7" stopOpacity="0" />
            <stop offset="0.2" stopColor="#6ee7b7" stopOpacity="0.4" />
            <stop offset="1" stopColor="#10b981" stopOpacity="0" />
          </linearGradient>
          <filter id="glow" x="-20%" y="-200%" width="140%" height="500%"><feGaussianBlur stdDeviation="14" /></filter>
          <filter id="rays" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="3.5" /></filter>
          <filter id="haze" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="60" /></filter>
          <radialGradient id="centerDark" cx="0.5" cy="0.36" r="0.32">
            <stop offset="0" stopColor="#000" stopOpacity="0.75" />
            <stop offset="1" stopColor="#000" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="ridge" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#0a1f18" />
            <stop offset="1" stopColor="#010302" />
          </linearGradient>
          <linearGradient id="lake" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#041510" />
            <stop offset="1" stopColor="#000" />
          </linearGradient>
          <linearGradient id="reflFade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity="0.5" />
            <stop offset="1" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
          <mask id="reflMask"><rect x="0" y="648" width="1600" height="252" fill="url(#reflFade)" /></mask>
        </defs>

        <rect width="1600" height="900" fill="url(#sky)" />

        {STARS.map((s) => (
          <circle key={s.key} cx={s.x} cy={s.y} r={s.rad} fill="#ecfdf5" opacity={s.o} className="star-twinkle" style={{ animationDelay: `${s.delay}s` }} />
        ))}

        {/* Soft colour haze behind the ribbons */}
        <ellipse cx="380" cy="330" rx="420" ry="160" fill="#10b981" opacity="0.12" filter="url(#haze)" />
        <ellipse cx="1300" cy="260" rx="380" ry="150" fill="#8b5cf6" opacity="0.08" filter="url(#haze)" />

        <g filter="url(#rays)"><Aurora /></g>

        {/* Keep the headline area calm */}
        <rect width="1600" height="900" fill="url(#centerDark)" />

        {/* Low far ridge */}
        <path d="M0 610 C 140 575, 260 598, 380 584 S 600 540, 760 566 S 980 604, 1120 578 S 1380 548, 1500 572 S 1580 590, 1600 584 L1600 652 L0 652 Z" fill="url(#ridge)" />
        <path d="M0 632 C 220 610, 400 636, 600 620 S 960 600, 1160 624 S 1480 610, 1600 626 L1600 652 L0 652 Z" fill="#010503" />

        {/* Lake with the aurora mirrored, softly */}
        <rect x="0" y="650" width="1600" height="250" fill="url(#lake)" />
        <g mask="url(#reflMask)">
          <g filter="url(#glow)" opacity="0.7" transform="translate(0 1300) scale(1 -1)"><Aurora /></g>
        </g>
        <g className="water-glint" filter="url(#rays)">
          <ellipse cx="420" cy="700" rx="180" ry="5" fill="#6ee7b7" opacity="0.16" />
          <ellipse cx="1260" cy="688" rx="140" ry="4" fill="#c4b5fd" opacity="0.12" />
          <ellipse cx="820" cy="742" rx="240" ry="6" fill="#6ee7b7" opacity="0.08" />
        </g>
        <rect x="0" y="649" width="1600" height="1.5" fill="#6ee7b7" opacity="0.18" />
      </svg>

      <div className="absolute inset-x-0 bottom-0 h-48 bg-gradient-to-b from-transparent to-black" />
    </div>
  )
}
