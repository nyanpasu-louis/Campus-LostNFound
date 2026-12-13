# PySide6 Visual Design Language
# PySide6 视觉设计语言与界面开发规范

## 1. Design Philosophy / 设计哲学

本项目采用 **Paperlike Academic Minimalism（纸本学术极简主义）** 作为统一的视觉设计语言。


融合学术极简主义（Academic Minimalism）、编辑设计（Editorial Design）、科学制图美学（Scientific Visualization Aesthetics）与现代功能主义（Functionalism）。

应用程序应当呈现出数字手稿、学术出版物、科学图册、研究工作台与精密仪器的视觉气质，而非通用商业软件、传统企业管理系统或游戏启动器。

核心设计原则：

- 理性而不冰冷，文艺而不繁复。
- 形式服从内容，界面服务于认知。
- 背景纸张化，文字墨水化，强调色主题化。
- 以字体、线条、比例、网格和留白建立视觉秩序。
- 将功能内容本身作为视觉主体。
- 保持克制、精密、平静且具有人文气息的视觉表达。
- 不以装饰性设计掩盖信息架构或交互逻辑上的缺陷。
- 不使用过多副标题或解释文字，让布局承担更多解释功能。

## 2. Technical Foundation / 技术基础

- 使用 PySide6 作为 GUI 框架。
- 默认采用 Qt Widgets，而非通过 QWebEngineView 嵌入网页模拟桌面应用。
- 优先使用 Qt 原生布局、事件系统、信号与槽机制。
- 可使用 Fusion Style 作为跨平台控件样式基础，但必须通过 QPalette、QSS 或必要的自定义绘制建立统一视觉语言。
- 不得直接将未经设计的 Qt 默认界面作为最终交付结果。
- 保留桌面应用原生的键盘操作、窗口管理、焦点机制及辅助功能。
- 视觉设计不得破坏已有业务逻辑。

## 3. Color System / 色彩系统

采用低饱和度、低视觉噪声、具有纸本意象的色彩体系。

### 3.1 Default Light Palette / 默认浅色主题

| Design Token | Value | Usage |
|---|---|---|
| background | `#F1F0EB` | 主窗口背景 |
| surface | `#F5F5F5` | 内容区域 |
| surface_alt | `#E9EAE6` | 次级区域 |
| text | `#202321` | 主要文字 |
| text_secondary | `#656B66` | 辅助文字 |
| text_disabled | `#969C97` | 禁用文字 |
| border | `#C5CBC6` | 普通边框 |
| border_strong | `#929C94` | 强调边框 |
| accent | `#354039` | 主题强调色 |
| hover | `#E5E8E3` | 悬停背景 |
| pressed | `#D9DED7` | 按下背景 |
| selection | `#DCE4DB` | 选中背景 |
| error | `#A34D4D` | 错误状态 |
| warning | `#96753D` | 警告状态 |
| success | `#52765C` | 成功状态 |

### 3.2 Default Dark Palette / 默认深色主题

| Design Token | Value |
|---|---|
| background | `#202321` |
| surface | `#272B28` |
| surface_alt | `#303531` |
| text | `#E7E9E4` |
| text_secondary | `#B1B9B0` |
| text_disabled | `#788078` |
| border | `#414A43` |
| border_strong | `#69776B` |
| accent | `#B4C8B5` |
| hover | `#343D35` |
| pressed | `#414C42` |
| selection | `#3B4A3D` |
| error | `#D68D8D` |
| warning | `#C8AA72` |
| success | `#91B99A` |

### 3.3 Color Rules / 色彩约束

- 上述色值为默认参考，而非不可修改的固定配色。
- 允许根据项目主题采用灰绿、灰蓝、米黄、淡粉、胭脂红等低饱和度色系。
- 强调色主要用于选中状态、焦点状态、关键操作及数据表达。
- 避免大面积使用纯黑、纯白及高饱和度背景。
- 禁止无功能意义的渐变、霓虹光效、玻璃拟态和装饰性光晕。
- 深色模式应具有深色纸张或墨水的视觉意象。
- 数据可视化允许使用更丰富的色彩，但必须具有明确的数据语义。
- 不得仅依靠颜色传达错误、警告或选中状态。
- 所有主题色必须集中管理，不得散落于业务代码中。

