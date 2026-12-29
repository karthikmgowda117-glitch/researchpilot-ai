export const ErrorState = ({
  title = "Unable to load data",
  message = "An unexpected error occurred.",
  onRetry,
}) => (
  <div
    className="rp-state-card"
    role="alert"
    style={{
      borderColor: "rgba(239, 68, 68, 0.28)",
      background: "rgba(239, 68, 68, 0.04)",
    }}
  >
    <div
      aria-hidden="true"
      style={{
        width: 42,
        height: 42,
        borderRadius: 12,
        background: "rgba(239,68,68,0.12)",
        border: "1px solid rgba(239,68,68,0.3)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        color: "#fca5a5",
        fontSize: "1.1rem",
        fontWeight: 700,
      }}
    >
      !
    </div>
    <div className="rp-state-title">{title}</div>
    {message && <p className="rp-state-desc">{message}</p>}
    {onRetry && (
      <button type="button" onClick={onRetry} className="rp-btn-ghost">
        Retry
      </button>
    )}
  </div>
);

export default ErrorState;
