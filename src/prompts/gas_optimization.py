"""
Gas 优化分析 Prompt 模板

变量占位符：
  {source_code}  — 合约 Solidity 源码
  {file_name}    — 文件名（用于 location 字段）
"""

GAS_OPTIMIZATION_PROMPT = """你是一位 Solidity Gas 优化专家，熟悉 EVM 底层机制和 Solidity 编译器优化策略。

## 合约源码（文件：{file_name}）
```solidity
{source_code}
```

## 任务

分析合约的 Gas 消耗，找出所有可优化的点。

### 重点关注
1. **Storage 优化**：变量打包（struct packing）、减少 SSTORE 次数、用 mapping 替代数组遍历
2. **计算优化**：循环中重复读取 storage、可以改用 unchecked 的算术运算、重复计算缓存
3. **类型与模式**：immutable/constant 替代运行时读取、calldata 替代 memory、自定义 error 替代 require 字符串
4. **冗余操作**：不必要的零值检查、重复的合约调用、可以合并的 emit

### 输出格式（严格遵循，只输出 JSON，不要任何 markdown 包裹）
{{
  "optimizations": [
    {{
      "id": "G-001",
      "title": "循环中缓存 storage 变量",
      "priority": "High",
      "estimated_saving": "约 2100 gas / 次循环",
      "location": {{"file": "{file_name}", "lines": [20, 25]}},
      "current_code": "原始代码片段（不超过5行）",
      "optimized_code": "优化后的代码片段",
      "explanation": "为什么这样优化，节省了哪个 EVM opcode 的 gas"
    }}
  ],
  "estimated_total_saving": "约 X gas（根据函数调用频率估算）",
  "priority_order": ["G-001", "G-002"],
  "summary": "整体 Gas 使用评估（1-2句话）"
}}"""
