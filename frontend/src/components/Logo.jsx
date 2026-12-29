import { motion as Motion } from "framer-motion";

export const Logo = ({ size = "md", layoutId = "rp-logo" }) => {
  const sizes = {
    sm: { box: 26, text: "0.85rem" },
    md: { box: 32, text: "1rem" },
    lg: { box: 42, text: "1.2rem" },
  };
  const s = sizes[size] || sizes.md;

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
      <Motion.div
        layoutId={layoutId}
        style={{
          width: s.box,
          height: s.box,
          borderRadius: Math.round(s.box * 0.28),
          background: "linear-gradient(135deg, #6366f1, #a855f7)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontSize: s.box * 0.44,
          fontWeight: 800,
          color: "#fff",
          flexShrink: 0,
        }}
        animate={{
          boxShadow: [
            "0 0 12px rgba(99,102,241,0.4)",
            "0 0 28px rgba(99,102,241,0.7)",
            "0 0 12px rgba(99,102,241,0.4)",
          ],
        }}
        transition={{ duration: 3.5, repeat: Infinity }}
      >
        R
      </Motion.div>
      <div>
        <div style={{ fontSize: s.text, fontWeight: 800, letterSpacing: "0.01em", lineHeight: 1.1, color: "var(--text-bright)" }}>
          ResearchPilot
        </div>
        <div
          style={{
            fontSize: "0.55rem",
            color: "var(--lavender)",
            letterSpacing: "0.18em",
            fontFamily: "var(--font-m)",
            opacity: 0.78,
          }}
        >
          AUTONOMOUS INTELLIGENCE
        </div>
      </div>
    </div>
  );
};
