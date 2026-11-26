"""工具入参与结果模型：让非法状态不可表示（C5 / C7）。"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Dataset(str, Enum):
    current_price = "current_price"
    orders = "orders"


class Dimension(str, Enum):
    product = "product"
    category = "category"
    currency = "currency"
    region = "region"
    month = "month"


class Metric(str, Enum):
    price = "price"
    amount = "amount"
    qty = "qty"
    order_count = "order_count"


class Aggregation(str, Enum):
    avg = "avg"
    sum = "sum"
    min = "min"
    max = "max"
    count = "count"


class EntityType(str, Enum):
    product = "product"
    region = "region"
    category = "category"


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ResolveEntityArgs(ToolArgs):
    keyword: str = Field(min_length=1, max_length=32)
    entity_type: EntityType


class QueryCurrentPriceArgs(ToolArgs):
    product_id: str | None = Field(default=None, pattern=r"^p_\d{3}$")
    category_id: str | None = Field(default=None, pattern=r"^c_\d{3}$")
    limit: int = Field(default=20, ge=1, le=200)


class QueryOrdersArgs(ToolArgs):
    product_id: str | None = Field(default=None, pattern=r"^p_\d{3}$")
    region_id: str | None = Field(default=None, pattern=r"^r_\d{3}$")
    date_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    limit: int = Field(default=20, ge=1, le=200)


class AnalyzeCurrentDataArgs(ToolArgs):
    dataset: Dataset
    dimension: Dimension
    metric: Metric
    aggregation: Aggregation
    limit: int = Field(default=20, ge=1, le=200)


#: 工具名 → 入参模型（唯一白名单来源，C5 依赖它拒绝 tenant_id）
TOOL_ARG_MODELS: dict[str, type[ToolArgs]] = {
    "resolve_entity": ResolveEntityArgs,
    "query_current_price": QueryCurrentPriceArgs,
    "query_orders": QueryOrdersArgs,
    "analyze_current_data": AnalyzeCurrentDataArgs,
}


class ToolResult(BaseModel):
    call_id: str
    tool: str
    args_normalized: dict[str, Any]
    query_fingerprint: str
    result_hash: str
    snapshot_version: str
    row_count: int
    complete: bool
    data: list[dict[str, Any]]
    error_code: str | None = None
    user_message: str | None = None


class ChartEvidence(BaseModel):
    call_id: str
    query_fingerprint: str
    result_hash: str


class ChartSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chart_type: Literal["bar", "line", "pie", "table"]
    title: str = Field(max_length=60)
    dimension: str
    metric: str
    unit: str = ""
    precision: int = Field(default=2, ge=0, le=4)
    rows: list[dict[str, Any]]
    evidence: ChartEvidence | None = None
