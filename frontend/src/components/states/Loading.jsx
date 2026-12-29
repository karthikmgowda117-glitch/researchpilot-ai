export const Loading = ({ label = "Loading...", description }) => (
  <div className="rp-state-card" role="status" aria-live="polite">
    <svg
      width="32"
      height="32"
      viewBox="0 0 44 44"
      aria-hidden="true"
      style={{ animation: "rotateSpin 0.85s linear infinite" }}
    >
      <circle
        cx="22"
        cy="22"
        r="19"
        fill="none"
        stroke="rgba(99,102,241,0.22)"
        strokeWidth="3.5"
      />
      <circle
        cx="22"
        cy="22"
        r="19"
        fill="none"
        stroke="#818cf8"
        strokeWidth="3.5"
        strokeDasharray="120"
        strokeDashoffset="82"
        strokeLinecap="round"
      />
    </svg>
    <div className="rp-state-title">{label}</div>
    {description && <p className="rp-state-desc">{description}</p>}
  </div>
);

export default Loading;
