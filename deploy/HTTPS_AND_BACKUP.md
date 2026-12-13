# AILOVE 2C2G 生产环境 HTTPS 上线与数据备份指南

微信小程序正式版与安全生产部署强制要求全链路 **HTTPS (TLS 1.2+)**，且 AI 对话依赖 **SSE 零缓冲长连接**。本文给出两种在 2C2G 云服务器上接入 HTTPS 的标准方案及 MySQL 每日自动备份流程。

---

## 一、前置容器端口与安全配置

让 Docker 内 Nginx 网关仅监听本机回环 `127.0.0.1:8080`，由宿主机反向代理统一终止 HTTPS 证书：

1. 在云主机项目目录编辑 `backend/.env`：
   ```env
   APP_ENV=production
   APP_DEBUG=false
   WEB_PORT=127.0.0.1:8080
   TRUST_X_FORWARDED_FOR=true
   CORS_ORIGINS=["https://your-domain.example.com"]
   ```
   > `JWT_SECRET_KEY`、`DATA_ENCRYPTION_KEY`、`MYSQL_PASSWORD`、`REDIS_PASSWORD` 请使用高强度随机值。

2. 重新启动生产编排：
   ```bash
   docker compose --env-file backend/.env -f docker-compose.prod.yml up -d --build
   ```

---

## 二、宿主机 HTTPS 反向代理（二选一）

### 方案 A：Caddy v2（推荐，全自动签发与续期 Let's Encrypt 证书）

1. 将域名 `A` 记录解析到云服务器公网 IP，放行安全组 **80 / 443** 端口。
2. 参考 [Caddyfile.example](./Caddyfile.example) 复制到 `/etc/caddy/Caddyfile` 并替换域名：
   ```bash
   sudo cp deploy/Caddyfile.example /etc/caddy/Caddyfile
   sudo sed -i 's/your-domain.example.com/你的域名/g' /etc/caddy/Caddyfile
   sudo caddy validate --config /etc/caddy/Caddyfile
   sudo systemctl reload caddy
   ```

### 方案 B：宿主机 Nginx + Certbot

1. 先用 Certbot 申请证书后，参考 [nginx-https.conf.example](./nginx-https.conf.example) 复制到 `/etc/nginx/conf.d/ailove.conf`：
   ```bash
   sudo cp deploy/nginx-https.conf.example /etc/nginx/conf.d/ailove.conf
   sudo sed -i 's/your-domain.example.com/你的域名/g' /etc/nginx/conf.d/ailove.conf
   sudo nginx -t && sudo systemctl reload nginx
   ```
2. 模板已针对 `^/api/v1/.+/stream$` 强制开启 `proxy_buffering off` 与 `gzip off`，避免宿主机反代缓冲阻塞 AI 流式打字机输出。

---

## 三、微信小程序后台域名清单

在微信公众平台 → **开发管理 → 开发设置 → 服务器域名** 中，将以下 3 项均配置为 `https://你的域名`：

- `request` 合法域名：`https://你的域名`
- `uploadFile` 合法域名：`https://你的域名`
- `downloadFile` 合法域名：`https://你的域名`

同时在小程序 `miniprogram/config/env.local.js` 设置 `PROD_API_BASE_URL: 'https://你的域名/api/v1'`。

---

## 四、MySQL 每日自动备份与恢复验证

1. 预览将要写入的 `crontab` 任务（只读校验，不改动系统）：
   ```bash
   bash deploy/install-backup-cron.sh --dry-run
   ```
2. 正式安装每日凌晨 03:00 自动备份（默认保留 7 天）：
   ```bash
   chmod +x deploy/backup-mysql.sh deploy/install-backup-cron.sh
   bash deploy/install-backup-cron.sh --schedule "0 3 * * *" --retention-days 7
   ```
   > 如需卸载定时任务：`bash deploy/install-backup-cron.sh --remove`
3. 备份文件校验与应急恢复演练：
   ```bash
   # 检查压缩包完整性
   gzip -t backups/mysql/ailove_*.sql.gz

   # 恢复指定备份（确认数据库环境后执行）
   gunzip -c backups/mysql/ailove_YYYYMMDD_HHMMSS.sql.gz | \
     docker exec -i -e MYSQL_PWD="<MYSQL_PASSWORD>" ailove-mysql \
     mysql -u "<MYSQL_USER>" "<MYSQL_DATABASE>"
   ```
