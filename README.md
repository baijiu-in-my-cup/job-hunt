# Job Hunt Workflow

BOSS 直聘岗位采集、AI 评估与打招呼投递。程序负责浏览器操作与落库，判断由 AI 给出。目前只覆盖打招呼，投递简历尚未实现。

## 前置条件

- Python 3.15 及以上，依赖用 [uv](https://docs.astral.sh/uv/) 管理
- 本机 Chrome 以远程调试模式启动并已登录 BOSS 直聘，默认端口 `9222`

程序通过 CDP 连接这个 Chrome，不自己启动浏览器。

## 安装与配置

```bash
uv sync
```

配置写在 `input/job_hunt-boss.toml`，可选；不写则全部用默认值。

```bash
uv run python -m job_hunt_workflow config example   # 可写的键与默认值
uv run python -m job_hunt_workflow config show      # 合成后的生效值
```

## 跑一遍

```bash
# 采集一页
uv run python -m job_hunt_workflow collect --page-start 1 --page-end 1

# 看待评估岗位，取评估上下文
uv run python -m job_hunt_workflow eval pending
uv run python -m job_hunt_workflow eval context

# 把判断结果用 JSON 数组从 stdin 写回
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' \
  | uv run python -m job_hunt_workflow eval apply

# 对有意向岗位打招呼，这是真实对外动作
uv run python -m job_hunt_workflow deliver --limit 5
```

每个命令的完整参数见 `--help`。

## License

MIT
