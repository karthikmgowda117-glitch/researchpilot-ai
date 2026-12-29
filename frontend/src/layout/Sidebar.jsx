import { useEffect } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { Logo } from "../components/Logo";

const NAV_ITEMS = [
  { to: "/dashboard", label: "Dashboard", icon: "◎", end: true },
  { to: "/research/new", label: "New Research", icon: "✦", end: true },
  { to: "/workspace", label: "Workspace", icon: "⬢", end: false },
  { to: "/history", label: "Research History", icon: "◈", end: true },
  { to: "/settings", label: "Settings", icon: "⬡", end: true },
];

export const Sidebar = ({ mobileOpen = false, onToggle, onClose }) => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  useEffect(() => {
    if (!mobileOpen) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        onClose?.();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileOpen, onClose]);

  const handleSignOut = () => {
    onClose?.();
    logout();
    navigate("/");
  };

  return (
    <>
      <header className="rp-mobile-header">
        <Logo size="sm" layoutId="rp-logo-mobile" />
        <button
          type="button"
          className="rp-menu-btn"
          aria-label="Toggle navigation"
          aria-expanded={mobileOpen}
          aria-controls="rp-sidebar-nav"
          onClick={onToggle}
        >
          {mobileOpen ? "✕" : "☰"}
        </button>
      </header>

      {mobileOpen && (
        <div
          className="rp-backdrop"
          data-testid="sidebar-backdrop"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        id="rp-sidebar-nav"
        aria-label="Primary sidebar"
        className={`rp-sidebar${mobileOpen ? " rp-sidebar--open" : ""}`}
      >
        <div className="rp-sidebar-top">
          <div className="rp-sidebar-brand">
            <Logo size="sm" layoutId="rp-logo" />
            <button
              type="button"
              className="rp-sidebar-close"
              aria-label="Close navigation"
              onClick={onClose}
            >
              ✕
            </button>
          </div>

          <nav className="rp-nav" aria-label="Main navigation">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => onClose?.()}
                className={({ isActive }) =>
                  `rp-nav-link${isActive ? " rp-nav-link--active" : ""}`
                }
              >
                <span className="rp-nav-icon" aria-hidden="true">
                  {item.icon}
                </span>
                <span>{item.label}</span>
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="rp-sidebar-footer">
          <div className="rp-user-card">
            <div className="rp-user-avatar" aria-hidden="true">
              {user?.name?.[0]?.toUpperCase() || user?.email?.[0]?.toUpperCase() || "R"}
            </div>
            <div className="rp-user-meta">
              <div className="rp-user-name">{user?.name || "Researcher"}</div>
              <div className="rp-user-email">{user?.email || ""}</div>
            </div>
          </div>

          <button type="button" onClick={handleSignOut} className="rp-signout-btn">
            Sign out
          </button>
        </div>
      </aside>
    </>
  );
};

export default Sidebar;
