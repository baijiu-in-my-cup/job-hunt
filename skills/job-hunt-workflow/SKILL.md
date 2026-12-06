---
name: job-hunt-workflow
description: BOSS 直聘岗位采集、AI 评估与打招呼投递。当用户要求采集职位、分析岗位市场、筛选投递目标、生成打招呼话术，或提到 BOSS 直聘/zhipin/求职投递时使用。
allowed-tools: Bash(uv:*)
---

# Job Hunt Workflow

## Quick start

```bash
# 采集一页，页码由用户指定
uv run python -m job_hunt_workflow collect --page-start 1 --page-end 1

# 查看待评估岗位，再取一次评估上下文
uv run python -m job_hunt_workflow eval pending
uv run python -m job_hunt_workflow eval context decide

# 把 agent 的判断写成 JSON 数组，从 stdin 传给 apply
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | uv run python -m job_hunt_workflow eval apply

# 对有意向岗位打招呼，这是真实对外动作
uv run python -m job_hunt_workflow deliver --delivery-limit 5
```

## 阶段边界

- 采集新增 0、可评估 0、可投递是三件独立的事，不能互相推导。
- 用户说「只爬一页」就只爬一页，页码由用户显式给出。不要因为前两阶段为 0 就擅自翻页、改筛选或扩大范围。
- 评估由 agent 判断，`eval apply` 只接收 agent 给出的结果。
- `deliver` 会真实发出消息，执行前确认 `--delivery-limit`；不要在未确认时批量发送。
- 登录态失效时提示用户重新保存，不要继续采集或投递。

## Commands

### Collect

```bash
uv run python -m job_hunt_workflow collect
uv run python -m job_hunt_workflow collect --page-start 1 --page-end 1
uv run python -m job_hunt_workflow collect --page-start 3 --page-end 3
uv run python -m job_hunt_workflow collect --page-start 1 --page-end 2
```

### Eval

```bash
uv run python -m job_hunt_workflow eval pending
uv run python -m job_hunt_workflow eval context decide
uv run python -m job_hunt_workflow eval context decide --eval-limit 5
echo '<JSON 数组>' | uv run python -m job_hunt_workflow eval apply
```

`eval apply` 的 JSON 数组元素字段：`platform`、`job_id`、`interested`、`greeting_message`。

### Deliver

```bash
uv run python -m job_hunt_workflow deliver --delivery-limit 5
uv run python -m job_hunt_workflow deliver --delivery-limit 5 --min-delay 60 --max-delay 120
```

### 参数速查

完整参数以 `--help` 为准。常用默认值与内置默认一致：

| 参数 | 作用 | 默认 |
|---|---|---|
| `--page-start` / `--page-end` | 采集页码范围，含两端 | 1 / 1 |
| `--eval-limit` | 一次评估的岗位数上限 | 5 |
| `--delivery-limit` | 一次投递的岗位数上限 | 5 |
| `--min-delay` / `--max-delay` | 投递间隔秒数 | 60 / 120 |
| `--config` | TOML 配置路径 | `input/job_hunt-boss.toml` |
| `--no-config` | 跳过配置文件，仅用内置默认与命令行参数 | 无 |
| `--db` / `--state` | 数据库与 BOSS 登录态路径，覆盖配置 | 见配置 |
| `--platform` | eval 限定平台，留空表示全部 | 全部 |

筛选条件（城市、学历、行业、公司规模、经验）只在 TOML 里设置，合法值见 `skills/job-hunt-workflow/job_hunt-boss.example.toml` 注释；命令行只覆盖页码、数量、路径与间隔等运行参数。

## Examples

### 只爬一页

```bash
uv run python -m job_hunt_workflow collect --page-start 1 --page-end 1
```

### 从中间页开始

```bash
uv run python -m job_hunt_workflow collect --page-start 3 --page-end 3
```

### 评估一批并写回

```bash
uv run python -m job_hunt_workflow eval context decide --eval-limit 5

# agent 逐条判断后
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | uv run python -m job_hunt_workflow eval apply
```

### 投递一批

```bash
uv run python -m job_hunt_workflow deliver --delivery-limit 5
```
