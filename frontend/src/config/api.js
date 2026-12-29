export const API =
  import.meta.env.VITE_API_URL || (import.meta.env.DEV ? "http://127.0.0.1:8000" : "");

export const RESEARCH_AGENTS = [
  { id: "planner", label: "Planner", icon: "⬡", color: "#6366f1" },
  { id: "search", label: "Search", icon: "◈", color: "#8b5cf6" },
  { id: "analysis", label: "Analysis", icon: "◎", color: "#a78bfa" },
  { id: "hypothesis", label: "Hypothesis", icon: "✦", color: "#e879f9" },
  { id: "synthesis", label: "Synthesis", icon: "⬢", color: "#c4b5fd" },
];
