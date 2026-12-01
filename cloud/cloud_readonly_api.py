# -*- coding: utf-8 -*-
"""云端「农田 / 农情 / 天气」只读接口（Flask 版）

云端原本只有用户、诊断、BLE、广东 21 市、农友圈几组接口，
首页工作台、3D 数字孪生、监测大屏用到的 /statistic/dashboard、
/agri-report/daily、/aether/weather/now 在云端是 404，
结果任何人（电脑或手机）打开都只看到「暂无数据 / 0 亩」。

这里按 Java 版的字段口径补齐，数据全部来自 field_evidence（广东 21 市
Esri 卫星实景 + Open-Meteo 实测），不引入任何编造的面积、产量、销量。
"""

from flask import request


def register(app, ok, err, db, _gd_rows, seed_guangdong):
    """把只读接口挂到 Flask app 上。"""

    # ---------- 公共取数：21 市证据行 ----------
    def _cities():
        rows = _gd_rows()
        if not rows:
            seed_guangdong()
            rows = _gd_rows()
        return rows

    def _soil_pct(raw):
        """Open-Meteo 给的是 m³/m³ 体积含水量，按田间持水量 0.35 归一成农艺百分数。"""
        try:
            v = float(raw)
        except (TypeError, ValueError):
            return None
        return max(0, min(100, round(v / 0.35 * 100)))

    def _state(c):
        """地块状态：按降水与土壤含水量判干湿，口径与前端一致。"""
        w = c.get("weather") or {}
        if (w.get("precipitation") or 0) > 0:
            return "降雨"
        pct = _soil_pct(w.get("soilMoisture"))
        if pct is None:
            return "正常"
        if pct < 25:
            return "偏旱"
        if pct > 95:
            return "偏湿"
        return "正常"

    def _plot_rows():
        """把 21 市映射成「示范田」地块，字段与 Java Statistic 实体对齐。

        area / number / ph / carbon / light 云端没有可靠来源，一律返回 None，
        前端会显示为 0 或「待测绘」，不拿假数据凑数。
        """
        out = []
        for i, c in enumerate(_cities(), 1):
            w = c.get("weather") or {}
            crops = [x for x in str(c.get("cropHint") or "").replace("、", ",").split(",") if x]
            out.append({
                "id": i,
                "farm": f"粤·{c['name']}示范田",
                "area": None,
                "address": f"广东省{c['name']}（{c['lng']:.4f},{c['lat']:.4f}）",
                "district": c["name"],
                "crop": crops[0] if crops else "综合",
                "number": None,
                "state": _state(c),
                "temperature": w.get("temperature"),
                "airhumidity": w.get("humidity"),
                "soilhumidity": _soil_pct(w.get("soilMoisture")),
                "carbon": None,
                "ph": None,
                "light": None,
                "filllight": "关闭",
                "monitor": "在线",
                "pump": "关闭",
                "keeper": "cloud",
                "adcode": c.get("adcode"),
            })
        return out

    # ---------- /statistic/dashboard ----------
    @app.route("/statistic/dashboard", methods=["GET"])
    def cloud_statistic_dashboard():
        return ok(_plot_rows())

    @app.route("/statistic/dashboard/summary", methods=["GET"])
    def cloud_statistic_summary():
        rows = _plot_rows()
        return ok({
            "totalArea": 0,
            "totalStock": 0,
            "farmCount": len(rows),
            "normalCount": len([r for r in rows if r["state"] == "正常"]),
            "dryCount": len([r for r in rows if r["state"] == "偏旱"]),
            "wetCount": len([r for r in rows if r["state"] == "偏湿"]),
            "areaNote": "云端未接入耕地面积测绘数据，面积字段留空不编造",
        })

    # ---------- /statistic 列表页（地块数据总览 / 资产图谱） ----------
    @app.route("/statistic", methods=["GET"])
    def cloud_statistic_list():
        rows = _plot_rows()
        kw = (request.args.get("farm") or "").strip()
        if kw:
            rows = [r for r in rows if kw in r["farm"]]
        return ok(rows)

    # ---------- /aether/weather/now ----------
    def _pick_city():
        name = (request.args.get("city") or "").strip()
        rows = _cities()
        if name:
            for c in rows:
                if name in c["name"]:
                    return c
        for c in rows:
            if c["name"] in ("广州", "广州市"):
                return c
        return rows[0] if rows else None

    @app.route("/aether/weather/now", methods=["GET"])
    def cloud_weather_now():
        c = _pick_city()
        if not c:
            return err("暂无气象数据", "404")
        w = c.get("weather") or {}
        return ok({
            "data": {
                "temp": w.get("temperature"),
                "text": w.get("weatherText"),
                "humidity": w.get("humidity"),
                "windSpeed": w.get("windSpeed"),
                "precipitation": w.get("precipitation"),
                "city": c["name"],
                "observedAt": w.get("time"),
            },
            "_source": "Open-Meteo Forecast API (CC-BY 4.0)",
        })

    # ---------- /agri-report/daily ----------
    @app.route("/agri-report/daily", methods=["GET"])
    def cloud_agri_daily():
        rows = _plot_rows()
        if not rows:
            return ok({"aiAdvice": "", "weather": None, "farmlands": [], "suggestions": []})
        temps = [r["temperature"] for r in rows if r["temperature"] is not None]
        hums = [r["airhumidity"] for r in rows if r["airhumidity"] is not None]
        soils = [r["soilhumidity"] for r in rows if r["soilhumidity"] is not None]
        dry = [r for r in rows if r["state"] == "偏旱"]
        wet = [r for r in rows if r["state"] == "偏湿"]
        rain = [r for r in rows if r["state"] == "降雨"]
        guangzhou = _pick_city()

        avg_t = round(sum(temps) / len(temps), 1) if temps else None
        avg_h = round(sum(hums) / len(hums)) if hums else None
        avg_s = round(sum(soils) / len(soils)) if soils else None

        advice = (
            f"广东省 21 市实测：均温 {avg_t}℃，平均相对湿度 {avg_h}%，"
            f"土壤含水量（相对田间持水量）均值 {avg_s}%。"
            f"当前 {len(rain)} 市有降水，{len(dry)} 市偏旱，{len(wet)} 市偏湿。"
        )
        if dry:
            names = "、".join(r["district"] for r in dry[:4])
            advice += f" 其中 {names} 土壤偏干，建议优先安排滴灌或喷灌。"
        if rain:
            names = "、".join(r["district"] for r in rain[:4])
            advice += f" {names} 正在降水，注意清沟排涝并暂缓喷药。"
        if not dry and not rain:
            advice += " 全省墒情总体平稳，可按既定农事计划作业。"

        suggestions = []
        for r in dry[:2]:
            suggestions.append({
                "content": f"{r['district']}土壤{str(r['soilhumidity'])}%，建议 24 小时内补水",
                "priority": "high",
            })
        for r in rain[:2]:
            suggestions.append({
                "content": f"{r['district']}正在降水，暂停施药并检查排水沟",
                "priority": "medium",
            })
        if not suggestions:
            suggestions.append({"content": "全省墒情平稳，按计划巡田即可", "priority": "low"})

        return ok({
            "aiAdvice": advice,
            "weather": {
                "current": {
                    "temperature": (guangzhou or {}).get("weather", {}).get("temperature"),
                    "weather": (guangzhou or {}).get("weather", {}).get("weatherText"),
                    "city": (guangzhou or {}).get("name"),
                }
            },
            "farmlands": rows[:6],
            "suggestions": suggestions,
            "_source": "field_evidence（Esri World Imagery + Open-Meteo CC-BY 4.0）",
        })
