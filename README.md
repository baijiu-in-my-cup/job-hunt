# Job Hunt Workflow

BOSS 直聘岗位采集、AI 评估与打招呼投递。程序负责浏览器操作与落库，判断由 AI 给出。目前只覆盖打招呼，投递简历尚未实现。

## 前置条件

- Python 3.15 及以上，依赖用 [uv](https://docs.astral.sh/uv/) 管理
- 本机已安装 Chrome

## 浏览器

程序通过 CDP 连接 Chrome，默认端点 `http://127.0.0.1:9222`。

```bash
job-hunt-workflow browser-open    # 用工作区下的 browser-profile/ 启动 Chrome
job-hunt-workflow browser-close   # 关闭调试端点上的 Chrome
```

Chrome 136 起用默认用户目录时调试端口不生效，所以 `browser-open` 必须给独立目录，默认是工作区下的 `browser-profile/`，可用 `--user-data-dir` 改；端口取自 `--cdp` 的端口部分。这个 Chrome 首次启动后需要手动登录一次 BOSS。

端点已经有浏览器时 `browser-open` 不启动第二个，直接退出。所以自己用 `--remote-debugging-port` 起过 Chrome 的话，跳过 `browser-open` 即可，后面的命令连的都是这个 Chrome。

## 安装

```bash
uv sync
# 装成全局命令，任何目录可执行；editable 让改代码后不必重装
uv tool install --editable .
```

## 工作区

工作区默认是 `~/.job-hunt-workflow/`，可用环境变量 `JOB_HUNT_WORKSPACE_DIR` 改到别处。需要提供以下文件（路径相对工作区）：

| 路径 | 内容 |
|---|---|
| `input/resume/*.json` | 简历 JSON，结构不限；多份时取修改时间最新的一份 |
| `input/job_hunt-boss.toml` | 配置，可选，见下文 |
| `browser-storage-state/boss.json` | 登录态，见下节 |

## 登录态

采集与投递在连上的 Chrome 里新建隔离上下文，不继承浏览器自身的 cookie，登录态来自工作区下的 `browser-storage-state/boss.json`。

首次运行前需要这个文件。在已登录 BOSS 的 Chrome 上执行：

```bash
job-hunt-workflow storage-state-save
```

它连上 9222，把那个 Chrome 默认上下文的 cookie 写到上面那个路径，并打印实际写入位置。登录态过期后重新执行一次即可；文件放在别处时可用 `--storage-state` 指定。

## 配置

配置文件是工作区下的 `input/job_hunt-boss.toml`，可选；不写则全部用默认值。

```bash
job-hunt-workflow config-example   # 可写的键与默认值
job-hunt-workflow config-show      # 合成后的生效值
```

## 跑一遍

```bash
# 采集一页
job-hunt-workflow collect --page-start 1 --page-end 1

# 看待评估岗位，取评估上下文
job-hunt-workflow eval-pending
job-hunt-workflow eval-contextualize

# 把判断结果用 JSON 数组从 stdin 写回
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | job-hunt-workflow eval-apply

# 对有意向岗位打招呼，这是真实对外动作
job-hunt-workflow deliver --limit 5
```

每个命令的完整参数见 `--help`。

## 报错对照

| 报错 | 原因 |
|---|---|
| `connect ECONNREFUSED 127.0.0.1:9222` | Chrome 没有以调试模式启动，或端口不是 9222 |
| `简历目录没有 JSON：...` | 该路径下没有简历文件，`input/resume/` 至少需要一份 |

## License

MIT
