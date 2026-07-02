# 批处理任务流程图

本地桌面应用，用于导入批处理任务依赖数据，按项目展示有向任务流程图。

## 数据格式

Web 数据管理页只支持 Excel：

- `job_metadata` Sheet：`project, job_nm, job_type, comment1, comment2, comment3`
- `job_seq` Sheet：`project, job_nm, pre_job`

模板文件位于 `templates/job_config_template.xlsx`，也可以在数据管理页点击下载。

同名项目导入时会覆盖该项目的任务配置和任务关系；已保存的同名任务布局会尽量保留。

## 运行

```bash
pip install -r requirements.txt
start.bat
```

不需要控制台窗口时：

```bat
start_windowed.bat
```

关闭桌面窗口会自动停止本地 server 并退出程序。

在桌面窗口中点击模板下载或导出按钮时，会弹出系统“另存为”对话框。使用浏览器访问本地预览页时，下载位置由浏览器设置决定。

需要调试日志时，可以在命令行中运行：

```bash
python main.py
```

开发时也可以只启动本地网页服务：

```bash
python main.py --web-only
```

命令行仍可导入测试 CSV：

```bash
python main.py --import-file C:\Users\Lenovo\Desktop\batch.csv --project test
```

## 打包

```bash
pyinstaller --noconfirm --windowed --name BatchFlowViewer --add-data "web;web" --add-data "templates;templates" main.py
```
