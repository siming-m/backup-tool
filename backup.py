#!/usr/bin/env python3

import os
import json
import shutil
import argparse
import logging
import sys
from pathlib import Path
from datetime import datetime
import questionary
from tqdm import tqdm

# ========================
# 配置与路径
# ========================

CONFIG_FILE = "backup_config.json"
CACHE_DIR = ".backup_cache"
CACHE_FILE = ".backup_cache/file_state.json"
LOG_FILE = ".backup_cache/backup.log"


# ========================
# 初始化日志
# ========================

def setup_logging():
    Path(CACHE_DIR).mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[
            logging.FileHandler(LOG_FILE, encoding='utf-8'),
            # logging.StreamHandler() # 进度条期间不干扰控制台
        ]
    )


# ========================
# 工具函数
# ========================

def ensure_cache():
    Path(CACHE_DIR).mkdir(exist_ok=True)


def load_config():
    if not os.path.exists(CONFIG_FILE):
        return None

    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                return None
            return json.loads(content)
    except Exception as e:
        print(f"配置文件损坏: {e}，建议重新初始化...")
        return None


def save_config(config):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def load_cache():
    ensure_cache()
    if not os.path.exists(CACHE_FILE):
        return {}
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                return {}
            return json.loads(content)
    except Exception as e:
        logging.warning(f"缓存加载失败: {e}，将重新创建。")
        return {}


def save_cache(cache):
    ensure_cache()
    tmp = CACHE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2)
    os.replace(tmp, CACHE_FILE)


def get_file_state(path):
    try:
        stat = os.stat(path)
        return {
            "size": stat.st_size,
            "mtime": stat.st_mtime
        }
    except Exception as e:
        logging.error(f"无法获取文件状态: {path}, {e}")
        return None


def get_backup_filename(src_path):
    """
    修改为: 原名称[路径].后缀 格式
    """
    abs_path = os.path.abspath(src_path)
    dirname = os.path.dirname(abs_path)
    basename = os.path.basename(abs_path)
    name, ext = os.path.splitext(basename)
    
    # 获取目录部分并清理，替换路径分隔符为下划线
    path_part = dirname.strip(os.sep).replace(os.sep, "_").replace(":", "")
    if not path_part:
        path_part = "root"
        
    return f"{name}[{path_part}]{ext}"


# ========================
# 选择目录内容
# ========================

def select_from_directory(base_path):
    try:
        items = [os.path.join(base_path, i) for i in os.listdir(base_path)]
    except Exception as e:
        print(f"无法读取目录 {base_path}: {e}")
        return []

    if not items:
        return []
    selected = questionary.checkbox(
        f"请选择 {base_path} 中要备份的内容",
        choices=items
    ).ask()
    return selected or []


# ========================
# 初始化、追加与编辑配置
# ========================

def edit_config():
    config = load_config()
    if not config:
        print("尚未初始化配置，请先使用 --init")
        return

    while True:
        action = questionary.select(
            "请选择要编辑的内容:",
            choices=[
                "管理备份源 (Sources)",
                "管理目标路径 (Targets)",
                "修改备份模式 (Mode)",
                "完成并保存",
                "放弃修改"
            ]
        ).ask()

        if action == "管理备份源 (Sources)":
            current = config.get("sources", [])
            if not current:
                print("当前没有备份源。")
                continue
            
            # 正确设置初始勾选状态的方法
            choices = [questionary.Choice(title=item, value=item, checked=True) for item in current]
            selected = questionary.checkbox(
                "请勾选要【保留】的备份源 (取消勾选即删除):",
                choices=choices
            ).ask()
            if selected is not None:
                config["sources"] = sorted(selected)

        elif action == "管理目标路径 (Targets)":
            current = config.get("targets", [])
            if not current:
                print("当前没有目标路径。")
                continue
            
            # 正确设置初始勾选状态的方法
            choices = [questionary.Choice(title=item, value=item, checked=True) for item in current]
            selected = questionary.checkbox(
                "请勾选要【保留】的目标路径 (取消勾选即删除):",
                choices=choices
            ).ask()
            if selected is not None:
                config["targets"] = sorted(selected)

        elif action == "修改备份模式 (Mode)":
            mode = questionary.select(
                "请选择备份模式:",
                choices=["incremental (增量)", "full (全量)"],
                default="incremental (增量)"
            ).ask()
            config["mode"] = "incremental" if "incremental" in mode else "full"

        elif action == "完成并保存":
            save_config(config)
            print("\n配置已更新。")
            break

        elif action == "放弃修改" or action is None:
            print("\n已取消修改。")
            break


def add_sources():
    config = load_config()
    if not config:
        print("尚未初始化配置，请先使用 --init")
        return

    print("\n追加备份源路径 (支持文件或目录)\n")
    sources = set(config.get("sources", []))
    initial_count = len(sources)

    while True:
        path = input("请输入要追加的路径 (回车结束): ").strip()
        if not path:
            break
        path = os.path.expanduser(path)
        if not os.path.exists(path):
            print("路径不存在")
            continue
            
        if os.path.isfile(path):
            sources.add(os.path.abspath(path))
            continue
            
        selected = select_from_directory(path)
        if selected:
            for s in selected:
                sources.add(os.path.abspath(s))

        cont = questionary.confirm("是否继续追加备份路径？").ask()
        if not cont:
            break

    new_count = len(sources)
    if new_count > initial_count:
        config["sources"] = sorted(list(sources))
        save_config(config)
        print(f"\n已成功追加 {new_count - initial_count} 个新路径。")
    else:
        print("\n未发现新路径添加。")


