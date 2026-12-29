import { useState, useEffect, useCallback } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import { API } from "../config/api";
import { Loading, ErrorState } from "../components/states";

const inputStyle = {
  width: "100%",
  padding: "0.62rem 0.85rem",
  borderRadius: 9,
  border: "1px solid var(--border-subtle)",
  background: "rgba(252, 249, 244, 0.92)",
  color: "var(--text-bright)",
  fontFamily: "var(--font-m)",
  fontSize: "0.84rem",
};

const labelStyle = {
  display: "block",
  color: "var(--text-muted)",
  fontSize: "0.7rem",
  fontFamily: "var(--font-m)",
  letterSpacing: "0.08em",
  textTransform: "uppercase",
  marginBottom: "0.4rem",
};

export const Settings = () => {
  const { user, token, isAuthenticated, login, logout } = useAuth();
  const navigate = useNavigate();

  const [account, setAccount] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  const [emailInput, setEmailInput] = useState(user?.email || "");
  const [emailSaving, setEmailSaving] = useState(false);
  const [emailFeedback, setEmailFeedback] = useState({ type: "", text: "" });

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordSaving, setPasswordSaving] = useState(false);
  const [passwordFeedback, setPasswordFeedback] = useState({ type: "", text: "" });

  const fetchAccount = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch(`${API}/me`, { headers });
      if (!res.ok) {
        throw new Error(`Unable to load account details (${res.status})`);
      }
      const data = await res.json();
      setAccount(data);
      setEmailInput(data?.email || "");
    } catch (err) {
      setLoadError(err.message || "Failed to load account settings.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    fetchAccount();
  }, [fetchAccount]);

  const handleEmailSubmit = async (e) => {
    e.preventDefault();
    const trimmed = emailInput.trim();
    if (!trimmed) {
      setEmailFeedback({ type: "error", text: "Email address cannot be empty." });
      return;
    }

    setEmailSaving(true);
    setEmailFeedback({ type: "", text: "" });
    try {
      const res = await fetch(`${API}/me`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ email: trimmed }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `Failed to update email (${res.status})`);
      }
      setAccount(data);
      setEmailInput(data.email);
      if (token && data.email) {
        login(data.email, token);
      }
      setEmailFeedback({ type: "success", text: "Email updated successfully." });
    } catch (err) {
      setEmailFeedback({
        type: "error",
        text: err.message || "Could not update email address.",
      });
    } finally {
      setEmailSaving(false);
    }
  };

  const handlePasswordSubmit = async (e) => {
    e.preventDefault();
    setPasswordFeedback({ type: "", text: "" });

    if (newPassword.length < 8) {
      setPasswordFeedback({
        type: "error",
        text: "New password must be at least 8 characters.",
      });
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordFeedback({
        type: "error",
        text: "New password and confirmation do not match.",
      });
      return;
    }

    setPasswordSaving(true);
    try {
      const res = await fetch(`${API}/me/password`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `Failed to update password (${res.status})`);
      }
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPasswordFeedback({
        type: "success",
        text: data?.message || "Password updated successfully.",
      });
    } catch (err) {
      setPasswordFeedback({
        type: "error",
        text: err.message || "Could not update password.",
      });
    } finally {
      setPasswordSaving(false);
    }
  };

  const handleSignOut = () => {
    logout();
    navigate("/");
  };

  return (
    <div>
      <div className="rp-page-header">
        <div className="rp-eyebrow">Account</div>
        <h1 className="rp-page-title">Settings</h1>
        <p className="rp-page-subtitle">
          Manage your ResearchPilot AI account email, password, and active session.
        </p>
      </div>

      {loading ? (
        <Loading label="Loading account settings..." />
      ) : loadError ? (
        <ErrorState
          title="Could not load settings"
          message={loadError}
          onRetry={fetchAccount}
        />
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
          <section className="rp-card" aria-labelledby="profile-heading">
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "0.75rem",
                marginBottom: "1rem",
              }}
            >
              <h2 id="profile-heading" style={{ fontSize: "1rem", fontWeight: 700 }}>
                Account Details
              </h2>
              <div style={{ display: "flex", alignItems: "center", gap: "0.65rem" }}>
                <span
                  style={{
                    fontFamily: "var(--font-m)",
                    fontSize: "0.74rem",
                    color: "var(--text-muted)",
                  }}
                >
                  Account #{account?.id ?? "—"}
                </span>
                <span className="rp-badge rp-badge--completed">
                  {isAuthenticated ? "Authenticated" : "Signed out"}
                </span>
              </div>
            </div>

            <form
              onSubmit={handleEmailSubmit}
              style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}
            >
              <div>
                <label htmlFor="account-email" style={labelStyle}>
                  Email Address
                </label>
                <input
                  id="account-email"
                  type="email"
                  required
                  value={emailInput}
                  onChange={(e) => setEmailInput(e.target.value)}
                  style={inputStyle}
                />
              </div>

              {emailFeedback.text && (
                <div
                  role={emailFeedback.type === "error" ? "alert" : "status"}
                  style={{
                    padding: "0.55rem 0.75rem",
                    borderRadius: 8,
                    fontFamily: "var(--font-m)",
                    fontSize: "0.78rem",
                    border:
                      emailFeedback.type === "error"
                        ? "1px solid rgba(239, 68, 68, 0.35)"
                        : "1px solid rgba(16, 185, 129, 0.35)",
                    background:
                      emailFeedback.type === "error"
                        ? "rgba(239, 68, 68, 0.08)"
                        : "rgba(16, 185, 129, 0.08)",
                    color: emailFeedback.type === "error" ? "#b91c1c" : "#047857",
                  }}
                >
                  {emailFeedback.text}
                </div>
              )}

              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.65rem" }}>
                <button type="submit" disabled={emailSaving} className="rp-btn">
                  {emailSaving ? "Saving..." : "Update Email"}
                </button>
                <Link to="/dashboard" className="rp-btn-ghost">
                  Back to Dashboard
                </Link>
                <button type="button" onClick={handleSignOut} className="rp-btn-danger">
                  Sign out
                </button>
              </div>
            </form>
          </section>

          <section className="rp-card" aria-labelledby="password-heading">
            <h2 id="password-heading" style={{ fontSize: "1rem", fontWeight: 700, marginBottom: "1rem" }}>
              Change Password
            </h2>

            <form
              onSubmit={handlePasswordSubmit}
              style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}
            >
              <div>
                <label htmlFor="current-password" style={labelStyle}>
                  Current Password
                </label>
                <input
                  id="current-password"
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  style={inputStyle}
                />
              </div>

              <div>
                <label htmlFor="new-password" style={labelStyle}>
                  New Password
                </label>
                <input
                  id="new-password"
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  style={inputStyle}
                />
              </div>

              <div>
                <label htmlFor="confirm-password" style={labelStyle}>
                  Confirm New Password
                </label>
                <input
                  id="confirm-password"
                  type="password"
                  required
                  minLength={8}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  style={inputStyle}
                />
              </div>

              {passwordFeedback.text && (
                <div
                  role={passwordFeedback.type === "error" ? "alert" : "status"}
                  style={{
                    padding: "0.55rem 0.75rem",
                    borderRadius: 8,
                    fontFamily: "var(--font-m)",
                    fontSize: "0.78rem",
                    border:
                      passwordFeedback.type === "error"
                        ? "1px solid rgba(239, 68, 68, 0.35)"
                        : "1px solid rgba(16, 185, 129, 0.35)",
                    background:
                      passwordFeedback.type === "error"
                        ? "rgba(239, 68, 68, 0.08)"
                        : "rgba(16, 185, 129, 0.08)",
                    color: passwordFeedback.type === "error" ? "#b91c1c" : "#047857",
                  }}
                >
                  {passwordFeedback.text}
                </div>
              )}

              <div>
                <button type="submit" disabled={passwordSaving} className="rp-btn">
                  {passwordSaving ? "Updating..." : "Change Password"}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </div>
  );
};

export default Settings;
