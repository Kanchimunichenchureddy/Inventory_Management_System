import { useEffect, useState } from "react";
import {
  createCategory,
  deleteCategory,
  fetchCategories,
  fetchCategoryTree,
} from "../../api/categories";
import "./Categories.css";

function CategoryBranch({ node, depth = 0, canWrite, onDelete }) {
  return (
    <li className="cat-node" style={{ marginLeft: `${depth * 16}px` }}>
      <div className="cat-row">
        <span className="cat-name">
          {depth > 0 ? "└─ " : ""}
          {node.name}
        </span>
        {canWrite && (
          <button
            type="button"
            className="mini-btn danger"
            onClick={() => onDelete(node.id)}
          >
            Remove
          </button>
        )}
      </div>
      {node.children && node.children.length > 0 && (
        <ul className="cat-tree-list">
          {node.children.map((child) => (
            <CategoryBranch
              key={child.id}
              node={child}
              depth={depth + 1}
              canWrite={canWrite}
              onDelete={onDelete}
            />
          ))}
        </ul>
      )}
    </li>
  );
}

export default function Categories({ refreshKey, activeRole, onDataChanged }) {
  const [flatList, setFlatList] = useState([]);
  const [tree, setTree] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ name: "", parent_id: "" });

  const canWrite = activeRole === "owner" || activeRole === "manager";

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [flatData, treeData] = await Promise.all([
          fetchCategories(),
          fetchCategoryTree(),
        ]);
        if (active) {
          setFlatList(flatData);
          setTree(treeData);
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

  async function handleCreate(event) {
    event.preventDefault();
    setError("");
    try {
      await createCategory({
        name: form.name,
        parent_id: form.parent_id ? Number(form.parent_id) : null,
      });
      setForm({ name: "", parent_id: "" });
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete(categoryId) {
    setError("");
    try {
      await deleteCategory(categoryId);
      onDataChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <section className="module-card categories-module">
      <div className="module-header">
        <div>
          <h3>Category Tree</h3>
          <p className="module-subtitle">
            Organize grocery aisles &amp; subcategories per store
          </p>
        </div>
        <span className="badge">{flatList.length} categories</span>
      </div>

      {error && <div className="module-error">{error}</div>}

      {canWrite && (
        <form className="categories-form" onSubmit={handleCreate}>
          <input
            type="text"
            placeholder="Category name (e.g. Organic Produce)"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            required
          />
          <select
            value={form.parent_id}
            onChange={(e) => setForm({ ...form, parent_id: e.target.value })}
          >
            <option value="">Top-level category</option>
            {flatList.map((cat) => (
              <option key={cat.id} value={cat.id}>
                Subcategory of: {cat.name}
              </option>
            ))}
          </select>
          <button type="submit" className="primary-btn">
            + Add Category
          </button>
        </form>
      )}

      {loading ? (
        <p className="empty-text">Loading categories...</p>
      ) : tree.length === 0 ? (
        <p className="empty-text">
          No custom categories yet. Create aisles like Produce, Dairy, or Beverages.
        </p>
      ) : (
        <ul className="cat-tree-list">
          {tree.map((node) => (
            <CategoryBranch
              key={node.id}
              node={node}
              canWrite={canWrite}
              onDelete={handleDelete}
            />
          ))}
        </ul>
      )}
    </section>
  );
}
