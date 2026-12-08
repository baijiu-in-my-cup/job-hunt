---
name: job-hunt-workflow
description: BOSS 直聘岗位采集、AI 评估与打招呼投递。当用户要求采集职位、分析岗位市场、筛选投递目标、生成打招呼话术，或提到 BOSS 直聘/zhipin/求职投递时使用。
allowed-tools: Bash(job-hunt-workflow:*)
---

# Job Hunt Workflow

## Quick start

```bash
# 用工作区下的 browser-profile/ 启动 Chrome，首次需要手动登录 BOSS
job-hunt-workflow browser-open

# 登录态过期后重新导出
job-hunt-workflow storage-state-save

# 采集一页，页码由用户指定
job-hunt-workflow collect --page-start 1 --page-end 1

# 查看待评估岗位，再取一次评估上下文
job-hunt-workflow eval-pending
job-hunt-workflow eval-contextualize

# 把你的判断写成 JSON 数组，从 stdin 传给 apply
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | job-hunt-workflow eval-apply

# 对有意向岗位打招呼，这是真实对外动作
job-hunt-workflow deliver --limit 5

# 查看当前生效配置（默认值与配置文件的合成结果）
job-hunt-workflow config-show

# 用完关掉浏览器
job-hunt-workflow browser-close
```

## 阶段边界

- 采集新增 0、可评估 0、可投递是三件独立的事，不能互相推导。
- 用户说「只爬一页」就只爬一页，页码由用户显式给出。不要因为前两阶段为 0 就擅自翻页、改筛选或扩大范围。
- 评估由你判断，`eval-apply` 只负责把你给出的结论写进数据库，不替你推断。
- `deliver` 会真实给对方发消息，属于不可撤回的对外动作。执行前跟用户确认这次要投几个。
- 登录态失效时不要继续采集或投递，先提示用户。
