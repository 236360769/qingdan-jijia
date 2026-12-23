# 清单计价

本地计价软件，用来打开广联达 `.GBQ6` 和 `.GBQ7` 工程量清单，编制和修改分部分项、措施项目、其他项目、人材机与费用汇总，套用清单库和定额库组价，导出 Excel，并按原格式保存。

解析沿用 `gbq7-to-excel` 技能中的 GSPModel 只读解析口径，并支持内部模型第 19、20、21 版。本仓库另外实现了写回：保存后会再用同一解析器打开，核对清单编码和工程量。官方 GCCP 能否打开写出的文件，需要用真实工程在广联达里验证。

## 下载安装

桌面版可在 macOS 和 Windows 10 / 11 上直接使用，不需要另外安装 Node.js 或 Python。安装包在 [GitHub Releases](https://github.com/236360769/qingdan-jijia/releases/tag/desktop-latest)：

- Windows 10 / 11 64 位：`qingdan-jijia-windows-x64.exe`
- Apple 芯片 Mac：`qingdan-jijia-macOS-arm64.zip`
- Intel 芯片 Mac：`qingdan-jijia-macOS-x64.zip`

Windows 下载安装程序后按提示安装，或解压 zip 后运行其中的程序。Mac 解压后打开“清单计价”。Mac 版未做 Apple 公证，首次打开如提示无法验证开发者，请右键应用并选择“打开”。

工程数据保存在本机用户目录中。关闭软件后再打开，可以继续刚才的工程。

从 0.2.0 起，桌面版启动后会检查 GitHub 上的最新安装包。发现更新时，窗口顶部会提示下载；也可以在“文件”里点“检查更新”。请先安装这一版，之后的更新才会自动提醒。

## 使用

1. 新建工程，打开 `.GBQ6` / `.GBQ7`，或导入招标清单 Excel。内部模型第 19、20、21 版可以打开；更早的第 11 版会提示暂不支持。
2. 在分部分项中双击清单库插入清单，选中清单后双击定额库套用。底部可以删除已套定额、按人工/材料/机械系数换算含量，或把定额里的一项人材机替换成库中的另一项。也可用“复用到相同编码”，或从另一份已组价工程复用。
3. 在项目人材机中改市场价或按系数统一调价；在费用汇总中改管理费率、利润率和增值税率。
4. 用编制检查查看未组价、工程量为零、单价为零和编码重复的清单，点一行即可定位。撤销、重做可用按钮或 Ctrl+Z、Ctrl+Y。在 Mac 上也可以用 Command+Z、Command+Y。
5. 导出报表式或数据 Excel，或按原格式保存 `.GBQ6` / `.GBQ7`。保存后再打开，已套定额、换算后的含量和人材机类别会一起回来。定额单价按人工、材料、机械分项取整后再合计，和清单综合单价一致。措施项目标题行显示其下各措施项的金额合计。

## 从源码运行

需要 Node.js 20+、Python 3.9+，以及 `openpyxl`。

macOS：

```bash
python3 -m pip install openpyxl==3.1.5
npm install
npm run dev -- --hostname 127.0.0.1 --port 43127
```

Windows：

```bat
py -3 -m pip install openpyxl==3.1.5
npm install
npm run dev -- --hostname 127.0.0.1 --port 43127
```

浏览器打开本地开发地址后即可使用。

## 清单定额库

内置一套标明“演示库”的小型清单、定额和人材机，只用于把组价流程跑通，不是任何地区的正式定额。

正式库用 Excel 导入，工作表和表头必须是：

- `清单库`：编码、名称、单位、项目特征、章节
- `定额库`：编码、名称、单位、章节
- `定额人材机含量`：定额编码、人材机编码、含量
- `人材机库`：编码、名称、规格、单位、单价、类别

界面上的“库模板”会给出一份按演示库填写的样表。缺列或编码重复时，导入会被拒绝并指出行号。

## 自己打包桌面版

在对应系统上执行。Windows 把 `python3` 换成 `py -3`。

```bash
python3 -m pip install openpyxl==3.1.5 pyinstaller==6.11.1
npm install
python3 scripts/write_icon.py
python3 scripts/build_engine.py
npm run build
node scripts/prepare-desktop.mjs
npx electron-builder --mac zip
npx electron-builder --win nsis zip
```

Mac 安装包只能在 Mac 上生成，Windows 安装包只能在 Windows 上生成。推送到 `main` 后，GitHub Actions 会分别构建并更新桌面版 Release，同时发布 `latest.json` 供已安装的软件检查更新。

## 引擎自检

```bash
PYTHONPATH=engine python3 -m unittest engine.test_engine -v
```

## 范围

本软件编制的是清单工程量，不从图纸做三维算量。新建工程由本软件自己的 GSP 第 21 版写回格式生成。打开的 `.GBQ6` 若内部是第 19 或 20 版，保存时保持该版本。
