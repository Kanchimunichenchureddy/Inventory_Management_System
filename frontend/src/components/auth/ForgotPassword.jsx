import { useState } from "react";
import { forgotPassword, resetPassword } from "../../api/auth";
import "./Auth.css";

export default function ForgotPassword({ onSwitchToLogin }) {
  const [step, setStep] = useState("request");
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleRequest(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    setLoading(true);
    try {
      const data = await forgotPassword({ email });
      setMessage(data.message);
      if (data.dev_reset_token) {
        setToken(data.dev_reset_token);
      }
      setStep("reset");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleReset(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    setLoading(true);
    try {
      const data = await resetPassword({ token, new_password: newPassword });
      setMessage(data.message);
      setStep("done");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-card">
      <h2>Reset Password</h2>
      <p className="auth-subtitle">
        {step === "request"
          ? "Enter your account email to generate a reset token"
          : step === "reset"
            ? "Enter the reset token and choose a new password"
            : "Your password has been updated"}
      </p>

      {error && <div className="auth-error">{error}</div>}
      {message && <div className="auth-success">{message}</div>}

      {step === "request" && (
        <form className="auth-form" onSubmit={handleRequest}>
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
          <button type="submit" className="auth-btn" disabled={loading}>
            {loading ? "Generating..." : "Send Reset Token"}
          </button>
        </form>
      )}

      {step === "reset" && (
        <form className="auth-form" onSubmit={handleReset}>
          <label>
            Reset Token
            <input
              type="text"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste reset token"
              required
            />
          </label>
          <label>
            New Password
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="At least 6 characters"
              minLength={6}
              required
            />
          </label>
          <button type="submit" className="auth-btn" disabled={loading}>
            {loading ? "Updating..." : "Update Password"}
          </button>
        </form>
      )}

      <p className="auth-switch">
        Remembered your password?{" "}
        <button type="button" className="link-btn" onClick={onSwitchToLogin}>
          Back to Sign In
        </button>
      </p>
    </div>
  );
}
