# AGENTS RULES

## 代码约定

使用uv进行环境管理(pyproject.toml)。

开发准则：

- **根因修复，用正确逻辑直接覆盖，不要打补丁**

- **KISS编码风格，禁止使用表情以及序号说明**

### 代码风格

数据模型使用pydantic BaseModel驱动，所有字段必须用`Field(description=...)`写明含义。

使用f-string。

使用`object`而不是`Any`的TypeHints。

路径导入使用`import pathlib`。

所有 import 统一放在模块顶部，禁止在函数内部导入。

关键字传参。

### 错误处理

禁止用 bool 或 None 表示出错，应通过异常传递错误信息。

忽略错误时必须注释说明原因。

错误日志只在 except 块中出现，raise 处禁止打日志。

### 注释

注释解释 why（业务意图、架构权衡、边界情况处理），诚实说明已知缺陷、隐含假设、未知边界。

文件头、函数、类等无需 docstring，类型标注 + 命名 + 模块设计应自解释。

项目使用[better-todo-tree-插件](https://github.com/FanaticPythoner/better-todo-tree)。
**你必须使用`# AI:...`进行标记，你对自己的注释标记享有绝对的支配权。**

`# TODO:...`是你唯一可覆盖的人类的注释。

`# TOAI:...`是人类手动修改代码后留下的同步信号，含义是「这条需要转达给 AI」。它记录人类自己的决断、意图或对 AI 上一版实现的不满，优先级高于既有实现——不得当作普通注释忽略，也不得擅自覆盖人类已改动的代码。

除此之外，尊重人类的注释，不得修改。

## issue 处理

### 每次任务的前置动作

收到任何任务时，先扫描本次涉及文件的 `# TODO:` 与 `# TOAI:`，逐条公开复述其含义，确认理解后再动手。这是硬性顺序：先同步人类手动改动，再执行任务本身。

`# TOAI:` 的处理方式是「读懂并按其意图调整实现」，不是把它当作待办清单逐条打勾；标记本身在意图落实后由 AI 用 `# AI:` 注释替换或删除。

### 推进顺序

每条 issue 的处理顺序固定，任一步不满足就停下等人类确认。

开工前先完成「每次任务的前置动作」，再公开复述本条要改什么、涉及哪些文件。

给方案。存在两种以上合理选择时列 pros/cons 交由人类决定，不擅自选。

实现后自查：`ruff check`、`ty`、`pytest`。能自动验证的验收项由 AI 跑完并在提交前给出证据。

需要真实环境才能判断的验收项交给人类，附具体命令与预期结果。

提交信息写 `Refs #N`，只 add 自己改过的具体文件路径。`Closes #N` 留给 `dev → main` 的 PR，由人类合并。

提交后在 issue 下留一条评论：改了什么、哪些验收项已验证、哪些未验证、遗留问题。这条评论是该 issue 的接续依据，下次会话从它读起，不依赖对话记忆。

### 强制停止

出现以下情况必须停下，不自行扩大范围：

- 需要改动 issue 描述之外的文件或行为

- 发现新问题，另记 issue，不并入当前改动

- 验收无法自动验证

- 方案有两种以上合理选择

## 浏览器自动化（Playwright）

以下规则中的 Python 写法（`get_by_role`、`pw_expect`、`Pydantic` 等）仅作示例，原则跨语言通用，按所在项目实际语言改写。

先获取ARIA snapshot树，若ARIA snapshot无法获取准确信息，再根据ARIA snapshot中的ref获取该元素下的详细DOM结构。

### Locator

优先使用 Playwright 生成的 code locator。生成代码前先确定代码环境：语言（Python / TypeScript）、API 是同步还是异步。

期望的引擎优先级：语义 locator > `#id` >`.class`。

优先用 Locator operators（`and_` / `or_` / `within()`）和 Filtering Locators（`filter(has_text=...)` / `filter(has=...)`）把定位收敛到唯一。

不要用 `.first` / `.nth()` 绕开 strict 检查，也不要靠模糊的包含匹配凑合，页面变化后它们会指向错误元素。

同一前缀重复出现就抽父 locator 再内部相对查找。locator 变量统一 `_locator` 后缀。

### 断言

擅用断言，不手写 if + raise。

可见性断言用带 timeout 的 `pw_expect(locator).to_be_visible()` 或 `locator.wait_for()`。

### 捕获响应

响应捕获用 `expect_response` 包住触发动作，外部响应过 Pydantic 严格校验，结构不符抛 `ValidationError`，不静默吞异常。
