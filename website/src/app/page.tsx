"use client"
import Image from "next/image"
import { motion } from "framer-motion"
import { siteConfig } from "@/config/site"
import { HeroScene } from "@/components/interactive/hero-scene"
import { ExamEmblems } from "@/components/interactive/exam-emblems"
import { LaurelBadge } from "@/components/ui/laurel-badge"
import {
  ArrowRight,
  Bug,
  Code,
  Download,
  EyeOff,
  FlaskConical,
  HardDrive,
  Lock,
  ShieldCheck,
} from "lucide-react"

const ease = [0.16, 1, 0.3, 1] as const
const reveal = {
  initial: { opacity: 0, y: 32 },
  whileInView: { opacity: 1, y: 0 },
  viewport: { once: true, margin: "-100px" },
  transition: { duration: 0.8, ease },
}

function GetButton({ large = false }: { large?: boolean }) {
  return (
    <a
      href="/api/download"
      title={`Download Notch v${siteConfig.version} for Windows`}
      className={`group inline-flex items-center gap-2.5 rounded-full font-semibold bg-white text-black hover:bg-white/90 transition-all duration-200 ${
        large ? "px-7 py-4 text-base" : "px-5 py-3 text-sm"
      }`}
    >
      <Download className="w-[18px] h-[18px] transition-transform duration-200 group-hover:-translate-y-0.5" />
      Download for Windows
    </a>
  )
}

/** Two-line display heading; the second line is green. */
function Display({ top, bottom, className = "" }: { top: string; bottom: string; className?: string }) {
  return (
    <h2 className={`text-[36px] leading-[1.1] md:text-[54px] font-semibold tracking-[-0.025em] ${className}`}>
      <span className="text-white">{top}</span>
      <br />
      <span className="text-emerald-400">{bottom}</span>
    </h2>
  )
}

function Pill({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center px-3.5 py-1.5 rounded-full text-[13px] text-white/80 bg-white/[0.06] border border-white/10">
      {children}
    </span>
  )
}

type Feature = {
  id?: string
  tag: string
  title: string
  body: string
  src: string
  w: number
  h: number
  alt: string
  isNew?: boolean
}

const FEATURES: Feature[] = [
  {
    tag: "Focus Mode",
    title: "Nothing opens until you're done",
    body: "Pick the apps and sites that pull you away. Start a session and they simply won't open, in any browser, until the timer ends. Add a PIN and there's no quitting early.",
    src: "/images/app/focus-main-dark.png", w: 840, h: 610,
    alt: "Notch Focus Mode with apps and websites to block",
  },
  {
    id: "study",
    tag: "Question detection",
    title: "Upload a PDF. Get a practice list.",
    body: "Drop in a question bank or lab manual. Notch finds every numbered question, links it to its page and lines them up for you to solve.",
    src: "/images/app/pdf-reader-dark.png", w: 2880, h: 1688,
    alt: "Notch PDF reader showing 8 questions found in a question bank",
    isNew: true,
  },
  {
    tag: "Solve",
    title: "Every attempt. Every error. Every fix.",
    body: "Save each try, note the compile error and how you fixed it, and mark the version that works as final. Before the exam you can see exactly what tripped you up.",
    src: "/images/app/solve-dark.png", w: 2880, h: 1688,
    alt: "Notch Solve view with an attempt timeline, errors faced and fixes",
    isNew: true,
  },
  {
    tag: "Rough book",
    title: "Work it out right next to the question",
    body: "Pen, marker, eraser, shapes, text and maths on a page that grows as you write. Every question gets its own page, saved automatically.",
    src: "/images/app/rough-book-dark.png", w: 2880, h: 1688,
    alt: "Notch rough book with a dry-run table for reversing a number",
  },
  {
    id: "library",
    tag: "Library",
    title: "Important files, found by what's inside",
    body: "Proposals, offer letters, certificates and slides in collections like “GSoC”. Search a word and Notch finds the document that contains it, even inside .docx and PDF.",
    src: "/images/app/library-dark.png", w: 2880, h: 1688,
    alt: "Notch Library with a GSoC collection",
    isNew: true,
  },
]

