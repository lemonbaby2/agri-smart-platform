package com.farmland.intel.controller;

import com.farmland.intel.common.Result;
import com.farmland.intel.entity.User;
import com.farmland.intel.service.BleFieldService;
import com.farmland.intel.utils.TokenUtils;
import jakarta.annotation.Resource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 现场蓝牙传感器与巡检打卡接口。
 *
 * 数据来源是手机 App（Capacitor 壳 + BLE 插件）：
 *   App 扫码/扫信标 → 本接口落库 → 网页端和手机端都能看到同一条记录。
 */
@RestController
@RequestMapping("/ble-field")
public class BleFieldController {

    private static final Logger log = LoggerFactory.getLogger(BleFieldController.class);

    @Resource
    private BleFieldService bleFieldService;

    /** 传感器读数上报（App 读到温湿度后立刻回传） */
    @PostMapping("/reading")
    public Result reportReading(@RequestBody Map<String, Object> body) {
        try {
            Long id = bleFieldService.saveReading(body);
            Map<String, Object> data = new LinkedHashMap<>();
            data.put("id", id);
            data.put("accepted", true);
            return Result.success(data);
        } catch (IllegalArgumentException e) {
            return Result.error("600", e.getMessage());
        } catch (Exception e) {
            log.error("[现场巡检] 读数上报失败", e);
            return Result.error("500", "读数保存失败：" + e.getMessage());
        }
    }

    /** 最新一次读数，用于诊断页自动带入温湿度 */
    @GetMapping("/reading/latest")
    public Result latestReading(@RequestParam(required = false) String plotCode) {
        try {
            Map<String, Object> row = bleFieldService.latestReading(plotCode);
            return Result.success(row);
        } catch (Exception e) {
            log.warn("[现场巡检] 查询最新读数失败：{}", e.getMessage());
            return Result.success(null);
        }
    }

    @GetMapping("/readings")
    public Result readings(@RequestParam(defaultValue = "20") int limit) {
        try {
            List<Map<String, Object>> rows = bleFieldService.listReadings(limit);
            return Result.success(rows);
        } catch (Exception e) {
            log.warn("[现场巡检] 查询读数历史失败：{}", e.getMessage());
            return Result.success(new java.util.ArrayList<>());
        }
    }

    /** 已登记的信标（棚号与 major/minor 的映射表） */
    @GetMapping("/beacons")
    public Result beacons() {
        try {
            return Result.success(bleFieldService.listBeacons());
        } catch (Exception e) {
            log.warn("[现场巡检] 查询信标失败：{}", e.getMessage());
            return Result.success(new java.util.ArrayList<>());
        }
    }

    /** 现场登记一个新信标（把刚扫到的设备绑定到某个棚） */
    @PostMapping("/beacons")
    public Result registerBeacon(@RequestBody Map<String, Object> body) {
        try {
            String plotCode = body.get("plotCode") == null ? null : String.valueOf(body.get("plotCode")).trim();
            if (plotCode == null || plotCode.isEmpty()) {
                return Result.error("600", "请填写棚号");
            }
            String uuid = body.get("beaconUuid") == null ? null : String.valueOf(body.get("beaconUuid")).trim();
            if (uuid == null || uuid.isEmpty()) {
                return Result.error("600", "未识别到信标 UUID");
            }
            Integer major = body.get("major") == null ? 0 : ((Number) body.get("major")).intValue();
            Integer minor = body.get("minor") == null ? 0 : ((Number) body.get("minor")).intValue();
            String plotName = body.get("plotName") == null ? plotCode : String.valueOf(body.get("plotName"));
            bleFieldService.upsertBeacon(plotCode, plotName, uuid, major, minor);
            return Result.success(bleFieldService.listBeacons());
        } catch (Exception e) {
            log.error("[现场巡检] 信标登记失败", e);
            return Result.error("500", "信标登记失败：" + e.getMessage());
        }
    }

    /** 巡检打卡 */
    @PostMapping("/checkin")
    public Result checkin(@RequestBody Map<String, Object> body) {
        Integer userId = null;
        String username = null;
        try {
            User u = TokenUtils.getCurrentUser();
            if (u != null) {
                userId = u.getId();
                username = u.getUsername();
            }
        } catch (Exception e) {
            // token 过期时不阻塞打卡，只是记不到人
        }
        try {
            Long id = bleFieldService.saveCheckin(body, userId, username);
            Map<String, Object> data = new LinkedHashMap<>();
            data.put("id", id);
            data.put("plotCode", body.get("plotCode"));
            data.put("username", username);
            return Result.success(data, "打卡成功");
        } catch (IllegalArgumentException e) {
            return Result.error("600", e.getMessage());
        } catch (Exception e) {
            log.error("[现场巡检] 打卡失败", e);
            return Result.error("500", "打卡失败：" + e.getMessage());
        }
    }

    @GetMapping("/checkins")
    public Result checkins(@RequestParam(defaultValue = "30") int limit,
                           @RequestParam(required = false) Boolean mine) {
        try {
            Integer userId = null;
            if (Boolean.TRUE.equals(mine)) {
                try {
                    User u = TokenUtils.getCurrentUser();
                    if (u != null) userId = u.getId();
                } catch (Exception ignored) {
                }
            }
            return Result.success(bleFieldService.listCheckins(limit, userId));
        } catch (Exception e) {
            log.warn("[现场巡检] 查询打卡记录失败：{}", e.getMessage());
            return Result.success(new java.util.ArrayList<>());
        }
    }

    /** 今日概览 + 最新读数 + 信标列表，进页面一次拉齐 */
    @GetMapping("/summary")
    public Result summary(@RequestParam(required = false) String plotCode) {
        try {
            return Result.success(bleFieldService.summary(plotCode));
        } catch (Exception e) {
            log.warn("[现场巡检] 概览查询失败：{}", e.getMessage());
            Map<String, Object> empty = new LinkedHashMap<>();
            empty.put("todayCheckins", 0);
            empty.put("todayPlots", 0);
            empty.put("latestReading", null);
            empty.put("beacons", new java.util.ArrayList<>());
            return Result.success(empty);
        }
    }
}
