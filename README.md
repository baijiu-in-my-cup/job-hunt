# Job Hunt Workflow

BOSS 直聘岗位采集、AI 评估与打招呼投递。程序负责浏览器操作与落库，判断由 AI 给出。目前只覆盖打招呼，投递简历尚未实现。

## 前置条件

- Python 3.15 及以上，依赖用 [uv](https://docs.astral.sh/uv/) 管理
- 本机 Chrome 以远程调试模式启动并已登录 BOSS 直聘，默认端口 `9222`

程序通过 CDP 连接这个 Chrome，不自己启动浏览器。

## 安装

```bash
uv sync
uv tool install --editable .
```

第二条把 `job-hunt-workflow` 装成全局命令，之后在任何目录都能直接执行。数据与配置都在 `~/.job-hunt-workflow/`，与仓库放在哪无关；editable 安装让改代码后不必重装。

## 登录态

程序在连上的 Chrome 里新建隔离上下文，不继承浏览器自身的 cookie，登录态来自 `~/.job-hunt-workflow/output/job-data/browser-storage-state/boss.json`。

首次运行前需要这个文件。Chrome 已登录 BOSS 后，从它的默认上下文导出：

```bash
uv run python -c "
import asyncio, pathlib
from rebrowser_playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp('http://127.0.0.1:9222')
        target = pathlib.Path.home() / '.job-hunt-workflow/output/job-data/browser-storage-state/boss.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        await browser.contexts[0].storage_state(path=target)

asyncio.run(main())
"
```

登录态过期后重复一次。文件放在别处时用 `--browser-storage-state` 指定。

## 配置

配置文件 `~/.job-hunt-workflow/input/job_hunt-boss.toml`，可选；不写则全部用默认值。

```bash
job-hunt-workflow config example   # 可写的键与默认值
job-hunt-workflow config show      # 合成后的生效值
```

## 跑一遍

```bash
# 采集一页
job-hunt-workflow collect --page-start 1 --page-end 1

# 看待评估岗位，取评估上下文
job-hunt-workflow eval pending
job-hunt-workflow eval contextualize

# 把判断结果用 JSON 数组从 stdin 写回
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | job-hunt-workflow eval apply

# 对有意向岗位打招呼，这是真实对外动作
job-hunt-workflow deliver --limit 5
```

每个命令的完整参数见 `--help`。

## License

MIT
