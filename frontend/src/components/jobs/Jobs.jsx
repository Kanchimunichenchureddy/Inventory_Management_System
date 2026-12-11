import { useEffect, useState } from "react";
import {
  enqueueJob,
  fetchJobs,
  fetchNotifications,
  markNotificationRead,
  retryJob,
} from "../../api/jobs";
import "./Jobs.css";

export default function Jobs({ refreshKey, onDataChanged }) {
  const [jobs, setJobs] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [jobsData, notifsData] = await Promise.all([
          fetchJobs(),
          fetchNotifications(),
        ]);
        if (active) {
          setJobs(jobsData);
          setNotifications(notifsData);
        }
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [refreshKey]);

  async function handleEnqueue(jobType) {
    setError("");
    try {
      await enqueueJob({ job_type: jobType, max_attempts: 3, run_immediately: true });
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRetry(jobId) {
    setError("");
    try {
      await retryJob(jobId);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleMarkRead(notifId) {
    setError("");
    try {
      await markNotificationRead(notifId);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <section className="module-card jobs-module">
      <div className="module-header">
        <div>
          <h3>Async Jobs &amp; Notifications</h3>
          <p className="module-subtitle">
            Reconciliation worker, low-stock fan-out, dead-letter retries &amp; inbox
          </p>
        </div>
        <div className="jobs-actions">
          <button
            type="button"
            className="mini-btn"
            onClick={() => handleEnqueue("inventory_reconcile")}
          >
            Run Reconciler Job
          </button>
          <button
            type="button"
            className="primary-btn"
            onClick={() => handleEnqueue("low_stock_notify")}
          >
            Fan-Out Stock Alerts
          </button>
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}

      {loading ? (
        <p className="empty-text">Loading jobs &amp; notifications...</p>
      ) : (
        <div className="jobs-grid">
          <div className="jobs-pane">
            <h4>Job Runs ({jobs.length})</h4>
            {jobs.length === 0 ? (
              <p className="empty-text">No background jobs run yet.</p>
            ) : (
              <ul className="jobs-list">
                {jobs.map((job) => (
                  <li key={job.id} className="job-row">
                    <div>
                      <strong>{job.job_type}</strong>{" "}
                      <span
                        className={`badge ${
                          job.status === "succeeded"
                            ? "success"
                            : job.status === "dead_letter"
                              ? "danger"
                              : "warning"
                        }`}
                      >
                        {job.status}
                      </span>
                      <div className="job-meta">
                        Attempts: {job.attempts}/{job.max_attempts}
                        {job.result_json ? ` · ${job.result_json}` : ""}
                        {job.last_error ? ` · Error: ${job.last_error}` : ""}
                      </div>
                    </div>
                    {(job.status === "dead_letter" || job.status === "retrying") && (
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => handleRetry(job.id)}
                      >
                        Retry
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="jobs-pane">
            <h4>Notifications ({unreadCount} unread)</h4>
            {notifications.length === 0 ? (
              <p className="empty-text">No notifications yet.</p>
            ) : (
              <ul className="jobs-list">
                {notifications.map((n) => (
                  <li key={n.id} className={`job-row ${n.is_read ? "read-notif" : ""}`}>
                    <div>
                      <strong>{n.title}</strong>
                      <div className="job-meta">{n.message}</div>
                    </div>
                    {!n.is_read && (
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => handleMarkRead(n.id)}
                      >
                        Mark Read
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
