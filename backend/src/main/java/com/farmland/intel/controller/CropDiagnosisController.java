package com.farmland.intel.controller;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.farmland.intel.common.Result;
import com.farmland.intel.config.interceptor.AuthAccess;
import com.farmland.intel.entity.DiagnosisRecord;
import com.farmland.intel.mapper.DiagnosisRecordMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestTemplate;
import org.springframework.web.multipart.MultipartFile;

import jakarta.annotation.Resource;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.Date;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 作物生长状态与病害诊断接口
 *
 * 与 /crop-analysis 的区别：那边只做"识别病害名称"，这边做"完整诊断"——
 * 病害 + 生长状态 + 缺素推断 + 环境交叉验证 + 可执行防治措施，并把结果落库可回溯。
 */
@RestController
@RequestMapping("/crop-diagnosis")
public class CropDiagnosisController {

    private static final Logger log = LoggerFactory.getLogger(CropDiagnosisController.class);
    private static final ParameterizedTypeReference<Map<String, Object>> MAP_TYPE =
            new ParameterizedTypeReference<Map<String, Object>>() {};

    @Value("${python.api-url:http://localhost:5000}")
    private String pythonApiUrl;

    @Resource
    private RestTemplate restTemplate;

    @Resource
    private DiagnosisRecordMapper recordMapper;

    @Resource
    private ObjectMapper objectMapper;

    private String url(String path) {
        String base = pythonApiUrl == null ? "http://localhost:5000" : pythonApiUrl.trim();
        if (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        if (!base.endsWith("/api")) {
            base = base + "/api";
        }
        return base + path;
    }

    // ---------------------------------------------------------------- 诊断

    /**
     * 一站式诊断：上传一张作物照片，返回病害判定、生长状态、缺素推断、
     * 环境风险交叉验证与可直接执行的防治方案，并落库留痕。
     */
    @PostMapping("/analyze")
    @AuthAccess
    public Result analyze(
            @RequestParam("file") MultipartFile file,
            @RequestParam(value = "crop_type", required = false) String cropType,
            @RequestParam(value = "conf", defaultValue = "0.5") String conf,
            @RequestParam(value = "temp", required = false) String temp,
            @RequestParam(value = "humidity", required = false) String humidity) {
        try {
            if (file == null || file.isEmpty()) {
                return Result.error("400", "请上传图片文件");
            }
            String ct = file.getContentType();
            if (ct == null || !ct.startsWith("image/")) {
                return Result.error("400", "仅支持图片文件");
            }

            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.MULTIPART_FORM_DATA);
            ByteArrayResource res = new ByteArrayResource(file.getBytes()) {
                @Override
                public String getFilename() {
                    return file.getOriginalFilename();
                }
            };
            MultiValueMap<String, Object> body = new LinkedMultiValueMap<>();
            body.add("file", res);
            body.add("conf", conf);
            if (cropType != null && !cropType.isBlank()) {
                body.add("crop_type", cropType);
            }
            if (temp != null && !temp.isBlank()) {
                body.add("temp", temp);
            }
            if (humidity != null && !humidity.isBlank()) {
                body.add("humidity", humidity);
            }

            ResponseEntity<Map<String, Object>> resp;
            try {
                resp = restTemplate.exchange(url("/diagnose"), HttpMethod.POST,
                        new HttpEntity<>(body, headers), MAP_TYPE);
            } catch (Exception e) {
                log.error("诊断服务调用失败", e);
                return Result.error("503", "诊断服务未启动或不可达，请先启动 vision/diagnosis_service.py（端口 5000）");
            }

            Map<String, Object> rb = resp.getBody();
            if (rb == null || !"200".equals(String.valueOf(rb.get("code")))) {
                return Result.error("500", rb == null ? "诊断服务无响应" : String.valueOf(rb.get("msg")));
            }

            @SuppressWarnings("unchecked")
            Map<String, Object> data = (Map<String, Object>) rb.get("data");
            if (data == null) {
                return Result.error("500", "诊断服务返回空数据");
            }

            // 落库留痕，失败不影响本次结果返回
            try {
                DiagnosisRecord rec = toRecord(data, file.getOriginalFilename(), temp, humidity);
                recordMapper.insert(rec);
                data.put("recordId", rec.getId());
            } catch (Exception e) {
                log.warn("诊断记录入库失败：{}", e.getMessage());
            }
            return Result.success(data);
        } catch (Exception e) {
            log.error("诊断异常", e);
            return Result.error("500", "诊断异常：" + e.getMessage());
        }
    }

