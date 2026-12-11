---
name: job-hunt
description: BOSS 直聘与 51job 岗位采集、AI 评估与打招呼投递。当用户要求采集职位、分析岗位市场、筛选投递目标、生成打招呼话术，或提到 BOSS 直聘/zhipin/51job/求职投递时使用。
allowed-tools: Bash(job-hunt:*)
---

# Job Hunt

## 采集

前置条件：浏览器已由使用者启动并开启调试端口（默认 `http://127.0.0.1:9222`）。程序不负责启动浏览器，端点无浏览器时命令直接失败。

```bash
# 在已登录对应平台的 Chrome 上导出登录态，登录后才能导出有效登录态
job-hunt storage-state-save-boss    # → browser-storage-state/boss.json
job-hunt storage-state-save-job51   # → browser-storage-state/job51.json

# 采集岗位写库，页码由用户给出；按平台选择命令
job-hunt collect-boss --page-start 1 --page-end 1
job-hunt collect-job51 --page-start 1 --page-end 1
```

## 评估

```bash
# 取评估上下文：简历 + 待评估岗位，--platform 必填，运行时指明
job-hunt eval-context --platform boss
# 把评估结论从 stdin 写回数据库
echo '[{"platform":"boss","job_id":"...","interested":true,"greeting_message":"..."}]' | job-hunt eval-apply
```

## 投递

```bash
# 对意向岗位打招呼，真实发消息
job-hunt deliver --limit 5
```

## 配置

```bash
job-hunt config-show     # 默认值与配置文件的合成结果（JSON）
```
