import { useEffect, useState } from "react";
import {
  acceptInvitation,
  createInvitation,
  createMemberAccount,
  fetchCurrentBusiness,
  onboardBusiness,
  removeMember,
  updateCurrentBusiness,
  updateMemberRole,
} from "../../api/businesses";
import "./Businesses.css";

export default function Businesses({
  businesses,
  activeBusinessId,
  onSwitchBusiness,
  onBusinessUpdated,
}) {
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [settingsForm, setSettingsForm] = useState({
    name: "",
    currency: "USD",
    timezone: "UTC",
    tax_rate: "0",
  });
  const [onboardForm, setOnboardForm] = useState({
    name: "",
    currency: "USD",
    timezone: "UTC",
    tax_rate: "0",
  });
  const [inviteForm, setInviteForm] = useState({ email: "", role: "sales_staff" });
  const [directMemberForm, setDirectMemberForm] = useState({
    full_name: "",
    email: "",
    password: "",
    role: "sales_staff",
  });
  const [acceptToken, setAcceptToken] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const data = await fetchCurrentBusiness();
        if (active) {
          setDetail(data);
          setSettingsForm({
            name: data.business.name,
            currency: data.business.currency,
            timezone: data.business.timezone,
            tax_rate: String(data.business.tax_rate),
          });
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
  }, [activeBusinessId]);

  async function refreshDetail() {
    const data = await fetchCurrentBusiness();
    setDetail(data);
  }

  async function handleSaveSettings(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      await updateCurrentBusiness({
        name: settingsForm.name,
        currency: settingsForm.currency,
        timezone: settingsForm.timezone,
        tax_rate: Number(settingsForm.tax_rate || 0),
      });
      await refreshDetail();
      onBusinessUpdated();
      setNotice("Store settings updated.");
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleOnboard(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      const created = await onboardBusiness({
        name: onboardForm.name,
        currency: onboardForm.currency,
        timezone: onboardForm.timezone,
        tax_rate: Number(onboardForm.tax_rate || 0),
      });
      setOnboardForm({ name: "", currency: "USD", timezone: "UTC", tax_rate: "0" });
      onSwitchBusiness(created.id);
      onBusinessUpdated();
      setNotice(`Store "${created.name}" onboarded!`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleInvite(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      const inv = await createInvitation(inviteForm);
      setInviteForm({ email: "", role: "sales_staff" });
      await refreshDetail();
      setNotice(`Invitation created for ${inv.email}. Share token: ${inv.invite_token}`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDirectMemberCreate(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      const created = await createMemberAccount(directMemberForm);
      setDirectMemberForm({ full_name: "", email: "", password: "", role: "sales_staff" });
      await refreshDetail();
      setNotice(
        `Created ${formatRole(created.role)} login for ${created.full_name} (${created.email}). They can sign in right away!`
      );
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleAcceptInvite(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    try {
      const joined = await acceptInvitation({ invite_token: acceptToken });
      setAcceptToken("");
      onSwitchBusiness(joined.id);
      onBusinessUpdated();
      setNotice(`Joined store "${joined.name}" as ${joined.role}.`);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRoleChange(memberId, role) {
    setError("");
    try {
      await updateMemberRole(memberId, { role });
      await refreshDetail();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRemoveMember(memberId) {
    setError("");
    try {
      await removeMember(memberId);
      await refreshDetail();
    } catch (err) {
      setError(err.message);
    }
  }

  const role = detail?.current_role || "sales_staff";
  const isOwner = role === "owner";
  const isManager = role === "manager";
  const canInvite = isOwner || isManager;

  function formatRole(r) {
    if (r === "owner") return "Owner / Admin";
    if (r === "manager") return "Manager";
    if (r === "inventory_staff") return "Inventory Staff";
    if (r === "sales_staff" || r === "staff") return "Sales Staff";
    return r;
  }

  function canModifyMember(member) {
    if (member.role === "owner") return false;
    if (isOwner) return true;
    if (isManager) return member.role !== "manager";
    return false;
  }

  return (
    <section className="module-card businesses-module">
      <div className="module-header">
        <div>
          <h3>Store &amp; Team Membership</h3>
          <p className="module-subtitle">
            Multi-tenant workspace isolation, store settings &amp; role permissions
          </p>
        </div>
        <div className="business-switcher-wrap">
          <select
            className="business-select"
            value={activeBusinessId || detail?.business?.id || ""}
            onChange={(e) => onSwitchBusiness(Number(e.target.value))}
          >
            {businesses.map((biz) => (
              <option key={biz.id} value={biz.id}>
                {biz.name} ({biz.role})
              </option>
            ))}
          </select>
          <span className="badge info">Role: {formatRole(role)}</span>
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}
      {notice && <div className="module-notice">{notice}</div>}

      {loading && !detail ? (
        <p className="empty-text">Loading store workspace...</p>
      ) : (
        detail && (
          <div className="business-grid">
            <div className="business-panel">
              <h4>Store Settings ({detail.business.slug})</h4>
              {isOwner ? (
                <form className="business-form" onSubmit={handleSaveSettings}>
                  <input
                    type="text"
                    placeholder="Store name"
                    value={settingsForm.name}
                    onChange={(e) => setSettingsForm({ ...settingsForm, name: e.target.value })}
                    required
                  />
                  <input
                    type="text"
                    placeholder="Currency (USD, INR)"
                    value={settingsForm.currency}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, currency: e.target.value })
                    }
                    required
                  />
                  <input
                    type="text"
                    placeholder="Timezone (UTC, Asia/Kolkata)"
                    value={settingsForm.timezone}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, timezone: e.target.value })
                    }
                    required
                  />
                  <input
                    type="number"
                    step="0.1"
                    min="0"
                    max="100"
                    placeholder="Tax %"
                    value={settingsForm.tax_rate}
                    onChange={(e) =>
                      setSettingsForm({ ...settingsForm, tax_rate: e.target.value })
                    }
                  />
                  <button type="submit" className="primary-btn">
                    Save Settings
                  </button>
                </form>
              ) : (
                <p className="empty-text">
                  Currency: <strong>{detail.business.currency}</strong> · Timezone:{" "}
                  <strong>{detail.business.timezone}</strong> · Tax:{" "}
                  <strong>{detail.business.tax_rate}%</strong> (Only owners can edit settings)
                </p>
              )}

              <h4 className="sub-heading">Onboard New Store</h4>
              <form className="business-form" onSubmit={handleOnboard}>
                <input
                  type="text"
                  placeholder="New store name"
                  value={onboardForm.name}
                  onChange={(e) => setOnboardForm({ ...onboardForm, name: e.target.value })}
                  required
                />
                <input
                  type="text"
                  placeholder="Currency (USD)"
                  value={onboardForm.currency}
                  onChange={(e) => setOnboardForm({ ...onboardForm, currency: e.target.value })}
                  required
                />
                <button type="submit" className="primary-btn">
                  + Create Store
                </button>
              </form>
            </div>

            <div className="business-panel">
              <h4>Team Members ({detail.members.length})</h4>
              <ul className="member-list">
                {detail.members.map((m) => (
                  <li key={m.id} className="member-item">
                    <div>
                      <strong>{m.full_name}</strong>
                      <div className="member-meta">{m.email}</div>
                    </div>
                    <div className="member-actions">
                      {canModifyMember(m) ? (
                        <>
                          <select
                            value={m.role === "staff" ? "sales_staff" : m.role}
                            onChange={(e) => handleRoleChange(m.id, e.target.value)}
                          >
                            <option value="sales_staff">Sales Staff</option>
                            <option value="inventory_staff">Inventory Staff</option>
                            {isOwner && <option value="manager">Manager</option>}
                          </select>
                          <button
                            type="button"
                            className="mini-btn danger"
                            onClick={() => handleRemoveMember(m.id)}
                          >
                            Remove
                          </button>
                        </>
                      ) : (
                        <span className="badge">{formatRole(m.role)}</span>
                      )}
                    </div>
                  </li>
                ))}
              </ul>

              {canInvite && (
                <>
                  <h4 className="sub-heading">
                    {isManager ? "Create Store Staff Login" : "Create Manager / Staff Login"}
                  </h4>
                  <form className="business-form" onSubmit={handleDirectMemberCreate}>
                    <input
                      type="text"
                      placeholder="Full name"
                      value={directMemberForm.full_name}
                      onChange={(e) =>
                        setDirectMemberForm({ ...directMemberForm, full_name: e.target.value })
                      }
                      required
                    />
                    <input
                      type="email"
                      placeholder="member@store.com"
                      value={directMemberForm.email}
                      onChange={(e) =>
                        setDirectMemberForm({ ...directMemberForm, email: e.target.value })
                      }
                      required
                    />
                    <input
                      type="password"
                      placeholder="Password (min 6 chars)"
                      minLength={6}
                      value={directMemberForm.password}
                      onChange={(e) =>
                        setDirectMemberForm({ ...directMemberForm, password: e.target.value })
                      }
                      required
                    />
                    <select
                      value={directMemberForm.role}
                      onChange={(e) =>
                        setDirectMemberForm({ ...directMemberForm, role: e.target.value })
                      }
                    >
                      {isOwner && <option value="manager">Manager (Full Store Ops)</option>}
                      <option value="sales_staff">Sales Staff (POS &amp; Limited Analytics)</option>
                      <option value="inventory_staff">
                        Inventory Staff (Stock &amp; Limited Purchases)
                      </option>
                    </select>
                    <button type="submit" className="primary-btn">
                      + Create Account
                    </button>
                  </form>

                  <h4 className="sub-heading">
                    {isManager ? "Or Send Staff Invite Token" : "Or Send Invite Token"}
                  </h4>
                  <form className="business-form" onSubmit={handleInvite}>
                    <input
                      type="email"
                      placeholder="teammate@store.com"
                      value={inviteForm.email}
                      onChange={(e) => setInviteForm({ ...inviteForm, email: e.target.value })}
                      required
                    />
                    <select
                      value={inviteForm.role}
                      onChange={(e) => setInviteForm({ ...inviteForm, role: e.target.value })}
                    >
                      <option value="sales_staff">Sales Staff (POS &amp; Limited Analytics)</option>
                      <option value="inventory_staff">
                        Inventory Staff (Stock &amp; Limited Purchases)
                      </option>
                      {isOwner && <option value="manager">Manager (Full Store Ops)</option>}
                    </select>
                    <button type="submit" className="primary-btn">
                      Send Invite
                    </button>
                  </form>
                </>
              )}

              {detail.invitations.length > 0 && (
                <div className="invite-list">
                  {detail.invitations.map((inv) => (
                    <div key={inv.id} className="invite-row">
                      <span>
                        {inv.email} ({inv.role})
                      </span>
                      <code className="invite-code">{inv.invite_token}</code>
                    </div>
                  ))}
                </div>
              )}

              <h4 className="sub-heading">Join Store via Invite Token</h4>
              <form className="business-form" onSubmit={handleAcceptInvite}>
                <input
                  type="text"
                  placeholder="Paste invite token"
                  value={acceptToken}
                  onChange={(e) => setAcceptToken(e.target.value)}
                  required
                />
                <button type="submit" className="primary-btn">
                  Accept Invite
                </button>
              </form>
            </div>
          </div>
        )
      )}
    </section>
  );
}
