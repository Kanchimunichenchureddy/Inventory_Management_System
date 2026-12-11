import { useState } from "react";
import { loginUser } from "../../api/auth";
import "./Auth.css";

export default function Login({ onSuccess, onSwitchToRegister, onSwitchToForgot }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      await loginUser({ email, password });
      onSuccess();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-card">
      <h2>Sign In</h2>
      <p className="auth-subtitle">Access your Grocery Management &amp; AI dashboard</p>

      {error && <div className="auth-error">{error}</div>}

      <form className="auth-form" onSubmit={handleSubmit}>
        <label>
          Email
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="owner@freshmart.com"
            required
          />
        </label>

        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••"
            required
          />
        </label>

        <div className="auth-inline-row">
          <button type="button" className="link-btn" onClick={onSwitchToForgot}>
            Forgot password?
          </button>
        </div>

        <button type="submit" className="auth-btn" disabled={loading}>
          {loading ? "Signing in..." : "Sign In"}
        </button>
      </form>

      <p className="auth-switch">
        New store owner?{" "}
        <button type="button" className="link-btn" onClick={onSwitchToRegister}>
          Create an account
        </button>
      </p>
    </div>
  );
}
