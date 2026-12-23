# 轻页 PDF（DocLite PDF）

> **100% 本地离线、零会员、不上传云端** 的 Windows 桌面 PDF 合并 / 拆分 / 智能压缩工具。  
> 专为高校网申、学习通/教务材料提交与敏感文档日常处理打造。

**快速入口**：[前往 Releases 下载绿色免安装包](https://github.com/bb88ToT/QyePDF/releases/latest) · [查看本地运行说明](docs/运行说明.txt) · [合规自检表](docs/合规自检表.md)

![轻页 PDF 主界面](assets/screenshot_main.png)

---

## 一、是什么

**轻页 PDF（DocLite PDF）** 是一款专注核心刚需、开箱即用的离线 Windows 桌面 PDF 工具软件，提供 4 项核心能力：

1. **合并 PDF**：将多份 PDF 按顺序拼合为一份完整文档，支持逐文件指定页码范围（如 `1-3`）、自由上下调序，实时统计合计页数与原体积。
2. **拆分 PDF**：支持**按页码范围提取**（兼容中英文标点与 `末页`）、**按每 N 页均分**、**逐页拆分为单页**三种模式，选中即渲染首页缩略图预览。
3. **离线智能压缩 PDF**：除轻度/均衡/强力三档外，内置 **「智能目标体积」模式**（一键预设 `≤ 1 MB` / `≤ 2 MB 网申` / `≤ 5 MB` / `≤ 10 MB`），自动由清晰到紧凑逐档试探，在满足平台体积上限的同时尽量保留最高清晰度。
4. **本地数据与历史留存**：自动将处理历史（时间、类型、压缩前后体积、输出路径）与工作区配置保存在本地 JSON 中，关闭软件重新打开依然完整保留。

**与现有工具的差异化**：相比 WPS（合并与压缩需开通会员）和在线 PDF 网站（需上传成绩单、证书、合同等敏感文件到云端且限次数），轻页 PDF **全程离线免费，无账号登录门槛，并专为“网申/教务系统限文件大小”场景设计了目标体积一键压缩与历史追溯**。

![轻页 PDF 离线压缩结果演示](assets/screenshot_compress.png)

---

## 二、给谁用

* **高校毕业生 / 实习求职者**：网申投递常要求把简历、成绩单、获奖证书合并为 1 份 PDF，且文件大小严格限制在 `≤ 2 MB` 或 `≤ 5 MB`。
* **在校大学生**：在学习通、教务系统提交课程结课报告与扫描证明，需要从整本扫描件中提取指定页或对大体积扫描件瘦身。
* **日常办公人员**：需要频繁处理合同、发票、身份证扫描件等隐私材料，希望纯本地离线完成处理。

---

## 三、怎么用

### 方式 A：下载绿色打包版直接运行（推荐，零环境配置）

1. 在本仓库右侧 **[Releases 页面](https://github.com/bb88ToT/QyePDF/releases/latest)** 下载 **`DocLitePDF-v1.0.0-win64.zip`** 并**完整解压**到本地文件夹（不要在压缩软件内直接双击运行）。
2. 双击目录中的 **`轻页PDF.exe`** 启动软件。
3. **10 秒快速体验（内置演示样例）**：
   * 点击左侧边栏的 **「一键载入演示样例」**（压缩包自带 `samples/` 下的简历、扫描证书、课程报告 3 份演示 PDF）；
   * 在 **合并 PDF** 页点击 **「开始合并 PDF」**，将 3 份材料拼成 1 份；
   * 切换到 **拆分 PDF** 页输入 `1-2`，点击 **「开始拆分 PDF」** 提取指定页；
   * 切换到 **压缩 PDF** 页选择 `2 MB 网申` 或输入目标体积，点击 **「开始离线压缩」**，右侧实时展示压缩前后体积与节省比例；
   * 切换到 **处理历史** 页查看本地留存记录，关闭重开软件后记录与配置依然存在。

### 方式 B：从源码运行（开发者）

```bash
pip install -r requirements.txt
python main.py
```

运行自动化单元测试：

```bash
python -m unittest tests/test_core.py -v
```

本地重新生成 Windows 绿色可执行程序与 Release 压缩包：

```powershell
powershell -ExecutionPolicy Bypass -File build_release.ps1
```

---

## 四、去哪下载

* **最新版本下载入口**：点击前往 **[Releases 下载页面](https://github.com/bb88ToT/QyePDF/releases/latest)**，或直接下载 Windows 64 位绿色免安装包：[`DocLitePDF-v1.0.0-win64.zip`](https://github.com/bb88ToT/QyePDF/releases/download/v1.0.0/DocLitePDF-v1.0.0-win64.zip)。
* **压缩包内容清单**（解压即用，无需回仓库找缺失文件）：
  * `轻页PDF.exe` — Windows 64 位独立可执行程序
  * `运行说明.txt` — 中文启动与操作说明
  * `samples/` — 3 份演示用 PDF 样例（简历、高分辨率扫描证书、课程报告）

---

## 五、已知限制

1. **暂不支持带打开密码的加密 PDF**：读取加密文件时会弹出友好提示，不会崩溃。
2. **当前 Release 仅面向 Windows 10 / 11（64 位）**：源码本身跨平台（Python + CustomTkinter + PyMuPDF），Linux / macOS 用户可通过方式 B 从源码运行。
3. **极小纯文字 PDF 压缩空间有限**：若原文件已是几十 KB 的纯矢量文字文档，软件会自动保留原样防止“越压越大”，并在结果栏中明确告知。
4. **目标体积模式为尽力逼近**：当多页高像素扫描件设定的目标体积低于物理极限时，软件会输出可达到的最小可用清晰度版本，并如实提示是否达标。

---

## 项目目录结构

```text
DocLitePDF/
├── main.py                  # 桌面程序入口
├── requirements.txt         # Python 依赖清单
├── build_release.ps1        # 一键打包 EXE 与 Release ZIP 脚本
├── README.md                # 仓库首页门面文档
├── LICENSE                  # MIT 开源协议
├── src/
│   ├── core/
│   │   ├── pdf_ops.py       # PDF 合并 / 拆分 / 离线智能压缩 / 缩略图引擎
│   │   └── storage.py       # 本地 JSON 工作区配置与处理历史留存模块
│   └── ui/
│       ├── app.py           # 现代化桌面 GUI 主界面
│       └── theme.py         # 亮色/深色主题配色与字体规范
├── samples/                 # 3 份内置演示用 PDF 样例
├── scripts/
│   └── generate_samples.py  # 演示样例生成脚本
├── tests/
│   └── test_core.py         # 核心引擎与重启留存自动化单元测试
├── docs/
│   ├── 运行说明.txt          # 随 Release 分发的中文运行说明
│   └── 合规自检表.md         # 期末考核提交前自检清单
└── assets/                  # 界面实拍截图
```
