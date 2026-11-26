PRAGMA journal_mode = WAL;

-- 品类主数据（"数码类"这类口语词先经 resolve_entity 映射到这里）
CREATE TABLE IF NOT EXISTS categories (
  id        TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  name      TEXT NOT NULL,
  UNIQUE (tenant_id, name)
);

CREATE TABLE IF NOT EXISTS products (
  id          TEXT PRIMARY KEY,
  tenant_id   TEXT NOT NULL,
  name        TEXT NOT NULL,
  category_id TEXT NOT NULL REFERENCES categories(id),
  UNIQUE (tenant_id, name)
);

-- 收货区域（订单维度）
CREATE TABLE IF NOT EXISTS regions (
  id        TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  name      TEXT NOT NULL,
  UNIQUE (tenant_id, name)
);

-- 价格版本：日常价 / 大促价，带审批状态与生效区间
CREATE TABLE IF NOT EXISTS price_versions (
  id             TEXT PRIMARY KEY,
  tenant_id      TEXT NOT NULL,
  product_id     TEXT NOT NULL REFERENCES products(id),
  price_cents    INTEGER NOT NULL CHECK (price_cents >= 0),
  currency       TEXT NOT NULL DEFAULT 'CNY',
  price_type     TEXT NOT NULL CHECK (price_type IN ('regular','promo')),
  status         TEXT NOT NULL CHECK (status IN ('draft','approved','revoked')),
  effective_from TEXT NOT NULL,
  effective_to   TEXT
);

CREATE TABLE IF NOT EXISTS orders (
  id           TEXT PRIMARY KEY,
  tenant_id    TEXT NOT NULL,
  product_id   TEXT NOT NULL REFERENCES products(id),
  region_id    TEXT NOT NULL REFERENCES regions(id),
  qty          INTEGER NOT NULL CHECK (qty > 0),
  amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
  created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshot_meta (
  id           INTEGER PRIMARY KEY CHECK (id = 1),
  refreshed_at TEXT NOT NULL
);

-- 唯一"当前态"来源：模型与工具只能读这个视图，读不到历史版本
-- 同一商品存在多个生效版本时，按 大促价 > 日常价 > 生效时间最新 取唯一一行
CREATE VIEW IF NOT EXISTS v_current_price AS
SELECT version_id, tenant_id, product_id, product_name, category_id, category,
       price_cents, currency, price_type, effective_from
FROM (
  SELECT pv.id             AS version_id,
         pv.tenant_id      AS tenant_id,
         pv.product_id     AS product_id,
         p.name            AS product_name,
         p.category_id     AS category_id,
         c.name            AS category,
         pv.price_cents    AS price_cents,
         pv.currency       AS currency,
         pv.price_type     AS price_type,
         pv.effective_from AS effective_from,
         ROW_NUMBER() OVER (
           PARTITION BY pv.tenant_id, pv.product_id
           ORDER BY CASE pv.price_type WHEN 'promo' THEN 0 ELSE 1 END,
                    pv.effective_from DESC
         ) AS rn
  FROM price_versions pv
  JOIN products   p ON p.id = pv.product_id
  JOIN categories c ON c.id = p.category_id
  WHERE pv.status = 'approved'
    AND pv.effective_from <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
    AND (pv.effective_to IS NULL
         OR pv.effective_to > strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) WHERE rn = 1;

CREATE INDEX IF NOT EXISTS idx_orders_tenant_created ON orders(tenant_id, created_at);
CREATE INDEX IF NOT EXISTS idx_pv_tenant_product    ON price_versions(tenant_id, product_id);
