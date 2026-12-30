# 采集与核图示例

把 scripts 目录加入 PYTHONPATH 后导入 atlas。运行前确认 Playwright 和 Chromium 可用。浏览器启动失败可指定已安装且受信任的可执行文件。以下定位器仅供示范，按实测 UI 替换。勿把登录材料放入输出目录。

```python
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from atlas import capture

plan = json.loads(Path("plan.json").read_text(encoding="utf-8"))
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for device, (width, height) in plan["views"].items():
        mobile = device == "mobile"
        ctx = browser.new_context(viewport={"width": width, "height": height},
                                  device_scale_factor=1, is_mobile=mobile, has_touch=mobile)
        try:
            page = ctx.new_page()
            page.goto(approved_url, wait_until="domcontentloaded")
            page.get_by_role("button", name="周期").click()
            menu = page.get_by_role("menu")
            expect(menu.get_by_text("1m", exact=True)).to_be_visible()
            capture(page, "run", f"F001__open__{device}", menu)
            menu.get_by_text("5m", exact=True).click()
            expect(menu).to_be_hidden()
            title = page.get_by_role("heading", name="5m")
            expect(title).to_be_visible()
            # 按产品实际信号确认图表内容已绘制后再保存。
            capture(page, "run", f"F001__applied__{device}", title)
        finally:
            ctx.close()
    browser.close()
```

在上述片段中先定义 approved_url。分开处理各功能和设备的异常，独立重试，勿吞掉失败。用 masks=[敏感字段定位器] 可在采集时遮挡可见元素。无法确认全部敏感区域时不采集。已有图不会被覆盖，重拍前把旧图移出 run 目录。瞬态可直接用 page.screenshot 在信号出现时捕获并按队列路径保存。不同模型设备按实际使用的名称设置触屏参数。

## reviews.json

用 manifest.json 中的 shot 作键。打开图片逐张核对后，填写当次文件的 sha256 和画面中实际可见的内容。可先按 shot 写观察记录，在同一批已核对且未更换的图片上从清单合并对应摘要。禁止自动为未核对图片生成通过结论。

```json
{
  "F001__open__desktop": {
    "sha256": "替换为该图的完整摘要",
    "status": "verified",
    "note": "周期菜单已展开，1m 左侧有选中标记，5m 可见。"
  },
  "F001__applied__desktop": {
    "sha256": "替换为该图的完整摘要",
    "status": "invalid",
    "note": "标题是 5m，但图表仍显示加载占位。"
  }
}
```

变更截图后旧核对记录自动失效。更改操作或预期也须重新核图。若有近似图，比较实际焦点与状态变化，像素检查只能识别完全相同的画面。未解决的无效或重复图移出交付目录，把具体问题记录到计划对应的 exceptions，重新构建。
