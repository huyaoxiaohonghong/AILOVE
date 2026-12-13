#!/usr/bin/env bash
# AILOVE MySQL 定时备份 crontab 幂等安装/卸载脚本
# 用法:
#   bash deploy/install-backup-cron.sh
#   bash deploy/install-backup-cron.sh --schedule "0 3 * * *" --retention-days 14
#   bash deploy/install-backup-cron.sh --dry-run
#   bash deploy/install-backup-cron.sh --remove

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKUP_SCRIPT="${ROOT_DIR}/deploy/backup-mysql.sh"
TAG="# AILOVE-MYSQL-BACKUP"

SCHEDULE="0 3 * * *"
RETENTION_DAYS="7"
LOG_FILE="/var/log/ailove-backup.log"
DRY_RUN="false"
REMOVE="false"

while [ $# -gt 0 ]; do
  case "$1" in
    --schedule)
      SCHEDULE="${2:?missing value for --schedule}"
      shift 2
      ;;
    --retention-days)
      RETENTION_DAYS="${2:?missing value for --retention-days}"
      shift 2
      ;;
    --log-file)
      LOG_FILE="${2:?missing value for --log-file}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN="true"
      shift
      ;;
    --remove)
      REMOVE="true"
      shift
      ;;
    -h|--help)
      sed -n '2,8p' "$0"
      exit 0
      ;;
    *)
      echo "未知参数: $1" >&2
      exit 1
      ;;
  esac
done

if ! [[ "${RETENTION_DAYS}" =~ ^[1-9][0-9]*$ ]]; then
  echo "错误：--retention-days 必须为正整数，当前值: ${RETENTION_DAYS}" >&2
  exit 1
fi

if [ ! -f "${BACKUP_SCRIPT}" ]; then
  echo "错误：未找到备份脚本 ${BACKUP_SCRIPT}" >&2
  exit 1
fi

CRON_LINE="${SCHEDULE} cd \"${ROOT_DIR}\" && RETENTION_DAYS=${RETENTION_DAYS} bash \"${BACKUP_SCRIPT}\" >> \"${LOG_FILE}\" 2>&1 ${TAG}"

if [ "${DRY_RUN}" = "true" ]; then
  if [ "${REMOVE}" = "true" ]; then
    echo "[dry-run] 将从当前用户 crontab 中移除包含 ${TAG} 的定时任务"
  else
    echo "[dry-run] 将写入如下幂等 crontab 记录："
    echo "${CRON_LINE}"
  fi
  exit 0
fi

EXISTING="$(crontab -l 2>/dev/null || true)"
FILTERED="$(printf '%s\n' "${EXISTING}" | grep -vF "${TAG}" || true)"

if [ "${REMOVE}" = "true" ]; then
  if [ -n "${FILTERED}" ]; then
    printf '%s\n' "${FILTERED}" | crontab -
  else
    crontab -r 2>/dev/null || true
  fi
  echo "已移除 AILOVE MySQL 定时备份任务 (${TAG})。"
  exit 0
fi

if [ -n "${FILTERED}" ]; then
  printf '%s\n%s\n' "${FILTERED}" "${CRON_LINE}" | crontab -
else
  printf '%s\n' "${CRON_LINE}" | crontab -
fi

echo "已安装 AILOVE MySQL 定时备份任务："
echo "${CRON_LINE}"
