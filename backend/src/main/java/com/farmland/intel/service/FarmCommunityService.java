package com.farmland.intel.service;

import com.farmland.intel.entity.User;
import com.farmland.intel.mapper.UserMapper;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.Resource;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.*;
import java.util.stream.Collectors;

/**
 * 农友圈 + 农场实景孪生 业务服务。
 *
 * 设计原则：
 * 1) 全部走 JdbcTemplate + 启动时 CREATE TABLE IF NOT EXISTS，安装包/云主机首次启动即可用，
 *    不需要用户手工执行 SQL（与 BleFieldService 的建表范式保持一致）。
 * 2) 查询结果直接以 camelCase 别名返回 Map，前端零转换。
 * 3) 好友可见性统一走 friendship 表（双向存储），越权一律返回空而不是 500。
 */
@Service
@Slf4j
public class FarmCommunityService {

    @Resource
    private JdbcTemplate jdbc;

    @Resource
    private UserMapper userMapper;

    /** 场景/帖子里的图片统一存相对路径，换域名不用改库 */
    private static final int MAX_SCENE_PHOTOS = 24;
    private static final int MAX_FEED_SIZE = 30;

    // ---------------------------------------------------------------- schema

    @PostConstruct
    public void initSchema() {
        try {
            // 好友关系表：库内此前只有 friend_request（申请），缺 friendship（关系），
            // 导致「添加好友」直接抛 SQL 异常。这里补建。
            jdbc.execute("CREATE TABLE IF NOT EXISTS friendship (" +
                    "id INT AUTO_INCREMENT PRIMARY KEY," +
                    "user_id INT NOT NULL," +
                    "friend_id INT NOT NULL," +
                    "create_time DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "UNIQUE KEY uk_friend_pair (user_id, friend_id)," +
                    "KEY idx_user (user_id)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS farm_scene (" +
                    "id INT AUTO_INCREMENT PRIMARY KEY," +
                    "user_id INT NOT NULL," +
                    "title VARCHAR(120) NOT NULL," +
                    "location VARCHAR(200) DEFAULT NULL," +
                    "crop VARCHAR(80) DEFAULT NULL," +
                    "description VARCHAR(1000) DEFAULT NULL," +
                    "cover_url VARCHAR(500) DEFAULT NULL," +
                    "photo_count INT DEFAULT 0," +
                    "view_count INT DEFAULT 0," +
                    "like_count INT DEFAULT 0," +
                    "is_public TINYINT DEFAULT 1," +
                    "share_code VARCHAR(24) DEFAULT NULL," +
                    "create_time DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP," +
                    "KEY idx_user (user_id), KEY idx_public (is_public), UNIQUE KEY uk_share (share_code)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS farm_scene_photo (" +
                    "id INT AUTO_INCREMENT PRIMARY KEY," +
                    "scene_id INT NOT NULL," +
                    "url VARCHAR(500) NOT NULL," +
                    "seq INT DEFAULT 0," +
                    "angle_deg INT DEFAULT 0," +
                    "caption VARCHAR(200) DEFAULT NULL," +
                    "hotspot_label VARCHAR(80) DEFAULT NULL," +
                    "hotspot_note VARCHAR(300) DEFAULT NULL," +
                    "KEY idx_scene (scene_id)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS agri_post (" +
                    "id INT AUTO_INCREMENT PRIMARY KEY," +
                    "user_id INT NOT NULL," +
                    "content TEXT," +
                    "images VARCHAR(2000) DEFAULT NULL," +
                    "tags VARCHAR(300) DEFAULT NULL," +
                    "scene_id INT DEFAULT NULL," +
                    "farm_id INT DEFAULT NULL," +
                    "visibility TINYINT DEFAULT 1," +
                    "like_count INT DEFAULT 0," +
                    "comment_count INT DEFAULT 0," +
                    "create_time DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "KEY idx_user (user_id), KEY idx_vis (visibility), KEY idx_time (create_time)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS agri_post_like (" +
                    "id INT AUTO_INCREMENT PRIMARY KEY," +
                    "post_id INT NOT NULL," +
                    "user_id INT NOT NULL," +
                    "create_time DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "UNIQUE KEY uk_like (post_id, user_id)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            jdbc.execute("CREATE TABLE IF NOT EXISTS agri_post_comment (" +
                    "id INT AUTO_INCREMENT PRIMARY KEY," +
                    "post_id INT NOT NULL," +
                    "user_id INT NOT NULL," +
                    "content VARCHAR(500) NOT NULL," +
                    "create_time DATETIME DEFAULT CURRENT_TIMESTAMP," +
                    "KEY idx_post (post_id)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            // 在线心跳表：web / app 每 20 秒上报一次，看板按 90 秒窗口判在线
            jdbc.execute("CREATE TABLE IF NOT EXISTS user_presence (" +
                    "user_id INT NOT NULL PRIMARY KEY," +
                    "last_seen DATETIME NOT NULL," +
                    "page VARCHAR(160) DEFAULT NULL," +
                    "client VARCHAR(24) DEFAULT NULL," +
                    "KEY idx_last_seen (last_seen)" +
                    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4");

            log.info("[农友圈] 数据表检查完成：friendship / farm_scene / farm_scene_photo / agri_post / agri_post_like / agri_post_comment / user_presence");
        } catch (Exception e) {
            log.error("[农友圈] 初始化数据表失败：{}", e.getMessage());
        }
    }

    // ---------------------------------------------------------------- helpers

    public List<Integer> friendIds(Integer userId) {
        if (userId == null) return new ArrayList<>();
        return jdbc.queryForList("SELECT friend_id FROM friendship WHERE user_id = ?", Integer.class, userId);
    }

    private String inClause(int n) {
        return String.join(",", Collections.nCopies(n, "?"));
    }

    private static String str(Map<String, Object> m, String k) {
        Object v = m == null ? null : m.get(k);
        return v == null ? null : String.valueOf(v);
    }

    private static Integer intVal(Map<String, Object> m, String k, Integer dft) {
        Object v = m == null ? null : m.get(k);
        if (v == null) return dft;
        try {
            return Integer.valueOf(String.valueOf(v));
        } catch (Exception e) {
            return dft;
        }
    }

    private String newShareCode() {
        String alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
        Random r = new Random();
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < 8; i++) sb.append(alphabet.charAt(r.nextInt(alphabet.length())));
        return sb.toString();
    }

    private Map<String, Object> authorOf(Integer userId) {
        Map<String, Object> m = new HashMap<>();
        if (userId == null) {
            m.put("userId", null);
            m.put("nickname", "未知用户");
            return m;
        }
        User u = userMapper.selectById(userId);
        m.put("userId", userId);
        if (u == null) {
            m.put("nickname", "已注销用户");
            return m;
        }
        m.put("nickname", u.getNickname() != null ? u.getNickname() : u.getUsername());
        m.put("username", u.getUsername());
        m.put("avatarUrl", u.getAvatarUrl());
        m.put("uid", u.getUid());
        m.put("role", u.getRole());
        m.put("address", u.getAddress());
        return m;
    }

    // ---------------------------------------------------------------- 实景孪生场景

    private static final String SCENE_COLS =
            "s.id AS id, s.user_id AS userId, s.title AS title, s.location AS location, " +
            "s.crop AS crop, s.description AS description, s.cover_url AS coverUrl, " +
            "s.photo_count AS photoCount, s.view_count AS viewCount, s.like_count AS likeCount, " +
            "s.is_public AS isPublic, s.share_code AS shareCode, " +
            "DATE_FORMAT(s.create_time,'%Y-%m-%d %H:%i') AS createTime, " +
            "DATE_FORMAT(s.update_time,'%Y-%m-%d %H:%i') AS updateTime";

    /** 保存/更新场景（含照片序列）。photos 里每项：url, caption, angleDeg, hotspotLabel, hotspotNote */
    @Transactional
    public Map<String, Object> saveScene(Integer userId, Map<String, Object> body) {
        Integer id = intVal(body, "id", null);
        String title = str(body, "title");
        if (title == null || title.trim().isEmpty()) title = "我的农场全景";
        String location = str(body, "location");
        String crop = str(body, "crop");
        String description = str(body, "description");
        Boolean isPublic = body.get("isPublic") == null || Boolean.parseBoolean(String.valueOf(body.get("isPublic")));
        List<Map<String, Object>> photos = new ArrayList<>();
        Object rawPhotos = body.get("photos");
        if (rawPhotos instanceof List) {
            for (Object o : (List<?>) rawPhotos) {
                if (o instanceof Map) {
                    @SuppressWarnings("unchecked")
                    Map<String, Object> pm = (Map<String, Object>) o;
                    if (str(pm, "url") != null && !str(pm, "url").trim().isEmpty()) photos.add(pm);
                }
            }
        }
        if (photos.size() > MAX_SCENE_PHOTOS) photos = photos.subList(0, MAX_SCENE_PHOTOS);
        if (photos.isEmpty()) throw new IllegalArgumentException("至少需要一张环拍照片");

        String cover = str(body, "coverUrl");
        if (cover == null || cover.isEmpty()) cover = str(photos.get(0), "url");

        if (id == null) {
            String shareCode;
            do {
                shareCode = newShareCode();
            } while (!jdbc.queryForList("SELECT id FROM farm_scene WHERE share_code = ?", Integer.class, shareCode).isEmpty());
            jdbc.update("INSERT INTO farm_scene(user_id,title,location,crop,description,cover_url,photo_count,is_public,share_code) " +
                            "VALUES(?,?,?,?,?,?,?,?,?)",
                    userId, title, location, crop, description, cover, photos.size(), isPublic ? 1 : 0, shareCode);
            id = jdbc.queryForObject("SELECT LAST_INSERT_ID()", Integer.class);
        } else {
            assertSceneOwner(id, userId);
            jdbc.update("UPDATE farm_scene SET title=?,location=?,crop=?,description=?,cover_url=?,photo_count=?,is_public=? WHERE id=?",
                    title, location, crop, description, cover, photos.size(), isPublic ? 1 : 0, id);
            jdbc.update("DELETE FROM farm_scene_photo WHERE scene_id = ?", id);
        }

        int seq = 0;
        for (Map<String, Object> p : photos) {
            int angle = intVal(p, "angleDeg", seq * (360 / Math.max(photos.size(), 1)));
            jdbc.update("INSERT INTO farm_scene_photo(scene_id,url,seq,angle_deg,caption,hotspot_label,hotspot_note) VALUES(?,?,?,?,?,?,?)",
                    id, str(p, "url"), seq, angle, str(p, "caption"), str(p, "hotspotLabel"), str(p, "hotspotNote"));
            seq++;
        }

        Map<String, Object> out = new HashMap<>();
        out.put("id", id);
        out.put("shareCode", jdbc.queryForObject("SELECT share_code FROM farm_scene WHERE id = ?", String.class, id));
        return out;
    }

    private Map<String, Object> sceneRow(Integer id) {
        List<Map<String, Object>> rows = jdbc.queryForList("SELECT " + SCENE_COLS + " FROM farm_scene s WHERE s.id = ?", id);
        return rows.isEmpty() ? null : rows.get(0);
    }

    private void assertSceneOwner(Integer sceneId, Integer userId) {
        List<Map<String, Object>> rows = jdbc.queryForList("SELECT user_id FROM farm_scene WHERE id = ?", sceneId);
        if (rows.isEmpty()) throw new IllegalArgumentException("场景不存在");
        Integer owner = intVal(rows.get(0), "user_id", null);
        if (owner == null || !owner.equals(userId)) throw new IllegalStateException("无权操作该场景");
    }

    private boolean canSee(Integer ownerId, Integer viewerId, boolean isPublic) {
        if (viewerId == null) return isPublic;
        if (ownerId != null && ownerId.equals(viewerId)) return true;
        if (isPublic) return true;
        return friendIds(viewerId).contains(ownerId);
    }

    public List<Map<String, Object>> listScenes(Integer viewerId, String scope, Integer targetUserId) {
        String in = "";
        List<Object> args = new ArrayList<>();
        String where;
        if ("mine".equals(scope)) {
            where = "s.user_id = ?";
            args.add(viewerId);
        } else if ("friends".equals(scope)) {
            List<Integer> fids = new ArrayList<>(friendIds(viewerId));
            fids.add(viewerId);
            where = "s.user_id IN (" + inClause(fids.size()) + ")";
            args.addAll(fids);
        } else if (targetUserId != null) {
            List<Integer> fids = friendIds(viewerId);
            if (fids.contains(targetUserId) || targetUserId.equals(viewerId)) {
                where = "s.user_id = ?";
                args.add(targetUserId);
            } else {
                where = "s.user_id = ? AND s.is_public = 1";
                args.add(targetUserId);
            }
        } else {
            where = "s.is_public = 1";
        }

        List<Map<String, Object>> list = jdbc.queryForList(
                "SELECT " + SCENE_COLS + " FROM farm_scene s WHERE " + where + " ORDER BY s.update_time DESC LIMIT 60",
                args.toArray());

        if (list.isEmpty()) return list;

        List<Integer> ids = list.stream().map(m -> intVal(m, "id", 0)).collect(Collectors.toList());
        String q = "SELECT scene_id AS sceneId, url, seq, angle_deg AS angleDeg, caption, hotspot_label AS hotspotLabel, " +
                "hotspot_note AS hotspotNote FROM farm_scene_photo WHERE scene_id IN (" + inClause(ids.size()) + ") ORDER BY seq ASC";
        List<Map<String, Object>> photos = jdbc.queryForList(q, ids.toArray());
        Map<Integer, List<Map<String, Object>>> byScene = new HashMap<>();
        for (Map<String, Object> p : photos) {
            byScene.computeIfAbsent(intVal(p, "sceneId", 0), k -> new ArrayList<>()).add(p);
        }
        for (Map<String, Object> s : list) {
            Integer sid = intVal(s, "id", 0);
            s.put("photos", byScene.getOrDefault(sid, new ArrayList<>()));
            s.put("author", authorOf(intVal(s, "userId", null)));
        }
        return list;
    }

    public Map<String, Object> sceneDetail(Integer sceneId, Integer viewerId, String shareCode) {
        Map<String, Object> scene = sceneRow(sceneId);
        if (scene == null && shareCode != null) {
            List<Map<String, Object>> rows = jdbc.queryForList(
                    "SELECT " + SCENE_COLS + " FROM farm_scene s WHERE s.share_code = ?", shareCode);
            if (!rows.isEmpty()) scene = rows.get(0);
        }
        if (scene == null) return null;
        Integer owner = intVal(scene, "userId", null);
        boolean isPublic = intVal(scene, "isPublic", 1) == 1;
        if (!canSee(owner, viewerId, isPublic)) return null;

        Integer sid = intVal(scene, "id", null);
        scene.put("photos", jdbc.queryForList(
                "SELECT id, scene_id AS sceneId, url, seq, angle_deg AS angleDeg, caption, " +
                        "hotspot_label AS hotspotLabel, hotspot_note AS hotspotNote " +
                        "FROM farm_scene_photo WHERE scene_id = ? ORDER BY seq ASC", sid));
        scene.put("author", authorOf(owner));
        scene.put("isOwner", owner != null && owner.equals(viewerId));
        // 该场景被哪些心得引用（形成「场景 - 心得」双向链接）
        scene.put("relatedPosts", jdbc.queryForList(
                "SELECT p.id AS id, p.content AS content, DATE_FORMAT(p.create_time,'%Y-%m-%d %H:%i') AS createTime " +
                        "FROM agri_post p WHERE p.scene_id = ? AND (p.visibility = 1 OR p.user_id = ?) ORDER BY p.id DESC LIMIT 5",
                sid, viewerId));
        return scene;
    }

    public void incView(Integer sceneId) {
        jdbc.update("UPDATE farm_scene SET view_count = view_count + 1 WHERE id = ?", sceneId);
    }

    public boolean deleteScene(Integer sceneId, Integer userId) {
        assertSceneOwner(sceneId, userId);
        jdbc.update("DELETE FROM farm_scene_photo WHERE scene_id = ?", sceneId);
        jdbc.update("DELETE FROM farm_scene WHERE id = ?", sceneId);
        jdbc.update("UPDATE agri_post SET scene_id = NULL WHERE scene_id = ?", sceneId);
        return true;
    }

    // ---------------------------------------------------------------- 心得动态

    private static final String POST_COLS =
            "p.id AS id, p.user_id AS userId, p.content AS content, p.images AS images, p.tags AS tags, " +
            "p.scene_id AS sceneId, p.farm_id AS farmId, p.visibility AS visibility, " +
            "p.like_count AS likeCount, p.comment_count AS commentCount, " +
            "DATE_FORMAT(p.create_time,'%Y-%m-%d %H:%i') AS createTime";

    @Transactional
    public Map<String, Object> savePost(Integer userId, Map<String, Object> body) {
        Integer id = intVal(body, "id", null);
        String content = str(body, "content");
        String tags = str(body, "tags");
        Integer sceneId = intVal(body, "sceneId", null);
        Integer farmId = intVal(body, "farmId", null);
        Integer visibility = intVal(body, "visibility", 1);
        if (visibility == null || visibility < 1 || visibility > 3) visibility = 1;

        StringBuilder imgs = new StringBuilder();
        Object rawImages = body.get("images");
        if (rawImages instanceof List) {
            for (Object o : (List<?>) rawImages) {
                if (o == null) continue;
                String u = String.valueOf(o);
                if (u.isEmpty()) continue;
                if (imgs.length() > 0) imgs.append(",");
                imgs.append(u);
                if (imgs.length() > 1900) break;
            }
        }
        if ((content == null || content.trim().isEmpty()) && imgs.length() == 0) {
            throw new IllegalArgumentException("写点内容或配一张图再发布");
        }
        if (content != null && content.length() > 2000) content = content.substring(0, 2000);

        if (id == null) {
            jdbc.update("INSERT INTO agri_post(user_id,content,images,tags,scene_id,farm_id,visibility) VALUES(?,?,?,?,?,?,?)",
                    userId, content, imgs.toString(), tags, sceneId, farmId, visibility);
            id = jdbc.queryForObject("SELECT LAST_INSERT_ID()", Integer.class);
        } else {
            List<Map<String, Object>> rows = jdbc.queryForList("SELECT user_id FROM agri_post WHERE id = ?", id);
            if (rows.isEmpty()) throw new IllegalArgumentException("心得不存在");
            if (!userId.equals(intVal(rows.get(0), "user_id", null))) throw new IllegalStateException("无权编辑该心得");
            jdbc.update("UPDATE agri_post SET content=?,images=?,tags=?,scene_id=?,farm_id=?,visibility=? WHERE id=?",
                    content, imgs.toString(), tags, sceneId, farmId, visibility, id);
        }
        Map<String, Object> out = new HashMap<>();
        out.put("id", id);
        return out;
    }

    public List<Map<String, Object>> feed(Integer viewerId, String scope, String tag, Integer page, Integer size) {
        int p = page == null || page < 1 ? 1 : page;
        int s = size == null || size < 1 ? 10 : Math.min(size, MAX_FEED_SIZE);
        List<Integer> fids = new ArrayList<>(friendIds(viewerId));

        StringBuilder where = new StringBuilder();
        List<Object> args = new ArrayList<>();
        if ("mine".equals(scope)) {
            where.append("p.user_id = ?");
            args.add(viewerId);
        } else if ("friends".equals(scope)) {
            List<Integer> ids = new ArrayList<>(fids);
            ids.add(viewerId);
            where.append("p.visibility IN (1,2) AND p.user_id IN (").append(inClause(ids.size())).append(")");
            args.addAll(ids);
        } else {
            where.append("p.visibility = 1");
        }
        if (tag != null && !tag.trim().isEmpty()) {
            where.append(" AND p.tags LIKE ?");
            args.add("%" + tag.trim() + "%");
        }

        args.add(s);
        args.add((p - 1) * s);
        List<Map<String, Object>> list = jdbc.queryForList(
                "SELECT " + POST_COLS + " FROM agri_post p WHERE " + where +
                        " ORDER BY p.id DESC LIMIT ? OFFSET ?", args.toArray());

        for (Map<String, Object> row : list) {
            Integer postId = intVal(row, "id", 0);
            row.put("author", authorOf(intVal(row, "userId", null)));
            String images = str(row, "images");
            List<String> imgList = new ArrayList<>();
            if (images != null && !images.isEmpty()) {
                for (String u : images.split(",")) if (!u.trim().isEmpty()) imgList.add(u.trim());
            }
            row.put("imageList", imgList);
            row.put("liked", !jdbc.queryForList(
                    "SELECT id FROM agri_post_like WHERE post_id = ? AND user_id = ?", postId, viewerId).isEmpty());
            Integer sceneId = intVal(row, "sceneId", null);
            if (sceneId != null) {
                List<Map<String, Object>> sc = jdbc.queryForList(
                        "SELECT id, title, cover_url AS coverUrl, location, photo_count AS photoCount, share_code AS shareCode " +
                                "FROM farm_scene WHERE id = ?", sceneId);
                row.put("scene", sc.isEmpty() ? null : sc.get(0));
            } else {
                row.put("scene", null);
            }
        }
        return list;
    }

    @Transactional
    public Map<String, Object> toggleLike(Integer postId, Integer userId) {
        List<Map<String, Object>> rows = jdbc.queryForList("SELECT id FROM agri_post_like WHERE post_id = ? AND user_id = ?", postId, userId);
        boolean likedNow;
        if (rows.isEmpty()) {
            try {
                jdbc.update("INSERT INTO agri_post_like(post_id,user_id) VALUES(?,?)", postId, userId);
            } catch (DuplicateKeyException ignore) {
                // 并发点赞，忽略
            }
            jdbc.update("UPDATE agri_post SET like_count = like_count + 1 WHERE id = ?", postId);
            likedNow = true;
        } else {
            jdbc.update("DELETE FROM agri_post_like WHERE post_id = ? AND user_id = ?", postId, userId);
            jdbc.update("UPDATE agri_post SET like_count = GREATEST(like_count - 1, 0) WHERE id = ?", postId);
            likedNow = false;
        }
        Integer count = jdbc.queryForObject("SELECT like_count FROM agri_post WHERE id = ?", Integer.class, postId);
        Map<String, Object> out = new HashMap<>();
        out.put("liked", likedNow);
        out.put("likeCount", count == null ? 0 : count);
        return out;
    }

    public Map<String, Object> addComment(Integer postId, Integer userId, String content) {
        if (content == null || content.trim().isEmpty()) throw new IllegalArgumentException("评论不能为空");
        String c = content.trim();
        if (c.length() > 500) c = c.substring(0, 500);
        jdbc.update("INSERT INTO agri_post_comment(post_id,user_id,content) VALUES(?,?,?)", postId, userId, c);
        jdbc.update("UPDATE agri_post SET comment_count = comment_count + 1 WHERE id = ?", postId);
        Integer cid = jdbc.queryForObject("SELECT LAST_INSERT_ID()", Integer.class);
        Map<String, Object> out = new HashMap<>();
        out.put("id", cid);
        out.put("content", c);
        out.put("author", authorOf(userId));
        out.put("createTime", new java.text.SimpleDateFormat("yyyy-MM-dd HH:mm").format(new Date()));
        return out;
    }

    public List<Map<String, Object>> comments(Integer postId) {
        List<Map<String, Object>> list = jdbc.queryForList(
                "SELECT id, post_id AS postId, user_id AS userId, content, " +
                        "DATE_FORMAT(create_time,'%Y-%m-%d %H:%i') AS createTime " +
                        "FROM agri_post_comment WHERE post_id = ? ORDER BY id ASC LIMIT 200", postId);
        for (Map<String, Object> c : list) c.put("author", authorOf(intVal(c, "userId", null)));
        return list;
    }

    public void deletePost(Integer postId, Integer userId) {
        List<Map<String, Object>> rows = jdbc.queryForList("SELECT user_id FROM agri_post WHERE id = ?", postId);
        if (rows.isEmpty()) return;
        Integer owner = intVal(rows.get(0), "user_id", null);
        User me = userMapper.selectById(userId);
        boolean admin = me != null && "ROLE_ADMIN".equals(me.getRole());
        if (!userId.equals(owner) && !admin) throw new IllegalStateException("无权删除该心得");
        jdbc.update("DELETE FROM agri_post_comment WHERE post_id = ?", postId);
        jdbc.update("DELETE FROM agri_post_like WHERE post_id = ?", postId);
        jdbc.update("DELETE FROM agri_post WHERE id = ?", postId);
    }

    // ---------------------------------------------------------------- 个人主页 / 统计

    public Map<String, Object> userHome(Integer targetUserId, Integer viewerId) {
        Map<String, Object> out = new LinkedHashMap<>();
        Map<String, Object> author = authorOf(targetUserId);
        out.put("user", author);
        boolean self = targetUserId != null && targetUserId.equals(viewerId);
        boolean friend = targetUserId != null && friendIds(viewerId).contains(targetUserId);
        out.put("isSelf", self);
        out.put("isFriend", friend);

        List<Map<String, Object>> scenes = listScenes(viewerId, "user", targetUserId);
        out.put("scenes", scenes);

        List<Object> args = new ArrayList<>();
        String where = "p.user_id = ? AND " + (self || friend ? "p.visibility IN (1,2)" : "p.visibility = 1");
        args.add(targetUserId);
        List<Map<String, Object>> posts = jdbc.queryForList(
                "SELECT " + POST_COLS + " FROM agri_post p WHERE " + where + " ORDER BY p.id DESC LIMIT 30", args.toArray());
        for (Map<String, Object> row : posts) {
            row.put("author", author);
            String images = str(row, "images");
            List<String> imgList = new ArrayList<>();
            if (images != null && !images.isEmpty()) {
                for (String u : images.split(",")) if (!u.trim().isEmpty()) imgList.add(u.trim());
            }
            row.put("imageList", imgList);
            row.put("liked", false);
        }
        out.put("posts", posts);
        out.put("postCount", posts.size());
        out.put("sceneCount", scenes.size());
        return out;
    }

    // ---------------------------------------------------------------- 在线看板

    /** web/app 心跳上报。前端每 20 秒一次，看板以 90 秒窗口判在线。 */
    public void heartbeat(Integer userId, String page, String client) {
        if (userId == null) return;
        jdbc.update("INSERT INTO user_presence (user_id, last_seen, page, client) VALUES (?, NOW(), ?, ?) " +
                        "ON DUPLICATE KEY UPDATE last_seen = NOW(), page = VALUES(page), client = VALUES(client)",
                userId, page == null ? "" : page.substring(0, Math.min(page.length(), 160)),
                client == null ? "web" : client.substring(0, Math.min(client.length(), 24)));
    }

    /** 不需要登录的聚合数字，给 Qt 标题栏 / 答辩大屏用，不暴露任何用户信息。 */
    public Map<String, Object> publicOverview(Set<Integer> wsOnlineIds) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("totalUsers", jdbc.queryForObject("SELECT COUNT(*) FROM sys_user", Integer.class));
        Set<Integer> online = onlineIds(wsOnlineIds);
        m.put("onlineUsers", online.size());
        m.put("friendPairs", jdbc.queryForObject("SELECT COUNT(*) FROM friendship", Integer.class) / 2);
        m.put("sceneCount", jdbc.queryForObject("SELECT COUNT(*) FROM farm_scene", Integer.class));
        return m;
    }

    private Set<Integer> onlineIds(Set<Integer> wsOnlineIds) {
        Set<Integer> online = new HashSet<>();
        if (wsOnlineIds != null) online.addAll(wsOnlineIds);
        online.addAll(jdbc.queryForList(
                "SELECT user_id FROM user_presence WHERE last_seen >= DATE_SUB(NOW(), INTERVAL 90 SECOND)",
                Integer.class));
        return online;
    }

    /**
     * 农户在线看板：每个农户的好友数、场景数、心得数、在线状态、最近活跃时间。
     * 只返回业务字段，不返回密码/手机号/安全问题等敏感信息。
     */
    public Map<String, Object> farmerOverview(Integer viewerId, String keyword, Set<Integer> wsOnlineIds) {
        Map<String, Object> out = new LinkedHashMap<>();
        Set<Integer> online = onlineIds(wsOnlineIds);
        Set<Integer> myFriends = new HashSet<>(friendIds(viewerId));
        int onlineFriends = 0;
        for (Integer id : myFriends) if (online.contains(id)) onlineFriends++;

        StringBuilder sql = new StringBuilder(
                "SELECT u.id AS userId, u.uid AS uid, u.nickname AS nickname, u.username AS username, " +
                "u.avatar_url AS avatarUrl, u.role AS role, u.address AS address, " +
                "p.last_seen AS lastSeen, " +
                "(SELECT COUNT(*) FROM friendship f WHERE f.user_id = u.id) AS friendCount, " +
                "(SELECT COUNT(*) FROM farm_scene s WHERE s.user_id = u.id) AS sceneCount, " +
                "(SELECT COUNT(*) FROM agri_post a WHERE a.user_id = u.id) AS postCount " +
                "FROM sys_user u LEFT JOIN user_presence p ON p.user_id = u.id WHERE 1=1 ");
        List<Object> args = new ArrayList<>();
        if (keyword != null && !keyword.trim().isEmpty()) {
            sql.append("AND (u.nickname LIKE ? OR u.username LIKE ? OR u.uid LIKE ?) ");
            String kw = "%" + keyword.trim() + "%";
            args.add(kw); args.add(kw); args.add(kw);
        }
        sql.append("ORDER BY (p.last_seen >= DATE_SUB(NOW(), INTERVAL 90 SECOND)) DESC, p.last_seen DESC, u.id DESC LIMIT 300");

        List<Map<String, Object>> farmers = jdbc.query(sql.toString(), (rs, rowNum) -> {
            Map<String, Object> m = new LinkedHashMap<>();
            int id = rs.getInt("userId");
            m.put("userId", id);
            m.put("uid", rs.getString("uid"));
            m.put("nickname", rs.getString("nickname"));
            m.put("username", rs.getString("username"));
            m.put("avatarUrl", rs.getString("avatarUrl"));
            m.put("role", rs.getString("role"));
            m.put("address", rs.getString("address"));
            m.put("friendCount", rs.getInt("friendCount"));
            m.put("sceneCount", rs.getInt("sceneCount"));
            m.put("postCount", rs.getInt("postCount"));
            m.put("online", online.contains(id));
            m.put("isFriend", myFriends.contains(id) || Integer.valueOf(id).equals(viewerId));
            java.sql.Timestamp ts = rs.getTimestamp("lastSeen");
            m.put("lastSeen", ts == null ? null :
                    new java.text.SimpleDateFormat("yyyy-MM-dd HH:mm:ss").format(ts));
            return m;
        }, args.toArray());

        out.put("totalUsers", jdbc.queryForObject("SELECT COUNT(*) FROM sys_user", Integer.class));
        out.put("onlineUsers", online.size());
        out.put("myFriendCount", myFriends.size());
        out.put("onlineFriends", onlineFriends);
        out.put("friendPairs", jdbc.queryForObject("SELECT COUNT(*) FROM friendship", Integer.class) / 2);
        out.put("farmers", farmers);
        return out;
    }

    public Map<String, Object> stats() {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("postCount", jdbc.queryForObject("SELECT COUNT(*) FROM agri_post", Integer.class));
        m.put("sceneCount", jdbc.queryForObject("SELECT COUNT(*) FROM farm_scene", Integer.class));
        m.put("photoCount", jdbc.queryForObject("SELECT COUNT(*) FROM farm_scene_photo", Integer.class));
        m.put("userCount", jdbc.queryForObject("SELECT COUNT(DISTINCT user_id) FROM (SELECT user_id FROM agri_post UNION SELECT user_id FROM farm_scene) t", Integer.class));
        m.put("friendPairs", jdbc.queryForObject("SELECT COUNT(*) FROM friendship", Integer.class) / 2);
        m.put("viewCount", jdbc.queryForObject("SELECT IFNULL(SUM(view_count),0) FROM farm_scene", Integer.class));
        m.put("likeCount", jdbc.queryForObject("SELECT IFNULL(SUM(like_count),0) FROM agri_post", Integer.class));
        m.put("todayPosts", jdbc.queryForObject("SELECT COUNT(*) FROM agri_post WHERE DATE(create_time) = CURDATE()", Integer.class));

        // 话题按逗号/空格拆成单词再统计，否则 "番茄灰霉病,设施蔬菜" 会整串当成一个标签
        List<String> tagRows = jdbc.queryForList(
                "SELECT tags FROM agri_post WHERE tags IS NOT NULL AND tags <> '' ORDER BY id DESC LIMIT 300", String.class);
        Map<String, Integer> tagCount = new LinkedHashMap<>();
        for (String row : tagRows) {
            if (row == null) continue;
            for (String t : row.split("[,，\\s]+")) {
                String k = t.trim();
                if (!k.isEmpty()) tagCount.merge(k, 1, Integer::sum);
            }
        }
        List<Map<String, Object>> hot = tagCount.entrySet().stream()
                .sorted((a, b) -> b.getValue() - a.getValue())
                .limit(8)
                .map(e -> {
                    Map<String, Object> item = new HashMap<>();
                    item.put("tag", e.getKey());
                    item.put("cnt", e.getValue());
                    return item;
                })
                .collect(Collectors.toList());
        m.put("hotTags", hot);
        return m;
    }
}
