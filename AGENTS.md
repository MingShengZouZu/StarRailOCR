# StarRailOCR 仓库开发铁律（AGENTS.md）

- **唯一权威规范**：`MingShengZouZu/StarRailCore/docs/CONTRACT.md`（本地兄弟路径通常为 `../StarRailCore/docs/CONTRACT.md`）。凡涉及跨模块目录/文件格式、端口、`module.json`/`registry.json`、内嵌协议、视觉 Token、README 主页或发版流程，**必须先按需查阅该文档**；严禁在下游仓库单边分叉修改契约。
- **命名与端口红线**：全生态统一无连字符 PascalCase，端口固定为：
  - `StarRailCore`（纯数据底库，无端口）
  - `StarRailToolbox`（`:8730`）
  - `StarRailMagicData`（`:8731`）
  - `StarRailCalc`（`:8732`）
  - **`StarRailOCR`（`:8733`，本仓库）**
  - `StarRailRunner`（`:8734`）
  - 禁止在新代码、新配置与新文档中使用已淘汰旧名 `StarRailData` 及废止字段 `dataPacks`（统一用 `requires` / `optional`）。
- **共享目录与数据安全**：
  - 绝不硬编码 `<dataRoot>` 路径，一律通过 `STARRAIL_DATA_DIR` → `STARRAIL_HUB_HOME` → `%LOCALAPPDATA%\StarRailHub\bootstrap.json` 解析。
  - 写 `<dataRoot>/user/inventory.json` 必须做**前向无损合并**（保留未知顶层键及 `stamina` 扩展字段），禁止整块白名单覆盖。
  - `--uac-admin` 模式下的本地写 POST 接口必须绑定 `127.0.0.1`、校验本机 `Host`/`Origin`（放行 `127.0.0.1:8730`）并强制 `Content-Type: application/json`。
  - 被 Toolbox 以 `--no-gui` + iframe 内嵌运行时，**不得强依赖 `window.pywebview`**。
- **界面大改与发版同步硬约束**：
  - 凡 UI 布局、视觉风格或核心交互发生大改，**发版前必须同步重截 `docs/screenshots/`（推荐 `.webp`/`.png`、单图 ≤ 500 KB、隐藏 UID 与真实路径）并更新 `README.md` 对应描述**。
  - `README.md` 遵循 `CONTRACT.md` §9 统一风格（以 `StarRailMagicData` 居中 Hero 为蓝本）：居中 Hero 区（`84px` `app.svg` + `# ✦ 模块名` + `style=flat-square` 星轨徽章 + 锚点导航）、`## 1.`~`## 6.` 章节骨架、2 图并排/`<details>` 折叠截图、Mermaid 生态图与 4 列生态互联表（含 `CONTRACT.md` 外链）。
- **零隐私泄露与发版体检**：严禁在代码、README、截图或 Release 中暴露本机用户名、个人目录、游戏 UID 或私网代理；发版前运行 `python ../StarRailCore/scripts/check_repo_contract.py .` 做自动体检。
