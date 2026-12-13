import Link from "next/link"
import Image from "next/image"
import { siteConfig } from "@/config/site"
import { Download } from "lucide-react"

const LINKS = [
  ["Features", "#features"],
  ["Study tools", "#study"],
  ["Library", "#library"],
  ["Privacy", "#privacy"],
  ["FAQ", "#faq"],
] as const

export function Navbar() {
  return (
    <header className="fixed top-5 left-0 right-0 z-50 flex justify-center px-4 pointer-events-none">
      <nav className="pointer-events-auto w-full max-w-4xl flex items-center justify-between gap-6 rounded-full pl-5 pr-2 py-2 bg-white/[0.04] border border-white/[0.08] backdrop-blur-xl shadow-[0_10px_40px_-12px_rgba(0,0,0,0.8)]">
        <Link href="/" className="flex items-center gap-2.5 group">
          <Image
            src="/notch-logo.png"
            alt="Notch"
            width={26}
            height={26}
            className="object-contain transition-transform duration-300 group-hover:scale-110"
            priority
          />
          <span className="font-semibold text-[15px] tracking-tight text-white">Notch</span>
        </Link>

        <div className="hidden md:flex items-center gap-7 text-[13px] text-white/60">
          {LINKS.map(([label, href]) => (
            <Link key={href} href={href} className="hover:text-white transition-colors duration-200">
              {label}
            </Link>
          ))}
        </div>

        <div className="flex items-center gap-1.5">
          <Link
            href={siteConfig.links.github}
            target="_blank"
            rel="noreferrer"
            className="hidden sm:inline-flex text-[13px] text-white/60 hover:text-white transition-colors px-3 py-1.5"
          >
            GitHub
          </Link>
          <a
            href="/api/download"
            title={`Download Notch v${siteConfig.version} for Windows`}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-[13px] font-semibold bg-white text-black hover:bg-white/90 transition-colors"
          >
            <Download className="w-3.5 h-3.5" />
            Get Notch
          </a>
        </div>
      </nav>
    </header>
  )
}
