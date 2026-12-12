import Image from "next/image"
import { cn } from "@/lib/utils"

type AppWindowProps = {
  src: string
  alt: string
  title?: string
  width: number
  height: number
  priority?: boolean
  className?: string
  sizes?: string
}

/** A Windows-style app window frame around a real Notch screenshot. */
export function AppWindow({
  src,
  alt,
  title = "Notch",
  width,
  height,
  priority = false,
  className,
  sizes = "(max-width: 1024px) 100vw, 1100px",
}: AppWindowProps) {
  return (
    <div
      className={cn(
        "rounded-2xl overflow-hidden bg-[#0b0e13] border border-white/10 ring-glow",
        className,
      )}
    >
      <div className="flex items-center justify-between px-4 h-9 border-b border-white/[0.07] bg-white/[0.03]">
        <div className="flex items-center gap-2 text-[11px] font-medium text-white/60">
          <span className="w-3.5 h-3.5 rounded-full bg-gradient-to-br from-emerald-400 to-amber-400" />
          {title}
        </div>
        <div className="flex items-center gap-4 text-white/40 text-[11px]" aria-hidden="true">
          <span>—</span>
          <span>▢</span>
          <span>✕</span>
        </div>
      </div>
      <Image
        src={src}
        alt={alt}
        width={width}
        height={height}
        sizes={sizes}
        priority={priority}
        className="w-full h-auto block"
      />
    </div>
  )
}
