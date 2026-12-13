import { Starfield } from "@/components/interactive/starfield"

/**
 * Hero backdrop: interactive star dust over layered pine-forest silhouettes in
 * mist, with a small cabin whose window glows — someone studying late.
 * Original SVG artwork; no photos or third-party images.
 */

function rng(seed: number) {
  let s = seed
  return () => {
    s = (s * 16807) % 2147483647
    return s / 2147483647
  }
}

/** One pine tree as a path: stacked, slightly ragged tiers on a trunk. */
function pine(x: number, base: number, h: number, rnd: () => number) {
  const w = h * (0.34 + rnd() * 0.1)
  const tiers = 7 + Math.floor(rnd() * 4)
  let d = `M${x} ${base - h}`
  // right side, top to bottom
  for (let i = 1; i <= tiers; i++) {
    const t = i / tiers
    const y = base - h + h * 0.92 * t
    const half = (w / 2) * (0.25 + 0.75 * t) * (0.9 + rnd() * 0.25)
    d += ` L${(x + half).toFixed(1)} ${y.toFixed(1)} L${(x + half * 0.45).toFixed(1)} ${(y - h * 0.02).toFixed(1)}`
  }
  d += ` L${(x + w * 0.04).toFixed(1)} ${base} L${(x - w * 0.04).toFixed(1)} ${base}`
  // left side, bottom to top
  for (let i = tiers; i >= 1; i--) {
    const t = i / tiers
    const y = base - h + h * 0.92 * t
    const half = (w / 2) * (0.25 + 0.75 * t) * (0.9 + rnd() * 0.25)
    d += ` L${(x - half * 0.45).toFixed(1)} ${(y - h * 0.02).toFixed(1)} L${(x - half).toFixed(1)} ${y.toFixed(1)}`
  }
  return d + " Z"
}

function forest(seed: number, n: number, x0: number, x1: number, baseFn: (x: number) => number, hMin: number, hMax: number) {
  const rnd = rng(seed)
  const paths: string[] = []
  for (let i = 0; i < n; i++) {
    const x = x0 + (x1 - x0) * (i / n) + (rnd() - 0.5) * ((x1 - x0) / n)
    paths.push(pine(x, baseFn(x), hMin + rnd() * (hMax - hMin), rnd))
  }
  return paths.join(" ")
}

const hill = (y: number, a: number, f: number, p = 0) => (x: number) => y + a * Math.sin(x / f + p)

// Precomputed once at module load (deterministic, so SSR and client match).
const FAR = forest(3, 110, -40, 1640, hill(782, 10, 210), 32, 64)
const MID = forest(7, 64, -40, 1640, hill(838, 8, 260, 1.3), 46, 92)
const NEAR_L = forest(11, 8, -60, 300, hill(905, 0, 1), 300, 560)
const NEAR_R = forest(13, 7, 1320, 1660, hill(905, 0, 1), 280, 540)

export function HeroScene() {
  return (
    <div aria-hidden="true" className="absolute inset-0 -z-10 overflow-hidden bg-[#0b0b0d]">
      <Starfield className="absolute inset-0" />

      <svg className="absolute inset-0 w-full h-full pointer-events-none" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMax slice">
        <defs>
          <linearGradient id="horizon" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#0b0b0d" stopOpacity="0" />
            <stop offset="0.55" stopColor="#0f1a17" stopOpacity="0.6" />
            <stop offset="1" stopColor="#13211c" stopOpacity="0.9" />
          </linearGradient>
          <filter id="mist" x="-20%" y="-200%" width="140%" height="500%"><feGaussianBlur stdDeviation="22" /></filter>
          <filter id="smoke" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="9" /></filter>
          <radialGradient id="windowGlow">
            <stop offset="0" stopColor="#fbbf24" stopOpacity="0.55" />
            <stop offset="0.35" stopColor="#f59e0b" stopOpacity="0.18" />
            <stop offset="1" stopColor="#f59e0b" stopOpacity="0" />
          </radialGradient>
        </defs>

        {/* Faint glow along the horizon */}
        <rect x="0" y="600" width="1600" height="220" fill="url(#horizon)" />

        {/* Far forest, softened by distance */}
        <path d={FAR} fill="#17221f" />
        <rect x="-50" y="752" width="1700" height="60" fill="#9ca3af" opacity="0.07" filter="url(#mist)" className="mist-drift" />

        {/* Middle forest */}
        <path d={MID} fill="#0e1513" />
        <rect x="-50" y="815" width="1700" height="60" fill="#9ca3af" opacity="0.05" filter="url(#mist)" className="mist-drift" style={{ animationDelay: "-6s" }} />

        {/* Cabin on the middle ground */}
        <g transform="translate(800 858) scale(1.35)">
          <circle cx="-6" cy="-30" r="150" fill="url(#windowGlow)" className="window-flicker" />
          <path d="M-46 0 L-46 -38 L0 -72 L46 -38 L46 0 Z" fill="#0c100f" />
          <path d="M-54 -34 L0 -78 L54 -34" stroke="#0c100f" strokeWidth="8" fill="none" strokeLinejoin="round" />
          <rect x="20" y="-82" width="10" height="26" fill="#0c100f" />
          <rect x="-24" y="-30" width="18" height="16" rx="1.5" fill="#fbbf24" className="window-flicker" />
          <rect x="6" y="-30" width="14" height="30" rx="1" fill="#0f1513" />
          <g filter="url(#smoke)" fill="#cbd5e1">
            <circle cx="25" cy="-96" r="7" opacity="0.18" className="smoke-rise" />
            <circle cx="25" cy="-96" r="9" opacity="0.14" className="smoke-rise" style={{ animationDelay: "2.5s" }} />
            <circle cx="25" cy="-96" r="11" opacity="0.1" className="smoke-rise" style={{ animationDelay: "5s" }} />
          </g>
        </g>

        {/* Tall trees framing the edges */}
        <path d={NEAR_L} fill="#07090a" />
        <path d={NEAR_R} fill="#07090a" />
        <rect x="0" y="872" width="1600" height="40" fill="#07090a" />
      </svg>

      <div className="absolute inset-x-0 bottom-0 h-40 bg-gradient-to-b from-transparent to-[#0b0b0d] pointer-events-none" />
    </div>
  )
}
