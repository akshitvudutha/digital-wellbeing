"use client"
import { useEffect, useRef } from "react"

type Star = { x: number; y: number; r: number; base: number; tw: number; ph: number; depth: number }

/**
 * Fine star dust on a canvas. Stars twinkle, drift a little with the pointer
 * (parallax by depth) and brighten within a soft radius around it.
 */
export function Starfield({ className = "" }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const ctx = canvas.getContext("2d")
    if (!ctx) return
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches

    let stars: Star[] = []
    let w = 0, h = 0, dpr = 1
    let mx = -9999, my = -9999        // pointer in canvas coords
    let px = 0, py = 0                // smoothed parallax offset (-1..1)
    let tpx = 0, tpy = 0
    let raf = 0
    let visible = true

    const seed = () => {
      const rect = canvas.getBoundingClientRect()
      w = rect.width
      h = rect.height
      dpr = Math.min(2, window.devicePixelRatio || 1)
      canvas.width = Math.round(w * dpr)
      canvas.height = Math.round(h * dpr)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      const count = Math.round((w * h) / 1100)
      stars = Array.from({ length: count }, () => {
        const big = Math.random() < 0.04
        return {
          x: Math.random() * w,
          y: Math.random() * h,
          r: big ? 0.9 + Math.random() * 0.6 : 0.25 + Math.random() * 0.55,
          base: big ? 0.55 + Math.random() * 0.3 : 0.12 + Math.random() * 0.35,
          tw: 0.4 + Math.random() * 1.6,
          ph: Math.random() * Math.PI * 2,
          depth: 0.2 + Math.random() * 0.8,
        }
      })
    }

    const draw = (t: number) => {
      px += (tpx - px) * 0.05
      py += (tpy - py) * 0.05
      ctx.clearRect(0, 0, w, h)
      const R = 170
      for (const s of stars) {
        const x = s.x - px * 18 * s.depth
        const y = s.y - py * 12 * s.depth
        let a = s.base * (reduced ? 1 : 0.65 + 0.35 * Math.sin(t * 0.001 * s.tw + s.ph))
        let rad = s.r
        const dx = x - mx, dy = y - my
        const d2 = dx * dx + dy * dy
        if (d2 < R * R) {
          const k = 1 - Math.sqrt(d2) / R
          a = Math.min(1, a + k * 0.85)
          rad = s.r * (1 + k * 1.4)
        }
        ctx.globalAlpha = a
        ctx.fillStyle = s.depth > 0.85 ? "#d1fae5" : "#f8fafc"
        ctx.beginPath()
        ctx.arc(x, y, rad, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.globalAlpha = 1
      if (visible && !reduced) raf = requestAnimationFrame(draw)
    }

    const onMove = (e: PointerEvent) => {
      const rect = canvas.getBoundingClientRect()
      mx = e.clientX - rect.left
      my = e.clientY - rect.top
      tpx = (e.clientX / window.innerWidth) * 2 - 1
      tpy = (e.clientY / window.innerHeight) * 2 - 1
      if (reduced) draw(0)
    }
    const onLeave = () => { mx = my = -9999 }
    const io = new IntersectionObserver(([entry]) => {
      const was = visible
      visible = entry.isIntersecting
      if (visible && !was && !reduced) raf = requestAnimationFrame(draw)
    })

    seed()
    io.observe(canvas)
    const ro = new ResizeObserver(() => { seed(); if (reduced) draw(0) })
    ro.observe(canvas)
    window.addEventListener("pointermove", onMove, { passive: true })
    document.documentElement.addEventListener("pointerleave", onLeave)
    raf = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(raf)
      io.disconnect()
      ro.disconnect()
      window.removeEventListener("pointermove", onMove)
      document.documentElement.removeEventListener("pointerleave", onLeave)
    }
  }, [])

  return <canvas ref={ref} aria-hidden="true" className={`block w-full h-full ${className}`} />
}
