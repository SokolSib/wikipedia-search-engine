// Own mark of the app: an open book and a magnifier (D-go6 §6, the header). Not the Wikipedia logo.
export function Logo({ size = 40 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" focusable="false">
      <path d="M4 9 Q12 6 19 9 V33 Q12 30 4 33 Z" fill="var(--surface)" stroke="var(--ink)" strokeWidth="2.2" />
      <path d="M19 9 Q26 6 33 9 V19" fill="none" stroke="var(--ink)" strokeWidth="2.2" />
      <path d="M8 14 H15 M8 18 H15 M8 22 H13" stroke="var(--faint)" strokeWidth="1.6" strokeLinecap="round" />
      <circle cx="28" cy="27" r="6" fill="var(--surface)" stroke="var(--link)" strokeWidth="3" />
      <path d="M32.5 31.5 L37 36" stroke="var(--link)" strokeWidth="3.5" strokeLinecap="round" />
    </svg>
  );
}