export default function Home() {
  return (
    <div className="flex flex-col min-h-screen bg-black text-white">
      <main className="flex-1">
        {/* ── HERO ─────────────────────────────────────────────────────── */}
        <section className="relative isolate min-h-[100svh] flex flex-col items-center overflow-hidden">
          <HeroScene />
          <motion.div
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 1, ease }}
            className="relative z-10 mt-[17vh] px-6 text-center max-w-4xl"
          >
            <h1 className="text-[48px] leading-[1.04] sm:text-[72px] md:text-[86px] font-bold tracking-[-0.035em]">
              <span className="text-white">Study more.</span>
              <br />
              <span className="text-emerald-400">Scroll less.</span>
            </h1>
            <p className="mt-6 text-lg md:text-xl text-white/65 max-w-xl mx-auto leading-relaxed">
              The free focus app for students on Windows. Block distractions, practise from your PDFs, keep every file that matters.
            </p>
            <div className="mt-9 flex flex-col sm:flex-row items-center justify-center gap-3">
              <GetButton large />
              <a
                href="#features"
                className="inline-flex items-center gap-2 px-6 py-4 rounded-full text-base font-medium text-white/85 border border-white/15 hover:bg-white/[0.06] transition-colors"
              >
                See what&apos;s inside
              </a>
            </div>
            <div className="mt-9 flex items-center justify-center gap-8">
              <LaurelBadge top="Forever" big="100% Free" bottom="no trial, no card" />
              <LaurelBadge top="Your data" big="Zero" bottom="telemetry" />
            </div>
          </motion.div>
        </section>

        {/* ── EXAMS ───────────────────────────────────────────────────── */}
        <section className="relative pt-10 pb-20 md:pb-28">
          <ExamEmblems />
        </section>

        {/* ── STATEMENT ───────────────────────────────────────────────── */}
        <section className="relative py-24 md:py-36 overflow-hidden">
          <div className="container mx-auto px-6 max-w-6xl text-center">
            <motion.div {...reveal}>
              <Display top="Block the apps that eat your evenings." bottom="Give the hours back to study." className="max-w-4xl mx-auto" />
            </motion.div>

            <motion.div {...reveal} className="relative mt-16 md:mt-24 mx-auto max-w-5xl">
              <div className="absolute -inset-x-10 -top-10 h-72 bg-emerald-500/20 blur-[120px] rounded-full pointer-events-none" />
              <div className="relative rounded-[22px] overflow-hidden border border-white/10 shadow-[0_40px_120px_-30px_rgba(16,185,129,0.35)] [transform:perspective(1600px)_rotateX(8deg)]">
                <Image src="/images/app/solve-dark.png" width={2880} height={1688} alt="Notch Solve view" className="w-full h-auto" priority sizes="(max-width: 1024px) 100vw, 1000px" />
              </div>
              <motion.div
                initial={{ opacity: 0, x: -30 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ delay: 0.4, duration: 0.7, ease }}
                className="hidden md:flex absolute -left-8 top-[18%] items-center gap-3 px-4 py-3 rounded-2xl bg-black/70 border border-white/10 backdrop-blur-xl"
              >
                <span className="w-10 h-10 rounded-xl bg-rose-500/15 text-rose-400 grid place-items-center"><Lock className="w-[18px] h-[18px]" /></span>
                <div className="text-left">
                  <p className="text-sm font-semibold">Instagram blocked</p>
                  <p className="text-xs text-white/50">Focus session · 42 min left</p>
                </div>
              </motion.div>
              <motion.div
                initial={{ opacity: 0, x: 30 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ delay: 0.6, duration: 0.7, ease }}
                className="hidden md:flex absolute -right-8 bottom-[16%] items-center gap-3 px-4 py-3 rounded-2xl bg-black/70 border border-white/10 backdrop-blur-xl"
              >
                <span className="w-10 h-10 rounded-xl bg-emerald-500/15 text-emerald-400 grid place-items-center text-lg">✓</span>
                <div className="text-left">
                  <p className="text-sm font-semibold">Q4 solved</p>
                  <p className="text-xs text-white/50">Attempt #2 works · error noted</p>
                </div>
              </motion.div>
            </motion.div>
          </div>
        </section>

        {/* ── HOW ─────────────────────────────────────────────────────── */}
        <section id="features" className="scroll-mt-24 pt-16 md:pt-24">
          <motion.div {...reveal} className="text-center px-6">
            <Display top="Here's how Notch helps you" bottom="study without the noise" />
          </motion.div>

          <div className="mt-20 md:mt-32 space-y-28 md:space-y-44 overflow-x-clip">
            {FEATURES.map((f, i) => {
              const right = i % 2 === 0
              return (
                <motion.div
                  key={f.tag}
                  id={f.id}
                  {...reveal}
                  className="scroll-mt-28 relative mx-auto max-w-[1400px] px-6 md:px-12 grid md:grid-cols-12 gap-10 md:gap-6 items-center"
                >
                  <div className={`md:col-span-5 ${right ? "md:order-1" : "md:order-2 md:pl-10"} space-y-5`}>
                    <div className="flex items-center gap-2">
                      <Pill>{f.tag}</Pill>
                      {f.isNew && <span className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">New</span>}
                    </div>
                    <h3 className="text-[34px] md:text-[44px] leading-[1.08] font-semibold tracking-[-0.025em]">{f.title}</h3>
                    <p className="text-[17px] text-white/55 leading-relaxed max-w-md">{f.body}</p>
                  </div>
                  <div className={`md:col-span-7 ${right ? "md:order-2" : "md:order-1"}`}>
                    <div
                      className={`relative rounded-[20px] overflow-hidden border border-white/10 shadow-[0_30px_100px_-30px_rgba(16,185,129,0.3)] md:w-[125%] ${
                        right ? "" : "md:-ml-[25%]"
                      }`}
                    >
                      <Image src={f.src} width={f.w} height={f.h} alt={f.alt} className="w-full h-auto" sizes="(max-width: 768px) 100vw, 900px" />
                    </div>
                  </div>
                </motion.div>
              )
            })}
          </div>
        </section>

        {/* ── SMALLER THINGS ──────────────────────────────────────────── */}
        <section className="py-28 md:py-40">
          <div className="container mx-auto px-6 max-w-6xl">
            <motion.div {...reveal} className="text-center mb-16">
              <Display top="And the small things" bottom="that add up" />
            </motion.div>
            <div className="grid md:grid-cols-3 gap-5">
              {[
                ["Focus sounds", "Rain, ocean, fireplace and brown noise play inside Notch. No YouTube, so no recommended videos.", "/images/app/focus-sounds-dark.png", 704, 968],
                ["App Timer", "One hour of games a day, then it closes. Give any app or site a daily limit.", "/images/app/app-timer-dark.png", 1440, 844],
                ["SleepGuard", "Fell asleep mid-lecture? Notch notices, warns you, then sleeps or locks the PC.", "/images/app/sleepguard-dark.png", 1440, 844],
              ].map(([t, d, src, w, h]) => (
                <motion.div key={t as string} {...reveal} className="rounded-[24px] p-7 bg-white/[0.03] border border-white/[0.08] flex flex-col">
                  <Pill>{t as string}</Pill>
                  <p className="mt-4 text-[16px] text-white/60 leading-relaxed">{d as string}</p>
                  <div className="mt-6 rounded-xl overflow-hidden border border-white/10 mt-auto">
                    <Image src={src as string} width={w as number} height={h as number} alt={`Notch ${t}`} className="w-full h-56 object-cover object-top" sizes="400px" />
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* ── HONEST NUMBERS ──────────────────────────────────────────── */}
        <section className="pb-28 md:pb-36">
          <div className="container mx-auto px-6 max-w-5xl">
            <motion.div {...reveal} className="grid grid-cols-2 md:grid-cols-4 gap-px rounded-[24px] overflow-hidden border border-white/10 bg-white/10">
              {[
                ["₹0", "Free. No trial, no card."],
                ["0", "Telemetry. Nothing leaves your PC."],
                ["500+", "Automated tests before every release."],
                ["100%", "Offline. No account, no cloud."],
              ].map(([big, small]) => (
                <div key={big} className="bg-black p-7 md:p-9">
                  <p className="text-4xl md:text-5xl font-semibold tracking-tight">{big}</p>
                  <p className="mt-2 text-sm text-white/50 leading-snug">{small}</p>
                </div>
              ))}
            </motion.div>
          </div>
        </section>

        {/* ── PRIVACY ─────────────────────────────────────────────────── */}
        <section id="privacy" className="scroll-mt-24 py-24 md:py-32 border-t border-white/[0.06]">
          <div className="container mx-auto px-6 max-w-5xl">
            <motion.div {...reveal} className="text-center mb-14">
              <Display top="What you do on your PC" bottom="stays on your PC" />
            </motion.div>
            <div className="grid md:grid-cols-3 gap-5">
              {[
                [HardDrive, "Stored locally", "Screen time, sessions, questions and saved files live on your PC, not in a cloud account."],
                [EyeOff, "Zero telemetry", "The app sends no analytics. Optional update checks only ask GitHub for new versions."],
                [ShieldCheck, "Safe by default", "Windows system processes can never be blocked, so focus sessions can't break your PC."],
              ].map(([Icon, t, d]) => {
                const I = Icon as React.ComponentType<{ className?: string }>
                return (
                  <motion.div {...reveal} key={t as string} className="rounded-[24px] p-7 bg-white/[0.03] border border-white/[0.08] space-y-3">
                    <I className="w-6 h-6 text-emerald-400" />
                    <h3 className="text-lg font-semibold">{t as string}</h3>
                    <p className="text-sm text-white/55 leading-relaxed">{d as string}</p>
                  </motion.div>
                )
              })}
            </div>
            <p className="mt-8 text-xs text-white/35 text-center max-w-3xl mx-auto leading-relaxed">
              The local database isn&apos;t encrypted, so protect your Windows account. This website uses Vercel Analytics for page visits, separate from the desktop app.
            </p>
          </div>
        </section>

        {/* ── BUILT IN THE OPEN ───────────────────────────────────────── */}
        <section className="py-24 md:py-28 border-t border-white/[0.06]">
          <div className="container mx-auto px-6 max-w-5xl">
            <motion.div {...reveal} className="rounded-[28px] p-8 md:p-12 bg-white/[0.03] border border-white/[0.08] grid md:grid-cols-5 gap-8 items-center">
              <div className="md:col-span-3 space-y-4">
                <Pill>Built by a student</Pill>
                <h2 className="text-3xl md:text-4xl font-semibold tracking-tight leading-tight">Made for my own exams first. Shared in the open.</h2>
                <p className="text-white/55 leading-relaxed">
                  Notch started as a way to stop losing evenings to games and reels before exams. The code is public, every release is tested, and new features come from what students ask for.
                </p>
              </div>
              <div className="md:col-span-2 flex flex-col gap-3">
                {[
                  [Code, "View the code", siteConfig.links.github, true],
                  [FlaskConical, "Request a feature", siteConfig.links.requestFeature, false],
                  [Bug, "Report a bug", siteConfig.links.reportBug, false],
                ].map(([Icon, label, href, ext]) => {
                  const I = Icon as React.ComponentType<{ className?: string }>
                  return (
                    <a
                      key={label as string}
                      href={href as string}
                      {...(ext ? { target: "_blank", rel: "noopener noreferrer" } : {})}
                      className="inline-flex items-center justify-between gap-3 px-5 py-4 rounded-2xl border border-white/10 hover:border-emerald-400/40 transition-colors"
                    >
                      <span className="inline-flex items-center gap-3 font-medium"><I className="w-5 h-5" /> {label as string}</span>
                      <ArrowRight className="w-4 h-4 text-white/50" />
                    </a>
                  )
                })}
              </div>
            </motion.div>
          </div>
        </section>

        {/* ── FAQ ─────────────────────────────────────────────────────── */}
        <section id="faq" className="scroll-mt-24 py-24 md:py-32 border-t border-white/[0.06]">
          <div className="container mx-auto px-6 max-w-3xl">
            <motion.div {...reveal} className="text-center mb-12">
              <Display top="Questions," bottom="answered" />
            </motion.div>
            <div className="divide-y divide-white/[0.08] border-y border-white/[0.08]">
              {[
                ["Is Notch really free?", "Yes. Every feature on this page is free to download and use. There's no trial and no card."],
                ["Does it work on Mac, Android or iPhone?", "Not yet. Notch is a Windows app for Windows 10 and 11 (64-bit)."],
                ["Will Focus Mode close my other apps?", "Only the ones you chose to block, and only while a session is running. Windows system processes are always protected."],
                ["Which PDFs work for question detection?", "PDFs with real text: question banks, lab manuals and exported notes. Scanned photos of pages have no text to read, but you can still select text and add questions yourself."],
                ["Do I need an account or internet?", "No. Notch works fully offline. The only network request is the optional check for updates on GitHub."],
                ["Where is my data stored?", "In a local database on your PC. Nothing is uploaded or synced. The database isn't encrypted, so keep your Windows account protected."],
              ].map(([q, a]) => (
                <details key={q} className="group py-6">
                  <summary className="cursor-pointer list-none flex items-center justify-between gap-4 text-lg font-medium">
                    {q}
                    <span className="w-8 h-8 shrink-0 rounded-full border border-white/15 grid place-items-center text-emerald-400 transition-transform group-open:rotate-45" aria-hidden="true">+</span>
                  </summary>
                  <p className="mt-3 pr-12 text-[15px] text-white/55 leading-relaxed">{a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        {/* ── FINAL CTA ───────────────────────────────────────────────── */}
        <section className="relative py-32 md:py-44 overflow-hidden text-center">
          <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-[900px] h-[420px] rounded-full bg-emerald-500/15 blur-[140px] pointer-events-none" />
          <motion.div {...reveal} className="relative px-6 space-y-8">
            <Image src="/notch-logo.png" alt="" width={64} height={64} className="mx-auto" />
            <Display top="Your next exam deserves" bottom="your full attention" />
            <p className="text-white/55">Free for Windows 10 and 11. No account, no sign-up, no cloud.</p>
            <div className="flex flex-col items-center gap-3">
              <GetButton large />
              <span className="text-[13px] text-white/40">v{siteConfig.version} · 64-bit installer</span>
            </div>
          </motion.div>
        </section>
      </main>
    </div>
  )
}
