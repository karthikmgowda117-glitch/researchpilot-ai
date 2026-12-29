/**
 * ResearchPilot AI — Full Routed Application
 */

import {
  useState, useEffect, useCallback,
} from "react";
import {
  BrowserRouter, Routes, Route, Navigate, useLocation, useNavigate, Link,
} from "react-router-dom";
import {
  motion as Motion, useMotionValue, useSpring, useTransform, useScroll,
  AnimatePresence, LayoutGroup,
} from "framer-motion";

import { API } from "./config/api";
import { AuthProvider } from "./context/AuthContext";
import { useAuth } from "./context/useAuth";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { Logo } from "./components/Logo";
import { AppShell } from "./layout/AppShell";
import { Dashboard } from "./pages/Dashboard";
import { NewResearch } from "./pages/NewResearch";
import { Workspace } from "./pages/Workspace";
import { History } from "./pages/History";
import { Settings } from "./pages/Settings";

// ─────────────────────────────────────────────────────────────────────────────
// ROUTE TRANSITION VARIANTS
// ─────────────────────────────────────────────────────────────────────────────

const getVariants = (pathname) => {
  if (pathname === "/") {
    return {
      initial:  { opacity: 0, y: 28, filter: "blur(8px)", scale: 0.99 },
      animate:  { opacity: 1, y: 0,  filter: "blur(0px)",  scale: 1 },
      exit:     { opacity: 0, y: -36, filter: "blur(10px)", scale: 0.98 },
    };
  }
  if (pathname === "/signin" || pathname === "/signup") {
    return {
      initial:  { opacity: 0, y: 36, filter: "blur(8px)", scale: 0.97 },
      animate:  { opacity: 1, y: 0,  filter: "blur(0px)",  scale: 1 },
      exit:     { opacity: 0, y: -28, filter: "blur(10px)", scale: 0.98 },
    };
  }
  return {
    initial:  { opacity: 0, y: 22, filter: "blur(6px)" },
    animate:  { opacity: 1, y: 0,  filter: "blur(0px)" },
    exit:     { opacity: 0, y: -16, filter: "blur(6px)" },
  };
};

const TRANSITION_BASE = {
  duration: 0.52,
  ease: [0.22, 1, 0.36, 1],
};

// ─────────────────────────────────────────────────────────────────────────────
// COMPONENTS — /components/PageWrapper
// ─────────────────────────────────────────────────────────────────────────────

const DASH_BG =
  "radial-gradient(ellipse 70% 50% at 15% 25%, rgba(79,70,229,0.11) 0%, transparent 65%), radial-gradient(ellipse 60% 55% at 85% 75%, rgba(192,38,211,0.08) 0%, transparent 58%)";

const RouteBackground = ({ pathname }) => {
  const gradients = {
    "/":          "radial-gradient(ellipse 85% 60% at 50% -10%, rgba(79,70,229,0.14) 0%, transparent 70%), radial-gradient(ellipse 65% 55% at 85% 78%, rgba(192,38,211,0.09) 0%, transparent 62%), radial-gradient(ellipse 55% 45% at 12% 55%, rgba(109,40,217,0.08) 0%, transparent 60%)",
    "/signin":    "radial-gradient(ellipse 90% 80% at 50% 50%, rgba(79,70,229,0.12) 0%, rgba(124,58,237,0.06) 40%, transparent 72%)",
    "/signup":    "radial-gradient(ellipse 90% 80% at 50% 50%, rgba(109,40,217,0.12) 0%, rgba(162,28,175,0.06) 40%, transparent 72%)",
    "/dashboard": DASH_BG,
    "/research/new": DASH_BG,
    "/workspace": DASH_BG,
    "/history": DASH_BG,
    "/settings": DASH_BG,
  };

  const bg = pathname.startsWith("/workspace/")
    ? DASH_BG
    : gradients[pathname] || gradients["/"];

  return (
    <Motion.div
      key={pathname}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.9, ease: "easeOut" }}
      style={{
        position: "fixed", inset: 0, zIndex: 0, pointerEvents: "none",
        background: bg,
      }}
    />
  );
};

const PageWrapper = ({ children }) => {
  const { pathname } = useLocation();
  const variants = getVariants(pathname);

  return (
    <Motion.div
      key={pathname}
      variants={variants}
      initial="initial"
      animate="animate"
      transition={TRANSITION_BASE}
      style={{ position: "relative", zIndex: 10, minHeight: "100vh" }}
    >
      {children}
    </Motion.div>
  );
};

// ─────────────────────────────────────────────────────────────────────────────
// SHARED UI PRIMITIVES (Landing + Auth)
// ─────────────────────────────────────────────────────────────────────────────

const AmbientParticles = ({ count = 20 }) => {
  const [particles] = useState(() =>
    Array.from({ length: count }, (_, i) => ({
      id: i, x: Math.random() * 100,
      size: Math.random() * 3 + 1.2,
      dur: Math.random() * 18 + 14,
      delay: -(Math.random() * 16),
      color: i % 3 === 0 ? "rgba(79,70,229,0.35)" : i % 3 === 1 ? "rgba(109,40,217,0.3)" : "rgba(192,38,211,0.28)",
    }))
  );

  return (
    <div style={{ position: "fixed", inset: 0, pointerEvents: "none", zIndex: 1, overflow: "hidden" }}>
      {particles.map(p => (
        <div key={p.id} className="particle" style={{
          position: "absolute", bottom: -8, left: `${p.x}%`,
          width: p.size, height: p.size, borderRadius: "50%",
          background: p.color, filter: `blur(${p.size * 0.45}px)`,
          animationDuration: `${p.dur}s`, animationDelay: `${p.delay}s`, opacity: 0,
        }} />
      ))}
    </div>
  );
};

const FormInput = ({ type = "text", placeholder, icon, value, onChange, error, valid, delay = 0, rightSlot }) => {
  const [focused, setFocused] = useState(false);
  const hasVal = value.length > 0;
  const isFloat = focused || hasVal;

  return (
    <Motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay, duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
      style={{ position: "relative", marginBottom: 4 }}
    >
      <div style={{
        position: "relative", borderRadius: 10,
        transition: "box-shadow 0.3s ease",
        boxShadow: focused
          ? "0 0 0 1.5px rgba(79,70,229,0.55), 0 8px 20px rgba(79,70,229,0.12)"
          : error
          ? "0 0 0 1.5px rgba(220,38,38,0.5), 0 6px 14px rgba(220,38,38,0.1)"
          : valid
          ? "0 0 0 1.5px rgba(5,150,105,0.45)"
          : "0 0 0 1px rgba(79,70,229,0.16)",
      }}>
        <Motion.label
          animate={{
            y: isFloat ? -9 : 0,
            fontSize: isFloat ? "0.6rem" : "0.82rem",
            color: focused ? "#4f46e5" : "#5d5579",
          }}
          transition={{ duration: 0.22 }}
          style={{
            position: "absolute", left: 44,
            top: isFloat ? 8 : "50%",
            transform: isFloat ? "none" : "translateY(-50%)",
            pointerEvents: "none", zIndex: 2,
            letterSpacing: "0.04em", fontFamily: "var(--font-m)",
          }}
        >{placeholder}</Motion.label>

        <div style={{
          position: "absolute", left: 14, top: "50%", transform: "translateY(-50%)",
          fontSize: 14, opacity: focused ? 0.95 : 0.55, color: focused ? "#4f46e5" : "#5d5579",
          transition: "opacity 0.25s, color 0.25s", zIndex: 2,
        }}>{icon}</div>

        <input
          type={type} value={value}
          onChange={e => onChange(e.target.value)}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          style={{
            width: "100%", background: "rgba(248, 245, 238, 0.9)",
            border: "none", outline: "none", borderRadius: 10,
            padding: hasVal ? "22px 44px 8px 44px" : "16px 44px",
            color: "#161228", fontSize: "0.88rem",
            fontFamily: "var(--font-m)", transition: "background 0.25s",
          }}
        />

        <Motion.div
          animate={{ scaleX: focused ? 1 : 0 }}
          transition={{ duration: 0.32, ease: [0.22, 1, 0.36, 1] }}
          style={{
            position: "absolute", bottom: 0, left: "50%",
            transform: "translateX(-50%)", width: "88%", height: 1.5,
            background: "linear-gradient(90deg, transparent, #4f46e5, #a21caf, transparent)",
            borderRadius: 1, transformOrigin: "center",
          }}
        />

        {rightSlot && (
          <div style={{ position: "absolute", right: 14, top: "50%", transform: "translateY(-50%)", zIndex: 3 }}>
            {rightSlot}
          </div>
        )}

        <AnimatePresence>
          {valid && !rightSlot && (
            <Motion.div
              initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }}
              style={{
                position: "absolute", right: 14, top: "50%", transform: "translateY(-50%)",
                width: 18, height: 18, borderRadius: "50%",
                background: "rgba(16,185,129,0.14)", border: "1px solid rgba(5,150,105,0.45)",
                display: "flex", alignItems: "center", justifyContent: "center",
                fontSize: 9, color: "#047857",
              }}
            >✓</Motion.div>
          )}
        </AnimatePresence>
      </div>

      <AnimatePresence>
        {error && (
          <Motion.p
            initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }}
            style={{ fontSize: "0.66rem", color: "#b91c1c", marginTop: 5, marginLeft: 4, fontFamily: "var(--font-m)" }}
          >{error}</Motion.p>
        )}
      </AnimatePresence>
    </Motion.div>
  );
};

