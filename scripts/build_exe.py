#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""StarRailOCR Windows 打包脚本（完全对齐 CONTRACT.md v2.3 §7.1）。

默认特性：
  - --onedir（零解压秒开）+ --uac-admin + --noupx + StarRailHub Design System v1 统一图标；
  - 产物命名统一为无连字符 PascalCase：StarRailOCR.exe + StarRailOCR.exe.config + _internal/；
  - 传入 --release-zips 时按双包 + SHA256 规范同步生成 4 个资产：
      * dist/StarRailOCR-<ver>-release.zip + .sha256
      * dist/StarRailOCR-<ver>-app-patch.zip + .sha256
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_NAME = "StarRailOCR"

EXE_CONFIG_XML = """<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <runtime>
    <loadFromRemoteSources enabled="true"/>
  </runtime>
</configuration>
"""

HIDDEN_IMPORTS = [
    "scripts.run_pipeline",
    "scripts.step1_enter_bag",
    "scripts.step2_scan_bag",
    "scripts.step2b_scan_stamina",
    "scripts.step3_sync_magicdata",
    "scripts.step4_finish",
    "win32gui",
    "win32con",
    "win32process",
    "win32api",
]

EXCLUDES = [
    "tkinter",
    "_tkinter",
    "pytest",
    "pydoc",
    "doctest",
    "pandas",
    "matplotlib",
    "scipy",
    "torch",
    "IPython",
    "notebook",
]


def _read_version() -> str:
    mf = os.path.join(ROOT, "module.json")
    try:
        with open(mf, encoding="utf-8") as f:
            return str(json.load(f).get("version") or "0.2.1")
    except Exception:
        return "0.2.1"


def _write_exe_config(target_dir: str) -> None:
    cfg_path = os.path.join(target_dir, f"{APP_NAME}.exe.config")
    with open(cfg_path, "w", encoding="utf-8") as f:
        f.write(EXE_CONFIG_XML)


def _write_sha256(file_path: str) -> str:
    """生成 GNU sha256sum 格式同名校验文件：<64位小写hex>  <文件名>\\n。"""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest().lower()
    fname = os.path.basename(file_path)
    out = file_path + ".sha256"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{digest}  {fname}\n")
    return out


def _zip_dir(src_dir: str, out_zip: str) -> None:
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, _dirs, files in os.walk(src_dir):
            for fn in files:
                full = os.path.join(base, fn)
                rel = os.path.relpath(full, src_dir).replace("\\", "/")
                zf.write(full, rel)