## 4. Typography / 字体与排版

字体是本设计语言最重要的视觉识别元素之一。

### 4.1 Font Families / 字体体系

| Role | Preferred Font |
|---|---|
| 英文品牌名称与展示标题 | Anthropic Serif |
| 中文标题与正文 | Noto Sans |
| 英文替代字体 | Noto Serif / Georgia |
| 中文替代字体 | Noto Serif CJK SC / 思源宋体 |

仅在字体资源实际存在且具有合法使用权限时加载指定字体。

使用 `QFontDatabase.addApplicationFont()` 加载项目内置字体，并检查加载结果。字体不可用时，应自动回退至合适的系统字体，不得假定用户已安装特定字体。

### 4.2 Typography Scale / 字号层级

以下为参考逻辑像素值，应根据平台字体度量与 DPI 进行调整。

| Role | Size | Weight |
|---|---|---|
| 品牌标题 | 26–32 px | Regular / Medium |
| 页面标题 | 20–24 px | Medium |
| 区域标题 | 16–18 px | Medium |
| 普通正文 | 14–16 px | Regular |
| 控件标签 | 13–14 px | Regular |
| 数值读数 | 13–14 px | Regular |
| 辅助说明 | 12–13 px | Regular |
| 图注与元数据 | 11–12 px | Regular |

### 4.3 Typography Rules / 排版约束

- 通过字号、字重、间距与对齐建立信息层级。
- 避免所有标题均采用粗体。
- 避免无意义的超大标题及营销式标语。
- 数值读数、坐标、参数和代码优先采用等宽字体。
- 数学变量遵循标准数学排版习惯。
- 中英文混排应保持基线、字号及视觉重心协调。
- 不得使用过小字号强行容纳过量信息。
- 不得为了追求视觉风格而牺牲可读性。
- QSS 中使用逻辑像素时，不得再次手动乘以设备像素比。

## 5. Geometry & Spacing / 几何形态与空间系统

### 5.1 Geometry / 几何形态

- 默认圆角为 `0px`。
- 特殊控件允许使用 `1–3px` 的轻微圆角。
- 不使用大圆角卡片、胶囊按钮及悬浮式圆形容器作为主要界面语言。
- 普通边框使用 `1px solid`。
- 区域分隔优先使用 `1px dashed`。
- 虚线作为本设计语言的标志性视觉母题。
- 虚线用于表达区域边界、章节分隔、辅助参考线及科学图纸意象。
- 不得在每个控件周围重复堆叠边框。
- 原则上不使用装饰性阴影。

### 5.2 Spacing / 间距系统

采用统一的 4px 基础间距体系。

```python
SPACING = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
    "xxl": 32,
    "xxxl": 48,
}
```

- 控件内部间距通常为 6–12px。
- 同组控件间距通常为 8–12px。
- 不同功能组间距通常为 16–24px。
- 页面外边距通常为 16–32px。
- 紧凑型科学工作台可适当减少间距。
- 阅读型页面应增加留白。
- 间距必须具有明确的分组语义，不得随意设置。

## 6. Layout Architecture / 布局架构

采用内容驱动的功能主义布局，而非固定的卡片式模板。

优先使用：

- `QVBoxLayout`
- `QHBoxLayout`
- `QGridLayout`
- `QFormLayout`
- `QSplitter`
- `QStackedWidget`
- `QScrollArea`


- 禁止使用大量绝对坐标定位控件。
- 优先通过 Layout、Stretch 和 QSizePolicy 管理尺寸。
- 除非具有明确功能需求，否则不得固定窗口尺寸。
- 窗口缩放时不得出现文字裁切、控件重叠或布局溢出。
- 窄窗口下允许折叠辅助面板或切换布局。
- 使用 QScrollArea 处理必要的内容溢出。
- 不得机械地为所有应用套用三栏布局。

## 7. Component Specifications / 控件设计规范

### QPushButton

- 默认透明或低对比度背景。
- 使用 1px 细虚线边框。
- 采用直角几何形态。
- Hover 状态通过轻微背景变化表达。
- Pressed 状态通过更明显的背景变化表达。
- Checked 状态必须与普通 Hover 状态区分。
- 主要操作允许使用低饱和度实色背景。
- 不使用阴影、渐变或弹跳动画。

