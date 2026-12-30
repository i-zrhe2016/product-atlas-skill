# Product Atlas · 产品功能图谱

**Map every feature. Capture every state.**

按用户操作拆分产品功能，为每个关键状态分别截图，生成可离线检索的 HTML 图册和 JSON 覆盖清单。

以切换图表周期为例，展开菜单与选中 5m 后的图表分别留图。桌面和移动端各拍一次，共 4 张。每张图都能查到功能编号、入口、操作、预期和实际观察。

## 使用

将仓库克隆到支持 `SKILL.md` 的客户端技能目录，文件夹命名为 `product-atlas`。在客户端中调用：

> 使用 $product-atlas 盘点当前产品的可见功能，分别截取桌面和移动端的关键状态，生成离线图册，列出无法访问的功能和补拍条件。

默认使用 1440 × 900 桌面视口与 390 × 844 移动视口。可以指定其他尺寸、角色、版本和范围。

## 执行流程

1. 按[技能说明](SKILL.md)清点入口，为每项功能分配稳定编号。
2. 复制[示例计划](references/plan.json)，用实际产品、功能和状态替换示例。先生成截图队列。
3. 按[采集与核图示例](references/capture.md)使用浏览器或设备工具操作产品，将原图保存到队列指定路径。具体操作和定位器由 Agent 根据产品编写。
4. 构建预览，逐张检查画面与隐私，填写核图记录，再生成归档。

在仓库根目录执行以下命令。图册生成需要 Python 3.10+ 和 Pillow。使用 Python 浏览器采集示例时还需要 Playwright 和 Chromium。

```bash
python3 -m pip install Pillow
cp references/plan.json plan.json
# 编辑 plan.json 后生成队列
python3 scripts/atlas.py plan plan.json run
# 按 run/queue.json 的路径采集 PNG 后构建预览
python3 scripts/atlas.py build plan.json run
# 核图并填写 reviews.json，确认计划和图片均已脱敏
python3 scripts/atlas.py build plan.json run --reviews reviews.json --archive features.zip
```

首次构建通常返回退出码 `2`，表示清单仍有缺口或没有适用项。打开 `run/index.html` 查看原因。打包前须处理待核图、重复图和无效图，已知受阻项可保留在报告中。

## 交付与覆盖率

| 文件 | 内容 |
| --- | --- |
| `index.html` | 内嵌截图的离线图册，支持搜索、筛选和放大 |
| `manifest.json` | 每张图的状态、路径、核对记录和覆盖统计 |
| `plan.json` | 可复用的功能与状态计划 |
| `shots/` | 按功能 ID 归档的已核对 PNG 原图 |

- **功能完整率**按所有适用状态和设备均已核图的功能计算。
- **截图覆盖率**按已核图数除以计划适用截图数计算。
- 受阻和缺图计入分母。确认不适用的项单列。覆盖率只描述本次识别的范围。

仅对获准访问的环境采集。使用脱敏测试数据，未获授权的删除、支付或发布操作止于安全预览。截图只能证明可见状态，时序、性能和后端结果需要其他证据。
