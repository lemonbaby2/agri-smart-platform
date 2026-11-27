package com.farmland.intel.controller;

import com.farmland.intel.common.Result;
import com.farmland.intel.config.interceptor.AuthAccess;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 健康检查接口（供安装包的一键启动器与运维探活使用）。
 *
 * 为什么必须单独提供：
 *   启动脚本要靠它判断"业务服务是否真的起来了"。
 *   此前 /health 并不存在，请求会落到静态资源处理器抛 404，
 *   再被全局异常处理器包装成 HTTP 200 + {"code":"500"}，
 *   启动器因此会误判成功，浏览器提前打开就是一片空白。
 *   这里给出真实可用的探活点，且标记 @AuthAccess 免登录。
 */
@RestController
public class HealthController {

    private static final DateTimeFormatter FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    @AuthAccess
    @GetMapping("/health")
    public Result health() {
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("status", "UP");
        data.put("app", "bang-bang-agro");
        data.put("port", 9090);
        data.put("time", LocalDateTime.now().format(FMT));
        return Result.success(data);
    }
}
