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

# 把 agent 的判断写成 JSON 数组，从 stdin 传给 apply
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | uv run python -m job_hunt_workflow eval apply

# 对有意向岗位打招呼，这是真实对外动作
uv run python -m job_hunt_workflow deliver --limit 5

# 查看当前生效配置（默认值与配置文件的合成结果）
uv run python -m job_hunt_workflow config show
```

## 阶段边界

- 采集新增 0、可评估 0、可投递是三件独立的事，不能互相推导。
- 用户说「只爬一页」就只爬一页，页码由用户显式给出。不要因为前两阶段为 0 就擅自翻页、改筛选或扩大范围。
- 评估由 agent 判断，`eval apply` 只接收 agent 给出的结果。
- `deliver` 会真实发出消息，执行前确认 `--limit`；不要在未确认时批量发送。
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
uv run python -m job_hunt_workflow eval context
uv run python -m job_hunt_workflow eval context --limit 5
echo '<JSON 数组>' | uv run python -m job_hunt_workflow eval apply
```

`eval apply` 的 JSON 数组元素字段：`platform`、`job_id`、`interested`、`greeting_message`。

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

`config show` 打印合成后的生效配置（JSON）。路径字段是解析后的最终值，可直接看出数据库、登录态、简历目录落在哪。

`config example` 打印可用的配置键，由模型字段生成：键名、默认值、合法值都只有字段那一份真源，不会与代码漂移。要改配置时按它的注释写 `input/job_hunt-boss.toml`，只取消注释确实要改的项。

### 参数速查

完整参数以 `--help` 为准。默认值只存在于模型字段，这里不重复；需要确认当前生效值时跑 `config show`。

| 参数 | 适用命令 | 作用 |
|---|---|---|
| `--page-start` / `--page-end` | `collect` | 采集页码范围，含两端 |
| `--min-delay` / `--max-delay` | `collect` | 采集导航与滚动前的随机等待秒数 |
| `--limit` | `deliver` | 一次投递的岗位数上限 |
| `--min-delay` / `--max-delay` | `deliver` | 打招呼之间的随机等待秒数 |
| `--limit` | `eval` | 一次评估的岗位数上限 |
| `--platform` | `eval` | 限定平台，留空表示全部 |
| `--db` / `--browser-storage-state` | 全部 | 数据库与浏览器登录态（storage state）路径 |
| `--env-file` | 全部 | 额外环境变量文件，覆盖 `.env` 中的同名项 |

参数名与配置字段同名，归属由所在命令决定：`collect` 的参数写进 `[collect]`，`deliver` 的写进 `[deliver]`，`eval` 的写进 `[eval]`。因此 `--limit` 在 `deliver` 下是投递上限、在 `eval` 下是评估上限，互不影响。

筛选条件（城市、学历、行业、公司规模、经验）只在 TOML 里设置，键与合法值见 `config example`；命令行只覆盖页码、数量、路径与间隔等运行参数。值填错时启动即报错并列出全部合法值，不需要事先背下枚举。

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

# agent 逐条判断后
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | uv run python -m job_hunt_workflow eval apply
```

### 投递一批

```bash
uv run python -m job_hunt_workflow deliver --limit 5
```
