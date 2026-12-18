# 绝区零拍卖计算器 · 阶梯版 9.7.6

在 Windows 或 macOS 上读取《绝区零》简体中文拍卖窗口，根据已经揭示的轮廓、品质、品类和文字线索，估算整盘藏品的价值分布。面板显示不同价格的达标概率、分红数的条件估值、线索推荐与回本报价。程序只读游戏窗口，出价和购买线索由玩家操作。

## [下载最新版](https://github.com/Aurora-1412/zzz-auction-solver/releases/latest)

| Windows 64 位 | Mac · Apple 芯片 | Mac · Intel |
| --- | --- | --- |
| [下载 EXE](https://github.com/Aurora-1412/zzz-auction-solver/releases/latest/download/AuctionLadder-Windows-x64.exe) | [下载 DMG（M 系列）](https://github.com/Aurora-1412/zzz-auction-solver/releases/latest/download/AuctionLadder-macOS-arm64.dmg) | [下载 DMG（Intel）](https://github.com/Aurora-1412/zzz-auction-solver/releases/latest/download/AuctionLadder-macOS-x86_64.dmg) |

安装包已包含 OCR 模型、场次权重、图鉴和模板，无需安装 Python。Windows 双击运行。Mac 需要 macOS 14 或更新版本，打开 DMG 后将应用拖入 Applications。首次运行请按下文说明授权录屏。程序未使用开发者证书签名，Mac 版未经 Apple 公证，系统可能阻止打开，可改用下方源码运行方式。

想自行打包？下载 [Release](https://github.com/Aurora-1412/zzz-auction-solver/releases/latest) 中的 **Source code (zip)**。解压后按[快速开始](#快速开始)安装依赖，再按[测试与打包](#测试与打包)生成 EXE 或 DMG。

## 运行资源

使用打包版时，建议为计算器单独预留 **1.5 GB 可用磁盘空间和 1 GB 可用内存**。推演在本机 CPU 上完成，无需独立显卡或云端服务。以下是 Windows x64 9.7.4 的一次本机实测，不含游戏本身。macOS 版尚未实测，源码运行还需为 Python 和依赖预留空间。

| 资源 | 实测占用与预留依据 |
| --- | --- |
| 磁盘 | EXE 约 100 MB，运行时还会在系统临时目录解压约 227 MB，正常退出后自动清理。[本地存档](#本地数据和隐私)最多另占 800 MB。 |
| 内存 | 观测时两个进程合计占用约 220～245 MB 物理内存，主进程本次运行的峰值约 400 MB。实际占用会随窗口分辨率和推演任务变化。 |

## 目录结构

| 位置 | 内容 |
| --- | --- |
| [auction_calculator.py](auction_calculator.py) | Windows 和 macOS 共用的启动与自检入口 |
| [auction/](auction/) | 主程序、对局状态和统一的资源路径 |
| [recognition](auction/recognition/) · [clues](auction/clues/) | 盘面与文字识别、线索规则与推荐 |
| [solver](auction/solver/) | 空间约束、条件抽样、价格分布与估值 |
| [history](auction/history/) · [ui](auction/ui/) | 本地记录、回放、阶梯面板和表格 |
| [platforms](auction/platforms/) | Windows 和 macOS 各自的窗口捕获与桌面适配 |
| [assets](assets/) | `models/` 放 OCR 模型和场次权重，`vision/` 放识别模板，`data/` 放图鉴 |
| [tests](tests/) · [packaging](packaging/) · [notices](notices/) | 回归测试、打包配置和第三方声明 |

## 快速开始

### Windows x64

在 Windows x64 上安装带 Tk 的 64 位 Python，在仓库根目录打开 PowerShell。以下命令使用本版测试过的 Python 3.14。

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe auction_calculator.py
```

### macOS 14 或更新版本

建议使用 [Python 官网](https://www.python.org/downloads/macos/) 的 Python 3.13 安装包，包含 Tk。Apple 芯片和 Intel Mac 都应使用本机架构的 Python。在仓库根目录打开终端，运行以下命令。

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python auction_calculator.py --self-test
python auction_calculator.py
```

1. 点击「选窗口 → 授权录屏…」，根据[苹果的权限说明](https://support.apple.com/guide/mac-help/control-access-to-screen-and-system-audio-recording-mchld6aa7d23/mac)允许对应的终端或 AuctionLadder 录制屏幕，然后完全退出并重开获授权的程序。源码运行与打包应用可能需要分别授权。
2. 默认按游戏标题匹配。投屏或串流时，点「选窗口」选择显示游戏的窗口，尽量让简体中文游戏画面以 16:9 填满窗口，隐藏工具栏。手选窗口关闭后会等待该窗口，重新连接请再次选择。请勿选择含有个人内容的窗口。
3. macOS 使用 ScreenCaptureKit 读取单个窗口，无需授予辅助功能权限。保留置顶和整窗透明度，自动贴边与独立背景透明度仅在 Windows 提供。无法读取受保护或被系统屏蔽的画面。

### 局内使用

1. 打开游戏的拍卖界面，保持游戏窗口可见。确认面板识别的场次。窗口最小化时暂停读取。
2. 查看「已用」和「条件」。缺少文字线索时，在游戏的「已有线索 → 记录」里缓慢滚动。可手动更正或锁定值，换局会清空锁定。
3. 用「阶梯」查总价门槛或试算报价。只想比较不同红数时，用详情窗口的下拉框。确定要把某个红数当作条件时，再用主面板的红数按钮。
4. 按 F8 查看上局结算。可用「GT」核对识别结果、逐件样本与真实结算。GT 指实际揭晓的结果。

### 画面亮度与识别

建议先使用**游戏默认亮度**。计算器根据捕获画面的像素亮度和颜色识别暗格与品质。调节显示器背光通常不影响识别。游戏内亮度、HDR 或滤镜如果改变了捕获画面的明暗或颜色，可能导致漏识别或品质误判。

如果「条件」里的读数与盘面不符，先收起遮挡格子的游戏内弹窗和表情。若仍有误，可恢复游戏默认亮度、暂时关闭滤镜，再对比识别结果。

### 如何读懂一行数字

假设某一行显示 **总价 ≥ 300 万 · 达标率 50% · 1 红 46%**。

- 达标率 50% 表示符合目前线索的样本中，按权重计算，约一半的总价至少为 300 万。
- 1 红 46% 表示只看上述达标样本，恰好有一件红色藏品的占比为 46%。主面板仅显示该档最常见的红数。
- 要回答“假设恰好一红，总价至少 300 万的概率是多少”，点击「阶梯」选择「1 红」，看下方的条件阶梯。上方曲线和自填报价仍使用当前综合分布。

详情下拉框复用本轮已算好的分组。主面板手动锁定红数会重新求解，回本报价也跟着更新。点「自动」解除锁定。有限抽样会使两种方式的结果略有差异。**9.6 修正了新贵场锁定 2 红时切换到通用物品权重的问题。** 没看到红色线索时，不会仅凭这一点认定全盘零红。

## 估值算法

设已知线索为 $E$，整盘总价为 $V$，红色藏品件数为 $R$。每个候选解包含一套位置、每个位置的物品身份、总价和权重。计算目标是 $P(V \ge t \mid E)$。不同的总价是离散的，因此曲线会出现台阶。

### 1. 从画面建立约束

[vision.py](auction/recognition/vision.py) 使用模板、颜色、边缘和 ONNX 文字识别读取盘面与线索。[app.py](auction/app.py) 负责跨帧确认、跨回合记忆和手动条件。实线要求匹配位置及宽高，虚线只要求物品覆盖标记格。尚未揭示的暗格可以被藏品占用。

约束涵盖品质、品类、件数、占格、总价、单件或每格均价、最高品质及最大物品等。求解前缩小图鉴候选集合，检查件数和面积边界。已知总价的组只计价一次，仍要满足空间和其他交叉约束。发生冲突时核对线索，证据仍然矛盾就暂停估价。游戏显示的参考上限不作为截断总价分布的硬条件。

### 2. 枚举或抽样补全盘面

[space.py](auction/solver/space.py) 和 [endgame.py](auction/solver/endgame.py) 用位掩码表示每行 12 格的占用情况。当前假设占用区域从左上角起按行连续，最后一行可在右侧留空，下面可以有整行空位。若共有 $N$ 个占用格，掩码就是 `(1 << N) - 1`。这是可检验的建模假设，若实际盘面中间允许空洞，可能漏掉真解。

- 剩余空间小时，先枚举虚线标记可覆盖的矩形，再从首个空位递归放置不重叠的候选矩形。用剩余面积、最少件数等条件剪枝。
- 当物品组合足够少时，直接枚举身份。适合卷积的约束会把线索贡献、价格与红数等价的状态合并并累加权重。
- 规模较大时，[trials.py](auction/solver/trials.py) 先抽布局，再在相同尺寸的候选中抽物品。复用符合新条件的旧样本可以提前预览，随后按新条件重新推演。最终检查覆盖整盘，包括未揭示物品。

**总件数已知时**，如果布局还未穷举、确定轮廓后剩余超过 22 格，9.7.6 使用混合重要性采样。每次补全布局等概率选一个参数 $b$（0、±0.16、±0.4），在每个空位把能放入的形状权重乘以 $\exp(b\times占格数)$ 再归一化。这样既能尝试更多小件密集的布局，也能覆盖大件较多的布局。每步检查剩余面积和件数，无法恰好放完就丢弃这次尝试。

对一条成功的放置路径 $L$，设原始路径概率为 $p(L)$，各参数下的路径概率为 $q_b(L)$。该路径的权重校正系数为 $p(L)/(\sum_b q_b(L)/5)$，另计已揭示品质等约束的影响。相同的局部空位形状复用可放尺寸和累计权重。总件数只约束摆放和抽样，无法唯一确定总价。

### 3. 处理精确均价

[means.py](auction/solver/means.py) 利用图鉴价格以 50 为步长、显示均价保留两位小数的特点，先找分母 $n$ 与小计 $T$。对于显示均价 $a$，候选须满足 $T$ 为 50 的倍数且 $|T-na| \le 0.005n$。单件均价的分母是件数，每格均价的分母是占格数。若线索只针对某种占格大小，布局一旦确定，就能先按该尺寸的件数淘汰不可能的布局。其余布局再匹配价格，最后同时核验全部线索。

例如显示均价 83,558.33，6 件对应小计 501,350，12 件对应 1,002,700。算术上可行的解仍须与每个位置的候选价格、尺寸及其余线索一致。

当精确均价都按物品占格大小分组时，常规布局抽样可以使用 [size_totals.py](auction/solver/size_totals.py)。每个布局按尺寸拆组，动态规划累计每种「小计、红数」组合的权重，再合并各组。抽样为 0、1、2、3 件及以上各可行分支保留机会，按分支实际权重校正，回溯后仍记录每个样本的真实红数。最高品质对应的占格、其他线索和盘面限制仍须同时满足。只在固定布局和已纳入表中的约束下精确求和，整盘概率仍是抽样估计。表缓存上限为 96 MiB，规模过大时回到通用抽样。

已揭示某品质的全部件数或占格时，隐藏区域排除该品质。此时每次补入物品都要计入过滤前后可放入候选的权重差异。采样会尝试不同的大小组合，再按实际抽取概率校正，避免把大量小件都来自剩余品质当作必然事件。此项调整保留原有场次和图鉴权重。

对于两个互不重叠的均价范围，布局不超过 16 种且满足适用条件时，[paired_means.py](auction/solver/paired_means.py) 对每组建立「分母、小计」动态规划表。先正向求可达状态，再从合法目标反向剪枝，按可行后缀的概率质量抽取身份。两组争用同一位置时剔除，合并时校正提议权重，再核验全部条件。超出预算或有效样本不足时回到通用配对、分组求解等路径。只找到少数可行摆法时不据此发布概率。

### 4. 权重、校准与有效样本量

场次基础权重来自上游模型文件的 `item_weight`。新贵场和富豪场分别选用对应权重，富豪场另有低金数分支。权重是估值模型的输入，不能直接解释为游戏公布的掉落率。

- [archive.py](auction/history/archive.py) 只用同场次、经用户确认的品质件数校准。品质 $g$ 的基础占比为 $p_g$，已确认件数为 $c_g$，更新占比为 $(1000p_g+c_g)/(1000+\sum_j c_j)$，再按比例调整组内物品权重。
- [size_prior.py](auction/solver/size_prior.py) 利用已核对的尺寸统计和当前可放位置修正大小物品的相对权重。该修正属于经验模型。本版不对每批物品权重额外施加随机扰动，也不对有红方案统一加成。
- [live.py](auction/solver/live.py) 将可行样本的权重归一化。对非均匀分配的布局抽样和条件配对作相应权重修正。[marginal.py](auction/solver/marginal.py) 可直接加权求出线索无法区分的候选类的条件均值，阶梯仍来自总价分布。

样本有效量 $ESS=(\sum_i w_i)^2/\sum_i w_i^2$。按物品位置和尺寸合并后再计算一次，就是布局 ESS。反复在同一布局抽身份能改善该布局的估计，但不会增加不同布局数量。

界面只显示当前总价样本的 ESS。它衡量权重是否集中，无法判断模型是否准确，也不能保证已覆盖全部布局。完整穷举或卷积时，它描述结果权重的集中程度。只要有满足线索的加权结果，就显示概率阶梯。仅找到可行摆法、尚无概率依据时，仍不推断概率。

有完整物品样本时，面板分别列出金色和红色藏品的已见件数、模拟平均件数和模拟平均总价。后两项按阶梯样本权重统计，包含已见藏品。若大部分估值来自尚未确认的金色或红色藏品，应留意高估风险。结算时显示拍前估值与实价之差的绝对值占实价的百分比，可超过 100%。

每次新条件入队后，常规模拟最多运行 10 秒或采集 49,152 个样本。先显示首批结果，随后更新。相同条件不会重置计时，识别和界面刷新另计。两种枚举摆法需要常规物品抽样时，每批给两种摆法各四次提案，再按原有权重修正。

### 5. 价格阶梯与报价

[ladder.py](auction/ui/ladder.py) 合并相同总价并从高到低累加概率。设样本 $i$ 的总价、红数和权重分别为 $v_i,r_i,w_i$，用 $I$ 表示条件成立时取 1、否则取 0。

| 问题 | 计算方法 |
| --- | --- |
| 达到价格 $t$ 的概率 | $\sum_i w_i I(v_i\ge t) / \sum_i w_i$ |
| 达标后有 $k$ 红的概率 | $\sum_i w_i I(v_i\ge t, r_i=k) / \sum_i w_i I(v_i\ge t)$ |
| 已知 $k$ 红时达标的概率 | $\sum_i w_i I(v_i\ge t, r_i=k) / \sum_i w_i I(r_i=k)$ |

常用档位为 95%、85%、70%、50%、30%、15%、5%。并列价格一起计算，因此实际达标率可能略高，重复台阶会合并。样本中没有某种红数，不能单凭这一点判定它绝不出现。

回本条件为 `总价 ≥ 报价 + 场费 + 本局其他已知投入`。程序在允许的报价档位中找满足目标回本概率的最高报价，并考虑已知余额。这里假设已经拍下，不预测对手出价、落拍补偿或未来购买线索的开销。

### 6. 线索推荐

[recommendations.py](auction/clues/recommendations.py) 复用当前候选盘面，计算总价中间 90% 区间宽度 $W=Q_{95}-Q_5$。对一张线索卡，模拟可能的答案 $a$，按答案分组重算宽度 $W_a$，预计缩幅为 $W-\sum_a P(a)W_a$。

相同布局放在同一折中做四折交叉验证，防止从同一布局重复抽出的样本同时进入训练和验证。验证会惩罚漏掉真实值的过窄区间。对可靠的候选按预计缩幅排序，缩幅相同优先便宜的卡。随机揭示多件和大量可能答案使用近似计算。缩幅单位是游戏币，表示减少的不确定性，不等于预期利润。

## 本地数据和隐私

- macOS 数据目录为 `~/Library/Application Support/AuctionLadder/`，Windows 数据目录为 `%LOCALAPPDATA%\拍卖计算器阶梯版`。游戏画面识别、样本计算和校准在本机完成。
- 默认只保留上局复盘、揭晓前画面和结算图。成功保存下一局后轮换。升级保留已有的文字、模拟明细和手动校准记录。截图可能含游戏昵称、UID 等，请勿将本地数据目录提交到 Git。
- GT 页可主动开启「保存详细记录」，跨局保留线索日志与模拟明细，线索截图仍只留上局。关闭后停止新增多局记录。校准需要手动确认，程序不会在后台训练模型。
- 对局存档上限为 800 MB，同时按启动时检测到的安装大小预留空间，尽量把安装与存档控制在 980 MB 内。Windows 会统计默认安装目录下的旧版本。开发环境、下载包和运行临时文件另计。距存档上限不足 100 MB 时优先停写模拟明细，不足 55 MB 时停写线索日志，给结算留出空间。磁盘额度不改变内存中的估值。
- 识别误差、未知的真实生成机制、有限采样和小样本校准都会影响结果。先核对「条件」里的读数，再使用概率辅助决策。

## 测试与打包

先按[快速开始](#快速开始)创建虚拟环境并安装依赖。打包前请退出计算器。在仓库根目录逐行运行对应系统的命令。如果命令报错，请先解决错误再继续。

### 在 Windows 上打包 EXE

在 PowerShell 中运行以下命令。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -p "test*.py"
.\.venv\Scripts\python.exe auction_calculator.py --self-test
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm packaging/Ladder.spec
```

双击 `dist/AuctionLadder.exe` 运行。

### 在 Mac 上打包 DMG

在终端中运行以下命令。

```bash
.venv/bin/python -m unittest discover -s tests -t . -p "test*.py"
.venv/bin/python auction_calculator.py --self-test
.venv/bin/python -m PyInstaller --noconfirm packaging/Ladder.spec
.venv/bin/python packaging/macos_dmg.py
```

Apple 芯片版输出 `dist/AuctionLadder-macOS-arm64.dmg`。Intel 版输出 `dist/AuctionLadder-macOS-x86_64.dmg`。打开本机生成的 DMG，将 AuctionLadder 拖入 Applications。

### 自检与发布

- 自检加载 OCR、权重和界面，在 Mac 上还检查系统接口和合成图像的颜色转换。自检不采集实际窗口。
- [Ladder.spec](packaging/Ladder.spec) 在 Windows 上生成 `dist/AuctionLadder.exe`，在 Mac 上生成 `dist/AuctionLadder.app`。另有 [Windows.spec](packaging/Windows.spec) 用于打包传统双版本。
- Mac 上打包完应用后运行 `python packaging/macos_dmg.py`，生成本机架构的 DMG，脚本会校验映像并挂载自检。
- [GitHub Actions](https://github.com/Aurora-1412/zzz-auction-solver/actions/workflows/desktop.yml) 分别构建 Windows x64、Apple 芯片和 Intel Mac 版本。推送形如 `v9.7.0` 的版本标签后，三个平台均通过测试才发布 Release，同时生成 `SHA256SUMS.txt`。

## 鸣谢与来源

感谢 **[Nerou2/auction-price-solver](https://github.com/Nerou2/auction-price-solver)** 提供简体中文游戏画面识别、物品图鉴、场次权重、窗口捕获、基础求解器和桌面界面。本项目基于 [v2026.12.05 对应提交 06f729c](https://github.com/Nerou2/auction-price-solver/tree/06f729ce0f24a28b5867949737fe49e2df873a78) 修改。阶梯版在此基础上加入条件概率阶梯、均价约束求解、布局与样本 ESS、动态线索推荐和本地校准等功能。

| 文件 | 作用与上游原件 |
| --- | --- |
| [reader.onnx](assets/models/reader.onnx) | [上游 OCR 模型](https://github.com/Nerou2/auction-price-solver/blob/06f729ce0f24a28b5867949737fe49e2df873a78/reader.onnx)，由 ONNX Runtime 的 CPU 执行器识别文字 |
| [calculator-50000.npz](assets/models/calculator-50000.npz) | [上游新贵场权重](https://github.com/Nerou2/auction-price-solver/blob/06f729ce0f24a28b5867949737fe49e2df873a78/calculator-50000.npz)，含该场次的物品相对权重 |
| [calculator-100000.npz](assets/models/calculator-100000.npz) | [上游富豪场权重](https://github.com/Nerou2/auction-price-solver/blob/06f729ce0f24a28b5867949737fe49e2df873a78/calculator-100000.npz) |
| [calculator-100000-low-gold.npz](assets/models/calculator-100000-low-gold.npz) | [上游富豪场低金数权重](https://github.com/Nerou2/auction-price-solver/blob/06f729ce0f24a28b5867949737fe49e2df873a78/calculator-100000-low-gold.npz) |
| [calculator-model.npz](assets/models/calculator-model.npz) | [上游通用模型与物品权重](https://github.com/Nerou2/auction-price-solver/blob/06f729ce0f24a28b5867949737fe49e2df873a78/calculator-model.npz) |

其他识别模板、线索排序数据及图鉴沿用同一上游版本。参见 [上游使用说明](https://github.com/Nerou2/auction-price-solver/blob/06f729ce0f24a28b5867949737fe49e2df873a78/README.md)、[图鉴来源](notices/藏品图鉴来源.txt)、[PaddleOCR](notices/PaddleOCR.txt) 和 [RapidOCR](notices/RapidOCR.txt) 的声明。上游版本未附项目级许可证，本项目未另行授予其代码、模型或游戏素材的再分发许可。