    @SuppressWarnings("unchecked")
    private DiagnosisRecord toRecord(Map<String, Object> data, String filename, String temp, String humidity) throws Exception {
        DiagnosisRecord r = new DiagnosisRecord();
        r.setCrop(str(data.get("crop")));
        r.setCropCn(str(data.get("crop_cn")));
        r.setImageName(filename);
        r.setElapsedMs((int) dbl(data.get("elapsed_ms")));

        Map<String, Object> growth = (Map<String, Object>) data.get("growth");
        if (growth != null) {
            r.setGrowthJson(objectMapper.writeValueAsString(growth));
            r.setHealthScore(bd(growth.get("health_score")));
        }

        Map<String, Object> diag = (Map<String, Object>) data.get("diagnosis");
        if (diag != null) {
            Map<String, Object> sev = (Map<String, Object>) diag.get("severity");
            if (sev != null) {
                r.setSeverity(str(sev.get("level")));
                r.setSeverityCn(str(sev.get("level_cn")));
                r.setLesionRatio(bd(sev.get("ratio")));
            }
            Map<String, Object> primary = (Map<String, Object>) diag.get("primary");
            if (primary != null) {
                r.setDiseaseClass(str(primary.get("class")));
                r.setDiseaseCn(str(primary.get("name_cn")));
                r.setConfidence(bd(primary.get("confidence")));
            }
            Map<String, Object> dfc = (Map<String, Object>) diag.get("deficiency");
            if (dfc != null) {
                r.setDeficiencyKey(str(dfc.get("key")));
            }
            r.setConclusion(str(diag.get("health_conclusion")));
            Object plan = diag.get("plan");
            if (plan != null) {
                r.setPlanJson(objectMapper.writeValueAsString(plan));
            }
        }
        if (temp != null && !temp.isBlank()) {
            r.setEnvTemp(bd(temp));
        }
        if (humidity != null && !humidity.isBlank()) {
            r.setEnvHumidity(bd(humidity));
        }
        r.setCreatedAt(new Date());
        r.setDeleted(0);
        return r;
    }

    // ---------------------------------------------------------------- 元数据

    /** 模型清单：4 类作物、23 个病害类别及中文名 */
    @GetMapping("/models")
    @AuthAccess
    public Result models() {
        try {
            Map<String, Object> rb = restTemplate.exchange(url("/models"), HttpMethod.GET, null, MAP_TYPE).getBody();
            return Result.success(rb == null ? null : rb.get("data"));
        } catch (Exception e) {
            return Result.error("503", "诊断服务未启动或不可达");
        }
    }

    /** 完整知识库：每类病害的症状、发病条件、药剂、农事操作与预防 */
    @GetMapping("/knowledge")
    @AuthAccess
    public Result knowledge() {
        try {
            Map<String, Object> rb = restTemplate.exchange(url("/kb"), HttpMethod.GET, null, MAP_TYPE).getBody();
            return Result.success(rb == null ? null : rb.get("data"));
        } catch (Exception e) {
            return Result.error("503", "诊断服务未启动或不可达");
        }
    }

    // ---------------------------------------------------------------- 记录

    /** 历史诊断记录 */
    @GetMapping("/history")
    @AuthAccess
    public Result history(@RequestParam(value = "limit", defaultValue = "20") Integer limit,
                          @RequestParam(value = "crop", required = false) String crop) {
        LambdaQueryWrapper<DiagnosisRecord> qw = new LambdaQueryWrapper<>();
        if (crop != null && !crop.isBlank()) {
            qw.eq(DiagnosisRecord::getCrop, crop);
        }
        qw.orderByDesc(DiagnosisRecord::getId).last("LIMIT " + Math.max(1, Math.min(200, limit)));
        List<DiagnosisRecord> list = recordMapper.selectList(qw);
        return Result.success(list);
    }

    /** 诊断统计：结论分布、病害排名、平均健康指数 */
    @GetMapping("/stats")
    @AuthAccess
    public Result stats(@RequestParam(value = "days", defaultValue = "30") Integer days) {
        LambdaQueryWrapper<DiagnosisRecord> qw = new LambdaQueryWrapper<>();
        qw.ge(DiagnosisRecord::getCreatedAt, new Date(System.currentTimeMillis() - Math.max(1, days) * 86400000L));
        List<DiagnosisRecord> list = recordMapper.selectList(qw);

        Map<String, Integer> conclusions = new LinkedHashMap<>();
        Map<String, Integer> diseases = new LinkedHashMap<>();
        Map<String, Integer> crops = new LinkedHashMap<>();
        double scoreSum = 0;
        int scoreN = 0;

        for (DiagnosisRecord r : list) {
            inc(conclusions, r.getConclusion());
            inc(crops, r.getCropCn());
            if (r.getDiseaseCn() != null && !"健康".equals(r.getDiseaseCn())) {
                inc(diseases, r.getDiseaseCn());
            }
            if (r.getHealthScore() != null) {
                scoreSum += r.getHealthScore().doubleValue();
                scoreN++;
            }
        }

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("total", list.size());
        out.put("days", days);
        out.put("avgHealthScore", scoreN == 0 ? null : Math.round(scoreSum / scoreN * 10) / 10.0);
        out.put("conclusions", conclusions);
        out.put("crops", crops);
        out.put("diseaseTop", topN(diseases, 8));
        return Result.success(out);
    }

    // ---------------------------------------------------------------- 工具

    private static void inc(Map<String, Integer> m, String k) {
        if (k == null || k.isBlank()) {
            return;
        }
        m.merge(k, 1, Integer::sum);
    }

    private static List<Map<String, Object>> topN(Map<String, Integer> m, int n) {
        List<Map<String, Object>> l = new ArrayList<>();
        m.entrySet().stream()
                .sorted((a, b) -> b.getValue() - a.getValue())
                .limit(n)
                .forEach(e -> {
                    Map<String, Object> x = new LinkedHashMap<>();
                    x.put("name", e.getKey());
                    x.put("count", e.getValue());
                    l.add(x);
                });
        return l;
    }

    private static String str(Object o) {
        return o == null ? null : String.valueOf(o);
    }

    private static double dbl(Object o) {
        if (o == null) {
            return 0;
        }
        try {
            return Double.parseDouble(String.valueOf(o));
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private static BigDecimal bd(Object o) {
        if (o == null) {
            return null;
        }
        try {
            return new BigDecimal(String.valueOf(o));
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
