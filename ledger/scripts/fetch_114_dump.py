# -*- coding: utf-8 -*-
"""从 114 备机拉取最新 MySQL dump 到本地 backups/，供每日打包上传飞书。

口令不写进代码：SSH 密码读环境变量 MHXY_114_PW。
用法：
    set MHXY_114_PW=****   (PowerShell: $env:MHXY_114_PW="****")
    python scripts/fetch_114_dump.py
"""
import os, sys, stat, datetime, posixpath

try:
    import paramiko
except ImportError:
    print("缺少 paramiko，请先安装"); sys.exit(1)

HOST = "192.168.0.114"
USER = "wangwill"
REMOTE_DIR = "/home/wangwill/mhxy-server/backups"
LOCAL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backups")
KEEP_DAYS = 14

pw = os.environ.get("MHXY_114_PW", "")
if not pw:
    print("未设置环境变量 MHXY_114_PW"); sys.exit(1)

os.makedirs(LOCAL_DIR, exist_ok=True)
cli = paramiko.SSHClient()
cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
cli.connect(HOST, port=22, username=USER, password=pw, timeout=15)
sftp = cli.open_sftp()

# 列远端 mhxy-YYYY-MM-DD.sql，取日期最新
names = [n for n in sftp.listdir(REMOTE_DIR) if n.startswith("mhxy-") and n.endswith(".sql")]
if not names:
    print("远端无 dump 文件"); cli.close(); sys.exit(1)
latest = sorted(names)[-1]
remote_path = posixpath.join(REMOTE_DIR, latest)
local_path = os.path.join(LOCAL_DIR, latest)
sftp.get(remote_path, local_path)
size = os.stat(local_path).st_size
print(f"已拉取 {latest} -> {local_path} ({size} 字节)")

# 本地清理超期 dump
cut = datetime.datetime.now() - datetime.timedelta(days=KEEP_DAYS)
for fn in os.listdir(LOCAL_DIR):
    if fn.startswith("mhxy-") and fn.endswith(".sql"):
        fp = os.path.join(LOCAL_DIR, fn)
        if datetime.datetime.fromtimestamp(os.path.getmtime(fp)) < cut:
            os.remove(fp); print("清理旧备份", fn)

sftp.close(); cli.close()
