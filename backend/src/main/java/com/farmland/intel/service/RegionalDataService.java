package com.farmland.intel.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.Resource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.File;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

/**
 * 区域农业背景数据服务
 *
 * 数据来源：智农宝《农业数据全书》31 省 1980—2024 面板（1395 行）。
 * 定位：给作物诊断提供"这个地方这个作物值多少钱"的背景，不承担主诊断逻辑。
 *
 * 原则沿用智农宝：数据仓没有的口径就说没有，绝不外推、不编造。
 */
@Service
public class RegionalDataService {

    private static final Logger log = LoggerFactory.getLogger(RegionalDataService.class);

    @Value("${regional.data-path:../data/dashboard.json}")
    private String dataPath;

    @Resource
    private ObjectMapper objectMapper;

    private List<Map<String, Object>> rows = Collections.emptyList();
    private List<String> provinces = Collections.emptyList();
    private List<Integer> years = Collections.emptyList();
    private List<String> headers = Collections.emptyList();
    private String note = "";

    @PostConstruct
    public void load() {
        File f = new File(dataPath);
        if (!f.exists()) {
            // 兜底：从常见位置找一次
            String[] alts = {
                    "../data/dashboard.json",
                    "data/dashboard.json",
                    "E:/现代信息/agri-smart-platform/data/dashboard.json"
            };
            for (String a : alts) {
                File x = new File(a);
                if (x.exists()) {
                    f = x;
                    break;
                }
            }
        }
        if (!f.exists()) {
            log.warn("区域数据文件不存在（{}），背景数据接口将返回空。诊断主链不受影响。", dataPath);
            return;
        }
        try {
            Map<String, Object> root = objectMapper.readValue(f, Map.class);
            Object panelObj = root.get("panel");
            if (panelObj instanceof Map) {
                Object r = ((Map<?, ?>) panelObj).get("rows");
                if (r instanceof List) {
                    rows = (List<Map<String, Object>>) r;
                }
                Object h = ((Map<?, ?>) panelObj).get("headers");
                if (h instanceof List) {
                    headers = ((List<?>) h).stream().map(String::valueOf).collect(Collectors.toList());
                }
            }
            Object p = root.get("provinces");
            if (p instanceof List) {
                provinces = ((List<?>) p).stream().map(String::valueOf).collect(Collectors.toList());
            }
            Object y = root.get("years");
            if (y instanceof List) {
                years = ((List<?>) y).stream().map(o -> Integer.parseInt(String.valueOf(o))).collect(Collectors.toList());
            }
            note = String.valueOf(root.getOrDefault("note", ""));
            log.info("区域数据已加载：{} 行 / {} 省 / {} 年（{}—{}）",
                    rows.size(), provinces.size(), years.size(),
                    years.isEmpty() ? "-" : years.get(0),
                    years.isEmpty() ? "-" : years.get(years.size() - 1));
        } catch (Exception e) {
            log.error("区域数据加载失败：{}", e.getMessage());
        }
    }

    public boolean ready() {
        return !rows.isEmpty();
    }

    public Map<String, Object> meta() {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("ready", ready());
        m.put("rowCount", rows.size());
        m.put("provinces", provinces);
        m.put("years", years);
        m.put("headers", headers);
        m.put("note", note);
        m.put("source", "智农宝《农业数据全书》31 省面板");
        return m;
    }

    /** 某省最新一年的全部指标 */
    public Map<String, Object> latest(String province) {
        if (!ready()) {
            return null;
        }
        Map<String, Object> best = null;
        int bestYear = Integer.MIN_VALUE;
        for (Map<String, Object> r : rows) {
            if (!province.equals(r.get("省份"))) {
                continue;
            }
            int y = toInt(r.get("年份"), Integer.MIN_VALUE);
            if (y > bestYear) {
                bestYear = y;
                best = r;
            }
        }
        if (best == null) {
            return null;
        }
        Map<String, Object> out = new LinkedHashMap<>(best);
        out.put("_matched", true);
        return out;
    }

    /** 单指标时间序列 */
    public List<Map<String, Object>> series(String province, String metric) {
        if (!ready() || !headers.contains(metric)) {
            return Collections.emptyList();
        }
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> r : rows) {
            if (!province.equals(r.get("省份"))) {
                continue;
            }
            Map<String, Object> p = new LinkedHashMap<>();
            p.put("year", r.get("年份"));
            p.put("value", r.get(metric));
            out.add(p);
        }
        out.sort((a, b) -> toInt(a.get("year"), 0) - toInt(b.get("year"), 0));
        return out;
    }

    /** 某年某指标的省份排名 */
    public List<Map<String, Object>> rank(String metric, Integer year, int top, boolean asc) {
        if (!ready() || !headers.contains(metric)) {
            return Collections.emptyList();
        }
        int y = year == null ? (years.isEmpty() ? 2024 : years.get(years.size() - 1)) : year;
        List<Map<String, Object>> picked = new ArrayList<>();
        for (Map<String, Object> r : rows) {
            if (toInt(r.get("年份"), -1) != y) {
                continue;
            }
            Object v = r.get(metric);
            if (v == null || String.valueOf(v).isBlank()) {
                continue;
            }
            Map<String, Object> p = new LinkedHashMap<>();
            p.put("province", r.get("省份"));
            p.put("region", r.get("大区"));
            p.put("value", v);
            picked.add(p);
        }
        picked.sort((a, b) -> {
            int c = Double.compare(toDbl(a.get("value")), toDbl(b.get("value")));
            return asc ? c : -c;
        });
        return picked.stream().limit(Math.max(1, Math.min(31, top))).collect(Collectors.toList());
    }

    /** 全国口径：面板只收录 31 省，不做汇总外推，如实告知 */
    public Map<String, Object> nationalNotice() {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("available", false);
        m.put("reason", "本地面板仅收录 31 个省级单位，不含全国汇总口径。为避免编造，此处不提供全国数值。");
        m.put("suggestion", "如需全国数据，请以国家统计局公布口径为准，或自行在数据仓补充全国行。");
        return m;
    }

    private static int toInt(Object o, int def) {
        try {
            return Integer.parseInt(String.valueOf(o).trim());
        } catch (Exception e) {
            return def;
        }
    }

    private static double toDbl(Object o) {
        try {
            return Double.parseDouble(String.valueOf(o).replace(",", "").trim());
        } catch (Exception e) {
            return Double.NEGATIVE_INFINITY;
        }
    }
}
