// Tumi's mark: four voice-waveform pills in a teal tile, the same motif as the
// sign-in illustration and the browser-tab icon (public/favicon.svg).

const PILLS = [
  { x: 7, h: 8 },
  { x: 12.5, h: 16 },
  { x: 18, h: 22 },
  { x: 23.5, h: 12 },
];

export function LogoMark({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false" className="flex-none">
      <rect width="32" height="32" rx="8" style={{ fill: "var(--primary)" }} />
      {PILLS.map((p) => (
        <rect key={p.x} x={p.x} y={16 - p.h / 2} width="3" height={p.h} rx="1.5" style={{ fill: "var(--on-primary)" }} />
      ))}
    </svg>
  );
}

/** Mark plus the "Tumi" wordmark. The text is the accessible name. */
export function Wordmark({ size = 26, className = "" }: { size?: number; className?: string }) {
  return (
    <div className={`t-wordmark t-brand ${className}`}>
      <LogoMark size={size} />
      <span>Tumi</span>
    </div>
  );
}
