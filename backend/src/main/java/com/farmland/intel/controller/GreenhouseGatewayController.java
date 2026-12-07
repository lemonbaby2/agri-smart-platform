package com.farmland.intel.controller;

import com.farmland.intel.common.Result;
import com.farmland.intel.config.interceptor.AuthAccess;
import com.farmland.intel.service.GreenhouseGatewayService;
import jakarta.annotation.Resource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * 大棚硬件网关接口（STM32F103 大棚控制器 + ESP32 桥）。
 *
 * 与 {@link AetherDeviceController} 的区别：
 *   那边是「OneNET 云平台 + 模拟状态」的设备面板，数据来源不一定是真板子；
 *   这边是「板子自己上报的 S 帧」，source 只有 esp32-gateway / ble-web 两种，
 *   读到什么就是什么，不做任何演示性质的回填。
 *
 * 路径与云端 Flask 版（cloud/app.py）完全一致，前端无需区分后端类型。
 *
 * 协议：docs/04_蓝牙底层与大棚网关接入.md
 */
@RestController
@RequestMapping("/ble-field")
public class GreenhouseGatewayController {

    private static final Logger log = LoggerFactory.getLogger(GreenhouseGatewayController.class);

    /**
     * 下行命令白名单。
     * 网关会把 cmd 原样写进串口，不做白名单等于把串口交给前端，
     * 所以这一层必须在服务端做，前端校验只是体验优化不是防线。
     */
    private static final Pattern CMD_PATTERN =
            Pattern.compile("^(\\?|A|M|R|I|[LFPHB][01]|T(lux|tup|tlo|humi),\\d{1,3})$");

    @Resource
    private GreenhouseGatewayService gatewayService;

    /** 板端 / ESP32 网关上报遥测（S 帧转成的 JSON）。
     *
     * 为什么加 @AuthAccess：网关是设备不是人，拿不到用户 JWT。
     * 安全问题由设备密钥兜底——部署到公网时设环境变量 AGRI_GATEWAY_KEY，
     * 网关请求必须带 X-Device-Key；本地不设则不校验，方便调试。
     */
    @AuthAccess
    @PostMapping("/telemetry")
    public Result telemetry(@RequestBody Map<String, Object> body,
                            @RequestHeader(value = "X-Device-Key", required = false) String deviceKey) {
        if (!deviceKeyOk(deviceKey)) {
            return Result.error("401", "设备密钥错误");
        }
        try {
            gatewayService.saveTelemetry(body);
            Map<String, Object> data = new LinkedHashMap<>();
            data.put("accepted", true);
            data.put("deviceId", body.get("deviceId"));
            return Result.success(data);
        } catch (IllegalArgumentException e) {
            return Result.error("600", e.getMessage());
        } catch (Exception e) {
            log.error("[大棚网关] 遥测入库失败", e);
            return Result.error("500", "遥测入库失败：" + e.getMessage());
        }
    }

    /** 设备列表 + 在线状态，供前端「远程网关」下拉选择。 */
    @GetMapping("/devices")
    public Result devices() {
        try {
            return Result.success(gatewayService.listDevices());
        } catch (Exception e) {
            log.error("[大棚网关] 设备列表失败", e);
            return Result.error("500", "设备列表失败：" + e.getMessage());
        }
    }

    /** 最新一帧 + 在线判定 + 待执行命令数。前端 2 s 轮询这一个就够。 */
    @GetMapping("/status")
    public Result status(@RequestParam(value = "deviceId", required = false) String deviceId) {
        try {
            return Result.success(gatewayService.status(deviceId));
        } catch (Exception e) {
            log.error("[大棚网关] 状态查询失败", e);
            return Result.error("500", "状态查询失败：" + e.getMessage());
        }
    }

    /** 历史遥测，给前端画曲线。 */
    @GetMapping("/history")
    public Result history(@RequestParam(value = "deviceId", required = false) String deviceId,
                          @RequestParam(value = "limit", defaultValue = "200") int limit) {
        try {
            return Result.success(gatewayService.history(deviceId, limit));
        } catch (Exception e) {
            log.error("[大棚网关] 历史查询失败", e);
            return Result.error("500", "历史查询失败：" + e.getMessage());
        }
    }

    /**
     * GET  = 网关来取待执行命令（取走即标 sent，不会重复执行）→ 设备口，@AuthAccess
     * POST = 网页下发命令（只接受白名单里的短命令）→ 用户口，必须登录
     */
    @AuthAccess
    @GetMapping("/command")
    public Result pickCommand(@RequestParam(value = "deviceId", required = false) String deviceId,
                              @RequestHeader(value = "X-Device-Key", required = false) String deviceKey) {
        if (!deviceKeyOk(deviceKey)) {
            return Result.error("401", "设备密钥错误");
        }
        try {
            return Result.success(gatewayService.pickCommand(deviceId));
        } catch (Exception e) {
            log.error("[大棚网关] 命令取队失败", e);
            return Result.error("500", "命令取队失败：" + e.getMessage());
        }
    }

    @PostMapping("/command")
    public Result pushCommand(@RequestBody Map<String, Object> body) {
        String dev = body.get("deviceId") == null ? "" : String.valueOf(body.get("deviceId")).trim();
        String cmd = body.get("cmd") == null ? "" : String.valueOf(body.get("cmd")).trim();
        if (dev.isEmpty()) {
            return Result.error("600", "缺少 deviceId");
        }
        if (cmd.isEmpty()) {
            return Result.error("601", "缺少 cmd");
        }
        if (!CMD_PATTERN.matcher(cmd).matches()) {
            return Result.error("603", "命令不符合协议：" + cmd);
        }
        try {
            Long id = gatewayService.pushCommand(dev, cmd);
            Map<String, Object> data = new LinkedHashMap<>();
            data.put("id", id);
            data.put("cmd", cmd);
            data.put("status", "pending");
            return Result.success(data);
        } catch (Exception e) {
            log.error("[大棚网关] 命令入队失败", e);
            return Result.error("500", "命令入队失败：" + e.getMessage());
        }
    }

    /**
     * 设备密钥校验。
     * 环境变量 AGRI_GATEWAY_KEY 未设置时放行——本地/内网调试不需要额外配置；
     * 一旦部署到公网，必须设这个变量，否则任何人都能伪造板子数据、抢走下行命令。
     */
    private boolean deviceKeyOk(String provided) {
        String expect = System.getenv("AGRI_GATEWAY_KEY");
        if (expect == null || expect.isEmpty()) {
            return true;
        }
        return expect.equals(provided);
    }
}