### QToolButton

- 优先使用透明背景。
- 图标采用统一线性风格。
- Hover 时显示轻微背景。
- 对仅包含图标的按钮提供 ToolTip 和可访问名称。
- 不得通过难以辨认的抽象图标替代必要的文字。

### QLineEdit / QTextEdit / QPlainTextEdit

- 使用纸本色或透明背景。
- 使用细线边框。
- 焦点状态通过主题色边框表达。
- Placeholder 文字应与正文保持清晰区别。
- 文本选中状态采用低饱和度主题色。
- 长文编辑器应具有舒适的行距与内边距。
- 代码编辑器和数值输入框优先采用等宽字体。

### QSpinBox / QDoubleSpinBox

- 使用等宽数字。
- 保持数值、单位及精度表达一致。
- 避免不必要的装饰性步进按钮。
- 数值范围、步长及小数位数必须具有明确的业务语义。
- 不得因自定义样式破坏键盘输入与步进操作。

### QComboBox

- 使用直角边框及简洁的下拉指示符。
- 下拉列表应延续当前主题。
- 选中项通过低饱和度背景区分。
- 不使用厚重阴影及过大的圆角。

### QSlider

- 使用纤细、清晰的轨道。
- 滑块采用小型圆形或矩形几何形态。
- 滑块视觉尺寸可以克制，但实际交互区域必须足够。
- 精确参数应配合数值读数或可编辑输入框。
- 不使用高饱和度渐变轨道。

### QCheckBox / QRadioButton

- 保持简洁的几何形态。
- 使用主题色表达选中状态。
- 不得省略未选中、禁用和焦点状态。
- 不使用无意义的切换动画。

### QTabWidget / QTabBar

- 采用平面化标签页设计。
- 优先使用底部细线、文字颜色或轻微背景区分当前标签。
- 不使用胶囊式标签页。
- 不使用大面积强调色背景。
- 标签页之间保持适当留白。

### QGroupBox

- 避免传统 Qt 默认的厚重分组框。
- 优先采用小标题与细虚线分隔。
- 仅在确实需要封闭区域时使用完整边框。
- 不得形成多层嵌套边框。

### QTableView / QTreeView / QListView

- 使用平面化数据表格。
- 表头应具有学术出版物或数据图册的排版气质。
- 减少不必要的纵向网格线。
- 优先使用细横线建立行间秩序。
- 数值列右对齐，文本列根据语义对齐。
- 选中行使用低饱和度背景。
- 大型数据集优先采用 Qt Model/View 架构。
- 避免为每个单元格创建独立 QWidget。

### QScrollBar

- 使用细窄、低对比度的滚动条。
- 滑块采用简洁矩形。
- Hover 时适当增强可见性。
- 不得为了极简主义而完全隐藏必要的滚动提示。
- 保留合理的鼠标操作区域。

### QMenu / QMenuBar / QToolBar

- 使用平面化背景与细线分隔。
- 菜单项保持清晰的文字与快捷键布局。
- 工具栏应避免大量实色按钮。
- 优先使用细线图标与适量文字。
- 菜单和工具栏不得成为视觉主体。

### QStatusBar

- 采用轻量、低对比度的视觉表达。
- 使用细线与主内容区分隔。
- 用于状态、坐标、单位、计算结果及上下文信息。
- 数值信息优先采用等宽字体。

### QDialog / QMessageBox

- 延续主窗口的字体、配色与边框体系。
- 标题简洁，正文清晰。
- 按钮排列符合平台操作习惯。
- 不使用装饰性插图和夸张的状态图标。
- 错误与警告必须明确表达，不得因视觉克制而降低辨识度。

## 8. Iconography / 图标系统

- 优先使用 SVG 矢量图标。
- 采用统一的线性图标风格。
- 推荐以 Lucide 或同类开源线性图标体系为基础。
- 常规图标尺寸为 16–20px。
- 重要工具图标可使用 24px。
- 保持统一的描边粗细与视觉重心。
- 图标颜色应跟随当前主题及控件状态。
- 不使用 Emoji 作为常规功能图标。
- 不混用多种明显不同的图标风格。
- 不使用未经授权的图标资源。
- SVG 应通过 Qt Resource System 或明确的资源管理模块加载。