const PrimaryBtn = ({ children, onClick, disabled, loading, success, delay = 0, fullWidth = true }) => (
  <Motion.div
    initial={{ opacity: 0, y: 12 }}
    animate={{ opacity: 1, y: 0 }}
    transition={{ delay, duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
  >
    <Motion.button
      onClick={onClick}
      disabled={disabled || loading || success}
      whileHover={!disabled && !loading ? { scale: 1.02, boxShadow: "0 12px 30px rgba(79,70,229,0.34)" } : {}}
      whileTap={!disabled && !loading ? { scale: 0.98 } : {}}
      className={!disabled && !loading ? "shimmer-btn" : ""}
      style={{
        width: fullWidth ? "100%" : "auto",
        padding: "0.9rem 1.8rem", borderRadius: 10,
        border: "none", cursor: disabled ? "not-allowed" : "pointer",
        fontFamily: "var(--font-d)", fontSize: "0.9rem",
        fontWeight: 700, letterSpacing: "0.03em", color: "#fff",
        opacity: disabled ? 0.42 : 1, transition: "opacity 0.3s",
        boxShadow: disabled ? "none" : "0 8px 22px rgba(79,70,229,0.24)",
        background: disabled ? "rgba(79,70,229,0.32)" : undefined,
      }}
    >
      <AnimatePresence mode="wait">
        {loading ? (
          <Motion.span key="load" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8 }}
          >
            <svg width="16" height="16" viewBox="0 0 44 44" style={{ animation: "rotateSpin 0.85s linear infinite" }}>
              <circle cx="22" cy="22" r="19" fill="none" stroke="rgba(255,255,255,0.3)" strokeWidth="3.5" />
              <circle cx="22" cy="22" r="19" fill="none" stroke="#fff" strokeWidth="3.5"
                strokeDasharray="120" strokeDashoffset="85" strokeLinecap="round" />
            </svg>
            Authenticating...
          </Motion.span>
        ) : success ? (
          <Motion.span key="ok"
            initial={{ scale: 0.7, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
            style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8 }}
          ><span>✓</span> Access Granted</Motion.span>
        ) : (
          <Motion.span key="idle" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>{children}</Motion.span>
        )}
      </AnimatePresence>
    </Motion.button>
  </Motion.div>
);

const GlassCard = ({ children, mouseX, mouseY, maxWidth = 440 }) => {
  const fallbackX = useMotionValue(0);
  const fallbackY = useMotionValue(0);
  const rx = useTransform(mouseY || fallbackY, v => v * 0.005);
  const ry = useTransform(mouseX || fallbackX, v => v * -0.005);

  return (
    <Motion.div style={{ rotateX: rx, rotateY: ry, transformStyle: "preserve-3d", perspective: 1200 }}>
      <Motion.div
        animate={{ y: [0, -4, 0] }}
        transition={{ duration: 7, repeat: Infinity, ease: "easeInOut" }}
        style={{
          width: "100%", maxWidth,
          borderRadius: 22,
          background: "rgba(252, 249, 243, 0.88)",
          backdropFilter: "blur(28px)",
          boxShadow: "0 24px 60px rgba(34, 24, 68, 0.1), 0 0 0 1px rgba(79,70,229,0.16) inset",
          overflow: "hidden", position: "relative",
        }}
      >
        <div style={{
          position: "absolute", inset: 0, borderRadius: 22, pointerEvents: "none", zIndex: 0, padding: 1,
          background: "linear-gradient(135deg, rgba(79,70,229,0.38), rgba(162,28,175,0.2), rgba(79,70,229,0.08))",
          WebkitMask: "linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0)",
          WebkitMaskComposite: "xor", maskComposite: "exclude",
        }} />
        <div style={{
          position: "absolute", top: 0, left: "-15%", width: "55%", height: "30%",
          background: "linear-gradient(180deg, rgba(255,252,248,0.6), transparent)",
          borderRadius: "0 0 50% 50%", pointerEvents: "none", zIndex: 1,
        }} />
        <div style={{ position: "relative", zIndex: 2, padding: "2.4rem 2.2rem" }}>
          {children}
        </div>
      </Motion.div>
    </Motion.div>
  );
};

