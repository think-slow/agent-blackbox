"""Agent Black Box Demo — 模拟崩溃 + DuckDB事后分析

使用方法：
1. python3 demo.py              # 跑模拟崩溃
2. 查看 traces/run.jsonl         # 看原始日志
3. DuckDB 查询部分在脚本底部自动执行
"""
import random
import time
import os

from agent_blackbox import AgentBlackBox, stop_if_needed, RunStopped


# --- 模拟工具 ---

def search_docs(query: str, api_key: str) -> list[str]:
    """模拟文档搜索工具——当query含'timeout'时触发超时"""
    time.sleep(random.uniform(0.05, 0.2))
    if "timeout" in query.lower():
        raise TimeoutError("Document search timed out")
    return [
        "JSONL works well for append-only traces.",
        "Context managers are useful around tool calls.",
        "DuckDB can query JSON files without a server.",
    ]


def estimate_cost(input_tokens: int, output_tokens: int) -> float:
    return input_tokens * 0.0000005 + output_tokens * 0.0000015


# --- 模拟Agent运行 ---

def run_agent(question: str, max_usd: float = 0.01, max_turns: int = 3) -> str:
    box = AgentBlackBox("traces/run.jsonl")
    messages = [{"role": "user", "content": question}]
    spent_usd = 0.0

    box.record("run_start", question=question, max_turns=max_turns, max_usd=max_usd)

    for turn in range(1, max_turns + 1):
        stop_if_needed(box, turn=turn, max_turns=max_turns,
                       spent_usd=spent_usd, max_usd=max_usd)
        box.record("turn_start", turn=turn, message_count=len(messages))

        query = question if turn == 1 else "python jsonl duckdb traces"

        try:
            with box.tool("search_docs", query=query, api_key="sk-demo-key-12345"):
                docs = search_docs(query=query, api_key="sk-demo-key-12345")
            messages.append({"role": "tool", "content": "\n".join(docs)})
        except TimeoutError:
            messages.append({"role": "tool", "content": "[ERROR] search timed out, retrying with fallback query"})

        turn_cost = estimate_cost(
            input_tokens=sum(len(m["content"].split()) for m in messages),
            output_tokens=120,
        )
        spent_usd += turn_cost
        box.record("turn_end", turn=turn,
                   turn_cost_usd=round(turn_cost, 6),
                   total_cost_usd=round(spent_usd, 6))

    answer = "Record every tool call as JSONL, then query failures after the run."
    box.record("run_end", answer=answer, total_cost_usd=round(spent_usd, 6))
    return answer


# --- DuckDB 事后分析 ---

def analyze_traces(trace_path: str = "traces/run.jsonl"):
    import duckdb
    conn = duckdb.connect()
    conn.execute(f"CREATE OR REPLACE VIEW events AS SELECT * FROM read_json_auto('{trace_path}')")

    print("\n📋 1. 事件统计:")
    for row in conn.execute("SELECT type, count(*) AS events FROM events GROUP BY type ORDER BY events DESC").fetchall():
        print(f"  {row[0]:<20} {row[1]:>6}")

    print("\n📋 2. 工具报错:")
    errors = conn.execute("SELECT data.tool, data.error_type, data.error, data.duration_ms FROM events WHERE type = 'tool_error'").fetchall()
    if errors:
        for row in errors:
            print(f"  {row[0]} | {row[1]} | {row[2]} | {row[3]:.2f}ms")
    else:
        print("  无工具报错")

    print("\n📋 3. 慢工具 Top5:")
    slow = conn.execute("SELECT data.tool, data.duration_ms FROM events WHERE type = 'tool_end' ORDER BY data.duration_ms DESC LIMIT 5").fetchall()
    if slow:
        for row in slow:
            print(f"  {row[0]} | {row[1]:.2f}ms")
    else:
        print("  无工具执行记录")

    print("\n📋 4. 每轮成本:")
    for row in conn.execute("SELECT data.turn, data.turn_cost_usd, data.total_cost_usd FROM events WHERE type = 'turn_end' ORDER BY data.turn").fetchall():
        print(f"  Turn {row[0]}: ${row[1]:.6f} (累计 ${row[2]:.6f})")

    print("\n📋 5. 敏感信息脱敏:")
    sample = conn.execute("SELECT data.input FROM events WHERE type = 'tool_start' LIMIT 1").fetchall()
    if sample:
        has_redacted = "[redacted]" in str(sample[0][0])
        print(f"  {'✅ API key 已脱敏' if has_redacted else '⚠️ API key 未脱敏!'}")

    conn.close()


if __name__ == "__main__":
    print("=" * 60)
    print("Agent Black Box Demo")
    print("=" * 60)

    try:
        result = run_agent("How should I debug timeout issues in Python agent tools?")
        print(f"\n✅ Agent 完成: {result}")
    except RunStopped as e:
        print(f"\n🛑 Agent 被护栏停止: {e}")
    except Exception as e:
        print(f"\n❌ Agent 异常: {type(e).__name__}: {e}")

    analyze_traces()
