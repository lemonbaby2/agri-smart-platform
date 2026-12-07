package com.farmland.intel.service;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.Resource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 大棚硬件网关（STM32F103 大棚控制器 + ESP32 桥）的存储层。
 *
 * 与 {@link BleFieldService} 的分工：
 *   BleFieldService 存的是「手机 App 现场打卡」的读数（人情巡检链路）；
 *   这里存的是「板子自己周期性上报」的遥测（设备链路）。
 * 两条链路的数据语义不同，所以表分开，不混在一张 ble_reading 里。
 *
 * 三张表同样是首次启动自动创建，装完即用，不需要手工执行 SQL：
 *   gh_device     设备台账（谁在线、最后心跳、走哪条通道）
 *   gh_telemetry  遥测流水（前端画曲线）
 *   gh_command    下行命令队列（网页写 → 网关轮询取 → 板端执行）
 *
 * 表名与字段名和云端 Flask 版（cloud/app.py）保持一致，
 * 这样同一份前端在「云端版」和「安装包本地版」下都能直接用，不需要探测后端类型。
 */
@Service
public class GreenhouseGatewayService {

    private static final Logger log = LoggerFactory.getLogger(GreenhouseGatewayService.class);

    /** 设备多久没上报算离线。板端一帧 1.5–3 s，留 15 倍余量容忍 WiFi 抖动。 */
    public static final int ONLINE_WINDOW_SECONDS = 45;

    @Resource
    private JdbcTemplate jdbc;

