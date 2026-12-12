"use client"
import Image from "next/image"
import { motion } from "framer-motion"
import { siteConfig } from "@/config/site"
import { AppWindow } from "@/components/ui/app-window"
import {
  ArrowRight,
  BookOpen,
  Bug,
  CheckCircle2,
  CloudRain,
  Download,
  EyeOff,
  FileSearch,
  FileText,
  FlaskConical,
  Code,
  HardDrive,
  Hourglass,
  Lock,
  Moon,
  PenLine,
  ShieldCheck,
  Sparkles,
  Timer,
  WifiOff,
} from "lucide-react"

const EXAMS = [
  "JEE", "NEET", "GATE", "CAT", "UPSC", "CA", "Board exams", "Semester exams",
  "Placements", "GSoC", "Lab exams", "Coding interviews",
]

const reveal = {
  initial: { opacity: 0, y: 24 },
  whileInView: { opacity: 1, y: 0 },
  viewport: { once: true, margin: "-80px" },
  transition: { duration: 0.6, ease: [0.16, 1, 0.3, 1] as const },
}

function DownloadButton({ size = "lg" }: { size?: "lg" | "md" }) {
  return (
    <a
      href="/api/download"
      title={`Download Notch v${siteConfig.version} for Windows`}
      className={`group inline-flex items-center gap-2.5 rounded-full font-semibold bg-nyw-emerald text-[#04130d] hover:bg-emerald-400 transition-all duration-200 shadow-[0_10px_40px_-10px_rgba(16,185,129,0.7)] ${
        size === "lg" ? "px-7 py-3.5 text-[15px]" : "px-5 py-2.5 text-sm"
      }`}
    >
      <Download className="w-[18px] h-[18px] transition-transform duration-200 group-hover:-translate-y-0.5" />
      Download for Windows
    </a>
  )
}

function SectionHeading({ eyebrow, title, sub }: { eyebrow: string; title: React.ReactNode; sub?: string }) {
  return (
    <motion.div {...reveal} className="text-center max-w-2xl mx-auto mb-14 space-y-4">
      <span className="inline-block text-[11px] font-semibold tracking-[0.22em] uppercase text-nyw-emerald">
        {eyebrow}
      </span>
      <h2 className="text-3xl md:text-5xl font-bold tracking-tight leading-[1.08] text-slate-900 dark:text-foreground">
        {title}
      </h2>
      {sub && <p className="text-base md:text-lg text-slate-600 dark:text-foreground/65 leading-relaxed">{sub}</p>}
    </motion.div>
  )
}

type Feature = {
  id?: string
  tag: string
  icon: React.ComponentType<{ className?: string }>
  title: string
  body: string
  points: string[]
  image: { src: string; w: number; h: number; alt: string }
  isNew?: boolean
}

const FEATURES: Feature[] = [
  {
    tag: "Focus Mode",
    icon: Lock,
    title: "Make distractions physically unavailable.",
    body: "Start a session and the apps and sites you chose simply won't open until it ends. No browser extension to switch off, no endless “just five more minutes”.",
    points: ["Blocks apps and websites across every browser", "Study preset, or pick your own list", "Optional PIN lock for strict sessions"],
    image: { src: "/images/app/focus-dark.png", w: 1440, h: 844, alt: "Notch Focus Mode with apps and websites to block" },
  },
  {
    id: "study",
    tag: "Question detection",
    icon: FileSearch,
    title: "Upload a question bank. Get a practice list.",
    body: "Drop in a lab manual or previous-year paper. Notch reads the PDF, finds every numbered question — Q1, 2), Question 3, Unit 2 restarts — and lets you add them in one click.",
    points: ["Each question linked to its page", "Repeating headers and footers ignored", "Crisp reader with search, highlights and bookmarks"],
    image: { src: "/images/app/pdf-reader-dark.png", w: 2880, h: 1688, alt: "Notch PDF reader showing 8 questions found in a question bank" },
    isNew: true,
  },
  {
    tag: "Solve",
    icon: CheckCircle2,
    title: "Every attempt. Every error. Every fix.",
    body: "Each question gets its own space. Save attempt #1, note the compile error and how you fixed it, then mark the version that works as final. Before the exam, you can see exactly what tripped you up.",
    points: ["Result per attempt: compile error, crashed, wrong output, works", "Compare any attempt with the one before", "Progress across the whole question set"],
    image: { src: "/images/app/solve-dark.png", w: 2880, h: 1688, alt: "Notch Solve view with an attempt timeline, errors faced and fixes" },
    isNew: true,
  },
]

