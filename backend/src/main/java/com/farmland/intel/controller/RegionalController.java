package com.farmland.intel.controller;

import com.farmland.intel.common.Result;
import com.farmland.intel.config.interceptor.AuthAccess;
import com.farmland.intel.service.RegionalDataService;
import jakarta.annotation.Resource;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/**
 * 区域农业背景数据接口
 *
 * 给作物诊断提供"这个省份这个指标大概什么水平"的背景支撑。
 * 数据来自智农宝 31 省 1980—2024 面板，仅 31 省、无全国汇总。
 */
@RestController
@RequestMapping("/regional")
public class RegionalController {

    @Resource
    private RegionalDataService regional;

    /** 元信息：省份、年份范围、可用指标 */
    @GetMapping("/meta")
    @AuthAccess
    public Result meta() {
        return Result.success(regional.meta());
    }

    /** 某省最新一年全部指标 */
    @GetMapping("/latest")
    @AuthAccess
    public Result latest(@RequestParam("province") String province) {
        Map<String, Object> d = regional.latest(province);
        if (d == null) {
            return Result.error("404", "数据仓未收录该省份：" + province);
        }
        return Result.success(d);
    }

    /** 单指标时间序列 */
    @GetMapping("/series")
    @AuthAccess
    public Result series(@RequestParam("province") String province,
                         @RequestParam("metric") String metric) {
        return Result.success(regional.series(province, metric));
    }

    /** 省份排名 */
    @GetMapping("/rank")
    @AuthAccess
    public Result rank(@RequestParam("metric") String metric,
                       @RequestParam(value = "year", required = false) Integer year,
                       @RequestParam(value = "top", defaultValue = "10") Integer top,
                       @RequestParam(value = "asc", defaultValue = "false") Boolean asc) {
        return Result.success(regional.rank(metric, year, top, Boolean.TRUE.equals(asc)));
    }

    /** 全国口径说明：没有就是没有 */
    @GetMapping("/national")
    @AuthAccess
    public Result national() {
        return Result.success(regional.nationalNotice());
    }
}
