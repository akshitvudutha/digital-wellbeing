"use client"
import { useEffect, useRef } from "react"

/**
 * Soft emerald glow + trailing ring that follow the pointer.
 * Desktop pointers only; disabled for touch and prefers-reduced-motion.
 */
export function CursorGlow() {
  const glowRef = useRef<HTMLDivElement>(null)
  const ringRef = useRef<HTMLDivElement>(null)
  const dotRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const fine = window.matchMedia("(pointer: fine)").matches
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    if (!fine || reduced) return

    const glow = glowRef.current!
    const ring = ringRef.current!
    const dot = dotRef.current!
    let mx = window.innerWidth / 2
    let my = window.innerHeight / 3
    let rx = mx, ry = my, gx = mx, gy = my
    let hover = false
    let visible = false
    let raf = 0

    const onMove = (e: PointerEvent) => {
      mx = e.clientX
      my = e.clientY
      const t = e.target as Element | null
      hover = !!t?.closest("a, button, summary, [role='button'], input, textarea, select")
      if (!visible) {
        visible = true
        rx = gx = mx
        ry = gy = my
        for (const el of [glow, ring, dot]) el.style.opacity = "1"
      }
    }
    const onLeave = () => {
      visible = false
      for (const el of [glow, ring, dot]) el.style.opacity = "0"
    }
    const onDown = () => ring.animate(
      [{ scale: "1" }, { scale: "0.7" }, { scale: "1" }],
      { duration: 260, easing: "ease-out" },
    )

    const tick = () => {
      rx += (mx - rx) * 0.2
      ry += (my - ry) * 0.2
      gx += (mx - gx) * 0.08
      gy += (my - gy) * 0.08
      const size = hover ? 56 : 30
      ring.style.transform = `translate3d(${rx - size / 2}px, ${ry - size / 2}px, 0)`
      ring.style.width = ring.style.height = `${size}px`
      ring.style.borderColor = hover ? "rgba(16,185,129,0.9)" : "rgba(255,255,255,0.35)"
      ring.style.background = hover ? "rgba(16,185,129,0.10)" : "transparent"
      dot.style.transform = `translate3d(${mx - 3}px, ${my - 3}px, 0)`
      dot.style.opacity = visible && !hover ? "1" : "0"
      glow.style.transform = `translate3d(${gx - 300}px, ${gy - 300}px, 0)`
      raf = requestAnimationFrame(tick)
    }

    window.addEventListener("pointermove", onMove, { passive: true })
    window.addEventListener("pointerdown", onDown)
    document.documentElement.addEventListener("pointerleave", onLeave)
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener("pointermove", onMove)
      window.removeEventListener("pointerdown", onDown)
      document.documentElement.removeEventListener("pointerleave", onLeave)
    }
  }, [])

  const base = "pointer-events-none fixed left-0 top-0 opacity-0 transition-opacity duration-300"
  return (
    <div aria-hidden="true" className="hidden md:block">
      <div
        ref={glowRef}
        className={`${base} z-0 w-[600px] h-[600px] rounded-full`}
        style={{ background: "radial-gradient(circle, rgba(16,185,129,0.10) 0%, rgba(16,185,129,0.04) 35%, transparent 70%)" }}
      />
      <div
        ref={ringRef}
        className={`${base} z-[100] rounded-full border`}
        style={{ transition: "opacity .3s, width .2s, height .2s, background .2s, border-color .2s", mixBlendMode: "screen" }}
      />
      <div ref={dotRef} className={`${base} z-[100] w-1.5 h-1.5 rounded-full bg-nyw-emerald`} />
    </div>
  )
}
