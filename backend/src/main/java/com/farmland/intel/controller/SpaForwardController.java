package com.farmland.intel.controller;

import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.GetMapping;

/**
 * 单页应用（SPA）路由回退。
 *
 * 部署形态：安装包内前端构建产物放在 classpath:/static/，由本服务同源托管。
 * 前端用 Vue Router 的 history 模式，并整体挂在 /app/ 子路径下
 * （见前端 .env.production 的 VUE_APP_SPA_BASE）。
 *
 * 为什么必须用子路径：
 *   后端存在 /inventory、/notice、/role、/sales 等大量"类级根 GET"接口，
 *   与前端页面路由完全同名。若前端也放在根路径，用户刷新页面时会被 API 抢走，
 *   拿到的是一段 JSON 而不是页面。挂到 /app/ 后两者互不干扰。
 *
 * 行为：/app 与 /app/** 一律转发 index.html，交给前端路由解析；
 * 根路径 / 重定向到 /app/，用户从 http://localhost:9090 进入即可。
 */
@Controller
public class SpaForwardController {

    /** 根路径跳转到前端入口，安装后用户只需记住一个地址 */
    @GetMapping("/")
    public String index() {
        return "redirect:/app/";
    }

    @GetMapping({"/app", "/app/"})
    public String appRoot() {
        return "forward:/index.html";
    }

    /** 前端深层路由（/app/crop-diagnosis 等）刷新回退 */
    @GetMapping("/app/**")
    public String appDeep() {
        return "forward:/index.html";
    }
}
