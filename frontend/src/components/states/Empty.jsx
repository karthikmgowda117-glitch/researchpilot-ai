import { Link } from "react-router-dom";

export const Empty = ({
  title = "Nothing here yet",
  description,
  actionLabel,
  onAction,
  actionTo,
}) => (
  <div className="rp-state-card">
    <div
      aria-hidden="true"
      style={{
        width: 42,
        height: 42,
        borderRadius: 12,
        background: "rgba(99,102,241,0.12)",
        border: "1px solid rgba(99,102,241,0.28)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        color: "var(--lavender)",
        fontSize: "1.1rem",
      }}
    >
      ◎
    </div>
    <div className="rp-state-title">{title}</div>
    {description && <p className="rp-state-desc">{description}</p>}
    {actionLabel && actionTo && (
      <Link to={actionTo} className="rp-btn">
        {actionLabel}
      </Link>
    )}
    {actionLabel && !actionTo && onAction && (
      <button type="button" onClick={onAction} className="rp-btn">
        {actionLabel}
      </button>
    )}
  </div>
);

export default Empty;
