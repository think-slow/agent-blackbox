# agent-blackbox

给 Python Agent 加一个"黑匣子"——100 行代码实现完整的运行日志记录 + DuckDB 事后分析。

## 它解决什么问题

Agent 跑着跑着就挂了——工具调用死循环、token 疯涨、预算烧光，但你不知道哪一步出了问题。

agent-blackbox 让 Agent 的每一步都留下记录：调了什么工具、传了什么参数、花了多少钱、哪一步出了错。出事了不用猜，用 SQL 查。

## 核心特性

- **零依赖**：只需要 Python 标准库，`pip install` 都不需要
- **自动记录**：工具调用的开始/结束/异常、每轮成本、护栏检查，全自动
- **敏感信息脱敏**：api_key、token、password 自动替换为 `[redacted]`
- **成本护栏**：轮次限制 + 预算限制，超了就停
- **DuckDB 事后分析**：直接用 SQL 查 JSONL 日志，不需要数据库服务器

## 快速开始

### 1. 复制核心模块

```bash
cp references/agent_blackbox.py your_project/
```

### 2. 在你的 Agent 代码里使用

```python
from agent_blackbox import AgentBlackBox, stop_if_needed, RunStopped

box = AgentBlackBox("traces/agent.jsonl")
spent_usd = 0.0
max_turns = 10
max_usd = 1.0

box.record("run_start", question="你的问题", max_turns=max_turns, max_usd=max_usd)

turn = 0
while True:
    turn += 1
    stop_if_needed(box, turn=turn, max_turns=max_turns, spent_usd=spent_usd, max_usd=max_usd)

    # 包裹 LLM 调用
    with box.tool("llm_chat", model="your-model", turn=turn):
        response = your_llm_call(...)

    # 包裹工具调用
    with box.tool("search", query="your query"):
        result = your_tool_call(...)

    # 记录每轮成本
    box.record("turn_end", turn=turn, turn_cost_usd=0.001, total_cost_usd=spent_usd)
```

### 3. 跑完之后用 DuckDB 查日志

```python
import duckdb

conn = duckdb.connect()
conn.execute("CREATE OR REPLACE VIEW events AS SELECT * FROM read_json_auto('traces/agent.jsonl')")

# 工具报错
conn.execute("SELECT data.tool, data.error_type, data.error, data.duration_ms FROM events WHERE type = 'tool_error'")

# 每轮成本
conn.execute("SELECT data.turn, data.turn_cost_usd, data.total_cost_usd FROM events WHERE type = 'turn_end'")

# 慢工具
conn.execute("SELECT data.tool, data.duration_ms FROM events WHERE type = 'tool_end' ORDER BY data.duration_ms DESC LIMIT 5")
```

### 4. 跑 Demo 体验完整效果

```bash
pip install duckdb
python references/demo.py
```

Demo 包含模拟崩溃 + DuckDB 事后分析，5 分钟看到完整效果。

## 三个组件

### 组件一：AgentBlackBox —— 事件记录器

```python
box = AgentBlackBox("traces/agent.jsonl")

# 记录任意事件
box.record("run_start", question="xxx", max_turns=10)

# 自动包裹工具调用（记录开始、结束、异常）
with box.tool("search", query="xxx", api_key="sk-xxx"):
    result = search("xxx")  # api_key 自动脱敏为 [redacted]
```

### 组件二：stop_if_needed —— 成本护栏

```python
# 每轮检查：超轮次或超预算就抛 RunStopped 异常
stop_if_needed(box, turn=turn, max_turns=10, spent_usd=spent_usd, max_usd=1.0)
```

每次检查都会记录 `guard_check` 事件，即使 Agent 没被拦下，你也能事后回溯每轮的预算消耗。

### 组件三：DuckDB 查询 —— 事后分析

DuckDB 的 `read_json_auto()` 直接把 JSONL 文件当表用——不需要建表、不需要导入、不需要启动服务。

## 记录的事件类型

| 事件类型 | 触发时机 | 记录内容 |
|---------|---------|---------|
| `run_start` | Agent 启动 | question、max_turns、max_usd |
| `turn_start` | 每轮开始 | turn、message_count |
| `tool_start` | 工具调用开始 | tool、input（自动脱敏） |
| `tool_end` | 工具调用成功 | tool、ok、duration_ms |
| `tool_error` | 工具调用异常 | tool、error_type、error、traceback、duration_ms |
| `turn_end` | 每轮结束 | turn、turn_cost_usd、total_cost_usd |
| `guard_check` | 护栏检查 | turn、spent_usd、max_usd |
| `guard_stop` | 护栏拦截 | reason（max_turns/budget）、turn、spent_usd |
| `run_end` | Agent 结束 | answer、total_cost_usd |

## 星河社区 / ERNIE API 适配

如果你在星河社区用 ERNIE API，加一个成本估算函数即可：

```python
def estimate_cost_ernie(input_tokens: int, output_tokens: int) -> float:
    return input_tokens * 0.0000004 + output_tokens * 0.000001

# 在 turn_end 时计算
turn_cost = estimate_cost_ernie(response.usage.prompt_tokens, response.usage.completion_tokens)
spent_usd += turn_cost
```

## 作为 Claude Code Skill 使用

如果你用 Claude Code（或 Ducc），可以把本仓库作为 Skill 安装，用自然语言触发：

| 你说什么 | 发生什么 |
|---------|---------|
| "给 agent 加日志" | 自动扫描代码，在正确位置注入黑匣子 |
| "查 agent 日志" | 自动找到 JSONL 日志，跑 DuckDB 分析 |
| "跑 agent-blackbox demo" | 生成 demo 脚本，5 分钟体验完整效果 |

安装方式：将本仓库内容放到 `~/.claude/skills/agent-blackbox/` 目录下即可。

## License

MIT
