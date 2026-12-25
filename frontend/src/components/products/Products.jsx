import { useEffect, useState } from "react";
import { fetchCategories } from "../../api/categories";
import {
  archiveProduct,
  deleteProduct,
  fetchProductCatalog,
  restoreProduct,
  updateProduct,
} from "../../api/products";
import "./Products.css";

const DEFAULT_CATEGORIES = ["Produce", "Dairy", "Bakery", "Beverages", "Pantry", "Meat", "Frozen", "General"];

const EMPTY_FORM = {
  name: "",
  sku: "",
  barcode: "",
  category_id: "",
  category: "Produce",
  unit: "kg",
  cost_price: "",
  selling_price: "",
  stock_quantity: "0",
  low_stock_threshold: "10",
};

function readInitialFilters() {
  const params = new URLSearchParams(window.location.search);
  return {
    search: params.get("search") || "",
    category: params.get("category") || "",
    includeArchived: params.get("archived") === "true",
    lowStockOnly: params.get("low_stock") === "true",
    page: Math.max(1, Number(params.get("page") || 1)),
  };
}

export default function Products({ refreshKey, activeRole, onDataChanged }) {
  const [catalog, setCatalog] = useState({ items: [], total: 0, page: 1, page_size: 8, total_pages: 1 });
  const [categories, setCategories] = useState([]);
  const [filters, setFilters] = useState(readInitialFilters);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [form, setForm] = useState(EMPTY_FORM);
  const [editingId, setEditingId] = useState(null);

  const canWrite = activeRole === "owner" || activeRole === "manager";

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (filters.search) params.set("search", filters.search);
    else params.delete("search");
    if (filters.category) params.set("category", filters.category);
    else params.delete("category");
    if (filters.includeArchived) params.set("archived", "true");
    else params.delete("archived");
    if (filters.lowStockOnly) params.set("low_stock", "true");
    else params.delete("low_stock");
    if (filters.page > 1) params.set("page", String(filters.page));
    else params.delete("page");

    const qs = params.toString();
    const hash = window.location.hash || "";
    const nextUrl = qs ? `${window.location.pathname}?${qs}${hash}` : `${window.location.pathname}${hash}`;
    window.history.replaceState(null, "", nextUrl);
  }, [filters]);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [catalogData, catsData] = await Promise.all([
          fetchProductCatalog({
            search: filters.search,
            category: filters.category,
            includeArchived: filters.includeArchived,
            lowStockOnly: filters.lowStockOnly,
            page: filters.page,
            pageSize: 8,
          }),
          fetchCategories(),
        ]);
        if (active) {
          setCatalog(catalogData);
          setCategories(catsData);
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
  }, [refreshKey, filters]);

  function startEdit(product) {
    setError("");
    setNotice("");
    setEditingId(product.id);
    setForm({
      name: product.name || "",
      sku: product.sku || "",
      barcode: product.barcode || "",
      category_id: product.category_id ? String(product.category_id) : "",
      category: product.category || "General",
      unit: product.unit || "pcs",
      cost_price: String(product.cost_price ?? 0),
      selling_price: String(product.selling_price ?? 0),
      stock_quantity: String(product.stock_quantity ?? 0),
      low_stock_threshold: String(product.low_stock_threshold ?? 10),
    });
  }

  function cancelEdit() {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setError("");
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    setSaving(true);

    const payload = {
      name: form.name.trim(),
      sku: form.sku.trim(),
      barcode: form.barcode.trim() || null,
      category_id: form.category_id ? Number(form.category_id) : null,
      category: form.category,
      unit: form.unit.trim() || "pcs",
      cost_price: Number(form.cost_price || 0),
      selling_price: Number(form.selling_price || 0),
      stock_quantity: Number(form.stock_quantity || 0),
      low_stock_threshold: Number(form.low_stock_threshold || 10),
    };

    if (editingId === null) {
      setSaving(false);
      return;
    }

    try {
      const updated = await updateProduct(editingId, payload);
      setNotice(`Updated '${updated.name}' successfully.`);
      setEditingId(null);
      setForm(EMPTY_FORM);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleQuickRestock(product) {
    setError("");
    setNotice("");
    try {
      await updateProduct(product.id, {
        stock_quantity: product.stock_quantity + 10,
      });
      setNotice(`Added +10 ${product.unit} to '${product.name}'.`);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleArchiveToggle(product) {
    setError("");
    setNotice("");
    try {
      if (product.is_archived) {
        await restoreProduct(product.id);
        setNotice(`Restored '${product.name}' back to active products.`);
      } else {
        await archiveProduct(product.id);
        setNotice(`Archived '${product.name}'.`);
      }
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete(product) {
    if (
      !window.confirm(
        `Delete '${product.name}'?\n(If it has past sales or purchases, it will be safely archived instead.)`
      )
    ) {
      return;
    }
    setError("");
    setNotice("");
    try {
      const res = await deleteProduct(product.id);
      if (editingId === product.id) {
        cancelEdit();
      }
      setNotice(res.message || `Deleted '${product.name}'.`);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  const categoryChoices =
    categories.length > 0
      ? categories.map((c) => ({ id: c.id, name: c.name }))
      : DEFAULT_CATEGORIES.map((name) => ({ id: "", name }));

  const filterCategoryNames = Array.from(
    new Set([...DEFAULT_CATEGORIES, ...categories.map((c) => c.name)])
  );

  return (
    <section className="module-card products-module">
      <div className="module-header">
        <div>
          <h3>Products Catalog (View &amp; Edit)</h3>
          <p className="module-subtitle">
            New products enter automatically once purchased and received via{" "}
            <strong>Purchasing &amp; OCR</strong>. Edit prices, archive, or delete items here.
          </p>
        </div>
        <div className="products-header-actions">
          <span className="badge">{catalog.total} products</span>
        </div>
      </div>

      {error && <div className="module-error">{error}</div>}
      {notice && <div className="module-notice">{notice}</div>}

      {canWrite && editingId !== null && (
        <form
          className="products-form-box editing"
          onSubmit={handleSubmit}
        >
          <div className="products-form-title">
            <strong>Editing Product: {form.name || `#${editingId}`}</strong>
            <button type="button" className="mini-btn" onClick={cancelEdit}>
              Cancel Edit
            </button>
          </div>

          <div className="products-form">
            <label className="field-group">
              <span>Product Name *</span>
              <input
                type="text"
                placeholder="e.g. Fresh Milk"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                required
              />
            </label>

            <label className="field-group">
              <span>Item Code / SKU *</span>
              <input
                type="text"
                placeholder="e.g. MLK-001"
                value={form.sku}
                onChange={(e) => setForm({ ...form, sku: e.target.value })}
                required
              />
            </label>

            <label className="field-group">
              <span>Barcode (optional)</span>
              <input
                type="text"
                placeholder="Scan or type barcode"
                value={form.barcode}
                onChange={(e) => setForm({ ...form, barcode: e.target.value })}
              />
            </label>

            <label className="field-group">
              <span>Category</span>
              <select
                value={form.category_id ? `id:${form.category_id}` : `name:${form.category}`}
                onChange={(e) => {
                  const val = e.target.value;
                  if (val.startsWith("id:")) {
                    const catId = Number(val.slice(3));
                    const matched = categories.find((c) => c.id === catId);
                    setForm({
                      ...form,
                      category_id: String(catId),
                      category: matched ? matched.name : form.category,
                    });
                  } else {
                    setForm({ ...form, category_id: "", category: val.slice(5) });
                  }
                }}
              >
                {categoryChoices.map((c) => (
                  <option key={`${c.id}-${c.name}`} value={c.id ? `id:${c.id}` : `name:${c.name}`}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="field-group">
              <span>Unit *</span>
              <input
                type="text"
                placeholder="kg, pcs, L, pack"
                value={form.unit}
                onChange={(e) => setForm({ ...form, unit: e.target.value })}
                required
              />
            </label>

            <label className="field-group">
              <span>Buying Cost *</span>
              <input
                type="number"
                step="0.01"
                min="0"
                placeholder="0.00"
                value={form.cost_price}
                onChange={(e) => setForm({ ...form, cost_price: e.target.value })}
                required
              />
            </label>

            <label className="field-group">
              <span>Selling Price *</span>
              <input
                type="number"
                step="0.01"
                min="0"
                placeholder="0.00"
                value={form.selling_price}
                onChange={(e) => setForm({ ...form, selling_price: e.target.value })}
                required
              />
            </label>

            <label className="field-group">
              <span>{editingId !== null ? "Current Stock *" : "Starting Stock *"}</span>
              <input
                type="number"
                min="0"
                placeholder="0"
                value={form.stock_quantity}
                onChange={(e) => setForm({ ...form, stock_quantity: e.target.value })}
                required
              />
            </label>

            <label className="field-group">
              <span>Low Stock Alert *</span>
              <input
                type="number"
                min="0"
                placeholder="10"
                value={form.low_stock_threshold}
                onChange={(e) => setForm({ ...form, low_stock_threshold: e.target.value })}
                required
              />
            </label>

            <div className="field-submit">
              <button type="submit" className="primary-btn" disabled={saving}>
                {saving
                  ? "Saving..."
                  : editingId !== null
                  ? "Save Product Changes"
                  : "+ Add Product"}
              </button>
            </div>
          </div>
        </form>
      )}

      <div className="products-filters">
        <input
          type="search"
          placeholder="Search product name, SKU, or barcode..."
          value={filters.search}
          onChange={(e) => setFilters((prev) => ({ ...prev, search: e.target.value, page: 1 }))}
        />
        <select
          value={filters.category}
          onChange={(e) => setFilters((prev) => ({ ...prev, category: e.target.value, page: 1 }))}
        >
          <option value="">All Categories</option>
          {filterCategoryNames.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <label className="filter-check">
          <input
            type="checkbox"
            checked={filters.lowStockOnly}
            onChange={(e) =>
              setFilters((prev) => ({ ...prev, lowStockOnly: e.target.checked, page: 1 }))
            }
          />
          Low stock only
        </label>
        <label className="filter-check">
          <input
            type="checkbox"
            checked={filters.includeArchived}
            onChange={(e) =>
              setFilters((prev) => ({ ...prev, includeArchived: e.target.checked, page: 1 }))
            }
          />
          Show archived
        </label>
      </div>

      {loading ? (
        <p className="empty-text">Loading products...</p>
      ) : catalog.items.length === 0 ? (
        <p className="empty-text">
          No products in your catalog yet. Purchase &amp; receive items under{" "}
          <strong>Purchasing &amp; OCR</strong> to add them here!
        </p>
      ) : (
        <>
          <div className="table-wrap">
            <table className="products-table">
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Category</th>
                  <th>Cost / Price</th>
                  <th>Stock</th>
                  {canWrite && <th>Actions</th>}
                </tr>
              </thead>
              <tbody>
                {catalog.items.map((product) => {
                  const isLow = product.stock_quantity <= product.low_stock_threshold;
                  const isEditingThis = editingId === product.id;
                  return (
                    <tr
                      key={product.id}
                      className={`${product.is_archived ? "archived-row" : ""} ${
                        isEditingThis ? "editing-row" : ""
                      }`}
                    >
                      <td>
                        <strong>{product.name}</strong>{" "}
                        {product.is_archived && <span className="badge warning">Archived</span>}
                        <div className="sku-meta">
                          SKU: {product.sku}
                          {product.barcode ? ` · Barcode: ${product.barcode}` : ""}
                        </div>
                      </td>
                      <td>{product.category}</td>
                      <td>
                        ${product.cost_price.toFixed(2)} /{" "}
                        <strong>${product.selling_price.toFixed(2)}</strong>
                      </td>
                      <td>
                        <span className={`stock-pill ${isLow ? "low" : "ok"}`}>
                          {product.stock_quantity} {product.unit}
                        </span>
                      </td>
                      {canWrite && (
                        <td className="row-actions">
                          <button
                            type="button"
                            className="mini-btn"
                            onClick={() => startEdit(product)}
                          >
                            Edit
                          </button>
                          {!product.is_archived && (
                            <button
                              type="button"
                              className="mini-btn"
                              onClick={() => handleQuickRestock(product)}
                              title="Add 10 units to stock"
                            >
                              +10
                            </button>
                          )}
                          <button
                            type="button"
                            className="mini-btn"
                            onClick={() => handleArchiveToggle(product)}
                          >
                            {product.is_archived ? "Restore" : "Archive"}
                          </button>
                          <button
                            type="button"
                            className="mini-btn danger"
                            onClick={() => handleDelete(product)}
                          >
                            Delete
                          </button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="pagination-bar">
            <button
              type="button"
              className="mini-btn"
              disabled={catalog.page <= 1}
              onClick={() => setFilters((prev) => ({ ...prev, page: Math.max(1, prev.page - 1) }))}
            >
              Prev
            </button>
            <span>
              Page {catalog.page} of {catalog.total_pages}
            </span>
            <button
              type="button"
              className="mini-btn"
              disabled={catalog.page >= catalog.total_pages}
              onClick={() =>
                setFilters((prev) => ({
                  ...prev,
                  page: Math.min(catalog.total_pages, prev.page + 1),
                }))
              }
            >
              Next
            </button>
          </div>
        </>
      )}
    </section>
  );
}