def _build_patch_zip(out_zip: str) -> None:
    """构建轻量增量补丁包（仅含前端、脚本、轻 Hub 与静态数据，不含 EXE/_internal 运行时）。"""
    include_dirs = ("web", "data", "starrail_ocr", "scripts", "docs")
    include_files = ("module.json", "README.md", "requirements.txt", "LICENSE")
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for fn in include_files:
            full = os.path.join(ROOT, fn)
            if os.path.isfile(full):
                zf.write(full, fn)
        for d in include_dirs:
            dpath = os.path.join(ROOT, d)
            if not os.path.isdir(dpath):
                continue
            for base, _dirs, files in os.walk(dpath):
                if "__pycache__" in base:
                    continue
                for fn in files:
                    if fn.endswith((".pyc", ".pyo")):
                        continue
                    full = os.path.join(base, fn)
                    rel = os.path.relpath(full, ROOT).replace("\\", "/")
                    zf.write(full, rel)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="StarRailOCR 打包工具")
    parser.add_argument("--release-zips", action="store_true", help="额外生成双包发版压缩包与 .sha256 校验文件")
    args = parser.parse_args(argv)

    icon_ico = os.path.join(ROOT, "web", "assets", "app.ico")
    if not os.path.isfile(icon_ico):
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "make_icon.py")], check=True, cwd=ROOT)

    entry = os.path.join(ROOT, "scripts", "ocr_app.py")
    web_dir = os.path.join(ROOT, "web")
    data_dir = os.path.join(ROOT, "data")
    mod_json = os.path.join(ROOT, "module.json")
    dist_dir = os.path.join(ROOT, "dist")
    work_dir = os.path.join(ROOT, "build")

    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--noconsole",
        "--uac-admin",
        "--noupx",
        "--name",
        APP_NAME,
        "--paths",
        ROOT,
        "--distpath",
        dist_dir,
        "--workpath",
        work_dir,
        "--specpath",
        work_dir,
        "--add-data",
        f"{web_dir}{sep}web",
        "--add-data",
        f"{data_dir}{sep}data",
        "--add-data",
        f"{mod_json}{sep}.",
        "--collect-all",
        "rapidocr_onnxruntime",
        "--collect-binaries",
        "onnxruntime",
        "--collect-data",
        "onnxruntime",
    ]
    if os.path.isfile(icon_ico):
        cmd.extend(["--icon", icon_ico])
    for mod in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", mod])
    for mod in EXCLUDES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(entry)

    print("执行打包命令：", " ".join(cmd), flush=True)
    rc = subprocess.run(cmd, cwd=ROOT).returncode
    if rc != 0:
        return rc

    bundle_dir = os.path.join(dist_dir, APP_NAME)
    _write_exe_config(bundle_dir)

    for folder in ("web", "data"):
        dst_f = os.path.join(bundle_dir, folder)
        if os.path.isdir(dst_f):
            shutil.rmtree(dst_f, ignore_errors=True)
        shutil.copytree(os.path.join(ROOT, folder), dst_f)
    shutil.copy2(mod_json, os.path.join(bundle_dir, "module.json"))

    # 同步 --onedir 产物至根目录，清理旧连字符命名 EXE
    for legacy in ("StarRail-OCR.exe", "StarRail-OCR.exe.config"):
        lp = os.path.join(ROOT, legacy)
        if os.path.isfile(lp):
            try:
                os.remove(lp)
            except OSError:
                pass

    root_internal = os.path.join(ROOT, "_internal")
    bundle_internal = os.path.join(bundle_dir, "_internal")
    if os.path.isdir(root_internal):
        shutil.rmtree(root_internal, ignore_errors=True)
    if os.path.isdir(bundle_internal):
        shutil.copytree(bundle_internal, root_internal)
    shutil.copy2(os.path.join(bundle_dir, f"{APP_NAME}.exe"), os.path.join(ROOT, f"{APP_NAME}.exe"))
    shutil.copy2(
        os.path.join(bundle_dir, f"{APP_NAME}.exe.config"),
        os.path.join(ROOT, f"{APP_NAME}.exe.config"),
    )
    print(f"已生成秒开版 --onedir 运行程序：{os.path.join(ROOT, f'{APP_NAME}.exe')}", flush=True)

    if args.release_zips:
        ver = _read_version()
        rel_zip = os.path.join(dist_dir, f"{APP_NAME}-{ver}-release.zip")
        patch_zip = os.path.join(dist_dir, f"{APP_NAME}-{ver}-app-patch.zip")
        _zip_dir(bundle_dir, rel_zip)
        _build_patch_zip(patch_zip)
        rel_sha = _write_sha256(rel_zip)
        patch_sha = _write_sha256(patch_zip)
        rel_mb = os.path.getsize(rel_zip) / (1024 * 1024)
        patch_kb = os.path.getsize(patch_zip) / 1024
        print(f"已生成完整绿色发行包：{rel_zip} ({rel_mb:.2f} MB) + {os.path.basename(rel_sha)}", flush=True)
        print(f"已生成轻量增量补丁包：{patch_zip} ({patch_kb:.1f} KB) + {os.path.basename(patch_sha)}", flush=True)

    # 保持根目录清洁：自动清理临时 build 目录（未生成 release zip 时一并清理 dist）
    if os.path.isdir(work_dir):
        shutil.rmtree(work_dir, ignore_errors=True)
    if not args.release_zips and os.path.isdir(dist_dir):
        shutil.rmtree(dist_dir, ignore_errors=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
