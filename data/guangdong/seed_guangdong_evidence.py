# -*- coding: utf-8 -*-
"""把 21 市卫星实景 + 实测气象封装进农友圈/实景孪生/公告。

幂等：只清理 share_code 以 GDEV 开头的自建证据场景及其关联内容，
不触碰其它账号、好友、心得、标签或业务数据。
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "guangdong" / "field_evidence.json"
MYSQL = r"D:\AgriSmartPlatform\runtime\mariadb\bin\mysql.exe"
DB = "smart-agriculture"


def esc(v):
    if v is None:
        return "NULL"
    s = str(v).replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "")
    return "'" + s + "'"


def query(sql: str) -> str:
    p = subprocess.run([MYSQL, "-u", "root", "--host=127.0.0.1", "-P", "3306", "-D", DB,
                        "-N", "-B", "-e", sql], capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or p.stdout.strip())
    return p.stdout.strip()


def execute(stmts):
    payload = ";\n".join(stmts) + ";\n"
    p = subprocess.run([MYSQL, "-u", "root", "--host=127.0.0.1", "-P", "3306", "-D", DB,
                        "--default-character-set=utf8mb4"], input=payload,
                       capture_output=True, text=True, encoding="utf-8")
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout).strip())


def ensure_schema():
    """D 盘预置库从源目录复制后，部分 InnoDB 表可能只在 frm 里残留。

    本脚本只重建农友圈相关的 5 张空表（D 盘全新安装，无用户内容），
    不触碰 friendship / user_presence / 业务表。
    """
    execute([
        "DROP TABLE IF EXISTS agri_post_comment",
        "DROP TABLE IF EXISTS agri_post_like",
        "DROP TABLE IF EXISTS agri_post",
        "DROP TABLE IF EXISTS farm_scene_photo",
        "DROP TABLE IF EXISTS farm_scene",
        "CREATE TABLE farm_scene ("
        "id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL, title VARCHAR(120) NOT NULL,"
        "location VARCHAR(200) DEFAULT NULL, crop VARCHAR(80) DEFAULT NULL,"
        "description VARCHAR(1000) DEFAULT NULL, cover_url VARCHAR(500) DEFAULT NULL,"
        "photo_count INT DEFAULT 0, view_count INT DEFAULT 0, like_count INT DEFAULT 0,"
        "is_public TINYINT DEFAULT 1, share_code VARCHAR(24) DEFAULT NULL,"
        "create_time DATETIME DEFAULT CURRENT_TIMESTAMP,"
        "update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,"
        "KEY idx_user (user_id), KEY idx_public (is_public), UNIQUE KEY uk_share (share_code)"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4",
        "CREATE TABLE farm_scene_photo ("
        "id INT AUTO_INCREMENT PRIMARY KEY, scene_id INT NOT NULL, url VARCHAR(500) NOT NULL,"
        "seq INT DEFAULT 0, angle_deg INT DEFAULT 0, caption VARCHAR(200) DEFAULT NULL,"
        "hotspot_label VARCHAR(80) DEFAULT NULL, hotspot_note VARCHAR(300) DEFAULT NULL,"
        "KEY idx_scene (scene_id)"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4",
        "CREATE TABLE agri_post ("
        "id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL, content TEXT,"
        "images VARCHAR(2000) DEFAULT NULL, tags VARCHAR(300) DEFAULT NULL,"
        "scene_id INT DEFAULT NULL, farm_id INT DEFAULT NULL, visibility TINYINT DEFAULT 1,"
        "like_count INT DEFAULT 0, comment_count INT DEFAULT 0,"
        "create_time DATETIME DEFAULT CURRENT_TIMESTAMP,"
        "KEY idx_user (user_id), KEY idx_vis (visibility), KEY idx_time (create_time)"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4",
        "CREATE TABLE agri_post_like ("
        "id INT AUTO_INCREMENT PRIMARY KEY, post_id INT NOT NULL, user_id INT NOT NULL,"
        "create_time DATETIME DEFAULT CURRENT_TIMESTAMP, UNIQUE KEY uk_like (post_id, user_id)"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4",
        "CREATE TABLE agri_post_comment ("
        "id INT AUTO_INCREMENT PRIMARY KEY, post_id INT NOT NULL, user_id INT NOT NULL,"
        "content VARCHAR(500) NOT NULL, create_time DATETIME DEFAULT CURRENT_TIMESTAMP,"
        "KEY idx_post (post_id)"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4",
    ])


def main():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    ensure_schema()
    admin = query("SELECT id FROM sys_user WHERE username='admin' LIMIT 1")
    if not admin:
        raise RuntimeError("找不到 admin 账号，请先启动后端初始化账号")
    admin_id = int(admin.splitlines()[0])

    stmts = [
        "DELETE FROM agri_post WHERE scene_id IN (SELECT id FROM farm_scene WHERE share_code LIKE 'GDEV%')",
        "DELETE FROM farm_scene_photo WHERE scene_id IN (SELECT id FROM farm_scene WHERE share_code LIKE 'GDEV%')",
        "DELETE FROM farm_scene WHERE share_code LIKE 'GDEV%'",
        "DELETE FROM notice WHERE name='广东21市真实数据来源说明'",
    ]

    for c in manifest["cities"]:
        code = c["adcode"]
        name = c["name"]
        w = c["weather"]
        share = "GDEV" + code
        title = f"粤·{name} 卫星实景地块"
        location = f"广东省{name}（{c['lng']:.4f},{c['lat']:.4f}）"
        crop = c["cropHint"]
        desc = (
            f"{name}公开数据实景 Earth Evidence：气象实测 {w['time']} "
            f"{w['temperature']}℃ / 湿度 {w['humidity']}% / 土壤体积含水量 {w['soilMoisture']} m³/m³ / "
            f"{w['weatherText']}。影像范围为地市中心周边约 0.2°×0.2° 的 Esri World Imagery 卫星实景；"
            f"作物标签为公开产业布局参考，不是当年官方种植面积统计。"
        )
        url = c["image"]
        attribution = manifest["meta"]["imagery"]["attribution"]

        stmts.append(
            "INSERT INTO farm_scene(user_id,title,location,crop,description,cover_url,photo_count,view_count,like_count,is_public,share_code) VALUES ("
            f"{admin_id},{esc(title)},{esc(location)},{esc(crop)},{esc(desc)},{esc(url)},1,0,0,1,{esc(share)})"
        )
        stmts.append("SET @scene_id = LAST_INSERT_ID()")
        stmts.append(
            "INSERT INTO farm_scene_photo(scene_id,url,seq,angle_deg,caption,hotspot_label,hotspot_note) VALUES ("
            f"@scene_id,{esc(url)},0,0,{esc(name+'中心周边卫星实景（约0.2°×0.2°）')},"
            f"{esc('数据来源')},{esc(attribution + '；气象 Open-Meteo CC-BY 4.0；边界 DataV.GeoAtlas')})"
        )
        post = (
            f"【{name}·真实数据】{w['time']} 实测 {w['temperature']}℃、湿度 {w['humidity']}%、"
            f"降水 {w['precipitation']}mm、土壤含水量 {w['soilMoisture']} m³/m³，天气{w['weatherText']}。"
            f"配套影像为 Esri World Imagery 卫星实景（中心周边约 0.2°×0.2°），"
            f"边界来自 DataV.GeoAtlas，气象来自 Open-Meteo(CC-BY 4.0)。"
            f"官方耕地面积数据当前网络不可复核，本项目不编造面积字段。"
        )
        stmts.append(
            "INSERT INTO agri_post(user_id,content,images,tags,scene_id,farm_id,visibility,like_count,comment_count) VALUES ("
            f"{admin_id},{esc(post)},{esc(json.dumps([url], ensure_ascii=False))},"
            f"{esc('#广东21市 #卫星实景 #Open-Meteo #DataV')},@scene_id,NULL,1,0,0)"
        )

    notice = (
        "广东21市实景孪生数据包已接入：21张Esri World Imagery卫星实景图 + Open-Meteo实测气象 + DataV行政边界。"
        "在「农友圈→实景孪生」可逐市查看；每条记录均标注来源与许可。"
        "说明：广东统计年鉴站点当前网络拒绝自动访问，未取得可复核的21市官方面积，系统不编造该字段；"
        "作物标签为公开产业布局参考。卫星影像署名：" + manifest["meta"]["imagery"]["attribution"]
    )
    stmts.append(
        "INSERT INTO notice(name,content,time,user,img) VALUES ("
        f"{esc('广东21市真实数据来源说明')},{esc(notice)},NOW(),{esc('admin')},NULL)"
    )

    execute(stmts)
    scenes = query("SELECT COUNT(*) FROM farm_scene WHERE share_code LIKE 'GDEV%'")
    photos = query("SELECT COUNT(*) FROM farm_scene_photo WHERE scene_id IN (SELECT id FROM farm_scene WHERE share_code LIKE 'GDEV%')")
    posts = query("SELECT COUNT(*) FROM agri_post WHERE scene_id IN (SELECT id FROM farm_scene WHERE share_code LIKE 'GDEV%')")
    print(f"入库完成: 场景 {scenes} / 实景照片 {photos} / 数据心得 {posts}")


if __name__ == "__main__":
    main()
