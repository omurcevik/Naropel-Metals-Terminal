#!/usr/bin/env bash
# Naropel ERP sunucu kurulumu (Ubuntu 22.04/24.04). Depo klasorunun icinden calistirin: sudo bash deploy/install.sh
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v docker >/dev/null; then
  echo ">> Docker kuruluyor"; curl -fsSL https://get.docker.com | sh
fi

if [ ! -f .env ]; then
  read -rp "Alan adi (ör. erp.naropelmetal.com): " DOMAIN
  read -rsp "Ilk yonetici (admin) sifresi: " ADMINPW; echo
  printf 'DOMAIN=%s\nNAROPEL_SECRET=%s\nNAROPEL_ADMIN_PASSWORD=%s\n' "$DOMAIN" "$(openssl rand -hex 32)" "$ADMINPW" > .env
  chmod 600 .env
fi
mkdir -p data backups

# kucuk sunucularda (1 GB RAM) derleme icin takas alani
if [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -lt 3000000 ] && ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# guvenlik duvari: Oracle Cloud Ubuntu imajlari iptables kurallariyla gelir (80/443 kapali)
if [ -f /etc/iptables/rules.v4 ]; then
  for p in 443 80; do iptables -C INPUT -p tcp --dport $p -j ACCEPT 2>/dev/null || iptables -I INPUT 5 -p tcp --dport $p -j ACCEPT; done
  netfilter-persistent save >/dev/null 2>&1 || iptables-save > /etc/iptables/rules.v4
elif command -v ufw >/dev/null; then
  ufw allow OpenSSH >/dev/null; ufw allow 80,443/tcp >/dev/null; ufw --force enable >/dev/null
fi

docker compose --profile https up -d --build

# her gece 03:15 yedek
CRON="15 3 * * * cd $(pwd) && docker compose exec -T app python /app/deploy/backup.py >> $(pwd)/backups/backup.log 2>&1"
( crontab -l 2>/dev/null | grep -v deploy/backup.py; echo "$CRON" ) | crontab -
echo ">> Kurulum tamam: https://$(grep ^DOMAIN= .env | cut -d= -f2)"