const OrDivider = ({ delay }) => (
  <Motion.div
    initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay }}
    style={{ display: "flex", alignItems: "center", gap: 12 }}
  >
    {[{ origin: "left", grad: "linear-gradient(90deg, transparent, rgba(79,70,229,0.2))" },
      { origin: "right", grad: "linear-gradient(90deg, rgba(79,70,229,0.2), transparent)" }].map((side, i) => (
      <Motion.div key={i}
        initial={{ scaleX: 0 }} animate={{ scaleX: 1 }}
        transition={{ delay: delay + 0.1, duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
        style={{ flex: 1, height: 1, background: side.grad, transformOrigin: side.origin }}
      />
    ))}
    <span style={{ fontSize: "0.65rem", color: "#5d5579", fontFamily: "var(--font-m)", letterSpacing: "0.12em" }}>OR</span>
  </Motion.div>
);

const GoogleBtn = ({ delay, label = "Continue with Google" }) => {
  const [hov, setHov] = useState(false);
  return (
    <Motion.div
      initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
      transition={{ delay, duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
    >
      <Motion.button
        onHoverStart={() => setHov(true)} onHoverEnd={() => setHov(false)}
        whileTap={{ scale: 0.97 }}
        style={{
          width: "100%", padding: "0.82rem", borderRadius: 10,
          border: `1px solid ${hov ? "rgba(79,70,229,0.45)" : "rgba(79,70,229,0.16)"}`,
          background: hov ? "rgba(79,70,229,0.06)" : "rgba(248, 245, 238, 0.85)",
          color: "#27223c", cursor: "pointer",
          display: "flex", alignItems: "center", justifyContent: "center", gap: 10,
          fontFamily: "var(--font-d)", fontSize: "0.85rem", fontWeight: 600,
          transition: "all 0.28s ease",
          boxShadow: hov ? "0 8px 18px rgba(79,70,229,0.12)" : "none",
        }}
      >
        <svg width="17" height="17" viewBox="0 0 48 48">
          <path fill="#FFC107" d="M43.6 20H24v8h11.3C33.5 33.7 29.3 37 24 37c-7.2 0-13-5.8-13-13s5.8-13 13-13c3.1 0 5.9 1.1 8.1 2.9l6-6C34.5 5.4 29.5 3 24 3 12.9 3 4 11.9 4 23s8.9 20 20 20c11 0 20-9 20-20 0-1.3-.2-2.7-.4-4z"/>
          <path fill="#FF3D00" d="M6.3 13.7l7 5.1C15 15 19.2 12 24 12c3.1 0 5.9 1.1 8.1 2.9l6-6C34.5 5.4 29.5 3 24 3c-7.6 0-14.2 4-18.1 9.9l.4.8z"/>
          <path fill="#4CAF50" d="M24 44c5.2 0 10-1.8 13.6-4.9l-6.3-5.3C29.3 35.5 26.7 36.5 24 36.5c-5.2 0-9.6-3.3-11.3-8l-7 5.4C9.7 39.8 16.3 44 24 44z"/>
          <path fill="#1976D2" d="M43.6 20H24v8h11.3c-.8 2.4-2.4 4.4-4.3 5.8l6.3 5.3C40.9 36 44 30 44 24c0-1.3-.2-2.7-.4-4z"/>
        </svg>
        {label}
      </Motion.button>
    </Motion.div>
  );
};

const AnimCheckbox = ({ checked, onChange, label }) => (
  <label style={{ display: "flex", alignItems: "center", gap: 9, cursor: "pointer" }}>
    <Motion.div onClick={onChange} whileTap={{ scale: 0.82 }}
      style={{
        width: 17, height: 17, borderRadius: 5, flexShrink: 0,
        border: `1.5px solid ${checked ? "#4f46e5" : "rgba(79,70,229,0.28)"}`,
        background: checked ? "rgba(79,70,229,0.14)" : "rgba(248, 245, 238, 0.8)",
        display: "flex", alignItems: "center", justifyContent: "center",
        transition: "all 0.22s", cursor: "pointer",
        boxShadow: checked ? "0 0 10px rgba(79,70,229,0.22)" : "none",
      }}
    >
      <AnimatePresence>
        {checked && (
          <Motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }}
            style={{ fontSize: 9, color: "#4f46e5", fontWeight: 700 }}
          >✓</Motion.span>
        )}
      </AnimatePresence>
    </Motion.div>
    <span style={{ fontSize: "0.73rem", color: "#5d5579", fontFamily: "var(--font-m)", userSelect: "none" }}>{label}</span>
  </label>
);

// ─────────────────────────────────────────────────────────────────────────────
// PAGE — /pages/Landing
// ─────────────────────────────────────────────────────────────────────────────
const AGENTS = [
  { id: "planner",    label: "Planner",    icon: "⬡", color: "#4f46e5", desc: "Decomposes query into research tasks" },
  { id: "search",     label: "Search",     icon: "◈", color: "#6d28d9", desc: "Retrieves & deduplicates Tavily + arXiv" },
  { id: "analysis",   label: "Analysis",   icon: "◎", color: "#7c3aed", desc: "Extracts grounded findings & conflicts" },
  { id: "hypothesis", label: "Hypothesis", icon: "✦", color: "#a21caf", desc: "Queries FAISS & forms testable theories" },
  { id: "synthesis",  label: "Synthesis",  icon: "⬢", color: "#4338ca", desc: "Compiles cited brief & reference list" },
];

const PIPELINE_STEPS = [
  { num: "01", title: "Strategic Planner", desc: "Splits complex scientific prompts into targeted search angles with strict JSON validation.", accent: "#4f46e5" },
  { num: "02", title: "Dual-Source Search", desc: "Queries Tavily web intelligence and arXiv preprints in tandem, deduplicating into [S1..Sn].", accent: "#6d28d9" },
  { num: "03", title: "Grounded Analysis", desc: "Extracts claims, contradictions (2+ sources), and research gaps tied to verified source keys.", accent: "#7c3aed" },
  { num: "04", title: "FAISS Hypothesis Lab", desc: "Embeds session findings into isolated FAISS memory and proposes falsifiable hypotheses with test plans.", accent: "#a21caf" },
  { num: "05", title: "Cited Synthesis & Editor", desc: "Builds immutable original briefs with deterministic references, then unlocks TipTap editing & versions.", accent: "#4338ca" },
];

const FEATURES = [
  { label: "Multi-agent orchestration",       rp: true, others: false },
  { label: "Autonomous hypothesis generation", rp: true, others: false },
  { label: "Cross-paper contradiction detect", rp: true, others: false },
  { label: "Live SSE agent streaming",         rp: true, others: false },
  { label: "Research gap mapping",             rp: true, others: false },
  { label: "Single query → full brief",        rp: true, others: "partial" },
];

const SIM_STEPS = [
  { agent: "Planner",    color: "#4f46e5", icon: "⬡", text: "Query decomposed → 3 parallel research tasks",          prog: 100, dur: 700  },
  { agent: "Search",     color: "#6d28d9", icon: "◈", text: "Tavily + arXiv indexed → 14 deduplicated sources",     prog: 100, dur: 1500 },
  { agent: "Analysis",   color: "#7c3aed", icon: "◎", text: "Extracting grounded claims & source citations...",        prog: 64,  dur: 2600 },
  { agent: "Hypothesis", color: "#a21caf", icon: "✦", text: "FAISS top-3 retrieved → proposing falsifiable tests",   prog: 38,  dur: 3300 },
  { agent: "Synthesis",  color: "#4338ca", icon: "⬢", text: "Awaiting synthesis stream...",                           prog: 0,   dur: 4800 },
];

const LandingPage = () => {
  const navigate = useNavigate();
  const mx = useMotionValue(0), my = useMotionValue(0);
  const sx = useSpring(mx, { stiffness: 55, damping: 20 });
  const sy = useSpring(my, { stiffness: 55, damping: 20 });
  const px1 = useTransform(sx, v => v * 0.32);
  const py1 = useTransform(sy, v => v * 0.32);
  const px2 = useTransform(sx, v => v * -0.26);
  const py2 = useTransform(sy, v => v * -0.26);

  // Scroll-linked progress bar & hero parallax
  const { scrollY, scrollYProgress } = useScroll();
  const smoothProgress = useSpring(scrollYProgress, { stiffness: 140, damping: 24, restDelta: 0.001 });
  const parallaxUp = useTransform(scrollY, [0, 700], [0, -70]);
  const parallaxDown = useTransform(scrollY, [0, 700], [0, 48]);
  const heroFade = useTransform(scrollY, [0, 560], [1, 0.25]);
  const [scrolled, setScrolled] = useState(false);

  const [simSteps, setSimSteps] = useState(SIM_STEPS.map(s => ({ ...s, status: "pending", progress: 0 })));
  const [simActive, setSimActive] = useState(false);
  const [streamText, setStreamText] = useState("");

  useEffect(() => {
    const h = (e) => { mx.set((e.clientX / window.innerWidth - 0.5) * 36); my.set((e.clientY / window.innerHeight - 0.5) * 36); };
    const onScroll = () => setScrolled(window.scrollY > 24);
    window.addEventListener("mousemove", h);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("mousemove", h);
      window.removeEventListener("scroll", onScroll);
    };
  }, [mx, my]);

  const runSim = () => {
    setSimActive(true); setStreamText("");
    setSimSteps(SIM_STEPS.map(s => ({ ...s, status: "pending", progress: 0 })));
    SIM_STEPS.forEach((step, i) => {
      setTimeout(() => {
        setSimSteps(prev => prev.map((s, j) => {
          if (j < i) return { ...SIM_STEPS[j], status: "complete", progress: 100 };
          if (j === i) return { ...step, status: "running", progress: 0 };
          return s;
        }));
        let p = 0;
        const iv = setInterval(() => {
          p = Math.min(p + Math.random() * 11 + 3, step.prog);
          if (p >= step.prog) { clearInterval(iv); }
          setSimSteps(prev => prev.map((s, j) => j === i ? { ...s, progress: p } : s));
        }, 60);
        if (i === SIM_STEPS.length - 1) {
          const hyps = [
            "Hypothesis 1: Cortical remapping follows oscillatory interference patterns [S1]...",
            "\nHypothesis 2: Conflicting data reflects age variance (±12yr) across cohorts [S2][S3]...",
            "\nHypothesis 3: Sleep-dependent consolidation mediates DG synaptic downscaling [S4]..."
          ];
          let full = "";
          hyps.forEach((h, hi) => setTimeout(() => {
            let ci = 0;
            const ci_iv = setInterval(() => {
              full += h[ci++];
              setStreamText(full);
              if (ci >= h.length) clearInterval(ci_iv);
            }, 16);
          }, hi * 700));
        }
      }, step.dur);
    });
  };

  const CARD_POS = [
    { top: "17%", left: "5%", float: "float-1" },
    { top: "62%", left: "4%", float: "float-2" },
    { top: "18%", right: "7%", float: "float-3" },
    { top: "65%", right: "5%", float: "float-4" },
    { top: "41%", right: "1.5%", float: "float-5" },
  ];

  const scrollToSection = (id) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <div style={{ minHeight: "100vh", overflowX: "hidden" }}>
      {/* Scroll progress indicator */}
      <Motion.div
        aria-hidden="true"
        style={{
          position: "fixed",
          top: 0,
          left: 0,
          right: 0,
          height: 3,
          zIndex: 300,
          transformOrigin: "0%",
          scaleX: smoothProgress,
          background: "linear-gradient(90deg, #4f46e5, #7c3aed, #c026d3)",
        }}
      />

      <Motion.nav
        initial={{ opacity: 0, y: -22 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
        style={{
          position: "fixed", top: 0, left: 0, right: 0, zIndex: 200,
          padding: scrolled ? "0.85rem 2.5rem" : "1.15rem 2.5rem",
          display: "flex", alignItems: "center", justifyContent: "space-between",
          background: scrolled ? "rgba(243, 239, 230, 0.9)" : "rgba(243, 239, 230, 0.68)",
          borderBottom: `1px solid ${scrolled ? "rgba(79,70,229,0.16)" : "rgba(79,70,229,0.08)"}`,
          boxShadow: scrolled ? "0 8px 28px rgba(34, 24, 68, 0.06)" : "none",
          backdropFilter: "blur(22px)",
          transition: "padding 0.25s ease, background 0.25s ease, box-shadow 0.25s ease",
        }}
      >
        <Logo size="sm" layoutId="rp-logo" />
        <div style={{ display: "flex", gap: "2rem", fontSize: "0.84rem", fontWeight: 600, color: "#5d5579" }}>
          {[
            { label: "Agents", target: "agents" },
            { label: "Pipeline", target: "pipeline" },
            { label: "Features", target: "features" },
            { label: "Compare", target: "compare" },
          ].map(item => (
            <span key={item.label} style={{ cursor: "pointer", transition: "color 0.2s" }}
              onClick={() => scrollToSection(item.target)}
              onMouseEnter={e => e.currentTarget.style.color = "#4f46e5"}
              onMouseLeave={e => e.currentTarget.style.color = "#5d5579"}
            >{item.label}</span>
          ))}
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <Motion.button whileHover={{ scale: 1.03 }} whileTap={{ scale: 0.97 }}
            onClick={() => navigate("/signin")}
            style={{ background: "rgba(252, 249, 243, 0.9)", border: "1px solid rgba(79,70,229,0.18)", color: "#27223c", padding: "0.48rem 1.1rem", borderRadius: 8, fontSize: "0.83rem", fontWeight: 600, cursor: "pointer", fontFamily: "var(--font-d)" }}
          >Sign In</Motion.button>
          <Motion.button whileHover={{ scale: 1.03, boxShadow: "0 8px 22px rgba(79,70,229,0.34)" }} whileTap={{ scale: 0.97 }}
            onClick={() => navigate("/signup")}
            style={{ background: "linear-gradient(135deg, #4f46e5, #6d28d9)", border: "none", color: "#fff", padding: "0.48rem 1.2rem", borderRadius: 8, fontSize: "0.83rem", fontWeight: 600, cursor: "pointer", boxShadow: "0 6px 16px rgba(79,70,229,0.24)", fontFamily: "var(--font-d)" }}
          >Get Access</Motion.button>
        </div>
      </Motion.nav>

      {/* HERO WITH SCROLL PARALLAX */}
      <section id="agents" style={{ minHeight: "100vh", position: "relative", overflow: "hidden", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "8rem 2rem 5rem" }}>
        <div style={{ position: "absolute", inset: 0, opacity: 0.14, backgroundImage: "linear-gradient(rgba(79,70,229,0.35) 1px, transparent 1px), linear-gradient(90deg, rgba(79,70,229,0.35) 1px, transparent 1px)", backgroundSize: "60px 60px", maskImage: "radial-gradient(ellipse 72% 72% at 50% 50%, black 20%, transparent 80%)" }} />

        {AGENTS.map((agent, i) => (
          <Motion.div key={agent.id} className={CARD_POS[i].float}
            initial={{ opacity: 0, scale: 0.78 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ delay: 0.45 + i * 0.11, duration: 0.6, ease: [0.34, 1.56, 0.64, 1] }}
            style={{ position: "absolute", ...CARD_POS[i], width: 168, zIndex: 2, y: i % 2 === 0 ? parallaxUp : parallaxDown, opacity: heroFade }}
          >
            <Motion.div style={{ x: i % 2 === 0 ? px1 : px2, y: i % 2 === 0 ? py1 : py2 }}>
              <div style={{ padding: "1rem", borderRadius: 15, border: `1px solid ${agent.color}28`, background: "rgba(252, 249, 243, 0.86)", backdropFilter: "blur(16px)", boxShadow: "0 14px 32px rgba(34, 24, 68, 0.08)" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
                  <span style={{ fontSize: 17, color: agent.color }}>{agent.icon}</span>
                  <span style={{ fontSize: "0.7rem", fontWeight: 700, color: agent.color, letterSpacing: "0.08em" }}>{agent.label.toUpperCase()}</span>
                </div>
                <p style={{ fontSize: "0.66rem", color: "#5d5579", lineHeight: 1.45, fontFamily: "var(--font-m)" }}>{agent.desc}</p>
                <div style={{ marginTop: 8, height: 2.5, borderRadius: 2, background: `linear-gradient(90deg, ${agent.color}, transparent)`, width: `${42 + i * 11}%` }} />
              </div>
            </Motion.div>
          </Motion.div>
        ))}

        <Motion.div style={{ position: "relative", zIndex: 3, textAlign: "center", maxWidth: 780, opacity: heroFade }}>
          <Motion.div initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2, duration: 0.6 }}
            style={{ display: "inline-flex", alignItems: "center", gap: 8, background: "rgba(79,70,229,0.09)", border: "1px solid rgba(79,70,229,0.22)", borderRadius: 20, padding: "0.36rem 1.05rem", marginBottom: "1.8rem", fontSize: "0.72rem", fontWeight: 600, color: "#4338ca", letterSpacing: "0.1em", fontFamily: "var(--font-m)" }}
          >
            <span style={{ width: 7, height: 7, borderRadius: "50%", background: "#4f46e5", boxShadow: "0 0 8px rgba(79,70,229,0.5)", animation: "pulse-ring 1.6s ease-out infinite" }} />
            5-AGENT AUTONOMOUS RESEARCH SYSTEM
          </Motion.div>

          <Motion.h1 initial={{ opacity: 0, y: 28 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.32, duration: 0.8, ease: [0.22, 1, 0.36, 1] }}
            style={{ fontSize: "clamp(2.8rem, 5.8vw, 5.2rem)", fontWeight: 800, lineHeight: 1.06, marginBottom: "1.4rem", letterSpacing: "-0.03em", color: "#161228" }}
          >
            Turn Every Research Question<br />
            <span className="shimmer-text">Into A Breakthrough.</span>
          </Motion.h1>

          <Motion.p initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.5, duration: 0.6 }}
            style={{ fontSize: "1.08rem", color: "#5d5579", marginBottom: "2.4rem", lineHeight: 1.65, fontFamily: "var(--font-m)", fontWeight: 400 }}
          >Five autonomous AI agents. Grounded citations. Falsifiable hypotheses in seconds.</Motion.p>

          <Motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.65, duration: 0.6 }}
            style={{ display: "flex", gap: 12, justifyContent: "center", flexWrap: "wrap" }}
          >
            <Motion.button whileHover={{ scale: 1.04, boxShadow: "0 14px 32px rgba(79,70,229,0.36)" }} whileTap={{ scale: 0.96 }}
              onClick={() => navigate("/signup")}
              style={{ background: "linear-gradient(135deg, #4f46e5, #6d28d9)", border: "none", color: "#fff", padding: "0.9rem 2rem", borderRadius: 10, fontSize: "0.95rem", fontWeight: 700, cursor: "pointer", boxShadow: "0 10px 26px rgba(79,70,229,0.28)", fontFamily: "var(--font-d)" }}
            >Generate Research Brief →</Motion.button>
            <Motion.button whileHover={{ scale: 1.03, borderColor: "rgba(79,70,229,0.38)" }} whileTap={{ scale: 0.97 }}
              onClick={() => navigate("/signin")}
              style={{ background: "rgba(252, 249, 243, 0.9)", border: "1px solid rgba(79,70,229,0.2)", color: "#27223c", padding: "0.9rem 2rem", borderRadius: 10, fontSize: "0.95rem", fontWeight: 600, cursor: "pointer", fontFamily: "var(--font-d)", backdropFilter: "blur(10px)" }}
            >▷ Sign In</Motion.button>
          </Motion.div>
        </Motion.div>

        <Motion.button
          type="button"
          onClick={() => scrollToSection("pipeline")}
          animate={{ y: [0, 7, 0] }}
          transition={{ duration: 2.2, repeat: Infinity, ease: "easeInOut" }}
          style={{
            position: "absolute", bottom: "2rem", zIndex: 4,
            background: "rgba(252, 249, 243, 0.85)", border: "1px solid rgba(79,70,229,0.2)",
            color: "#4338ca", padding: "0.45rem 1rem", borderRadius: 999,
            fontSize: "0.72rem", fontFamily: "var(--font-m)", cursor: "pointer",
            boxShadow: "0 6px 18px rgba(34, 24, 68, 0.06)",
          }}
        >
          Scroll to explore ↓
        </Motion.button>
      </section>

      {/* SCROLL-TRIGGERED 5-AGENT PIPELINE SHOWCASE */}
      <section id="pipeline" style={{ padding: "5.5rem 2rem", maxWidth: 1120, margin: "0 auto" }}>
        <Motion.div
          initial={{ opacity: 0, y: 36 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.3 }}
          transition={{ duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
          style={{ textAlign: "center", marginBottom: "3rem" }}
        >
          <p style={{ fontSize: "0.72rem", color: "#6d28d9", letterSpacing: "0.15em", marginBottom: "0.7rem", fontFamily: "var(--font-m)", fontWeight: 600 }}>HOW IT WORKS</p>
          <h2 style={{ fontSize: "clamp(1.9rem, 3.8vw, 3.1rem)", fontWeight: 800, letterSpacing: "-0.02em", color: "#161228" }}>
            Five Coordinated Stages, <span className="shimmer-text">Zero Guesswork</span>
          </h2>
        </Motion.div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "1rem" }}>
          {PIPELINE_STEPS.map((step, i) => (
            <Motion.div
              key={step.num}
              initial={{ opacity: 0, y: 40, scale: 0.96 }}
              whileInView={{ opacity: 1, y: 0, scale: 1 }}
              viewport={{ once: true, amount: 0.25 }}
              transition={{ delay: i * 0.09, duration: 0.55, ease: [0.22, 1, 0.36, 1] }}
              whileHover={{ y: -5, boxShadow: "0 18px 36px rgba(34, 24, 68, 0.1)" }}
              style={{
                padding: "1.35rem",
                borderRadius: 16,
                background: "rgba(252, 249, 243, 0.9)",
                border: "1px solid rgba(79, 70, 229, 0.15)",
                boxShadow: "0 10px 26px rgba(34, 24, 68, 0.05)",
                display: "flex",
                flexDirection: "column",
                gap: "0.65rem",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ fontFamily: "var(--font-m)", fontSize: "0.75rem", fontWeight: 700, color: step.accent, background: `${step.accent}14`, padding: "3px 9px", borderRadius: 999 }}>
                  STEP {step.num}
                </span>
                <span style={{ width: 8, height: 8, borderRadius: "50%", background: step.accent }} />
              </div>
              <h3 style={{ fontSize: "1rem", fontWeight: 700, color: "#161228" }}>{step.title}</h3>
              <p style={{ fontSize: "0.78rem", color: "#5d5579", lineHeight: 1.55, fontFamily: "var(--font-m)" }}>{step.desc}</p>
            </Motion.div>
          ))}
        </div>
      </section>

      {/* LIVE DEMO */}
      <section id="features" style={{ padding: "5rem 2rem", maxWidth: 1100, margin: "0 auto" }}>
        <Motion.div initial={{ opacity: 0, y: 36 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.3 }} transition={{ duration: 0.7 }}
          style={{ textAlign: "center", marginBottom: "3rem" }}
        >
          <p style={{ fontSize: "0.72rem", color: "#6d28d9", letterSpacing: "0.15em", marginBottom: "0.7rem", fontFamily: "var(--font-m)", fontWeight: 600 }}>LIVE DEMO</p>
          <h2 style={{ fontSize: "clamp(1.9rem, 3.8vw, 3.2rem)", fontWeight: 800, letterSpacing: "-0.02em", color: "#161228" }}>
            Watch 5 Agents <span className="shimmer-text">Think Together</span>
          </h2>
        </Motion.div>
        <Motion.div
          initial={{ opacity: 0, y: 32, scale: 0.98 }}
          whileInView={{ opacity: 1, y: 0, scale: 1 }}
          viewport={{ once: true, amount: 0.2 }}
          transition={{ duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
          style={{ background: "rgba(252, 249, 243, 0.92)", border: "1px solid rgba(79,70,229,0.16)", borderRadius: 18, overflow: "hidden", boxShadow: "0 20px 50px rgba(34, 24, 68, 0.08)" }}
        >
          <div style={{ padding: "0.85rem 1.2rem", borderBottom: "1px solid rgba(79,70,229,0.12)", display: "flex", alignItems: "center", gap: 8, background: "rgba(235, 229, 245, 0.75)" }}>
            {["#ef4444","#f59e0b","#10b981"].map(c => <div key={c} style={{ width: 10, height: 10, borderRadius: "50%", background: c }} />)}
            <span style={{ marginLeft: 8, fontSize: "0.72rem", color: "#5d5579", fontFamily: "var(--font-m)" }}>researchpilot.ai — agent-orchestration</span>
            <Motion.button whileHover={{ scale: 1.04 }} whileTap={{ scale: 0.96 }} onClick={runSim}
              style={{ marginLeft: "auto", background: "linear-gradient(135deg,#4f46e5,#6d28d9)", border: "none", color: "#fff", padding: "0.35rem 0.95rem", borderRadius: 7, fontSize: "0.72rem", fontWeight: 600, cursor: "pointer", fontFamily: "var(--font-d)" }}
            >{simActive ? "▷ Replay" : "▷ Run Demo"}</Motion.button>
          </div>
          <div style={{ padding: "1.25rem", display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(185px,1fr))", gap: 10 }}>
            {simSteps.map((step, i) => (
              <Motion.div key={step.agent}
                initial={{ opacity: 0, y: 18 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.09 }}
                style={{ padding: "1rem", borderRadius: 11, border: `1px solid ${step.status === "running" ? step.color + "55" : "rgba(79,70,229,0.13)"}`, background: step.status === "running" ? `${step.color}0c` : "rgba(246, 242, 234, 0.85)", transition: "all 0.35s ease", position: "relative", overflow: "hidden" }}
              >
                {step.status === "running" && <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 2, background: `linear-gradient(90deg, transparent, ${step.color}, transparent)`, animation: "scan 2s linear infinite" }} />}
                <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
                  <div>
                    <div style={{ fontSize: 16, color: step.color, marginBottom: 3 }}>{step.icon}</div>
                    <div style={{ fontSize: "0.74rem", fontWeight: 700, color: "#161228" }}>{step.agent}</div>
                  </div>
                  <span style={{
                    fontSize: "0.58rem", fontWeight: 700, letterSpacing: "0.1em", fontFamily: "var(--font-m)", padding: "2px 7px", borderRadius: 20,
                    color: step.status === "complete" ? "#047857" : step.status === "running" ? "#b45309" : "#5d5579",
                    background: step.status === "complete" ? "rgba(16,185,129,0.12)" : step.status === "running" ? "rgba(245,158,11,0.14)" : "rgba(79,70,229,0.07)",
                    border: `1px solid ${step.status === "complete" ? "rgba(5,150,105,0.35)" : step.status === "running" ? "rgba(217,119,6,0.35)" : "rgba(79,70,229,0.15)"}`,
                  }}>{step.status === "complete" ? "DONE" : step.status === "running" ? "LIVE" : "WAIT"}</span>
                </div>
                <p style={{ fontSize: "0.64rem", color: "#5d5579", marginBottom: 8, lineHeight: 1.4, fontFamily: "var(--font-m)", minHeight: 30 }}>{step.text}</p>
                <div style={{ height: 3, borderRadius: 2, background: "rgba(79,70,229,0.1)" }}>
                  <Motion.div animate={{ width: `${step.progress}%` }} transition={{ duration: 0.28 }} style={{ height: "100%", borderRadius: 2, background: `linear-gradient(90deg, ${step.color}, ${step.color}aa)` }} />
                </div>
              </Motion.div>
            ))}
          </div>
          <AnimatePresence>
            {streamText && (
              <Motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
                style={{ margin: "0 1.25rem 1.25rem", padding: "1rem 1.2rem", borderRadius: 11, border: "1px solid rgba(162,28,175,0.24)", background: "rgba(192,38,211,0.06)" }}
              >
                <div style={{ fontSize: "0.64rem", color: "#a21caf", letterSpacing: "0.1em", marginBottom: 7, fontFamily: "var(--font-m)", fontWeight: 700 }}>✦ HYPOTHESIS AGENT — STREAMING</div>
                <pre style={{ fontSize: "0.72rem", color: "#27223c", fontFamily: "var(--font-m)", lineHeight: 1.7, whiteSpace: "pre-wrap", margin: 0 }}>{streamText}<span style={{ opacity: 0.6 }}>▌</span></pre>
              </Motion.div>
            )}
          </AnimatePresence>
        </Motion.div>
      </section>

      {/* COMPARISON */}
      <section id="compare" style={{ padding: "5rem 2rem", maxWidth: 900, margin: "0 auto" }}>
        <Motion.div initial={{ opacity: 0, y: 30 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.3 }} transition={{ duration: 0.7 }}
          style={{ textAlign: "center", marginBottom: "2.5rem" }}
        >
          <p style={{ fontSize: "0.72rem", color: "#6d28d9", letterSpacing: "0.15em", marginBottom: "0.7rem", fontFamily: "var(--font-m)", fontWeight: 600 }}>COMPETITIVE ADVANTAGE</p>
          <h2 style={{ fontSize: "clamp(1.9rem, 3.8vw, 3rem)", fontWeight: 800, letterSpacing: "-0.02em", color: "#161228" }}>Not Just <span style={{ color: "#8c84a8" }}>Another</span> Research Tool</h2>
        </Motion.div>
        <Motion.div
          initial={{ opacity: 0, y: 24 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.2 }}
          transition={{ duration: 0.6 }}
          style={{ border: "1px solid rgba(79,70,229,0.16)", borderRadius: 16, overflow: "hidden", background: "rgba(252, 249, 243, 0.92)", boxShadow: "0 16px 40px rgba(34, 24, 68, 0.06)" }}
        >
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", background: "rgba(235, 229, 245, 0.72)", borderBottom: "1px solid rgba(79,70,229,0.14)" }}>
            {["CAPABILITY", "RESEARCHPILOT AI", "OTHERS"].map((h, i) => (
              <div key={h} style={{ padding: "1rem 1.4rem", fontSize: "0.7rem", fontWeight: 700, letterSpacing: "0.08em", fontFamily: "var(--font-m)", textAlign: i > 0 ? "center" : "left", color: i === 1 ? "#4338ca" : "#5d5579", background: i === 1 ? "rgba(79,70,229,0.08)" : "transparent", borderLeft: i === 1 ? "1px solid rgba(79,70,229,0.16)" : "none", borderRight: i === 1 ? "1px solid rgba(79,70,229,0.16)" : "none" }}>{h}</div>
            ))}
          </div>
          {FEATURES.map((f, i) => (
            <Motion.div key={f.label}
              initial={{ opacity: 0, x: -16 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.07 }}
              style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", borderBottom: i < FEATURES.length - 1 ? "1px solid rgba(79,70,229,0.09)" : "none" }}
            >
              <div style={{ padding: "0.95rem 1.4rem", fontSize: "0.82rem", fontWeight: 500, color: "#27223c" }}>{f.label}</div>
              <div style={{ padding: "0.95rem 1.4rem", background: "rgba(79,70,229,0.04)", borderLeft: "1px solid rgba(79,70,229,0.12)", borderRight: "1px solid rgba(79,70,229,0.12)", display: "flex", justifyContent: "center", alignItems: "center" }}>
                <Motion.span initial={{ scale: 0 }} whileInView={{ scale: 1 }} viewport={{ once: true }} transition={{ delay: 0.22 + i * 0.06, type: "spring", stiffness: 280 }}
                  style={{ width: 22, height: 22, borderRadius: "50%", background: "rgba(16,185,129,0.14)", border: "1px solid rgba(5,150,105,0.42)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: "0.68rem", fontWeight: 700, color: "#047857" }}
                >✓</Motion.span>
              </div>
              <div style={{ padding: "0.95rem 1.4rem", display: "flex", justifyContent: "center", alignItems: "center" }}>
                {f.others === false ? <span style={{ width: 22, height: 22, borderRadius: "50%", background: "rgba(239,68,68,0.1)", border: "1px solid rgba(220,38,38,0.28)", display: "flex", alignItems: "center", justifyContent: "center", fontSize: "0.68rem", fontWeight: 700, color: "#b91c1c" }}>✕</span>
                  : <span style={{ fontSize: "0.66rem", fontWeight: 600, color: "#b45309", fontFamily: "var(--font-m)" }}>~PARTIAL</span>}
              </div>
            </Motion.div>
          ))}
        </Motion.div>
      </section>

      {/* CTA + FOOTER */}
      <section style={{ padding: "6.5rem 2rem 4rem", textAlign: "center", position: "relative", overflow: "hidden" }}>
        <div style={{ position: "absolute", inset: 0, background: "radial-gradient(ellipse 65% 65% at 50% 50%, rgba(79,70,229,0.11) 0%, transparent 70%)", pointerEvents: "none" }} />
        <div style={{ position: "relative", zIndex: 2, maxWidth: 680, margin: "0 auto" }}>
          <Motion.div initial={{ opacity: 0, y: 36 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.3 }} transition={{ duration: 0.8 }}>
            <h2 style={{ fontSize: "clamp(2.4rem, 4.8vw, 4.2rem)", fontWeight: 800, letterSpacing: "-0.03em", marginBottom: "1.2rem", lineHeight: 1.06, color: "#161228" }}>
              Your next research<br />breakthrough <span className="shimmer-text">starts now.</span>
            </h2>
            <p style={{ color: "#5d5579", fontSize: "0.98rem", marginBottom: "2.4rem", fontFamily: "var(--font-m)", fontWeight: 400 }}>Type one question. Let five agents do the rest.</p>
            <Motion.button whileHover={{ scale: 1.05, boxShadow: "0 16px 40px rgba(79,70,229,0.38)" }} whileTap={{ scale: 0.95 }}
              onClick={() => navigate("/signup")}
              style={{ background: "linear-gradient(135deg,#4f46e5,#6d28d9,#a21caf)", border: "none", color: "#fff", padding: "1rem 2.5rem", borderRadius: 12, fontSize: "1.02rem", fontWeight: 700, cursor: "pointer", boxShadow: "0 12px 30px rgba(79,70,229,0.28)", fontFamily: "var(--font-d)" }}
            >Generate My Research Brief →</Motion.button>
            <p style={{ marginTop: "1.1rem", fontSize: "0.72rem", color: "#5d5579", fontFamily: "var(--font-m)" }}>Open-source · PostgreSQL + FAISS + TipTap Workspace</p>
          </Motion.div>
        </div>
        <div style={{ marginTop: "4.5rem", paddingTop: "1.8rem", borderTop: "1px solid rgba(79,70,229,0.12)", display: "flex", justifyContent: "center", alignItems: "center", gap: "1.5rem", flexWrap: "wrap", fontSize: "0.7rem", color: "#5d5579", fontFamily: "var(--font-m)" }}>
          <Logo size="sm" layoutId="rp-logo-footer" />
          <Link to="/signin" style={{ color: "#4338ca", textDecoration: "none" }}>Sign In</Link>
          <Link to="/signup" style={{ color: "#4338ca", textDecoration: "none" }}>Sign Up</Link>
          <span>© 2026 ResearchPilot AI</span>
        </div>
      </section>
    </div>
  );
};

// ─────────────────────────────────────────────────────────────────────────────
// SHARED AUTH LAYOUT (wraps SignIn + SignUp)
// ─────────────────────────────────────────────────────────────────────────────
const AUTH_NODES = Array.from({ length: 9 }, (_, i) => ({
  cx: 10 + (i % 3) * 40,
  cy: 20 + Math.floor(i / 3) * 30,
}));

const AuthLayout = ({ children }) => {
  const rawX = useMotionValue(0), rawY = useMotionValue(0);
  const mouseX = useSpring(rawX, { stiffness: 48, damping: 20 });
  const mouseY = useSpring(rawY, { stiffness: 48, damping: 20 });
  const [particles] = useState(() =>
    Array.from({ length: 20 }, (_, i) => ({
      id: i, x: Math.random() * 100, size: Math.random() * 3 + 1.2,
      dur: Math.random() * 18 + 14, delay: -(Math.random() * 16),
      color: i % 3 === 0 ? "rgba(79,70,229,0.3)" : i % 3 === 1 ? "rgba(109,40,217,0.28)" : "rgba(192,38,211,0.26)",
    }))
  );

  useEffect(() => {
    const h = (e) => { rawX.set(e.clientX - window.innerWidth / 2); rawY.set(e.clientY - window.innerHeight / 2); };
    window.addEventListener("mousemove", h);
    return () => window.removeEventListener("mousemove", h);
  }, [rawX, rawY]);

  return (
    <div style={{ minHeight: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "2rem", position: "relative" }}>
      <div style={{ position: "absolute", top: "50%", left: "50%", transform: "translate(-50%,-50%)", width: 680, height: 680, borderRadius: "50%", background: "radial-gradient(circle, rgba(79,70,229,0.12) 0%, rgba(124,58,237,0.06) 40%, transparent 70%)", animation: "breathe 8s ease-in-out infinite", pointerEvents: "none" }} />
      <svg style={{ position: "absolute", inset: 0, width: "100%", height: "100%", opacity: 0.14, pointerEvents: "none" }}>
        <defs><linearGradient id="ng2" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stopColor="#4f46e5"/><stop offset="100%" stopColor="#a21caf"/></linearGradient></defs>
        {AUTH_NODES.map((n1, i) => AUTH_NODES.slice(i + 1, i + 3).map((n2, j) => (
          <Motion.line key={`${i}-${j}`} x1={`${n1.cx}%`} y1={`${n1.cy}%`} x2={`${n2.cx}%`} y2={`${n2.cy}%`}
            stroke="url(#ng2)" strokeWidth="1"
            animate={{ opacity: [0.25, 0.7, 0.25] }} transition={{ duration: 4 + j, repeat: Infinity, delay: i * 0.4 }}
          />
        )))}
      </svg>
      {particles.map(p => <div key={p.id} className="particle" style={{ position: "absolute", bottom: -8, left: `${p.x}%`, width: p.size, height: p.size, borderRadius: "50%", background: p.color, filter: `blur(${p.size * 0.45}px)`, animationDuration: `${p.dur}s`, animationDelay: `${p.delay}s`, opacity: 0 }} />)}
      {children({ mouseX, mouseY })}
      <Motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.3 }}
        style={{ marginTop: "1.8rem", display: "flex", gap: "1.4rem", fontSize: "0.64rem", color: "#5d5579", fontFamily: "var(--font-m)", letterSpacing: "0.08em" }}
      >
        {["256-bit TLS", "SOC 2 TYPE II", "GDPR COMPLIANT"].map(t => <span key={t} style={{ display: "flex", alignItems: "center", gap: 5 }}><span style={{ color: "#4f46e5", fontSize: 7 }}>▲</span>{t}</span>)}
      </Motion.div>
    </div>
  );
};

