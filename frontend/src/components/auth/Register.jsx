import { useState } from "react";
import { registerUser } from "../../api/auth";
import "./Auth.css";

export default function Register({ onSuccess, onSwitchToLogin }) {
  const [role, setRole] = useState("owner");
  const [fullName, setFullName] = useState("");
  const [storeName, setStoreName] = useState("");
  const [inviteToken, setInviteToken] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const isOwner = role === "owner";

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const payload = {
        full_name: fullName,
        email,
        password,
        role,
        ...(isOwner
          ? { store_name: storeName || "My Grocery Store" }
          : { invite_token: inviteToken.trim() }),
      };
      await registerUser(payload);
      onSuccess();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-card">
      <h2>Create Account</h2>
      <p className="auth-subtitle">
        {isOwner
          ? "Register as a Store Owner / Admin to launch a new store"
          : "Join an existing store using your Invite Token"}
      </p>

      {error && <div className="auth-error">{error}</div>}

      <form className="auth-form" onSubmit={handleSubmit}>
        <label>
          Account Role
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="owner">Owner / Admin (Create New Store)</option>
            <option value="manager">Manager (Join Store via Invite)</option>
            <option value="sales_staff">Sales Staff (Join Store via Invite)</option>
            <option value="inventory_staff">Inventory Staff (Join Store via Invite)</option>
          </select>
        </label>

        {!isOwner && (
          <p className="auth-role-hint">
            Ask your Store Owner/Manager for an Invite Token (from <strong>Store &amp; Team</strong>
            ), or have them create your login directly inside the app.
          </p>
        )}

        <label>
          Full Name
          <input
            type="text"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Alex Rivera"
            required
          />
        </label>

        {isOwner ? (
          <label>
            Store Name
            <input
              type="text"
              value={storeName}
              onChange={(e) => setStoreName(e.target.value)}
              placeholder="FreshMart Grocery"
              required
            />
          </label>
        ) : (
          <label>
            Store Invite Token
            <input
              type="text"
              value={inviteToken}
              onChange={(e) => setInviteToken(e.target.value)}
              placeholder="Paste invite token from your Store Owner"
              required
            />
          </label>
        )}

        <label>
          Email
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder={isOwner ? "owner@freshmart.com" : "manager@freshmart.com"}
            required
          />
        </label>

        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="At least 6 characters"
            minLength={6}
            required
          />
        </label>

        <button type="submit" className="auth-btn" disabled={loading}>
          {loading
            ? "Creating account..."
            : isOwner
              ? "Register & Create Store"
              : "Register & Join Store"}
        </button>
      </form>

      <p className="auth-switch">
        Already registered?{" "}
        <button type="button" className="link-btn" onClick={onSwitchToLogin}>
          Sign in
        </button>
      </p>
    </div>
  );
}