## 11. Theme Architecture / 主题架构

主题系统必须独立于业务逻辑。

推荐目录结构：

```text
project/
├── AGENTS.md
├── main.py
├── app/
│   ├── core/
│   ├── ui/
│   │   ├── windows/
│   │   ├── widgets/
│   │   └── dialogs/
│   ├── theme/
│   │   ├── tokens.py
│   │   ├── typography.py
│   │   ├── palette.py
│   │   ├── manager.py
│   │   └── styles.qss
│   └── resources/
│       ├── fonts/
│       ├── icons/
│       └── resources.qrc
└── tests/
```

上述目录仅为架构参考。已有项目应优先遵循现有结构，不得为了满足目录示例而进行无意义的重构。

### 11.1 Design Tokens

集中定义：

- 主题颜色
- 字体族
- 字号
- 间距
- 边框宽度
- 圆角
- 图标尺寸
- 控件尺寸
- 动画时长

禁止在不同业务模块中重复硬编码相同的设计值。

### 11.2 QPalette

使用 QPalette 管理 Qt 原生控件的基础颜色角色，包括：

- Window
- WindowText
- Base
- AlternateBase
- Text
- Button
- ButtonText
- Highlight
- HighlightedText
- PlaceholderText
- ToolTipBase
- ToolTipText

同时处理 Active、Inactive 和 Disabled 状态。

### 11.3 QSS

- 使用统一的 QSS 管理控件外观。
- 优先通过控件类型、objectName 或动态属性定义样式。
- 避免在业务逻辑中大量调用 `setStyleSheet()`。
- 避免使用影响范围过大的通配选择器。
- 不得将 Web CSS 直接复制为 QSS。
- QSS 不支持 CSS 自定义属性、Flexbox、Grid、box-shadow、transition 等常见 Web CSS 特性。
- 主题变量应通过 Python 模板替换或其他集中式生成机制注入 QSS。
- 动态属性变化后，必要时重新 polish 对应控件。
- 自定义绘制组件必须响应主题变化。
- 主题切换不应导致应用状态丢失。

## 12. Reference QSS / 基础样式参考

以下 QSS 作为视觉语言参考，不是必须逐字复制的最终实现。

```css
QMainWindow {
    background-color: #F1F0EB;
}

QWidget {
    color: #202321;
}

QLabel[role="heading"] {
    font-size: 18px;
    font-weight: 500;
}

QLabel[role="secondary"] {
    color: #656B66;
}

QPushButton {
    background-color: transparent;
    border: 1px solid #C5CBC6;
    border-radius: 0px;
    padding: 6px 12px;
    min-height: 20px;
}

QPushButton:hover {
    background-color: #E5E8E3;
}

QPushButton:pressed {
    background-color: #D9DED7;
}

QPushButton:checked {
    background-color: #DCE4DB;
    border-color: #354039;
}

QPushButton:focus {
    border-color: #354039;
}

QPushButton:disabled {
    color: #969C97;
    border-color: #D5D9D4;
}

QPushButton[role="primary"] {
    background-color: #354039;
    color: #F5F5F5;
    border-color: #354039;
}

QPushButton[role="primary"]:hover {
    background-color: #46534A;
}

QPushButton[role="primary"]:pressed {
    background-color: #29332C;
}

QPushButton[role="primary"]:focus {
    border-color: #929C94;
}

QPushButton[role="primary"]:disabled {
    background-color: #D9DED7;
    color: #656B66;
    border-color: #C5CBC6;
}

QLineEdit,
QTextEdit,
QPlainTextEdit,
QSpinBox,
QDoubleSpinBox,
QComboBox {
    background-color: #F5F5F5;
    border: 1px solid #C5CBC6;
    border-radius: 0px;
    padding: 6px 8px;
    selection-background-color: #DCE4DB;
    selection-color: #202321;
}

QLineEdit:focus,
QTextEdit:focus,
QPlainTextEdit:focus,
QSpinBox:focus,
QDoubleSpinBox:focus,
QComboBox:focus {
    border-color: #354039;
}

QFrame[role="separator-horizontal"] {
    border: none;
    border-top: 1px dashed #C5CBC6;
    min-height: 1px;
    max-height: 1px;
}

QFrame[role="separator-vertical"] {
    border: none;
    border-left: 1px dashed #C5CBC6;
    min-width: 1px;
    max-width: 1px;
}

QSplitter::handle {
    background-color: #C5CBC6;
}

QSplitter::handle:horizontal {
    width: 1px;
}

QSplitter::handle:vertical {
    height: 1px;
}

QTabWidget::pane {
    border: 1px solid #C5CBC6;
}

QTabBar::tab {
    background-color: transparent;
    border: none;
    border-bottom: 1px solid #C5CBC6;
    padding: 8px 16px;
    color: #656B66;
}

QTabBar::tab:selected {
    color: #202321;
    border-bottom: 2px solid #354039;
}

QTabBar::tab:hover {
    background-color: #E5E8E3;
}

QHeaderView::section {
    background-color: #E9EAE6;
    border: none;
    border-bottom: 1px solid #C5CBC6;
    padding: 6px 8px;
}

QTableView,
QTreeView,
QListView {
    background-color: #F5F5F5;
    border: 1px solid #C5CBC6;
    selection-background-color: #DCE4DB;
    selection-color: #202321;
    alternate-background-color: #EFF0ED;
}

QTableView {
    gridline-color: #D9DED7;
}

QStatusBar {
    background-color: #F1F0EB;
    border-top: 1px solid #C5CBC6;
    color: #656B66;
}

QToolTip {
    background-color: #F5F5F5;
    color: #202321;
    border: 1px solid #C5CBC6;
    padding: 4px 8px;
}
```

