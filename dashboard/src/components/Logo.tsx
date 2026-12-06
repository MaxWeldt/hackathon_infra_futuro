// dashboard/src/components/Logo.tsx — lockup Pirigüín (variante B3 · señal cortada, verde agua)
// Uso: <Logo />  ·  <Logo size={28} tagline={false} />  ·  <Logo theme="claro" />

type Props = {
  size?: number;          // alto del ícono en px
  tagline?: boolean;      // muestra "El silencio es la señal"
  theme?: "oscuro" | "claro";
};

const VERDE = "#3CC4AE";

export default function Logo({ size = 40, tagline = false, theme = "oscuro" }: Props) {
  const tinta = theme === "oscuro" ? "#FFFFFF" : "#0B2236";
  const sub = theme === "oscuro" ? "#B9CAD6" : "#3E5566";

  return (
    <div style={{ display: "flex", alignItems: "center", gap: size * 0.3 }}>
      <svg
        viewBox="0 0 120 120"
        width={size}
        height={size}
        fill="none"
        strokeLinecap="round"
        strokeLinejoin="round"
        role="img"
        aria-label="Pirigüín"
      >
        <path d="M24 44 A36 36 0 0 1 96 44" stroke={VERDE} strokeWidth={6} strokeDasharray="0.01 16.15" opacity={0.7} />
        <path d="M36 44 A24 24 0 0 1 84 44" stroke={VERDE} strokeWidth={6} strokeDasharray="19 9.2" />
        <path d="M48 44 A12 12 0 0 1 72 44" stroke={VERDE} strokeWidth={6} />
        <path d="M60 52 L60 76" stroke={tinta} strokeWidth={6} />
        <path d="M18 76 L102 76 L90 92 L30 92 Z" fill={tinta} stroke={tinta} strokeWidth={6} />
      </svg>
      <div style={{ display: "flex", flexDirection: "column", lineHeight: 1 }}>
        <span
          style={{
            fontFamily: "'Space Grotesk', system-ui, sans-serif",
            fontWeight: 700,
            fontSize: size * 0.7,
            letterSpacing: "-0.02em",
            color: tinta,
          }}
        >
          Pirigüín
        </span>
        {tagline && (
          <span style={{ fontSize: Math.max(12, size * 0.28), color: sub, marginTop: size * 0.1 }}>
            El silencio es la señal
          </span>
        )}
      </div>
    </div>
  );
}
