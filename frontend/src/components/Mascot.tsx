/** The same round mascot the video renderer draws (backend/app/media/renderer.py), as SVG. */
const INK = "#2b2d42";
const ARMS: Record<string, [number, number][]> = {
  shrug: [[-125, -55], [125, -55]],
  proud: [[-118, -88], [128, 15]],
  wired: [[-128, -30], [128, -30]],
};

export default function Mascot({
  mood = "happy",
  size = 48,
  color = "var(--accent)",
  className = "",
}: {
  mood?: string;
  size?: number;
  color?: string;
  className?: string;
}) {
  const arms = ARMS[mood] ?? [[-125, 25], [125, 25]];
  const ex = 33;
  const ey = -15;
  return (
    <svg viewBox="-142 -112 284 228" width={size} height={(size * 228) / 284} aria-hidden="true" className={`shrink-0 ${className}`}>
      <g stroke={INK} strokeWidth="8" strokeLinecap="round" strokeLinejoin="round">
        {arms.map(([x, y], i) => (
          <g key={i} fill="none">
            <path d={`M${i ? 85 : -85} 15L${x} ${y}`} strokeWidth="22" />
            <path d={`M${i ? 85 : -85} 15L${x} ${y}`} stroke={color} strokeWidth="9" />
          </g>
        ))}
        <ellipse cx="-42" cy="96" rx="24" ry="13" fill={color} />
        <ellipse cx="42" cy="96" rx="24" ry="13" fill={color} />
        <ellipse rx="100" ry="95" fill={color} />
      </g>
      <ellipse cx="-36" cy="-55" rx="21" ry="12" fill="#fff" opacity=".45" />
      <ellipse cx="-57" cy="20" rx="12" ry="11" fill="#ff5d73" opacity=".5" />
      <ellipse cx="57" cy="20" rx="12" ry="11" fill="#ff5d73" opacity=".5" />
      {[-ex, ex].map((x) =>
        mood === "relaxed" || mood === "proud" ? (
          <path key={x} d={`M${x - 14} ${ey + 5}q14 -17 28 0`} fill="none" stroke={INK} strokeWidth="8" strokeLinecap="round" />
        ) : mood === "wired" ? (
          <g key={x} fill="none" stroke={INK} strokeWidth="4">
            <circle cx={x} cy={ey} r="23" fill="#fff" strokeWidth="5" />
            <path d={`M${x} ${ey}a4 4 0 0 1 6 5a10 10 0 0 1 -16 -3a14 14 0 0 1 25 -7`} strokeLinecap="round" />
          </g>
        ) : (
          <g key={x}>
            <circle cx={x} cy={ey} r={mood === "shocked" ? 25 : 20} fill="#fff" stroke={INK} strokeWidth="5" />
            <circle cx={x + 3} cy={ey + (mood === "bored" ? 7 : 2)} r={mood === "shocked" ? 7 : 11} fill={INK} />
            {mood === "bored" && <path d={`M${x - 24} ${ey - 24}h48v23h-48z`} fill={color} />}
            {mood === "bored" && <path d={`M${x - 20} ${ey - 1}h40`} stroke={INK} strokeWidth="6" />}
          </g>
        ),
      )}
      {mood === "shocked" ? (
        <ellipse cy="38" rx="10" ry="13" fill="#8d1b3d" stroke={INK} strokeWidth="5" />
      ) : mood === "proud" || mood === "wired" ? (
        <path d="M-20 28h40q-4 22 -20 22t-20 -22z" fill="#8d1b3d" stroke={INK} strokeWidth="5" strokeLinejoin="round" />
      ) : (
        <path
          d={mood === "shrug" ? "M-16 34q8 -10 16 0t16 0" : mood === "worried" || mood === "bored" ? "M-13 35h26" : "M-18 28q18 20 36 0"}
          fill="none"
          stroke={INK}
          strokeWidth="7"
          strokeLinecap="round"
        />
      )}
      {mood === "worried" && <path d="M78 -72q15 22 0 27t0 -27z" fill="#7fd1f7" />}
    </svg>
  );
}
