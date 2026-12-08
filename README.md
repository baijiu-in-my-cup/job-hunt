# Job Hunt Workflow

把 BOSS 直聘的求职流程拆成三个可独立执行的步骤：采集岗位、评估意向、打招呼。

程序负责浏览器操作与数据落库，判断交给 AI。

## 为什么这样切

让 LLM 直接操作浏览器不可靠，流程分支多、页面会变、出错无法复现；但用规则判断岗位是否合适，又不如 LLM 准。

所以分工是：AI 看岗位详情给出结论，程序按结论执行动作并留下记录。每一步的输入输出都是结构化数据，可以单独重跑、单独检查。

## 三个阶段

| 阶段 | 命令 | 做什么 | 落库 |
|---|---|---|---|
| 采集 | `collect` | 翻页抓取岗位详情 | `jobs` |
| 评估 | `eval pending` / `eval context` / `eval apply` | AI 逐条判断意向并生成话术 | `jobs.interested` + `conversations`（`status=created`） |
| 投递 | `deliver` | 打开聊天页发送话术 | `conversations`（`status=greeted`） |

三阶段严格独立：采集新增 0 不代表不能评估，可评估 0 不代表不能投递。任何一段都可以单独跑，不需要凑齐。

目前只覆盖「打招呼」。投递简历（`apply`）尚未实现。

## 前置条件

- Python 3.15 及以上，依赖用 [uv](https://docs.astral.sh/uv/) 管理
- 本机 Chrome 以远程调试模式启动，且已登录 BOSS 直聘

程序通过 CDP 连接这个 Chrome，不自己启动浏览器。登录态由配置项 `browser_storage_state` 指向的 JSON 文件提供，退出时会把最新的写回去。

## 安装与配置

```bash
uv sync
```

不写配置文件也能跑，所有字段都有默认值。要改配置就在 `input/job_hunt-boss.toml` 里写，可用键与默认值看：

```bash
uv run python -m job_hunt_workflow config example
```

想看合成之后的实际生效值：

```bash
uv run python -m job_hunt_workflow config show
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

`eval apply` 的输入字段与每个命令的完整参数，见对应命令的 `--help`。

## 设计取舍

**判断与执行分离。** 评估结论全部来自外部，`eval apply` 不推断、不补全、不替你决定。程序只做两件确定的事：写库、发消息。

**待发队列就是会话表。** 评估判定「有意向」时建一条 `status=created` 的会话，话术存在会话上；投递阶段直接读这些会话。岗位表不存话术和动作状态，避免同一份数据在两个地方各写一遍。

**每个写动作都产一条 Trace。** `traces` 表记录每个运行做了什么、耗时多少、失败原因是什么。读操作（`eval pending` / `eval context`）也产出同构的 Trace 打到 stdout，但不落库——查询不是一次运行。

**平台层只产出领域数据。** `platforms/boss` 只做浏览器操作，产出 `JobPosting` / `Conversation`，不认识数据库，也不知道 Trace 的存在。落库、异常兜底、运行记录归 `service`。加一个新平台就是加一个 `platforms/<name>` 包。

**默认值只有一份。** 每个字段的默认值写在 pydantic 模型上，CLI 参数、配置文件、示例配置都从它派生，没有第二份手写的副本。

## 目录结构

```
src/job_hunt_workflow/
  cli.py              argparse 注册，每个命令一个类
  config.py           配置模型，CLI 参数与 TOML 合成
  schemas.py          领域模型：岗位、会话、Trace
  platforms/boss/     浏览器操作，只产出领域数据
  service/            编排一次运行：调平台层、落库、记 Trace
  database/           SQLAlchemy 模型与仓储
  browser_manager.py  CDP 连接与浏览器生命周期
```

## 数据与隐私

数据全在本机，SQLite 文件在 `output/job-data/jobs.db`。

以下内容不进版本库：`.env*`、`input/`（简历与配置）、`output/`（数据库与登录态）、`.workbuddy/`。仓库里不含任何真实简历、联系方式或投递记录。

## 开发

```bash
uv run ruff check src
uv run ruff format src
uv run ty check
pre-commit install
```

## License

MIT
