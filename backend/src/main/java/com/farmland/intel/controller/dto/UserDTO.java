package com.farmland.intel.controller.dto;

import com.farmland.intel.entity.Menu;
import lombok.Data;

import java.util.List;

/**
 * 接受前端登录请求的参数
 */
@Data
public class UserDTO {
    private Integer id;
    private String username;
    private String password;
    private String nickname;
    private String avatarUrl;
    private String token;
    private String role;
    private List<Menu> menus;
    /** 帮帮农ID（6位）。登录返回后前端才能直接展示与分享，不然农友圈「我的 ID」是空的 */
    private String uid;
    /** 地址：农友圈发布心得/采集场景时自动带出所在地 */
    private String address;
    private String email;
    private String phone;
}
