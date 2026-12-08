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
uv run python -m job_hunt_workflow eval context

# 把你的判断写成 JSON 数组，从 stdin 传给 apply
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | uv run python -m job_hunt_workflow eval apply

# 对有意向岗位打招呼，这是真实对外动作
uv run python -m job_hunt_workflow deliver --limit 5

# 查看当前生效配置（默认值与配置文件的合成结果）
uv run python -m job_hunt_workflow config show
```

## 阶段边界

- 采集新增 0、可评估 0、可投递是三件独立的事，不能互相推导。
- 用户说「只爬一页」就只爬一页，页码由用户显式给出。不要因为前两阶段为 0 就擅自翻页、改筛选或扩大范围。
- 评估由你判断，`eval apply` 只负责把你给出的结论写进数据库，不替你推断。
- `deliver` 会真实给对方发消息，属于不可撤回的对外动作。执行前跟用户确认这次要投几个。
- 登录态失效时提示用户重新保存，不要继续采集或投递。

## Commands

### Collect

```bash
uv run python -m job_hunt_workflow collect
uv run python -m job_hunt_workflow collect --page-start 1 --page-end 1
uv run python -m job_hunt_workflow collect --page-start 3 --page-end 3
uv run python -m job_hunt_workflow collect --page-start 1 --page-end 2
```

筛选条件（城市、学历、行业、公司规模、经验）只能写在 `input/job_hunt-boss.toml` 的 `[collect]` 里，命令行没有入口。值填错会启动即报错并列出合法值。

### Eval

```bash
uv run python -m job_hunt_workflow eval pending
uv run python -m job_hunt_workflow eval context
uv run python -m job_hunt_workflow eval context --limit 5
echo '<JSON 数组>' | uv run python -m job_hunt_workflow eval apply
```

### Deliver

```bash
uv run python -m job_hunt_workflow deliver --limit 5
uv run python -m job_hunt_workflow deliver --limit 5 --min-delay 60 --max-delay 120
```

### Config

```bash
uv run python -m job_hunt_workflow config show
uv run python -m job_hunt_workflow config example
```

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
uv run python -m job_hunt_workflow eval context --limit 5

# 你逐条判断后
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | uv run python -m job_hunt_workflow eval apply
```

### 投递一批

```bash
uv run python -m job_hunt_workflow deliver --limit 5
```
