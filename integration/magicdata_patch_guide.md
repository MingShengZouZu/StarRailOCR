# StarRail-MagicData 自动回填对接补丁指南

`StarRail-MagicData` 的底层 `web/srdata.js` 中的 `SRData.plan()` 已经完整支持按 `item_id` 传入 `owned` 字典并自动完成：
- 角色/光锥经验书自动折算经验值
- 信用点（`id: "2"`）直接抵扣
- 拟造花萼绿/蓝/紫同系列 3:1 自动等效折算
- 凝滞虚影、历战余响、命运的足迹、敌人掉落精准抵扣

只需在 `StarRail-MagicData` 中补上 **2 处极简改动**，即可实现 `StarRailOCR` 扫描完毕后**一键自动回填背包材料与体力**。

---

## 0. 协议数据结构（v1 标准）

`StarRailOCR` 扫描结束后会向 `POST http://127.0.0.1:8731/api/inventory` 推送如下 JSON（同时分别落地在 `output/inventory.json` 与 `output/stamina.json`）：

```json
{
  "schema": "starrail-magicdata-inventory-v1",
  "source": "StarRailOCR",
  "updatedAt": "2026-11-27T23:34:26+08:00",
  "count": 82,
  "items": {
    "2": 164584,
    "211": 4,
    "212": 26,
    "213": 29,
    "110121": 41
  },
  "stamina": {
    "schema": "starrail-magicdata-stamina-v1",
    "source": "StarRailOCR",
    "updatedAt": "2026-11-27T23:34:26+08:00",
    "power": 300,
    "powerMax": 300,
    "reservedPower": 653,
    "fuel": 41,
    "fuelPowerValue": 60,
    "totalAvailablePower": 3413,
    "stellarJade": 154
  }
}
```

字段说明：
- `items`：`Record<string, number>`，键为游戏官方 `item_id` 字符串（`"2"` 为信用点，其余与 `StarRail-MagicData/web/data.json` 完全一致），值为持有数量。
- `stamina`（可选对象，跳过体力扫描时可能不存在）：
  - `power` / `powerMax`：当前开拓力 / 上限（如 `300 / 300`）
  - `reservedPower`：后备开拓力（如 `653`）
  - `fuel`：燃料数量（如 `41`），单个折算 `fuelPowerValue = 60` 点开拓力
  - `totalAvailablePower`：`power + reservedPower + fuel * 60`（不含星琼）
  - `stellarJade`（可选）：星琼数量
- 请求头会携带 `Content-Type: application/json; charset=utf-8`、`Origin: http://127.0.0.1:8731`、`X-SR-Request: 1`。

---

## 1. 在 `scripts/serve.py` 增加 `/api/inventory` 接口

在 `serve.py` 中定义库存文件位置：
```python
INVENTORY_FILE = os.path.join(ROOT, "data", "inventory.json")
```

在 `Handler.do_GET()` 中新增：
```python
if path == "/api/inventory":
    if not os.path.isfile(INVENTORY_FILE):
        return self._json(200, {"ok": True, "exists": False, "items": {}, "stamina": None, "updatedAt": ""})
    try:
        with open(INVENTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return self._json(200, {"ok": True, "exists": True, **data})
    except Exception as e:
        return self._json(500, {"ok": False, "error": str(e)})
```

在 `Handler.do_POST()` 中新增（复用已有的 `self._guard()` 本机防 CSRF 校验）：
```python
if path == "/api/inventory":
    if not self._guard():
        return
    body, err = self._read_json_body()
    if err:
        return self._json(err[0], {"ok": False, "error": err[1]})
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, dict):
        return self._json(400, {"ok": False, "error": "items must be an object"})
    os.makedirs(os.path.dirname(INVENTORY_FILE), exist_ok=True)
    with open(INVENTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=2)
    return self._json(200, {"ok": True, "saved": len(items), "hasStamina": isinstance(body.get("stamina"), dict)})
```

---

## 2. 在 `web/calc.js` 中一键拉取并自动回填到刷取计划

在 `web/calc.js` 的 `planBase()` 调用 `SRData.plan(...)` 时，传入从 `/api/inventory` 拉取到的 `ownedItems` 字典，即可利用 `srdata.js` 已写好的折算逻辑直接算出每行已拥有量：

```js
let syncedInventory = null; // { "2": 5842100, "213": 420, ... }

async function syncInventoryFromServer() {
  const res = await fetch('/api/inventory', { cache: 'no-store' });
  const data = await res.json();
  if (!data.ok || !data.exists) return null;
  syncedInventory = data.items || {};
  // 若当前已有计划，立即将 SRData.plan 算出的每行 owned 回填到 P_PLAN
  applyInventoryToPlan();
  return data;
}

function applyInventoryToPlan() {
  if (!syncedInventory || !planBaseCache) return;
  const p = SRData.plan({
    // 与当前 planBase 参数一致，并传入 owned: syncedInventory
    owned: syncedInventory,
    // ...
  });
  const owned = readPlanOwned();
  for (const r of p.rows) {
    if (r.owned > 0) owned[r.key] = Math.round(r.owned * 100) / 100;
  }
  writeJSON(P_PLAN, owned);
  refreshPlanNumbers(); // 刷新界面数字与进度条
}
```

也可以在刷取计划标题栏放一个按钮：
```html
<button class="chip" id="plan-sync-ocr">同步背包识别</button>
```
点击后调用 `syncInventoryFromServer()`，即可把 `StarRailOCR` 刚扫完的背包材料秒填入每一行的「已有」输入框中。
