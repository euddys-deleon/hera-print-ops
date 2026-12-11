// Bobina vista de frente: el anillo de filamento es proporcional a lo que queda
// respecto del peso inicial; lo reservado se marca con trazo discontinuo.
export default function SpoolRing({
  color,
  initial,
  remaining,
  reserved,
  size = 64,
  label,
}: {
  color: string | null;
  initial: number;
  remaining: number;
  reserved: number;
  size?: number;
  label: string;
}) {
  const r = 26;
  const c = 2 * Math.PI * r;
  const rem = Math.max(0, Math.min(1, remaining / initial));
  const res = Math.max(0, Math.min(rem, reserved / initial));
  const fill = color ?? "var(--color-pla-dim)";
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label={label}>
      <circle cx="32" cy="32" r="30" fill="var(--color-plum-850)" stroke="var(--color-plum-700)" />
      <circle cx="32" cy="32" r={r} fill="none" stroke="var(--color-plum-800)" strokeWidth="9" />
      {/* contorno claro para que el filamento negro o muy oscuro siga siendo visible */}
      <circle cx="32" cy="32" r={r} fill="none" stroke="var(--color-plum-400)" strokeWidth="10"
        strokeDasharray={`${c * rem} ${c}`} transform="rotate(-90 32 32)" />
      <circle cx="32" cy="32" r={r} fill="none" stroke={fill} strokeWidth="8"
        strokeDasharray={`${c * (rem - res)} ${c}`} transform="rotate(-90 32 32)" />
      {res > 0 && (
        <circle cx="32" cy="32" r={r} fill="none" stroke={fill} strokeWidth="8" opacity="0.35"
          style={{ strokeDasharray: `${c * res} ${c}`, strokeDashoffset: -c * (rem - res) }}
          transform="rotate(-90 32 32)" />
      )}
      <circle cx="32" cy="32" r="12" fill="var(--color-plum-900)" stroke="var(--color-plum-700)" />
    </svg>
  );
}
