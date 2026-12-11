# Job Hunt

BOSS 直聘与 51job 岗位采集、AI 评估与打招呼投递。程序负责浏览器操作与落库，判断由 AI 给出。目前只覆盖打招呼，投递简历尚未实现。

## 前置条件

- Python 3.15 及以上，依赖用 [uv](https://docs.astral.sh/uv/) 管理
- 本机已安装 Chrome

## 浏览器

程序不启动浏览器，只通过 CDP 连接一个已在运行的 Chrome，默认端点 `http://127.0.0.1:9222`。

启动浏览器由使用者负责，需要同时给调试端口和独立用户目录：

```bash
chrome.exe --remote-debugging-port=9222 --user-data-dir=<独立目录>
```

Chrome 136 起，用默认用户目录时调试端口不生效，所以 `--user-data-dir` 必须指向一个独立目录。这个 Chrome 首次启动后需要手动登录一次对应平台，再用 `storage-state-save-boss` / `storage-state-save-job51` 导出登录态。

端点没有浏览器时，业务命令直接报错退出，不会尝试启动。端口可用 `--cdp` 覆盖。

## 安装

```bash
uv sync
# 装成全局命令，任何目录可执行；editable 让改代码后不必重装
uv tool install --editable .
```

## 工作区

工作区默认是 `~/.job-hunt/`，可用环境变量 `JOB_HUNT_WORKSPACE_DIR` 改到别处。需要提供以下文件（路径相对工作区）：

| 路径 | 内容 |
|---|---|
| `input/resume/*.json` | 简历 JSON，结构不限；多份时取修改时间最新的一份 |
| `input/job_hunt-boss.toml` | 配置，可选，见下文 |
| `browser-storage-state/boss.json` | BOSS 登录态，见下节 |
| `browser-storage-state/job51.json` | 51job 登录态，见下节 |

## 登录态

采集与投递在连上的 Chrome 里新建隔离上下文，不继承浏览器自身的 cookie，登录态按平台分别存放。

首次运行前在已登录对应平台的 Chrome 上执行：

```bash
job-hunt storage-state-save-boss    # → browser-storage-state/boss.json
job-hunt storage-state-save-job51   # → browser-storage-state/job51.json
```

命令连上 9222，把那个 Chrome 默认上下文的 cookie 写到对应路径并打印出来。登录态过期后重新执行一次即可。

## 配置

配置文件是工作区下的 `input/job_hun.toml`，可选；不写则全部用默认值。

```bash
job-hunt config-show      # 合成后的生效值
```

## 跑一遍

```bash
# 采集一页
job-hunt collect-boss --page-start 1 --page-end 1
job-hunt collect-job51 --page-start 1 --page-end 1

# 取评估上下文（简历 + 待评估岗位），--platform 必填，运行时指明
job-hunt eval-context --platform boss

# 把判断结果用 JSON 数组从 stdin 写回
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | job-hunt eval-apply

# 对有意向岗位打招呼，这是真实对外动作
job-hunt deliver --limit 5
```

每个命令的完整参数见 `--help`。

## 报错对照

| 报错 | 原因 |
|---|---|
| `connect ECONNREFUSED 127.0.0.1:9222` | Chrome 没有以调试模式启动，或端口不是 9222 |
| `简历目录没有 JSON：...` | 该路径下没有简历文件，`input/resume/` 至少需要一份 |

## License

MIT
