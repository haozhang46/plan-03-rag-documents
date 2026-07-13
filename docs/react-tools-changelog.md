# General ReAct 工具集改动记录

## 工具清单（共 17 个）

### 桌面工具（5 个）
- `read_file` — 读取工作区文件
- `list_dir` — 列出目录
- `git_status` — Git 状态
- `git_diff` — Git 差异
- `run_shell` — 执行 shell 命令

### 通用工具（7 个）
- `web_search(query, source="auto")` — 联网搜索，自动尝试 SearXNG → Bing
- `run_python(code)` — 执行 Python 代码
- `create_plan(steps)` — 创建多步计划（模糊时先问用户）
- `bilibili_search(keyword)` — 搜索 B 站视频
- `smart_search(query)` — **智能搜索：先查 RAGFlow，不够再联网**
- `find_skill(query)` — 搜索本地已安装 skill
- `find_skill_online(query)` — 搜索在线 skill 仓库

### Skill 管理（3 个）
- `create_skill(name, description, instruction, triggers)` — 创建新 skill
- `install_skill(url, name)` — 从 URL 下载安装 skill

### RAGFlow 工具（3 个）
- `ragflow_list_datasets()` — 列出所有知识库
- `ragflow_query(question, dataset_name)` — 查询知识库
- `ragflow_save_search(topic, content, dataset_name)` — 保存信息到知识库

## 关键改动

### 2026-06-24
1. `smart_search` 工具：先查 RAGFlow，如有足够结果则返回，否则 fallback 到 `web_search`
2. 前端输入 JSON 显示 bug 修复：`onSend({ text })` 解构接收 ChatInput emit
3. 前端思考过程与最终答案分离显示：`thinking` 字段折叠展示
4. SearXNG 配置简化，Bing 直接搜索 fallback

## 使用方式

1. 打开 `http://1.14.158.173:3000`
2. 左侧 DebugToolbar → Flow → 选 **`General ReAct`**
3. 提问时 LLM 自动决定用哪个工具
