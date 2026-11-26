"""C10：工具名 → 中文动作的唯一映射（前端与事件层共用）。"""

TOOL_DISPLAY: dict[str, str] = {
    "resolve_entity": "正在核对业务对象",
    "query_current_price": "正在查询当前售价",
    "query_orders": "正在查询订单",
    "analyze_current_data": "正在分析当前数据",
}