    @PostConstruct
    public void ensureSchema() {
        try {
            jdbc.execute("CREATE TABLE IF NOT EXISTS gh_device (" +
                    "device_id VARCHAR(64) NOT NULL PRIMARY KEY," +
                    "device_name VARCHAR(128) NULL," +
                    "plot_code VARCHAR(64) NULL," +
                    "transport VARCHAR(32) NULL," +
                    "firmware VARCHAR(32) NULL," +
                    "last_seen BIGINT NULL," +
                    "created_at DATETIME DEFAULT CURRENT_TIMESTAMP" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS gh_telemetry (" +
                    "id BIGINT AUTO_INCREMENT PRIMARY KEY," +
                    "device_id VARCHAR(64) NOT NULL," +
                    "device_name VARCHAR(128) NULL," +
                    "plot_code VARCHAR(64) NULL," +
                    "lux INT NULL," +
                    "temperature INT NULL," +
                    "humidity INT NULL," +
                    "mode INT NULL," +
                    "led INT NULL, fan INT NULL, pump INT NULL, jdq INT NULL, beep INT NULL," +
                    "th_lux INT NULL, th_temp_up INT NULL, th_temp_lo INT NULL, th_humi INT NULL," +
                    "raw VARCHAR(512) NULL," +
                    "transport VARCHAR(32) NULL," +
                    "read_at DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "KEY idx_gh_tele_dev (device_id, id)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS gh_command (" +
                    "id BIGINT AUTO_INCREMENT PRIMARY KEY," +
                    "device_id VARCHAR(64) NOT NULL," +
                    "cmd VARCHAR(64) NOT NULL," +
                    "status VARCHAR(16) DEFAULT 'pending'," +
                    "result VARCHAR(128) NULL," +
                    "created_at DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "picked_at DATETIME NULL," +
                    "KEY idx_gh_cmd_dev (device_id, status)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            log.info("[大棚网关] 表结构就绪");
        } catch (Exception e) {
            log.warn("[大棚网关] 建表失败，功能不可用但不影响启动：{}", e.getMessage());
        }
    }

    /* ───────────────── 遥测 ───────────────── */

    public void saveTelemetry(Map<String, Object> b) {
        String dev = str(b.get("deviceId"));
        if (dev == null || dev.isEmpty()) {
            throw new IllegalArgumentException("缺少设备标识 deviceId");
        }
        jdbc.update("INSERT INTO gh_telemetry (device_id, device_name, plot_code, lux, temperature," +
                        " humidity, mode, led, fan, pump, jdq, beep, th_lux, th_temp_up, th_temp_lo," +
                        " th_humi, raw, transport) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                dev, str(b.get("deviceName")), str(b.get("plotCode")),
                num(b.get("lux")), num(b.get("temperature")), num(b.get("humidity")),
                num(b.get("mode")), num(b.get("led")), num(b.get("fan")), num(b.get("pump")),
                num(b.get("jdq")), num(b.get("beep")),
                num(b.get("thLux")), num(b.get("thTempUp")), num(b.get("thTempLo")), num(b.get("thHumi")),
                str(b.get("raw")),
                str(b.get("transport")) != null ? str(b.get("transport"))
                        : (str(b.get("source")) != null ? str(b.get("source")) : "gateway"));

        // 台账 upsert：MySQL 用 ON DUPLICATE KEY，别照搬 SQLite 的 ON CONFLICT
        jdbc.update("INSERT INTO gh_device (device_id, device_name, plot_code, transport, last_seen)" +
                        " VALUES (?,?,?,?,?) ON DUPLICATE KEY UPDATE" +
                        " device_name = COALESCE(VALUES(device_name), device_name)," +
                        " plot_code   = COALESCE(VALUES(plot_code),   plot_code)," +
                        " transport   = VALUES(transport)," +
                        " last_seen   = VALUES(last_seen)",
                dev, str(b.get("deviceName")), str(b.get("plotCode")),
                str(b.get("transport")) != null ? str(b.get("transport")) : "gateway",
                System.currentTimeMillis() / 1000);
    }

    public List<Map<String, Object>> listDevices() {
        long now = System.currentTimeMillis() / 1000;
        List<Map<String, Object>> rows = jdbc.queryForList(
                "SELECT device_id, device_name, plot_code, transport, last_seen" +
                        " FROM gh_device ORDER BY last_seen DESC");
        // 必须转成驼峰：前端读的是 deviceId / deviceName，
        // 直接返回数据库列名（device_id）会让下拉框显示空白但又不报错，很难查。
        List<Map<String, Object>> out = new java.util.ArrayList<>();
        for (Map<String, Object> r : rows) {
            Long seen = toLong(r.get("last_seen"));
            boolean online = seen != null && (now - seen) <= ONLINE_WINDOW_SECONDS;
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("deviceId", r.get("device_id"));
            m.put("deviceName", orElse(r.get("device_name"), r.get("device_id")));
            m.put("plotCode", r.get("plot_code"));
            m.put("transport", r.get("transport"));
            m.put("online", online);
            m.put("lastSeenAgo", (online && seen != null) ? (int) (now - seen) : null);
            out.add(m);
        }
        return out;
    }

    /** 最新一帧 + 在线判定 + 待执行命令数。前端 2 s 轮询这一个就够。 */
    public Map<String, Object> status(String deviceId) {
        String dev = (deviceId == null || deviceId.isEmpty()) ? latestDevice() : deviceId;
        Map<String, Object> out = new LinkedHashMap<>();
        if (dev == null || dev.isEmpty()) {
            out.put("linked", false);
            out.put("reason", "尚无任何设备上报");
            out.put("online", false);
            return out;
        }
        Map<String, Object> devRow = first(jdbc.queryForList(
                "SELECT * FROM gh_device WHERE device_id = ?", dev));
        Map<String, Object> tele = first(jdbc.queryForList(
                "SELECT * FROM gh_telemetry WHERE device_id = ? ORDER BY id DESC LIMIT 1", dev));
        Integer pending = jdbc.queryForObject(
                "SELECT COUNT(*) FROM gh_command WHERE device_id = ? AND status = 'pending'",
                Integer.class, dev);

        Long seen = devRow == null ? null : toLong(devRow.get("last_seen"));
        long now = System.currentTimeMillis() / 1000;

        out.put("linked", true);
        out.put("deviceId", dev);
        out.put("deviceName", devRow == null ? dev : orElse(devRow.get("device_name"), dev));
        out.put("plotCode", devRow == null ? null : devRow.get("plot_code"));
        out.put("transport", devRow == null ? null : devRow.get("transport"));
        out.put("online", seen != null && (now - seen) <= ONLINE_WINDOW_SECONDS);
        out.put("pendingCmds", pending == null ? 0 : pending);
        out.put("latest", tele == null ? null : teleRow(tele));
        return out;
    }

    public List<Map<String, Object>> history(String deviceId, int limit) {
        int n = Math.max(1, Math.min(1000, limit));
        List<Map<String, Object>> rows;
        if (deviceId != null && !deviceId.isEmpty()) {
            rows = jdbc.queryForList(
                    "SELECT * FROM gh_telemetry WHERE device_id = ? ORDER BY id DESC LIMIT ?", deviceId, n);
        } else {
            rows = jdbc.queryForList("SELECT * FROM gh_telemetry ORDER BY id DESC LIMIT ?", n);
        }
        List<Map<String, Object>> out = new java.util.ArrayList<>();
        for (Map<String, Object> r : rows) {
            out.add(0, teleRow(r));
        }
        return out;
    }

    /* ───────────────── 命令 ───────────────── */

    public Long pushCommand(String deviceId, String cmd) {
        jdbc.update("INSERT INTO gh_command (device_id, cmd, status) VALUES (?,?, 'pending')",
                deviceId, cmd);
        return jdbc.queryForObject("SELECT LAST_INSERT_ID()", Long.class);
    }

    /** 网关来取：取走即标 sent，避免同一条命令被执行两次。 */
    public Map<String, Object> pickCommand(String deviceId) {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("cmd", null);
        if (deviceId == null || deviceId.isEmpty()) {
            return out;
        }
        Map<String, Object> row = first(jdbc.queryForList(
                "SELECT * FROM gh_command WHERE device_id = ? AND status = 'pending' ORDER BY id LIMIT 1",
                deviceId));
        if (row == null) {
            return out;
        }
        jdbc.update("UPDATE gh_command SET status = 'sent', picked_at = NOW() WHERE id = ?", row.get("id"));
        out.put("id", row.get("id"));
        out.put("cmd", row.get("cmd"));
        return out;
    }

    /* ───────────────── 工具 ───────────────── */

    private String latestDevice() {
        Map<String, Object> r = first(jdbc.queryForList(
                "SELECT device_id FROM gh_device ORDER BY last_seen DESC LIMIT 1"));
        return r == null ? null : str(r.get("device_id"));
    }

    private static Map<String, Object> first(List<Map<String, Object>> rows) {
        return (rows == null || rows.isEmpty()) ? null : rows.get(0);
    }

    private static Object orElse(Object v, Object dft) {
        return v == null ? dft : v;
    }

    private static String str(Object v) {
        return v == null ? null : String.valueOf(v);
    }

    /** 前端拿到的字段与云端版一致（驼峰），省掉一层转换。 */
    private static Map<String, Object> teleRow(Map<String, Object> r) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", r.get("id"));
        m.put("deviceId", r.get("device_id"));
        m.put("deviceName", r.get("device_name"));
        m.put("plotCode", r.get("plot_code"));
        m.put("lux", r.get("lux"));
        m.put("temperature", r.get("temperature"));
        m.put("humidity", r.get("humidity"));
        m.put("mode", r.get("mode"));
        m.put("led", r.get("led"));
        m.put("fan", r.get("fan"));
        m.put("pump", r.get("pump"));
        m.put("jdq", r.get("jdq"));
        m.put("beep", r.get("beep"));
        m.put("thLux", r.get("th_lux"));
        m.put("thTempUp", r.get("th_temp_up"));
        m.put("thTempLo", r.get("th_temp_lo"));
        m.put("thHumi", r.get("th_humi"));
        m.put("raw", r.get("raw"));
        m.put("transport", r.get("transport"));
        m.put("readAt", String.valueOf(orElse(r.get("read_at"), "")));
        return m;
    }

    private static Integer num(Object v) {
        if (v == null) return null;
        if (v instanceof Number) return ((Number) v).intValue();
        try {
            return Integer.valueOf(String.valueOf(v).trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static Long toLong(Object v) {
        if (v == null) return null;
        if (v instanceof Number) return ((Number) v).longValue();
        try {
            return Long.valueOf(String.valueOf(v).trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
