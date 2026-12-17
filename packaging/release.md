## 盘面识别与估值复核

改善较亮盘面和虚线战术装备的识别。核实某品类已全部揭示后，模拟时排除同类隐藏藏品，并按满足线索的概率修正布局权重。面板对照金色、红色藏品的已见件数和模型估计，结算显示绝对相对误差。

## 概率阶梯

有加权结果就显示概率阶梯。界面只显示当前 ESS，不再用 ESS 决定是否显示结果。

## 上局复盘与均价采样

默认仅保存上一局复盘和截图。需要多局线索日志与模拟明细时，在 GT 页开启「保存详细记录」。提高存档预算，已有校准和历史明细继续保留。遇到指定格数的均价时，先筛选可行件数，再抽样验证其他线索。每组新条件的模拟预算为 10 秒，首批结果可提前显示。

## macOS 界面修复

修复深色面板上的白底按钮和文字对比度问题。统一场次菜单、选窗口菜单、结算导航、表格标签和透明度滑块的配色。Apple 芯片版和 Intel 版均包含修复。


## 下载与安装

| 系统 | 请选择下方的文件 | 安装方式 |
| --- | --- | --- |
| Windows 64 位 | `AuctionLadder-Windows-x64.exe` | 保存到本机，双击运行 |
| Mac，Apple 芯片（M 系列） | `AuctionLadder-macOS-arm64.dmg` | 打开磁盘映像，把 AuctionLadder 拖到 Applications |
| Mac，Intel 处理器 | `AuctionLadder-macOS-x86_64.dmg` | 同上 |

三个包均内置识别模型和估值数据，无需另装 Python。请从 Assets 选择上表文件。Source code 为源码压缩包，SHA256SUMS.txt 供校验下载文件使用。

Mac 需要 macOS 14 或更高版本。首次使用请在「选窗口」中授权录屏，必要时退出重开，再选择游戏、投屏或串流窗口。估值与识别在本地完成。

程序未使用开发者证书签名，Mac 版本未经 Apple 公证，系统可能提示或阻止打开。遇到阻止时可按 [README](https://github.com/Aurora-1412/zzz-auction-solver#快速开始) 从源码运行。自动测试未覆盖真实对局的录屏权限与画面识别。

感谢 [Nerou2/auction-price-solver](https://github.com/Nerou2/auction-price-solver) 提供基础代码、OCR 模型与场次权重。详见 [鸣谢与来源](https://github.com/Aurora-1412/zzz-auction-solver#鸣谢与来源)。