实际实现中应将上述颜色替换为统一的主题变量，并根据平台测试结果完善控件状态、焦点反馈与交互尺寸。

## 13. Performance & Accessibility / 性能与可访问性

- 不得阻塞 GUI 主线程。
- 耗时计算使用适当的工作线程或任务机制。
- QWidget 的创建和更新必须在 GUI 线程执行。
- 避免高频刷新整个界面。
- 避免重复加载字体、SVG 和其他静态资源。
- 保持科学可视化操作流畅。
- 使用 Qt 6 原生高 DPI 支持。
- 不使用过时的 Qt 5 高 DPI 配置作为默认实现。
- 不得将逻辑像素与物理像素混淆。
- 测试不同系统缩放比例下的界面表现。
- 保证正文、控件文字和重要状态具有足够对比度。
- 保留可见的键盘焦点。
- 为图标按钮提供 accessibleName。
- 不得通过极小的交互区域换取视觉上的纤细感。
- 不得通过隐藏重要信息实现表面上的极简主义。

## 14. Anti-Patterns / 禁止的设计模式

除非用户明确要求，否则不得采用以下视觉模式：

- 大圆角卡片堆叠。
- 胶囊式按钮泛滥。
- 蓝紫渐变科技风。
- 玻璃拟态与新拟态。
- 霓虹描边及发光文字。
- 装饰性阴影与悬浮卡片。
- 过度使用纯黑背景。
- 大面积高饱和度强调色。
- 商业 SaaS Dashboard 模板化布局。
- 无意义的统计卡片。
- 营销式超大标题。
- Emoji 功能图标。
- 混乱的字体与字号体系。
- 多层嵌套的边框容器。
- 无意义的动画与过渡效果。
- 为了追求风格而破坏原生交互行为。
- 为了模仿网页而牺牲桌面应用的操作效率。

## 15. Agent Workflow / Agent 执行规范

在创建、修改或重构任何 GUI 界面之前，Agent 必须：

1. 检查现有项目结构、主题系统、字体资源及控件实现。
2. 明确当前界面的主要内容与用户操作目标。
3. 根据内容选择科学工作台、编辑式布局或其他适当布局。
4. 优先复用现有设计变量、组件与资源。
5. 在统一主题系统下实现界面，而非孤立地修改单个控件。
6. 完善默认、悬停、按下、选中、焦点和禁用状态。
7. 检查布局伸缩性、文字可读性及键盘操作。
8. 在环境允许时实际运行应用并检查渲染效果。
9. 在环境允许时通过截图检查视觉一致性。
10. 明确报告未能运行或验证的部分，不得虚构测试结果。

用户的明确需求优先于本规范中的默认审美建议。

未经用户要求，不得借视觉重构之名修改业务逻辑、删除功能或引入不必要的依赖。
