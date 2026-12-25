// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App.jsx";

function jsonResponse(data, status = 200) {
  return Promise.resolve(
    new Response(JSON.stringify(data), {
      status,
      headers: { "Content-Type": "application/json" },
    })
  );
}

describe("App authenticated workspace render", () => {
  beforeEach(() => {
    window.location.hash = "";
    global.fetch = vi.fn((url) => {
      const path = String(url);
      if (path.endsWith("/auth/me")) {
        return jsonResponse({
          id: 1,
          email: "owner@shop.com",
          full_name: "Shop Owner",
          store_name: "FreshMart",
          is_platform_admin: false,
          created_at: "2026-12-25T00:00:00Z",
        });
      }
      if (path.endsWith("/businesses/")) {
        return jsonResponse([
          {
            id: 1,
            name: "FreshMart",
            slug: "freshmart",
            currency: "INR",
            timezone: "UTC",
            tax_rate: 5,
            owner_id: 1,
            created_at: "2026-12-25T00:00:00Z",
            role: "owner",
          },
        ]);
      }
      if (path.includes("/dashboard/summary")) {
        return jsonResponse({
          start_date: "2026-11-26",
          end_date: "2026-12-25",
          currency: "INR",
          revenue: "0.00",
          cogs: "0.00",
          gross_profit: "0.00",
          purchases_total: "0.00",
          expenses_total: "0.00",
          net_cash_flow: "0.00",
          revenue_delta_pct: null,
          expenses_delta_pct: null,
          sales_count: 0,
          low_stock_count: 0,
          outstanding_payables: "0.00",
          monthly_revenue_target: "10000.00",
          cache_hit: false,
          daily_trend: [],
        });
      }
      if (path.includes("/products/catalog")) {
        return jsonResponse({
          items: [
            {
              id: 1,
              business_id: 1,
              user_id: 1,
              category_id: null,
              name: "Organic Apples",
              sku: "APL-001",
              barcode: null,
              category: "Produce",
              unit: "kg",
              cost_price: 2.0,
              selling_price: 3.5,
              stock_quantity: 12,
              low_stock_threshold: 5,
              expiry_date: null,
              is_archived: false,
              is_pending_receipt: false,
              created_at: "2026-12-25T00:00:00Z",
            },
          ],
          total: 1,
          page: 1,
          page_size: 8,
          total_pages: 1,
        });
      }
      if (path.includes("/categories")) {
        return jsonResponse([]);
      }
      if (path.includes("/invoices/") && path.endsWith("/invoices/")) {
        return jsonResponse([
          {
            id: 10,
            business_id: 1,
            user_id: 1,
            filename: "vendor.csv",
            content_type: "text/csv",
            file_size_bytes: 120,
            status: "extracted",
            error_message: null,
            supplier_name: "Valley Farms",
            matched_supplier_id: null,
            invoice_number: "INV-10",
            invoice_date: "2026-12-25",
            subtotal: 20,
            tax_amount: 0,
            total_amount: 20,
            overall_confidence: 0.5,
            reconciliation_ok: true,
            reconciliation_note: "Line totals + tax match invoice total.",
            items: [
              {
                product_id: null,
                raw_name: "Organic Apples",
                sku: "APL-001",
                selling_price: 3.5,
                category: "Produce",
                unit: "kg",
                quantity: 10,
                unit_cost: 2.0,
                line_total: 20.0,
                confidence: 0.45,
                low_confidence: true,
              },
            ],
            confirmed_purchase_ids: [],
            raw_preview: "Item: Organic Apples",
            created_at: "2026-12-25T00:00:00Z",
            updated_at: "2026-12-25T00:00:00Z",
          },
        ]);
      }
      if (path.includes("/invoices/10")) {
        return jsonResponse({
          id: 10,
          business_id: 1,
          user_id: 1,
          filename: "vendor.csv",
          content_type: "text/csv",
          file_size_bytes: 120,
          status: "extracted",
          error_message: null,
          supplier_name: "Valley Farms",
          matched_supplier_id: null,
          invoice_number: "INV-10",
          invoice_date: "2026-12-25",
          subtotal: 20,
          tax_amount: 0,
          total_amount: 20,
          overall_confidence: 0.5,
          reconciliation_ok: true,
          reconciliation_note: "Line totals + tax match invoice total.",
          items: [
            {
              product_id: null,
              raw_name: "Organic Apples",
              sku: "APL-001",
              selling_price: 3.5,
              category: "Produce",
              unit: "kg",
              quantity: 10,
              unit_cost: 2.0,
              line_total: 20.0,
              confidence: 0.45,
              low_confidence: true,
            },
          ],
          confirmed_purchase_ids: [],
          raw_preview: "Item: Organic Apples",
          created_at: "2026-12-25T00:00:00Z",
          updated_at: "2026-12-25T00:00:00Z",
        });
      }
      if (path.includes("/purchases/")) {
        return jsonResponse([]);
      }
      if (path.includes("/suppliers/")) {
        return jsonResponse([]);
      }
      if (path.includes("/sales/")) {
        return jsonResponse([]);
      }
      if (path.includes("/products/")) {
        return jsonResponse(
          Array.from({ length: 8 }, (_, idx) => ({
            id: idx + 1,
            name: `Item ${idx + 1}`,
            sku: `SKU-${idx + 1}`,
            barcode: null,
            category: "General",
            unit: "pcs",
            cost_price: 1.0,
            selling_price: 2.0,
            stock_quantity: 5,
            low_stock_threshold: 2,
            is_archived: false,
          }))
        );
      }
      return jsonResponse([]);
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders Overview with Executive Dashboard and Products Catalog without crashing", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Executive Store Dashboard")).toBeTruthy();
      expect(screen.getByText(/Products Catalog/i)).toBeTruthy();
      expect(screen.getByText("Organic Apples")).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByText(/Editing Product: Organic Apples/i)).toBeTruthy();
  });

  it("renders Invoice OCR with clear confirmation labels and Sales with all selectable products", async () => {
    window.location.hash = "#purchasing/invoices";
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText(/Invoice OCR & Draft Purchase Review/i)).toBeTruthy();
      expect(screen.getByText("vendor.csv")).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "Review" }));
    await waitFor(() => {
      expect(screen.getByText("Matched Supplier")).toBeTruthy();
      expect(screen.getByText("Quantity *")).toBeTruthy();
      expect(screen.getByText("Selling Price ($) *")).toBeTruthy();
      expect(screen.getByText("Line Total: $20.00")).toBeTruthy();
    });

    cleanup();
    window.location.hash = "#sales";
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Selectable Products (8)")).toBeTruthy();
      expect(screen.getByText("Item 8")).toBeTruthy();
    });
  });
});
