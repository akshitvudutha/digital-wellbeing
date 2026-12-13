"use client"
import { useEffect, useRef } from "react"

/**
 * Flashlight spotlight: a wide, very soft light that trails the pointer and
 * brightens the black page wherever you point. The real cursor is untouched.
 * Desktop pointers only; disabled for touch and prefers-reduced-motion.
 */
export function CursorGlow() {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const fine = window.matchMedia("(pointer: fine)").matches
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    const el = ref.current
    if (!fine || reduced || !el) return

    const R = 380
    let tx = window.innerWidth / 2, ty = window.innerHeight / 2
    let x = tx, y = ty
    let raf = 0

    const onMove = (e: PointerEvent) => {
      tx = e.clientX
      ty = e.clientY
      el.style.opacity = "1"
    }
    const onLeave = () => { el.style.opacity = "0" }
    const tick = () => {
      x += (tx - x) * 0.12
      y += (ty - y) * 0.12
      el.style.transform = `translate3d(${x - R}px, ${y - R}px, 0)`
      raf = requestAnimationFrame(tick)
    }

    window.addEventListener("pointermove", onMove, { passive: true })
    document.documentElement.addEventListener("pointerleave", onLeave)
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener("pointermove", onMove)
      document.documentElement.removeEventListener("pointerleave", onLeave)
    }
  }, [])

  return (
    <div
      ref={ref}
      aria-hidden="true"
      className="hidden md:block pointer-events-none fixed left-0 top-0 z-[60] w-[760px] h-[760px] rounded-full opacity-0"
      style={{
        background:
          "radial-gradient(circle, rgba(220,255,240,0.11) 0%, rgba(200,255,230,0.08) 14%, rgba(180,255,220,0.055) 28%, rgba(160,250,210,0.032) 42%, rgba(140,240,200,0.016) 56%, rgba(120,230,190,0.006) 68%, transparent 78%)",
        filter: "blur(26px)",
        mixBlendMode: "screen",
        transition: "opacity 0.6s ease",
        willChange: "transform, opacity",
      }}
    />
  )
}
