import { useEffect, useMemo, useState } from "react";
import {
  clearSessionState,
  getActiveBusinessId,
  getCurrentUser,
  logoutUser,
  setActiveBusinessId,
} from "./api/auth";
import { fetchMyBusinesses } from "./api/businesses";
import Admin from "./components/admin/Admin";
import AiInsights from "./components/ai_insights/AiInsights";
import Analytics from "./components/analytics/Analytics";
import Anomalies from "./components/anomalies/Anomalies";
import Audit from "./components/audit/Audit";
import ForgotPassword from "./components/auth/ForgotPassword";
import Login from "./components/auth/Login";
import Register from "./components/auth/Register";
import Businesses from "./components/businesses/Businesses";
import Categories from "./components/categories/Categories";
import Dashboard from "./components/dashboard/Dashboard";
import Expenses from "./components/expenses/Expenses";
import Forecasts from "./components/forecasts/Forecasts";
import Inventory from "./components/inventory/Inventory";
import Invoices from "./components/invoices/Invoices";
import Jobs from "./components/jobs/Jobs";
import Products from "./components/products/Products";
import Purchases from "./components/purchases/Purchases";
import Sales from "./components/sales/Sales";
import Suppliers from "./components/suppliers/Suppliers";
import "./App.css";

const WORKFLOW_STEPS = [
  {
    step: "1",
    title: "Purchase / Scan Bill",
    desc: "Upload a supplier invoice (OCR) or create a Purchase Order with your Selling Price.",
    page: "purchasing",
    sub: "invoices",
    fallbackPage: "inventory",
    fallbackSub: "ledger",
    cta: "Scan Invoice",
    fallbackCta: "Check Stock",
    financeOnly: true,
  },
  {
    step: "2",
    title: "Receive into Catalog",
    desc: "Receive your Purchase Order so products appear automatically in Products & Inventory.",
    page: "purchasing",
    sub: "purchases",
    fallbackPage: "catalog",
    fallbackSub: "products",
    cta: "Receive PO",
    fallbackCta: "View Products",
    financeOnly: true,
  },
  {
    step: "3",
    title: "Sell at POS",
    desc: "Scan items or search SKU, apply tax automatically, and print receipts.",
    page: "sales",
    sub: "pos",
    cta: "Open POS",
    financeOnly: false,
  },
  {
    step: "4",
    title: "Ask Gemini AI",
    desc: "Get grounded stock insights, 7-day demand forecasts & anomaly alerts.",
    page: "intelligence",
    sub: "assistant",
    cta: "Ask Assistant",
    financeOnly: false,
  },
];

function formatRoleLabel(role) {
  if (role === "owner") return "Owner / Admin";
  if (role === "manager") return "Manager";
  if (role === "inventory_staff") return "Inventory Staff";
  if (role === "sales_staff" || role === "staff") return "Sales Staff";
  return role || "Sales Staff";
}

