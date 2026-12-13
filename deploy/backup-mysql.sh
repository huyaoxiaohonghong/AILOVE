#!/usr/bin/env bash
# AILOVE 2C2G 生产环境 MySQL 自动备份脚本
# 用法: ./deploy/backup-mysql.sh
# 可通过 crontab 每日凌晨自动执行，例如:
#   0 3 * * * cd /opt/ailove && ./deploy/backup-mysql.sh >> /var/log/ailove-backup.log 2>&1

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
ENV_FILE="${ROOT_DIR}/backend/.env"
BACKUP_DIR="${BACKUP_DIR:-${ROOT_DIR}/backups/mysql}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
CONTAINER_NAME="${MYSQL_CONTAINER:-ailove-mysql}"

if [ -f "${ENV_FILE}" ]; then
  # 安全提取 MySQL 环境变量（仅解析简单 KEY=VALUE 行，避免执行任意 shell）
  while IFS='=' read -r k v; do
    case "${k}" in
      MYSQL_DATABASE|MYSQL_USER|MYSQL_PASSWORD|MYSQL_ROOT_PASSWORD)
        v="${v%$'\r'}"
        v="${v#\"}"
        v="${v%\"}"
        v="${v#\'}"
        v="${v%\'}"
        export "${k}=${v}"
        ;;
    esac
  done < <(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "${ENV_FILE}" || true)
fi

DB_NAME="${MYSQL_DATABASE:-ailove}"
DB_USER="${MYSQL_USER:-ailove}"
DB_PASS="${MYSQL_PASSWORD:-ailove_123456}"

mkdir -p "${BACKUP_DIR}"
TS="$(date +%Y%m%d_%H%M%S)"
TMP_FILE="${BACKUP_DIR}/${DB_NAME}_${TS}.sql.gz.tmp"
OUT_FILE="${BACKUP_DIR}/${DB_NAME}_${TS}.sql.gz"

echo "[backup] Starting mysqldump for database '${DB_NAME}' from container '${CONTAINER_NAME}'..."
docker exec -i -e "MYSQL_PWD=${DB_PASS}" "${CONTAINER_NAME}" \
  mysqldump -u "${DB_USER}" \
  --single-transaction \
  --quick \
  --routines \
  --triggers \
  --default-character-set=utf8mb4 \
  "${DB_NAME}" | gzip -c > "${TMP_FILE}"

if [ ! -s "${TMP_FILE}" ]; then
  rm -f "${TMP_FILE}"
  echo "[backup] ERROR: Backup archive is empty!" >&2
  exit 1
fi

mv "${TMP_FILE}" "${OUT_FILE}"
chmod 600 "${OUT_FILE}"
echo "[backup] Saved: ${OUT_FILE} ($(du -h "${OUT_FILE}" | cut -f1))"

# 清理超出保留天数的历史备份
find "${BACKUP_DIR}" -type f -name "${DB_NAME}_*.sql.gz" -mtime +"${RETENTION_DAYS}" -delete
echo "[backup] Pruned backups older than ${RETENTION_DAYS} days. Done."
