"""建库与造数。

时间全部相对 `now` 生成，保证任何一天执行 seed 后 `v_current_price` 都非空
（否则演示/测试会随时间腐化）。
"""

from __future__ import annotations

import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

CATEGORY_NAMES = ("数码", "家居", "食品")
REGION_NAMES = ("华东", "华南", "华北", "西南")
PRODUCT_NAMES = ("耳机", "充电宝", "台灯", "保温杯")


def _fmt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime(TIME_FORMAT)


def apply_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


def seed(
    db_path: str,
    *,
    tenant_ids: Iterable[str] = ("t_acme", "t_globex"),
    reset: bool = False,
    now: datetime | None = None,
) -> None:
    """建库并灌入确定性假数据（同一 seed 多次执行结果一致）。"""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if not reset:
            return
        path.unlink()

    current = now or datetime.now(timezone.utc)
    current = current.replace(microsecond=0)

    conn = sqlite3.connect(path)
    try:
        apply_schema(conn)
        rng = random.Random(42)

        cat_seq = 0
        prod_seq = 0
        region_seq = 0
        version_seq = 0
        order_seq = 0

        for tenant_index, tenant_id in enumerate(tenant_ids):
            categories: list[str] = []
            for name in CATEGORY_NAMES:
                cat_seq += 1
                cid = f"c_{cat_seq:03d}"
                categories.append(cid)
                conn.execute(
                    "INSERT INTO categories (id, tenant_id, name) VALUES (?, ?, ?)",
                    (cid, tenant_id, name),
                )

            products: list[tuple[str, str]] = []
            for index in range(12):
                prod_seq += 1
                pid = f"p_{prod_seq:03d}"
                category_id = categories[index % len(categories)]
                products.append((pid, category_id))
                conn.execute(
                    "INSERT INTO products (id, tenant_id, name, category_id) VALUES (?, ?, ?, ?)",
                    (
                        pid,
                        tenant_id,
                        f"{CATEGORY_NAMES[index % 3]}{PRODUCT_NAMES[index % 4]}{index}",
                        category_id,
                    ),
                )

            regions: list[str] = []
            for name in REGION_NAMES:
                region_seq += 1
                rid = f"r_{region_seq:03d}"
                regions.append(rid)
                conn.execute(
                    "INSERT INTO regions (id, tenant_id, name) VALUES (?, ?, ?)",
                    (rid, tenant_id, name),
                )

            active_promo = set(rng.sample(range(len(products)), 2))
            for index, (pid, _category_id) in enumerate(products):
                base = rng.randrange(1000, 50000)
                # 1) 已过期的大促价（approved 但窗口已过）
                version_seq += 1
                conn.execute(
                    "INSERT INTO price_versions VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        f"v_{version_seq:04d}",
                        tenant_id,
                        pid,
                        max(base - 2000, 100),
                        "CNY",
                        "promo",
                        "approved",
                        _fmt(current - timedelta(days=120)),
                        _fmt(current - timedelta(days=90)),
                    ),
                )
                # 2) 当前生效的日常价
                version_seq += 1
                conn.execute(
                    "INSERT INTO price_versions VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        f"v_{version_seq:04d}",
                        tenant_id,
                        pid,
                        base,
                        "CNY",
                        "regular",
                        "approved",
                        _fmt(current - timedelta(days=30)),
                        None,
                    ),
                )
                # 3) 部分商品叠加生效中的大促价（验证 promo 优先级）
                if index in active_promo:
                    version_seq += 1
                    conn.execute(
                        "INSERT INTO price_versions VALUES (?,?,?,?,?,?,?,?,?)",
                        (
                            f"v_{version_seq:04d}",
                            tenant_id,
                            pid,
                            max(base - 1000, 100),
                            "CNY",
                            "promo",
                            "approved",
                            _fmt(current - timedelta(days=5)),
                            None,
                        ),
                    )

            for _ in range(200):
                order_seq += 1
                pid, _ = products[rng.randrange(len(products))]
                rid = regions[rng.randrange(len(regions))]
                qty = rng.randrange(1, 20)
                unit = rng.randrange(1000, 20000)
                created = current - timedelta(
                    days=rng.randrange(0, 90), hours=rng.randrange(0, 24)
                )
                conn.execute(
                    "INSERT INTO orders VALUES (?,?,?,?,?,?,?)",
                    (
                        f"o_{order_seq:05d}",
                        tenant_id,
                        pid,
                        rid,
                        qty,
                        qty * unit,
                        _fmt(created),
                    ),
                )

        conn.execute(
            "INSERT OR REPLACE INTO snapshot_meta (id, refreshed_at) VALUES (1, ?)",
            (_fmt(current),),
        )
        conn.commit()
    finally:
        conn.close()