function parseHashRoute() {
  const raw = window.location.hash.replace(/^#\/?/, "").trim();
  if (!raw) return { page: "overview", sub: "" };
  const [page, sub = ""] = raw.split("/");
  return { page: page || "overview", sub };
}

export default function App() {
  const [user, setUser] = useState(null);
  const [businesses, setBusinesses] = useState([]);
  const [activeBusinessId, setActiveBizIdState] = useState(() => {
    const saved = getActiveBusinessId();
    return saved ? Number(saved) : null;
  });
  const [authMode, setAuthMode] = useState("login");
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);
  const [theme, setTheme] = useState(() => localStorage.getItem("grocery_theme") || "light");
  const [showGuide, setShowGuide] = useState(
    () => localStorage.getItem("grocery_show_guide") !== "false"
  );
  const [route, setRoute] = useState(() => parseHashRoute());
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("grocery_theme", theme);
  }, [theme]);

  useEffect(() => {
    function onHashChange() {
      setRoute(parseHashRoute());
    }
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  async function loadSession() {
    try {
      const profile = await getCurrentUser();
      const bizList = await fetchMyBusinesses();
      setUser(profile);
      setBusinesses(bizList);

      const savedId = getActiveBusinessId();
      const matched = bizList.find((b) => String(b.id) === String(savedId));
      const resolvedId = matched ? matched.id : bizList[0]?.id ?? null;
      setActiveBusinessId(resolvedId);
      setActiveBizIdState(resolvedId);
    } catch {
      clearSessionState();
      setUser(null);
      setBusinesses([]);
    } finally {
      setCheckingAuth(false);
    }
  }

  useEffect(() => {
    loadSession();
  }, []);

  function triggerRefresh() {
    setRefreshKey((prev) => prev + 1);
  }

  async function handleBusinessUpdated() {
    try {
      const bizList = await fetchMyBusinesses();
      setBusinesses(bizList);
    } catch {
      // handled by child components
    }
    triggerRefresh();
  }

  function handleSwitchBusiness(businessId) {
    setActiveBusinessId(Number(businessId));
    setActiveBizIdState(Number(businessId));
    triggerRefresh();
  }

  async function handleLogout() {
    await logoutUser();
    setUser(null);
    setBusinesses([]);
    setActiveBizIdState(null);
    setAuthMode("login");
  }

  function toggleGuide() {
    setShowGuide((prev) => {
      const next = !prev;
      localStorage.setItem("grocery_show_guide", String(next));
      return next;
    });
  }

  function navigateTo(page, sub = "") {
    const nextHash = sub ? `#${page}/${sub}` : `#${page}`;
    if (window.location.hash !== nextHash) {
      window.location.hash = nextHash;
    }
    setRoute({ page, sub });
    setMobileNavOpen(false);
  }

  const activeBusiness = businesses.find((b) => b.id === activeBusinessId) || businesses[0] || null;
  const activeRole = activeBusiness?.role || "sales_staff";
  const activeTaxRate = activeBusiness?.tax_rate || 0;
  const isOwner = activeRole === "owner";
  const isManager = activeRole === "manager";
  const canManageFinance = isOwner || isManager;

  const navSections = useMemo(() => {
    return [
      {
        group: "Daily Operations",
        items: [
          {
            id: "overview",
            label: "Overview",
            tag: "Home",
            description: "Store KPIs, revenue trends, and your quick-start workflow.",
            subTabs: [],
          },
          {
            id: "sales",
            label: "POS Counter",
            tag: "Sell",
            description: "Fast counter checkout, cart totals, tax, and receipt printing.",
            subTabs: [],
          },
        ],
      },
      {
        group: "Catalog & Stock",
        items: [
          {
            id: "catalog",
            label: "Catalog",
            tag: "SKUs",
            description: "Manage products, prices, barcodes, and category hierarchy.",
            subTabs: [
              { id: "products", label: "Products" },
              { id: "categories", label: "Categories" },
            ],
          },
          {
            id: "inventory",
            label: "Inventory",
            tag: "Stock",
            description: "Live stock levels, low-stock alerts, adjustments, and stock ledger.",
            subTabs: [],
          },
          ...(canManageFinance
            ? [
                {
                  id: "purchasing",
                  label: "Purchasing & OCR",
                  tag: "Restock",
                  description:
                    "Scan vendor invoices with Gemini OCR, receive purchase orders, and manage suppliers.",
                  subTabs: [
                    { id: "invoices", label: "Invoice OCR (AI)" },
                    { id: "purchases", label: "Purchase Orders" },
                    { id: "suppliers", label: "Suppliers" },
                  ],
                },
              ]
            : []),
        ],
      },
      {
        group: "Finance & AI",
        items: [
          ...(canManageFinance
            ? [
                {
                  id: "expenses",
                  label: "Expenses",
                  tag: "Spend",
                  description: "Track rent, utilities, payroll, and attach expense receipts.",
                  subTabs: [],
                },
              ]
            : []),
          {
            id: "intelligence",
            label: "AI & Analytics",
            tag: "Gemini",
            description:
              "Ask Gemini AI grounded questions, run 7-day demand forecasts, and monitor alerts.",
            subTabs: [
              { id: "assistant", label: "AI Assistant" },
              { id: "forecasts", label: "Demand Forecasts" },
              { id: "analytics", label: "Analytics & P&L" },
              ...(canManageFinance ? [{ id: "anomalies", label: "Anomaly Alerts" }] : []),
            ],
          },
        ],
      },
      {
        group: "Administration",
        items: [
          {
            id: "settings",
            label: isManager ? "Manage Staff" : "Store & Team",
            tag: isManager ? "Staff" : "Setup",
            description: isManager
              ? "Invite, update roles, and remove Sales Staff or Inventory Staff."
              : "Manage branches, tax rate, staff roles, background jobs, and audit logs.",
            subTabs: [
              { id: "businesses", label: isManager ? "Staff & Stores" : "Shop & Team" },
              ...(canManageFinance ? [{ id: "jobs", label: "Background Jobs" }] : []),
              ...(isOwner ? [{ id: "audit", label: "Audit Log" }] : []),
              ...(user?.is_platform_admin ? [{ id: "admin", label: "Platform Admin" }] : []),
            ],
          },
        ],
      },
    ];
  }, [canManageFinance, isOwner, user?.is_platform_admin]);

  const allNavItems = useMemo(
    () => navSections.flatMap((section) => section.items),
    [navSections]
  );

  const currentPage =
    allNavItems.find((item) => item.id === route.page) || allNavItems[0];

  const activeSubTab = useMemo(() => {
    if (!currentPage?.subTabs?.length) return "";
    const matched = currentPage.subTabs.find((tab) => tab.id === route.sub);
    return matched ? matched.id : currentPage.subTabs[0].id;
  }, [currentPage, route.sub]);

  if (checkingAuth) {
    return <div className="app-loading">Loading Grocery Management System...</div>;
  }

  if (!user) {
    return (
      <div className="auth-shell">
        <div className="auth-topbar">
          <div>
            <h1>ShopSight AI</h1>
            <p className="auth-brand-sub">Grocery Management &amp; Gemini Intelligence</p>
          </div>
          <button
            type="button"
            className="theme-btn"
            onClick={() => setTheme(theme === "light" ? "dark" : "light")}
          >
            {theme === "light" ? "Dark Mode" : "Light Mode"}
          </button>
        </div>
        {authMode === "login" && (
          <Login
            onSuccess={loadSession}
            onSwitchToRegister={() => setAuthMode("register")}
            onSwitchToForgot={() => setAuthMode("forgot")}
          />
        )}
        {authMode === "register" && (
          <Register
            onSuccess={loadSession}
            onSwitchToLogin={() => setAuthMode("login")}
          />
        )}
        {authMode === "forgot" && (
          <ForgotPassword onSwitchToLogin={() => setAuthMode("login")} />
        )}
      </div>
    );
  }

  function renderPageContent() {
    switch (currentPage.id) {
      case "overview":
        return (
          <div className="page-stack">
            <section className="guide-card">
              <div className="guide-head">
                <div>
                  <h2>Store Workflow Guide</h2>
                  <p>
                    Follow these 4 steps to run your grocery shop smoothly from setup to daily AI
                    insights.
                  </p>
                </div>
                <button type="button" className="mini-btn" onClick={toggleGuide}>
                  {showGuide ? "Hide Guide" : "Show Guide"}
                </button>
              </div>
              {showGuide && (
                <div className="guide-steps">
                  {WORKFLOW_STEPS.map((item) => {
                    const targetPage =
                      item.financeOnly && !canManageFinance ? item.fallbackPage : item.page;
                    const targetSub =
                      item.financeOnly && !canManageFinance ? item.fallbackSub : item.sub;
                    const cta =
                      item.financeOnly && !canManageFinance ? item.fallbackCta : item.cta;
                    return (
                      <div key={item.step} className="guide-step-card">
                        <div className="guide-step-top">
                          <span className="guide-step-num">{item.step}</span>
                          <strong>{item.title}</strong>
                        </div>
                        <p>{item.desc}</p>
                        <button
                          type="button"
                          className="guide-link-btn"
                          onClick={() => navigateTo(targetPage, targetSub)}
                        >
                          {cta} →
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {isManager && (
              <section className="role-scope-card">
                <div className="role-scope-head">
                  <div>
                    <h3>Manager Control Panel</h3>
                    <p className="module-subtitle">
                      Full store management for{" "}
                      <strong>{activeBusiness ? activeBusiness.name : user.store_name}</strong>
                    </p>
                  </div>
                  <span className="badge success">Manager Role</span>
                </div>
                <div className="role-scope-pills">
                  <span className="scope-pill allow">✓ Manage Products</span>
                  <span className="scope-pill allow">✓ Manage Staff (Sales &amp; Inventory)</span>
                  <span className="scope-pill allow">✓ Record Sales (POS)</span>
                  <span className="scope-pill allow">✓ Manage Purchases</span>
                  <span className="scope-pill allow">✓ Update Inventory</span>
                  <span className="scope-pill allow">✓ Full Analytics &amp; AI</span>
                  <span className="scope-pill deny">✕ Manage Platform (Admin Only)</span>
                </div>
                <div className="role-scope-actions">
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => navigateTo("settings", "businesses")}
                  >
                    Manage Staff →
                  </button>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => navigateTo("purchasing", "purchases")}
                  >
                    Purchase Orders →
                  </button>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => navigateTo("intelligence", "analytics")}
                  >
                    Full Analytics →
                  </button>
                </div>
              </section>
            )}

            <section className="quick-actions-row">
              <button
                type="button"
                className="quick-action-btn primary"
                onClick={() => navigateTo("sales")}
              >
                + New POS Sale
              </button>
              {canManageFinance ? (
                <button
                  type="button"
                  className="quick-action-btn"
                  onClick={() => navigateTo("purchasing", "purchases")}
                >
                  + New Purchase Order
                </button>
              ) : (
                <button
                  type="button"
                  className="quick-action-btn"
                  onClick={() => navigateTo("catalog", "products")}
                >
                  View Products
                </button>
              )}
              <button
                type="button"
                className="quick-action-btn"
                onClick={() => navigateTo("inventory")}
              >
                Review Stock &amp; Alerts
              </button>
              {canManageFinance && (
                <button
                  type="button"
                  className="quick-action-btn"
                  onClick={() => navigateTo("purchasing", "invoices")}
                >
                  Scan Vendor Bill (OCR)
                </button>
              )}
              <button
                type="button"
                className="quick-action-btn"
                onClick={() => navigateTo("intelligence", "assistant")}
              >
                Ask Gemini Assistant
              </button>
            </section>

            {canManageFinance ? (
              <>
                <Dashboard refreshKey={refreshKey} />
                <Products
                  refreshKey={refreshKey}
                  activeRole={activeRole}
                  onDataChanged={triggerRefresh}
                />
              </>
            ) : (
              <div className="module-card">
                <div className="module-header">
                  <div>
                    <h3>Welcome, {user.full_name}</h3>
                    <p className="module-subtitle">
                      You are signed in with <strong>staff</strong> access at{" "}
                      {activeBusiness ? activeBusiness.name : user.store_name}. Use the quick actions
                      above to open the POS Counter, manage stock, or ask the AI Assistant.
                    </p>
                  </div>
                  <span className="badge info">Staff Workspace</span>
                </div>
              </div>
            )}
          </div>
        );

      case "sales":
        return (
          <Sales
            refreshKey={refreshKey}
            activeRole={activeRole}
            taxRate={activeTaxRate}
            onDataChanged={triggerRefresh}
          />
        );

      case "catalog":
        return activeSubTab === "categories" ? (
          <Categories
            refreshKey={refreshKey}
            activeRole={activeRole}
            onDataChanged={triggerRefresh}
          />
        ) : (
          <Products
            refreshKey={refreshKey}
            activeRole={activeRole}
            onDataChanged={triggerRefresh}
          />
        );

      case "inventory":
        return (
          <Inventory
            refreshKey={refreshKey}
            activeRole={activeRole}
            onDataChanged={triggerRefresh}
          />
        );

      case "purchasing":
        if (activeSubTab === "purchases") {
          return <Purchases refreshKey={refreshKey} onDataChanged={triggerRefresh} />;
        }
        if (activeSubTab === "suppliers") {
          return <Suppliers refreshKey={refreshKey} onDataChanged={triggerRefresh} />;
        }
        return <Invoices refreshKey={refreshKey} onDataChanged={triggerRefresh} />;

      case "expenses":
        return <Expenses refreshKey={refreshKey} onDataChanged={triggerRefresh} />;

      case "intelligence":
        if (activeSubTab === "forecasts") {
          return (
            <Forecasts
              refreshKey={refreshKey}
              activeRole={activeRole}
              onDataChanged={triggerRefresh}
            />
          );
        }
        if (activeSubTab === "analytics") {
          return <Analytics refreshKey={refreshKey} activeRole={activeRole} />;
        }
        if (activeSubTab === "anomalies" && canManageFinance) {
          return <Anomalies refreshKey={refreshKey} onDataChanged={triggerRefresh} />;
        }
        return <AiInsights refreshKey={refreshKey} />;

      case "settings":
        if (activeSubTab === "jobs" && canManageFinance) {
          return <Jobs refreshKey={refreshKey} onDataChanged={triggerRefresh} />;
        }
        if (activeSubTab === "audit" && isOwner) {
          return <Audit refreshKey={refreshKey} />;
        }
        if (activeSubTab === "admin" && user.is_platform_admin) {
          return <Admin refreshKey={refreshKey} onDataChanged={triggerRefresh} />;
        }
        return (
          <Businesses
            businesses={businesses}
            activeBusinessId={activeBusinessId}
            onSwitchBusiness={handleSwitchBusiness}
            onBusinessUpdated={handleBusinessUpdated}
          />
        );

      default:
        return null;
    }
  }

  return (
    <div className="workspace-layout">
      {mobileNavOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setMobileNavOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside className={`sidebar ${mobileNavOpen ? "open" : ""}`}>
        <div className="sidebar-brand">
          <div className="brand-mark">SS</div>
          <div>
            <strong>ShopSight AI</strong>
            <span>Grocery &amp; Gemini Ops</span>
          </div>
        </div>

        {businesses.length > 0 && (
          <div className="sidebar-store-box">
            <label htmlFor="store-switcher">Active Store</label>
            <select
              id="store-switcher"
              value={activeBusiness?.id ?? ""}
              onChange={(e) => handleSwitchBusiness(e.target.value)}
            >
              {businesses.map((biz) => (
                <option key={biz.id} value={biz.id}>
                  {biz.name} ({formatRoleLabel(biz.role)})
                </option>
              ))}
            </select>
          </div>
        )}

        <nav className="sidebar-nav" aria-label="Main navigation">
          {navSections.map((section) => (
            <div key={section.group} className="nav-group">
              <div className="nav-group-title">{section.group}</div>
              {section.items.map((item) => {
                const isActive = currentPage.id === item.id;
                const defaultSub = item.subTabs[0]?.id || "";
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`nav-item ${isActive ? "active" : ""}`}
                    onClick={() => navigateTo(item.id, defaultSub)}
                  >
                    <span>{item.label}</span>
                    <span className="nav-tag">{item.tag}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="user-card">
            <strong className="user-name">{user.full_name}</strong>
            <span className="user-email">{user.email}</span>
            <span className="badge info">{formatRoleLabel(activeRole)}</span>
          </div>
        </div>
      </aside>

      <div className="workspace-main">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="menu-toggle-btn"
              onClick={() => setMobileNavOpen((prev) => !prev)}
              aria-label="Toggle navigation menu"
            >
              ☰ Menu
            </button>
            <div>
              <h1>{currentPage.label}</h1>
              <p className="topbar-sub">{currentPage.description}</p>
            </div>
          </div>

          <div className="header-actions">
            <button
              type="button"
              className="theme-btn"
              onClick={() => setTheme(theme === "light" ? "dark" : "light")}
            >
              {theme === "light" ? "Dark Mode" : "Light Mode"}
            </button>
            <button type="button" className="logout-btn" onClick={handleLogout}>
              Sign Out
            </button>
          </div>
        </header>

        {currentPage.subTabs.length > 0 && (
          <div className="subtabs-bar" role="tablist" aria-label={`${currentPage.label} sections`}>
            {currentPage.subTabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={activeSubTab === tab.id}
                className={`subtab-btn ${activeSubTab === tab.id ? "active" : ""}`}
                onClick={() => navigateTo(currentPage.id, tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </div>
        )}

        <main className="page-content">{renderPageContent()}</main>
      </div>
    </div>
  );
}
