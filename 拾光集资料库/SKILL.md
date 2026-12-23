---
name: 拾光集资料库
description: 维护「拾光集」古风在线资料库网页（doubao-html 应用）。用户只给网址和名称（不必说分类），自动判定主题并归入现有七类之一，写入数据后重新发布到同一在线链接。也用于删除条目、改名、批量补录、调整归类、换风格。绝不新增分类。
agent_created: true
---

# 拾光集资料库 · 增补与维护

先选中本技能，再直接给网址和名称即可，例如：

> https://v.douyin.com/qzY-ScULa7A/ 少年李白VS少年李贺

也可以一次给多条，或补一句「这两条放学习类」——不补也行，自动归类。

**核心约定：只往现有七个分类里放，永远不新建分类。**

## 固定事实（不要改动）

| 项 | 值 |
| --- | --- |
| 在线地址 | https://ycnrioehhv4e.doubao.link/app/app_17mcrv1fcu5 |
| app_id | `app_17mcrv1fcu5` |
| meta_token | `ZPVfm8BoadoLqRatL59cOEInnwR` |
| 页面名 | 拾光集（古风：宣纸底、朱砂、单字印章、双层细边框） |
| 可见范围 | 已是「互联网可阅读」，任何人免登录可看 —— 不要再改权限 |

**永远不要不带 `--app-id` 发布**，否则会新建出一个应用，用户手上的链接就废了。

## 第 0 步：找到可改的源文件

数据只存在于网页的 html 源文件里，改文件才能改线上。

1. 在已配置 `lark-cli` 并登录的电脑上操作（一般是本地 Windows 电脑）。若当前环境没有，先 `manage_environment` 切到有源文件的那台。
2. 用 `Glob` 找文件名 `我的快乐资料库.html`（通常在 `C:\\Users\\实验\\Doubao\\chats\\<日期>\\new-chat\\` 下，日期目录会变）。
3. 找不到时从线上导出：

```powershell
Set-Location -LiteralPath "<工作目录>"; lark-cli apps +export --app-id app_17mcrv1fcu5 --output ./src.zip
```

解压后把 `index.html` 改名为 `我的快乐资料库.html`，在当前目录继续。

## 第 1 步：解析输入并自动归类

**必填**：名称、链接。分类由你判定，用户不必给。

- **链接清洗**：只取 `http(s)://` 起到第一个空格/中文标点为止的连续字符。抖音分享常带尾巴（`XmQ`、`P@K.JV 06/19 dnq:/`、日期、`ygB`），必须丢掉。
- **名称**：优先用视频标题本身；分享文案里的作者（如「Yuer的作品」）不写进名称。

### 七类判定表（自上而下，命中即止）

| 顺序 | id | 分类 | 命中特征 | 例 |
| --- | --- | --- | --- | --- |
| 1 | poem | 诗词类 | 诗词、古诗、诗人词人姓名、诗词对决/演绎 | 少年李白VS少年李贺、双安对决 |
| 2 | dance | 舞蹈动作 | 舞、舞蹈、手势舞、动作、走位、舞台、姿势 | 战鼓擂、照片姿势怎么搭 |
| 3 | study | 学习类 | 字/词/句、课文、生字、识字、造句、缩句、易错字、课文说唱、朗读 | 甲骨文、缩句、《白鹭》说唱 |
| 4 | fun | 搞笑类 | 搞笑、沙雕、笑死、段子、社死、反差 | 高兴过头了、人脸识别 |
| 5 | life | 人生教育 | 人生、教育、成长、高考、励志、亲子、观点、感悟 | 高考是什么、赵州桥 |
| 6 | movie | 电影 | 电影、影视、剧集、B站完整片、片名片段 | 男生贾里 |
| 7 | history | 历史文化类 | 历史、朝代、人物典故、文物、青铜、神话、传统文化、民俗、文化解读 | 混知-商鞅、文化里的羊 |

