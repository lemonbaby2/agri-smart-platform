package com.farmland.intel.controller;

import com.farmland.intel.common.Result;
import com.farmland.intel.component.WebSocketServer;
import com.farmland.intel.config.interceptor.AuthAccess;
import com.farmland.intel.entity.User;
import com.farmland.intel.service.FarmCommunityService;
import com.farmland.intel.utils.TokenUtils;
import jakarta.annotation.Resource;
import org.springframework.web.bind.annotation.*;

import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;

/**
 * 农友圈（AgriCircle）+ 农场实景孪生（Reality Twin）接口。
 *
 * 场景（360 环拍）：
 *   POST   /community/scene/save          保存/更新场景（含照片序列与热点）
 *   GET    /community/scene/list          scope=public|friends|mine|user&userId=
 *   GET    /community/scene/{id}          详情（公开或好友可见）
 *   GET    /community/scene/share/{code}  分享码进入
 *   POST   /community/scene/{id}/view     浏览数 +1
 *   DELETE /community/scene/{id}          删除自己的场景
 *
 * 心得：
 *   POST   /community/post/save           发布/编辑（内容、图片、话题、关联场景、可见范围）
 *   GET    /community/feed                scope=public|friends|mine&tag=&page=&size=
 *   POST   /community/post/{id}/like      点赞/取消
 *   POST   /community/post/{id}/comment   评论
 *   GET    /community/post/{id}/comments  评论列表
 *   DELETE /community/post/{id}           删除
 *
 * 其他：
 *   GET    /community/user/{userId}       个人主页（Ta 的场景 + 心得）
 *   GET    /community/stats               平台协作数据（答辩大屏可用）
 */
@RestController
@RequestMapping("/community")
public class FarmCommunityController {

    @Resource
    private FarmCommunityService service;

    private User me() {
        return TokenUtils.getCurrentUser();
    }

    // ------------------------------------------------------------ 场景