// ─────────────────────────────────────────────────────────────────────────────
// PAGE — /pages/SignIn
// ─────────────────────────────────────────────────────────────────────────────
const SignInPage = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPwd, setShowPwd] = useState(false);
  const [remember, setRemember] = useState(false);
  const [emailErr, setEmailErr] = useState("");
  const [pwdErr, setPwdErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);
  const [shake, setShake] = useState(false);

  const isEmailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
  const isPwdValid = password.length >= 8;
  const canSubmit = isEmailValid && isPwdValid;

  const handleSubmit = useCallback(async () => {
    let err = false;
    if (!isEmailValid) { setEmailErr("Enter a valid email address"); err = true; } else setEmailErr("");
    if (!isPwdValid) { setPwdErr("Minimum 8 characters required"); err = true; } else setPwdErr("");
    if (err) { setShake(true); setTimeout(() => setShake(false), 500); return; }
    setLoading(true);
    try {
      const formData = new URLSearchParams();
      formData.append("username", email);
      formData.append("password", password);
      const res = await fetch(`${API}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: formData,
      });
      if (!res.ok) {
        const data = await res.json();
        throw new Error(data.detail || "Login failed");
      }
      const data = await res.json();
      setLoading(false); setSuccess(true);
      setTimeout(() => { login(email, data.access_token); navigate("/dashboard"); }, 900);
    } catch (e) {
      setLoading(false);
      setPwdErr(e.message || "Login failed. Register first?");
      setShake(true); setTimeout(() => setShake(false), 500);
    }
  }, [isEmailValid, isPwdValid, email, password, login, navigate]);

  return (
    <AuthLayout>
      {({ mouseX, mouseY }) => (
        <div style={{ width: "100%", maxWidth: 440, position: "relative", zIndex: 10 }}>
          <Motion.div initial={{ opacity: 0, y: -18 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1, duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
            style={{ display: "flex", justifyContent: "center", marginBottom: "2rem" }}
          >
            <Link to="/" style={{ textDecoration: "none" }}><Logo size="md" layoutId="rp-logo" /></Link>
          </Motion.div>

          <GlassCard mouseX={mouseX} mouseY={mouseY}>
            <Motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.45, duration: 0.55 }}
              style={{ textAlign: "center", marginBottom: "1.9rem" }}
            >
              <h1 style={{ fontSize: "1.55rem", fontWeight: 800, letterSpacing: "-0.02em", background: "linear-gradient(135deg,#161228,#4f46e5,#7c3aed)", WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent", backgroundClip: "text", marginBottom: "0.38rem" }}>
                Access Intelligence
              </h1>
              <p style={{ fontSize: "0.74rem", color: "#5d5579", fontFamily: "var(--font-m)", letterSpacing: "0.03em" }}>
                Enter credentials to initiate the research system
              </p>
            </Motion.div>

            <Motion.div animate={shake ? { x: [0, -8, 8, -6, 6, -4, 4, 0] } : { x: 0 }} transition={{ duration: 0.44 }}
              style={{ display: "flex", flexDirection: "column", gap: "0.95rem" }}
            >
              <FormInput type="email" placeholder="Email address" icon="◎" value={email}
                onChange={v => { setEmail(v); if (emailErr) setEmailErr(""); }}
                error={emailErr} valid={isEmailValid && email.length > 0} delay={0.58}
              />
              <FormInput
                type={showPwd ? "text" : "password"}
                placeholder="Password" icon={isPwdValid ? "🔓" : "🔒"} value={password}
                onChange={v => { setPassword(v); if (pwdErr) setPwdErr(""); }}
                error={pwdErr} valid={isPwdValid && password.length > 0} delay={0.68}
                rightSlot={
                  <Motion.button initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.72 }}
                    onClick={() => setShowPwd(v => !v)}
                    style={{ background: "none", border: "none", cursor: "pointer", color: "#5d5579", fontSize: "0.68rem", fontFamily: "var(--font-m)", letterSpacing: "0.05em", padding: "4px", transition: "color 0.2s" }}
                    onMouseEnter={e => e.currentTarget.style.color = "#4f46e5"}
                    onMouseLeave={e => e.currentTarget.style.color = "#5d5579"}
                  >{showPwd ? "HIDE" : "SHOW"}</Motion.button>
                }
              />
              <Motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.78, duration: 0.45 }}
                style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}
              >
                <AnimCheckbox checked={remember} onChange={() => setRemember(v => !v)} label="Keep me signed in" />
                <span style={{ fontSize: "0.7rem", color: "#4f46e5", fontFamily: "var(--font-m)", cursor: "pointer", transition: "color 0.2s" }}
                  onMouseEnter={e => e.currentTarget.style.color = "#6d28d9"}
                  onMouseLeave={e => e.currentTarget.style.color = "#4f46e5"}
                >Forgot password?</span>
              </Motion.div>

              <div style={{ marginTop: "0.35rem" }}>
                <PrimaryBtn onClick={handleSubmit} disabled={!canSubmit && !success} loading={loading} success={success} delay={0.88}>
                  Access ResearchPilot →
                </PrimaryBtn>
              </div>

              <OrDivider delay={0.96} />
              <GoogleBtn delay={1.0} />

              <Motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.06 }}
                style={{ textAlign: "center", fontSize: "0.72rem", color: "#5d5579", fontFamily: "var(--font-m)", marginTop: "0.2rem" }}
              >
                No account?{" "}
                <span onClick={() => navigate("/signup")}
                  style={{ color: "#4f46e5", fontWeight: 600, cursor: "pointer", transition: "color 0.2s" }}
                  onMouseEnter={e => e.currentTarget.style.color = "#6d28d9"}
                  onMouseLeave={e => e.currentTarget.style.color = "#4f46e5"}
                >Request research access →</span>
              </Motion.p>
            </Motion.div>
          </GlassCard>
        </div>
      )}
    </AuthLayout>
  );
};

// ─────────────────────────────────────────────────────────────────────────────
// PAGE — /pages/SignUp
// ─────────────────────────────────────────────────────────────────────────────
const SignUpPage = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [agree, setAgree] = useState(false);
  const [nameErr, setNameErr] = useState("");
  const [emailErr, setEmailErr] = useState("");
  const [pwdErr, setPwdErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);
  const [shake, setShake] = useState(false);

  const isNameValid = name.length >= 2;
  const isEmailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
  const isPwdValid = password.length >= 8;
  const canSubmit = isNameValid && isEmailValid && isPwdValid && agree;

  const handleSubmit = useCallback(async () => {
    let err = false;
    if (!isNameValid) { setNameErr("Full name required"); err = true; } else setNameErr("");
    if (!isEmailValid) { setEmailErr("Enter a valid email address"); err = true; } else setEmailErr("");
    if (!isPwdValid) { setPwdErr("Minimum 8 characters required"); err = true; } else setPwdErr("");
    if (err) { setShake(true); setTimeout(() => setShake(false), 500); return; }
    setLoading(true);
    try {
      const res = await fetch(`${API}/auth/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      if (!res.ok) {
        const data = await res.json();
        throw new Error(data.detail || "Registration failed");
      }
      const data = await res.json();
      setLoading(false); setSuccess(true);
      setTimeout(() => { login(email, data.access_token); navigate("/dashboard"); }, 900);
    } catch (e) {
      setLoading(false);
      setEmailErr(e.message || "Registration failed");
      setShake(true); setTimeout(() => setShake(false), 500);
    }
  }, [isNameValid, isEmailValid, isPwdValid, email, password, login, navigate]);

  return (
    <AuthLayout>
      {({ mouseX, mouseY }) => (
        <div style={{ width: "100%", maxWidth: 440, position: "relative", zIndex: 10 }}>
          <Motion.div initial={{ opacity: 0, y: -18 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1, duration: 0.6 }}
            style={{ display: "flex", justifyContent: "center", marginBottom: "2rem" }}
          >
            <Link to="/" style={{ textDecoration: "none" }}><Logo size="md" layoutId="rp-logo" /></Link>
          </Motion.div>

          <GlassCard mouseX={mouseX} mouseY={mouseY}>
            <Motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.45, duration: 0.55 }}
              style={{ textAlign: "center", marginBottom: "1.9rem" }}
            >
              <h1 style={{ fontSize: "1.55rem", fontWeight: 800, letterSpacing: "-0.02em", background: "linear-gradient(135deg,#161228,#4f46e5,#a21caf)", WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent", backgroundClip: "text", marginBottom: "0.38rem" }}>
                Join the Research Future
              </h1>
              <p style={{ fontSize: "0.74rem", color: "#5d5579", fontFamily: "var(--font-m)", letterSpacing: "0.03em" }}>
                Create your ResearchPilot account
              </p>
            </Motion.div>

            <Motion.div animate={shake ? { x: [0, -8, 8, -6, 6, -4, 4, 0] } : { x: 0 }} transition={{ duration: 0.44 }}
              style={{ display: "flex", flexDirection: "column", gap: "0.95rem" }}
            >
              <FormInput placeholder="Full name" icon="◇" value={name}
                onChange={v => { setName(v); if (nameErr) setNameErr(""); }}
                error={nameErr} valid={isNameValid && name.length > 0} delay={0.56}
              />
              <FormInput type="email" placeholder="Email address" icon="◎" value={email}
                onChange={v => { setEmail(v); if (emailErr) setEmailErr(""); }}
                error={emailErr} valid={isEmailValid && email.length > 0} delay={0.65}
              />
              <FormInput type="password" placeholder="Password (min 8 chars)" icon="🔒" value={password}
                onChange={v => { setPassword(v); if (pwdErr) setPwdErr(""); }}
                error={pwdErr} valid={isPwdValid && password.length > 0} delay={0.74}
              />

              <Motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.82, duration: 0.45 }}>
                <AnimCheckbox checked={agree} onChange={() => setAgree(v => !v)}
                  label="I agree to Terms of Service and Privacy Policy"
                />
              </Motion.div>

              <div style={{ marginTop: "0.3rem" }}>
                <PrimaryBtn onClick={handleSubmit} disabled={!canSubmit && !success} loading={loading} success={success} delay={0.9}>
                  Create Research Account →
                </PrimaryBtn>
              </div>

              <OrDivider delay={0.98} />
              <GoogleBtn delay={1.02} label="Sign up with Google" />

              <Motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.08 }}
                style={{ textAlign: "center", fontSize: "0.72rem", color: "#5d5579", fontFamily: "var(--font-m)", marginTop: "0.2rem" }}
              >
                Already have access?{" "}
                <span onClick={() => navigate("/signin")}
                  style={{ color: "#4f46e5", fontWeight: 600, cursor: "pointer", transition: "color 0.2s" }}
                  onMouseEnter={e => e.currentTarget.style.color = "#6d28d9"}
                  onMouseLeave={e => e.currentTarget.style.color = "#4f46e5"}
                >Sign in →</span>
              </Motion.p>
            </Motion.div>
          </GlassCard>
        </div>
      )}
    </AuthLayout>
  );
};

