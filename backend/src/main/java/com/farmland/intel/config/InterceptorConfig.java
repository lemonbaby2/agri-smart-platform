package com.farmland.intel.config;

import com.farmland.intel.config.interceptor.JwtInterceptor;
import org.springframework.context.annotation.Configuration;
import org.springframework.lang.NonNull;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import jakarta.annotation.Resource;

@Configuration
public class InterceptorConfig implements WebMvcConfigurer {

    @Resource
    private JwtInterceptor jwtInterceptor;

    @Override
    public void addInterceptors(@NonNull InterceptorRegistry registry) {
        registry.addInterceptor(jwtInterceptor)
                .addPathPatterns("/**")
                // 用户认证相关（必须公开）
                .excludePathPatterns("/user/login", "/user/register", "/user/reset")
                // Swagger文档
                .excludePathPatterns("/swagger**/**", "/webjars/**", "/v3/**", "/doc.html")
                // 健康检查（运维需要，仅开放 /health，actuator 其他端点需认证）
                .excludePathPatterns("/health")
                // 前端页面与静态资源：安装包内前端由本服务同源托管，
                // 静态文件与页面入口不应要求登录，否则浏览器直接 401、白屏。
                // 页面统一在 /app/ 子路径下（见 SpaForwardController），
                // 与 /inventory、/notice 等同名接口天然隔离。
                .excludePathPatterns(
                        "/", "/app", "/app/", "/app/**",
                        "/index.html", "/guangdong-evidence.html", "/favicon.ico", "/manifest.json", "/robots.txt",
                        "/static/**", "/assets/**", "/css/**", "/js/**", "/img/**",
                        "/images/**", "/fonts/**", "/models/**", "/textures/**",
                        "/guangdong/**", "/tinymce/**", "/media/**",
                        "/*.js", "/*.css", "/*.map", "/*.png", "/*.jpg", "/*.jpeg",
                        "/*.gif", "/*.svg", "/*.ico", "/*.webp", "/*.woff", "/*.woff2",
                        "/*.ttf", "/*.eot"
                )
                .excludePathPatterns("/error");
        // 注意：所有业务接口（inventory、purchase、sales、aether、api/chat等）现在都需要登录认证
        // 如果某些接口需要公开访问，请在对应的 Controller 方法上添加 @AuthAccess 注解
    }
}
