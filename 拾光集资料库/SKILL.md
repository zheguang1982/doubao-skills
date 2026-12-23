---
name: 拾光集资料库
description: 维护「拾光集」古风在线资料库网页（doubao-html 应用）。用户提供网址与名称（并常附带分类），要求「加入这个在线网站 / 加进拾光集 / 放到某分类下」时使用；也用于删除条目、改名、合并或新增分类、批量补录、换风格后重新发布。效果是把条目写进同一网页的数据区并重新发布，链接保持不变。
agent_created: true
---

# 拾光集资料库 · 增补与维护

先选中本技能，再输入要加的条目，例如：

> 分类：诗词类，名称：语数对决，链接：https://v.douyin.com/I8EvBPOWuY4/ XmQ

也可以一次给多条，或直接说「把这几条都加进历史文化类」。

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
2. 用 `Glob` 找文件名 `我的快乐资料库.html`（通常在 `C:\Users\实验\Doubao\chats\<日期>\new-chat\` 下，日期目录会变）。
3. 找不到时从线上导出：

```powershell
Set-Location -LiteralPath "<工作目录>"; lark-cli apps +export --app-id app_17mcrv1fcu5 --output ./src.zip
```

解压后把 `index.html` 改名为 `我的快乐资料库.html`，在当前目录继续。

## 第 1 步：解析输入

**必填**：名称、链接。**可选**：分类。

- **链接清洗**：只取 `http(s)://` 起到第一个空格/中文标点为止的连续字符。抖音分享常带尾巴（`XmQ`、`ygB`、`10/20`、日期），必须丢掉。
- **分类判定**（用户没写分类时按关键词）：电影/影视/B站 → `movie`；舞蹈/手势舞/动作/走位 → `dance`；诗词/古诗/诗人/对决 → `poem`；历史/朝代/青铜/文物/典故/文化 → `history`；字词/课文/说唱/识字/造句/易错字 → `study`；搞笑/沙雕 → `fun`；人生/教育/高考/励志 → `life`。
- 关键词都沾不上就问一句，别硬塞。

## 第 2 步：写入数据（优先用脚本）

```powershell
python "<本技能目录>\scripts\add_item.py" --file "<html 绝对路径>" --cat poem --name "语数对决" --url "https://v.douyin.com/I8EvBPOWuY4/"
```

- 脚本会：插到该分类最后一条之后、补好逗号、同步页头「共 N 篇 · 分 X 类」，并回显「该类现有几条 / 合计几条」。
- 分类不存在时脚本会拒绝执行并列出已有分类；确实要新建分类就补参数：

```powershell
python "<本技能目录>\scripts\add_item.py" --file "<html>" --cat culture --new-cat-name "文化" --new-cat-char "文" --new-cat-color "#5B4A72" --after-cat history --name "文化里的羊" --url "https://v.douyin.com/6z3TILzUyzc/"
```

- 链接重复会被拦下；确认要重复加时加 `--force`。
- 脚本报“未找到 ITEMS/CATS 数组”说明文件结构被改过：退回 `Edit` 手工插入 `{cat:'poem', name:'…', url:'…'},`，并手工改页头的篇数、类数。

### 现有分类与印章

| id | 名称 | 印章字 | 主题色 |
| --- | --- | --- | --- |
| movie | 电影 | 影 | #3D5A6C |
| dance | 舞蹈动作 | 舞 | #A63427 |
| poem | 诗词类 | 诗 | #7A4E63 |
| history | 历史文化类 | 史 | #8C5A2B |
| study | 学习类 | 学 | #3F6B54 |
| fun | 搞笑类 | 趣 | #A8791A |
| life | 人生教育 | 道 | #45607A |

新分类用古风低饱和色，别和上面撞：`#5B4A72` 黛紫、`#2F5D68` 石青、`#7A6A3A` 秋香、`#6B4E3A` 檀褐。印章取一个能概括的汉字（单字）。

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
- 回复只说三件事：加了什么 → 归到哪一类 → 该类现在几条、页面共几条。例如：「已加入诗词类：语数对决，该类现 4 条，共 33 篇。」

## 常见维护动作

- **合并分类**：把被合并条目的 `cat` 改成保留类的 id，删掉多余 `CATS` 行，改页头「分 X 类」，再发布。
- **删除条目**：删掉该行（保证逗号正确），改总篇数，再发布。
- **改名/换链接**：直接改 `name` / `url`。
- **换风格**：用户明确要求时才动 CSS；改完仍发布到同一 `app_id`，并确认 `link_share_entity` 仍为 `anyone_readable`（用 `lark-cli drive +permission-get-setting --token ZPVfm8BoadoLqRatL59cOEInnwR --type apps` 复核，被重置就改回）。