export default function Home() {
  return (
    <div className="flex flex-col min-h-screen bg-background text-foreground">
      <main className="flex-1">
        {/* ── HERO ─────────────────────────────────────────────────────── */}
        <section className="relative pt-32 md:pt-40 pb-10 overflow-hidden">
          <div className="absolute inset-0 hero-grid pointer-events-none -z-10" />
          <div className="absolute top-24 left-1/2 -translate-x-1/2 w-[900px] h-[500px] rounded-full bg-gradient-to-tr from-nyw-emerald/20 via-emerald-500/5 to-nyw-amber/10 blur-[120px] pointer-events-none -z-10" />

          <div className="container mx-auto px-6 max-w-5xl text-center">
            <motion.div
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, ease: [0.16, 1, 0.3, 1] }}
              className="space-y-7"
            >
              <a
                href="#study"
                className="inline-flex items-center gap-2 pl-1.5 pr-3.5 py-1 rounded-full border border-slate-200 dark:border-white/10 bg-white/70 dark:bg-white/[0.04] backdrop-blur text-xs text-slate-700 dark:text-foreground/80 hover:border-nyw-emerald/40 transition-colors"
              >
                <span className="px-2 py-0.5 rounded-full bg-nyw-emerald/15 text-nyw-emerald font-semibold">New</span>
                Turn question-bank PDFs into a practice list
                <ArrowRight className="w-3.5 h-3.5" />
              </a>

              <h1 className="text-[44px] leading-[1.02] sm:text-7xl md:text-[88px] font-bold tracking-[-0.035em] text-slate-900 dark:text-foreground">
                Study more.
                <br />
                <span className="text-gradient">Scroll less.</span>
              </h1>

              <p className="text-lg md:text-xl text-slate-600 dark:text-foreground/70 max-w-2xl mx-auto leading-relaxed">
                Notch is the free focus app for students on Windows. It blocks what pulls you away,
                turns your PDFs into questions you can actually practise, and shows where every hour went.
              </p>

              <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-1">
                <DownloadButton />
                <a
                  href="#features"
                  className="inline-flex items-center gap-2 px-6 py-3.5 rounded-full text-[15px] font-semibold text-slate-800 dark:text-foreground/85 border border-slate-300 dark:border-white/12 hover:bg-slate-100 dark:hover:bg-white/[0.05] transition-colors"
                >
                  See what&apos;s inside
                </a>
              </div>

              <ul className="flex flex-wrap items-center justify-center gap-x-6 gap-y-2 text-[13px] text-slate-600 dark:text-foreground/60">
                {[
                  [Sparkles, "Free"],
                  [ShieldCheck, "No account"],
                  [WifiOff, "Works offline"],
                  [HardDrive, "Data stays on your PC"],
                ].map(([Icon, label]) => {
                  const I = Icon as React.ComponentType<{ className?: string }>
                  return (
                    <li key={label as string} className="inline-flex items-center gap-1.5">
                      <I className="w-4 h-4 text-nyw-emerald" />
                      {label as string}
                    </li>
                  )
                })}
              </ul>
            </motion.div>
          </div>

          {/* Exam marquee */}
          <div className="mt-12 text-center">
            <p className="text-[11px] uppercase tracking-[0.22em] text-slate-500 dark:text-foreground/45 mb-4">
              Made for students preparing for
            </p>
            <div className="marquee-mask overflow-hidden max-w-4xl mx-auto">
              <div className="marquee-track gap-3">
                {[...EXAMS, ...EXAMS].map((e, i) => (
                  <span
                    key={i}
                    aria-hidden={i >= EXAMS.length}
                    className="shrink-0 px-4 py-1.5 rounded-full text-sm font-medium border border-slate-200 dark:border-white/10 bg-white/60 dark:bg-white/[0.03] text-slate-700 dark:text-foreground/75"
                  >
                    {e}
                  </span>
                ))}
              </div>
            </div>
          </div>

          {/* Hero product shot */}
          <div className="container mx-auto px-4 md:px-6 max-w-6xl mt-16 relative">
            <motion.div
              initial={{ opacity: 0, y: 40, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              transition={{ duration: 0.9, delay: 0.15, ease: [0.16, 1, 0.3, 1] }}
            >
              <AppWindow
                src="/images/app/solve-dark.png"
                width={2880}
                height={1688}
                alt="Notch Solve view: a question, two attempts, the compile error faced and how it was fixed"
                title="Notch — PPS · Solve"
                priority
              />
            </motion.div>

            <motion.div
              initial={{ opacity: 0, x: -20 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 0.8, duration: 0.6 }}
              className="hidden lg:flex absolute -left-6 top-[22%] items-center gap-3 px-4 py-3 rounded-2xl glass-island"
            >
              <span className="w-9 h-9 rounded-xl bg-rose-500/15 text-rose-400 grid place-items-center">
                <Lock className="w-4 h-4" />
              </span>
              <div className="text-left">
                <p className="text-sm font-semibold text-foreground">Instagram blocked</p>
                <p className="text-xs text-foreground/55">Focus session · 42 min left</p>
              </div>
            </motion.div>

            <motion.div
              initial={{ opacity: 0, x: 20 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 1, duration: 0.6 }}
              className="hidden lg:flex absolute -right-6 bottom-[18%] items-center gap-3 px-4 py-3 rounded-2xl glass-island"
            >
              <span className="w-9 h-9 rounded-xl bg-nyw-emerald/15 text-nyw-emerald grid place-items-center">
                <CheckCircle2 className="w-4 h-4" />
              </span>
              <div className="text-left">
                <p className="text-sm font-semibold text-foreground">Q4 solved</p>
                <p className="text-xs text-foreground/55">Attempt #2 works · error noted</p>
              </div>
            </motion.div>
          </div>
        </section>

        {/* ── HONEST NUMBERS ──────────────────────────────────────────── */}
        <section className="py-16 md:py-20">
          <div className="container mx-auto px-6 max-w-5xl">
            <motion.div {...reveal} className="grid grid-cols-2 md:grid-cols-4 gap-px rounded-3xl overflow-hidden border border-slate-200 dark:border-white/10 bg-slate-200 dark:bg-white/10">
              {[
                ["₹0", "Free to use. No trial, no card."],
                ["0", "Telemetry. Your activity never leaves your PC."],
                ["500+", "Automated tests run before every release."],
                ["100%", "Offline. No account, no cloud sync."],
              ].map(([big, small]) => (
                <div key={big} className="bg-background p-6 md:p-8 text-left">
                  <p className="text-3xl md:text-4xl font-bold tracking-tight text-slate-900 dark:text-foreground">{big}</p>
                  <p className="mt-2 text-sm text-slate-600 dark:text-foreground/60 leading-snug">{small}</p>
                </div>
              ))}
            </motion.div>
          </div>
        </section>

        {/* ── FEATURES ────────────────────────────────────────────────── */}
        <section id="features" className="scroll-mt-24 py-20 md:py-28">
          <div className="container mx-auto px-6 max-w-6xl">
            <SectionHeading
              eyebrow="Everything a study day needs"
              title={<>Fewer apps open.<br />More work done.</>}
              sub="Notch puts blocking, practice and your study material in one calm place, so you stop switching between ten tabs to get through one chapter."
            />

            <div className="space-y-24 md:space-y-32">
              {FEATURES.map((f, i) => (
                <motion.div
                  key={f.title}
                  id={f.id}
                  {...reveal}
                  className="scroll-mt-28 grid lg:grid-cols-12 gap-10 lg:gap-14 items-center"
                >
                  <div className={`lg:col-span-5 space-y-5 text-left ${i % 2 ? "lg:order-2" : ""}`}>
                    <div className="flex items-center gap-2.5">
                      <span className="w-9 h-9 rounded-xl bg-nyw-emerald/12 text-nyw-emerald grid place-items-center border border-nyw-emerald/20">
                        <f.icon className="w-[18px] h-[18px]" />
                      </span>
                      <span className="text-sm font-semibold text-nyw-emerald">{f.tag}</span>
                      {f.isNew && (
                        <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-nyw-amber/15 text-nyw-amber">
                          New
                        </span>
                      )}
                    </div>
                    <h3 className="text-3xl md:text-4xl font-bold tracking-tight leading-[1.1] text-slate-900 dark:text-foreground">
                      {f.title}
                    </h3>
                    <p className="text-base md:text-[17px] text-slate-600 dark:text-foreground/65 leading-relaxed">{f.body}</p>
                    <ul className="space-y-2.5 pt-1">
                      {f.points.map((p) => (
                        <li key={p} className="flex items-start gap-2.5 text-[15px] text-slate-700 dark:text-foreground/80">
                          <CheckCircle2 className="w-[18px] h-[18px] mt-0.5 shrink-0 text-nyw-emerald" />
                          {p}
                        </li>
                      ))}
                    </ul>
                  </div>
                  <div className={`lg:col-span-7 ${i % 2 ? "lg:order-1" : ""}`}>
                    <AppWindow src={f.image.src} width={f.image.w} height={f.image.h} alt={f.image.alt} sizes="(max-width: 1024px) 100vw, 700px" />
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* ── BENTO: rough book, sounds, timers, sleepguard ───────────── */}
        <section className="py-20 md:py-28 border-t border-slate-200 dark:border-white/[0.06]">
          <div className="container mx-auto px-6 max-w-6xl">
            <SectionHeading
              eyebrow="The small things that add up"
              title={<>Built for the way<br />students actually work.</>}
            />
            <div className="grid md:grid-cols-6 gap-5">
              <motion.div {...reveal} className="md:col-span-4 rounded-3xl glass-card p-6 md:p-8 overflow-hidden">
                <div className="flex items-center gap-2 text-nyw-emerald text-sm font-semibold"><PenLine className="w-4 h-4" /> Rough book</div>
                <h3 className="mt-3 text-2xl font-bold tracking-tight text-slate-900 dark:text-foreground">Scribble it out, right next to the question.</h3>
                <p className="mt-2 text-slate-600 dark:text-foreground/65">Pen, marker, eraser, shapes, text and LaTeX maths, with a page for every question. Saved automatically.</p>
                <div className="mt-6 rounded-xl overflow-hidden border border-white/10">
                  <Image src="/images/app/rough-book-dark.png" width={2880} height={1688} alt="Notch rough book with pen strokes and shapes" className="w-full h-auto" sizes="(max-width: 768px) 100vw, 700px" />
                </div>
              </motion.div>

              <motion.div {...reveal} className="md:col-span-2 rounded-3xl glass-card p-6 md:p-8 flex flex-col">
                <div className="flex items-center gap-2 text-nyw-emerald text-sm font-semibold"><CloudRain className="w-4 h-4" /> Focus sounds <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-nyw-amber/15 text-nyw-amber">New</span></div>
                <h3 className="mt-3 text-2xl font-bold tracking-tight text-slate-900 dark:text-foreground">Rain on. Feed off.</h3>
                <p className="mt-2 text-slate-600 dark:text-foreground/65">Rain, ocean, fireplace and brown noise play inside Notch. No YouTube, so no recommended videos.</p>
                <div className="mt-6 mx-auto w-full max-w-[280px] rounded-2xl overflow-hidden border border-white/10">
                  <Image src="/images/app/focus-sounds-dark.png" width={704} height={968} alt="Notch focus sounds panel" className="w-full h-auto" />
                </div>
              </motion.div>

              <motion.div {...reveal} className="md:col-span-3 rounded-3xl glass-card p-6 md:p-8">
                <div className="flex items-center gap-2 text-nyw-emerald text-sm font-semibold"><Hourglass className="w-4 h-4" /> App Timer &amp; daily budgets</div>
                <h3 className="mt-3 text-2xl font-bold tracking-tight text-slate-900 dark:text-foreground">One hour of games. Then it&apos;s done.</h3>
                <p className="mt-2 text-slate-600 dark:text-foreground/65">Give any app or site a daily limit. Notch counts down and closes it when time&apos;s up.</p>
                <div className="mt-6 rounded-xl overflow-hidden border border-white/10">
                  <Image src="/images/app/app-timer-dark.png" width={1440} height={844} alt="Notch App Timer with daily limits" className="w-full h-auto" sizes="(max-width: 768px) 100vw, 520px" />
                </div>
              </motion.div>

              <motion.div {...reveal} className="md:col-span-3 rounded-3xl glass-card p-6 md:p-8">
                <div className="flex items-center gap-2 text-nyw-emerald text-sm font-semibold"><Moon className="w-4 h-4" /> SleepGuard</div>
                <h3 className="mt-3 text-2xl font-bold tracking-tight text-slate-900 dark:text-foreground">Fell asleep mid-lecture? Your PC won&apos;t.</h3>
                <p className="mt-2 text-slate-600 dark:text-foreground/65">When you&apos;ve stopped using the PC, Notch warns you, then sleeps or locks it so videos don&apos;t play all night.</p>
                <div className="mt-6 rounded-xl overflow-hidden border border-white/10">
                  <Image src="/images/app/sleepguard-dark.png" width={1440} height={844} alt="Notch SleepGuard settings" className="w-full h-auto" sizes="(max-width: 768px) 100vw, 520px" />
                </div>
              </motion.div>
            </div>
          </div>
        </section>

        {/* ── LIBRARY ─────────────────────────────────────────────────── */}
        <section id="library" className="scroll-mt-24 py-20 md:py-28 border-t border-slate-200 dark:border-white/[0.06]">
          <div className="container mx-auto px-6 max-w-6xl grid lg:grid-cols-12 gap-12 items-center">
            <motion.div {...reveal} className="lg:col-span-5 space-y-5">
              <div className="flex items-center gap-2.5">
                <span className="w-9 h-9 rounded-xl bg-nyw-emerald/12 text-nyw-emerald grid place-items-center border border-nyw-emerald/20">
                  <BookOpen className="w-[18px] h-[18px]" />
                </span>
                <span className="text-sm font-semibold text-nyw-emerald">Library</span>
                <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-full bg-nyw-amber/15 text-nyw-amber">New</span>
              </div>
              <h2 className="text-3xl md:text-5xl font-bold tracking-tight leading-[1.08] text-slate-900 dark:text-foreground">
                Your important files.<br />Found by what&apos;s inside.
              </h2>
              <p className="text-base md:text-lg text-slate-600 dark:text-foreground/65 leading-relaxed">
                Proposals, offer letters, certificates, slides. Keep them in collections like “GSoC” or
                “Internships”. Search for a word and Notch finds the document that contains it, even inside .docx and PDF files.
              </p>
              <ul className="space-y-2.5">
                {["Safe copy kept even if the original moves", "Tags, notes and pins for deadlines", "Links and quick notes live alongside files"].map((p) => (
                  <li key={p} className="flex items-start gap-2.5 text-[15px] text-slate-700 dark:text-foreground/80">
                    <FileText className="w-[18px] h-[18px] mt-0.5 shrink-0 text-nyw-emerald" />
                    {p}
                  </li>
                ))}
              </ul>
            </motion.div>
            <motion.div {...reveal} className="lg:col-span-7">
              <AppWindow src="/images/app/library-dark.png" width={2880} height={1688} alt="Notch Library with a GSoC collection of documents, a link and a note" title="Notch — Library" sizes="(max-width: 1024px) 100vw, 700px" />
            </motion.div>
          </div>
        </section>

        {/* ── PRIVACY ─────────────────────────────────────────────────── */}
        <section id="privacy" className="scroll-mt-24 py-20 md:py-28 border-t border-slate-200 dark:border-white/[0.06]">
          <div className="container mx-auto px-6 max-w-5xl">
            <SectionHeading
              eyebrow="Private by design"
              title={<>What you do on your PC<br />stays on your PC.</>}
              sub="Notch keeps your activity, study history and Library in a database on your own computer. There's nothing to sign up for and nothing uploaded."
            />
            <div className="grid md:grid-cols-3 gap-5">
              {[
                [HardDrive, "Stored locally", "Screen time, focus sessions, questions and saved files live on your PC, not in a cloud account."],
                [EyeOff, "Zero telemetry", "The app sends no analytics. If you turn on update checks, it asks GitHub's public releases page for new versions."],
                [ShieldCheck, "Safe by default", "Windows system processes can never be blocked, so focus sessions can't break your PC."],
              ].map(([Icon, t, d]) => {
                const I = Icon as React.ComponentType<{ className?: string }>
                return (
                  <motion.div {...reveal} key={t as string} className="rounded-3xl glass-card p-7 space-y-3">
                    <I className="w-6 h-6 text-nyw-emerald" />
                    <h3 className="text-lg font-bold text-slate-900 dark:text-foreground">{t as string}</h3>
                    <p className="text-sm text-slate-600 dark:text-foreground/65 leading-relaxed">{d as string}</p>
                  </motion.div>
                )
              })}
            </div>
            <p className="mt-8 text-xs text-slate-500 dark:text-foreground/45 text-center max-w-3xl mx-auto leading-relaxed">
              The local database isn&apos;t encrypted, so protect your Windows account. This website uses Vercel Analytics for page visits, which is separate from the desktop app.
            </p>
          </div>
        </section>

        {/* ── BUILT IN THE OPEN ───────────────────────────────────────── */}
        <section className="py-20 md:py-24 border-t border-slate-200 dark:border-white/[0.06]">
          <div className="container mx-auto px-6 max-w-5xl">
            <motion.div {...reveal} className="rounded-3xl glass-card p-8 md:p-12 grid md:grid-cols-5 gap-8 items-center">
              <div className="md:col-span-3 space-y-4 text-left">
                <span className="text-[11px] font-semibold tracking-[0.22em] uppercase text-nyw-amber">Built by a student</span>
                <h2 className="text-3xl md:text-4xl font-bold tracking-tight text-slate-900 dark:text-foreground leading-tight">
                  Made for my own exams first. Shared in the open.
                </h2>
                <p className="text-slate-600 dark:text-foreground/65 leading-relaxed">
                  Notch started as a tool to stop losing evenings to games and reels before exams. The code is public on GitHub,
                  every release is tested, and features come from what students actually ask for.
                </p>
              </div>
              <div className="md:col-span-2 flex flex-col gap-3">
                <a href={siteConfig.links.github} target="_blank" rel="noopener noreferrer" className="inline-flex items-center justify-between gap-3 px-5 py-4 rounded-2xl border border-slate-200 dark:border-white/10 hover:border-nyw-emerald/40 transition-colors text-slate-800 dark:text-foreground">
                  <span className="inline-flex items-center gap-3 font-semibold"><Code className="w-5 h-5" /> View the code</span>
                  <ArrowRight className="w-4 h-4" />
                </a>
                <a href={siteConfig.links.requestFeature} className="inline-flex items-center justify-between gap-3 px-5 py-4 rounded-2xl border border-slate-200 dark:border-white/10 hover:border-nyw-emerald/40 transition-colors text-slate-800 dark:text-foreground">
                  <span className="inline-flex items-center gap-3 font-semibold"><FlaskConical className="w-5 h-5" /> Request a feature</span>
                  <ArrowRight className="w-4 h-4" />
                </a>
                <a href={siteConfig.links.reportBug} className="inline-flex items-center justify-between gap-3 px-5 py-4 rounded-2xl border border-slate-200 dark:border-white/10 hover:border-nyw-emerald/40 transition-colors text-slate-800 dark:text-foreground">
                  <span className="inline-flex items-center gap-3 font-semibold"><Bug className="w-5 h-5" /> Report a bug</span>
                  <ArrowRight className="w-4 h-4" />
                </a>
              </div>
            </motion.div>
          </div>
        </section>

        {/* ── FAQ ─────────────────────────────────────────────────────── */}
        <section id="faq" className="scroll-mt-24 py-20 md:py-28 border-t border-slate-200 dark:border-white/[0.06]">
          <div className="container mx-auto px-6 max-w-3xl">
            <SectionHeading eyebrow="Questions, answered" title="Before you download." />
            <div className="divide-y divide-slate-200 dark:divide-white/[0.08] border-y border-slate-200 dark:border-white/[0.08]">
              {[
                ["Is Notch really free?", "Yes. Every feature on this page is free to download and use. There's no trial and no card."],
                ["Does it work on Mac, Android or iPhone?", "Not yet. Notch is a Windows app for Windows 10 and 11 (64-bit)."],
                ["Will Focus Mode close my other apps?", "Only the ones you chose to block, and only while a session is running. Windows system processes are always protected."],
                ["Which PDFs work for question detection?", "PDFs with real text: question banks, lab manuals and exported notes. Scanned photos of pages have no text to read, but you can still select text and add questions yourself."],
                ["Do I need an account or internet?", "No. Notch works fully offline. The only network request is the optional check for updates on GitHub."],
                ["Where is my data stored?", "In a local database on your PC. Nothing is uploaded or synced. The database isn't encrypted, so keep your Windows account protected."],
              ].map(([q, a]) => (
                <details key={q} className="group py-5">
                  <summary className="cursor-pointer list-none flex items-center justify-between gap-4 text-base md:text-lg font-semibold text-slate-900 dark:text-foreground">
                    {q}
                    <span className="w-7 h-7 shrink-0 rounded-full border border-slate-300 dark:border-white/15 grid place-items-center text-nyw-emerald transition-transform group-open:rotate-45" aria-hidden="true">+</span>
                  </summary>
                  <p className="mt-3 pr-10 text-[15px] text-slate-600 dark:text-foreground/65 leading-relaxed">{a}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        {/* ── FINAL CTA ───────────────────────────────────────────────── */}
        <section className="py-20 md:py-28">
          <div className="container mx-auto px-6 max-w-5xl">
            <motion.div
              {...reveal}
              className="relative overflow-hidden rounded-[32px] border border-nyw-emerald/25 bg-gradient-to-br from-emerald-950/70 via-[#0b1310] to-[#120e05] p-10 md:p-16 text-center"
            >
              <div className="absolute -top-24 left-1/2 -translate-x-1/2 w-[600px] h-[300px] rounded-full bg-nyw-emerald/25 blur-[100px] pointer-events-none" />
              <div className="relative space-y-6">
                <Image src="/notch-logo.png" alt="" width={56} height={56} className="mx-auto" />
                <h2 className="text-3xl md:text-5xl font-bold tracking-tight text-white leading-tight">
                  Your next exam deserves<br />your full attention.
                </h2>
                <p className="text-white/65 max-w-lg mx-auto">
                  Free for Windows 10 and 11. No account, no sign-up, no cloud.
                </p>
                <div className="flex flex-col sm:flex-row items-center justify-center gap-3">
                  <DownloadButton />
                  <span className="inline-flex items-center gap-2 text-xs text-white/50">
                    <Timer className="w-3.5 h-3.5" /> v{siteConfig.version} · 64-bit installer
                  </span>
                </div>
              </div>
            </motion.div>
          </div>
        </section>
      </main>
    </div>
  )
}
