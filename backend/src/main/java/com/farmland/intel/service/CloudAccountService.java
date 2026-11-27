package com.farmland.intel.service;

import cn.hutool.core.util.StrUtil;
import cn.hutool.json.JSONObject;
import cn.hutool.json.JSONUtil;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 云端账号中心客户端。
 *
 * <p>背景：本机桌面版（Java + MariaDB）与云端演示站（Flask + SQLite）原本各自维护一套
 * 用户表，导致「A 设备注册的账号，B 设备登录不了」。这里把云端当作统一账号中心：
 * <ul>
 *   <li>登录：本地库查不到（或密码不匹配）时，回源云端校验；云端通过即认为账号有效。</li>
 *   <li>注册：本地写库成功后，尽力把账号推送到云端，让手机/其它 PC 也能登录。</li>
 * </ul>
 *
 * <p>所有调用都是「尽力而为」：云端不可达时只在日志留痕，绝不阻塞本地登录/注册，
 * 保证没有外网时桌面版照常可用。
 */
@Service
@Slf4j
public class CloudAccountService {

    @Value("${account-center.cloud.enabled:true}")
    private boolean enabled;

    @Value("${account-center.cloud.base-url:}")
    private String baseUrl;

    @Value("${account-center.cloud.sharecode:}")
    private String sharecode;

    @Value("${account-center.cloud.timeout-ms:4000}")
    private int timeoutMs;

    private volatile RestTemplate restTemplate;

    /** 带超时的 RestTemplate。项目里共享的 Bean 超时是给高德用的，这里单独一份，避免互相影响。 */
    private RestTemplate template() {
        if (restTemplate == null) {
            synchronized (this) {
                if (restTemplate == null) {
                    SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
                    f.setConnectTimeout(timeoutMs);
                    f.setReadTimeout(timeoutMs);
                    restTemplate = new RestTemplate(f);
                }
            }
        }
        return restTemplate;
    }

    private boolean usable() {
        return enabled && StrUtil.isNotBlank(baseUrl);
    }

    /** 拼出带 sharecode 的完整地址：WorkBuddy 分享站点靠这个查询参数过网关鉴权。 */
    private String url(String path) {
        String base = baseUrl.endsWith("/") ? baseUrl.substring(0, baseUrl.length() - 1) : baseUrl;
        String q = StrUtil.isBlank(sharecode) ? "" : ("?sharecode=" + sharecode);
        return base + path + q;
    }

    private JSONObject post(String path, Map<String, Object> body) {
        if (!usable()) {
            return null;
        }
        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            ResponseEntity<String> resp = template().postForEntity(
                    url(path), new HttpEntity<>(body, headers), String.class);
            String text = resp.getBody();
            if (StrUtil.isBlank(text) || !JSONUtil.isTypeJSONObject(text)) {
                log.warn("[账号中心] {} 返回非 JSON：{}", path, StrUtil.maxLength(text, 120));
                return null;
            }
            return JSONUtil.parseObj(text);
        } catch (Exception e) {
            log.warn("[账号中心] {} 调用失败（将退回本地账号）：{}", path, e.getMessage());
            return null;
        }
    }

    /**
     * 云端校验账号密码。
     *
     * @return 云端返回的 data 节点（含 username/nickname/role 等）；账号不存在或密码错误返回 null
     */
    public JSONObject login(String username, String password) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("username", username);
        body.put("password", password);
        JSONObject json = post("/user/login", body);
        if (json == null) {
            return null;
        }
        if (!"200".equals(json.getStr("code"))) {
            return null;
        }
        JSONObject data = json.getJSONObject("data");
        if (data == null || StrUtil.isBlank(data.getStr("username"))) {
            return null;
        }
        return data;
    }

    /**
     * 把本地新注册的账号推送到云端，让其它设备也能登录。
     * 云端已存在同名账号（注册时被抢先）也视为正常，不报错。
     */
    public void register(String username, String password) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("username", username);
        body.put("password", password);
        JSONObject json = post("/user/register", body);
        if (json == null) {
            return;
        }
        String code = json.getStr("code");
        if ("200".equals(code)) {
            log.info("[账号中心] 已同步新账号到云端：{}", username);
        } else {
            // 云端提示「用户名已存在」属于正常情况（之前就在手机端注册过）
            log.info("[账号中心] 云端未新建账号 {}：{}", username, json.getStr("msg"));
        }
    }

    /**
     * 本地改密后同步云端，保证手机端还能用新密码登录。
     * 云端密码已与旧密码不一致时会失败，此时不报错——下次在另一端登录时由回源逻辑自动对齐。
     */
    public void changePassword(String username, String oldPassword, String newPassword) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("username", username);
        body.put("password", oldPassword);
        body.put("newPassword", newPassword);
        JSONObject json = post("/user/password", body);
        if (json == null) {
            return;
        }
        if ("200".equals(json.getStr("code"))) {
            log.info("[账号中心] 已同步改密到云端：{}", username);
        } else {
            log.info("[账号中心] 云端改密未生效 {}：{}", username, json.getStr("msg"));
        }
    }
}
