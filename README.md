# 批处理任务流程图

一个本地批处理任务依赖查看工具。应用使用 Python 后端、SQLite 本地存储、HTML/CSS/JavaScript 前端，并通过桌面 WebView 打开窗口。

## 功能

- 按项目管理任务依赖数据
- 从 Excel 导入任务配置和任务关系
- 导出当前项目的 Excel 配置
- 导出当前项目的 SVG 流程图
- 自动识别冗余依赖关系
- 支持按任务高亮上下游、只看上游、只看下游
- 支持由左向右、由上到下两种展示方向
- 支持曲线和正交折线两种连线样式
- 支持手动拖动节点，并在确认后保存布局
- 支持按任务类型配置颜色、备注和显示状态

## 数据格式

导入文件为 Excel，包含两个 Sheet。

`job_metadata`：任务配置表

| 字段 | 说明 |
| --- | --- |
| job_nm | 任务名 |
| job_type | 任务类型 |
| comment1 | 备注 1 |
| comment2 | 备注 2 |
| comment3 | 备注 3 |

`job_seq`：任务关系表

| 字段 | 说明 |
| --- | --- |
| job_nm | 当前任务 |
| pre_job | 前置任务 |

项目由应用内部管理。导入 Excel 时，数据会写入当前项目。

## 导入规则

- 重复任务自动去重，保留第一次出现的任务配置。
- 重复关系自动去重。
- 任务关系中的当前任务或前置任务必须存在于任务配置表。
- 自依赖、循环依赖、缺少必填字段等严重问题会阻止导入。
- 导入和布局计算在同一事务中执行，失败时会回滚。
- 冗余依赖会作为轻微问题展示，不阻止导入。

## 运行

环境要求：

- Python 3.10+
- Node.js 18+

安装依赖：

```bash
pip install -r requirements.txt
```

启动桌面应用：

```bat
start.bat
```

调试时可以直接从命令行启动：

```bash
python main.py
```

只启动本地 Web 服务：

```bash
python main.py --web-only
```

指定端口：

```bash
python main.py --port 8765
```

指定数据库文件：

```bash
python main.py --db C:\path\to\batchflow.db
```

## 数据存储

默认数据库位置：

```text
%LOCALAPPDATA%\BatchFlowViewer\batchflow.db
```

可以通过 `--db` 参数使用其他 SQLite 文件。

## 布局引擎

重新布局使用 ELK Layered 布局引擎。布局引擎通过 `batchflow/layout_engines` 内部接口调用，当前默认引擎写死为 `elk`。

ELK 的运行脚本位于：

```text
batchflow/layout_engines/elk_layout.cjs
```

ELK bundle 位于：

```text
batchflow/vendor/elk.bundled.js
```

旧版内置布局算法已备份在：

```text
batchflow/graph_legacy_layout_backup.py
```

## 模板和导出

Excel 模板文件位于：

```text
templates/job_config_template.xlsx
```

桌面应用中的模板下载、Excel 导出和 SVG 导出会弹出系统“另存为”对话框。

## 打包

使用 PyInstaller 打包：

```bash
pyinstaller --noconfirm --windowed --name BatchFlowViewer --add-data "web;web" --add-data "templates;templates" main.py
```

打包产物会生成在 `dist/` 目录。
