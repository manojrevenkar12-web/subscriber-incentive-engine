import { motion } from "framer-motion";

type Props<T extends string | number> = { label: string; options: { value: T; label: string }[]; value: T; onChange: (v: T) => void };

export function Segmented<T extends string | number>({ label, options, value, onChange }: Props<T>) {
  return (
    <div role="group" aria-label={label} className="seg">
      {options.map((o) => (
        <button key={String(o.value)} aria-pressed={o.value === value} onClick={() => onChange(o.value)} className="seg-btn">
          {o.value === value && <motion.span layoutId={`seg-${label}`} className="seg-pill" transition={{ type: "spring", stiffness: 400, damping: 34 }} />}
          <span className="seg-text">{o.label}</span>
        </button>
      ))}
    </div>
  );
}
