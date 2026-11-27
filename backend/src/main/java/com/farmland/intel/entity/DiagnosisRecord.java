package com.farmland.intel.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableLogic;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.io.Serializable;
import java.math.BigDecimal;
import java.util.Date;

/**
 * 作物诊断记录
 *
 * 一条记录对应一次"拍照 -> 诊断"的完整结果留存：
 * 病害判定、严重度、生长状态指标、缺素推断、防治措施方案、环境上下文。
 * 保留这些字段的目的是让每次诊断可回溯、可统计、可复现，而不是只返回一次结果就丢弃。
 */
@Data
@TableName("diagnosis_record")
public class DiagnosisRecord implements Serializable {

    private static final long serialVersionUID = 1L;

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    /** 作物 key：tomato / corn / rice / strawberry */
    private String crop;

    /** 作物中文名 */
    private String cropCn;

    /** 上传的原始文件名 */
    private String imageName;

    /** 模型类别名，如 Early Blight */
    private String diseaseClass;

    /** 病害中文名，如 早疫病 */
    private String diseaseCn;

    /** 置信度 0~1 */
    private BigDecimal confidence;

    /** 严重度：mild / moderate / severe / none */
    private String severity;

    /** 严重度中文 */
    private String severityCn;

    /** 病斑面积占叶片比例 */
    private BigDecimal lesionRatio;

    /** 叶片健康指数 0~100 */
    private BigDecimal healthScore;

    /** 生长状态原始指标 JSON（叶色占比、绿度指数等） */
    private String growthJson;

    /** 缺素 key：nitrogen / potassium / magnesium / iron / calcium / zinc */
    private String deficiencyKey;

    /** 结论：healthy / diseased / uncertain */
    private String conclusion;

    /** 防治措施方案 JSON（immediate / chemical / cultural / prevention） */
    private String planJson;

    /** 采集时温度 ℃ */
    private BigDecimal envTemp;

    /** 采集时相对湿度 % */
    private BigDecimal envHumidity;

    /** 诊断耗时 ms */
    private Integer elapsedMs;

    private Integer createdBy;

    private Date createdAt;

    @TableLogic
    private Integer deleted;
}
