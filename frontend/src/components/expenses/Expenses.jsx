import { useEffect, useState } from "react";
import {
  createExpense,
  createExpenseCategory,
  deleteExpense,
  fetchExpenseCategories,
  fetchExpenses,
  openExpenseReceipt,
  uploadExpenseReceipt,
} from "../../api/expenses";
import "./Expenses.css";

export default function Expenses({ refreshKey, onDataChanged }) {
  const [expenses, setExpenses] = useState([]);
  const [categories, setCategories] = useState([]);
  const [filters, setFilters] = useState({ startDate: "", endDate: "", category: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [receiptFile, setReceiptFile] = useState(null);
  const [newCategory, setNewCategory] = useState("");
  const [form, setForm] = useState({
    title: "",
    category: "Utilities",
    amount: "",
    expense_date: new Date().toISOString().slice(0, 10),
    notes: "",
  });

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [expensesData, catsData] = await Promise.all([
          fetchExpenses(filters),
          fetchExpenseCategories(),
        ]);
        if (active) {
          setExpenses(expensesData);
          setCategories(catsData);
          if (catsData.length > 0 && !catsData.some((c) => c.name === form.category)) {
            setForm((prev) => ({ ...prev, category: catsData[0].name }));
          }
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

  async function handleCreate(event) {
    event.preventDefault();
    setError("");
    try {
      const created = await createExpense({
        title: form.title,
        category: form.category,
        amount: Number(form.amount),
        expense_date: form.expense_date || null,
        notes: form.notes,
      });
      if (receiptFile) {
        await uploadExpenseReceipt(created.id, receiptFile);
      }
      setForm((prev) => ({ ...prev, title: "", amount: "", notes: "" }));
      setReceiptFile(null);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleAttachReceipt(expenseId, file) {
    if (!file) return;
    setError("");
    try {
      await uploadExpenseReceipt(expenseId, file);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleAddCategory(event) {
    event.preventDefault();
    if (!newCategory.trim()) return;
    setError("");
    try {
      await createExpenseCategory(newCategory.trim());
      setNewCategory("");
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete(expenseId) {
    setError("");
    try {
      await deleteExpense(expenseId);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  const totalExpenses = expenses.reduce((sum, e) => sum + Number(e.amount), 0);

  return (
    <section className="module-card expenses-module">
      <div className="module-header">
        <div>
          <h3>Store Expenses &amp; Receipts</h3>
          <p className="module-subtitle">
            Seeded categories, date filters &amp; receipt attachments
          </p>
        </div>
        <span className="badge warning">${totalExpenses.toFixed(2)}</span>
      </div>

      {error && <div className="module-error">{error}</div>}

      <form className="expenses-form" onSubmit={handleCreate}>
        <input
          type="text"
          placeholder="Expense title (e.g. Cold Storage Power)"
          value={form.title}
          onChange={(e) => setForm({ ...form, title: e.target.value })}
          required
        />
        <select
          value={form.category}
          onChange={(e) => setForm({ ...form, category: e.target.value })}
        >
          {categories.map((cat) => (
            <option key={cat.id} value={cat.name}>
              {cat.name}
            </option>
          ))}
        </select>
        <input
          type="number"
          step="0.01"
          min="0.01"
          placeholder="Amount $"
          value={form.amount}
          onChange={(e) => setForm({ ...form, amount: e.target.value })}
          required
        />
        <input
          type="date"
          value={form.expense_date}
          onChange={(e) => setForm({ ...form, expense_date: e.target.value })}
        />
        <input
          type="text"
          placeholder="Notes (optional)"
          value={form.notes}
          onChange={(e) => setForm({ ...form, notes: e.target.value })}
        />
        <input
          type="file"
          accept=".png,.jpg,.jpeg,.webp,.pdf"
          onChange={(e) => setReceiptFile(e.target.files?.[0] || null)}
        />
        <button type="submit" className="primary-btn">
          + Add Expense
        </button>
      </form>

      <div className="expense-toolbar">
        <div className="expense-filters">
          <select
            value={filters.category}
            onChange={(e) => setFilters((prev) => ({ ...prev, category: e.target.value }))}
          >
            <option value="">All Categories</option>
            {categories.map((cat) => (
              <option key={cat.id} value={cat.name}>
                {cat.name}
              </option>
            ))}
          </select>
          <input
            type="date"
            value={filters.startDate}
            onChange={(e) => setFilters((prev) => ({ ...prev, startDate: e.target.value }))}
          />
          <input
            type="date"
            value={filters.endDate}
            onChange={(e) => setFilters((prev) => ({ ...prev, endDate: e.target.value }))}
          />
        </div>

        <form className="new-cat-form" onSubmit={handleAddCategory}>
          <input
            type="text"
            placeholder="Custom category..."
            value={newCategory}
            onChange={(e) => setNewCategory(e.target.value)}
          />
          <button type="submit" className="mini-btn">
            + Category
          </button>
        </form>
      </div>

      {loading ? (
        <p className="empty-text">Loading expenses...</p>
      ) : expenses.length === 0 ? (
        <p className="empty-text">No operating expenses matching filters.</p>
      ) : (
        <ul className="expense-list">
          {expenses.map((expense) => (
            <li key={expense.id} className="expense-item">
              <div>
                <strong>{expense.title}</strong>
                <div className="expense-meta">
                  {expense.category} · {expense.expense_date}
                  {expense.notes ? ` · ${expense.notes}` : ""}
                </div>
              </div>
              <div className="expense-right">
                <span className="expense-amount">-${Number(expense.amount).toFixed(2)}</span>
                {expense.has_receipt ? (
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => openExpenseReceipt(expense.id)}
                  >
                    View Receipt
                  </button>
                ) : (
                  <label className="mini-btn upload-label">
                    Attach
                    <input
                      type="file"
                      accept=".png,.jpg,.jpeg,.webp,.pdf"
                      hidden
                      onChange={(e) => handleAttachReceipt(expense.id, e.target.files?.[0])}
                    />
                  </label>
                )}
                <button
                  type="button"
                  className="mini-btn danger"
                  onClick={() => handleDelete(expense.id)}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