    @PostMapping("/scene/save")
    public Result saveScene(@RequestBody Map<String, Object> body) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        try {
            Map<String, Object> data = service.saveScene(u.getId(), body);
            return Result.success(data, "场景已保存");
        } catch (IllegalStateException e) {
            return Result.error("403", e.getMessage());
        } catch (IllegalArgumentException e) {
            return Result.error("400", e.getMessage());
        } catch (Exception e) {
            return Result.error("500", "保存失败：" + e.getMessage());
        }
    }

    @GetMapping("/scene/list")
    public Result listScenes(@RequestParam(defaultValue = "public") String scope,
                             @RequestParam(required = false) Integer userId) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        List<Map<String, Object>> list = service.listScenes(u.getId(), scope, userId);
        return Result.success(list);
    }

    @GetMapping("/scene/{id}")
    public Result sceneDetail(@PathVariable Integer id) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        Map<String, Object> scene = service.sceneDetail(id, u.getId(), null);
        if (scene == null) return Result.error("404", "场景不存在或无权查看");
        return Result.success(scene);
    }

    @GetMapping("/scene/share/{shareCode}")
    public Result sceneByShare(@PathVariable String shareCode) {
        User u = me();
        Map<String, Object> scene = service.sceneDetail(null, u == null ? null : u.getId(), shareCode);
        if (scene == null) return Result.error("404", "分享码无效或场景已下线");
        return Result.success(scene);
    }

    @PostMapping("/scene/{id}/view")
    public Result viewScene(@PathVariable Integer id) {
        service.incView(id);
        return Result.success();
    }

    @DeleteMapping("/scene/{id}")
    public Result deleteScene(@PathVariable Integer id) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        try {
            service.deleteScene(id, u.getId());
            return Result.success();
        } catch (IllegalStateException e) {
            return Result.error("403", e.getMessage());
        } catch (Exception e) {
            return Result.error("500", "删除失败：" + e.getMessage());
        }
    }

    // ------------------------------------------------------------ 心得

    @PostMapping("/post/save")
    public Result savePost(@RequestBody Map<String, Object> body) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        try {
            return Result.success(service.savePost(u.getId(), body), "已发布");
        } catch (IllegalStateException e) {
            return Result.error("403", e.getMessage());
        } catch (IllegalArgumentException e) {
            return Result.error("400", e.getMessage());
        } catch (Exception e) {
            return Result.error("500", "发布失败：" + e.getMessage());
        }
    }

    @GetMapping("/feed")
    public Result feed(@RequestParam(defaultValue = "public") String scope,
                       @RequestParam(required = false) String tag,
                       @RequestParam(defaultValue = "1") Integer page,
                       @RequestParam(defaultValue = "10") Integer size) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        return Result.success(service.feed(u.getId(), scope, tag, page, size));
    }

    @PostMapping("/post/{id}/like")
    public Result like(@PathVariable Integer id) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        return Result.success(service.toggleLike(id, u.getId()));
    }

    @PostMapping("/post/{id}/comment")
    public Result comment(@PathVariable Integer id, @RequestBody Map<String, Object> body) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        try {
            Object c = body == null ? null : body.get("content");
            return Result.success(service.addComment(id, u.getId(), c == null ? null : String.valueOf(c)), "评论成功");
        } catch (IllegalArgumentException e) {
            return Result.error("400", e.getMessage());
        }
    }

    @GetMapping("/post/{id}/comments")
    public Result comments(@PathVariable Integer id) {
        if (me() == null) return Result.error("401", "未登录");
        return Result.success(service.comments(id));
    }

    @DeleteMapping("/post/{id}")
    public Result deletePost(@PathVariable Integer id) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        try {
            service.deletePost(id, u.getId());
            return Result.success();
        } catch (IllegalStateException e) {
            return Result.error("403", e.getMessage());
        }
    }

    // ------------------------------------------------------------ 其他

    @GetMapping("/user/{userId}")
    public Result userHome(@PathVariable Integer userId) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        Map<String, Object> data = service.userHome(userId, u.getId());
        if (data.get("user") == null) return Result.error("404", "用户不存在");
        return Result.success(data);
    }

    // ------------------------------------------------------------ 在线看板

    /** web/app 心跳：客户端每 20 秒调用一次 */
    @PostMapping("/presence/heartbeat")
    public Result heartbeat(@RequestBody(required = false) Map<String, Object> body) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        Map<String, Object> b = body == null ? new HashMap<>() : body;
        service.heartbeat(u.getId(), String.valueOf(b.getOrDefault("page", "")),
                String.valueOf(b.getOrDefault("client", "web")));
        return Result.success(true);
    }

    /** 农户在线看板：每个农户的好友数 + 在线状态（登录可见） */
    @GetMapping("/presence/farmers")
    public Result farmers(@RequestParam(required = false) String keyword) {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        return Result.success(service.farmerOverview(u.getId(), keyword,
                new HashSet<>(WebSocketServer.userOnlineIds.values())));
    }

    /** 聚合数字：Qt 标题栏用，不含任何用户信息 */
    @AuthAccess
    @GetMapping("/presence/public")
    public Result publicOverview() {
        return Result.success(service.publicOverview(
                new HashSet<>(WebSocketServer.userOnlineIds.values())));
    }

    @GetMapping("/stats")
    public Result stats() {
        User u = me();
        if (u == null) return Result.error("401", "未登录");
        Map<String, Object> data = service.stats();
        data.put("myFriendCount", service.friendIds(u.getId()).size());
        return Result.success(data);
    }

    /** 兼容前端偶尔传 JSON 字符串的旧写法 */
    @PostMapping("/post/save-raw")
    public Result savePostRaw(@RequestBody String body) {
        Map<String, Object> m = new HashMap<>();
        m.put("content", body);
        return savePost(m);
    }
}