- **兜底**：都不沾边就放 `history`（历史文化类），不提问、不新建分类；回复里补一句「暂归历史文化类，想换类告我」。
- **易混边界**：出现具体诗人/诗句/诗词对决 → `poem`；讲历史背景、制度、文物 → `history`。讲字词句、课文读写 → `study`；讲文字演变、文化源流 → `history`。
- **用户指定分类时**以用户为准，但仍只能是上表七个之一。用户提出加新分类时，说明本页固定七类，并建议并入最接近的一类。

## 第 2 步：写入数据（用脚本，不新建分类）

```powershell
python "<本技能目录>\\scripts\\add_item.py" --file "<html 绝对路径>" --cat poem --name "少年李白VS少年李贺" --url "https://v.douyin.com/qzY-ScULa7A/"
```

- 脚本会：插到该分类最后一条之后、补好逗号、同步页头「共 N 篇 · 分 X 类」，并回显「该类现有几条 / 合计几条」。
- **不要传 `--new-cat-name` / `--new-cat-char` / `--new-cat-color`**。脚本提示「分类 id 不存在」说明 id 写错了，改回七类之一重跑。
- 链接重复会被拦下；确认要重复加时加 `--force`。
- 脚本报“未找到 ITEMS/CATS 数组”说明文件结构被改过：退回 `Edit` 手工在对应分类最后一条后插入 `{cat:'poem', name:'…', url:'…'},`，并改页头篇数。

### 现有分类与印章（固定）

| id | 名称 | 印章字 | 主题色 |
| --- | --- | --- | --- |
| movie | 电影 | 影 | #3D5A6C |
| dance | 舞蹈动作 | 舞 | #A63427 |
| poem | 诗词类 | 诗 | #7A4E63 |
| history | 历史文化类 | 史 | #8C5A2B |
| study | 学习类 | 学 | #3F6B54 |
| fun | 搞笑类 | 趣 | #A8791A |
| life | 人生教育 | 道 | #45607A |

## 第 3 步：发布到同一个应用

```powershell
Set-Location -LiteralPath "<html 所在目录>"; lark-cli apps +deploy --file-path "./我的快乐资料库.html" --app-id app_17mcrv1fcu5
```

- 成败看返回 JSON 的 `ok`，不看退出码；不要加 `2>&1`。
- 返回 `status: publishing` 就等 15 秒再查：

```powershell
Start-Sleep -Seconds 15; Set-Location -LiteralPath "<目录>"; lark-cli apps +release-get --app-id app_17mcrv1fcu5 --release-id <release_id>
```

直到 `status: finished` 拿到 `online_url`。报「发布任务已存在」不要重发，直接查。

- 发布失败或轮询超时：停止重试，用 `present_files` 交付本地 html 文件并说明这次没上线。

## 第 4 步：交付与回复

- `present_files` 交付 `online_url`，name 写「拾光集（古风版）」。**正文里不要贴任何链接**，客户端会自动渲染网页卡片。
- 回复只说三件事：加了什么 → 自动归到哪一类（一句依据） → 该类现在几条、页面共几条。例如：「已加入诗词类：少年李白VS少年李贺（诗人对决），该类现 5 条，共 34 篇。」

## 常见维护动作

- **改归类**：把该条 `cat` 改成另一个七类 id，再发布。
- **删除条目**：删掉该行（保证逗号正确），改总篇数，再发布。
- **改名/换链接**：直接改 `name` / `url`。
- **合并分类**：把被合并条目的 `cat` 改成保留类 id，删掉多余 `CATS` 行，改页头「分 X 类」，再发布。
- **新增分类**：本技能默认不做。仅当用户明确要求新增时才用脚本的 `--new-cat-name` 等参数，并同步页头类数。
- **换风格**：用户明确要求时才动 CSS；改完仍发布到同一 `app_id`，并确认 `link_share_entity` 仍为 `anyone_readable`（`lark-cli drive +permission-get-setting --token ZPVfm8BoadoLqRatL59cOEInnwR --type apps` 复核，被重置就改回）。