// ─────────────────────────────────────────────────────────────────────────────
// APP — Root router
// ─────────────────────────────────────────────────────────────────────────────
export const AnimatedRoutes = () => {
  const location = useLocation();

  return (
    <>
      <RouteBackground pathname={location.pathname} />
      <AmbientParticles count={18} />

      <Routes location={location}>
        <Route path="/" element={<PageWrapper><LandingPage /></PageWrapper>} />
        <Route path="/signin" element={<PageWrapper><SignInPage /></PageWrapper>} />
        <Route path="/signup" element={<PageWrapper><SignUpPage /></PageWrapper>} />

        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <AppShell>
                <Dashboard />
              </AppShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/research/new"
          element={
            <ProtectedRoute>
              <AppShell>
                <NewResearch />
              </AppShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/workspace"
          element={
            <ProtectedRoute>
              <AppShell>
                <Workspace />
              </AppShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/workspace/:sessionId"
          element={
            <ProtectedRoute>
              <AppShell>
                <Workspace />
              </AppShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/history"
          element={
            <ProtectedRoute>
              <AppShell>
                <History />
              </AppShell>
            </ProtectedRoute>
          }
        />
        <Route
          path="/settings"
          element={
            <ProtectedRoute>
              <AppShell>
                <Settings />
              </AppShell>
            </ProtectedRoute>
          }
        />

        {/* Legacy / alias redirects */}
        <Route path="/research" element={<Navigate to="/research/new" replace />} />
        <Route path="/briefs" element={<Navigate to="/history" replace />} />
        <Route path="/analytics" element={<Navigate to="/dashboard" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
};

export const AppContent = () => (
  <AuthProvider>
    <LayoutGroup>
      <AnimatedRoutes />
    </LayoutGroup>
  </AuthProvider>
);

export default function App() {
  return (
    <BrowserRouter>
      <AppContent />
    </BrowserRouter>
  );
}