def init_config():
    print("\n首次运行或重新初始化备份配置\n")

    sources = []
    while True:
        path = input("请输入要备份的路径 (回车结束): ").strip()
        if not path:
            break
        path = os.path.expanduser(path)
        if not os.path.exists(path):
            print("路径不存在")
            continue
        if os.path.isfile(path):
            sources.append(os.path.abspath(path))
            continue
        selected = select_from_directory(path)
        if selected:
            sources.extend([os.path.abspath(s) for s in selected])

        cont = questionary.confirm("是否继续添加备份源路径？").ask()
        if not cont:
            break

    if not sources:
        print("未选择任何备份内容")
        return None

    print("\n请输入目标路径 (可多个，回车结束):")
    targets = []
    while True:
        t = input("目标路径: ").strip()
        if not t:
            break
        t = os.path.expanduser(t)
        targets.append(os.path.abspath(t))

    if not targets:
        print("未指定任何目标路径")
        return None

    config = {
        "sources": sorted(list(set(sources))),
        "targets": sorted(list(set(targets))),
        "mode": "incremental"
    }

    save_config(config)
    print("\n配置已保存到:", CONFIG_FILE)
    return config


# ========================
# 复制文件
# ========================

def copy_file(src, dst):
    try:
        Path(os.path.dirname(dst)).mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return True
    except Exception as e:
        logging.error(f"复制失败 {src} -> {dst}: {e}")
        return False


# ========================
# 备份核心逻辑
# ========================

def backup(force=False):
    setup_logging()
    config = load_config()
    if not config:
        config = init_config()
        if not config: return

    sources = config["sources"]
    targets = config["targets"]
    cache = load_cache()

    valid_targets = []
    for t in targets:
        try:
            p = os.path.join(t, "Backup")
            Path(p).mkdir(parents=True, exist_ok=True)
            valid_targets.append(p)
        except Exception as e:
            msg = f"无法访问目标路径: {t}, {e}"
            print(msg)
            logging.error(msg)

    if not valid_targets:
        print("\n没有可用的备份目标")
        return

    # 1. 预扫描: 统计总文件数
    print("\n正在扫描文件...")
    all_files = []
    for source in sources:
        if not os.path.exists(source):
            logging.warning(f"源路径不存在，跳过: {source}")
            continue
        if os.path.isfile(source):
            all_files.append((source, source))
        else:
            for root, _, fs in os.walk(source):
                for f in fs:
                    full_path = os.path.join(root, f)
                    all_files.append((full_path, source))

    total_files = len(all_files)
    if total_files == 0:
        print("没有需要备份的文件")
        return

    print(f"找到 {total_files} 个文件，开始备份...\n")
    copied, skipped, failed = 0, 0, 0

    # 2. 执行备份 (使用 tqdm)
    with tqdm(total=total_files, desc="备份进度", unit="file") as pbar:
        for f, root_src in all_files:
            state = get_file_state(f)
            if not state:
                failed += 1
                pbar.update(1)
                continue

            old_state = cache.get(f)
            # 状态对比逻辑
            state_changed = (not old_state or 
                             old_state["size"] != state["size"] or 
                             old_state["mtime"] != state["mtime"])
            
            needs_copy_global = force or state_changed
            
            file_was_copied = False
            for target_base in valid_targets:
                # 获取路径式命名的文件名
                backup_name = get_backup_filename(f)
                dst = os.path.join(target_base, backup_name)
                
                # 增强策略: 如果目标文件不存在，即使缓存显示一致也强制备份
                current_target_needs_copy = needs_copy_global or not os.path.exists(dst)
                
                if current_target_needs_copy:
                    if copy_file(f, dst):
                        file_was_copied = True
                        logging.info(f"备份: {f} -> {dst}")
                    else:
                        failed += 1
                else:
                    logging.debug(f"跳过: {f} (已存在且未变动)")

            if file_was_copied:
                copied += 1
                cache[f] = state
            elif needs_copy_global:
                # 虽然需要拷贝但全部失败了
                pass
            else:
                skipped += 1
            
            pbar.update(1)

    save_cache(cache)
    
    summary = (f"\n备份结束:\n"
               f"- 总数: {total_files}\n"
               f"- 复制: {copied}\n"
               f"- 跳过: {skipped}\n"
               f"- 失败: {failed}")
    print(summary)
    logging.info(summary.replace('\n', ' '))


# ========================
# 查看配置
# ========================

def show_config():
    config = load_config()
    if not config:
        print("未初始化")
        return
    print(json.dumps(config, indent=2, ensure_ascii=False))


# ========================
# 主函数
# ========================

def main():
    parser = argparse.ArgumentParser(description="增强型简易备份工具")
    parser.add_argument("--init", action="store_true", help="重新初始化配置")
    parser.add_argument("--add", action="store_true", help="追加新的备份源路径")
    parser.add_argument("--edit", action="store_true", help="编辑/管理现有配置")
    parser.add_argument("--show", action="store_true", help="查看当前配置")
    parser.add_argument("--force", action="store_true", help="强制覆盖已有备份 (忽略缓存)")
    args = parser.parse_args()

    try:
        if args.init:
            init_config()
        elif args.add:
            add_sources()
        elif args.edit:
            edit_config()
        elif args.show:
            show_config()
        else:
            backup(force=args.force)
    except KeyboardInterrupt:
        print("\n用户取消操作")
        sys.exit(0)


if __name__ == "__main__":
    main()
