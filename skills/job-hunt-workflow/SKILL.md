---
name: job-hunt-workflow
description: BOSS 直聘岗位采集、AI 评估与打招呼投递。当用户要求采集职位、分析岗位市场、筛选投递目标、生成打招呼话术，或提到 BOSS 直聘/zhipin/求职投递时使用。
allowed-tools: Bash(uv:*)
---

# Job Hunt Workflow

## Quick start

```bash
# 采集一页，页码由用户指定
uv run python -m job_hunt_workflow collect --collect-page-start 1 --collect-page-end 1

# 查看待评估岗位，再取一次评估上下文
uv run python -m job_hunt_workflow eval pending
uv run python -m job_hunt_workflow eval context

# 把 agent 的判断写成 JSON 数组，从 stdin 传给 apply
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | uv run python -m job_hunt_workflow eval apply

# 对有意向岗位打招呼，这是真实对外动作
uv run python -m job_hunt_workflow deliver --delivery-limit 5

# 查看当前生效配置（默认值与配置文件的合成结果）
uv run python -m job_hunt_workflow config show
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
uv run python -m job_hunt_workflow collect --collect-page-start 1 --collect-page-end 1
uv run python -m job_hunt_workflow collect --collect-page-start 3 --collect-page-end 3
uv run python -m job_hunt_workflow collect --collect-page-start 1 --collect-page-end 2
```

### Eval

```bash
uv run python -m job_hunt_workflow eval pending
uv run python -m job_hunt_workflow eval context
uv run python -m job_hunt_workflow eval context --eval-limit 5
echo '<JSON 数组>' | uv run python -m job_hunt_workflow eval apply
```

`eval apply` 的 JSON 数组元素字段：`platform`、`job_id`、`interested`、`greeting_message`。

### Deliver

```bash
uv run python -m job_hunt_workflow deliver --delivery-limit 5
uv run python -m job_hunt_workflow deliver --delivery-limit 5 --delivery-min-delay 60 --delivery-max-delay 120
```

### Config

```bash
uv run python -m job_hunt_workflow config show
```

打印合成后的生效配置（JSON）。路径字段是解析后的最终值，可直接看出数据库、登录态、简历目录落在哪；它不负责生成配置文件，要改配置请编辑 `input/job_hunt-boss.toml`。

### 参数速查

完整参数以 `--help` 为准。默认值只存在于模型字段，这里不重复；需要确认当前生效值时跑 `config show`。

| 参数 | 作用 |
|---|---|
| `--collect-page-start` / `--collect-page-end` | 采集页码范围，含两端 |
| `--collect-min-delay` / `--collect-max-delay` | 采集导航与滚动前的随机等待秒数 |
| `--eval-limit` | 一次评估的岗位数上限 |
| `--eval-platform` | eval 限定平台，留空表示全部 |
| `--delivery-limit` | 一次投递的岗位数上限 |
| `--delivery-min-delay` / `--delivery-max-delay` | 打招呼之间的随机等待秒数 |
| `--db` / `--browser-storage-state` | 数据库与浏览器登录态（storage state）路径 |
| `--env-file` | 额外环境变量文件，覆盖 `.env` 中的同名项 |

筛选条件（城市、学历、行业、公司规模、经验）只在 TOML 里设置，合法值见 `skills/job-hunt-workflow/job_hunt-boss.example.toml` 注释；命令行只覆盖页码、数量、路径与间隔等运行参数。

## Examples

### 只爬一页

```bash
uv run python -m job_hunt_workflow collect --collect-page-start 1 --collect-page-end 1
```

### 从中间页开始

```bash
uv run python -m job_hunt_workflow collect --collect-page-start 3 --collect-page-end 3
```

### 评估一批并写回

```bash
uv run python -m job_hunt_workflow eval context --eval-limit 5

# agent 逐条判断后
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | uv run python -m job_hunt_workflow eval apply
```

### 投递一批

```bash
uv run python -m job_hunt_workflow deliver --delivery-limit 5
```
