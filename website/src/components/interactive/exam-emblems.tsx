import {
  Atom,
  BookOpen,
  Briefcase,
  Calculator,
  ChartColumn,
  Code,
  Cpu,
  GraduationCap,
  Landmark,
  Stethoscope,
} from "lucide-react"

/**
 * Grayscale circular emblems for the exams Notch users prepare for.
 * Original glyphs, deliberately not the exam bodies' official logos: those are
 * trademarks, and some include India's State Emblem, whose use is restricted.
 */
const EXAMS = [
  { label: "JEE", Icon: Atom },
  { label: "NEET", Icon: Stethoscope },
  { label: "Boards", Icon: GraduationCap },
  { label: "UPSC", Icon: Landmark },
  { label: "CA", Icon: Calculator },
  { label: "CAT", Icon: ChartColumn },
  { label: "GATE", Icon: Cpu },
  { label: "GSoC", Icon: Code },
  { label: "Placements", Icon: Briefcase },
  { label: "Semester exams", Icon: BookOpen },
]

function Emblem({ label, Icon }: (typeof EXAMS)[number]) {
  return (
    <div className="group shrink-0 w-[128px] flex flex-col items-center gap-3">
      <div className="relative w-[72px] h-[72px] rounded-full grid place-items-center border border-white/15 bg-gradient-to-b from-white/[0.07] to-white/[0.01] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] transition-colors duration-300 group-hover:border-emerald-400/50">
        <div className="absolute inset-[6px] rounded-full border border-dashed border-white/10" />
        <Icon className="w-7 h-7 text-white/55 transition-colors duration-300 group-hover:text-emerald-300" strokeWidth={1.5} />
      </div>
      <span className="text-[15px] font-medium text-white/85">{label}</span>
    </div>
  )
}

export function ExamEmblems() {
  return (
    <div className="text-center">
      <p className="text-[15px] text-white/70 mb-8">Made for students preparing for</p>
      <div className="relative overflow-hidden max-w-5xl mx-auto [mask-image:linear-gradient(to_right,transparent,#000_14%,#000_86%,transparent)]">
        <div className="emblem-track">
          {[...EXAMS, ...EXAMS].map((e, i) => (
            <div key={i} aria-hidden={i >= EXAMS.length}>
              <Emblem {...e} />
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
