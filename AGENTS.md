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
