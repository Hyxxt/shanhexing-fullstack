# 山河行 · 中国热门城市旅游攻略（全栈动态版）

基于 **FastAPI + SQLite + 单页交互前端** 的真正动态网站，在原有 39 城 / 172 景点 / 155 美食静态数据基础上，新增了完整后端数据库与交互能力：

## 新增动态功能

1. **真实 SQLite 数据库（`data/travel.db`）**：首次启动自动导入 `data/destinations.json`（39 个目的地、172 个景点、155 道美食、坐标、行程与淡旺季预算）。
2. **用户注册与登录（PBKDF2 密码哈希 + Token 会话）**：
   - 管理员账号 `admin`，密码由环境变量 `ADMIN_PASSWORD` 设置（未设置时启动自动生成强密码并打印到日志）。
   - 游客可随时注册新账号，云端同步心愿单。
3. **目的地评分与真实点评**：游客或登录用户可打分（1–5 星）、标注出行月份、发布攻略/避坑点评，并支持点赞「有用」。
4. **后台 CMS 管理**：管理员登录后可直接在线新增目的地、编辑现有城市的预算/季节/亮点/避坑提示，修改实时写入 SQLite。
5. **行程预算计算器**：详情页内置按「出行人数 × 游玩天数 × 出行月份 × 消费档位」实时估算总费用。
6. **高德 GCJ-02 全国地图 + 数据洞察 + 3 城横向对比 + 攻略链接分享**。

## 本地运行

```bash
pip install -r requirements.txt
uvicorn app:app --reload --port 8000
```

打开浏览器访问 `http://127.0.0.1:8000/` 或 `http://127.0.0.1:8000/travel/`。

> **本地配图说明**：如果你本地已有 `travel-data/images/` 里的 39 张图片，直接将 `images/` 文件夹复制到本项目的 `static/images/` 下，后端会自动优先加载本地图片，未找到时回退到维基共享资源并保留 CC 署名。

## 部署到 Render

直接将本项目推到 GitHub 并在 Render 选择 **Blueprint**（自动识别 `render.yaml`）或新建 Web Service：
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app:app --host 0.0.0.0 --port $PORT`
