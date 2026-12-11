-- =============================================================================
-- ShopSight AI — initial schema (MySQL 8.0+)
-- Normative DDL for design review. See docs/05-database.md for rationale.
--
-- Conventions
--   * InnoDB, utf8mb4_0900_ai_ci, UTC DATETIME(6) everywhere.
--   * BIGINT UNSIGNED surrogate PKs; user-facing aggregates also carry public_id
--     (ULID, CHAR(26)) so URLs never expose sequential ids.
--   * Enumerations are VARCHAR + CHECK (not native ENUM) so adding a value is a
--     migration, not a table rebuild.
--   * Money DECIMAL(14,2) for totals, DECIMAL(14,4) for unit prices/costs,
--     DECIMAL(14,3) for quantities. Never FLOAT.
--   * Every tenant-owned table carries business_id and indexes it first.
--   * ON DELETE RESTRICT from business_id; ON DELETE CASCADE only parent->line.
-- =============================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';

-- -----------------------------------------------------------------------------
-- 1. IDENTITY
-- -----------------------------------------------------------------------------

CREATE TABLE users (
    id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    public_id           CHAR(26)        NOT NULL,
    email               VARCHAR(320)    NOT NULL,
    password_hash       VARCHAR(255)    NOT NULL,
    full_name           VARCHAR(120)    NOT NULL,
    phone               VARCHAR(32)     NULL,
    platform_role       VARCHAR(16)     NOT NULL DEFAULT 'none',
    is_active           TINYINT(1)      NOT NULL DEFAULT 1,
    email_verified_at   DATETIME(6)     NULL,
    last_login_at       DATETIME(6)     NULL,
    failed_login_count  SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    locked_until        DATETIME(6)     NULL,
    created_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_users_public_id (public_id),
    UNIQUE KEY uq_users_email (email),
    CONSTRAINT ck_users_platform_role CHECK (platform_role IN ('none', 'admin')),
    CONSTRAINT ck_users_email_shape CHECK (email LIKE '%_@_%')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Refresh tokens are stored HASHED and grouped into families so that replay of a
-- rotated token can revoke the whole session lineage.
CREATE TABLE refresh_tokens (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id     BIGINT UNSIGNED NOT NULL,
    family_id   CHAR(36)        NOT NULL,
    token_hash  CHAR(64)        NOT NULL,
    issued_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    expires_at  DATETIME(6)     NOT NULL,
    used_at     DATETIME(6)     NULL,
    revoked_at  DATETIME(6)     NULL,
    ip          VARCHAR(45)     NULL,
    user_agent  VARCHAR(255)    NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_refresh_tokens_hash (token_hash),
    KEY ix_refresh_tokens_user (user_id, expires_at),
    KEY ix_refresh_tokens_family (family_id),
    CONSTRAINT fk_refresh_tokens_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE password_reset_tokens (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id     BIGINT UNSIGNED NOT NULL,
    token_hash  CHAR(64)        NOT NULL,
    expires_at  DATETIME(6)     NOT NULL,
    used_at     DATETIME(6)     NULL,
    created_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_prt_hash (token_hash),
    KEY ix_prt_user (user_id),
    CONSTRAINT fk_prt_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 2. TENANTS
-- -----------------------------------------------------------------------------

CREATE TABLE businesses (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    public_id       CHAR(26)        NOT NULL,
    owner_user_id   BIGINT UNSIGNED NOT NULL,
    name            VARCHAR(160)    NOT NULL,
    slug            VARCHAR(80)     NOT NULL,
    currency        CHAR(3)         NOT NULL DEFAULT 'INR',
    timezone        VARCHAR(64)     NOT NULL DEFAULT 'UTC',
    country         CHAR(2)         NULL,
    phone           VARCHAR(32)     NULL,
    email           VARCHAR(320)    NULL,
    address_line1   VARCHAR(255)    NULL,
    city            VARCHAR(120)    NULL,
    logo_attachment_id BIGINT UNSIGNED NULL,
    status          VARCHAR(16)     NOT NULL DEFAULT 'active',
    created_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_businesses_public_id (public_id),
    UNIQUE KEY uq_businesses_slug (slug),
    KEY ix_businesses_owner (owner_user_id),
    KEY ix_businesses_status (status),
    CONSTRAINT ck_businesses_status CHECK (status IN ('active', 'suspended', 'closed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE business_settings (
    business_id            BIGINT UNSIGNED NOT NULL,
    low_stock_threshold    DECIMAL(14,3)   NOT NULL DEFAULT 5.000,
    allow_negative_stock   TINYINT(1)      NOT NULL DEFAULT 0,
    forecast_horizon_days  TINYINT UNSIGNED NOT NULL DEFAULT 7,
    anomaly_sensitivity    VARCHAR(8)      NOT NULL DEFAULT 'medium',
    ai_enabled             TINYINT(1)      NOT NULL DEFAULT 1,
    assistant_enabled      TINYINT(1)      NOT NULL DEFAULT 1,
    tax_enabled            TINYINT(1)      NOT NULL DEFAULT 1,
    receipt_footer         VARCHAR(255)    NULL,
    created_at             DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at             DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (business_id),
    CONSTRAINT fk_bs_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT ck_bs_horizon CHECK (forecast_horizon_days IN (7, 14)),
    CONSTRAINT ck_bs_sensitivity CHECK (anomaly_sensitivity IN ('low', 'medium', 'high'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE business_members (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id BIGINT UNSIGNED NOT NULL,
    user_id     BIGINT UNSIGNED NOT NULL,
    role        VARCHAR(16)     NOT NULL,
    status      VARCHAR(16)     NOT NULL DEFAULT 'active',
    invited_by  BIGINT UNSIGNED NULL,
    joined_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    created_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_member_business_user (business_id, user_id),
    KEY ix_member_user (user_id, status),
    CONSTRAINT fk_member_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_member_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT ck_member_role CHECK (role IN ('owner', 'manager', 'staff')),
    CONSTRAINT ck_member_status CHECK (status IN ('active', 'inactive'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE business_invitations (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id BIGINT UNSIGNED NOT NULL,
    email       VARCHAR(320)    NOT NULL,
    role        VARCHAR(16)     NOT NULL,
    token_hash  CHAR(64)        NOT NULL,
    invited_by  BIGINT UNSIGNED NOT NULL,
    expires_at  DATETIME(6)     NOT NULL,
    accepted_at DATETIME(6)     NULL,
    revoked_at  DATETIME(6)     NULL,
    created_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_invite_token (token_hash),
    KEY ix_invite_business_email (business_id, email),
    CONSTRAINT fk_invite_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_invite_user FOREIGN KEY (invited_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT ck_invite_role CHECK (role IN ('owner', 'manager', 'staff'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 3. CATALOGUE
-- -----------------------------------------------------------------------------

-- parent_key exists because MySQL treats NULLs as distinct in a UNIQUE index, so
-- (business_id, parent_id, name) would allow duplicate root categories.
CREATE TABLE categories (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id BIGINT UNSIGNED NOT NULL,
    parent_id   BIGINT UNSIGNED NULL,
    name        VARCHAR(120)    NOT NULL,
    sort_order  SMALLINT        NOT NULL DEFAULT 0,
    deleted_at  DATETIME(6)     NULL,
    created_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    parent_key  BIGINT UNSIGNED AS (IFNULL(parent_id, 0)) STORED,
    PRIMARY KEY (id),
    UNIQUE KEY uq_categories_scope_name (business_id, parent_key, name),
    KEY ix_categories_parent (business_id, parent_id),
    CONSTRAINT fk_categories_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
-- RESTRICT, not SET NULL: parent_id backs a STORED generated column, and MySQL
    -- rejects SET NULL on a column a stored generated column depends on. Categories
    -- are soft-deleted anyway; a parent with children must not be hard-deleted.
    CONSTRAINT fk_categories_parent FOREIGN KEY (parent_id) REFERENCES categories (id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE products (
    id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    public_id           CHAR(26)        NOT NULL,
    business_id         BIGINT UNSIGNED NOT NULL,
    category_id         BIGINT UNSIGNED NULL,
    sku                 VARCHAR(64)     NOT NULL,
    barcode             VARCHAR(64)     NULL,
    name                VARCHAR(200)    NOT NULL,
    description         VARCHAR(1000)   NULL,
    unit                VARCHAR(16)     NOT NULL DEFAULT 'pcs',
    cost_price          DECIMAL(14,4)   NOT NULL DEFAULT 0.0000,
    selling_price       DECIMAL(14,4)   NOT NULL DEFAULT 0.0000,
    tax_rate            DECIMAL(5,2)    NOT NULL DEFAULT 0.00,
    reorder_level       DECIMAL(14,3)   NOT NULL DEFAULT 0.000,
    image_attachment_id BIGINT UNSIGNED NULL,
    is_active           TINYINT(1)      NOT NULL DEFAULT 1,
    deleted_at          DATETIME(6)     NULL,
    created_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_products_public_id (public_id),
    UNIQUE KEY uq_products_sku (business_id, sku),
    UNIQUE KEY uq_products_barcode (business_id, barcode),
    KEY ix_products_business_active (business_id, is_active, deleted_at),
    KEY ix_products_category (business_id, category_id),
    KEY ix_products_name (business_id, name),
    CONSTRAINT fk_products_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_products_category FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE SET NULL,
    CONSTRAINT ck_products_prices CHECK (cost_price >= 0 AND selling_price >= 0),
    CONSTRAINT ck_products_tax CHECK (tax_rate >= 0 AND tax_rate <= 100),
    CONSTRAINT ck_products_reorder CHECK (reorder_level >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 4. INVENTORY  (ledger is truth; stock_levels is a transactional cache)
-- -----------------------------------------------------------------------------

CREATE TABLE stock_levels (
    product_id  BIGINT UNSIGNED NOT NULL,
    business_id BIGINT UNSIGNED NOT NULL,
    on_hand     DECIMAL(14,3)   NOT NULL DEFAULT 0.000,
    avg_cost    DECIMAL(14,4)   NOT NULL DEFAULT 0.0000,
    updated_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (product_id),
    KEY ix_stock_business (business_id, on_hand),
    CONSTRAINT fk_stock_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE,
    CONSTRAINT fk_stock_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE stock_movements (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id    BIGINT UNSIGNED NOT NULL,
    product_id     BIGINT UNSIGNED NOT NULL,
    movement_type  VARCHAR(24)     NOT NULL,
    quantity_delta DECIMAL(14,3)   NOT NULL,
    unit_cost      DECIMAL(14,4)   NULL,
    reference_type VARCHAR(24)     NULL,
    reference_id   BIGINT UNSIGNED NULL,
    note           VARCHAR(255)    NULL,
    created_by     BIGINT UNSIGNED NULL,
    created_at     DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY ix_mov_product_time (business_id, product_id, created_at),
    KEY ix_mov_business_time (business_id, created_at),
    KEY ix_mov_reference (reference_type, reference_id),
    CONSTRAINT fk_mov_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_mov_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
    CONSTRAINT fk_mov_user FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL,
    CONSTRAINT ck_mov_type CHECK (movement_type IN
        ('opening','purchase','sale','adjustment','return_in','return_out','transfer','waste')),
    CONSTRAINT ck_mov_nonzero CHECK (quantity_delta <> 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 5. PARTIES
-- -----------------------------------------------------------------------------

CREATE TABLE customers (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id  BIGINT UNSIGNED NOT NULL,
    name         VARCHAR(160)    NOT NULL,
    phone        VARCHAR(32)     NULL,
    email        VARCHAR(320)    NULL,
    address      VARCHAR(255)    NULL,
    credit_limit DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    notes        VARCHAR(500)    NULL,
    deleted_at   DATETIME(6)     NULL,
    created_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY ix_customers_business (business_id, name),
    CONSTRAINT fk_customers_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT ck_customers_credit CHECK (credit_limit >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE suppliers (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id    BIGINT UNSIGNED NOT NULL,
    name           VARCHAR(160)    NOT NULL,
    contact_person VARCHAR(120)    NULL,
    phone          VARCHAR(32)     NULL,
    email          VARCHAR(320)    NULL,
    address        VARCHAR(255)    NULL,
    payment_terms  VARCHAR(120)    NULL,
    notes          VARCHAR(500)    NULL,
    deleted_at     DATETIME(6)     NULL,
    created_at     DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at     DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY ix_suppliers_business (business_id, name),
    CONSTRAINT fk_suppliers_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 6. FILES
-- -----------------------------------------------------------------------------

CREATE TABLE attachments (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id   BIGINT UNSIGNED NOT NULL,
    object_key    VARCHAR(400)    NOT NULL,
    original_name VARCHAR(255)    NOT NULL,
    mime_type     VARCHAR(100)    NOT NULL,
    size_bytes    INT UNSIGNED    NOT NULL,
    sha256        CHAR(64)        NOT NULL,
    kind          VARCHAR(24)     NOT NULL,
    uploaded_by   BIGINT UNSIGNED NULL,
    created_at    DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_attachments_key (object_key),
    KEY ix_attachments_business (business_id, kind),
    CONSTRAINT fk_attachments_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_attachments_user FOREIGN KEY (uploaded_by) REFERENCES users (id) ON DELETE SET NULL,
    CONSTRAINT ck_attachments_kind CHECK (kind IN ('product_image','invoice','receipt','shelf_image','logo'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 7. SALES
-- -----------------------------------------------------------------------------

CREATE TABLE sales (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    public_id      CHAR(26)        NOT NULL,
    business_id    BIGINT UNSIGNED NOT NULL,
    invoice_no     VARCHAR(24)     NOT NULL,
    customer_id    BIGINT UNSIGNED NULL,
    sold_at        DATETIME(6)     NOT NULL,
    subtotal       DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    discount_total DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    tax_total      DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    total          DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    paid_amount    DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    payment_method VARCHAR(16)     NOT NULL DEFAULT 'cash',
    status         VARCHAR(16)     NOT NULL DEFAULT 'completed',
    void_reason    VARCHAR(255)    NULL,
    voided_by      BIGINT UNSIGNED NULL,
    voided_at      DATETIME(6)     NULL,
    note           VARCHAR(500)    NULL,
    created_by     BIGINT UNSIGNED NOT NULL,
    created_at     DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at     DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_sales_public_id (public_id),
    UNIQUE KEY uq_sales_invoice (business_id, invoice_no),
    KEY ix_sales_business_time (business_id, sold_at),
    KEY ix_sales_business_status_time (business_id, status, sold_at),
    KEY ix_sales_customer (business_id, customer_id),
    CONSTRAINT fk_sales_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_sales_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE SET NULL,
    CONSTRAINT fk_sales_user FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT ck_sales_status CHECK (status IN ('completed', 'voided')),
    CONSTRAINT ck_sales_payment CHECK (payment_method IN ('cash','card','upi','credit','other')),
    CONSTRAINT ck_sales_amounts CHECK (subtotal >= 0 AND discount_total >= 0 AND tax_total >= 0 AND total >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE sale_items (
    id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    sale_id            BIGINT UNSIGNED NOT NULL,
    business_id        BIGINT UNSIGNED NOT NULL,
    product_id         BIGINT UNSIGNED NOT NULL,
    product_name       VARCHAR(200)    NOT NULL,
    sku_snapshot       VARCHAR(64)     NOT NULL,
    quantity           DECIMAL(14,3)   NOT NULL,
    unit_price         DECIMAL(14,4)   NOT NULL,
    unit_cost_snapshot DECIMAL(14,4)   NOT NULL,
    discount_amount    DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    tax_amount         DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    line_total         DECIMAL(14,2)   NOT NULL,
    PRIMARY KEY (id),
    KEY ix_sale_items_sale (sale_id),
    KEY ix_sale_items_business_product (business_id, product_id),
    CONSTRAINT fk_sale_items_sale FOREIGN KEY (sale_id) REFERENCES sales (id) ON DELETE CASCADE,
    CONSTRAINT fk_sale_items_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
    CONSTRAINT ck_sale_items_qty CHECK (quantity > 0),
    CONSTRAINT ck_sale_items_price CHECK (unit_price >= 0 AND unit_cost_snapshot >= 0),
    CONSTRAINT ck_sale_items_discount CHECK (discount_amount >= 0 AND line_total >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 8. PURCHASES
-- -----------------------------------------------------------------------------

CREATE TABLE purchases (
    id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    public_id           CHAR(26)        NOT NULL,
    business_id         BIGINT UNSIGNED NOT NULL,
    purchase_no         VARCHAR(24)     NOT NULL,
    supplier_id         BIGINT UNSIGNED NULL,
    supplier_invoice_no VARCHAR(64)     NULL,
    purchased_at        DATETIME(6)     NOT NULL,
    status              VARCHAR(16)     NOT NULL DEFAULT 'draft',
    subtotal            DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    discount_total      DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    tax_total           DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    total               DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    paid_amount         DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    payment_method      VARCHAR(16)     NOT NULL DEFAULT 'cash',
    invoice_document_id BIGINT UNSIGNED NULL,
    note                VARCHAR(500)    NULL,
    created_by          BIGINT UNSIGNED NOT NULL,
    received_at         DATETIME(6)     NULL,
    created_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_purchases_public_id (public_id),
    UNIQUE KEY uq_purchases_no (business_id, purchase_no),
    KEY ix_purchases_business_time (business_id, purchased_at),
    KEY ix_purchases_supplier (business_id, supplier_id),
    KEY ix_purchases_status (business_id, status),
    CONSTRAINT fk_purchases_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_purchases_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL,
    CONSTRAINT fk_purchases_user FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT ck_purchases_status CHECK (status IN ('draft', 'received', 'cancelled')),
    CONSTRAINT ck_purchases_amounts CHECK (subtotal >= 0 AND total >= 0 AND paid_amount >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE purchase_items (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    purchase_id BIGINT UNSIGNED NOT NULL,
    business_id BIGINT UNSIGNED NOT NULL,
    product_id  BIGINT UNSIGNED NOT NULL,
    quantity    DECIMAL(14,3)   NOT NULL,
    unit_cost   DECIMAL(14,4)   NOT NULL,
    tax_amount  DECIMAL(14,2)   NOT NULL DEFAULT 0.00,
    line_total  DECIMAL(14,2)   NOT NULL,
    PRIMARY KEY (id),
    KEY ix_purchase_items_purchase (purchase_id),
    KEY ix_purchase_items_business_product (business_id, product_id),
    CONSTRAINT fk_pi_purchase FOREIGN KEY (purchase_id) REFERENCES purchases (id) ON DELETE CASCADE,
    CONSTRAINT fk_pi_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE RESTRICT,
    CONSTRAINT ck_pi_qty CHECK (quantity > 0),
    CONSTRAINT ck_pi_cost CHECK (unit_cost >= 0 AND line_total >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 9. EXPENSES
-- -----------------------------------------------------------------------------

CREATE TABLE expense_categories (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id BIGINT UNSIGNED NOT NULL,
    name        VARCHAR(80)     NOT NULL,
    is_system   TINYINT(1)      NOT NULL DEFAULT 0,
    deleted_at  DATETIME(6)     NULL,
    created_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_expcat_business_name (business_id, name),
    CONSTRAINT fk_expcat_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE expenses (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    public_id    CHAR(26)        NOT NULL,
    business_id  BIGINT UNSIGNED NOT NULL,
    category_id  BIGINT UNSIGNED NULL,
    vendor       VARCHAR(160)    NULL,
    amount       DECIMAL(14,2)   NOT NULL,
    spent_on     DATE            NOT NULL,
    payment_method VARCHAR(16)   NOT NULL DEFAULT 'cash',
    note         VARCHAR(500)    NULL,
    attachment_id BIGINT UNSIGNED NULL,
    created_by   BIGINT UNSIGNED NOT NULL,
    created_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_expenses_public_id (public_id),
    KEY ix_expenses_business_date (business_id, spent_on),
    KEY ix_expenses_business_category (business_id, category_id, spent_on),
    CONSTRAINT fk_expenses_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_expenses_category FOREIGN KEY (category_id) REFERENCES expense_categories (id) ON DELETE SET NULL,
    CONSTRAINT fk_expenses_attachment FOREIGN KEY (attachment_id) REFERENCES attachments (id) ON DELETE SET NULL,
    CONSTRAINT fk_expenses_user FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT ck_expenses_amount CHECK (amount > 0),
    CONSTRAINT ck_expenses_payment CHECK (payment_method IN ('cash','card','upi','bank','other'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 10. DOCUMENT INTELLIGENCE (OCR)
-- -----------------------------------------------------------------------------

CREATE TABLE invoice_documents (
    id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    public_id            CHAR(26)        NOT NULL,
    business_id          BIGINT UNSIGNED NOT NULL,
    attachment_id        BIGINT UNSIGNED NOT NULL,
    status               VARCHAR(16)     NOT NULL DEFAULT 'queued',
    ocr_engine           VARCHAR(32)     NULL,
    supplier_id          BIGINT UNSIGNED NULL,
    extracted_supplier   VARCHAR(160)    NULL,
    extracted_invoice_no VARCHAR(64)     NULL,
    extracted_date       DATE            NULL,
    extracted_total      DECIMAL(14,2)   NULL,
    field_confidence     JSON            NULL,
    raw_text             MEDIUMTEXT      NULL,
    error_message        VARCHAR(500)    NULL,
    attempts             SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    purchase_id          BIGINT UNSIGNED NULL,
    reviewed_by          BIGINT UNSIGNED NULL,
    reviewed_at          DATETIME(6)     NULL,
    created_by           BIGINT UNSIGNED NOT NULL,
    created_at           DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at           DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_inv_doc_public_id (public_id),
    KEY ix_inv_doc_business_status (business_id, status, created_at),
    KEY ix_inv_doc_purchase (purchase_id),
    CONSTRAINT fk_inv_doc_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_inv_doc_attachment FOREIGN KEY (attachment_id) REFERENCES attachments (id) ON DELETE RESTRICT,
    CONSTRAINT fk_inv_doc_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (id) ON DELETE SET NULL,
    CONSTRAINT fk_inv_doc_purchase FOREIGN KEY (purchase_id) REFERENCES purchases (id) ON DELETE SET NULL,
    CONSTRAINT fk_inv_doc_user FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT ck_inv_doc_status CHECK (status IN ('queued','processing','needs_review','confirmed','failed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE invoice_line_items (
    id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    invoice_document_id BIGINT UNSIGNED NOT NULL,
    business_id        BIGINT UNSIGNED NOT NULL,
    line_no            SMALLINT UNSIGNED NOT NULL,
    raw_description    VARCHAR(300)    NOT NULL,
    quantity           DECIMAL(14,3)   NULL,
    unit_cost          DECIMAL(14,4)   NULL,
    line_total         DECIMAL(14,2)   NULL,
    confidence         DECIMAL(4,3)    NULL,
    matched_product_id BIGINT UNSIGNED NULL,
    match_method       VARCHAR(24)     NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_ili_doc_line (invoice_document_id, line_no),
    KEY ix_ili_business (business_id),
    CONSTRAINT fk_ili_doc FOREIGN KEY (invoice_document_id) REFERENCES invoice_documents (id) ON DELETE CASCADE,
    CONSTRAINT fk_ili_product FOREIGN KEY (matched_product_id) REFERENCES products (id) ON DELETE SET NULL,
    CONSTRAINT ck_ili_confidence CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    CONSTRAINT ck_ili_qty CHECK (quantity IS NULL OR quantity > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 11. AI / ML OUTPUTS
-- -----------------------------------------------------------------------------

CREATE TABLE model_versions (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    model_name    VARCHAR(64)     NOT NULL,
    version       VARCHAR(32)     NOT NULL,
    algorithm     VARCHAR(64)     NOT NULL,
    artifact_path VARCHAR(400)    NULL,
    training_rows INT UNSIGNED    NULL,
    metrics       JSON            NULL,
    gates         JSON            NULL,
    status        VARCHAR(16)     NOT NULL DEFAULT 'candidate',
    trained_at    DATETIME(6)     NULL,
    created_at    DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_model_name_version (model_name, version),
    KEY ix_model_status (model_name, status),
    CONSTRAINT ck_model_status CHECK (status IN ('candidate','active','retired'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE forecast_runs (
    id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id      BIGINT UNSIGNED NOT NULL,
    horizon_days     TINYINT UNSIGNED NOT NULL,
    run_date         DATE            NOT NULL,
    status           VARCHAR(16)     NOT NULL DEFAULT 'queued',
    model_version_id BIGINT UNSIGNED NULL,
    params           JSON            NULL,
    metrics          JSON            NULL,
    products_forecasted INT UNSIGNED NOT NULL DEFAULT 0,
    products_skipped INT UNSIGNED    NOT NULL DEFAULT 0,
    error_message    VARCHAR(500)    NULL,
    created_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    finished_at      DATETIME(6)     NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_forecast_run (business_id, horizon_days, run_date),
    KEY ix_forecast_status (status, created_at),
    CONSTRAINT fk_fr_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_fr_model FOREIGN KEY (model_version_id) REFERENCES model_versions (id) ON DELETE SET NULL,
    CONSTRAINT ck_fr_status CHECK (status IN ('queued','running','succeeded','failed')),
    CONSTRAINT ck_fr_horizon CHECK (horizon_days IN (7, 14))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE forecast_points (
    id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    forecast_run_id      BIGINT UNSIGNED NOT NULL,
    business_id          BIGINT UNSIGNED NOT NULL,
    product_id           BIGINT UNSIGNED NOT NULL,
    forecast_date        DATE            NOT NULL,
    expected_qty         DECIMAL(14,3)   NOT NULL,
    lower_qty            DECIMAL(14,3)   NULL,
    upper_qty            DECIMAL(14,3)   NULL,
    suggested_reorder_qty DECIMAL(14,3)  NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_fp_run_product_date (forecast_run_id, product_id, forecast_date),
    KEY ix_fp_business_product (business_id, product_id, forecast_date),
    CONSTRAINT fk_fp_run FOREIGN KEY (forecast_run_id) REFERENCES forecast_runs (id) ON DELETE CASCADE,
    CONSTRAINT fk_fp_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE CASCADE,
    CONSTRAINT ck_fp_qty CHECK (expected_qty >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- entity_key mirrors entity_id so the dedupe unique index works for business-wide
-- alerts (entity_id NULL) as well as entity-specific ones.
CREATE TABLE anomaly_alerts (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id     BIGINT UNSIGNED NOT NULL,
    alert_type      VARCHAR(32)     NOT NULL,
    severity        VARCHAR(8)      NOT NULL,
    entity_type     VARCHAR(24)     NOT NULL DEFAULT 'business',
    entity_id       BIGINT UNSIGNED NULL,
    alert_date      DATE            NOT NULL,
    observed_value  DECIMAL(14,4)   NOT NULL,
    expected_value  DECIMAL(14,4)   NULL,
    score           DECIMAL(10,4)   NULL,
    method          VARCHAR(48)     NOT NULL,
    explanation     VARCHAR(500)    NOT NULL,
    payload         JSON            NULL,
    status          VARCHAR(16)     NOT NULL DEFAULT 'open',
    acknowledged_by BIGINT UNSIGNED NULL,
    acknowledged_at DATETIME(6)     NULL,
    created_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    entity_key      BIGINT UNSIGNED AS (IFNULL(entity_id, 0)) STORED,
    PRIMARY KEY (id),
    UNIQUE KEY uq_alert_dedupe (business_id, alert_type, entity_type, entity_key, alert_date),
    KEY ix_alert_business_status (business_id, status, alert_date),
    CONSTRAINT fk_alert_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT ck_alert_severity CHECK (severity IN ('info','warn','critical')),
    CONSTRAINT ck_alert_status CHECK (status IN ('open','acknowledged','dismissed')),
    CONSTRAINT ck_alert_type CHECK (alert_type IN
        ('revenue_drop','revenue_spike','expense_spike','margin_drop','stock_out_risk','negative_stock','unusual_discount'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE assistant_conversations (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id     BIGINT UNSIGNED NOT NULL,
    user_id         BIGINT UNSIGNED NOT NULL,
    title           VARCHAR(160)    NULL,
    created_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    last_message_at DATETIME(6)     NULL,
    expires_at      DATETIME(6)     NULL,
    PRIMARY KEY (id),
    KEY ix_conv_business_user (business_id, user_id, last_message_at),
    CONSTRAINT fk_conv_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_conv_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE assistant_messages (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    conversation_id BIGINT UNSIGNED NOT NULL,
    role            VARCHAR(16)     NOT NULL,
    content         MEDIUMTEXT      NOT NULL,
    tool_trace      JSON            NULL,
    tokens_in       INT UNSIGNED    NULL,
    tokens_out      INT UNSIGNED    NULL,
    latency_ms      INT UNSIGNED    NULL,
    created_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY ix_msg_conversation (conversation_id, created_at),
    CONSTRAINT fk_msg_conversation FOREIGN KEY (conversation_id) REFERENCES assistant_conversations (id) ON DELETE CASCADE,
    CONSTRAINT ck_msg_role CHECK (role IN ('user','assistant','tool','system'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cv_scans (
    id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id      BIGINT UNSIGNED NOT NULL,
    attachment_id    BIGINT UNSIGNED NOT NULL,
    status           VARCHAR(16)     NOT NULL DEFAULT 'queued',
    model_version_id BIGINT UNSIGNED NULL,
    detections_count SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    error_message    VARCHAR(500)    NULL,
    created_by       BIGINT UNSIGNED NOT NULL,
    created_at       DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    finished_at      DATETIME(6)     NULL,
    PRIMARY KEY (id),
    KEY ix_cv_business (business_id, created_at),
    CONSTRAINT fk_cv_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_cv_attachment FOREIGN KEY (attachment_id) REFERENCES attachments (id) ON DELETE RESTRICT,
    CONSTRAINT fk_cv_model FOREIGN KEY (model_version_id) REFERENCES model_versions (id) ON DELETE SET NULL,
    CONSTRAINT ck_cv_status CHECK (status IN ('queued','processing','succeeded','failed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cv_detections (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    cv_scan_id    BIGINT UNSIGNED NOT NULL,
    business_id   BIGINT UNSIGNED NOT NULL,
    label         VARCHAR(64)     NOT NULL,
    confidence    DECIMAL(4,3)    NOT NULL,
    box_x INT UNSIGNED NOT NULL, box_y INT UNSIGNED NOT NULL,
    box_w INT UNSIGNED NOT NULL, box_h INT UNSIGNED NOT NULL,
    product_id    BIGINT UNSIGNED NULL,
    reviewed      TINYINT(1)      NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    KEY ix_det_scan (cv_scan_id),
    KEY ix_det_business (business_id),
    CONSTRAINT fk_det_scan FOREIGN KEY (cv_scan_id) REFERENCES cv_scans (id) ON DELETE CASCADE,
    CONSTRAINT fk_det_product FOREIGN KEY (product_id) REFERENCES products (id) ON DELETE SET NULL,
    CONSTRAINT ck_det_conf CHECK (confidence >= 0 AND confidence <= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- 12. PLATFORM / OPS
-- -----------------------------------------------------------------------------

CREATE TABLE notifications (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id BIGINT UNSIGNED NOT NULL,
    user_id     BIGINT UNSIGNED NOT NULL,
    type        VARCHAR(48)     NOT NULL,
    severity    VARCHAR(8)      NOT NULL DEFAULT 'info',
    title       VARCHAR(200)    NOT NULL,
    body        VARCHAR(500)    NULL,
    payload     JSON            NULL,
    read_at     DATETIME(6)     NULL,
    email_sent_at DATETIME(6)   NULL,
    created_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY ix_notif_user_unread (user_id, read_at, created_at),
    KEY ix_notif_business (business_id, created_at),
    CONSTRAINT fk_notif_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_notif_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT ck_notif_severity CHECK (severity IN ('info','warn','critical'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE notification_preferences (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id     BIGINT UNSIGNED NOT NULL,
    business_id BIGINT UNSIGNED NOT NULL,
    type        VARCHAR(48)     NOT NULL,
    in_app      TINYINT(1)      NOT NULL DEFAULT 1,
    email       TINYINT(1)      NOT NULL DEFAULT 1,
    PRIMARY KEY (id),
    UNIQUE KEY uq_notifpref (user_id, business_id, type),
    CONSTRAINT fk_notifpref_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_notifpref_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Append-only. No application code path issues UPDATE or DELETE here.
CREATE TABLE audit_logs (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id   BIGINT UNSIGNED NULL,
    actor_user_id BIGINT UNSIGNED NULL,
    actor_role    VARCHAR(16)     NULL,
    action        VARCHAR(64)     NOT NULL,
    entity_type   VARCHAR(40)     NOT NULL,
    entity_id     BIGINT UNSIGNED NULL,
    before_json   JSON            NULL,
    after_json    JSON            NULL,
    ip            VARCHAR(45)     NULL,
    user_agent    VARCHAR(255)    NULL,
    request_id    CHAR(36)        NULL,
    created_at    DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY ix_audit_business_time (business_id, created_at),
    KEY ix_audit_actor_time (actor_user_id, created_at),
    KEY ix_audit_entity (entity_type, entity_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE idempotency_keys (
    id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id     BIGINT UNSIGNED NOT NULL,
    user_id         BIGINT UNSIGNED NOT NULL,
    idem_key        VARCHAR(80)     NOT NULL,
    endpoint        VARCHAR(120)    NOT NULL,
    request_hash    CHAR(64)        NOT NULL,
    status          VARCHAR(16)     NOT NULL DEFAULT 'in_progress',
    response_status SMALLINT UNSIGNED NULL,
    response_body   JSON            NULL,
    created_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    expires_at      DATETIME(6)     NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_idem (business_id, user_id, idem_key),
    KEY ix_idem_expiry (expires_at),
    CONSTRAINT ck_idem_status CHECK (status IN ('in_progress','completed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE job_runs (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    queue        VARCHAR(16)     NOT NULL,
    job_type     VARCHAR(48)     NOT NULL,
    business_id  BIGINT UNSIGNED NULL,
    reference_id BIGINT UNSIGNED NULL,
    status       VARCHAR(16)     NOT NULL DEFAULT 'queued',
    attempts     SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    max_attempts SMALLINT UNSIGNED NOT NULL DEFAULT 3,
    payload      JSON            NULL,
    result       JSON            NULL,
    error        VARCHAR(1000)   NULL,
    started_at   DATETIME(6)     NULL,
    finished_at  DATETIME(6)     NULL,
    created_at   DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY ix_job_status_queue (status, queue, created_at),
    KEY ix_job_business (business_id, created_at),
    CONSTRAINT ck_job_queue CHECK (queue IN ('ai','ocr','notify')),
    CONSTRAINT ck_job_status CHECK (status IN ('queued','processing','succeeded','failed','dead'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Gap-free document numbering. One row per (business, doc_type); the service
-- SELECTs ... FOR UPDATE inside the sale/purchase transaction.
CREATE TABLE document_sequences (
    id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id BIGINT UNSIGNED NOT NULL,
    doc_type    VARCHAR(16)     NOT NULL,
    next_value  BIGINT UNSIGNED NOT NULL DEFAULT 1,
    updated_at  DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_docseq (business_id, doc_type),
    CONSTRAINT fk_docseq_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE support_access_grants (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    business_id   BIGINT UNSIGNED NOT NULL,
    admin_user_id BIGINT UNSIGNED NOT NULL,
    reason        VARCHAR(500)    NOT NULL,
    granted_at    DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    expires_at    DATETIME(6)     NOT NULL,
    revoked_at    DATETIME(6)     NULL,
    PRIMARY KEY (id),
    KEY ix_sag_business (business_id, expires_at),
    CONSTRAINT fk_sag_business FOREIGN KEY (business_id) REFERENCES businesses (id) ON DELETE CASCADE,
    CONSTRAINT fk_sag_user FOREIGN KEY (admin_user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
